"""Source-backed financial statements for one KAP company."""

from dataclasses import dataclass
from datetime import date
import os
from pathlib import Path
import re
import sqlite3
from typing import Dict, Iterator, List, NamedTuple, Optional, Sequence, Tuple, Union

import pandas as pd

from ._catalog import CatalogError, CatalogIntegrityError
from ._company_catalog import catalog_filings
from ._equity_statement import equity_row_kind
from ._filing_selection import (
    Candidate, DateArg as _DateArg, Filing, FilingQuery, SelectionConflict, candidates,
    income_periods, quarter, requested_quarters, select_filings, validate_period,
)
from ._general_statement import GeneralStatement
from ._income_statement import _OCI_SECTION
from ._local_archive import local_filings
from ._standardization import standardize_statement
from ._statement_layouts import _COMPANY_ROLES, _COMPREHENSIVE_INCOME, _OCI_ROLES
from ._statement_session import read_statements, report_row
from ._wide import row_keys, wide_frame
from .diagnostics import SourceIngestionError
from .metadata import PeriodKind, PeriodRelation, SourceSpan, StatementPresentation
from .models import Scope, SourceLocation


class CompanyError(RuntimeError):
    """A Company query could not produce a reliable result."""


class DataUnavailableError(CompanyError):
    """No admitted data satisfies the query, or the catalog is unavailable."""


@dataclass(frozen=True)
class PeriodCoverage:
    """Quarter coverage for the query within the selected source."""

    requested: Tuple[str, ...]
    available: Tuple[str, ...]
    missing: Tuple[str, ...]
    unsupported: Tuple[str, ...]


class CoverageError(DataUnavailableError):
    """At least one requested period cannot be returned reliably."""

    def __init__(self, coverage: PeriodCoverage, *, guidance: str = "") -> None:
        self.coverage = coverage
        summary = "; ".join(
            f"{field}={', '.join(getattr(coverage, field)) or 'none'}"
            for field in ("requested", "available", "missing", "unsupported")
        )
        super().__init__(f"Incomplete period coverage ({summary}). {guidance}".rstrip())


def _coverage(requested: Sequence[str], available: Sequence[str], *,
              unsupported: Sequence[str] = ()) -> PeriodCoverage:
    covered = set(available)
    return PeriodCoverage(tuple(requested), tuple(sorted(covered)),
                          tuple(period for period in requested if period not in covered),
                          tuple(unsupported))


class AmbiguousDataError(CompanyError):
    """The query has competing filing, scope or observation candidates."""


class UnsupportedStatementError(CompanyError):
    """The selected statement cannot be reliably bound to its source contexts."""


_CatalogPath = Union[str, Path]


def _observations(
    statement: GeneralStatement, filing: Filing, ticker: str, start: Optional[date],
    end: Optional[date], comparative: bool, standardized: bool, income_duration: str = "all",
    *, wide: bool = False,
) -> List[dict]:
    """Project bound physical observations without combining rows or values."""
    metadata = statement.metadata
    report = metadata.report_metadata
    presentation = statement.presentation
    report_id = report.report_ref.report_id
    issues = {issue.value for issue in statement.issues}
    issues.update(row.issue.value for row in statement.rows if row.issue is not None)
    if issues:
        raise UnsupportedStatementError(
            f"{presentation.role_raw} in {report_id} has unsupported source structure "
            f"({', '.join(sorted(issues))})"
        )

    selected_periods = (income_periods(presentation, income_duration, comparative)
                        if income_duration != "all" else None)
    mappings = {}
    if standardized:
        mapped = standardize_statement(statement)
        mappings = {row.original.row_ordinal: row.mapping for row in mapped.rows}

    source_rows = row_keys(statement) if wide else None
    result = []
    source = {
        "ticker": ticker,
        "report_id": report_id,
        "filing_year": report.nominal_fiscal_year,
        "filing_quarter": report.nominal_fiscal_quarter,
        "publication_date": metadata.publication_date,
        "publication_raw": report.publication_raw,
        "scope": presentation.scope.value,
        "statement_role": presentation.role_raw,
        "statement_ordinal": presentation.statement_ordinal,
        "statement_span": presentation.statement_span,
        "document_sha256": report.report_ref.document_sha256,
        "capture_id": str(statement.capture.capture_id),
        "source_location": statement.capture.location,
        # Identify the original execution, including transient directory reads.
        "metadata_execution_id": str(filing.execution_id),
        "metadata_fingerprint": filing.metadata.interpretation_fingerprint,
    }

    for row in statement.rows:
        account_label = " ".join(row.label.raw_text.split())
        mapping = mappings.get(row.row_ordinal)
        equity_kind = equity_row_kind(row) if presentation.role_raw in _COMPANY_ROLES["equity statement"] else None
        row_contexts = set()
        for cell in row.values:
            period = cell.context
            if (period is None or period.relation is None or period.end is None
                    or period.period_kind is None
                    or (period.period_kind is PeriodKind.DURATION and period.start is None)):
                raise UnsupportedStatementError(f"Unbound reporting period in {report_id}, row {row.row_ordinal}")
            qualifier = cell.dimension_context.qualifier if cell.dimension_context is not None else None
            dimension = cell.column_dimension
            key = (period.relation, period.period_kind, period.start, period.end, period.duration_label,
                   qualifier, dimension.source_index if dimension is not None else None)
            if key in row_contexts:
                raise AmbiguousDataError(f"Competing value columns in {report_id}, row {row.row_ordinal}")
            row_contexts.add(key)
            if not comparative and period.relation is not PeriodRelation.CURRENT:
                continue
            if selected_periods is not None and period.evidence_id not in selected_periods:
                continue
            if (start is not None and period.end < start) or (end is not None and period.end > end):
                continue

            fact = {
                "account": account_label,
                "amount": cell.reported_amount,
                "period_start": period.start,
                "period_end": period.end,
                "period_kind": period.period_kind.value,
                "period_relation": period.relation.value,
                "duration_label": period.duration_label,
                "currency": presentation.currency if row.uses_presentation_units else None,
                "scale": presentation.monetary_scale if row.uses_presentation_units else None,
                "qualifier": qualifier.value if qualifier is not None else None,
                "column_dimension": dimension,
                "equity_row_kind": equity_kind.value if equity_kind is not None else None,
                "section": row.section_heading.raw_text if row.section_heading else None,
                "typed_parent_row_ordinal": row.typed_parent_row_ordinal,
                "footnote": row.footnote.raw_text if row.footnote else None,
                "value_status": cell.status.value,
                "raw_amount": cell.evidence.raw_text,
                "raw_titles": cell.raw_titles,
                **source,
                "row_ordinal": row.row_ordinal,
                "cell_ordinal": cell.cell_ordinal,
                "row_span": row.span,
                "account_span": row.label.span,
                "value_span": cell.evidence.span,
                "period_evidence_id": period.evidence_id,
                "dimension_evidence_id": (cell.dimension_context.evidence_id
                                          if cell.dimension_context is not None else None),
            }
            if source_rows is not None:
                fact["source_row"] = source_rows[row.row_ordinal]
            if mapping is not None:
                account = mapping.account
                fact.update(
                    account_id=account.account_id if account is not None else None,
                    account_label=account.label_en if account is not None else None,
                    mapping_status=mapping.status.value,
                    mapping_reason=mapping.reason,
                    candidate_account_ids=mapping.candidate_account_ids,
                    mapping_rule_ids=mapping.rule_ids,
                    registry_version=mapping.registry_version,
                )
            result.append(fact)
    return result


class _ValueSource(NamedTuple):
    document_sha256: str
    capture_id: str
    source_location: SourceLocation
    metadata_execution_id: str
    metadata_fingerprint: str
    account_span: SourceSpan
    value_span: SourceSpan


def _simple_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Present one row per physical value, keeping the units and source locator."""
    columns = ["account", "amount", "period_start", "period_end", "period_kind",
               "period_relation", "duration_label", "currency", "scale", "scope", "section",
               "qualifier", "column_dimension", "equity_row_kind", "value_status", "raw_amount", "report_id"]
    columns.extend(column for column in ("account_id", "account_label", "mapping_status") if column in frame)
    result = frame[columns].copy()
    for column in ("account", "period_kind", "period_relation", "value_status", "report_id"):
        result[column] = result[column].astype("string")
    result["scale"] = result["scale"].astype("Int64")
    result["source"] = [_ValueSource(*values)
                        for values in frame[list(_ValueSource._fields)].itertuples(index=False, name=None)]
    return result


class Company:
    """Read KAP filings from the automatic cache, existing catalogs or a local directory.

    A data_path query is always offline. Optional disclosure selects an exact
    candidate disclosure number from archive filenames, including leading zeros.
    """

    def __init__(
        self, ticker: str, *, catalog: Optional[Union[_CatalogPath, Sequence[_CatalogPath]]] = None,
        cache_path: Optional[_CatalogPath] = None, offline: bool = False, scope: Optional[str] = None,
        data_path: Optional[_CatalogPath] = None, disclosure: Optional[str] = None,
    ) -> None:
        if not isinstance(ticker, str) or not ticker.strip():
            raise ValueError("ticker must be a nonempty string")
        if type(offline) is not bool:
            raise ValueError("offline must be a boolean")
        self.ticker = ticker.strip().upper()
        self._scope = Scope(scope) if scope is not None else None
        self._cache = None
        self._paths: Tuple[Path, ...] = ()
        self._data_path: Optional[Path] = None
        self._disclosure = disclosure
        if disclosure is not None and (data_path is None or not isinstance(disclosure, str)
                                       or not re.fullmatch(r"[0-9]+", disclosure)):
            raise ValueError("disclosure requires data_path and a string of digits")
        if data_path is not None:
            if catalog is not None or cache_path is not None:
                raise ValueError("Use data_path= separately from catalog= and cache_path=")
            if (not isinstance(data_path, (str, Path)) or not str(data_path).strip()
                    or str(data_path).startswith(("\\\\", "//")) or "://" in str(data_path)):
                raise ValueError("data_path must be a local directory path")
            path = Path(data_path).expanduser().absolute()
            if not path.is_dir():
                raise DataUnavailableError(f"Local archive directory unavailable: {path}")
            self._data_path = path
            return
        if catalog is None and cache_path is None:
            catalog = os.environ.get("KAPFINANCE_CATALOG") or None
        if catalog is None:
            from ._kap_cache import KapCache, cache_path as default_cache_path
            path = Path(cache_path).expanduser() if cache_path is not None else default_cache_path()
            self._cache = KapCache(path.resolve(), self.ticker, offline)
        else:
            if not catalog:
                raise DataUnavailableError("Pass at least one existing catalog path.")
            if cache_path is not None:
                raise ValueError("Use either catalog= or cache_path=")
            paths = (catalog,) if isinstance(catalog, (str, Path)) else catalog
            self._paths = tuple(dict.fromkeys(Path(path).resolve() for path in paths))

    def refresh(self, *, period: Optional[str] = None) -> None:
        """Recheck discovery and reacquire the chosen period from public KAP."""
        validate_period(period)
        if self._cache is None or self._cache.offline:
            raise DataUnavailableError("Refresh requires a Company configured for public KAP access")
        self._cache.filings(period, None, refresh=True)

    def _records(self, query: FilingQuery) -> Iterator[Filing]:
        """Discover the query's source records once, regardless of the number of roles."""
        if self._data_path is not None:
            first = last = query.period
            if query.period is None and query.report_id is None and self._disclosure is None:
                first = quarter(query.start) if query.start else None
                # A later filing can contain an earlier comparative observation.
                last = quarter(query.end) if query.end and not query.comparative else None
            try:
                yield from local_filings(self._data_path, self.ticker, disclosure=self._disclosure,
                                         report_id=query.report_id, first=first, last=last)
            except (OSError, SourceIngestionError) as exc:
                raise DataUnavailableError(f"Cannot read local archive for {self.ticker}: {exc}") from exc
            except ValueError as exc:
                raise UnsupportedStatementError(str(exc)) from exc
            return
        if self._cache is not None:
            if query.report_id is None and (query.as_of is not None or query.filing not in (None, "latest")):
                guidance = ("KAP's public results cannot establish complete filing history or a publication cutoff. "
                            "Use a catalog covering the requested history or select a cached report_id.")
                if query.requested:
                    raise CoverageError(_coverage(query.requested, (), unsupported=query.requested), guidance=guidance)
                raise DataUnavailableError(guidance)
            yield from self._cache.filings(query.period, query.report_id, requested=query.requested)
            return
        for path in self._paths:
            yield from catalog_filings(path, self.ticker, period=query.period, report_id=query.report_id)

    def _candidates(self, query: FilingQuery) -> List[Candidate]:
        try:
            return candidates(self._records(query), query)
        except (CatalogError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot read the local Company catalog: {exc}") from exc

    def _result_frame(
        self, rows: List[dict], query: FilingQuery, coverage: PeriodCoverage, *, wide: bool = False,
    ) -> pd.DataFrame:
        try:
            frame = wide_frame(rows) if wide else pd.DataFrame(rows, dtype=object)
        except SelectionConflict as exc:
            raise AmbiguousDataError(str(exc)) from exc
        frame.attrs["period_coverage"] = coverage
        if self._cache is not None:
            if query.report_id is not None:
                frame.attrs["kap_coverage"] = "cached_report"
            else:
                frame.attrs["kap_coverage"] = "offline_snapshot" if self._cache.offline else "latest_public_listing"
        return frame

    def reports(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: Optional[str] = None, report_id: Optional[str] = None,
        as_of: _DateArg = None,
    ) -> pd.DataFrame:
        """List visible filings by nominal quarter, including competing versions by default.

        The automatic source lists only the latest public quarter. Metadata availability
        does not guarantee that every statement can be parsed.
        """
        query = FilingQuery.create(start=start, end=end, period=period, report_id=report_id,
                                   scope=Scope(scope) if scope is not None else self._scope,
                                   filing=filing, as_of=as_of, listing=True)
        pool = self._candidates(query)
        try:
            selected = select_filings(pool, query, None)
            rows = [report_row(record, self.ticker, allow_profile_replay=self._cache is not None)
                    for record, _ in selected]
        except SelectionConflict as exc:
            raise AmbiguousDataError(str(exc)) from exc
        except (CatalogIntegrityError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot read the original filing for {self.ticker}: {exc}") from exc
        except (ValueError, CatalogError) as exc:
            raise UnsupportedStatementError(f"Cannot verify filing metadata for {self.ticker}: {exc}") from exc
        available = [row["period"] for row in rows if row["period"] is not None]
        coverage = _coverage(query.requested, available)
        if not rows:
            if coverage.missing:
                raise CoverageError(coverage)
            raise DataUnavailableError(f"No reports for {self.ticker} match the query.")
        return self._result_frame(rows, query, coverage)

    def _statement_frame(
        self, kind: str, observations: List[dict], query: FilingQuery, presentation: str,
    ) -> pd.DataFrame:
        """Apply the same final coverage and presentation checks to every table."""
        requested = query.requested
        if query.report_id is None and query.period is None and (query.start or query.end):
            current_ends = [row["period_end"] for row in observations
                            if row["period_relation"] == PeriodRelation.CURRENT.value]
            available = [quarter(day) for day in current_ends]
            if current_ends and (query.start is None or query.end is None):
                requested = requested_quarters(query.start or min(current_ends), query.end or max(current_ends))
        else:
            available = [f'{row["filing_year"]:04d}-Q{row["filing_quarter"]}' for row in observations
                         if row["filing_year"] is not None and row["filing_quarter"] is not None]
        coverage = _coverage(requested, available)
        if coverage.missing:
            guidance = ("Check the local archive and filing filters for the missing periods."
                        if self._data_path is not None else "Supply catalogs covering the missing periods.")
            raise CoverageError(coverage, guidance=guidance)
        if not observations:
            raise DataUnavailableError(f"No {kind} observations for {self.ticker} match the query.")
        frame = self._result_frame(observations, query, coverage, wide=presentation == "wide")
        return _simple_frame(frame) if presentation == "simple" else frame

    def _statements(
        self, kinds: Sequence[str], *, start: _DateArg, end: _DateArg, period: Optional[str],
        scope: Optional[str], filing: str, report_id: Optional[str], as_of: _DateArg,
        comparative: bool, standardized: bool, presentation: str, income_duration: str = "all",
    ) -> Dict[str, pd.DataFrame]:
        """Plan roles independently, then replay each selected physical filing once."""
        query = FilingQuery.create(start=start, end=end, period=period, report_id=report_id,
                                   scope=Scope(scope) if scope is not None else self._scope,
                                   filing=filing, as_of=as_of, comparative=comparative)
        if type(standardized) is not bool:
            raise ValueError("standardized must be a boolean")
        if presentation not in ("full", "simple", "wide"):
            raise ValueError("presentation must be 'full', 'simple', or 'wide'")
        if income_duration not in ("all", "cumulative", "three_month"):
            raise ValueError("Income duration must be 'all', 'cumulative', or 'three_month'")
        pool = self._candidates(query)
        jobs: Dict[str, Dict[str, StatementPresentation]] = {}
        try:
            for kind in kinds:
                for record, statement in select_filings(pool, query, kind):
                    assert statement is not None
                    identity = record.metadata.report_metadata.report_ref.report_id
                    jobs.setdefault(identity, {})[kind] = statement
        except SelectionConflict as exc:
            raise AmbiguousDataError(str(exc)) from exc
        except ValueError as exc:
            raise UnsupportedStatementError(str(exc)) from exc

        observations: Dict[str, List[dict]] = {kind: [] for kind in kinds}
        for candidate in pool:
            record = candidate.record
            identity = record.metadata.report_metadata.report_ref.report_id
            if identity not in jobs:
                continue
            try:
                statements = read_statements(record, jobs[identity], allow_profile_replay=self._cache is not None)
                for views, parsed in statements:
                    income = "income statement" in views or _COMPREHENSIVE_INCOME in views
                    rows = _observations(parsed, record, self.ticker, query.start, query.end, comparative,
                                         standardized, income_duration if income else "all", wide=presentation == "wide")
                    for kind in views:
                        if kind == _COMPREHENSIVE_INCOME and parsed.presentation.role_raw not in _OCI_ROLES:
                            observations[kind].extend(row for row in rows if row["section"] is not None
                                                      and row["section"].strip() == _OCI_SECTION)
                        else:
                            observations[kind].extend(rows)
            except SelectionConflict as exc:
                raise AmbiguousDataError(str(exc)) from exc
            except (CatalogIntegrityError, OSError, sqlite3.Error) as exc:
                raise DataUnavailableError(f"Cannot read the original filing for {self.ticker}: {exc}") from exc
            except (ValueError, StopIteration, CatalogError) as exc:
                raise UnsupportedStatementError(f"Cannot replay {', '.join(jobs[identity])} for {identity}: {exc}") from exc

        if len({row["scope"] for rows in observations.values() for row in rows}) > 1:
            raise AmbiguousDataError("Matching observations span multiple consolidation scopes. Pass scope= explicitly.")
        frames = {kind: self._statement_frame(kind, rows, query, presentation)
                  for kind, rows in observations.items()}
        if len(frames) > 1 and len({frozenset(row["report_id"] for row in rows)
                                    for rows in observations.values()}) > 1:
            raise AmbiguousDataError("Statement filters select different reports across tables. "
                                     "Select a single report_id or query the tables individually.")
        return frames

    def statements(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full", income_duration: str = "all", include_comprehensive_income: bool = False,
    ) -> Dict[str, pd.DataFrame]:
        """Read four statements and optionally comprehensive income from one source selection."""
        if type(include_comprehensive_income) is not bool:
            raise ValueError("include_comprehensive_income must be a boolean")
        kinds = tuple(_COMPANY_ROLES) + ((_COMPREHENSIVE_INCOME,) if include_comprehensive_income else ())
        frames = self._statements(kinds, start=start, end=end, period=period, scope=scope,
                                  filing=filing, report_id=report_id, as_of=as_of, comparative=comparative,
                                  standardized=standardized, presentation=presentation, income_duration=income_duration)
        return {kind.replace(" ", "_"): frame for kind, frame in frames.items()}

    def _statement(self, kind: str, **filters) -> pd.DataFrame:
        """Use the same query engine for an individual statement."""
        return self._statements((kind,), **filters)[kind]

    def balance_sheet(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full",
    ) -> pd.DataFrame:
        """Return source-backed balance sheet observations in the requested presentation."""
        return self._statement(
            "balance sheet", start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation,
        )

    def income_statement(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full", duration: str = "all",
    ) -> pd.DataFrame:
        """Read all reported income intervals or select 'cumulative' or 'three_month'."""
        return self._statement(
            "income statement", start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation, income_duration=duration,
        )

    def comprehensive_income_statement(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full", duration: str = "all",
    ) -> pd.DataFrame:
        """Read the separate comprehensive income table or the combined table's OCI section."""
        return self._statement(
            _COMPREHENSIVE_INCOME, start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation, income_duration=duration,
        )

    def cash_flow(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full",
    ) -> pd.DataFrame:
        """Return source-backed cash flow observations in the requested presentation."""
        return self._statement(
            "cash flow", start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation,
        )

    def equity_statement(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full",
    ) -> pd.DataFrame:
        """Return source-backed equity statement observations in the requested presentation."""
        return self._statement(
            "equity statement", start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation,
        )
