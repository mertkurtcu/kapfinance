"""Automatic KAP acquisition backed by the existing source and filing catalog."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from threading import RLock
from time import time
from uuid import uuid4

from . import _kap_public as public
from ._catalog import CatalogError, CatalogIntegrityError, SQLiteSourceCatalog
from ._catalog_interpretations import SQLiteCatalog, _read_metadata_binding, _read_uuid
from ._company_catalog import CatalogFiling
from ._statement_layouts import _COMPANY_ROLES
from ._query_contracts import AmbiguousDataError, CoverageError, DataUnavailableError, UnsupportedStatementError, _coverage
from .enumeration import Status, _WEB_EXPORT_CONFIG, enumerate_source
from .metadata import extract_metadata
from .models import Evidence, EvidenceKind, ReportMetadata, ResolutionStatus
from .source import SourceDescriptor, ingest_bytes


_FRESH_SECONDS = 15 * 60
_MAX_PERIOD_FILINGS = 4
_ACQUISITION = RLock()


def _matches(record: ReportMetadata, entry: public.Disclosure) -> bool:
    """Corroborate the export with the issuer, period and minute shown in discovery."""
    published = record.publication_local
    return (published is not None and published.replace(second=0, microsecond=0) == entry.published
            and (record.disclosure_type_raw or "").strip() == "FR"
            and (record.nominal_fiscal_year, record.nominal_fiscal_quarter) == (entry.year, entry.quarter)
            and " ".join((record.raw_issuer_name or "").split()) == entry.issuer)


def _saved_listing(payload: str) -> list[public.Disclosure]:
    try:
        listing = [public.Disclosure(identifier, issuer, year, quarter, datetime.fromisoformat(published))
                   for identifier, issuer, year, quarter, published in json.loads(payload)]
        if not listing or len({entry.identifier for entry in listing}) != len(listing):
            raise ValueError("Missing or repeated disclosure IDs")
        return listing
    except (TypeError, ValueError, OverflowError) as exc:
        raise CatalogIntegrityError("Invalid cached KAP discovery") from exc


def cache_path() -> Path:
    """Resolve the user's private SQLite cache location."""
    configured = os.environ.get("KAPFINANCE_CACHE")
    if configured:
        return Path(configured).expanduser()
    root = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_CACHE_HOME")
    return (Path(root) if root else Path.home() / ".cache") / "kapfinance" / "kap.sqlite3"


class KapCache:
    """Cache discovery and immutable source revisions for a single company."""

    def __init__(self, path: Path, ticker: str, offline: bool):
        self.path = path
        self.ticker = ticker
        self.offline = offline

    def _open(self) -> SQLiteSourceCatalog:
        if self.offline:
            return SQLiteSourceCatalog(self.path, read_only=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        catalog = SQLiteCatalog(self.path)
        with catalog._transaction(write=True) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS kap_discovery (
                    ticker TEXT PRIMARY KEY, search_url TEXT NOT NULL,
                    checked REAL NOT NULL, entries TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS kap_filing_versions (
                    ticker TEXT NOT NULL, disclosure TEXT NOT NULL, report_id TEXT NOT NULL,
                    execution_id TEXT NOT NULL REFERENCES metadata_runs(execution_id),
                    checked REAL NOT NULL,
                    PRIMARY KEY (ticker, disclosure, report_id)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS kap_versions_by_report
                ON kap_filing_versions(ticker, report_id, execution_id)
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS kap_versions_by_disclosure
                ON kap_filing_versions(ticker, disclosure, checked DESC, report_id, execution_id)
            """)
        return catalog

    def filings(self, period: str | None, report_id: str | None,
                *, requested: tuple[str, ...] = (), refresh: bool = False,
                allow_partial: bool = False) -> list[CatalogFiling]:
        """Resolve the latest visible quarter or retrieve an explicitly cached report ID."""
        try:
            with _ACQUISITION:
                catalog = self._open()
                if report_id is not None:
                    with catalog._transaction() as db:
                        ids = db.execute("""
                            SELECT execution_id FROM kap_filing_versions WHERE ticker = ? AND report_id = ?
                        """, (self.ticker, report_id)).fetchall()
                    return self._records(catalog, [execution for execution, in ids])
                search_url, checked, listing = self._discovery(catalog, refresh)
                latest = max(entry.period for entry in listing)
                requested = (period,) if period is not None else requested
                # Period discovery can report gaps while verifying the latest
                # quarter. Do not download an export outside the requested range.
                if any(quarter != latest for quarter in requested) and not (allow_partial and latest in requested):
                    raise CoverageError(
                        _coverage(requested, (latest,),
                                  unsupported=tuple(quarter for quarter in requested if quarter < latest)),
                        guidance=f"The latest listed KAP quarter for {self.ticker} is {latest}. "
                                 "Use a catalog covering the requested periods or select a cached report_id.",
                    )
                selected = [entry for entry in listing if entry.period == latest]
                if len(selected) > _MAX_PERIOD_FILINGS:
                    raise DataUnavailableError(
                        f"KAP lists {len(selected)} financial disclosures for {self.ticker} {latest}. "
                        f"Automatic acquisition is limited to {_MAX_PERIOD_FILINGS} per quarter. "
                        "Use a catalog covering the quarter or select a cached report_id.")
                ids = [self._execution(catalog, entry, search_url, checked, refresh) for entry in selected]
                records = self._records(catalog, ids)
                if len({item.metadata.report_metadata.report_ref.report_id for item in records}) != len(records):
                    raise AmbiguousDataError(f"Separate KAP disclosures for {self.ticker} share one report identity")
                for entry, record in zip(selected, records):
                    if not _matches(record.metadata.report_metadata, entry):
                        raise UnsupportedStatementError(
                            f"Cached KAP disclosure {entry.identifier} disagrees with discovery metadata")
                return records
        except (CatalogError, OSError, sqlite3.Error) as exc:
            raise DataUnavailableError(f"Cannot use the local KAP cache at {self.path}: {exc}") from exc

    def _discovery(self, catalog: SQLiteSourceCatalog, refresh: bool) -> tuple[str, float, list[public.Disclosure]]:
        with catalog._transaction(write=refresh) as db:
            saved = db.execute("SELECT search_url, checked, entries FROM kap_discovery WHERE ticker = ?",
                               (self.ticker,)).fetchone()
            if refresh:
                # Keep the previous observation time for explicit offline replay.
                db.execute("UPDATE kap_discovery SET checked = -abs(checked) WHERE ticker = ?", (self.ticker,))
        if saved and (self.offline or (not refresh and 0 < saved[1] <= time() < saved[1] + _FRESH_SECONDS)):
            url, checked, payload = saved
            if checked == 0:
                raise DataUnavailableError("The KAP cache has no verified discovery time. Select a cached report_id.")
            return url, abs(checked), _saved_listing(payload)
        if self.offline:
            raise DataUnavailableError(f"No cached KAP discovery for {self.ticker}")
        if saved and abs(saved[1]) >= time():
            raise DataUnavailableError("The KAP cache discovery time is ahead of the local clock")
        if saved and not refresh:
            search_url = saved[0]
        else:
            directory = public.get(public.DIRECTORY)
            profile_url = public.issuer_page(directory.body, self.ticker)
            search_url = public.financial_search(public.get(profile_url).body)
        checked = time()
        listing = public.disclosures(public.get(search_url).body, self.ticker,
                                      observed_at=datetime.fromtimestamp(checked, timezone.utc))
        if saved:
            previous = _saved_listing(saved[2])
            latest = max(entry.period for entry in listing)
            current = {entry.identifier: entry.period for entry in listing}
            if any(entry.period >= latest and current.get(entry.identifier) != entry.period for entry in previous):
                raise DataUnavailableError(
                    "KAP public results omit previously listed disclosures for the latest quarter. "
                    "Use a catalog covering the quarter or select a cached report_id.")
        payload = json.dumps([(entry.identifier, entry.issuer, entry.year, entry.quarter, entry.published.isoformat())
                              for entry in listing])
        with catalog._transaction(write=True) as db:
            db.execute("""
                INSERT INTO kap_discovery VALUES (?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET search_url = excluded.search_url,
                    checked = excluded.checked, entries = excluded.entries
                WHERE kap_discovery.checked < excluded.checked
            """, (self.ticker, search_url, checked, payload))
        return search_url, checked, listing

    def _execution(self, catalog: SQLiteCatalog, entry: public.Disclosure, search_url: str,
                   discovery_checked: float, refresh: bool) -> str:
        with catalog._transaction() as db:
            saved = db.execute("""
                SELECT execution_id, checked FROM kap_filing_versions
                WHERE ticker = ? AND disclosure = ? ORDER BY checked DESC, report_id LIMIT 1
            """, (self.ticker, entry.identifier)).fetchone()
        if saved and not refresh and discovery_checked <= saved[1] <= time():
            return saved[0]
        if self.offline:
            raise DataUnavailableError(
                f"KAP disclosure {entry.identifier} has no cached source verified against the saved discovery. "
                "Select a cached report_id to replay an earlier capture.")
        checked = time()
        url = public.excel_export(public.get(entry.url).body, entry)
        response = public.get(url)
        if not response.filename:
            raise DataUnavailableError(f"KAP disclosure {entry.identifier} has no original export filename")
        evidence = tuple(Evidence(field, EvidenceKind.AUTHORITATIVE, literal, locator, ResolutionStatus.VERIFIED)
                         for field, literal, locator in (
                             ("verified_url", url, entry.url),
                             ("kap_disclosure_id", entry.identifier, entry.url),
                             ("kap_ticker", self.ticker, search_url),
                         ))
        source = ingest_bytes(response.body, source=SourceDescriptor(
            "kap-public", "https", url, response.filename, verified_url=url, evidence=evidence),
            retrieved_at=datetime.now(timezone.utc), capture_method="https_get",
            provenance=entry.url)
        catalog.store_source(source)
        enumeration = enumerate_source(source, config=_WEB_EXPORT_CONFIG)
        catalog.store_enumeration(uuid4(), enumeration)
        if enumeration.interpretation.status is not Status.COMPLETE:
            issue = enumeration.interpretation.diagnostics[0]
            raise UnsupportedStatementError(f"KAP disclosure {entry.identifier} has an unsupported Excel export "
                                            f"({issue.detail_code or issue.code.value})")
        run = extract_metadata(source, enumeration.interpretation)
        snapshot = run.interpretation
        if snapshot is None:
            raise UnsupportedStatementError(f"KAP disclosure {entry.identifier} has unresolved report metadata")
        metadata = snapshot.report_metadata
        if not _matches(metadata, entry):
            raise UnsupportedStatementError(f"KAP disclosure {entry.identifier} export disagrees with discovery metadata")
        roles = [statement.role_raw for statement in snapshot.statements]
        if any(sum(role in supported for role in roles) != 1 for supported in _COMPANY_ROLES.values()):
            raise UnsupportedStatementError(f"KAP disclosure {entry.identifier} lacks the four supported statements")
        identity = metadata.report_ref.report_id
        with catalog._transaction() as db:
            existing = db.execute("""
                SELECT execution_id FROM kap_filing_versions
                WHERE ticker = ? AND disclosure = ? AND report_id = ?
            """, (self.ticker, entry.identifier, identity)).fetchone()
        execution = existing[0] if existing else str(uuid4())
        if not existing:
            catalog.store_metadata(_read_uuid(execution), run)
        with catalog._transaction(write=True) as db:
            db.execute("""
                INSERT INTO kap_filing_versions VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(ticker, disclosure, report_id) DO UPDATE SET checked = excluded.checked
                WHERE kap_filing_versions.checked < excluded.checked
            """, (self.ticker, entry.identifier, identity, execution, checked))
            execution, = db.execute("""
                SELECT execution_id FROM kap_filing_versions
                WHERE ticker = ? AND disclosure = ? AND report_id = ?
            """, (self.ticker, entry.identifier, identity)).fetchone()
        return execution

    @staticmethod
    def _records(catalog: SQLiteSourceCatalog, executions: list[str]) -> list[CatalogFiling]:
        with catalog._transaction() as db:
            records = {}
            for execution in dict.fromkeys(executions):
                key = _read_uuid(execution)
                binding = _read_metadata_binding(db, key)
                if binding is None or binding.run.interpretation is None:
                    raise CatalogIntegrityError("KAP cache entry lacks an admitted metadata execution")
                records[execution] = CatalogFiling(catalog, key, binding.run.interpretation, binding)
            # Preserve multiplicity for discovery's duplicate-identity check.
            return [records[execution] for execution in executions]
