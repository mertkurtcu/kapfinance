"""File-at-a-time admission of local KAP reports into private catalogs."""

from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
from typing import Iterator, Literal, Optional, Tuple
from uuid import uuid4

from ._catalog import (
    CatalogError, CatalogIntegrityError, DocumentCollisionError, _record_source_conflict, _store_source,
)
from ._catalog_interpretations import (
    CatalogConflict, CatalogConflictError, SQLiteCatalog, _key, _read_enumeration_binding,
    _read_metadata_binding, _read_uuid, _record_conflict,
)
from ._local_archive import _linked, read_local_runs
from ._query_contracts import CompanyError
from .capture import CaptureCollisionError
from .diagnostics import IssueCode, SourceIngestionError
from .enumeration import EnumerationRun
from .metadata import MetadataInterpretation, MetadataRun
from .source import IngestedSource


class CatalogWriteError(CompanyError):
    """A catalog cannot be created or opened for the requested write."""


@dataclass(frozen=True)
class ImportItem:
    """One input outcome. Only admitted filings carry a metadata execution ID."""

    path: Path
    status: Literal["imported", "unchanged", "unsupported", "conflicting", "failed"]
    report_id: Optional[str] = None
    capture_id: Optional[str] = None
    metadata_execution_id: Optional[str] = None
    code: Optional[str] = None
    message: Optional[str] = None


@dataclass(frozen=True)
class ImportResult:
    """Lightweight outcomes for one file or a directory, without source payloads."""

    items: Tuple[ImportItem, ...]

    @property
    def discovered(self) -> int:
        return len(self.items)

    @property
    def imported(self) -> int:
        return sum(item.status == "imported" for item in self.items)

    @property
    def unchanged(self) -> int:
        return sum(item.status == "unchanged" for item in self.items)

    @property
    def unsupported(self) -> int:
        return sum(item.status == "unsupported" for item in self.items)

    @property
    def conflicting(self) -> int:
        return sum(item.status == "conflicting" for item in self.items)

    @property
    def failed(self) -> int:
        return sum(item.status == "failed" for item in self.items)

    @property
    def issues(self) -> Tuple[ImportItem, ...]:
        """Return only inputs that could not be admitted."""
        return tuple(item for item in self.items if item.status not in ("imported", "unchanged"))


def create_catalog(path: Path) -> None:
    """Initialize privately, then publish exclusively on the same filesystem."""
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".kapfinance-", suffix=".sqlite",
                                     delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        SQLiteCatalog(staged)
        if os.name == "nt":
            staged.rename(path)  # Windows rename refuses an existing destination.
        else:
            os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _previous(
    db: sqlite3.Connection, path: Path, source: IngestedSource, scan: EnumerationRun,
    snapshot: MetadataInterpretation,
) -> Optional[ImportItem]:
    """Check the admitted chain and exact bytes before treating a location as unchanged."""
    rows = db.execute("""
        SELECT execution_id FROM metadata_runs WHERE snapshot_key = ? ORDER BY execution_id
    """, (_key(snapshot.snapshot_key),))
    for (execution,) in rows:
        binding = _read_metadata_binding(db, _read_uuid(execution))
        if binding is None:
            raise CatalogIntegrityError("Missing metadata execution")
        if binding.source.location.location_key != source.location.location_key:
            continue
        if binding.source.raw_bytes != source.raw_bytes:
            raise DocumentCollisionError("Different bytes for the same document digest")
        if binding.run.interpretation != snapshot or binding.enumeration != scan.interpretation:
            # Admission distinguishes incompatible interpretations from invalid storage.
            continue
        capture = str(binding.source.capture.capture_id)
        row = db.execute("""
            SELECT execution_id FROM enumeration_runs WHERE capture_id = ? AND interpretation_key = ?
            LIMIT 1
        """, (capture, _key(scan.interpretation.interpretation_key))).fetchone()
        if row is None:
            raise CatalogIntegrityError("Missing enumeration execution for a prior import")
        verified = _read_enumeration_binding(db, _read_uuid(row[0]))
        if verified is None or verified[0].interpretation != binding.enumeration or verified[1] != binding.source:
            raise CatalogIntegrityError("Inconsistent prior import")
        return ImportItem(path, "unchanged", snapshot.report_metadata.report_ref.report_id, capture, execution)
    return None


def _admit(
    writer: SQLiteCatalog, path: Path, source: IngestedSource, scan: EnumerationRun, run: MetadataRun,
) -> ImportItem:
    """Serialize deduplication and admission. Only rejection evidence survives a conflict."""
    snapshot = run.interpretation
    assert snapshot is not None
    report_id = snapshot.report_metadata.report_ref.report_id
    capture = str(source.capture.capture_id)
    scan_id, metadata_id = uuid4(), uuid4()
    with writer._transaction(write=True) as db:
        db.execute("SAVEPOINT local_report")
        stage = "enumeration"
        try:
            previous = _previous(db, path, source, scan, snapshot)
            if previous is not None:
                return previous
            _store_source(db, source)
            writer._store_enumeration(db, scan_id, scan)
            stage = "metadata"
            writer._store_metadata(db, metadata_id, run, snapshot.config)
        except (CaptureCollisionError, DocumentCollisionError, CatalogConflictError) as exc:
            db.execute("ROLLBACK TO local_report")
            reason = type(exc).__name__
            if isinstance(exc, CatalogConflictError):
                reason = exc.reason
                metadata = stage == "metadata"
                _record_conflict(db, CatalogConflict(
                    stage, metadata_id if metadata else scan_id, reason, str(exc),
                    run.to_json() if metadata else scan.to_json(), snapshot.config.to_json() if metadata else None,
                    exc.established_json, exc.established_config_json,
                ))
            _record_source_conflict(db, source, reason)
            return ImportItem(path, "conflicting", report_id, capture, code=reason, message=str(exc))
        # The surrounding transaction commits the savepoint on normal return.
        # An interruption or database error must propagate to its rollback.
    return ImportItem(path, "imported", report_id, capture, str(metadata_id))


def _failed(path: Path, exc: Exception) -> ImportItem:
    return ImportItem(path, "failed", code=type(exc).__name__, message=str(exc))


def _import_one(writer: SQLiteCatalog, path: Path) -> ImportItem:
    """Reject invalid inputs before the write transaction and isolate per-file errors."""
    try:
        source, scan, run = read_local_runs(path)
    except SourceIngestionError as exc:
        code = exc.diagnostic.code
        unsupported = code in (IssueCode.EMPTY_SOURCE, IssueCode.RESOURCE_LIMIT_EXCEEDED)
        return ImportItem(path, "unsupported" if unsupported else "failed",
                          code=code.value, message=exc.diagnostic.message)
    except OSError as exc:
        return _failed(path, exc)
    except ValueError as exc:
        return ImportItem(path, "unsupported", code="unsupported_report", message=str(exc))
    try:
        return _admit(writer, path, source, scan, run)
    except (CatalogError, sqlite3.Error, OSError, ValueError) as exc:
        return _failed(path, exc)


def _walk(writer: SQLiteCatalog, root: Path, catalog: Path) -> Iterator[ImportItem]:
    """Visit local XLS files in stable order without traversing directory links."""
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            if _linked(directory.lstat()):
                raise OSError(f"Linked directory is not a local archive root: {directory}")
            entries = sorted(directory.iterdir(), key=lambda entry: entry.name)
        except OSError as exc:
            yield _failed(directory, exc)
            continue
        children = []
        for entry in entries:
            try:
                info = entry.lstat()
                if _linked(info):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    children.append(entry)
                elif stat.S_ISREG(info.st_mode) and entry.suffix.lower() == ".xls" and entry != catalog:
                    yield _import_one(writer, entry)
            except OSError as exc:
                yield _failed(entry, exc)
        pending.extend(reversed(children))


def import_local(catalog: Path, path: Path, *, directory: bool) -> ImportResult:
    """Open an existing catalog without creating or upgrading it on a retry."""
    try:
        writer = SQLiteCatalog(catalog, initialize=False)
    except (CatalogError, sqlite3.Error, OSError) as exc:
        raise CatalogWriteError(f"Cannot write to catalog {catalog}: {exc}") from exc
    if directory:
        return ImportResult(tuple(_walk(writer, path, catalog)))
    return ImportResult((_import_one(writer, path),))
