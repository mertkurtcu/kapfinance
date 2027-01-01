"""Source-backed financial statements for one KAP company."""

import os
from pathlib import Path
import re
from typing import Dict, Iterator, Optional, Sequence, Tuple, Union

import pandas as pd

from ._company_catalog import catalog_filings
from ._filing_selection import DateArg as _DateArg, Filing, FilingQuery, quarter, validate_period
from ._local_archive import local_filings
from ._query_contracts import (
    AmbiguousDataError, CompanyError, CoverageError, DataUnavailableError, PeriodCoverage,
    UnsupportedStatementError, _coverage,
)
from ._query_engine import QueryEngine as _QueryEngine, SourceKind as _SourceKind
# Old simple DataFrames can reference this name when deserialized.
from ._query_results import _ValueSource
from ._statement_layouts import _COMPREHENSIVE_INCOME
from .catalog import Catalog
from .diagnostics import SourceIngestionError
from .models import Scope
from .report import Report


_CatalogPath = Union[str, Path]
_CatalogInput = Union[_CatalogPath, Catalog]


class Company:
    """Read KAP filings from the automatic cache, existing catalogs or a local directory.

    A data_path query is always offline. Optional disclosure selects an exact
    candidate disclosure number from archive filenames, including leading zeros.
    """

    def __init__(
        self, ticker: str, *, catalog: Optional[Union[_CatalogInput, Sequence[_CatalogInput]]] = None,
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
            paths = (catalog,) if isinstance(catalog, (str, Path, Catalog)) else catalog
            self._paths = tuple(dict.fromkeys(
                item.path if isinstance(item, Catalog) else Path(item).resolve() for item in paths
            ))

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
            yield from self._cache.filings(query.period, query.report_id, requested=query.requested,
                                           allow_partial=query.periods_only)
            return
        for path in self._paths:
            yield from catalog_filings(path, self.ticker, period=query.period, report_id=query.report_id)

    def _engine(self) -> _QueryEngine:
        """Bind the current source without retaining records between queries."""
        if self._cache is not None:
            source = _SourceKind.OFFLINE if self._cache.offline else _SourceKind.PUBLIC
        elif self._data_path is not None:
            source = _SourceKind.DIRECTORY
        else:
            source = _SourceKind.CATALOG
        return _QueryEngine(self.ticker, self._records, source, self._scope)

    def reports(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: Optional[str] = None, report_id: Optional[str] = None,
        as_of: _DateArg = None,
    ) -> pd.DataFrame:
        """List visible filings by nominal quarter, including competing versions by default.

        The automatic source lists only the latest public quarter. Metadata availability
        does not guarantee that every statement can be parsed.
        """
        return self._engine().reports(start=start, end=end, period=period, scope=scope,
                                      filing=filing, report_id=report_id, as_of=as_of)

    def report(
        self, *, period: Optional[str] = None, report_id: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", as_of: _DateArg = None,
    ) -> Report:
        """Open one immutable filing. Without a pin, use the newest eligible nominal quarter.

        Choose the first or latest publication within that quarter. Use reports()
        to inspect competing scopes or same-day versions before pinning an ID.
        """
        engine = self._engine()
        record = engine.report(period=period, report_id=report_id, scope=scope, filing=filing, as_of=as_of)
        return Report._from_filing(record, engine.ticker, engine.source)

    def available_periods(
        self, *, start: _DateArg = None, end: _DateArg = None,
        scope: Optional[str] = None, as_of: _DateArg = None,
    ) -> Tuple[str, ...]:
        """Return distinct known nominal filing quarters in ascending order."""
        return self._engine().periods(start=start, end=end, scope=scope, as_of=as_of).available

    def coverage(
        self, *, start: _DateArg, end: _DateArg, scope: Optional[str] = None, as_of: _DateArg = None,
    ) -> PeriodCoverage:
        """Inspect filing availability from the quarter containing start through that containing end.

        A missing filing is reported as a gap. Statement readability and coverage
        of individual observation dates must be checked by the statement methods.
        """
        if start is None or end is None:
            raise ValueError("coverage requires both start and end")
        return self._engine().periods(start=start, end=end, scope=scope, as_of=as_of)

    def statements(
        self, *, start: _DateArg = None, end: _DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: str = "latest", report_id: Optional[str] = None,
        as_of: _DateArg = None, comparative: bool = False, standardized: bool = False,
        presentation: str = "full", income_duration: str = "all", include_comprehensive_income: bool = False,
    ) -> Dict[str, pd.DataFrame]:
        """Read four statements and optionally comprehensive income from one source selection."""
        return self._engine().grouped_statements(
            start=start, end=end, period=period, scope=scope, filing=filing,
            report_id=report_id, as_of=as_of, comparative=comparative, standardized=standardized,
            presentation=presentation, income_duration=income_duration,
            include_comprehensive_income=include_comprehensive_income,
        )

    def _statement(self, kind: str, **filters) -> pd.DataFrame:
        """Use the same query engine for an individual statement."""
        return self._engine().statements((kind,), **filters)[kind]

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
