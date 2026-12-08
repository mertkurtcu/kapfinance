"""Focused regressions for the general-company indirect cash flow export."""

from datetime import date
from decimal import Decimal, localcontext

from kapfinance._cash_flow_statement import parse_cash_flow_statement
from kapfinance._general_statement import LayoutIssue, ValueStatus
from kapfinance.metadata import PeriodKind, PeriodRelation

from test_balance_sheet import _checked_slice, _inputs, _value
from test_metadata_resolution import duration, fixture


_ROLE = "general_role_520003"
_DATES = [duration("01.01.2025", "30.09.2025"),
          duration("01.01.2024", "30.09.2024", previous=True)]


def _row(number, label, *values):
    return (f'<tr class="{_ROLE}-row-{number}">'
            '<td class="taxonomy-nondimensional-context-cell"></td>'
            f'<td class="taxonomy-field-title">{label}</td>'
            '<td class="taxonomy-footnote-cell">note 2</td>'
            + "".join(_value(value) for value in values) + "</tr>")


def _report(*rows, dates=_DATES, presentation="1.000 TL"):
    raw = fixture(change={2: dates}, header={2: (presentation, "Consolidated")})
    start = raw.index(f'<table class="financial-table tbl_{_ROLE}">'.encode())
    end = raw.index(b"</tbody></table>", start)
    table = raw[start:end].replace(
        b'<td class="taxonomy-field-title"><span class="content-en">Example</span></td>',
        b'<td colspan="3" rowspan="1"></td>', 1,
    )
    return raw[:start] + table + "".join(rows).encode() + raw[end:]


def _parse(raw):
    source, enumeration, metadata = _inputs(raw)
    return parse_cash_flow_statement(source, enumeration.interpretation, metadata.interpretation)


def test_cash_flow_keeps_cumulative_contexts_and_distinct_effects():
    raw = _report(
        _row(2, " CASH FLOW &amp; ADJUSTMENTS ", '<div title="1234567890.0100">1.234.567.890,0100</div>', "-125"),
        _row(3, "Effect of exchange rate changes on cash and cash equivalents", "-4", ""),
        _row(4, "INFLATION EFFECT ON CASH AND CASH EQUIVALENTS", "", "0"),
    )
    with localcontext() as context:
        context.prec = 3
        statement = _parse(raw)

    cash, exchange, inflation = statement.rows
    assert statement.issues == () and all(row.issue is None for row in statement.rows)
    assert statement.presentation.role_raw == _ROLE
    assert (statement.presentation.currency, statement.presentation.monetary_scale) == ("TRY", 1000)
    assert all(row.uses_presentation_units for row in statement.rows)
    assert cash.label.raw_text == " CASH FLOW & ADJUSTMENTS "
    assert b"CASH FLOW &amp; ADJUSTMENTS" in _checked_slice(raw, cash.label.span)
    assert cash.footnote.raw_text == "note 2"
    current, comparative = cash.values
    assert current.reported_amount.as_tuple() == Decimal("1234567890.0100").as_tuple()
    assert comparative.reported_amount == Decimal("-125")
    assert b"1234567890.0100" in _checked_slice(raw, current.evidence.span)
    assert current.context.relation is PeriodRelation.CURRENT
    assert comparative.context.relation is PeriodRelation.PREVIOUS
    assert (current.context.start, current.context.end) == (date(2025, 1, 1), date(2025, 9, 30))
    assert (comparative.context.start, comparative.context.end) == (date(2024, 1, 1), date(2024, 9, 30))
    assert all(value.context.period_kind is PeriodKind.DURATION and value.context.duration_label is None
               for row in statement.rows for value in row.values)
    assert exchange.values[0].reported_amount == Decimal("-4")
    assert exchange.values[1].status is ValueStatus.BLANK and exchange.values[1].reported_amount is None
    assert inflation.values[0].status is ValueStatus.BLANK and inflation.values[0].reported_amount is None
    assert inflation.values[1].status is ValueStatus.PRESENT and inflation.values[1].reported_amount == Decimal(0)


def test_cash_flow_neither_derives_first_quarter_cells_nor_fills_unknown_currency():
    raw = _report(
        _row(2, "Closing cash", "21", "17"),
        dates=[duration("01.01.2025", "31.03.2025"), duration("01.01.2024", "31.03.2024", previous=True)],
        presentation="USD",
    )
    statement = _parse(raw)
    assert statement.issues == ()
    assert statement.presentation.presentation_raw == "USD"
    assert statement.presentation.currency is statement.presentation.monetary_scale is None
    assert len(statement.rows[0].values) == 2
    assert all(value.context.duration_label is None for value in statement.rows[0].values)


def test_missing_cash_flow_cell_cannot_shift_a_remaining_value_to_another_period():
    statement = _parse(_report(_row(2, "Cash flows from operating activities", "-17")))
    row = statement.rows[0]
    assert row.issue is LayoutIssue.VALUE_GRID_MISMATCH
    cell, = row.values
    assert cell.reported_amount == Decimal("-17")
    assert cell.context is None
