"""Index selection and query-scoped source reuse on synthetic SQLite catalogs."""

from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import UUID, uuid4

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import _catalog_schema as schema, _company_catalog as discovery
from kapfinance._catalog import CatalogIntegrityError
from kapfinance._catalog_interpretations import SQLiteCatalog, _read_metadata_binding
from kapfinance.metadata import MetadataConfig
from test_company import admit, balance
from test_kap_acquisition import _export, kap
from test_statement_session import _complete
from test_wide import _q3


def _plan(db: sqlite3.Connection, sql: str, params: tuple) -> str:
    return " ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + sql, params))


def _trace_reads(monkeypatch) -> list:
    """Record actual SQL reads across separate catalog transactions."""
    original = sqlite3.connect
    statements = []

    def connect(*args, **kwargs):
        db = original(*args, **kwargs)
        db.set_trace_callback(lambda sql: statements.append(" ".join(sql.split())))
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    return statements


def _check_reads(statements: list, count: int = 1) -> None:
    for sql in ("FROM source_captures AS c", "FROM enumeration_interpretations WHERE interpretation_key",
                "FROM metadata_runs AS r LEFT JOIN metadata_interpretations"):
        assert sum(sql in entry for entry in statements) == count, sql


def test_company_and_report_lookups_use_indexes(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    identity, _, _ = admit(SQLiteCatalog(path), balance())
    with closing(sqlite3.connect(path)) as db:
        for period, report in ((None, None), ("2025-Q4", None), (None, identity)):
            sql, params, filtered = discovery._filing_query(db, "test", period, report)
            plan = _plan(db, sql, params)
            assert "metadata_runs_by_snapshot" in plan
            if report:
                assert "metadata_by_report" in plan
            elif schema.supports_json(db):
                assert filtered and "metadata_by_company_period" in plan
            assert len(db.execute(sql, params).fetchall()) == 1


def test_index_targets_exact_ticker_and_nominal_quarter(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    identity, _, _ = admit(catalog, balance(), name="Te_ST-A_0042_2025_4.xls")
    admit(catalog, _q3(balance()), name="TE_ST-A_43_2025_3.xls")
    other, _, _ = admit(catalog, balance(cash="99"), name="TEXST-A_44_2025_4.xls")
    company = kf.Company("te_st-a", catalog=path)
    with closing(sqlite3.connect(path)) as db:
        json_enabled = schema.supports_json(db)
    with patch.object(discovery, "_decode", wraps=discovery._decode) as decode:
        assert company.reports(period="2025-Q4").report_id.tolist() == [identity]
        if json_enabled:
            assert decode.call_count == 1
    assert company.reports().period.tolist() == ["2025-Q3", "2025-Q4"]
    with pytest.raises(kf.DataUnavailableError):
        company.reports(report_id=other)
    with pytest.raises(kf.CoverageError):
        company.reports(period="2024-Q4")
    # Observation end dates must not be pushed down as nominal quarter filters.
    previous = company.balance_sheet(comparative=True, end="2024-12-31")
    assert set(previous.period_relation) == {"PREVIOUS"}
    assert len(set(previous.report_id)) == 2


@pytest.mark.parametrize("json_enabled", [True, False])
def test_unindexed_v3_is_read_only_until_writable_initialization(tmp_path: Path, monkeypatch,
                                                              json_enabled: bool) -> None:
    path = tmp_path / "legacy.sqlite"
    catalog = SQLiteCatalog(path)
    identity, _, first = admit(catalog, balance())
    _, _, second = admit(catalog, balance())
    admit(catalog, balance(cash="11"), name="OTHER_0042_2025_4.xls")
    company = kf.Company("TEST", catalog=path)
    original = company.balance_sheet(period="2025-Q4", comparative=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP INDEX IF EXISTS metadata_by_company_period")
        db.execute("DROP INDEX metadata_runs_by_snapshot")
    before = path.read_bytes()
    if not json_enabled:
        monkeypatch.setattr(discovery, "supports_json", lambda db: False)
        monkeypatch.setattr(schema, "supports_json", lambda db: False)
    listing = company.reports(period="2025-Q4")
    assert listing.report_id.tolist() == [identity]
    assert listing.metadata_execution_id.tolist() == [min(first, second)]
    pd.testing.assert_frame_equal(original, company.balance_sheet(period="2025-Q4", comparative=True))
    assert path.read_bytes() == before
    reopened = SQLiteCatalog(path)
    reopened.audit()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        assert "metadata_runs_by_snapshot" in names
        assert ("metadata_by_company_period" in names) == schema.supports_json(db)
    pd.testing.assert_frame_equal(original, company.balance_sheet(period="2025-Q4", comparative=True))


def test_index_installation_is_atomic(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "old.sqlite"
    SQLiteCatalog(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP INDEX metadata_runs_by_snapshot")
    before = path.read_bytes()

    def fail(db):
        raise sqlite3.OperationalError("interrupted index installation")

    monkeypatch.setattr(schema, "supports_json", fail)
    with pytest.raises(sqlite3.OperationalError, match="interrupted"):
        SQLiteCatalog(path)
    assert path.read_bytes() == before


def test_period_query_keeps_competing_snapshots_visible(tmp_path: Path) -> None:
    path = tmp_path / "conflict.sqlite"
    catalog = SQLiteCatalog(path)
    identity, _, _ = admit(catalog, balance())
    config = MetadataConfig()
    admit(catalog, balance(), config=replace(config, max_contexts=config.max_contexts - 1))
    company = kf.Company("TEST", catalog=path)
    for filters in (dict(period="2025-Q4"), dict(report_id=identity)):
        with pytest.raises(kf.AmbiguousDataError, match="Competing catalog interpretations"):
            company.reports(**filters)


def test_explicit_catalog_loads_only_selected_dependencies_once_per_query(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "explicit.sqlite"
    raw = _complete().replace(b"role_210000", b"role_210015").replace(b"role_520000", b"role_520003")
    catalog = SQLiteCatalog(path)
    original, _, _ = admit(catalog, raw)
    revised, _, _ = admit(catalog, raw.replace(b"06.02.2026", b"10.02.2026"), name="TEST_43_2025_4.xls")
    company = kf.Company("TEST", catalog=path)
    statements = _trace_reads(monkeypatch)
    frames = company.statements(period="2025-Q4", as_of="2026-02-06")
    assert len(frames) == 4 and all(set(frame.report_id) == {original} for frame in frames.values())
    _check_reads(statements)
    statements.clear()
    assert company.reports(filing="latest").report_id.tolist() == [revised]
    _check_reads(statements)
    statements.clear()
    assert set(company.balance_sheet(filing="all").report_id) == {original, revised}
    _check_reads(statements, 2)


def test_automatic_snapshot_reuses_source_and_checks_it_again_next_call(tmp_path: Path, kap, monkeypatch) -> None:
    responses, calls, _ = kap
    response = responses[_export("42")]
    responses[_export("42")] = replace(response, body=response.body.replace(b"Unconsolidated", b"Consolidated"))
    path = tmp_path / "cache.sqlite"
    identity = kf.Company("TEST", cache_path=path).reports().report_id.iloc[0]
    calls.clear()
    with closing(sqlite3.connect(path)) as db:
        pin = "SELECT execution_id FROM kap_filing_versions WHERE ticker = ? AND report_id = ?"
        latest = """SELECT execution_id, checked FROM kap_filing_versions
                    WHERE ticker = ? AND disclosure = ? ORDER BY checked DESC, report_id LIMIT 1"""
        assert "kap_versions_by_report" in _plan(db, pin, ("TEST", identity))
        assert "kap_versions_by_disclosure" in _plan(db, latest, ("TEST", "42"))
    company = kf.Company("TEST", cache_path=path, offline=True)
    statements = _trace_reads(monkeypatch)
    assert len(company.statements(presentation="wide")) == 4
    _check_reads(statements)
    statements.clear()
    assert company.reports(report_id=identity).report_id.tolist() == [identity]
    _check_reads(statements)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER source_documents_no_update")
        db.execute("UPDATE source_documents SET raw_bytes = ?", (b"damaged",))
    with pytest.raises(kf.DataUnavailableError, match="Invalid stored source"):
        company.balance_sheet(report_id=identity)
    assert not calls


def test_replay_reuses_dependencies_and_refuses_execution_substitution(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "replay.sqlite"
    catalog = SQLiteCatalog(path)
    _, _, execution = admit(catalog, balance())
    with catalog._transaction() as db:
        binding = _read_metadata_binding(db, UUID(execution))
        enum_id, = db.execute("SELECT execution_id FROM enumeration_runs").fetchone()
    record = discovery.CatalogFiling(catalog, uuid4(), binding.run.interpretation, binding)
    with pytest.raises(CatalogIntegrityError, match="execution"):
        record.load()
    statements = _trace_reads(monkeypatch)
    assert catalog.replay_execution("metadata", UUID(execution)) == "VERIFIED"
    _check_reads(statements)
    statements.clear()
    assert catalog.replay_execution("enumeration", UUID(enum_id)) == "VERIFIED"
    assert sum("FROM source_captures AS c" in sql for sql in statements) == 1


def test_new_version_visible_to_the_same_company_instance(tmp_path: Path) -> None:
    path = tmp_path / "fresh.sqlite"
    catalog = SQLiteCatalog(path)
    admit(catalog, balance(cash="1"))
    company = kf.Company("TEST", catalog=path)
    assert company.balance_sheet().amount.iloc[0] == Decimal(1)
    admit(catalog, balance(cash="2", publication="10.02.2026"), name="TEST_43_2025_4.xls")
    assert company.balance_sheet().amount.iloc[0] == Decimal(2)
    assert company.balance_sheet(as_of="2026-02-06").amount.iloc[0] == Decimal(1)
