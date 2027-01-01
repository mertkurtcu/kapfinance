"""Income views over synthetic combined and separate KAP statement layouts."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import _local_archive, _statement_session
from kapfinance._catalog_interpretations import SQLiteCatalog
from test_banking_income_and_off_balance_sheet import _duration_report
from test_company import admit
from test_income_statement import _cumulative, _heading, _report, _row
from test_insurance_statement import _report as insurance_report
from test_metadata_resolution import duration
from test_statement_session import METHODS, _complete


NAME = "TEST_42_2025_4.xls"
OCI = "comprehensive_income_statement"


def _headers() -> list:
    return [*_cumulative(), duration("01.07.2025", "30.09.2025", short=True),
            duration("01.07.2024", "30.09.2024", short=True, previous=True)]


def _combined() -> bytes:
    """Include identical account labels in distinct, explicitly headed sections."""
    return _report(
        _heading(1, "PROFIT (LOSS)"),
        _row(62, "Owners of Parent", ("23", "21", "7", "6")),
        _heading(71, " OTHER COMPREHENSIVE INCOME "),
        _row(147, "OTHER COMPREHENSIVE INCOME (LOSS)", ("3", "4", "", "0")),
        _row(151, "Owners of Parent", ("26", "25", "-1.234,5600", "5")),
        headers=_headers(),
    )


def _with_income(*tables: bytes) -> bytes:
    """Insert one combined table or a pair of income tables in a complete historical filing."""
    raw = _complete()
    header = b'<table class="financial-header-table">'
    start = raw.rindex(header, 0, raw.index(b"tbl_general_role_310003"))
    end = raw.index(header, start + 1)
    parts = []
    for table in tables:
        marker = b"tbl_general_role_31" if b"tbl_general_role_31" in table else b"tbl_general_role_42"
        pos = table.index(marker)
        parts.append(table[table.rindex(header, 0, pos):table.index(header, pos)])
    return raw[:start] + b"".join(parts) + raw[end:]


def test_duration_views_preserve_the_original_cells_and_defaults(tmp_path: Path) -> None:
    raw = _combined()
    path = tmp_path / "catalog.sqlite"
    report_id, _, _ = admit(SQLiteCatalog(path), raw)
    company = kf.Company("TEST", catalog=path)
    filters = dict(comparative=True, standardized=True)
    original = company.income_statement(**filters)
    pd.testing.assert_frame_equal(original, company.income_statement(duration="all", **filters))
    assert len(original) == 12
    for key, mask in [("cumulative", original.duration_label.isna()),
                      ("three_month", original.duration_label == "3 Months")]:
        frame = company.income_statement(duration=key, **filters)
        pd.testing.assert_frame_equal(frame, original[mask].reset_index(drop=True))
        assert frame.attrs == original.attrs
        assert set(frame.report_id) == {report_id}
        assert set(frame.period_start) == {date(year, 1 if key == "cumulative" else 7, 1)
                                           for year in (2024, 2025)}
    short = company.comprehensive_income_statement(duration="three_month", **filters)
    assert short.account_id.tolist() == ["oci.total"] * 2 + ["comprehensive_income.owners"] * 2
    assert short.amount.tolist() == [None, Decimal(0), Decimal("-1234.5600"), Decimal(5)]
    assert short.amount.iloc[2].as_tuple() == Decimal("-1234.5600").as_tuple()
    span = short.value_span.iloc[2]
    assert b"-1.234,5600" in raw[span.start_byte:span.end_byte_exclusive]
    assert set(short.statement_role) == {"general_role_310003"}
    assert set(short.period_evidence_id) == set(original[original.duration_label.notna()].period_evidence_id)
    prior = company.comprehensive_income_statement(report_id=report_id, duration="three_month",
                                                    comparative=True, end="2024-09-30", presentation="simple")
    assert set(prior.period_relation) == {"PREVIOUS"}
    assert prior.amount.tolist() == [Decimal(0), Decimal(5)]
    assert prior.source.iloc[1].value_span == short.value_span.iloc[3]


def test_grouped_combined_views_share_one_parse_and_leave_other_periods_alone(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(_with_income(_combined()))
    company = kf.Company("TEST", data_path=tmp_path)
    with patch.object(_statement_session, "parse_statement", wraps=_statement_session.parse_statement) as parse:
        frames = company.statements(income_duration="three_month", include_comprehensive_income=True)
    assert parse.call_count == 3
    assert tuple(frames) == METHODS + (OCI,)
    assert len({frame.capture_id.iloc[0] for frame in frames.values()}) == 1
    assert len(frames["income_statement"]) == 3
    assert len(frames[OCI]) == 2
    for name in ("income_statement", OCI):
        assert set(frames[name].duration_label) == {"3 Months"}
        assert set(frames[name].period_relation) == {"CURRENT"}
    for name in ("balance_sheet", "cash_flow", "equity_statement"):
        assert frames[name].duration_label.isna().all()
    expected = frames["income_statement"].iloc[1:].reset_index(drop=True)
    pd.testing.assert_frame_equal(frames[OCI], expected)


def test_historical_separate_roles_retain_their_own_units_periods_and_sources(tmp_path: Path) -> None:
    profit = _report(_row(15, "Revenue", ("12", "13")), headers=_cumulative())
    profit = profit.replace(b"role_310003", b"role_310000")
    other = _report(_row(79, "OTHER COMPREHENSIVE INCOME (LOSS)", ("2", "3", "4", "5")),
                    headers=_headers()).replace(b"role_310003", b"role_420000")
    other = other.replace(b"1.000.000 TL", b"1.000 TL")
    (tmp_path / NAME).write_bytes(_with_income(profit, other))
    company = kf.Company("TEST", data_path=tmp_path)
    frames = company.statements(standardized=True, include_comprehensive_income=True)
    income = frames["income_statement"]
    oci = frames[OCI]
    assert income.statement_role.tolist() == ["general_role_310000"]
    assert oci.statement_role.tolist() == ["general_role_420000"] * 2
    assert income.scale.iloc[0] == 1000000 and oci.scale.iloc[0] == 1000
    assert oci.statement_ordinal.iloc[0] == income.statement_ordinal.iloc[0] + 1
    assert oci.capture_id.iloc[0] == income.capture_id.iloc[0]
    assert oci.account_id.tolist() == ["oci.total"] * 2
    assert company.comprehensive_income_statement(duration="three_month").amount.tolist() == [Decimal(4)]
    with pytest.raises(kf.DataUnavailableError):
        company.income_statement(duration="three_month")


def test_banking_oci_uses_its_own_table_including_profit(tmp_path: Path) -> None:
    role = "banks_role_420005"
    raw = _duration_report(
        _row(2, "Profit", ("11", "9", "3", "4"), role=role),
        _row(3, "OTHER COMPREHENSIVE INCOME", ("7", "", "0", "5"), role=role),
        headers=_headers(), role=role,
    )
    (tmp_path / NAME).write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    frame = company.comprehensive_income_statement(duration="cumulative", scope="consolidated")
    assert frame.amount.tolist() == [Decimal(11), Decimal(7)]
    assert set(frame.statement_role) == {role}
    assert frame.section.isna().all()
    assert set(frame.period_start) == {date(2025, 1, 1)}
    with pytest.raises(kf.DataUnavailableError):
        company.comprehensive_income_statement(scope="unconsolidated")


@pytest.mark.parametrize("quarter,end", [("1", "31.03"), ("4", "31.12")])
def test_no_short_interval_inferred_from_ordinary_columns(tmp_path: Path, quarter: str, end: str) -> None:
    raw = _report(_heading(1, "OTHER COMPREHENSIVE INCOME"), _row(2, "Result", ("0", "1")),
                  headers=_cumulative(end + ".2025", end + ".2024"))
    raw = raw.replace(b"Period:4", f"Period:{quarter}".encode())
    (tmp_path / f"TEST_42_2025_{quarter}.xls").write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    for read in (company.income_statement, company.comprehensive_income_statement):
        assert read(duration="cumulative").amount.iloc[0] == Decimal(0)
        with pytest.raises(kf.CoverageError) as error:
            read(period=f"2025-Q{quarter}", duration="three_month", comparative=True)
        assert error.value.coverage.missing == (f"2025-Q{quarter}",)


def test_no_version_fallback_or_account_label_inference(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(_combined())
    revised = _report(_row(147, "OTHER COMPREHENSIVE INCOME", ("90", "80")), headers=_cumulative())
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(revised.replace(b"06.02.2026", b"10.02.2026"))
    company = kf.Company("TEST", data_path=tmp_path)
    assert company.income_statement().amount.tolist() == [Decimal(90)]
    with pytest.raises(kf.DataUnavailableError):
        company.income_statement(duration="three_month")
    with pytest.raises(kf.DataUnavailableError):
        company.comprehensive_income_statement()
    prior = company.comprehensive_income_statement(duration="three_month", as_of="2026-02-06")
    assert prior.amount.tolist() == [None, Decimal("-1234.5600")]


def test_insurance_income_does_not_imply_comprehensive_income(tmp_path: Path) -> None:
    role = "insurance_role_310010"
    raw = insurance_report(role, _row(3, "Premium", ("1", "2", "3", "4"), role=role), headers=_headers())
    (tmp_path / NAME).write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    assert company.income_statement(duration="three_month").amount.tolist() == [Decimal(3)]
    with pytest.raises(kf.DataUnavailableError):
        company.comprehensive_income_statement()


@pytest.mark.parametrize("changed", ["01.07.2025 - 31.08.2025", "01.07.2024 - 30.09.2025",
                                     "01.01.2025 - 30.09.2025", "01.06.2025 - 31.08.2025"])
def test_contradictory_short_headers_fail_explicit_selection(tmp_path: Path, changed: str) -> None:
    raw = _combined().replace(b"01.07.2025 - 30.09.2025", changed.encode())
    (tmp_path / NAME).write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    with pytest.raises(kf.AmbiguousDataError, match="interval"):
        company.income_statement(duration="three_month")


@pytest.mark.parametrize("start,end", [("01.12.2023", "29.02.2024"), ("15.05.2025", "14.08.2025")])
def test_explicit_fiscal_intervals_follow_source_dates(tmp_path: Path, start: str, end: str) -> None:
    headers = [duration(start, end, short=True), duration("01.01.2023", "31.03.2023", short=True, previous=True)]
    (tmp_path / NAME).write_bytes(_report(_row(2, "Amount", ("1", "2")), headers=headers))
    company = kf.Company("TEST", data_path=tmp_path)
    frame = company.income_statement(duration="three_month")
    assert frame.period_start.iloc[0].strftime("%d.%m.%Y") == start
    assert frame.period_end.iloc[0].strftime("%d.%m.%Y") == end
    with pytest.raises(kf.DataUnavailableError):
        company.income_statement(duration="cumulative")


def test_competing_unlabelled_intervals_cannot_both_be_selected_as_cumulative(tmp_path: Path) -> None:
    (tmp_path / NAME).write_bytes(_combined().replace(b" 3 Months", b""))
    company = kf.Company("TEST", data_path=tmp_path)
    with pytest.raises(kf.AmbiguousDataError, match="Competing income periods"):
        company.income_statement(duration="cumulative")


def test_comparative_short_interval_cannot_supply_current_coverage(tmp_path: Path) -> None:
    raw = _combined().replace(b"Period:4", b"Period:3")
    (tmp_path / "TEST_42_2025_3.xls").write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    with pytest.raises(kf.CoverageError) as error:
        company.comprehensive_income_statement(start="2024-07-01", end="2024-09-30",
                                               duration="three_month", comparative=True)
    assert error.value.coverage.missing == ("2024-Q3",)
    assert error.value.coverage.available == ()


@pytest.mark.parametrize("method,filters", [
    ("income_statement", {"duration": "annual"}),
    (OCI, {"duration": None}),
    ("statements", {"income_duration": True}),
    ("statements", {"include_comprehensive_income": 1}),
])
def test_invalid_selection_rejected_before_discovery(tmp_path: Path, method: str, filters: dict) -> None:
    company = kf.Company("TEST", data_path=tmp_path)
    with patch.object(_local_archive, "_index", side_effect=AssertionError), pytest.raises(ValueError):
        getattr(company, method)(**filters)
