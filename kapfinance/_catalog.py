"""Internal SQLite persistence for exact source bytes and immutable captures."""

from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Iterator, Optional, Tuple, Union
from uuid import UUID

from ._catalog_schema import (
    INTERPRETATION_KEYS, PROVENANCE_KEYS, SOURCE_KEYS, add_interpretation_schema,
    add_provenance_schema, add_query_indexes, make_immutable,
)
from ._query_contracts import DataUnavailableError
from .capture import CaptureCollisionError, CaptureEvent, _validate_capture_id
from .models import SourceDocument
from .source import IngestedSource, assert_source_compatible

_APPLICATION_ID = 0x4B415046  # KAPF
_SCHEMA_VERSION = 3


class CatalogError(RuntimeError):
    """Base error for catalog-specific failures."""


class CatalogSchemaError(CatalogError):
    """The database belongs to another application or has an unsupported schema."""


class CatalogIntegrityError(CatalogError, DataUnavailableError):
    """A stored capture, document, or byte payload failed validation."""


class DocumentCollisionError(CatalogIntegrityError):
    """Different byte payloads claim the same document digest."""


def _create_source_schema(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE source_documents (
            sha256 TEXT NOT NULL PRIMARY KEY,
            raw_bytes BLOB NOT NULL CHECK (typeof(raw_bytes) = 'blob')
        )
    """)
    connection.execute("""
        CREATE TABLE source_captures (
            capture_id TEXT NOT NULL PRIMARY KEY,
            document_sha256 TEXT NOT NULL REFERENCES source_documents(sha256),
            document_json TEXT NOT NULL,
            capture_json TEXT NOT NULL
        )
    """)
    for table, key in SOURCE_KEYS.items():
        make_immutable(connection, table, key)
    connection.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
    connection.execute("PRAGMA user_version = 1")


def _load_source(connection: sqlite3.Connection,
                 capture_id: UUID) -> Optional[IngestedSource]:
    row = connection.execute("""
        SELECT c.document_sha256, c.document_json, c.capture_json, d.raw_bytes
        FROM source_captures AS c
        LEFT JOIN source_documents AS d ON d.sha256 = c.document_sha256
        WHERE c.capture_id = ?
    """, (str(capture_id),)).fetchone()
    if row is None:
        return None

    digest, document_json, capture_json, raw_bytes = row
    try:
        document = SourceDocument.from_json(document_json)
        capture = CaptureEvent.from_json(capture_json)
        if (document.sha256 != digest or capture.capture_id != capture_id
                or capture.to_json() != capture_json):
            raise ValueError("Stored identities or capture serialization disagree")
        return IngestedSource(document, capture, raw_bytes)
    except (ValueError, TypeError, RecursionError) as exc:
        raise CatalogIntegrityError(f"Invalid stored source for capture {capture_id}") from exc


class SQLiteSourceCatalog:
    """Store sources in a trusted local database using one transaction per call."""

    def __init__(self, path: Union[str, Path], *, read_only: bool = False, initialize: bool = True) -> None:
        self._uri = Path(path).resolve().as_uri()
        self._read_only = read_only
        with self._transaction(write=not read_only, initialize=initialize and not read_only) as connection:
            if not initialize and not _is_local_schema(connection, _SCHEMA_VERSION):
                raise CatalogSchemaError("Incomplete Kapfinance catalog schema")

    @contextmanager
    def _transaction(self, *, write: bool = False,
                     initialize: bool = False) -> Iterator[sqlite3.Connection]:
        if self._read_only and (write or initialize):
            raise CatalogError("Catalog is open for read-only access")
        mode = "rwc" if initialize else "rw" if write else "ro"
        with closing(sqlite3.connect(f"{self._uri}?mode={mode}", uri=True,
                                     isolation_level=None)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            application_id, = connection.execute("PRAGMA application_id").fetchone()
            version, = connection.execute("PRAGMA user_version").fetchone()
            header = (application_id, version)
            if header != (_APPLICATION_ID, _SCHEMA_VERSION):
                if initialize and header == (0, 0) and connection.execute(
                        "SELECT name FROM sqlite_master LIMIT 1").fetchone() is None:
                    _create_source_schema(connection)
                    version = 1
                elif not initialize or application_id != _APPLICATION_ID or version not in (1, 2):
                    raise CatalogSchemaError(
                        f"Unsupported catalog application ID {application_id} or schema {version}")
                if not _is_local_schema(connection, version):
                    raise CatalogSchemaError("Unsupported legacy catalog layout")
                if version == 1:
                    add_interpretation_schema(connection)
                add_provenance_schema(connection)
                connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
            if initialize:
                add_query_indexes(connection)
            yield connection

    def store_source(self, source: IngestedSource) -> bool:
        """Insert a capture atomically. Return False for an identical replay.

        Reusing a capture ID with different content raises CaptureCollisionError.
        A digest claimed by different bytes raises DocumentCollisionError.
        """
        if type(source) is not IngestedSource:
            raise TypeError("Expected an IngestedSource record")
        rejection = None
        with self._transaction(write=True) as connection:
            try:
                return _store_source(connection, source)
            except (CaptureCollisionError, DocumentCollisionError) as exc:
                # Both identity checks reject before any accepted row is inserted.
                _record_source_conflict(connection, source, type(exc).__name__)
                rejection = exc
        raise rejection

    def get_source_conflicts(self, capture_id: UUID) -> Tuple[IngestedSource, ...]:
        """Retrieve exact rejected source requests claiming a capture ID."""
        _validate_capture_id(capture_id)
        with self._transaction() as connection:
            rows = connection.execute("""
                SELECT * FROM source_conflicts WHERE capture_id = ? ORDER BY evidence_id
            """, (str(capture_id),))
            return tuple(_read_source_conflict(row) for row in rows)

    def get_source(self, capture_id: UUID) -> Optional[IngestedSource]:
        """Retrieve a capture and validate its exact bytes, or return None if absent."""
        _validate_capture_id(capture_id)
        with self._transaction() as connection:
            return _load_source(connection, capture_id)


def _store_source(connection: sqlite3.Connection, source: IngestedSource) -> bool:
    existing = _load_source(connection, source.capture.capture_id)
    if existing is not None:
        assert_source_compatible(existing, source)
        return False

    digest = source.document.sha256
    row = connection.execute(
        "SELECT raw_bytes FROM source_documents WHERE sha256 = ?", (digest,)
    ).fetchone()
    if row is None:
        connection.execute("INSERT INTO source_documents (sha256, raw_bytes) VALUES (?, ?)",
                           (digest, source.raw_bytes))
    elif row[0] != source.raw_bytes:
        raise DocumentCollisionError(f"Different bytes for document {digest}")

    connection.execute("""
        INSERT INTO source_captures (capture_id, document_sha256, document_json, capture_json)
        VALUES (?, ?, ?, ?)
    """, (str(source.capture.capture_id), digest, _document_json(source.document), source.capture.to_json()))
    return True


def _document_json(document: SourceDocument) -> str:
    return json.dumps(json.loads(document.to_json()), ensure_ascii=True, separators=(",", ":"))


def _is_local_schema(connection: sqlite3.Connection, version: int) -> bool:
    expected = set(SOURCE_KEYS)
    if version >= 2:
        expected.update(INTERPRETATION_KEYS)
    if version == 3:
        expected.update(PROVENANCE_KEYS)
    actual = {name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return expected <= actual


def _record_source_conflict(connection: sqlite3.Connection, source: IngestedSource, reason: str) -> None:
    """Retain a rejected capture and its exact bytes outside the admitted tables."""
    values = (str(source.capture.capture_id), _document_json(source.document),
              source.capture.to_json(), source.raw_bytes, reason)
    evidence_id = _source_conflict_id(*values)
    previous = connection.execute("""
        SELECT capture_id, document_json, capture_json, raw_bytes, reason
        FROM source_conflicts WHERE evidence_id = ?
    """, (evidence_id,)).fetchone()
    if previous is None:
        connection.execute("INSERT INTO source_conflicts VALUES (?, ?, ?, ?, ?, ?)",
                           (evidence_id, *values))
    elif previous != values:
        raise CatalogIntegrityError("Source conflict evidence identity collision")


def _source_conflict_id(capture_id: str, document_json: str, capture_json: str,
                        raw: bytes, reason: str) -> str:
    parts = (capture_id, document_json, capture_json, sha256(raw).hexdigest(), reason)
    return sha256(json.dumps(parts, ensure_ascii=True).encode("ascii")).hexdigest()


def _read_source_conflict(row: tuple) -> IngestedSource:
    evidence_id, capture_id, document_json, capture_json, raw, reason = row
    try:
        capture = CaptureEvent.from_json(capture_json)
        if (str(capture.capture_id) != capture_id
                or _source_conflict_id(capture_id, document_json, capture_json, raw, reason) != evidence_id):
            raise ValueError("Source conflict identity mismatch")
        return IngestedSource(SourceDocument.from_json(document_json), capture, raw)
    except (ValueError, TypeError, RecursionError) as exc:
        raise CatalogIntegrityError("Invalid stored source conflict") from exc
