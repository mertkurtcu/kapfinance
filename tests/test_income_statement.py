"""Regression cases for the general-company income and OCI export."""

from datetime import date
from decimal import Decimal

import pytest

from kapfinance._general_statement import LayoutIssue, ValueStatus
from kapfinance._income_statement import parse_income_statement
from kapfinance.metadata import PeriodKind, PeriodRelation

from test_balance_sheet import _checked_slice, _inputs, _value
from test_metadata_resolution import duration, fixture, instant


_ROLE = "general_role_310003"


def _heading(number, caption):
    return (f'<tr class="{_ROLE}-row-{number} abstract-row">'
            f'<td class="taxonomy-field-title">{caption}</td></tr>')


def _row(number, label, values, *, typed_parent=False, role=_ROLE):
    extra = " typed-dimension-row with-plus-row" if typed_parent else ""
    control = (f'<a href="javascript:;" class="{role}-typed-dimension-btn-{number}"></a>'
               if typed_parent else "")
    return (f'<tr class="{role}-row-{number}{extra}">'
            '<td class="taxonomy-nondimensional-context-cell"></td>'
            f'<td class="taxonomy-field-title">{label}{control}</td>'
            '<td class="taxonomy-footnote-cell">note 1</td>'
            + "".join(_value(value) for value in values) + "</tr>")


def _typed_row(*values):
    return ('<tr class="new-type-row"><td></td><td></td><td class="bordered-cell">'
            '<div><div class="typed-dimension-field-caption"> Örnek Pay Başına </div></div></td>'
            '<td class="taxonomy-footnote-cell"></td>'
            + "".join(_value(value) for value in values) + "</tr>")


def _report(*rows, headers):
    raw = fixture(change={1: headers}, header={1: ("1.000.000 TL", "Consolidated")})
    position = raw.index(f'<table class="financial-table tbl_{_ROLE}">'.encode())
    end = raw.index(b"</tbody></table>", position)
    income = raw[position:end].replace(
        b'<td class="taxonomy-field-title"><span class="content-en">Example</span></td>',
        b'<td colspan="3" rowspan="1"></td>', 1,
    )
    return raw[:position] + income + "".join(rows).encode() + raw[end:]


def _parse(raw):
    source, enumeration, metadata = _inputs(raw)
    return parse_income_statement(source, enumeration.interpretation, metadata.interpretation)


def _cumulative(end="30.09.2025", prior_end="30.09.2024"):
    return [duration("01.01.2025", end), duration("01.01.2024", prior_end, previous=True)]


def test_four_column_amounts_keep_their_reported_period_and_section():
    raw = _report(
        _heading(1, " PROFIT (LOSS) "),
        _row(2, " Reported &amp; signed ", ["<div title=\"1234.50\">1.234,50</div>", "", "-3", "0"]),
        _heading(3, "OTHER COMPREHENSIVE INCOME"),
        _row(4, " Reported &amp; signed ", ["5", "6", "7", "8"]),
        headers=[*_cumulative(), duration("01.07.2025", "30.09.2025", short=True),
                 duration("01.07.2024", "30.09.2024", short=True, previous=True)],
    )
    result = _parse(raw)
    profit, oci = result.rows
    assert result.issues == () and profit.issue is oci.issue is None
    assert result.presentation.role_raw == _ROLE
    assert (result.presentation.currency, result.presentation.monetary_scale) == ("TRY", 1000000)
    assert profit.uses_presentation_units and oci.uses_presentation_units
    assert profit.section_heading.raw_text == " PROFIT (LOSS) "
    assert oci.section_heading.raw_text == "OTHER COMPREHENSIVE INCOME"
    assert b"PROFIT (LOSS)" in _checked_slice(raw, profit.section_heading.span)
    assert b"Reported &amp; signed" in _checked_slice(raw, oci.label.span)
    assert profit.label.raw_text == oci.label.raw_text == " Reported & signed "
    assert [value.reported_amount for value in profit.values] == [Decimal("1234.50"), None, Decimal(-3), Decimal(0)]
    assert [value.status for value in profit.values] == [ValueStatus.PRESENT, ValueStatus.BLANK,
                                                         ValueStatus.PRESENT, ValueStatus.PRESENT]
    contexts = [value.context for value in profit.values]
    assert [context.duration_label for context in contexts] == [None, None, "3 Months", "3 Months"]
    assert [context.start for context in contexts] == [date(2025, 1, 1), date(2024, 1, 1),
                                                       date(2025, 7, 1), date(2024, 7, 1)]
    assert [context.end for context in contexts] == [date(2025, 9, 30), date(2024, 9, 30)] * 2
    assert [context.relation for context in contexts] == [PeriodRelation.CURRENT, PeriodRelation.PREVIOUS] * 2
    assert all(context.period_kind is PeriodKind.DURATION for context in contexts)


def test_first_quarter_cumulative_column_does_not_create_a_standalone_column():
    raw = _report(_row(1, "Profit", ["123", "456"]), headers=_cumulative("31.03.2025", "31.03.2024"))
    result = _parse(raw)
    assert result.issues == ()
    assert len(result.rows[0].values) == 2
    assert all(value.context.duration_label is None for value in result.rows[0].values)


def test_missing_income_cell_does_not_shift_three_month_bindings():
    headers = [*_cumulative(), duration("01.07.2025", "30.09.2025", short=True),
               duration("01.07.2024", "30.09.2024", short=True, previous=True)]
    result = _parse(_report(_row(1, "Profit", ["123", "456", "789"]), headers=headers))
    row = result.rows[0]
    assert row.issue is LayoutIssue.VALUE_GRID_MISMATCH
    assert [value.reported_amount for value in row.values] == [Decimal(123), Decimal(456), Decimal(789)]
    assert all(value.context is None for value in row.values)


def test_typed_per_share_caption_and_amount_keep_evidence_without_presentation_units():
    raw = _report(
        _heading(1, "PROFIT (LOSS)"),
        _row(2, "Per-share row", ["", ""], typed_parent=True),
        _typed_row("-1,25000", ""),
        headers=_cumulative(),
    )
    result = _parse(raw)
    parent, typed = result.rows
    assert typed.typed_parent_row_ordinal == parent.row_ordinal
    assert typed.label.raw_text == " Örnek Pay Başına "
    assert typed.label.raw_text.encode() in _checked_slice(raw, typed.label.span)
    assert typed.issue is None and not typed.uses_presentation_units and not parent.uses_presentation_units
    current, prior = typed.values
    assert current.cell_ordinal == 4
    assert current.context == parent.values[0].context
    assert current.reported_amount.as_tuple() == Decimal("-1.25000").as_tuple()
    assert prior.context == parent.values[1].context and prior.status is ValueStatus.BLANK


def test_unproven_typed_parent_keeps_caption_and_values_without_association():
    result = _parse(_report(_row(1, "Ordinary row", ["5", "6"]),
                            _typed_row("3,50", "1,00"), headers=_cumulative()))
    unsupported = result.rows[1]
    assert unsupported.label.raw_text == " Örnek Pay Başına "
    assert unsupported.issue is LayoutIssue.UNSUPPORTED_ROW
    assert unsupported.typed_parent_row_ordinal is None
    assert [cell.evidence.raw_text for cell in unsupported.values] == ["3,50", "1,00"]
    assert all(cell.context is None and cell.reported_amount is None for cell in unsupported.values)


@pytest.mark.parametrize("headers", [[instant(), instant(previous=True)],
                                     [duration("31.02.2025", "30.09.2025"), _cumulative()[1]]])
def test_unresolved_duration_remains_source_linked(headers):
    result = _parse(_report(_row(1, "Profit", ["12", "34"]), headers=headers))
    assert result.issues == (LayoutIssue.UNRESOLVED_PERIOD,)
    value = result.rows[0].values[0]
    assert value.reported_amount == Decimal(12)
    assert value.context.raw_literal == headers[0] and value.context.start is None
