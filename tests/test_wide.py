"""Lossless wide presentation over synthetic filings and local cache snapshots."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.enumeration import Family
from test_company import admit, balance, balance_report, bank_report, bank_row, equity_report
from test_income_selection import NAME, OCI, _combined, _with_income
from test_income_statement import _cumulative, _report, _row, _typed_row
from test_kap_acquisition import _export, kap
from test_insurance_statement import _heading
from test_standardization import _balance_row


def _fact(frame: pd.DataFrame, row: int, column: int) -> dict:
    """Look up a cell using its labels even after pandas reorders the axes."""
    return frame.attrs["observations"][frame.index[row], frame.columns[column]]


def _q3(raw: bytes) -> bytes:
    return raw.replace(b"Current Period 31.12.2025", b"Current Period 30.09.2025", 1).replace(
        b"<div>Period:4</div>", b"<div>Period:3</div>")


@pytest.mark.parametrize("standardized", [False, True])
def test_wide_catalog_round_trip_keeps_full_evidence(tmp_path: Path, standardized: bool) -> None:
    path = tmp_path / "history.sqlite"
    raw = balance()
    admit(SQLiteCatalog(path), raw)
    company = kf.Company("TEST", catalog=path)
    filters = dict(period="2025-Q4", comparative=True, standardized=standardized)
    long = company.balance_sheet(**filters)
    wide = company.balance_sheet(presentation="wide", **filters)
    assert wide.shape == (3, 2) and wide.index.is_unique and wide.columns.is_unique
    assert wide.columns.get_level_values("period_end").tolist() == [date(2024, 12, 31), date(2025, 12, 31)]
    assert wide.columns.get_level_values("period_relation").tolist() == ["PREVIOUS", "CURRENT"]
    assert wide.index.get_level_values("account").tolist() == long.account.unique().tolist()
    assert ("account_id" in wide.index.names) == standardized
    assert all(dtype == object for dtype in wide.dtypes)
    assert wide.iat[0, 1].as_tuple() == Decimal("1234.5600").as_tuple()
    assert wide.iat[1, 1] == Decimal(0) and wide.iat[2, 1] is None
    assert wide.iat[1, 0] is None and _fact(wide, 1, 0)["value_status"] == "CONFLICTING_TITLE"
    assert _fact(wide, 2, 1)["value_status"] == "BLANK"
    assert wide.attrs["period_coverage"] == long.attrs["period_coverage"]
    records = {fact["value_span"]: fact for fact in long.to_dict("records")}
    assert len(wide.attrs["observations"]) == len(records)
    reverse = wide.iloc[::-1, ::-1]
    for i in range(len(reverse)):
        for j in range(len(reverse.columns)):
            fact = _fact(reverse, i, j)
            assert fact.pop("source_row") == reverse.index.get_level_values("source_row")[i]
            assert fact == records[fact["value_span"]]
            assert reverse.iat[i, j] == fact["amount"]
    # Mutating a record returned to a caller cannot overwrite the stored evidence.
    _fact(wide, 0, 1)["amount"] = None
    assert _fact(wide, 0, 1)["amount"] == wide.iat[0, 1]


def test_wide_multiple_periods_keep_missing_cells_and_all_blank_rows(tmp_path: Path) -> None:
    (tmp_path / "TEST_40_2025_3.xls").write_bytes(_q3(balance(cash="7")))
    raw = balance_report(_heading("general_role_210015", 3, "CURRENT ASSETS"),
                         _balance_row(4, "Cash and cash equivalents", "8", "0"),
                         _balance_row(50, "Additional", "", ""), presentation="1.000 TL")
    (tmp_path / NAME).write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    wide = company.balance_sheet(start="2025-09-30", end="2025-12-31", presentation="wide")
    assert wide.shape == (4, 2)
    assert wide.attrs["period_coverage"].available == ("2025-Q3", "2025-Q4")
    assert wide.iloc[0].tolist() == [Decimal(7), Decimal(8)]
    assert _fact(wide, 0, 0)["report_id"] != _fact(wide, 0, 1)["report_id"]
    assert wide.iloc[-1].tolist() == [None, None]
    assert (wide.index[-1], wide.columns[0]) not in wide.attrs["observations"]
    assert _fact(wide, -1, 1)["value_status"] == "BLANK"
    with pytest.raises(kf.CoverageError):
        company.balance_sheet(start="2025-06-30", end="2025-12-31", presentation="wide")


@pytest.mark.parametrize("units", ["TL", "Other"])
def test_wide_units_never_share_a_row_with_a_different_basis(tmp_path: Path, units: str) -> None:
    (tmp_path / "TEST_40_2025_3.xls").write_bytes(_q3(balance(currency=units)))
    (tmp_path / NAME).write_bytes(balance())
    frame = kf.Company("TEST", data_path=tmp_path).balance_sheet(presentation="wide")
    assert frame.shape == (6, 2)
    assert frame.iat[0, 1] is None and frame.iat[3, 0] is None
    assert _fact(frame, 0, 0)["scale"] == (1 if units == "TL" else None)
    assert _fact(frame, 3, 1)["scale"] == 1000
    assert frame.index.get_level_values("scale")[3] == 1000


def test_same_caption_distinct_rows_and_all_blank_period_survive(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(balance_report(_balance_row(4, "Repeated", "1", ""),
                                                _balance_row(22, "Repeated", "2", "")))
    wide = kf.Company("TEST", data_path=tmp_path).balance_sheet(presentation="wide", comparative=True)
    assert wide.shape == (2, 2)
    assert wide.index.get_level_values("source_row").tolist() == ["4", "22"]
    assert wide.iloc[:, 0].tolist() == [None, None]
    assert wide.iloc[:, 1].tolist() == [Decimal(1), Decimal(2)]


@pytest.mark.parametrize("standardized", [False, True])
def test_duplicate_coordinates_rejected_even_for_equal_or_missing_values(tmp_path: Path, standardized: bool) -> None:
    row = _balance_row(4, "Cash and cash equivalents", "", "0")
    (tmp_path / NAME).write_bytes(balance_report(row, row))
    company = kf.Company("TEST", data_path=tmp_path)
    assert len(company.balance_sheet(standardized=standardized)) == 2
    with pytest.raises(kf.AmbiguousDataError, match="Competing observations"):
        company.balance_sheet(presentation="wide", standardized=standardized)


def test_competing_versions_require_a_choice_and_respect_cutoff(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(balance(cash="1"))
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(balance(cash="2", publication="10.02.2026"))
    company = kf.Company("TEST", data_path=tmp_path)
    with pytest.raises(kf.AmbiguousDataError, match="Multiple filings"):
        company.balance_sheet(presentation="wide", filing="all")
    first = company.balance_sheet(presentation="wide", as_of="2026-02-06")
    latest = company.balance_sheet(presentation="wide")
    assert first.iat[0, 0] == Decimal(1) and latest.iat[0, 0] == Decimal(2)
    assert _fact(first, 0, 0)["report_id"] != _fact(latest, 0, 0)["report_id"]
    pinned = company.balance_sheet(presentation="wide", report_id=_fact(first, 0, 0)["report_id"])
    pd.testing.assert_frame_equal(first, pinned)


def test_overlapping_comparatives_from_different_filings_raise(tmp_path: Path) -> None:
    (tmp_path / "TEST_40_2025_3.xls").write_bytes(_q3(balance()))
    (tmp_path / NAME).write_bytes(balance())
    company = kf.Company("TEST", data_path=tmp_path)
    with pytest.raises(kf.AmbiguousDataError, match="Competing observations"):
        company.balance_sheet(comparative=True, presentation="wide")


def test_grouped_wide_income_intervals_and_sections(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(_with_income(_combined()))
    company = kf.Company("TEST", data_path=tmp_path)
    frames = company.statements(presentation="wide", standardized=True, comparative=True,
                                include_comprehensive_income=True)
    assert len(frames) == 5
    assert len({_fact(frame, 0, 0)["capture_id"] for frame in frames.values()}) == 1
    income = frames["income_statement"]
    assert income.shape == (3, 4) and frames[OCI].shape == (2, 4)
    assert income.columns.get_level_values("period_start").tolist() == [
        date(2024, 1, 1), date(2024, 7, 1), date(2025, 1, 1), date(2025, 7, 1)]
    assert income.columns.get_level_values("duration_label")[-1] == "3 Months"
    assert income.index.get_level_values("account_id").tolist() == [
        "income.net_profit.owners", "oci.total", "comprehensive_income.owners"]
    assert _fact(income, 2, 3) == _fact(frames[OCI], 1, 3)
    short = company.comprehensive_income_statement(presentation="wide", duration="three_month")
    assert short.shape == (2, 1)
    assert short.iat[1, 0].as_tuple() == Decimal("-1234.5600").as_tuple()


def test_bank_buckets_stay_distinct(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(bank_report(bank_row("1", "", "2", "3", "4", "5")))
    frame = kf.Company("TEST", data_path=tmp_path).balance_sheet(presentation="wide", comparative=True)
    assert frame.index.get_level_values("qualifier").tolist() == ["TC", "FC", "Total"]
    assert frame.iloc[:, 1].tolist() == [Decimal(1), None, Decimal(2)]
    assert len({_fact(frame, i, 1)["dimension_evidence_id"] for i in range(3)}) == 3


def test_equity_hierarchy_and_subtotals_remain_distinct(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(equity_report(Family.GENERAL))
    frame = kf.Company("TEST", data_path=tmp_path).equity_statement(presentation="wide", comparative=True)
    assert frame.shape == (16, 2)
    paths = frame.index.get_level_values("dimension_path")
    assert paths[0][-1] == paths[2][-1] == "Reserves" and paths[0] != paths[2]
    assert frame.index.get_level_values("is_subtotal").tolist()[:4] == [False, True, False, True]
    assert _fact(frame, 0, 0)["row_ordinal"] != _fact(frame, 0, 1)["row_ordinal"]
    assert _fact(frame, 0, 1)["column_dimension"].source_index == "4"


def test_typed_children_use_parent_identity_and_keep_unknown_units(tmp_path: Path) -> None:
    raw = _report(_row(2, "A", ("", ""), typed_parent=True), _typed_row("1", ""),
                  _row(3, "B", ("", ""), typed_parent=True), _typed_row("2", ""), headers=_cumulative())
    (tmp_path / NAME).write_bytes(raw)
    frame = kf.Company("TEST", data_path=tmp_path).income_statement(presentation="wide")
    assert frame.index.get_level_values("source_row").tolist() == ["2", "typed:2", "3", "typed:3"]
    assert _fact(frame, 1, 0)["currency"] is None and _fact(frame, 3, 0)["scale"] is None


def test_automatic_wide_cache_preserves_snapshot_metadata(tmp_path: Path, kap) -> None:
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite"
    current = kf.Company("TEST", cache_path=path).balance_sheet(presentation="wide")
    calls.clear()
    saved = kf.Company("TEST", cache_path=path, offline=True).balance_sheet(presentation="wide")
    assert not calls
    assert current.attrs["kap_coverage"] == "latest_public_listing"
    assert saved.attrs["kap_coverage"] == "offline_snapshot"
    assert _fact(saved, 0, 0)["source_location"].verified_url == _export("42")
    pd.testing.assert_frame_equal(current, saved)
