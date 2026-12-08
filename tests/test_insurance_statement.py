"""Focused synthetic regressions for the internal insurance statement layouts."""

from datetime import date
from decimal import Decimal, localcontext

import pytest

from kapfinance._general_statement import LayoutIssue, ValueStatus
from kapfinance._insurance_statement import (
    parse_insurance_balance_sheet,
    parse_insurance_cash_flow_statement,
    parse_insurance_income_statement,
)
from kapfinance.enumeration import FAMILIES, Family
from kapfinance.metadata import PeriodKind, PeriodRelation

from test_balance_sheet import _checked_slice, _inputs
from test_income_statement import _cumulative, _row
from test_metadata_resolution import duration, fixture, instant


_BALANCE, _INCOME, _CASH, _EQUITY = FAMILIES[Family.INSURANCE]
_TECHNICAL = "I-TECHNICAL PART"
_NONTECHNICAL = "II- NON TECHNICAL PART"
_FINANCING = "CASH FLOWS FROM FINANCING ACTIVITIES"
_EXCHANGE = "EFFECTS OF EXCHANGE RATE DIFFERENCES ON CASH AND CASH EQUIVALENTS"


def _heading(role, number, label):
    return (f'<tr class="{role}-row-{number} abstract-row"><td></td>'
            f'<td class="taxonomy-field-title">{label}</td></tr>')


def _report(role, *rows, headers, currency="1.000 TL", scope="Unconsolidated"):
    index = FAMILIES[Family.INSURANCE].index(role)
    raw = fixture(Family.INSURANCE, change={index: headers}, header={index: (currency, scope)})
    start = raw.index(f'tbl_{role}'.encode())
    end = raw.index(b'</tbody>', start)
    header = raw[start:end].replace(
        b'<td class="taxonomy-field-title"><span class="content-en">Example</span></td>',
        b'<td colspan="3"></td>', 1,
    )
    return raw[:start] + header + ''.join(rows).encode() + raw[end:]


def _parse(parser, raw):
    source, enumeration, metadata = _inputs(raw)
    return parser(source, enumeration.interpretation, metadata.interpretation)


def test_balance_sheet_keeps_instant_contexts_and_reported_section_totals():
    dates = [instant("30.09.2025"), instant("31.12.2024", previous=True)]
    raw = _report(
        _BALANCE,
        _heading(_BALANCE, 2, "CURRENT LIABILITIES"),
        _row(3, "Insurance &amp; reinsurance provisions", ("12", ""), role=_BALANCE),
        _heading(_BALANCE, 4, "EQUITY"),
        _row(5, "TOTAL EQUITY", ("15", "10"), role=_BALANCE),
        _row(6, "TOTAL LIABILITIES AND EQUITY", ("27", "20"), role=_BALANCE),
        headers=dates,
    )
    statement = _parse(parse_insurance_balance_sheet, raw)
    provisions, equity, total = statement.rows
    assert statement.issues == () and all(row.issue is None for row in statement.rows)
    assert (statement.presentation.currency, statement.presentation.monetary_scale,
            statement.presentation.scope.value) == ("TRY", 1000, "unconsolidated")
    assert provisions.label.raw_text == "Insurance & reinsurance provisions"
    assert b"Insurance &amp; reinsurance" in _checked_slice(raw, provisions.label.span)
    assert provisions.footnote.raw_text == "note 1"
    assert provisions.section_heading.raw_text == "CURRENT LIABILITIES"
    assert equity.section_heading.raw_text == "EQUITY" and total.section_heading is None
    assert [cell.context.end for cell in provisions.values] == [date(2025, 9, 30), date(2024, 12, 31)]
    assert all(cell.context.period_kind is PeriodKind.INSTANT and cell.context.start is None
               and cell.dimension_context is None for cell in provisions.values)
    assert provisions.values[1].status is ValueStatus.BLANK
    assert provisions.values[1].reported_amount is None


@pytest.mark.parametrize("quarterly", [False, True])
def test_income_keeps_repeated_labels_under_distinct_headings_and_exact_decimals(quarterly):
    headers = _cumulative()
    if quarterly:
        headers += [duration("01.07.2025", "30.09.2025", short=True),
                    duration("01.07.2024", "30.09.2024", short=True, previous=True)]
    label = "TECHNICAL PART BALANCE - LIFE"
    values = ('<span title="-1234567890.01200">-1.234.567.890,01200</span>', "", "0", "2")
    raw = _report(
        _INCOME,
        _heading(_INCOME, 2, _TECHNICAL),
        _row(3, label, values[:len(headers)], role=_INCOME),
        _heading(_INCOME, 4, _NONTECHNICAL),
        _row(5, label, ("1", "0", "", "0")[:len(headers)], role=_INCOME),
        headers=headers, currency="1.000.000 TL", scope="Consolidated",
    )
    with localcontext() as context:
        context.prec = 3
        statement = _parse(parse_insurance_income_statement, raw)
    technical, nontechnical = statement.rows
    assert statement.issues == () and technical.issue is nontechnical.issue is None
    assert statement.presentation.monetary_scale == 1000000
    assert technical.label.raw_text == nontechnical.label.raw_text == label
    assert technical.section_heading.raw_text == _TECHNICAL
    assert b"II- NON TECHNICAL PART" in _checked_slice(raw, nontechnical.section_heading.span)
    first, previous = technical.values[:2]
    assert first.reported_amount.as_tuple() == Decimal("-1234567890.01200").as_tuple()
    assert first.raw_titles == ("-1234567890.01200",)
    assert b"-1.234.567.890,01200" in _checked_slice(raw, first.evidence.span)
    assert previous.status is ValueStatus.BLANK and previous.reported_amount is None
    assert nontechnical.values[1].reported_amount == Decimal(0)
    assert [cell.context.raw_literal for cell in technical.values] == headers
    assert [cell.context.relation for cell in technical.values] == [
        PeriodRelation.CURRENT, PeriodRelation.PREVIOUS,
    ] * (2 if quarterly else 1)
    assert [cell.context.duration_label for cell in technical.values] == (
        [None, None, "3 Months", "3 Months"] if quarterly else [None, None]
    )


def test_cash_flow_exchange_effect_is_separate_and_short_row_does_not_shift_period():
    raw = _report(
        _CASH,
        _heading(_CASH, 2, _FINANCING),
        _row(3, "Net Cash Generated from Financing Activities", ("0", "18"), role=_CASH),
        _row(4, _EXCHANGE, ("-2,500",), role=_CASH),
        _row(5, "Cash and Cash Equivalents at End of the Period", ("30", "15"), role=_CASH),
        headers=_cumulative(), currency="Unspecified",
    )
    statement = _parse(parse_insurance_cash_flow_statement, raw)
    financing, exchange, closing = statement.rows
    assert statement.issues == () and financing.issue is closing.issue is None
    assert statement.presentation.currency is statement.presentation.monetary_scale is None
    assert financing.section_heading.raw_text == _FINANCING
    assert exchange.section_heading is closing.section_heading is None
    assert exchange.issue is LayoutIssue.VALUE_GRID_MISMATCH
    cell, = exchange.values
    assert cell.context is None and cell.reported_amount.as_tuple() == Decimal("-2.500").as_tuple()
    assert all(cell.context.period_kind is PeriodKind.DURATION for cell in closing.values)
