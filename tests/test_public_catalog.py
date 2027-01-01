"""Public Catalog contracts over synthetic private databases only."""

from contextlib import closing
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from pathlib import Path
import sqlite3
from unittest.mock import patch

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import _company_catalog, _statement_session
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.catalog import Catalog
from kapfinance.metadata import MetadataConfig
from test_catalog_queries import _check_reads, _trace_reads
from test_company import admit, balance
from test_kap_acquisition import _switch_profile
from test_statement_session import _complete
from test_wide import _q3


def test_existing_empty_catalog(tmp_path: Path) -> None:
    assert kf.Catalog is Catalog and "Catalog" in kf.__all__
    path = tmp_path / "empty.sqlite"
    SQLiteCatalog(path)
    catalog = kf.Catalog.open(str(path), read_only=True)
    assert catalog.path == path.resolve() and catalog.read_only is True
    assert catalog.tickers() == ()
    assert catalog.company("TEST").available_periods() == ()
    with pytest.raises(kf.DataUnavailableError):
        catalog.report("missing")
    with pytest.raises(kf.DataUnavailableError):
        catalog.reports("TEST")
    with pytest.raises(FrozenInstanceError):
        catalog.path = tmp_path
    with pytest.raises(TypeError, match="Catalog.open"):
        kf.Catalog()


@pytest.mark.parametrize("flag", [0, None, 1, "true"])
def test_no_implicit_mode_or_creation(tmp_path: Path, flag) -> None:
    path = tmp_path / "new.sqlite"
    with pytest.raises(ValueError, match="read_only"):
        kf.Catalog.open(path, read_only=flag)
    with pytest.raises(kf.DataUnavailableError):
        kf.Catalog.open(path)
    with pytest.raises(kf.DataUnavailableError):
        kf.Catalog.open(path, read_only=False)
    with pytest.raises(kf.DataUnavailableError):
        kf.Catalog.open(tmp_path)
    assert not path.exists()


@pytest.mark.parametrize("path", [None, "", " ", "x\x00y", "file:history?mode=rw", "//host/db", "https://host/db"])
def test_require_local_path(path) -> None:
    with pytest.raises(ValueError, match="local"):
        kf.Catalog.open(path)


@pytest.mark.parametrize("bad", ["foreign", "incomplete", "damaged", 1, 2, 4])
def test_reject_incompatible_catalog_without_repair(tmp_path: Path, bad) -> None:
    path = tmp_path / "private.sqlite"
    SQLiteCatalog(path)
    if bad == "damaged":
        path.write_bytes(b"not a database")
    else:
        with closing(sqlite3.connect(path)) as db, db:
            if bad == "foreign":
                db.execute("PRAGMA application_id = 0")
            elif bad == "incomplete":
                db.execute("DROP TABLE external_conflicts")
            else:
                db.execute(f"PRAGMA user_version = {bad}")
    before = path.read_bytes()
    with pytest.raises(kf.DataUnavailableError):
        kf.Catalog.open(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize("layout", ["indexed", "unindexed", "no_json"])
def test_discovery_is_read_only_and_preserves_groups(tmp_path: Path, monkeypatch, layout: str) -> None:
    path = tmp_path / "history #1.sqlite"
    writer = SQLiteCatalog(path)
    identity, _, first = admit(writer, balance(), name="Te_ST-A_0042_2025_4.xls")
    _, _, second = admit(writer, balance(), name="Te_ST-A_0042_2025_4.xls")
    admit(writer, _q3(balance()), name="TE_ST-A_43_2025_3.xls")
    admit(writer, balance(cash="12"), name="AAA_44_2025_4.xls")
    generic, _, _ = admit(writer, balance(cash="13"), name="Bildirimler.xls")
    if layout != "indexed":
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DROP INDEX IF EXISTS metadata_by_company_period")
            db.execute("DROP INDEX metadata_runs_by_snapshot")
    if layout == "no_json":
        monkeypatch.setattr(_company_catalog, "supports_json", lambda db: False)
    before = path.read_bytes()
    with patch("sqlite3.connect", wraps=sqlite3.connect) as connect, \
            patch.object(_statement_session, "parse_statement", side_effect=AssertionError):
        catalog = kf.Catalog.open(path)
        assert catalog.tickers() == ("AAA", "TE_ST-A")
        assert catalog.reports(ticker="te_st-a").period.tolist() == ["2025-Q3", "2025-Q4"]
        report = catalog.report(identity)
        assert report.ticker == "TE_ST-A" and report.metadata_execution_id == min(first, second)
        assert catalog.report(generic).ticker is None
        with pytest.raises(kf.DataUnavailableError):
            catalog.company("AAA").report(report_id=identity)
        assert connect.call_count
        for args, kwargs in connect.call_args_list:
            assert args[0] == path.resolve().as_uri() + "?mode=ro" and kwargs["uri"]
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_company_and_listing_filters_match_path_api(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "history.sqlite"
    writer = SQLiteCatalog(path)
    first, _, _ = admit(writer, balance())
    catalog = kf.Catalog.open(path)
    monkeypatch.setenv("KAPFINANCE_CATALOG", str(tmp_path / "absent"))
    company = catalog.company("test", scope="consolidated")
    assert isinstance(company, kf.Company)
    pinned = company.report()
    latest, _, _ = admit(writer, balance(cash="99", publication="10.02.2026 10:00:00"))
    standalone, _, _ = admit(writer, balance().replace(b"Consolidated", b"Unconsolidated"))
    assert pinned.report_id == first and company.report().report_id == latest
    assert company.report(scope="unconsolidated").report_id == standalone
    with pytest.raises(kf.AmbiguousDataError):
        catalog.company("TEST").report()
    by_path = kf.Company("TEST", catalog=path)
    for filters in ({}, {"period": "2025-Q4", "scope": "consolidated", "filing": "first"},
                    {"report_id": latest}, {"as_of": "2026-02-06", "scope": "consolidated"},
                    {"start": "2025-10-01", "end": "2025-12-31", "filing": "latest"}):
        expected = by_path.reports(**filters)
        actual = catalog.reports(ticker="test", **filters)
        pd.testing.assert_frame_equal(actual, expected)
        assert actual.attrs == expected.attrs
    assert company.report(as_of="2026-02-06").report_id == first
    with pytest.raises(kf.CoverageError) as error:
        catalog.reports("TEST", period="2025-Q3")
    assert error.value.coverage.missing == ("2025-Q3",)
    with pytest.raises(kf.DataUnavailableError):
        company.refresh()
    for field in ("cache_path", "data_path"):
        with pytest.raises(ValueError):
            kf.Company("TEST", catalog=catalog, **{field: tmp_path})


def test_mixed_inputs_deduplicate_and_keep_history(tmp_path: Path, monkeypatch) -> None:
    path, other = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    first, _, _ = admit(SQLiteCatalog(path), balance())
    latest, _, _ = admit(SQLiteCatalog(other), balance(cash="99", publication="10.02.2026 10:00:00"))
    catalog = kf.Catalog.open(path)
    company = kf.Company("test", catalog=[kf.Catalog.open(other), catalog, str(path)])
    queries = _trace_reads(monkeypatch)
    assert company.reports().report_id.tolist() == [first, latest]
    assert sum("FROM metadata_interpretations i " in sql for sql in queries) == 2
    assert company.report().report_id == latest
    assert kf.Company("test", catalog=catalog).report().report_id == first


def test_exact_id_verifies_once_and_detaches_all_statements(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "private.sqlite"
    raw = _complete().replace(b"role_210000", b"role_210015").replace(b"role_520000", b"role_520003")
    identity, capture, execution = admit(SQLiteCatalog(path), raw)
    catalog = kf.Catalog.open(path)
    company = catalog.company("TEST")
    expected = company.statements(report_id=identity)
    by_company = company.report(report_id=identity)
    queries = _trace_reads(monkeypatch)
    with patch.object(_statement_session, "parse_statement", side_effect=AssertionError):
        report = catalog.report(identity)
    _check_reads(queries)
    assert isinstance(report, kf.Report) and report.metadata == by_company.metadata
    assert report.capture_id == str(capture.capture.capture_id)
    assert report.metadata_execution_id == execution and report.report_id == identity
    path.unlink()
    with patch("sqlite3.connect", side_effect=AssertionError):
        actual = report.statements()
    assert actual.keys() == expected.keys()
    for key, frame in actual.items():
        pd.testing.assert_frame_equal(frame, expected[key])
        assert frame.attrs == expected[key].attrs
    assert actual["balance_sheet"].amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    for operation in (catalog.tickers, company.reports, lambda: catalog.report(identity)):
        with pytest.raises(kf.DataUnavailableError):
            operation()
    assert not path.exists()


@pytest.mark.parametrize("value", [None, "", "  ", 42])
def test_report_requires_exact_identity(tmp_path: Path, value) -> None:
    path = tmp_path / "private.sqlite"
    SQLiteCatalog(path)
    catalog = kf.Catalog.open(path)
    with patch("sqlite3.connect", side_effect=AssertionError), pytest.raises(ValueError, match="report_id"):
        catalog.report(value)


@pytest.mark.parametrize("conflict", ["config", "group"])
def test_exact_id_never_guesses_interpretation(tmp_path: Path, conflict: str) -> None:
    path = tmp_path / "private.sqlite"
    writer = SQLiteCatalog(path)
    identity, _, _ = admit(writer, balance())
    if conflict == "config":
        config = MetadataConfig()
        other, _, _ = admit(writer, balance(), config=replace(config, max_contexts=config.max_contexts - 1))
    else:
        other, _, _ = admit(writer, balance(), name="OTHER_0042_2025_4.xls")
    assert other == identity
    with pytest.raises(kf.AmbiguousDataError):
        kf.Catalog.open(path).report(identity)


def test_exact_id_refuses_damaged_bytes(tmp_path: Path) -> None:
    path = tmp_path / "private.sqlite"
    identity, _, _ = admit(SQLiteCatalog(path), balance())
    catalog = kf.Catalog.open(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER source_documents_no_update")
        db.execute("UPDATE source_documents SET raw_bytes = ?", (b"bad",))
    with pytest.raises(kf.DataUnavailableError):
        catalog.report(identity)


def test_explicit_catalog_never_replays_another_profile(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "private.sqlite"
    identity, _, _ = admit(SQLiteCatalog(path), balance())
    catalog = kf.Catalog.open(path)
    _switch_profile(monkeypatch, (0, 0, 0, 0))
    with pytest.raises(kf.UnsupportedStatementError):
        catalog.report(identity)
