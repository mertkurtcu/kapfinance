"""Source-backed financial statements for one KAP company."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
import os
from pathlib import Path
import re
import sqlite3
from typing import Iterator, List, NamedTuple, Optional, Sequence, Tuple, Union

import pandas as pd

from ._catalog import CatalogError, CatalogIntegrityError
from ._company_catalog import CatalogFiling, catalog_filings
from ._equity_statement import equity_row_kind, parse_equity_statement
from ._general_statement import GeneralStatement, _VerifiedStatementSource, parse_statement
from ._standardization import standardize_statement
from ._statement_layouts import _COMPANY_ROLES, _LAYOUTS
from .metadata import ContextKind, PeriodKind, PeriodRelation, SourceSpan, StatementPresentation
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


_DateArg = Optional[Union[date, str]]
_CatalogPath = Union[str, Path]
_FilingSelection = Tuple[CatalogFiling, StatementPresentation]


def _date(value: _DateArg, name: str) -> Optional[date]:
    if value is None or type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    raise ValueError(f"{name} must be a date or YYYY-MM-DD")


def _validate_period(period: Optional[str]) -> None:
    if period is not None and (not isinstance(period, str)
                               or re.fullmatch(r"[0-9]{4}-Q[1-4]", period) is None
                               or period.startswith("0000")):
        raise ValueError("period must be YYYY-Q1 through YYYY-Q4")


def _nominal_period(filing: CatalogFiling) -> Tuple[Optional[int], Optional[int]]:
    report = filing.metadata.report_metadata
    return report.nominal_fiscal_year, report.nominal_fiscal_quarter


def _quarter(day: date) -> str:
    return f"{day.year:04d}-Q{(day.month + 2) // 3}"


def _requested_quarters(start: Optional[date], end: Optional[date]) -> Tuple[str, ...]:
    """Return calendar quarter ends inside an explicitly bounded date range."""
    if start is None or end is None:
        return ()
    return tuple(_quarter(day) for year in range(start.year, end.year + 1)
                 for month, last in ((3, 31), (6, 30), (9, 30), (12, 31))
                 if start <= (day := date(year, month, last)) <= end)


def _choose_filings(
    candidates: List[_FilingSelection], filing: str, start: Optional[date], end: Optional[date],
    comparative: bool,
) -> List[_FilingSelection]:
    if filing == "all" or len(candidates) <= 1:
        return candidates

    grouped = defaultdict(list)
    for candidate in candidates:
        grouped[_nominal_period(candidate[0])].append(candidate)

    selected = []
    choose = max if filing == "latest" else min
    for period, group in grouped.items():
        # Exclude whole groups only. A range cannot promote an older version.
        if not any(_can_match(presentation, start, end, comparative) for _, presentation in group):
            continue
        if None in period:
            raise AmbiguousDataError("Unresolved nominal filing period. Select filing='all' or a report_id.")
        if len(group) == 1:
            selected.extend(group)
            continue
        days = [record.metadata.publication_date for record, _ in group]
        if None in days:
            raise AmbiguousDataError(f"Missing publication date in filing period {period}. "
                                     "Select filing='all' or a report_id.")
        chosen = choose(days)
        if days.count(chosen) != 1:
            raise AmbiguousDataError(f"Multiple filings share publication date {chosen} in period {period}. "
                                     "Select filing='all' or a report_id.")
        selected.append(group[days.index(chosen)])
    return selected


def _can_match(
    presentation: StatementPresentation, start: Optional[date], end: Optional[date], comparative: bool,
) -> bool:
    """Skip only statements whose known period headers are all outside the query."""
    if start is None and end is None:
        return True
    periods = [context for context in presentation.contexts if context.kind is not ContextKind.QUALIFIER]
    return not periods or any(
        context.end is None or (
            (comparative or context.relation is PeriodRelation.CURRENT)
            and (start is None or start <= context.end)
            and (end is None or context.end <= end)
        )
        for context in periods
    )


def _observations(
    statement: GeneralStatement, filing: CatalogFiling, ticker: str, start: Optional[date],
    end: Optional[date], comparative: bool, standardized: bool,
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

    mappings = {}
    if standardized:
        mapped = standardize_statement(statement)
        mappings = {row.original.row_ordinal: row.mapping for row in mapped.rows}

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
        # Both provenance fields refer to the admitted catalog record.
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
    """Read KAP financial filings with an automatic local cache.

    Supply existing catalogs to use Phase 4's read-only local queries.
    """

    def __init__(
        self, ticker: str, *, catalog: Optional[Union[_CatalogPath, Sequence[_CatalogPath]]] = None,
        cache_path: Optional[_CatalogPath] = None, offline: bool = False, scope: Optional[str] = None,
    ) -> None:
        if not isinstance(ticker, str) or not ticker.strip():
            raise ValueError("ticker must be a nonempty string")
        if type(offline) is not bool:
            raise ValueError("offline must be a boolean")
        self.ticker = ticker.strip().upper()
        self._scope = Scope(scope) if scope is not None else None
        if catalog is None and cache_path is None:
            catalog = os.environ.get("KAPFINANCE_CATALOG") or None
        self._cache = None
        self._paths: Tuple[Path, ...] = ()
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
        _validate_period(period)
        if self._cache is None or self._cache.offline:
            raise DataUnavailableError("Refresh requires a Company configured for public KAP access")
        self._cache.filings(period, None, refresh=True)

    def _records(self, period: Optional[str], report_id: Optional[str],
                 requested: Tuple[str, ...]) -> Iterator[CatalogFiling]:
        if self._cache is not None:
            yield from self._cache.filings(period, report_id, requested=requested)
            return
        for path in self._paths:
            yield from catalog_filings(path, self.ticker)

    def _filings(
        self, kind: str, period: Optional[str], scope: Optional[Scope], as_of: Optional[date],
        report_id: Optional[str], requested: Tuple[str, ...],
    ) -> List[_FilingSelection]:
        """Apply evidence-backed filing filters before version selection or parsing."""
        versions = defaultdict(dict)
        try:
            for record in self._records(period, report_id, requested):
                metadata = record.metadata
                identity = metadata.report_metadata.report_ref.report_id
                if report_id is not None and identity != report_id:
                    continue
                versions[identity].setdefault(metadata.interpretation_fingerprint, record)
        except (CatalogError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot read the local Company catalog: {exc}") from exc

        candidates = []
        for identity, snapshots in versions.items():
            for record in snapshots.values():
                metadata = record.metadata
                year, quarter = _nominal_period(record)
                if period is not None and (year is None or quarter is None or period != f"{year:04d}-Q{quarter}"):
                    continue
                if as_of is not None and (metadata.publication_date is None or metadata.publication_date > as_of):
                    continue
                statements = tuple(s for s in metadata.statements if s.role_raw in _COMPANY_ROLES[kind])
                if len(statements) != 1:
                    raise UnsupportedStatementError(f"Expected one supported {kind} role in {identity}")
                statement, = statements
                if scope is not None and statement.scope is not scope:
                    continue
                if len(snapshots) > 1:
                    raise AmbiguousDataError(f"Competing catalog interpretations for {identity}.")
                candidates.append((record, statement))

        return sorted(candidates, key=lambda item: (
            _nominal_period(item[0])[0] or 0, _nominal_period(item[0])[1] or 0,
            item[0].metadata.publication_date or date.min, item[0].metadata.report_metadata.report_ref.report_id,
        ))

    def _statement(
        self, kind: str, *, start: _DateArg, end: _DateArg, period: Optional[str],
        scope: Optional[str], filing: str, report_id: Optional[str], as_of: _DateArg,
        comparative: bool, standardized: bool, presentation: str,
    ) -> pd.DataFrame:
        start_day, end_day, cutoff = _date(start, "start"), _date(end, "end"), _date(as_of, "as_of")
        if start_day is not None and end_day is not None and start_day > end_day:
            raise ValueError("start must be on or before end")
        _validate_period(period)
        selected_scope = Scope(scope) if scope is not None else self._scope
        if filing not in ("latest", "first", "all"):
            raise ValueError("filing must be 'latest', 'first', or 'all'")
        if report_id is not None and (not isinstance(report_id, str) or not report_id.strip()):
            raise ValueError("report_id must be a nonempty string")
        if type(comparative) is not bool or type(standardized) is not bool:
            raise ValueError("comparative and standardized must be booleans")
        if presentation not in ("full", "simple"):
            raise ValueError("presentation must be 'full' or 'simple'")
        date_coverage = report_id is None and period is None
        requested = _requested_quarters(start_day, end_day) if date_coverage else ()
        if report_id is None and period is not None:
            requested = (period,)
        if self._cache is not None and report_id is None and (cutoff is not None or filing != "latest"):
            guidance = ("KAP's public results cannot establish complete filing history or a publication cutoff. "
                        "Use a catalog covering the requested history or select a cached report_id.")
            if requested:
                raise CoverageError(_coverage(requested, (), unsupported=requested), guidance=guidance)
            raise DataUnavailableError(guidance)

        candidates = self._filings(kind, period, selected_scope, cutoff, report_id, requested)
        # Determine the chosen version within each scope, then apply observation dates.
        selected = []
        for group_scope in Scope:
            group = [item for item in candidates if item[1].scope is group_scope]
            selected.extend(_choose_filings(group, filing, start_day, end_day, comparative))
        observations = []
        for record, statement_presentation in selected:
            if not _can_match(statement_presentation, start_day, end_day, comparative):
                continue
            try:
                source, enumeration, metadata = record.statement_inputs(allow_profile_replay=self._cache is not None)
                verified = _VerifiedStatementSource(source, enumeration, metadata)
                if kind == "equity statement":
                    parsed = parse_equity_statement(source, enumeration, metadata, verified_source=verified)
                else:
                    parsed = parse_statement(source, enumeration, metadata, _LAYOUTS[statement_presentation.role_raw],
                                             verified_source=verified)
                if parsed.presentation != metadata.statements[statement_presentation.statement_ordinal]:
                    raise UnsupportedStatementError("Parser returned a different statement")
                observations.extend(_observations(parsed, record, self.ticker, start_day, end_day,
                                                  comparative, standardized))
            except (CatalogIntegrityError, OSError, sqlite3.Error) as exc:
                raise DataUnavailableError(f"Cannot read the original filing for {self.ticker}: {exc}") from exc
            except (ValueError, StopIteration, CatalogError) as exc:
                identity = record.metadata.report_metadata.report_ref.report_id
                raise UnsupportedStatementError(f"Cannot replay {kind} for {identity}: {exc}") from exc

        if len({row["scope"] for row in observations}) > 1:
            raise AmbiguousDataError("Matching observations span multiple consolidation scopes. Pass scope= explicitly.")
        if date_coverage and (start_day is not None or end_day is not None):
            current_ends = [row["period_end"] for row in observations
                            if row["period_relation"] == PeriodRelation.CURRENT.value]
            available = [_quarter(day) for day in current_ends]
            if current_ends and (start_day is None or end_day is None):
                requested = _requested_quarters(start_day or min(current_ends), end_day or max(current_ends))
        else:
            available = [f'{row["filing_year"]:04d}-Q{row["filing_quarter"]}' for row in observations
                         if row["filing_year"] is not None and row["filing_quarter"] is not None]
        coverage = _coverage(requested, available)
        if coverage.missing:
            raise CoverageError(coverage, guidance="Supply catalogs covering the missing periods.")
        if not observations:
            raise DataUnavailableError(f"No {kind} observations for {self.ticker} match the query.")
        frame = pd.DataFrame(observations, dtype=object)
        frame.attrs["period_coverage"] = coverage
        if self._cache is not None:
            if report_id is not None:
                frame.attrs["kap_coverage"] = "cached_report"
            else:
                frame.attrs["kap_coverage"] = "offline_snapshot" if self._cache.offline else "latest_public_listing"
        if presentation == "simple":
            return _simple_frame(frame)
        return frame

    def balance_sheet(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full",
    ) -> pd.DataFrame:
        """Return source-backed balance sheet observations as a long DataFrame."""
        return self._statement(
            "balance sheet", start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation,
        )

    def income_statement(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full",
    ) -> pd.DataFrame:
        """Return source-backed income statement observations as a long DataFrame."""
        return self._statement(
            "income statement", start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation,
        )

    def cash_flow(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full",
    ) -> pd.DataFrame:
        """Return source-backed cash flow observations as a long DataFrame."""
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
        """Return source-backed equity statement observations as a long DataFrame."""
        return self._statement(
            "equity statement", start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation,
        )
