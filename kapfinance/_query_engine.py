"""Plan report listings and statement reads over a caller-supplied filing source."""

from dataclasses import dataclass
from enum import Enum
import sqlite3
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

import pandas as pd

from ._catalog import CatalogError, CatalogIntegrityError
from ._filing_selection import (
    Candidate, DateArg, Filing, FilingQuery, SelectionConflict, candidates, newest_quarter,
    nominal_period, select_filings,
)
from ._income_statement import _OCI_SECTION
from ._local_archive import LocalFiling
from ._query_contracts import (
    AmbiguousDataError, CoverageError, DataUnavailableError, PeriodCoverage, UnsupportedStatementError,
    _coverage,
)
from ._query_results import observations, report_frame, statement_frame
from ._statement_layouts import _COMPANY_ROLES, _COMPREHENSIVE_INCOME, _OCI_ROLES
from ._statement_session import bind_filing, read_statements, report_row
from .metadata import StatementPresentation
from .models import Scope


class SourceKind(Enum):
    """Keep automatic replay and coverage labels specific to KAP cache reads."""

    DIRECTORY = "directory"
    CATALOG = "catalog"
    PUBLIC = "latest_public_listing"
    OFFLINE = "offline_snapshot"

    @property
    def is_automatic(self) -> bool:
        """Both public discovery and offline snapshots use the automatic KAP cache."""
        return self in (SourceKind.PUBLIC, SourceKind.OFFLINE)

    def kap_coverage(self, query: FilingQuery) -> Optional[str]:
        """Label pinned reads separately from discovery snapshots."""
        if not self.is_automatic:
            return None
        return "cached_report" if query.report_id is not None else self.value


def _plan(
    pool: Sequence[Candidate], query: FilingQuery, kinds: Sequence[str],
) -> Iterator[Tuple[Filing, Dict[str, StatementPresentation]]]:
    """Resolve every role before replay, then visit filings in candidate order."""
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

    for candidate in pool:
        record = candidate.record
        identity = record.metadata.report_metadata.report_ref.report_id
        if identity in jobs:
            yield record, jobs[identity]


@dataclass(frozen=True)
class QueryEngine:
    """Use a fresh candidate pool per call, retaining only source configuration."""

    ticker: Optional[str]
    records: Callable[[FilingQuery], Iterable[Filing]]
    source: SourceKind
    default_scope: Optional[Scope] = None

    def _candidates(self, query: FilingQuery) -> List[Candidate]:
        """Collect all competing interpretations before choosing a version."""
        try:
            return candidates(self.records(query), query)
        except (CatalogError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot read the local Company catalog: {exc}") from exc

    def _filings(
        self, pool: Sequence[Candidate], query: FilingQuery, *, single: bool = False,
    ) -> Iterator[LocalFiling]:
        """Share metadata verification and error handling across all listing operations."""
        try:
            if single and query.period is None and query.report_id is None:
                pool = newest_quarter(pool, query.scope)
            selected = select_filings(pool, query, None)
            if single and len(selected) > 1:
                raise SelectionConflict("Multiple report scopes match. Select a scope or report_id.")
            for record, _ in selected:
                yield bind_filing(record, allow_profile_replay=self.source.is_automatic)
        except SelectionConflict as exc:
            raise AmbiguousDataError(str(exc)) from exc
        except (CatalogIntegrityError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot read the original filing for {self.ticker}: {exc}") from exc
        except (ValueError, CatalogError) as exc:
            raise UnsupportedStatementError(f"Cannot verify filing metadata for {self.ticker}: {exc}") from exc

    def reports(
        self, *, start: DateArg = None, end: DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: Optional[str] = None, report_id: Optional[str] = None,
        as_of: DateArg = None,
    ) -> pd.DataFrame:
        """Select and verify report metadata without parsing statement values."""
        query = FilingQuery.create(start=start, end=end, period=period, report_id=report_id,
                                   scope=Scope(scope) if scope is not None else self.default_scope,
                                   filing=filing, as_of=as_of, listing=True)
        rows = [report_row(record, self.ticker) for record in self._filings(self._candidates(query), query)]
        return report_frame(rows, query, self.ticker, kap_coverage=self.source.kap_coverage(query))

    def report(
        self, *, period: Optional[str], report_id: Optional[str], scope: Optional[str],
        filing: str, as_of: DateArg,
    ) -> LocalFiling:
        """Bind a single eligible physical filing, without a second source lookup."""
        if filing not in ("first", "latest"):
            raise ValueError("filing must be 'first' or 'latest' for one report. Use reports() for all versions.")
        query = FilingQuery.create(start=None, end=None, period=period, report_id=report_id,
                                   scope=Scope(scope) if scope is not None else self.default_scope,
                                   filing=filing, as_of=as_of, listing=True)
        selected = self._filings(self._candidates(query), query, single=True)
        record = next(selected, None)
        if record is None:
            if query.requested:
                raise CoverageError(_coverage(query.requested, ()))
            if self.ticker is None:
                raise DataUnavailableError("No report with the requested ID in this catalog.")
            raise DataUnavailableError(f"No reports for {self.ticker} match the query.")
        return record

    def periods(
        self, *, start: DateArg, end: DateArg, scope: Optional[str], as_of: DateArg,
    ) -> PeriodCoverage:
        """Inspect nominal filing coverage without selecting versions or parsing values."""
        query = FilingQuery.create(start=start, end=end, period=None, report_id=None, filing=None,
                                   scope=Scope(scope) if scope is not None else self.default_scope,
                                   as_of=as_of, listing=True, periods_only=True)
        requested = query.requested
        try:
            pool = self._candidates(query)
        except CoverageError as exc:
            # Discovery can rule out the entire window before downloading any files.
            if (self.source.is_automatic and query.as_of is None and exc.coverage.available
                    and set(requested).isdisjoint(exc.coverage.available)):
                return _coverage(requested, (), unsupported=exc.coverage.unsupported)
            raise
        unsupported: Tuple[str, ...] = ()
        if self.source.is_automatic and pool:
            # All unpinned automatic records belong to the same listed quarter.
            latest = nominal_period(pool[0].record)
            if latest is not None:
                unsupported = tuple(period for period in requested if period < latest)
        available = [period for record in self._filings(pool, query)
                     if (period := nominal_period(record)) is not None]
        return _coverage(requested, available, unsupported=unsupported)

    def _read_filing(
        self, record: Filing, roles: Dict[str, StatementPresentation], query: FilingQuery, *,
        standardized: bool, income_duration: str, wide: bool,
    ) -> Iterator[Tuple[str, List[dict]]]:
        """Project one physical statement once, including both views of combined income."""
        try:
            statements = read_statements(record, roles, allow_profile_replay=self.source.is_automatic)
            for views, parsed in statements:
                income = "income statement" in views or _COMPREHENSIVE_INCOME in views
                rows = observations(
                    parsed, record, self.ticker, query, standardized=standardized,
                    income_duration=income_duration if income else "all", wide=wide,
                )
                for kind in views:
                    if kind == _COMPREHENSIVE_INCOME and parsed.presentation.role_raw not in _OCI_ROLES:
                        yield kind, [row for row in rows if row["section"] is not None
                                     and row["section"].strip() == _OCI_SECTION]
                    else:
                        yield kind, rows
        except SelectionConflict as exc:
            raise AmbiguousDataError(str(exc)) from exc
        except (CatalogIntegrityError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot read the original filing for {self.ticker}: {exc}") from exc
        except (ValueError, StopIteration, CatalogError) as exc:
            identity = record.metadata.report_metadata.report_ref.report_id
            raise UnsupportedStatementError(f"Cannot replay {', '.join(roles)} for {identity}: {exc}") from exc

    def grouped_statements(
        self, *, include_comprehensive_income: bool = False, **filters: Any,
    ) -> Dict[str, pd.DataFrame]:
        """Use the same public keys and role order for Company and Report bundles."""
        if type(include_comprehensive_income) is not bool:
            raise ValueError("include_comprehensive_income must be a boolean")
        kinds = tuple(_COMPANY_ROLES) + ((_COMPREHENSIVE_INCOME,) if include_comprehensive_income else ())
        frames = self.statements(kinds, **filters)
        return {kind.replace(" ", "_"): frame for kind, frame in frames.items()}

    def statements(
        self, kinds: Sequence[str], *, start: DateArg = None, end: DateArg = None,
        period: Optional[str] = None, scope: Optional[str] = None, filing: str = "latest",
        report_id: Optional[str] = None, as_of: DateArg = None, comparative: bool = False,
        standardized: bool = False, presentation: str = "full", income_duration: str = "all",
    ) -> Dict[str, pd.DataFrame]:
        """Execute a single table or bundle with one discovery and one replay per filing."""
        query = FilingQuery.create(start=start, end=end, period=period, report_id=report_id,
                                   scope=Scope(scope) if scope is not None else self.default_scope,
                                   filing=filing, as_of=as_of, comparative=comparative)
        if type(standardized) is not bool:
            raise ValueError("standardized must be a boolean")
        if presentation not in ("full", "simple", "wide"):
            raise ValueError("presentation must be 'full', 'simple', or 'wide'")
        if income_duration not in ("all", "cumulative", "three_month"):
            raise ValueError("Income duration must be 'all', 'cumulative', or 'three_month'")

        pool = self._candidates(query)
        tables: Dict[str, List[dict]] = {kind: [] for kind in kinds}
        for record, roles in _plan(pool, query, kinds):
            for kind, rows in self._read_filing(
                record, roles, query, standardized=standardized,
                income_duration=income_duration, wide=presentation == "wide",
            ):
                tables[kind].extend(rows)

        if len({row["scope"] for rows in tables.values() for row in rows}) > 1:
            raise AmbiguousDataError("Matching observations span multiple consolidation scopes. Pass scope= explicitly.")
        guidance = ("Check the local archive and filing filters for the missing periods."
                    if self.source is SourceKind.DIRECTORY else "Supply catalogs covering the missing periods.")
        kap_coverage = self.source.kap_coverage(query)
        frames = {
            kind: statement_frame(kind, rows, query, self.ticker, presentation=presentation,
                                  kap_coverage=kap_coverage, guidance=guidance)
            for kind, rows in tables.items()
        }
        if len(frames) > 1 and len({frozenset(row["report_id"] for row in rows)
                                    for rows in tables.values()}) > 1:
            raise AmbiguousDataError("Statement filters select different reports across tables. "
                                     "Select a single report_id or query the tables individually.")
        return frames
