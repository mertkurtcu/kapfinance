"""Offline Company queries over synthetic, read-only local filing directories."""

from datetime import date
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path

import pytest

import kapfinance as kf
from kapfinance import _local_archive as archive
from kapfinance.enumeration import Family
from test_company import (
    _cumulative, balance, cash_report, cash_row, equity_report, income_report, income_row,
)


def test_directory_is_lazy_offline_and_source_backed(tmp_path: Path, monkeypatch) -> None:
    """Use only exact ticker and period candidates, independent of environment defaults."""
    folder = tmp_path / "nested" / "FinancialTable_2025_4"
    folder.mkdir(parents=True)
    target = folder / "TEST-A_0042_2025_4.xls"
    raw = balance()
    target.write_bytes(raw)
    for name in ("TEST_42_2025_4.xls", "TEST-A_43_2024_4.xls", "TEST-A_44_2026_1.xls",
                 "TEST-A_2025_4.xls", "~$TEST-A_11_2025_4.xls", "TEST-A_42_2025_4.xlsx"):
        (tmp_path / name).write_bytes(b"unrelated")
    monkeypatch.setenv("KAPFINANCE_CATALOG", str(tmp_path / "missing.sqlite"))
    monkeypatch.setenv("KAPFINANCE_CACHE", str(tmp_path / "cache.sqlite"))
    original = archive.ingest_file
    opened = []

    def read(path, **kwargs):
        opened.append(path)
        return original(path, **kwargs)

    monkeypatch.setattr(archive, "ingest_file", read)
    before = set(tmp_path.rglob("*"))
    company = kf.Company(" test-a ", data_path=str(tmp_path))
    assert not opened
    frame = company.balance_sheet(start="2025-10-01", end="2025-12-31", standardized=True)
    assert opened == [target]
    assert frame.amount.tolist() == [Decimal("1234.5600"), Decimal(0), None]
    assert frame.amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    assert frame.value_status.tolist() == ["PRESENT", "PRESENT", "BLANK"]
    assert frame.attrs == {"period_coverage": kf.PeriodCoverage(("2025-Q4",), ("2025-Q4",), (), ())}
    row = frame.iloc[0]
    assert (row.account_id, row.currency, row.scale) == ("assets.cash_equivalents", "TRY", 1000)
    assert row.document_sha256 == sha256(raw).hexdigest()
    assert row.report_id == f"sha256:{row.document_sha256}:report:0"
    assert row.source_location.original_locator == str(target)
    assert row.source_location.original_name == target.name
    assert b"1.234,5600" in raw[row.value_span.start_byte:row.value_span.end_byte_exclusive]
    with pytest.raises(kf.DataUnavailableError):
        company.refresh()
    assert target.read_bytes() == raw
    assert set(tmp_path.rglob("*")) == before


@pytest.mark.parametrize("method,raw", [
    pytest.param("balance_sheet", balance(), id="balance"),
    pytest.param("income_statement", income_report(income_row(15, "Revenue", ("1", "2")),
                                                  headers=_cumulative()), id="income"),
    pytest.param("cash_flow", cash_report(cash_row(2, "Cash", "1", "2")), id="cash"),
    pytest.param("equity_statement", equity_report(Family.GENERAL), id="equity"),
])
def test_local_statements(tmp_path: Path, method: str, raw: bytes) -> None:
    """All statement methods use the existing parser and simple presentation."""
    path = tmp_path / "test_42_2025_4.xls"
    path.write_bytes(raw)
    read = getattr(kf.Company("TEST", data_path=tmp_path, offline=True), method)
    frame = read(period="2025-Q4", presentation="simple", comparative=True)
    assert not frame.empty
    assert frame.source.iloc[0].document_sha256 == sha256(raw).hexdigest()
    assert set(frame.period_relation) == {"CURRENT", "PREVIOUS"}
    assert frame.attrs["period_coverage"].available == ("2025-Q4",)


def test_revisions_cutoff_and_exact_report_id(tmp_path: Path) -> None:
    """New files are visible, and a later revision never leaks through an earlier cutoff."""
    (tmp_path / "TEST_0042_2025_4.xls").write_bytes(balance())
    company = kf.Company("TEST", data_path=tmp_path)
    first = company.balance_sheet().report_id.iloc[0]
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(balance(cash="99", publication="10.02.2026"))
    assert company.balance_sheet().amount.iloc[0] == Decimal(99)
    assert company.balance_sheet(filing="first").report_id.iloc[0] == first
    assert company.balance_sheet(filing="all").report_id.nunique() == 2
    assert company.balance_sheet(as_of="2026-02-06").report_id.iloc[0] == first
    with pytest.raises(kf.CoverageError):
        company.balance_sheet(period="2025-Q4", as_of="2026-02-05")
    (tmp_path / "TEST_44_2017_1.xls").write_bytes(b"unsupported unrelated layout")
    assert company.balance_sheet(report_id=first).report_id.iloc[0] == first


def test_scope_and_same_day_ambiguity(tmp_path: Path) -> None:
    """Preserve competing filings and distinguish the filename ID from a physical ID."""
    (tmp_path / "TEST_0042_2025_4.xls").write_bytes(balance())
    other = tmp_path / "TEST_43_2025_4.xls"
    other.write_bytes(balance(cash="2").replace(b">Consolidated<", b">Unconsolidated<"))
    company = kf.Company("TEST", data_path=tmp_path)
    with pytest.raises(kf.AmbiguousDataError, match="scope"):
        company.balance_sheet()
    assert company.balance_sheet(scope="unconsolidated").amount.iloc[0] == Decimal(2)
    other.write_bytes(balance(cash="2"))
    with pytest.raises(kf.AmbiguousDataError, match="publication date"):
        company.balance_sheet()
    other.write_bytes(b"unsupported")
    pinned = kf.Company("TEST", data_path=tmp_path, disclosure="0042")
    assert pinned.balance_sheet().amount.iloc[0] == Decimal("1234.5600")
    with pytest.raises(kf.DataUnavailableError):
        kf.Company("TEST", data_path=tmp_path, disclosure="42").balance_sheet()
    with pytest.raises(kf.UnsupportedStatementError, match=other.name):
        company.balance_sheet()


def test_changed_bytes_with_preserved_timestamp_and_size(tmp_path: Path) -> None:
    """File attributes cannot stand in for the digest."""
    path = tmp_path / "TEST_42_2025_4.xls"
    path.write_bytes(balance(cash="11"))
    company = kf.Company("TEST", data_path=tmp_path)
    old = company.balance_sheet()
    info = path.stat()
    path.write_bytes(balance(cash="22"))
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    new = company.balance_sheet()
    assert (old.amount.iloc[0], new.amount.iloc[0]) == (Decimal(11), Decimal(22))
    assert old.report_id.iloc[0] != new.report_id.iloc[0]
    with pytest.raises(kf.DataUnavailableError):
        company.balance_sheet(report_id=old.report_id.iloc[0])
    path.unlink()
    with pytest.raises(kf.CoverageError) as exc:
        company.balance_sheet(period="2025-Q4")
    assert exc.value.coverage.missing == ("2025-Q4",)


def test_change_during_read_is_explicit(tmp_path: Path, monkeypatch) -> None:
    """Never return a capture if the file changes during ingestion."""
    path = tmp_path / "TEST_42_2025_4.xls"
    path.write_bytes(balance())
    original = archive.ingest_file

    def changed(path, **kwargs):
        result = original(path, **kwargs)
        path.write_bytes(b"changed")
        return result

    monkeypatch.setattr(archive, "ingest_file", changed)
    with pytest.raises(kf.DataUnavailableError, match="changed during ingestion"):
        kf.Company("TEST", data_path=tmp_path).balance_sheet()


@pytest.mark.parametrize("period", [b"3", b"9", b""])
def test_no_period_inference_from_filename(tmp_path: Path, period: bytes) -> None:
    """The body must independently support the selected nominal filename quarter."""
    path = tmp_path / "TEST_42_2025_4.xls"
    path.write_bytes(balance().replace(b"Period:4", b"Period:" + period))
    with pytest.raises(kf.UnsupportedStatementError, match=path.name):
        kf.Company("TEST", data_path=tmp_path).balance_sheet(period="2025-Q4")


def test_comparatives_and_actual_dates(tmp_path: Path) -> None:
    """Nominal pins permit prior observations and non-calendar fiscal dates."""
    raw = balance().replace(b"Current Period 31.12.2025", b"Current Period 30.09.2025", 1)
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    current = company.balance_sheet(period="2025-Q4", end="2025-09-30")
    assert set(current.period_end) == {date(2025, 9, 30)}
    prior = company.balance_sheet(end="2024-12-31", comparative=True)
    assert set(prior.period_relation) == {"PREVIOUS"}
    with pytest.raises(kf.CoverageError) as exc:
        company.balance_sheet(start="2024-12-31", end="2024-12-31", comparative=True)
    assert exc.value.coverage.missing == ("2024-Q4",)


def test_invalid_local_options(tmp_path: Path) -> None:
    """Local reads cannot fall back to automatic acquisition."""
    for options in ({"catalog": "other"}, {"cache_path": "cache"}, {"disclosure": "123a"}):
        with pytest.raises(ValueError):
            kf.Company("TEST", data_path=tmp_path, **options)
    with pytest.raises(ValueError):
        kf.Company("TEST", disclosure="42")
    for invalid in ("", "https://example.invalid", "//server/archive"):
        with pytest.raises(ValueError):
            kf.Company("TEST", data_path=invalid)
    with pytest.raises(kf.DataUnavailableError):
        kf.Company("TEST", data_path=tmp_path / "missing")
    with pytest.raises(kf.DataUnavailableError):
        kf.Company("UNKNOWN", data_path=tmp_path).balance_sheet()
