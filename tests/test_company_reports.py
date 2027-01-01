"""Single-filing selection, period discovery and nominal coverage across providers."""

from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sqlite3
from unittest.mock import patch

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import _local_archive, _statement_session
from kapfinance._catalog import CatalogIntegrityError
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.metadata import MetadataConfig
from test_catalog_queries import _check_reads, _trace_reads
from test_company import admit, balance
from test_kap_acquisition import _export, _switch_profile, kap
from test_statement_session import _complete, _revised
from test_wide import _q3


Q3 = "2025-Q3"
Q4 = "2025-Q4"
WINDOW = dict(start="2025-09-30", end="2025-10-01")
EARLY = "06.11.2025 10:20:30"
LATE = "10.02.2026 10:20:30"


def _identity(raw: bytes) -> str:
    return f"sha256:{sha256(raw).hexdigest()}:report:0"


@pytest.mark.parametrize("catalog", [False, True], ids=["directory", "sqlite"])
def test_choose_quarter_before_version(tmp_path: Path, catalog: bool) -> None:
    """An older tie must not block selection in the latest eligible quarter."""
    entries = {
        "TEST_43_2025_3.xls": _q3(balance(cash="43", publication=EARLY)),
        "TEST_44_2025_3.xls": _q3(balance(cash="44", publication=EARLY)),
        "TEST_51_2025_4.xls": balance(cash="51"),
        "TEST_52_2025_4.xls": balance(cash="52", publication=LATE),
    }
    if catalog:
        db = tmp_path / "history.sqlite"
        writer = SQLiteCatalog(db)
        for name, raw in entries.items():
            admit(writer, raw, name=name)
        company = kf.Company("TEST", catalog=db)
    else:
        for name, raw in entries.items():
            (tmp_path / name).write_bytes(raw)
        company = kf.Company("TEST", data_path=tmp_path)

    first = company.report(filing="first")
    latest = company.report()
    assert isinstance(latest, kf.Report)
    assert first.period == latest.period == Q4
    assert first.report_id == _identity(entries["TEST_51_2025_4.xls"])
    assert latest.report_id == _identity(entries["TEST_52_2025_4.xls"])
    assert company.report(as_of=date(2026, 2, 6)).report_id == first.report_id
    assert company.report(period=Q4, as_of="2026-02-10").report_id == latest.report_id
    with pytest.raises(kf.AmbiguousDataError):
        company.report(period=Q3)
    with pytest.raises(kf.AmbiguousDataError):
        company.report(as_of="2025-12-31")
    pinned = company.report(report_id=_identity(entries["TEST_43_2025_3.xls"]), period=Q3)
    assert pinned.balance_sheet().amount.iloc[0] == Decimal(43)
    with pytest.raises(kf.DataUnavailableError):
        company.report(report_id=latest.report_id, as_of="2026-02-06")
    with pytest.raises(kf.DataUnavailableError):
        company.report(report_id=latest.report_id, period=Q3)
    assert company.available_periods() == (Q3, Q4)
    assert company.available_periods(as_of="2025-12-31") == (Q3,)
    assert company.coverage(**WINDOW) == kf.PeriodCoverage((Q3, Q4), (Q3, Q4), (), ())


def test_scope_and_cutoff_precede_implicit_quarter(tmp_path: Path) -> None:
    (tmp_path / "TEST_1_2025_3.xls").write_bytes(_q3(balance(publication=EARLY)))
    standalone = balance().replace(b"Consolidated", b"Unconsolidated")
    (tmp_path / "TEST_2_2025_4.xls").write_bytes(standalone)
    company = kf.Company("TEST", data_path=tmp_path)
    assert company.report().period == Q4
    assert company.report(as_of="2026-02-05").period == Q3
    scoped = kf.Company("TEST", data_path=tmp_path, scope="consolidated")
    assert scoped.report().period == Q3
    assert scoped.report(scope="unconsolidated").report_id == _identity(standalone)
    assert scoped.available_periods() == (Q3,)
    assert scoped.coverage(scope="unconsolidated", **WINDOW) == kf.PeriodCoverage(
        (Q3, Q4), (Q4,), (Q3,), (),
    )
    with pytest.raises(kf.DataUnavailableError):
        scoped.report(report_id=_identity(standalone))
    (tmp_path / "TEST_3_2025_4.xls").write_bytes(balance(publication=LATE))
    with pytest.raises(kf.AmbiguousDataError, match="scope"):
        company.report()
    assert company.available_periods() == (Q3, Q4)
    assert scoped.report().period == Q4


def test_unknown_publication_excluded_before_selection(tmp_path: Path) -> None:
    raw = balance(publication="unknown")
    (tmp_path / "TEST_1_2025_4.xls").write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    assert company.report().publication_date is None
    assert company.available_periods(as_of="2026-02-10") == ()
    assert company.coverage(as_of="2026-02-10", **WINDOW).missing == (Q3, Q4)
    (tmp_path / "TEST_2_2025_4.xls").write_bytes(balance())
    with pytest.raises(kf.AmbiguousDataError):
        company.report()
    assert company.report(as_of="2026-02-06").report_id == _identity(balance())
    with pytest.raises(kf.DataUnavailableError):
        company.report(report_id=_identity(raw), as_of="2026-02-10")


def test_nominal_coverage_excludes_comparatives_and_reports_all_gaps(tmp_path: Path) -> None:
    company = kf.Company("TEST", data_path=tmp_path)
    assert company.available_periods() == ()
    assert company.coverage(**WINDOW) == kf.PeriodCoverage((Q3, Q4), (), (Q3, Q4), ())
    with pytest.raises(kf.DataUnavailableError):
        company.report()
    with pytest.raises(kf.CoverageError) as error:
        company.report(period=Q4)
    assert error.value.coverage == kf.PeriodCoverage((Q4,), (), (Q4,), ())
    (tmp_path / "TEST_1_2025_4.xls").write_bytes(balance())
    with patch.object(_statement_session, "parse_statement", side_effect=AssertionError):
        assert company.available_periods(end="2025-09-30") == ()
        assert company.available_periods(start="2025-12-20") == (Q4,)
        assert company.coverage(**WINDOW) == company.reports(**WINDOW).attrs["period_coverage"]
        coverage = company.coverage(start=date(2024, 12, 31), end="2026-01-01")
    assert coverage.requested == ("2024-Q4", "2025-Q1", "2025-Q2", Q3, Q4, "2026-Q1")
    assert coverage.available == (Q4,) and coverage.unsupported == ()
    assert coverage.missing == ("2024-Q4", "2025-Q1", "2025-Q2", Q3, "2026-Q1")
    assert date(2024, 12, 31) in set(company.report().balance_sheet(comparative=True).period_end)


def test_directory_selection_captures_once_and_survives_removal(tmp_path: Path) -> None:
    path = tmp_path / "TEST_0042_2025_4.xls"
    raw = _complete()
    path.write_bytes(raw)
    company = kf.Company("test", data_path=tmp_path, disclosure="0042")
    with patch.object(_local_archive, "ingest_file", wraps=_local_archive.ingest_file) as read, \
            patch.object(_statement_session, "parse_statement", side_effect=AssertionError):
        report = company.report()
        assert report.report_id == _identity(raw)
        assert read.call_count == 1
    path.write_bytes(_revised(raw))
    assert company.report().balance_sheet().amount.iloc[0] == Decimal(99)
    path.unlink()
    assert report.candidate_disclosure_id == "0042"
    assert report.kap_disclosure_id is None
    frames = report.statements()
    for frame in frames.values():
        assert set(frame.capture_id) == {report.capture_id}
        assert set(frame.metadata_execution_id) == {report.metadata_execution_id}
    assert frames["balance_sheet"].amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    assert company.available_periods() == ()


def test_catalog_snapshot_reuses_selected_execution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only one verified execution is loaded, even when another catalog has a revision."""
    paths = [tmp_path / "original.sqlite", tmp_path / "revised.sqlite"]
    identity, capture, execution = admit(SQLiteCatalog(paths[0]), balance())
    admit(SQLiteCatalog(paths[1]), balance(cash="99", publication=LATE))
    company = kf.Company("TEST", catalog=paths[::-1])
    expected = company.balance_sheet(report_id=identity, comparative=True)
    before = [p.read_bytes() for p in paths]
    queries = _trace_reads(monkeypatch)
    report = company.report(as_of="2026-02-06")
    _check_reads(queries)
    assert report.report_id == identity
    assert report.capture_id == str(capture.capture.capture_id)
    assert report.metadata_execution_id == execution
    assert report.metadata_fingerprint == expected.metadata_fingerprint.iloc[0]
    assert [p.read_bytes() for p in paths] == before
    for path in paths:
        path.unlink()
    with patch("sqlite3.connect", side_effect=AssertionError):
        actual = report.balance_sheet(comparative=True)
    pd.testing.assert_frame_equal(actual, expected)
    assert actual.attrs == expected.attrs


def test_unordered_catalog_period_requires_explicit_selection(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite"
    catalog = SQLiteCatalog(path)
    unknown, _, _ = admit(catalog, balance().replace(b"Period:4", b"Period:9"))
    known, _, _ = admit(catalog, balance())
    company = kf.Company("TEST", catalog=path)
    with pytest.raises(kf.AmbiguousDataError, match="unresolved"):
        company.report()
    assert company.report(period=Q4).report_id == known
    assert company.report(report_id=unknown).period is None
    assert company.available_periods() == (Q4,)


@pytest.mark.parametrize("method, filters", [
    ("report", {}), ("available_periods", {}), ("coverage", WINDOW),
])
def test_metadata_conflicts_remain_visible(tmp_path: Path, method: str, filters: dict) -> None:
    path = tmp_path / "history.sqlite"
    writer = SQLiteCatalog(path)
    identity, _, _ = admit(writer, balance())
    config = MetadataConfig()
    admit(writer, balance(), config=replace(config, max_contexts=config.max_contexts - 1))
    company = kf.Company("TEST", catalog=path)
    with pytest.raises(kf.AmbiguousDataError, match="Competing catalog interpretations"):
        getattr(company, method)(**filters)
    with pytest.raises(kf.AmbiguousDataError):
        company.report(report_id=identity)


def test_damaged_catalog_cannot_supply_periods_or_new_snapshots(tmp_path: Path) -> None:
    path = tmp_path / "history.sqlite"
    admit(SQLiteCatalog(path), balance())
    company = kf.Company("TEST", catalog=path)
    pinned = company.report()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER source_documents_no_update")
        db.execute("UPDATE source_documents SET raw_bytes = ?", (b"corrupt",))
    for query in (company.report, company.available_periods, lambda: company.coverage(**WINDOW)):
        with pytest.raises(kf.DataUnavailableError) as error:
            query()
        assert isinstance(error.value.__cause__, CatalogIntegrityError)
    assert pinned.balance_sheet().amount.iloc[0] == Decimal("1234.5600")


@pytest.mark.parametrize("method, filters", [
    ("report", {"filing": "all"}), ("report", {"filing": None}), ("report", {"filing": "oldest"}),
    ("report", {"report_id": ""}), ("report", {"scope": "both"}), ("report", {"period": "2025-Q0"}),
    ("report", {"as_of": "2025-02-30"}), ("available_periods", {"scope": "mixed"}),
    ("available_periods", {"as_of": "10.02.2026"}), ("available_periods", {"start": 2025}),
    ("coverage", {"start": None, "end": "2026-01-01"}),
    ("coverage", {"start": "2026-02-01", "end": "2026-01-31"}),
    ("coverage", {"start": "2026-01-01", "end": "2026-Q2"}),
])
def test_invalid_filters_precede_io(tmp_path: Path, method: str, filters: dict) -> None:
    company = kf.Company("TEST", data_path=tmp_path)
    with patch.object(_local_archive, "_index", side_effect=AssertionError), pytest.raises(ValueError):
        getattr(company, method)(**filters)


def test_automatic_coverage_respects_discovery_limits(tmp_path: Path, kap) -> None:
    """Never fetch an unrelated export or turn limited discovery into full history."""
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite"
    company = kf.Company("TEST", cache_path=path)
    old = company.coverage(start="2025-07-01", end="2025-09-30")
    assert old == kf.PeriodCoverage((Q3,), (), (Q3,), (Q3,))
    future = company.coverage(start="2026-01-01", end="2026-03-01")
    assert future == kf.PeriodCoverage(("2026-Q1",), (), ("2026-Q1",), ())
    with pytest.raises(kf.CoverageError):
        company.reports(**WINDOW)
    assert _export("42") not in calls
    coverage = company.coverage(**WINDOW)
    assert coverage == kf.PeriodCoverage((Q3, Q4), (Q4,), (Q3,), (Q3,))
    assert calls.count(_export("42")) == 1
    calls.clear()
    offline = kf.Company("TEST", cache_path=path, offline=True)
    assert offline.available_periods() == (Q4,)
    assert offline.coverage(**WINDOW) == coverage
    assert offline.coverage(scope="consolidated", **WINDOW).available == ()
    with pytest.raises(kf.CoverageError):
        offline.report(period=Q3)
    assert not calls


@pytest.mark.parametrize("method, filters", [
    ("report", {"filing": "first"}), ("report", {"as_of": "2026-02-06"}),
    ("available_periods", {"as_of": "2026-02-06"}), ("coverage", dict(WINDOW, as_of="2026-02-06")),
])
def test_automatic_history_rejected_before_discovery(tmp_path: Path, kap, method: str, filters: dict) -> None:
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite"
    company = kf.Company("TEST", cache_path=path)
    with pytest.raises(kf.DataUnavailableError, match="cannot establish complete filing history"):
        getattr(company, method)(**filters)
    assert not calls and not path.exists()


def test_automatic_report_retains_verified_web_identity(tmp_path: Path, kap) -> None:
    responses, calls, _ = kap
    path = tmp_path / "cache.sqlite"
    company = kf.Company("TEST", cache_path=path)
    first = company.report()
    assert first.source_location.original_name == "Bildirimler.xls"
    assert first.ticker == "TEST" and first.source == _export("42")
    assert first.candidate_disclosure_id is None and first.kap_disclosure_id == "42"
    assert calls.count(_export("42")) == 1
    prior = responses[_export("42")]
    responses[_export("42")] = replace(prior, body=prior.body.replace(b"1.234,5600", b"99"))
    company.refresh()
    assert company.report().report_id != first.report_id
    calls.clear()
    offline = kf.Company("TEST", cache_path=path, offline=True)
    old = offline.report(report_id=first.report_id, as_of="2026-02-06")
    with pytest.raises(kf.DataUnavailableError):
        offline.report(report_id=first.report_id, as_of="2026-02-05")
    assert old.capture_id == first.capture_id and old.metadata_execution_id == first.metadata_execution_id
    expected = offline.balance_sheet(report_id=old.report_id)
    path.unlink()
    for item in (first, old):
        actual = item.balance_sheet()
        assert actual.attrs["kap_coverage"] == "cached_report"
        assert set(actual.ticker) == {"TEST"}
        pd.testing.assert_frame_equal(actual, expected)
    assert not calls


def test_compatible_replay_keeps_admitted_provenance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kap) -> None:
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite"
    _switch_profile(monkeypatch, (6, 0, 2, 0))
    original = kf.Company("TEST", cache_path=path).report()
    expected = original.balance_sheet()
    calls.clear()
    _switch_profile(monkeypatch, (6, 2, 1, 0))
    offline = kf.Company("TEST", cache_path=path, offline=True)
    replay = offline.report(report_id=original.report_id)
    assert replay.metadata_execution_id == original.metadata_execution_id
    assert replay.metadata_fingerprint == original.metadata_fingerprint
    assert replay.parser_profile.lxml_version == (6, 2, 1, 0)
    path.unlink()
    pd.testing.assert_frame_equal(replay.balance_sheet(), expected)
    assert not calls


def test_explicit_catalog_cannot_change_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "history.sqlite"
    admit(SQLiteCatalog(path), balance())
    company = kf.Company("TEST", catalog=path)
    _switch_profile(monkeypatch, (0, 0, 0, 0))
    for query in (company.report, company.available_periods, lambda: company.coverage(**WINDOW)):
        with pytest.raises(kf.UnsupportedStatementError, match="recorded parser profile"):
            query()
