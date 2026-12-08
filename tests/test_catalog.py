"""Durability, replay, and integrity checks for the internal SQLite catalog."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
import sqlite3
from threading import Barrier
from uuid import uuid4

import pytest

from kapfinance._catalog import (CatalogIntegrityError, CatalogSchemaError,
                                 DocumentCollisionError, SQLiteSourceCatalog)
from kapfinance.capture import CaptureCollisionError
from kapfinance.source import SourceDescriptor, ingest_bytes


def _source(raw=b"\xff\x00\r\n", **options):
    return ingest_bytes(raw, source=SourceDescriptor("test", "archive_member", "sample.xls",
                                                     "sample.xls", member_occurrence=0),
                        **options)


def _counts(path):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("""
            SELECT (SELECT COUNT(*) FROM source_documents),
                   (SELECT COUNT(*) FROM source_captures)
        """).fetchone()


@pytest.mark.parametrize("raw", [b"\xff\x00\r\n", b""])
def test_initialize_reopen_and_replay_exact_source(tmp_path, raw):
    path = tmp_path / "catalog #1.sqlite"
    catalog = SQLiteSourceCatalog(path)
    source = _source(raw, retrieved_at=datetime(2026, 12, 7, tzinfo=timezone.utc),
                     provenance="Synthetic fixture")
    source = replace(source, document=replace(source.document, detected_media_type="test/\u0131"))
    assert catalog.get_source(uuid4()) is None
    assert catalog.store_source(source) is True

    reopened = SQLiteSourceCatalog(path)
    assert reopened.get_source(source.capture.capture_id) == source
    assert reopened.store_source(source) is False
    assert _counts(path) == (1, 1)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (3,)
        assert connection.execute("SELECT typeof(raw_bytes), raw_bytes FROM source_documents"
                                  ).fetchone() == ("blob", raw)
        assert connection.execute("SELECT capture_json FROM source_captures"
                                  ).fetchone() == (source.capture.to_json(),)


def test_preserve_independent_captures_and_historical_bytes(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteSourceCatalog(path)
    first, second, revised = _source(), _source(), _source(b"revised")
    assert first.location == second.location
    assert first.location.retrieved_at is None
    for source in (first, second, revised):
        assert catalog.store_source(source) is True
    assert _counts(path) == (2, 3)
    for source in (first, second, revised):
        assert catalog.get_source(source.capture.capture_id) == source


@pytest.mark.parametrize("change", ["capture", "bytes", "document"])
def test_conflicting_retry_preserves_committed_source(tmp_path, change):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteSourceCatalog(path)
    source = _source()
    capture_id = source.capture.capture_id
    if change == "capture":
        conflict = _source(capture_id=capture_id, provenance="Different provenance")
    elif change == "bytes":
        conflict = _source(b"different bytes", capture_id=capture_id)
    else:
        conflict = replace(source, document=replace(source.document, detected_media_type="text/html"))

    catalog.store_source(source)
    with pytest.raises(CaptureCollisionError):
        catalog.store_source(conflict)
    with pytest.raises(CaptureCollisionError):
        catalog.store_source(conflict)
    assert catalog.get_source(capture_id) == source
    assert SQLiteSourceCatalog(path).get_source_conflicts(capture_id) == (conflict,)
    assert _counts(path) == (1, 1)


def test_conflicting_document_bytes_are_detected_and_stored_bytes_validated(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteSourceCatalog(path)
    source = _source()
    catalog.store_source(source)
    # Simulate out-of-band corruption without requiring a real SHA-256 collision.
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DROP TRIGGER source_documents_no_update")
        connection.execute("UPDATE source_documents SET raw_bytes = ?", (b"bad!",))
    with pytest.raises(DocumentCollisionError):
        catalog.store_source(_source())
    with pytest.raises(CatalogIntegrityError):
        catalog.get_source(source.capture.capture_id)
    assert _counts(path) == (1, 1)


def test_capture_insert_failure_rolls_back_new_document(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteSourceCatalog(path)
    source = _source()
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("""
            CREATE TRIGGER fail_capture BEFORE INSERT ON source_captures
            BEGIN SELECT RAISE(ABORT, 'test capture insert failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="test capture insert failure"):
        catalog.store_source(source)
    assert _counts(path) == (0, 0)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DROP TRIGGER fail_capture")
    assert catalog.store_source(source) is True
    assert catalog.get_source(source.capture.capture_id) == source


@pytest.mark.parametrize("table, key", [("source_documents", "sha256"),
                                       ("source_captures", "capture_id")])
def test_sqlite_rejects_mutations_and_replacement(tmp_path, table, key):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteSourceCatalog(path)
    source = _source()
    catalog.store_source(source)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA recursive_triggers = OFF")
        for sql in (f"UPDATE {table} SET {key} = {key}", f"DELETE FROM {table}",
                    f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}"):
            with pytest.raises(sqlite3.IntegrityError, match="immutable"), connection:
                connection.execute(sql)
    assert catalog.get_source(source.capture.capture_id) == source


def test_concurrent_initialization_and_replay(tmp_path):
    path = tmp_path / "catalog.sqlite"
    source, independent = _source(), _source()

    def store(record):
        return SQLiteSourceCatalog(path).store_source(record)

    with ThreadPoolExecutor(max_workers=4) as pool:
        inserted = list(pool.map(store, [source, source, independent, source]))
    assert inserted[2] is True
    assert inserted.count(True) == 2
    assert _counts(path) == (1, 2)


def test_concurrent_conflict_leaves_only_the_winning_document(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteSourceCatalog(path)
    capture_id = uuid4()
    sources = [_source(raw, capture_id=capture_id) for raw in (b"first", b"second")]
    ready = Barrier(2)

    def store(record):
        ready.wait(timeout=5)
        try:
            return catalog.store_source(record)
        except CaptureCollisionError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        inserted = list(pool.map(store, sources))
    assert inserted.count(True) == 1
    assert inserted.count("conflict") == 1
    assert catalog.get_source(capture_id) == sources[inserted.index(True)]
    assert _counts(path) == (1, 1)


def test_refuses_unknown_schema_without_modifying_database(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteSourceCatalog(path)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA user_version = 4")
    with pytest.raises(CatalogSchemaError, match="schema 4"):
        SQLiteSourceCatalog(path)
    with pytest.raises(CatalogSchemaError, match="schema 4"):
        catalog.get_source(uuid4())
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (4,)


def test_refuses_unrelated_unversioned_database(tmp_path):
    path = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE other (value INTEGER)")
        connection.execute("INSERT INTO other VALUES (42)")
    with pytest.raises(CatalogSchemaError):
        SQLiteSourceCatalog(path)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("SELECT value FROM other").fetchone() == (42,)
        assert connection.execute("PRAGMA application_id").fetchone() == (0,)
