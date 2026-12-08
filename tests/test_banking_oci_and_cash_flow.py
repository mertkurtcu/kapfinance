"""Focused source-backed coverage for banking OCI and cash flow."""

from datetime import date
from decimal import Decimal, localcontext

import pytest

from kapfinance._banking_cash_flow_statement import parse_banking_cash_flow_statement
from kapfinance._banking_oci_statement import parse_banking_oci_statement
from kapfinance._general_statement import LayoutIssue, ValueStatus
from kapfinance.metadata import PeriodKind, PeriodRelation

from test_balance_sheet import _checked_slice
from test_banking_income_and_off_balance_sheet import _duration_report, _parse
from test_income_statement import _cumulative, _row
from test_metadata_resolution import duration


_OCI = "banks_role_420005"
_CASH = "banks_role_510007"
_FINANCING = "CASH FLOWS FROM (USED IN) FINANCING ACTIVITIES"
_FX = "Effect of Change in Foreign Exchange Rate on Cash and Cash Equivalents"


@pytest.mark.parametrize("explicit_quarter", [False, True])
def test_oci_preserves_its_own_reported_periods_and_exact_values(explicit_quarter):
    headers = _cumulative() if explicit_quarter else _cumulative("31.03.2025", "31.03.2024")
    periods = [None, None]
    if explicit_quarter:
        headers += [duration("01.07.2025", "30.09.2025", short=True),
                    duration("01.07.2024", "30.09.2024", short=True, previous=True)]
        periods += ["3 Months", "3 Months"]
    values = ('<div title="-1234567890.01200">-1.234.567.890,01200</div>', "", "0", "1")
    raw = _duration_report(
        _row(2, "Profit &amp; loss", values[:len(headers)], role=_OCI),
        _row(3, "OTHER COMPREHENSIVE INCOME", ("4", "5", "", "0")[:len(headers)], role=_OCI),
        headers=headers, role=_OCI,
    )
    with localcontext() as context:
        context.prec = 3
        stmt = _parse(parse_banking_oci_statement, raw)

    assert stmt.presentation.role_raw == _OCI
    assert (stmt.presentation.currency, stmt.presentation.monetary_scale,
            stmt.presentation.scope.value) == ("TRY", 1000000, "consolidated")
    profit, other = stmt.rows
    assert stmt.issues == () and profit.issue is other.issue is None
    assert profit.label.raw_text == "Profit & loss"
    assert b"Profit &amp; loss" in _checked_slice(raw, profit.label.span)
    assert profit.footnote.raw_text == "note 1"
    first, second = profit.values[:2]
    assert first.reported_amount.as_tuple() == Decimal("-1234567890.01200").as_tuple()
    assert b'-1234567890.01200' in _checked_slice(raw, first.evidence.span)
    assert second.status is ValueStatus.BLANK and second.reported_amount is None
    assert [c.context.raw_literal for c in profit.values] == headers
    assert [c.context.duration_label for c in profit.values] == periods
    assert [c.context for c in other.values] == [c.context for c in profit.values]
    assert all(c.context.period_kind is PeriodKind.DURATION and c.dimension_context is None
               for row in stmt.rows for c in row.values)


@pytest.mark.parametrize("inflation_value", ["0", "-1,2500"])
def test_cash_flow_keeps_section_boundaries_and_separate_reported_effects(inflation_value):
    heading = (f'<tr class="{_CASH}-row-36 abstract-row"><td></td>'
               f'<td class="taxonomy-field-title">{_FINANCING}</td></tr>')
    raw = _duration_report(
        heading,
        _row(37, "Net cash flows from (used in) financing activities", ("1,450", "2"), role=_CASH),
        _row(44, "INFLATION EFFECT ON CASH AND CASH EQUIVALENTS", ("", inflation_value), role=_CASH),
        _row(45, _FX, ("-1,5000", ""), role=_CASH),
        _row(46, "Cash and Cash Equivalents at Beginning of the Period", ("3", "4"), role=_CASH),
        headers=_cumulative(), role=_CASH,
    )
    stmt = _parse(parse_banking_cash_flow_statement, raw)
    finance, inflation, fx, opening = stmt.rows
    assert stmt.presentation.role_raw == _CASH
    assert stmt.issues == () and all(row.issue is None for row in stmt.rows)
    assert finance.section_heading.raw_text == _FINANCING
    assert _FINANCING.encode() in _checked_slice(raw, finance.section_heading.span)
    assert fx.section_heading is inflation.section_heading is opening.section_heading is None
    assert fx.label.raw_text == _FX and b"Foreign Exchange Rate" in _checked_slice(raw, fx.label.span)
    assert inflation.label.raw_text == "INFLATION EFFECT ON CASH AND CASH EQUIVALENTS"
    assert fx.values[0].reported_amount.as_tuple() == Decimal("-1.5000").as_tuple()
    assert fx.values[1].status is inflation.values[0].status is ValueStatus.BLANK
    assert fx.values[1].reported_amount is inflation.values[0].reported_amount is None
    assert inflation.values[1].status is ValueStatus.PRESENT
    assert inflation.values[1].reported_amount.as_tuple() == Decimal(inflation_value.replace(",", ".")).as_tuple()
    assert opening.values[0].context.start == date(2025, 1, 1)
    assert opening.values[1].context.end == date(2024, 9, 30)
    assert [c.context.relation for c in opening.values] == [PeriodRelation.CURRENT, PeriodRelation.PREVIOUS]
    assert all(c.context.duration_label is None and c.dimension_context is None for row in stmt.rows for c in row.values)


def test_incomplete_cash_flow_row_preserves_value_without_shifting_period():
    raw = _duration_report(_row(44, _FX, ("-5",), role=_CASH), headers=_cumulative(), role=_CASH)
    row, = _parse(parse_banking_cash_flow_statement, raw).rows
    cell, = row.values
    assert row.issue is LayoutIssue.VALUE_GRID_MISMATCH
    assert cell.reported_amount == Decimal(-5) and cell.context is None
