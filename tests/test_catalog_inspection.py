"""Read-only collection inspection, corruption detection and recovery with synthetic inputs."""

from contextlib import closing
from dataclasses import FrozenInstanceError
import os
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import UUID, uuid4

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import _catalog_import, _catalog_interpretations, _company_catalog
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance._catalog_provenance import sha
from test_catalog_provenance import _portable
from test_catalog_queries import _trace_reads
from test_company import admit, balance
from test_report_enumeration import source
from test_wide import _q3


NAME = "TEST_0042_2025_4.xls"


@pytest.fixture
def populated(tmp_path: Path) -> kf.Catalog:
    writer = kf.Catalog.create(tmp_path / "history #1.sqlite")
    path = tmp_path / NAME
    path.write_bytes(balance())
    assert writer.import_file(path).imported == 1
    return kf.Catalog.open(writer.path)


def test_empty_and_capture_only_catalogs(tmp_path: Path) -> None:
    catalog = kf.Catalog.create(tmp_path / "empty.sqlite")
    assert {"CatalogSummary", "CatalogIntegrityError"} <= set(kf.__all__)
    summary = catalog.summary()
    assert isinstance(summary, kf.CatalogSummary) and summary.schema_version == 3
    assert summary.documents == summary.captures == summary.reports == summary.source_bytes == 0
    assert summary.conflicts == summary.ambiguous_reports == 0
    assert summary.periods == summary.tickers == ()
    with pytest.raises(FrozenInstanceError):
        summary.reports = 42
    assert catalog.audit() == summary
    SQLiteCatalog(catalog.path).store_source(source(balance()))
    captured = catalog.audit()
    assert captured.documents == captured.captures == 1
    assert captured.source_bytes == len(balance()) and captured.reports == 0
    assert captured.enumeration_runs == captured.metadata_runs == 0
    assert captured.tickers == captured.periods == ()


@pytest.mark.parametrize("json_enabled", [True, False])
def test_summary_counts_physical_reports_and_interpretations_separately(
    tmp_path: Path, monkeypatch, json_enabled: bool,
) -> None:
    catalog = kf.Catalog.create(tmp_path / "mixed.sqlite")
    writer = SQLiteCatalog(catalog.path)
    first = balance()
    prior = _q3(first)
    revision = balance(cash="77", publication="10.02.2026 10:20:30")
    generic = balance(cash="30")
    identity, _, _ = admit(writer, first)
    admit(writer, first)
    admit(writer, first, name="Other_001_2025_4.XLS")
    admit(writer, prior, name="TEST_003_2025_3.xls")
    admit(writer, revision)
    admit(writer, generic, name="Bildirimler.xls")
    if not json_enabled:
        monkeypatch.setattr(_company_catalog, "supports_json", lambda db: False)
    summary = catalog.summary()
    assert catalog.audit() == summary
    assert summary.documents == summary.reports == 4 and summary.ambiguous_reports == 1
    assert summary.source_bytes == sum(map(len, (first, prior, revision, generic)))
    assert summary.captures == summary.enumeration_runs == summary.metadata_runs == 6
    assert summary.enumeration_interpretations == 4 and summary.metadata_interpretations == 5
    assert summary.conflicts == summary.external_documents == 0
    assert summary.tickers == catalog.tickers() == ("OTHER", "TEST")
    assert summary.periods == catalog.company("TEST").available_periods() == ("2025-Q3", "2025-Q4")
    assert catalog.company("TEST").report(as_of="2026-02-06").report_id == identity
    with pytest.raises(kf.AmbiguousDataError):
        catalog.report(identity)


def test_summary_uses_bounded_queries_and_no_source_loads(populated: kf.Catalog, monkeypatch) -> None:
    statements = _trace_reads(monkeypatch)
    with patch.object(_catalog_interpretations, "_load_source", side_effect=AssertionError), \
            patch.object(_company_catalog, "_decode", side_effect=AssertionError):
        assert populated.summary().reports == 1
        single = len(statements)
        writer = SQLiteCatalog(populated.path)
    admit(writer, _q3(balance()), name="TEST_003_2025_3.xls")
    statements.clear()
    with patch.object(_catalog_interpretations, "_load_source", side_effect=AssertionError):
        assert populated.summary().reports == 2
    assert len(statements) == single
    assert all("raw_bytes" not in sql or "length(raw_bytes)" in sql for sql in statements)
    assert all("SELECT payload FROM metadata_runs" not in sql for sql in statements)
    with closing(sqlite3.connect(populated.path)) as db:
        plan = db.execute("EXPLAIN QUERY PLAN SELECT count(*) FROM metadata_interpretations GROUP BY report_id")
        assert "metadata_by_report" in " ".join(row[3] for row in plan)


@pytest.mark.parametrize("read_only", [True, False])
def test_inspect_and_copy_unindexed_without_writing_source(populated: kf.Catalog, tmp_path: Path,
                                                           read_only: bool) -> None:
    with closing(sqlite3.connect(populated.path)) as db, db:
        for name in ("metadata_runs_by_snapshot", "metadata_by_company_period", "enumeration_runs_by_capture"):
            db.execute(f"DROP INDEX IF EXISTS {name}")
    catalog = kf.Catalog.open(populated.path, read_only=read_only)
    before = catalog.path.read_bytes()
    dest = tmp_path / "copy #1.sqlite"
    with patch("sqlite3.connect", wraps=sqlite3.connect) as connect:
        summary = catalog.summary()
        assert catalog.audit() == summary
        backup = catalog.backup(str(dest))
        source_calls = [(args, kw) for args, kw in connect.call_args_list
                        if str(args[0]).startswith(catalog.path.as_uri())]
        assert source_calls
        assert all(args[0] == catalog.path.as_uri() + "?mode=ro" and kw["uri"] for args, kw in source_calls)
    assert catalog.path.read_bytes() == before
    assert backup.read_only and backup.path == dest.resolve() and backup.audit() == summary
    if os.name == "posix":
        assert dest.stat().st_mode & 0o077 == 0
    with closing(sqlite3.connect(dest)) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        assert not names.intersection({"metadata_runs_by_snapshot", "metadata_by_company_period",
                                       "enumeration_runs_by_capture"})


def test_backup_is_independent_and_preserves_exact_observations(populated: kf.Catalog, tmp_path: Path) -> None:
    report = populated.company("TEST").report()
    expected = report.balance_sheet(comparative=True)
    backup = populated.backup(tmp_path / "independent.sqlite")
    (tmp_path / NAME).unlink()
    populated.path.unlink()
    restored = backup.report(report.report_id)
    assert restored.source_location == report.source_location
    assert restored.capture_id == report.capture_id
    assert restored.metadata_execution_id == report.metadata_execution_id
    assert restored.metadata_fingerprint == report.metadata_fingerprint
    actual = backup.company("TEST").balance_sheet(comparative=True)
    pd.testing.assert_frame_equal(expected, actual, check_exact=True)
    assert expected.attrs == actual.attrs
    assert backup.audit().reports == 1


def test_wal_backup_includes_committed_rows_only(tmp_path: Path) -> None:
    catalog = kf.Catalog.create(tmp_path / "live.sqlite")
    destination = tmp_path / "snapshot.sqlite"
    with closing(sqlite3.connect(catalog.path, isolation_level=None)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        db.execute("PRAGMA wal_autocheckpoint=0")
        path = tmp_path / NAME
        path.write_bytes(balance())
        assert catalog.import_file(path).imported == 1
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO source_documents VALUES ('pending', X'00')")
        try:
            copy = catalog.backup(destination)
        finally:
            db.rollback()
        path.write_bytes(balance(cash="2"))
        assert catalog.import_file(path).imported == 1
    assert copy.audit().reports == 1 and catalog.audit().reports == 2
    assert not list(tmp_path.glob("snapshot.sqlite-*"))
    assert not list(tmp_path.glob(".kapfinance-*"))


def test_audit_result_uses_the_checked_snapshot(populated: kf.Catalog) -> None:
    with closing(sqlite3.connect(populated.path)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer = SQLiteCatalog(populated.path, initialize=False)
        original = _catalog_interpretations.missing_guard

        def append_during_check(connection):
            writer.store_source(source(balance(cash="2")))
            return original(connection)

        with patch.object(_catalog_interpretations, "missing_guard", append_during_check):
            assert populated.audit().documents == 1
        assert populated.summary().documents == 2


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_exclusive_backup_and_sidecars(tmp_path: Path, suffix: str) -> None:
    catalog = kf.Catalog.create(tmp_path / "live.sqlite")
    destination = tmp_path / "copy.sqlite"
    occupied = Path(str(destination) + suffix)
    occupied.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        catalog.backup(destination)
    with pytest.raises(FileExistsError):
        catalog.backup(Path(str(catalog.path) + suffix))
    assert occupied.read_bytes() == b"existing"
    if suffix:
        assert not destination.exists()
    assert not list(tmp_path.glob(".kapfinance-*"))


def test_target_created_during_validation_survives(tmp_path: Path) -> None:
    catalog = kf.Catalog.create(tmp_path / "live.sqlite")
    target = tmp_path / "racing.sqlite"
    original = SQLiteCatalog.audit

    def late_writer(staged):
        original(staged)
        target.write_bytes(b"occupied")

    with patch.object(SQLiteCatalog, "audit", late_writer), pytest.raises(FileExistsError):
        catalog.backup(target)
    assert target.read_bytes() == b"occupied"
    assert not list(tmp_path.glob(".kapfinance-*"))


@pytest.mark.parametrize("bad", [None, "", "file:db?mode=rw", "//host/backup", "https://host/db"])
def test_backup_requires_local_path(tmp_path: Path, bad) -> None:
    catalog = kf.Catalog.create(tmp_path / "live.sqlite")
    with patch("sqlite3.connect", side_effect=AssertionError), pytest.raises(ValueError):
        catalog.backup(bad)


def test_disappeared_database_and_missing_destination(tmp_path: Path) -> None:
    catalog = kf.Catalog.create(tmp_path / "live.sqlite")
    with pytest.raises(kf.CatalogWriteError):
        catalog.backup(tmp_path / "missing" / "backup.sqlite")
    catalog.path.unlink()
    for operation in (catalog.summary, catalog.audit, lambda: catalog.backup(tmp_path / "copy.sqlite")):
        with pytest.raises(kf.DataUnavailableError):
            operation()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("table,operation,sql,detail", [
    ("source_documents", "update", "UPDATE source_documents SET raw_bytes = X'01'", "digest"),
    ("source_captures", "update", "UPDATE source_captures SET capture_json = '{}'", "stored source"),
    ("enumeration_runs", "delete", "DELETE FROM enumeration_runs", "Orphan"),
    ("metadata_runs", "delete", "DELETE FROM metadata_runs", "Orphan"),
    ("metadata_runs", "update", "UPDATE metadata_runs SET snapshot_key = NULL", "binding"),
    ("metadata_interpretations", "update", "UPDATE metadata_interpretations SET report_id = 'other'", "binding"),
    ("metadata_runs", "update", "UPDATE metadata_runs SET capture_id = 'missing'", "integrity"),
    ("metadata_runs", "replace", None, "trigger"),
])
def test_audit_and_backup_fail_closed_on_damage(populated: kf.Catalog, tmp_path: Path, table: str,
                                               operation: str, sql, detail: str) -> None:
    with closing(sqlite3.connect(populated.path)) as db, db:
        db.execute(f"DROP TRIGGER {table}_no_{operation}")
        if sql:
            db.execute(sql)
        else:
            db.execute(f"CREATE TRIGGER {table}_no_{operation} BEFORE INSERT ON {table} BEGIN SELECT 1; END")
    before = populated.path.read_bytes()
    destination = tmp_path / "rejected.sqlite"
    with pytest.raises(kf.CatalogIntegrityError, match=detail):
        populated.audit()
    with pytest.raises(kf.CatalogIntegrityError, match=detail):
        populated.backup(destination)
    assert not destination.exists() and not list(tmp_path.glob(".kapfinance-*"))
    assert populated.path.read_bytes() == before


def test_audit_verifies_source_spans_without_statement_replay(populated: kf.Catalog) -> None:
    with patch.object(_catalog_interpretations, "_check_spans", side_effect=ValueError("span mismatch")):
        assert populated.summary().reports == 1
        with pytest.raises(kf.CatalogIntegrityError, match="source span"):
            populated.audit()


def test_retained_conflicts_are_distinct_from_corruption(tmp_path: Path, populated: kf.Catalog) -> None:
    catalog = kf.Catalog.open(populated.path, read_only=False)
    admitted = catalog.company("TEST").report()
    path = tmp_path / NAME
    path.write_bytes(balance(cash="2"))
    with patch.object(_catalog_import, "uuid4", side_effect=[uuid4(), UUID(admitted.metadata_execution_id)]):
        assert catalog.import_file(path).conflicting == 1
    summary = catalog.audit()
    assert summary.reports == summary.source_conflicts == summary.interpretation_conflicts == 1
    assert summary.conflicts == 2 and summary.ambiguous_reports == 0
    assert catalog.backup(tmp_path / "with-conflicts.sqlite").audit() == summary
    with closing(sqlite3.connect(catalog.path)) as db, db:
        db.execute("DROP TRIGGER interpretation_conflicts_no_update")
        db.execute("UPDATE interpretation_conflicts SET established_json = '{}'")
    with pytest.raises(kf.CatalogIntegrityError, match="conflict evidence mismatch"):
        catalog.audit()


def test_external_evidence_requires_independent_trust(tmp_path: Path) -> None:
    _, _, payload = _portable()
    trusted = [sha(payload[0])]
    path = tmp_path / "external.sqlite"
    assert SQLiteCatalog(path, trusted_manifests=trusted).import_document(*payload)
    catalog = kf.Catalog.open(path)
    destination = tmp_path / "copy.sqlite"
    assert catalog.summary().external_documents == 1
    with pytest.raises(kf.DataUnavailableError, match="trusted"):
        catalog.audit()
    with pytest.raises(kf.DataUnavailableError, match="trusted"):
        catalog.backup(destination, trusted_manifests=["0" * 64])
    assert not destination.exists()
    summary = catalog.audit(trusted_manifests=trusted)
    backup = catalog.backup(destination, trusted_manifests=trusted)
    assert backup.audit(trusted_manifests=trusted) == summary
    with pytest.raises(kf.DataUnavailableError, match="trusted"):
        backup.audit()
