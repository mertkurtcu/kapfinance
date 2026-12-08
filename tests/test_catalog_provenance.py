"""Portable 04C provenance, historical replay and SQLite recovery regressions."""

from contextlib import closing
from dataclasses import replace
import sqlite3
import subprocess
import sys
from uuid import UUID, uuid4

import pytest

from kapfinance._catalog import (CatalogIntegrityError, CatalogSchemaError, _APPLICATION_ID,
                                 _create_source_schema, _store_source)
from kapfinance._catalog_interpretations import CatalogConflictError, SQLiteCatalog
from kapfinance._catalog_provenance import UntrustedManifest, sha, wire
from kapfinance._catalog_schema import add_interpretation_schema
from kapfinance.enumeration import ParserProfile, enumerate_source
from kapfinance.metadata import MetadataConfig, extract_metadata

from test_metadata_resolution import fixture
from test_report_enumeration import source


def _portable():
    """Build the same synthetic v1 portable population as 04C."""
    raw = fixture()
    first, second = (source(raw, "TEST_0042_2025_4.xls") for _ in range(2))
    stamp = "2026-01-01T00:00:00+00:00"
    captures = [{"operation": str(uuid4()), "capture_wire": item.capture.to_json(),
                 "created_at": stamp, "provenance": "new_local_capture"} for item in (first, second)]
    enumeration = enumerate_source(first).interpretation
    runs = []
    for stage in ("enumeration", "metadata"):
        for item in (first, second, second):
            config = MetadataConfig() if stage == "metadata" else None
            run = enumerate_source(item) if config is None else extract_metadata(item, enumeration, config=config)
            runs.append({"stage": stage, "execution": str(uuid4()), "operation": str(uuid4()),
                         "wire": run.to_json(), "attempt_config": None if config is None else config.to_json(),
                         "started_at": stamp, "verified_at": stamp, "provenance": "new_local_execution",
                         "source_verification": "ACTUAL_MATCHING_PROFILE_REPLAY"})
    content = wire({"position": 0, "source_document": first.document.to_json(),
                    "source_binding": {"sha256": first.document.sha256, "size_bytes": len(raw)},
                    "captures": captures, "runs": runs})
    path = "documents/000.json"
    manifest = wire({"type": "KapfinancePrivateProfileExportResearch", "version": 1, "kind": "synthetic",
                     "created_at": stamp, "document_count": 1, "profile": enumeration.parser_profile.to_json(),
                     "files": [{"path": path, "bytes": len(content), "sha256": sha(content)}]})
    return (first, second), runs, (manifest, path, content, raw)


def test_external_historical_profile_and_native_versions_coexist(tmp_path, monkeypatch):
    historical_profile = replace(ParserProfile.current(), python_version=(3, 9, 0))
    with monkeypatch.context() as patch:
        patch.setattr(ParserProfile, "current", staticmethod(lambda: historical_profile))
        captures, runs, payload = _portable()
    first = captures[0]
    database = tmp_path / "catalog.sqlite"
    with pytest.raises(UntrustedManifest):
        SQLiteCatalog(database).import_document(*payload)
    anchors = [sha(payload[0])]
    catalog = SQLiteCatalog(database, trusted_manifests=anchors)
    assert catalog.import_document(*payload) is True
    assert catalog.import_document(*payload) is False
    for original in runs:
        execution_id = UUID(original["execution"])
        assert catalog.replay_execution(original["stage"], execution_id) == "PROFILE_UNAVAILABLE"
        getter = catalog.get_enumeration_run if original["stage"] == "enumeration" else catalog.get_metadata_run
        stored = getter(execution_id)
        assert (stored if original["stage"] == "enumeration" else stored[0]).to_json() == original["wire"]
        evidence = catalog.get_external_evidence(UUID(original["operation"]))
        assert (evidence.kind, evidence.manifest, evidence.path, evidence.content) == ("operation", *payload[:3])

    native_run = enumerate_source(first)
    local_enum, local_meta = uuid4(), uuid4()
    catalog.store_enumeration(local_enum, native_run)
    catalog.store_metadata(local_meta, extract_metadata(first, native_run.interpretation))
    assert catalog.replay_execution("enumeration", local_enum) == "VERIFIED"
    assert catalog.replay_execution("metadata", local_meta) == "VERIFIED"
    with pytest.raises(UntrustedManifest):
        SQLiteCatalog(database).get_external_evidence(first.capture.capture_id)
    backup = tmp_path / "backup.sqlite"
    catalog.backup(backup)
    restored = SQLiteCatalog(backup, trusted_manifests=anchors)
    restored.audit()
    assert restored.get_source(first.capture.capture_id) == first
    assert restored.get_external_evidence(first.capture.capture_id).manifest == payload[0]
    with pytest.raises(FileExistsError):
        catalog.backup(backup)
    with pytest.raises(FileExistsError):
        catalog.backup(database)


def test_external_group_collision_retains_exact_evidence_without_partial_admission(tmp_path):
    (first, second), runs, payload = _portable()
    database = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(database, trusted_manifests=[sha(payload[0])])
    existing = replace(second, capture=replace(second.capture, provenance="different provenance"))
    catalog.store_source(existing)
    for _ in range(2):
        with pytest.raises(CatalogConflictError, match="Conflicting immutable capture"):
            catalog.import_document(*payload)
    assert catalog.get_source(first.capture.capture_id) is None
    assert catalog.get_source(second.capture.capture_id) == existing
    assert catalog.get_enumeration_run(UUID(runs[0]["execution"])) is None
    rejected, = catalog.get_external_conflicts()
    assert (rejected.manifest, rejected.path, rejected.content, rejected.raw_bytes) == payload
    assert rejected.established_json == existing.capture.to_json()
    catalog.backup(tmp_path / "rejected.sqlite")
    assert SQLiteCatalog(tmp_path / "rejected.sqlite").get_external_conflicts() == (rejected,)


def test_matching_profile_import_replays_and_detects_changed_portable_proof(tmp_path):
    captures, runs, payload = _portable()
    database = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(database, trusted_manifests=[sha(payload[0])])
    assert catalog.import_document(*payload)
    metadata_id = UUID(runs[-1]["execution"])
    assert catalog.replay_execution("metadata", metadata_id) == "VERIFIED"
    with pytest.raises(UntrustedManifest):
        SQLiteCatalog(database).get_metadata_run(metadata_id)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("DROP TRIGGER external_documents_no_update")
        connection.execute("UPDATE external_documents SET content = ?", (b"{}",))
    with pytest.raises(CatalogIntegrityError, match="Invalid stored portable proof"):
        catalog.get_external_evidence(captures[0].capture.capture_id)
    with pytest.raises(CatalogIntegrityError, match="Invalid stored portable proof"):
        catalog.get_metadata_run(metadata_id)


def test_backup_refuses_corrupt_internal_file_and_cleans_temporary_copy(tmp_path):
    database, backup = tmp_path / "catalog.sqlite", tmp_path / "backup.sqlite"
    catalog = SQLiteCatalog(database)
    captured = source(fixture())
    catalog.store_source(captured)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("DROP TRIGGER source_documents_no_update")
        connection.execute("UPDATE source_documents SET raw_bytes = ?", (b"wrong",))
    with pytest.raises(CatalogIntegrityError, match="digest mismatch"):
        catalog.backup(backup)
    assert not backup.exists()
    assert not list(tmp_path.glob(".kapfinance-*"))


def test_backup_refuses_a_truncated_live_database(tmp_path):
    database, backup = tmp_path / "catalog.sqlite", tmp_path / "backup.sqlite"
    catalog = SQLiteCatalog(database)
    catalog.store_source(source(fixture()))
    database.write_bytes(b"")

    with pytest.raises(CatalogSchemaError):
        catalog.backup(backup)
    assert database.read_bytes() == b""
    assert not backup.exists()


def test_schema_v2_reopens_and_recovers_after_an_interrupted_writer(tmp_path):
    database = tmp_path / "catalog.sqlite"
    captured = source(fixture())
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        _create_source_schema(connection)
        add_interpretation_schema(connection)
        connection.execute("PRAGMA user_version = 2")
        _store_source(connection, captured)
    catalog = SQLiteCatalog(database)
    subprocess.run([sys.executable, "-B", "-c", """
import os, sqlite3, sys
connection = sqlite3.connect(sys.argv[1], isolation_level=None)
connection.execute('PRAGMA cache_size = 4')
connection.execute('BEGIN IMMEDIATE')
connection.execute('INSERT INTO source_documents VALUES (?, ?)', ('uncommitted', bytes(2**20)))
os._exit(0)
""", str(database)], check=True, timeout=15)
    reopened = SQLiteCatalog(database)
    assert reopened.get_source(captured.capture.capture_id) == captured
    reopened.audit()
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT count(*) FROM source_documents").fetchone() == (1,)
    assert catalog.get_source(captured.capture.capture_id) == captured


def test_rejects_04c_database_layout_even_with_the_same_application_id(tmp_path):
    database = tmp_path / "04c.sqlite"
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("CREATE TABLE records (payload BLOB)")
        connection.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
        connection.execute("PRAGMA user_version = 1")
    with pytest.raises(CatalogSchemaError, match="legacy catalog layout"):
        SQLiteCatalog(database)
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (1,)
        assert connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall() == [
            ("records",)
        ]
