"""Internal SQLite persistence for exact source bytes and immutable captures."""

from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Iterator, Optional, Union
from uuid import UUID

from .capture import CaptureEvent, _validate_capture_id
from .models import SourceDocument
from .source import IngestedSource, assert_source_compatible

_APPLICATION_ID = 0x4B415046  # KAPF
_SCHEMA_VERSION = 1


class CatalogError(RuntimeError):
    """Base error for catalog-specific failures."""


class CatalogSchemaError(CatalogError):
    """The database belongs to another application or has an unsupported schema."""


class CatalogIntegrityError(CatalogError):
    """A stored capture, document, or byte payload failed validation."""


class DocumentCollisionError(CatalogIntegrityError):
    """Different byte payloads claim the same document digest."""


def _create_schema(connection: sqlite3.Connection) -> None:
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
    for table, key in (("source_documents", "sha256"), ("source_captures", "capture_id")):
        for operation in ("UPDATE", "DELETE"):
            connection.execute(f"""
                CREATE TRIGGER {table}_no_{operation.lower()}
                BEFORE {operation} ON {table}
                BEGIN SELECT RAISE(ABORT, 'Catalog rows are immutable'); END
            """)
        # REPLACE can bypass DELETE triggers when recursive triggers are disabled.
        connection.execute(f"""
            CREATE TRIGGER {table}_no_replace
            BEFORE INSERT ON {table}
            WHEN EXISTS (SELECT 1 FROM {table} WHERE {key} = NEW.{key})
            BEGIN SELECT RAISE(ABORT, 'Catalog rows are immutable'); END
        """)
    connection.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
    connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")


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

    def __init__(self, path: Union[str, Path]) -> None:
        self._uri = Path(path).resolve().as_uri()
        with self._transaction(write=True, initialize=True):
            pass

    @contextmanager
    def _transaction(self, *, write: bool = False,
                     initialize: bool = False) -> Iterator[sqlite3.Connection]:
        mode = "rwc" if initialize else "rw" if write else "ro"
        with closing(sqlite3.connect(f"{self._uri}?mode={mode}", uri=True,
                                     isolation_level=None)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            application_id, = connection.execute("PRAGMA application_id").fetchone()
            version, = connection.execute("PRAGMA user_version").fetchone()
            header = (application_id, version)
            if header != (_APPLICATION_ID, _SCHEMA_VERSION):
                if (not initialize or header != (0, 0)
                        or connection.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()):
                    raise CatalogSchemaError(
                        f"Unsupported catalog application ID {application_id} or schema {version}")
                _create_schema(connection)
            yield connection

    def store_source(self, source: IngestedSource) -> bool:
        """Insert a capture atomically. Return False for an identical replay.

        Reusing a capture ID with different content raises CaptureCollisionError.
        A digest claimed by different bytes raises DocumentCollisionError.
        """
        if type(source) is not IngestedSource:
            raise TypeError("Expected an IngestedSource record")
        with self._transaction(write=True) as connection:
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

            # Preserve per-capture media type evidence and escape all non-ASCII text.
            document_json = json.dumps(json.loads(source.document.to_json()), ensure_ascii=True,
                                       separators=(",", ":"))
            connection.execute("""
                INSERT INTO source_captures (capture_id, document_sha256, document_json, capture_json)
                VALUES (?, ?, ?, ?)
            """, (str(source.capture.capture_id), digest, document_json, source.capture.to_json()))
            return True

    def get_source(self, capture_id: UUID) -> Optional[IngestedSource]:
        """Retrieve a capture and validate its exact bytes, or return None if absent."""
        _validate_capture_id(capture_id)
        with self._transaction() as connection:
            return _load_source(connection, capture_id)
