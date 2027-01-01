"""Company queries over synthetic, source-verified catalogs."""

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.enumeration import Family, enumerate_source
from kapfinance.metadata import MetadataConfig, SourceSpan, extract_metadata

from test_balance_sheet import _report as balance_report
from test_banking_balance_sheet import _report as bank_report, _row as bank_row
from test_cash_flow_statement import _report as cash_report, _row as cash_row
from test_equity_statement import _report as equity_report
from test_income_statement import _report as income_report, _row as income_row, _cumulative
from test_insurance_statement import _heading
from test_report_enumeration import source
from test_standardization import _balance_row


def admit(catalog, raw, *, name="TEST_0042_2025_4.xls", config=MetadataConfig()):
    capture = source(raw, name)
    enumeration = enumerate_source(capture)
    metadata = extract_metadata(capture, enumeration.interpretation, config=config)
    catalog.store_source(capture)
    catalog.store_enumeration(uuid4(), enumeration)
    execution = uuid4()
    catalog.store_metadata(execution, metadata, config=config)
    report = metadata.interpretation.report_metadata
    return report.report_ref.report_id, capture, str(execution)


def balance(*, cash="1.234,5600", publication="06.02.2026 10:20:30", currency="1.000 TL"):
    role = "general_role_210015"
    return balance_report(
        _heading(role, 3, "CURRENT ASSETS"),
        _balance_row(4, "Cash and cash equivalents", cash, ""),
        _balance_row(22, "Trade Receivables", "0", '<span title="42">43</span>'),
        _balance_row(23, "Custom account", "", "7"),
        presentation=currency,
    ).replace(b"06.02.2026 10:20:30", publication.encode())


def test_company_default_and_standardized_preserve_original_facts(tmp_path, monkeypatch):
    path = tmp_path / "catalog.sqlite"
    source_label = b"\n  Cash and cash equivalents\t\n"
    raw = balance().replace(b"Cash and cash equivalents", source_label, 1)
    report, capture, execution = admit(SQLiteCatalog(path), raw)
    original_db = path.read_bytes()
    monkeypatch.setenv("KAPFINANCE_CATALOG", str(path))
    company = kf.Company(" tEsT ")
    frame = company.balance_sheet()
    assert isinstance(frame, pd.DataFrame)
    assert frame.amount.tolist() == [Decimal("1234.5600"), Decimal(0), None]
    assert frame.amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    assert frame.period_end.tolist() == [date(2025, 12, 31)] * 3
    assert frame.period_start.tolist() == [None] * 3
    assert frame.scope.tolist() == ["consolidated"] * 3
    assert frame.currency.tolist() == ["TRY"] * 3 and frame.scale.tolist() == [1000] * 3
    assert "account_id" not in frame
    row = frame.iloc[0]
    assert row.account == "Cash and cash equivalents"
    span = row.account_span
    assert SourceSpan.from_slice(raw, span.start_byte, span.end_byte_exclusive) == span
    assert source_label in raw[span.start_byte:span.end_byte_exclusive]
    assert (row.report_id, row.document_sha256, row.capture_id, row.metadata_execution_id) == (
        report, capture.document.sha256, str(capture.capture.capture_id), execution,
    )
    assert row.source_location == capture.capture.location
    span = row.value_span
    assert SourceSpan.from_slice(raw, span.start_byte, span.end_byte_exclusive) == span
    assert b"1.234,5600" in raw[span.start_byte:span.end_byte_exclusive]

    prior = company.balance_sheet(end="2024-12-31", comparative=True, standardized=True)
    assert set(prior.period_relation) == {"PREVIOUS"}
    assert set(prior.period_end) == {date(2024, 12, 31)}
    assert prior.amount.tolist() == [None, None, Decimal(7)]
    assert prior.value_status.tolist() == ["BLANK", "CONFLICTING_TITLE", "PRESENT"]
    assert prior.account_id.tolist() == ["assets.cash_equivalents", "assets.current.trade_receivables", None]
    assert prior.iloc[-1].account == "Custom account"
    assert prior.iloc[-1].mapping_status == "unmapped"
    assert path.read_bytes() == original_db


@pytest.mark.parametrize(
    "method,raw",
    [
        pytest.param("balance_sheet", balance_report(_balance_row(4, "Other movements", "1", "2")),
                     id="balance_sheet"),
        pytest.param("income_statement", income_report(income_row(15, "Other movements", ("1", "2")),
                                                       headers=_cumulative()), id="income_statement"),
        pytest.param("cash_flow", cash_report(cash_row(2, "Other movements", "1", "2")), id="cash_flow"),
        pytest.param("equity_statement", equity_report(Family.GENERAL), id="equity_statement"),
    ],
)
def test_company_projects_single_line_account_labels(tmp_path, method, raw):
    source_label = b"\n\tOther&nbsp;  movements\n    &amp; adjustments \t"
    raw = raw.replace(b"Other movements", source_label)
    path = tmp_path / "catalog.sqlite"
    report_id, _, _ = admit(SQLiteCatalog(path), raw)
    read = getattr(kf.Company("TEST", catalog=path), method)
    frame = read(report_id=report_id, comparative=True)
    assert "Other movements & adjustments" in frame.account.tolist()
    assert all(label == " ".join(label.split()) for label in frame.account)
    for span in frame.loc[frame.account == "Other movements & adjustments", "account_span"]:
        assert source_label in raw[span.start_byte:span.end_byte_exclusive]
    standardized = read(report_id=report_id, comparative=True, standardized=True)
    pd.testing.assert_frame_equal(frame, standardized[frame.columns])


def test_history_cutoff_filters_before_choosing_versions_and_deduplicates_captures(tmp_path):
    paths = [tmp_path / f"{i}.sqlite" for i in range(2)]
    a, b = map(SQLiteCatalog, paths)
    original = balance()
    first, _, _ = admit(a, original)
    revised, _, _ = admit(b, balance(cash="99", publication="10.02.2026"), name="TEST_0043_2025_4.xls")
    admit(b, original)
    company = kf.Company("TEST", catalog=paths)

    assert company.balance_sheet().report_id.unique().tolist() == [revised]
    assert company.balance_sheet(filing="first").report_id.unique().tolist() == [first]
    assert company.balance_sheet(filing="all").report_id.unique().tolist() == [first, revised]
    assert company.balance_sheet(report_id=first).report_id.unique().tolist() == [first]
    assert set(company.balance_sheet(as_of="2026-02-06").report_id) == {first}
    with pytest.raises(kf.DataUnavailableError, match="match the query"):
        company.balance_sheet(as_of="2026-02-05")
    with pytest.raises(kf.DataUnavailableError):
        company.balance_sheet(as_of="2026-02-09", report_id=revised)
    with pytest.raises(kf.DataUnavailableError):
        company.balance_sheet(period="2025-Q3")
    with pytest.raises(ValueError, match="as_of"):
        company.balance_sheet(as_of=datetime(2026, 2, 6, 10))


def test_missing_publication_and_same_day_filings_require_explicit_selection(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    unknown, _, _ = admit(catalog, balance(publication="unknown"))
    known, _, _ = admit(catalog, balance(), name="TEST_0043_2025_4.xls")
    company = kf.Company("TEST", catalog=path)
    with pytest.raises(kf.AmbiguousDataError, match="Missing publication date"):
        company.balance_sheet()
    assert set(company.balance_sheet(as_of="2026-02-06").report_id) == {known}
    assert company.balance_sheet(report_id=unknown).publication_date.tolist() == [None] * 3

    admit(catalog, balance(cash="2"), name="TEST_0044_2025_4.xls")
    with pytest.raises(kf.AmbiguousDataError, match="share publication date"):
        company.balance_sheet(as_of="2026-02-06")


def test_date_range_ignores_unrelated_filing_ties(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    selected, _, _ = admit(catalog, balance())
    for number, cash in ((45, "11"), (46, "12")):
        raw = balance(cash=cash, publication="01.11.2025").replace(
            b"Current Period 31.12.2025", b"Current Period 30.09.2025", 1,
        ).replace(b"<div>Period:4</div>", b"<div>Period:3</div>")
        admit(catalog, raw, name=f"TEST_{number}_2025_3.xls")
    company = kf.Company("TEST", catalog=path)
    with pytest.raises(kf.AmbiguousDataError, match="share publication date"):
        company.balance_sheet()
    assert set(company.balance_sheet(start="2025-12-01").report_id) == {selected}


def test_date_range_does_not_fall_back_to_a_superseded_filing(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    first, _, _ = admit(catalog, balance())
    revised = balance(publication="10.02.2026").replace(
        b"Current Period 31.12.2025", b"Current Period 30.12.2025", 1,
    )
    admit(catalog, revised, name="TEST_0043_2025_4.xls")
    company = kf.Company("TEST", catalog=path)

    with pytest.raises(kf.DataUnavailableError):
        company.balance_sheet(start="2025-12-31")
    assert set(company.balance_sheet(start="2025-12-31", as_of="2026-02-06").report_id) == {first}


def test_scope_selection_and_unknown_units(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    consolidated, _, _ = admit(catalog, balance())
    raw = balance(currency="Other").replace(b">Consolidated<", b">Unconsolidated<", 1)
    standalone, _, _ = admit(catalog, raw, name="TEST_0043_2025_4.xls")
    company = kf.Company("TEST", catalog=path)
    with pytest.raises(kf.AmbiguousDataError, match="scope"):
        company.balance_sheet()
    assert set(company.balance_sheet(scope="consolidated").report_id) == {consolidated}
    frame = company.balance_sheet(scope="unconsolidated")
    assert set(frame.report_id) == {standalone}
    assert frame.currency.tolist() == frame.scale.tolist() == [None] * 3
    with pytest.raises(kf.DataUnavailableError):
        company.balance_sheet(scope="unknown")
    preferred = kf.Company("TEST", catalog=path, scope="consolidated")
    assert set(preferred.balance_sheet().report_id) == {consolidated}
    assert set(preferred.balance_sheet(scope="unconsolidated").report_id) == {standalone}
    with pytest.raises(ValueError):
        kf.Company("TEST", catalog=path, scope="either")
    with pytest.raises(ValueError, match="presentation"):
        preferred.balance_sheet(presentation="unknown")


def test_local_coverage_requires_current_observations_and_selected_scope(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    admit(catalog, balance())
    q3 = balance(publication="01.11.2025").replace(
        b"Current Period 31.12.2025", b"Current Period 30.09.2025", 1,
    ).replace(b"<div>Period:4</div>", b"<div>Period:3</div>")
    admit(catalog, q3.replace(b">Consolidated<", b">Unconsolidated<", 1), name="TEST_0043_2025_3.xls")
    company = kf.Company("TEST", catalog=path, scope="consolidated")

    with pytest.raises(kf.CoverageError) as error:
        company.balance_sheet(start="2024-12-31", end="2025-12-31", comparative=True)
    coverage = error.value.coverage
    assert coverage.available == ("2025-Q4",)
    assert coverage.missing == ("2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3")
    assert coverage.unsupported == ()

    admit(catalog, q3, name="TEST_0044_2025_3.xls")
    frame = company.balance_sheet(start="2025-09-30", end="2025-12-31", comparative=True)
    assert frame.attrs["period_coverage"] == kf.PeriodCoverage(
        ("2025-Q3", "2025-Q4"), ("2025-Q3", "2025-Q4"), (), (),
    )
    assert frame.period_end.unique().tolist() == [date(2025, 9, 30), date(2025, 12, 31)]
    prior = company.balance_sheet(period="2025-Q4", end="2024-12-31", comparative=True)
    assert set(prior.period_end) == {date(2024, 12, 31)}


def test_simple_presentation_preserves_competing_labels_and_source_locators(tmp_path):
    path = tmp_path / "catalog.sqlite"
    raw = balance_report(
        _balance_row(4, "Same label", "1.234,5600", "5"),
        _balance_row(22, "Same label", "2", ""),
    )
    admit(SQLiteCatalog(path), raw)
    company = kf.Company("TEST", catalog=path)
    frame = company.balance_sheet(comparative=True, standardized=True, presentation="simple")
    original = company.balance_sheet(comparative=True, standardized=True)
    assert set(frame.account) == {"Same label"}
    assert frame.amount.tolist() == [Decimal("1234.5600"), Decimal(5), Decimal(2), None]
    assert frame.amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    assert frame.source.map(lambda item: item.value_span).tolist() == original.value_span.tolist()
    assert frame.source.map(lambda item: item.metadata_execution_id).tolist() == original.metadata_execution_id.tolist()
    assert frame.value_status.tolist() == original.value_status.tolist()
    assert frame.attrs == original.attrs
    assert str(frame.scale.dtype) == "Int64"
    assert len(frame.columns) < len(original.columns)


def test_income_cash_flow_and_equity_use_actual_column_and_block_periods(tmp_path):
    cases = [
        ("income_statement", income_report(income_row(15, "Revenue", ("1", "2")),
                                          headers=_cumulative("31.12.2025", "31.12.2024")),
         date(2025, 1, 1), date(2025, 12, 31)),
        ("cash_flow", cash_report(cash_row(2, "Cash", "1", "2")),
         date(2025, 1, 1), date(2025, 9, 30)),
        ("equity_statement", equity_report(Family.GENERAL),
         date(2025, 1, 1), date(2025, 12, 31)),
    ]
    for method, raw, start, end in cases:
        path = tmp_path / f"{method}.sqlite"
        admit(SQLiteCatalog(path), raw)
        read = getattr(kf.Company("TEST", catalog=path), method)
        frame = read(period="2025-Q4", start=end, end=end)
        assert set(frame.period_start) == {start}
        assert set(frame.period_end) == {end}
        assert set(frame.filing_quarter) == {4}
        if method == "equity_statement":
            assert {dimension.source_index for dimension in frame.column_dimension} == {"4", "7", "8", "10"}
            assert frame.column_dimension.iloc[0].path[-1].evidence.raw_text == "Reserves"


def test_bank_balance_sheet_keeps_distinct_qualifier_buckets(tmp_path):
    raw = bank_report(bank_row("1", "", "2", "3", "4", "5"))
    path = tmp_path / "bank.sqlite"
    admit(SQLiteCatalog(path), raw)
    frame = kf.Company("TEST", catalog=path).balance_sheet(scope="unconsolidated")
    assert frame.statement_role.tolist() == ["banks_role_210011"] * 3
    assert frame.qualifier.tolist() == ["TC", "FC", "Total"]
    assert frame.amount.tolist() == [Decimal(1), None, Decimal(2)]


def test_unsupported_grid_and_unavailable_catalog_are_explicit(tmp_path):
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(kf.DataUnavailableError, match="local Company catalog"):
        kf.Company("TEST", catalog=missing).balance_sheet()
    assert not missing.exists()

    path = tmp_path / "catalog.sqlite"
    raw = balance_report(_balance_row(4, "Cash", "1", "2"), contexts=["Current Period 31.02.2025",
                                                                   "Previous Period 31.12.2024"])
    admit(SQLiteCatalog(path), raw)
    with pytest.raises(kf.UnsupportedStatementError, match="UNRESOLVED_PERIOD"):
        kf.Company("TEST", catalog=path).balance_sheet()


def test_conflicting_accounts_remain_separate_and_unassigned(tmp_path):
    raw = balance_report(
        _heading("general_role_210015", 3, "CURRENT ASSETS"),
        _balance_row(4, "Cash and cash equivalents", "1", "2"),
        _balance_row(4, "Cash and cash equivalents", "3", "4"),
    )
    path = tmp_path / "catalog.sqlite"
    admit(SQLiteCatalog(path), raw)
    frame = kf.Company("TEST", catalog=path).balance_sheet(standardized=True)
    assert frame.amount.tolist() == [Decimal(1), Decimal(3)]
    assert frame.row_ordinal.nunique() == 2
    assert frame.account_id.tolist() == [None, None]
    assert frame.mapping_status.tolist() == ["conflicting", "conflicting"]


def test_competing_value_columns_raise_in_both_account_modes(tmp_path):
    path = tmp_path / "catalog.sqlite"
    raw = balance_report(_balance_row(4, "Cash", "1", "2"),
                         contexts=["Current Period 31.12.2025"] * 2)
    admit(SQLiteCatalog(path), raw)
    company = kf.Company("TEST", catalog=path)
    for standardized in (False, True):
        with pytest.raises(kf.AmbiguousDataError, match="Competing value columns"):
            company.balance_sheet(standardized=standardized)


def test_competing_interpretations_do_not_choose_an_arbitrary_snapshot(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    raw = balance()
    admit(catalog, raw)
    config = MetadataConfig()
    admit(catalog, raw, config=replace(config, max_contexts=config.max_contexts - 1))
    with pytest.raises(kf.AmbiguousDataError, match="Competing catalog interpretations"):
        kf.Company("TEST", catalog=path).balance_sheet(as_of="2026-02-06")
