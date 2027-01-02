"""Offline access to one verified financial report and its original observations."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

import pandas as pd

from ._filing_selection import DateArg, nominal_period
from ._local_archive import LocalFiling, archive_name, read_local_filing
from ._query_contracts import DataUnavailableError, UnsupportedStatementError
from ._query_engine import QueryEngine, SourceKind
from ._statement_layouts import _COMPREHENSIVE_INCOME
from ._statement_session import report_units, verified_disclosure_id
from .diagnostics import SourceIngestionError
from .enumeration import ParserProfile
from .models import ReportMetadata, SourceLocation


@dataclass(frozen=True, init=False, eq=False)
class Report:
    """One immutable capture. Open a fresh Report to see a replacement file."""

    _filing: LocalFiling
    _ticker: Optional[str]
    _source_kind: SourceKind

    def __init__(self) -> None:
        raise TypeError("Use Report.from_file(path), company.report() or catalog.report(report_id)")

    @classmethod
    def from_file(cls, path: Union[str, Path]) -> "Report":
        """Read one trusted local KAP file and verify its metadata without parsing cells."""
        if (not isinstance(path, (str, Path)) or not str(path).strip() or "\x00" in str(path)
                or str(path).startswith(("\\\\", "//")) or "://" in str(path)):
            raise ValueError("path must be a local file path")
        try:
            local = Path(path).expanduser().absolute()
        except (OSError, RuntimeError) as exc:
            raise DataUnavailableError(f"Cannot resolve local report path {path}: {exc}") from exc
        try:
            filing = read_local_filing(local)
        except (OSError, SourceIngestionError) as exc:
            raise DataUnavailableError(f"Cannot read local report {local}: {exc}") from exc
        except ValueError as exc:
            raise UnsupportedStatementError(f"Cannot interpret {local.name}: {exc}") from exc
        match = archive_name(filing.source.location.original_name)
        return cls._from_filing(filing, match[1].upper() if match else None, SourceKind.DIRECTORY)

    @classmethod
    def _from_filing(cls, filing: LocalFiling, ticker: Optional[str], source: SourceKind) -> "Report":
        """Retain the verified inputs and provider identity without a live connection."""
        report = object.__new__(cls)
        object.__setattr__(report, "_filing", filing)
        object.__setattr__(report, "_ticker", ticker)
        object.__setattr__(report, "_source_kind", source)
        return report

    def __repr__(self) -> str:
        return f"Report(ticker={self.ticker!r}, period={self.period!r}, report_id={self.report_id!r})"

    @property
    def metadata(self) -> ReportMetadata:
        """Immutable report-level evidence and resolved fields."""
        return self._filing.metadata.report_metadata

    @property
    def ticker(self) -> Optional[str]:
        """Company ticker or archive report group, if known."""
        return self._ticker

    @property
    def period(self) -> Optional[str]:
        """Nominal fiscal quarter supported by the document body."""
        return nominal_period(self._filing)

    @property
    def publication_date(self) -> Optional[date]:
        """Publication day on the source calendar, if resolved."""
        return self._filing.metadata.publication_date

    @property
    def publication_raw(self) -> Optional[str]:
        """Original publication text, including any unresolved date or time."""
        return self.metadata.publication_raw

    @property
    def currency(self) -> Optional[str]:
        """Currency shared by all statement headers, when known."""
        return report_units(self._filing.metadata)[0]

    @property
    def scale(self) -> Optional[int]:
        """Monetary scale shared by all statement headers, when known."""
        return report_units(self._filing.metadata)[1]

    @property
    def scope(self) -> str:
        """Report-level scope. Individual statements can differ."""
        return self.metadata.scope.value

    @property
    def report_id(self) -> str:
        """Physical identity derived from the original bytes and report ordinal."""
        return self.metadata.report_ref.report_id

    @property
    def document_sha256(self) -> str:
        """SHA-256 digest of the unmodified document."""
        return self._filing.source.document.sha256

    @property
    def source(self) -> str:
        """Original capture locator, even if the file has since moved."""
        return self.source_location.original_locator

    @property
    def source_location(self) -> SourceLocation:
        """Structured source location and provenance."""
        return self._filing.source.location

    @property
    def capture_id(self) -> str:
        """Identifier of this specific source read."""
        return str(self._filing.source.capture.capture_id)

    @property
    def metadata_execution_id(self) -> str:
        """Execution witnessing this interpretation."""
        return str(self._filing.execution_id)

    @property
    def metadata_fingerprint(self) -> str:
        """Fingerprint of the complete interpretation, including statement metadata."""
        return self._filing.metadata.interpretation_fingerprint

    @property
    def parser_profile(self) -> ParserProfile:
        """Parser environment used to identify the original document structure."""
        return self._filing.enumeration.parser_profile

    @property
    def candidate_disclosure_id(self) -> Optional[str]:
        """Unverified disclosure digits from the filename, including leading zeros."""
        match = archive_name(self.source_location.original_name)
        return match[2] if match is not None else None

    @property
    def kap_disclosure_id(self) -> Optional[str]:
        """Official disclosure identity only when verified by authoritative evidence."""
        return verified_disclosure_id(self.source_location)

    @property
    def statement_roles(self) -> Tuple[str, ...]:
        """Original statement roles in physical document order."""
        return tuple(statement.role_raw for statement in self._filing.metadata.statements)

    @property
    def issues(self) -> Tuple[str, ...]:
        """Report-level issue codes, as in the Company listing."""
        return self.metadata.issues

    def _engine(self) -> QueryEngine:
        """Supply only the bound in-memory filing to the shared query engine."""
        return QueryEngine(self.ticker, lambda query: (self._filing,), self._source_kind)

    def _statement(self, kind: str, **filters: Any) -> pd.DataFrame:
        return self._engine().statements((kind,), report_id=self.report_id, **filters)[kind]

    def statements(
        self, *, start: DateArg = None, end: DateArg = None, scope: Optional[str] = None,
        comparative: bool = False, standardized: bool = False, presentation: str = "full",
        income_duration: str = "all", include_comprehensive_income: bool = False,
    ) -> Dict[str, pd.DataFrame]:
        """Read the four primary tables and optionally comprehensive income together."""
        return self._engine().grouped_statements(
            report_id=self.report_id, start=start, end=end, scope=scope, comparative=comparative,
            standardized=standardized, presentation=presentation, income_duration=income_duration,
            include_comprehensive_income=include_comprehensive_income,
        )

    def balance_sheet(
        self, *, start: DateArg = None, end: DateArg = None, scope: Optional[str] = None,
        comparative: bool = False, standardized: bool = False, presentation: str = "full",
    ) -> pd.DataFrame:
        """Return balance sheet observations from this capture."""
        return self._statement("balance sheet", start=start, end=end, scope=scope,
                               comparative=comparative, standardized=standardized, presentation=presentation)

    def income_statement(
        self, *, start: DateArg = None, end: DateArg = None, scope: Optional[str] = None,
        comparative: bool = False, standardized: bool = False, presentation: str = "full",
        duration: str = "all",
    ) -> pd.DataFrame:
        """Read the reported income intervals without deriving missing quarters."""
        return self._statement("income statement", start=start, end=end, scope=scope,
                               comparative=comparative, standardized=standardized,
                               presentation=presentation, income_duration=duration)

    def comprehensive_income_statement(
        self, *, start: DateArg = None, end: DateArg = None, scope: Optional[str] = None,
        comparative: bool = False, standardized: bool = False, presentation: str = "full",
        duration: str = "all",
    ) -> pd.DataFrame:
        """Read the separate comprehensive income role or its combined-table section."""
        return self._statement(_COMPREHENSIVE_INCOME, start=start, end=end, scope=scope,
                               comparative=comparative, standardized=standardized,
                               presentation=presentation, income_duration=duration)

    def cash_flow(
        self, *, start: DateArg = None, end: DateArg = None, scope: Optional[str] = None,
        comparative: bool = False, standardized: bool = False, presentation: str = "full",
    ) -> pd.DataFrame:
        """Return the reported cash flow observations."""
        return self._statement("cash flow", start=start, end=end, scope=scope,
                               comparative=comparative, standardized=standardized, presentation=presentation)

    def equity_statement(
        self, *, start: DateArg = None, end: DateArg = None, scope: Optional[str] = None,
        comparative: bool = False, standardized: bool = False, presentation: str = "full",
    ) -> pd.DataFrame:
        """Return equity observations with their original column dimensions."""
        return self._statement("equity statement", start=start, end=end, scope=scope,
                               comparative=comparative, standardized=standardized, presentation=presentation)
