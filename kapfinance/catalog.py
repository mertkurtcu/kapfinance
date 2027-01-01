"""Offline catalog creation, explicit local imports and verified report access."""

from dataclasses import dataclass
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING, Iterable, Optional, Tuple, Union

import pandas as pd

from ._catalog import CatalogError, CatalogIntegrityError, SQLiteSourceCatalog
from ._catalog_import import CatalogWriteError, ImportItem, ImportResult, create_catalog, import_local
from ._catalog_inspection import CatalogSummary, summarize
from ._catalog_interpretations import SQLiteCatalog
from ._company_catalog import catalog_filings, catalog_tickers, filing_group
from ._filing_selection import DateArg
from ._query_contracts import DataUnavailableError
from ._query_engine import QueryEngine, SourceKind
from .report import Report

if TYPE_CHECKING:
    from .company import Company


def _local_path(path: Union[str, Path]) -> Path:
    """Preserve the final path component so links can be detected before use."""
    if (not isinstance(path, (str, Path)) or not str(path).strip() or "\x00" in str(path)
            or str(path).startswith(("\\\\", "//", "file:")) or "://" in str(path)):
        raise ValueError("path must be a local filesystem path")
    try:
        return Path(path).expanduser().absolute()
    except (OSError, RuntimeError) as exc:
        raise DataUnavailableError(f"Cannot resolve local path {path}: {exc}") from exc


@dataclass(frozen=True, init=False)
class Catalog:
    """A private catalog. Only explicit imports use writable access."""

    path: Path
    read_only: bool

    def __init__(self) -> None:
        raise TypeError("Use Catalog.open(path) or Catalog.create(path)")

    @classmethod
    def _handle(cls, path: Path, *, read_only: bool) -> "Catalog":
        catalog = object.__new__(cls)
        object.__setattr__(catalog, "path", path)
        object.__setattr__(catalog, "read_only", read_only)
        return catalog

    @classmethod
    def create(cls, path: Union[str, Path]) -> "Catalog":
        """Create a new writable catalog in an existing directory without overwriting files."""
        target = _local_path(path)
        try:
            create_catalog(target)
            return cls._handle(target.resolve(), read_only=False)
        except FileExistsError:
            raise
        except (CatalogError, OSError, sqlite3.Error) as exc:
            raise CatalogWriteError(f"Cannot create catalog {target}: {exc}") from exc

    @classmethod
    def open(cls, path: Union[str, Path], *, read_only: bool = True) -> "Catalog":
        """Check the local schema without creating, migrating or indexing a database."""
        if type(read_only) is not bool:
            raise ValueError("read_only must be a boolean")
        local = _local_path(path)
        try:
            resolved = local.resolve()
            exists = resolved.is_file()
        except (OSError, RuntimeError) as exc:
            raise DataUnavailableError(f"Cannot resolve local catalog {path}: {exc}") from exc
        if not exists:
            raise DataUnavailableError(f"Expected an existing catalog file at {resolved}")
        try:
            SQLiteSourceCatalog(resolved, read_only=read_only, initialize=False)
        except (CatalogError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot open local catalog {path}: {exc}") from exc
        return cls._handle(resolved, read_only=read_only)

    def _import(self, path: Union[str, Path], *, directory: bool) -> ImportResult:
        if self.read_only:
            raise CatalogWriteError("This catalog is read-only. Reopen with read_only=False to import.")
        return import_local(self.path, _local_path(path), directory=directory)

    def import_file(self, path: Union[str, Path]) -> ImportResult:
        """Capture and atomically admit one trusted local report."""
        return self._import(path, directory=False)

    def import_directory(self, path: Union[str, Path]) -> ImportResult:
        """Recursively import regular XLS files, committing independently per input."""
        return self._import(path, directory=True)

    def summary(self) -> CatalogSummary:
        """Describe one catalog snapshot without verifying documents or parsing statements."""
        try:
            reader = SQLiteSourceCatalog(self.path, read_only=True, initialize=False)
            with reader._transaction() as connection:
                return summarize(connection)
        except CatalogIntegrityError:
            raise
        except (CatalogError, sqlite3.Error, OSError) as exc:
            raise DataUnavailableError(f"Cannot summarize catalog {self.path}: {exc}") from exc

    def _reader(self, trusted_manifests: Iterable[str]) -> SQLiteCatalog:
        """Keep independent proof trust local to this inspection."""
        try:
            return SQLiteCatalog(self.path, read_only=True, initialize=False,
                                 trusted_manifests=trusted_manifests)
        except (CatalogError, sqlite3.Error, OSError) as exc:
            raise DataUnavailableError(f"Cannot open catalog {self.path}: {exc}") from exc

    def audit(self, *, trusted_manifests: Iterable[str] = ()) -> CatalogSummary:
        """Verify stored evidence and return statistics from the same read transaction."""
        reader = self._reader(trusted_manifests)
        try:
            with reader._audited_snapshot() as connection:
                return summarize(connection)
        except CatalogIntegrityError:
            raise
        except (CatalogError, sqlite3.Error, OSError) as exc:
            raise DataUnavailableError(f"Cannot audit catalog {self.path}: {exc}") from exc

    def backup(self, destination: Union[str, Path], *, trusted_manifests: Iterable[str] = ()) -> "Catalog":
        """Publish an audited SQLite snapshot at a fresh local path and open it read-only."""
        target = _local_path(destination)
        reader = self._reader(trusted_manifests)
        try:
            reader.backup(target)
        except (FileExistsError, CatalogIntegrityError):
            raise
        except CatalogError as exc:
            raise DataUnavailableError(f"Cannot verify catalog backup: {exc}") from exc
        except (sqlite3.Error, OSError) as exc:
            raise CatalogWriteError(f"Cannot write catalog backup {target}: {exc}") from exc
        return Catalog.open(target)

    def tickers(self) -> Tuple[str, ...]:
        """List distinct uppercase filename groups without interpreting issuer aliases."""
        try:
            return catalog_tickers(self.path)
        except (CatalogError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot list catalog groups: {exc}") from exc

    def company(self, ticker: str, *, scope: Optional[str] = None) -> "Company":
        """Bind a Company to this catalog only, with no automatic KAP acquisition."""
        from .company import Company

        return Company(ticker, catalog=self, scope=scope)

    def reports(
        self, ticker: str, *, start: DateArg = None, end: DateArg = None, period: Optional[str] = None,
        scope: Optional[str] = None, filing: Optional[str] = None, report_id: Optional[str] = None,
        as_of: DateArg = None,
    ) -> pd.DataFrame:
        """List one group's filings with the same filters and coverage as Company.reports."""
        return self.company(ticker).reports(start=start, end=end, period=period, scope=scope,
                                            filing=filing, report_id=report_id, as_of=as_of)

    def report(self, report_id: str) -> Report:
        """Verify a physical ID across all groups and detach one unambiguous filing."""
        if report_id is None:
            raise ValueError("report_id must be a nonempty string")
        engine = QueryEngine(None, lambda query: catalog_filings(self.path, None, report_id=query.report_id),
                             SourceKind.CATALOG)
        record = engine.report(period=None, report_id=report_id, scope=None, filing="latest", as_of=None)
        group = filing_group(record.metadata)
        return Report._from_filing(record, group.upper() if group else None, engine.source)
