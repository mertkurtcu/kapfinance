"""Focused synthetic checks for banking balance-sheet column binding."""

from datetime import date
from decimal import Decimal, localcontext

import pytest

from kapfinance._banking_balance_sheet import parse_banking_balance_sheet
from kapfinance._general_statement import LayoutIssue, ValueStatus
from kapfinance.enumeration import FAMILIES, Family
from kapfinance.metadata import MetadataSourceVerificationError, PeriodRelation, Qualifier

from test_balance_sheet import _checked_slice, _inputs
from test_metadata_resolution import fixture


_ROLE = "banks_role_210011"
_HEADER_CLASS = 'class="context-header taxonomy-dimensional-header-cell"'
_DIMENSIONS = (Qualifier.TC, Qualifier.FC, Qualifier.Total)


def _heading(label):
    return (f'<tr class="{_ROLE}-row-2 abstract-row"><td></td>'
            f'<td class="taxonomy-field-title">{label}</td></tr>')


def _row(*values, markers=range(4, 10), role=_ROLE):
    return (f'<tr class="{role}-row-3"><td class="taxonomy-nondimensional-context-cell"></td>'
            '<td class="taxonomy-field-title"> Loans &amp; advances </td>'
            '<td class="taxonomy-footnote-cell"> Note 1 </td>'
            + ''.join(f'<td class="taxonomy-context-value col-order-class-{marker}">{value}</td>'
                      for marker, value in zip(markers, values)) + '</tr>')


def _report(*rows, currency="1.000 TL", current="31.12.2025", previous_first=False, role=_ROLE):
    index = FAMILIES[Family.BANKS].index(role)
    raw = fixture(Family.BANKS, header={index: (currency, "Unconsolidated")})
    start = raw.index(b'<tr ', raw.index(f'tbl_{role}'.encode()))
    end = raw.index(b'</tbody>', start)
    captions = (f'Current Period<br>{current}', 'Previous Period 31.12.2024')
    if previous_first:
        captions = captions[::-1]
    parents = ('<tr><td colspan="3" rowspan="1"></td>'
               + ''.join(f'<td colspan="3" {_HEADER_CLASS}>{caption}</td>'
                         for caption in captions) + '</tr>')
    children = ('<tr><td colspan="3"></td>'
                + ''.join(f'<td {_HEADER_CLASS}>{dimension.value}</td>'
                          for dimension in _DIMENSIONS * 2) + '</tr>')
    return raw[:start] + (parents + children + ''.join(rows)).encode() + raw[end:]


def _parse(raw):
    capture, enumeration, metadata = _inputs(raw)
    return parse_banking_balance_sheet(capture, enumeration.interpretation, metadata.interpretation)


def test_banking_dimensions_bind_to_original_periods_and_keep_presentation_units():
    title = "-12345678901234567890123456789.1200"
    display = "-12.345.678.901.234.567.890.123.456.789,1200"
    raw = _report(_heading("ASSETS"), _row(f'<div title="{title}">{display}</div>', "", "2", "0", "1", ""),
                  _heading("LIABILITY AND EQUITY ITEMS"), _row("", "", "", "", "", ""))
    with localcontext() as context:
        context.prec = 3
        result = _parse(raw)
    assert result.issues == ()
    assert (result.presentation.presentation_raw, result.presentation.currency,
            result.presentation.monetary_scale, result.presentation.scope.value) == (
                "1.000 TL", "TRY", 1000, "unconsolidated")
    first, second = result.rows
    assert first.issue is second.issue is None
    assert first.section_heading.raw_text == "ASSETS"
    assert second.section_heading.raw_text == "LIABILITY AND EQUITY ITEMS"
    assert first.label.raw_text == " Loans & advances "
    assert b' Loans &amp; advances ' in _checked_slice(raw, first.label.span)
    assert first.footnote.raw_text == " Note 1 "
    assert first.uses_presentation_units and second.uses_presentation_units
    assert [cell.dimension_context.qualifier for cell in first.values] == list(_DIMENSIONS * 2)
    assert [cell.context.relation for cell in first.values] == (
        [PeriodRelation.CURRENT] * 3 + [PeriodRelation.PREVIOUS] * 3)
    assert [cell.context.end for cell in first.values] == (
        [date(2025, 12, 31)] * 3 + [date(2024, 12, 31)] * 3)
    observations = {item.observation_id: item for item in result.metadata.observations}
    for cell in first.values:
        child = cell.dimension_context
        assert child.parent_period_evidence_id == cell.context.evidence_id
        assert child.raw_literal.encode() in _checked_slice(raw, observations[child.evidence_id].span)
    assert first.values[0].reported_amount.as_tuple() == Decimal(title).as_tuple()
    assert first.values[0].raw_titles == (title,)
    assert [cell.reported_amount for cell in first.values[1:]] == [None, Decimal(2), Decimal(0), Decimal(1), None]
    assert first.values[1].status is ValueStatus.BLANK
    assert first.values[3].status is ValueStatus.PRESENT
    assert all(cell.status is ValueStatus.BLANK for cell in second.values)


@pytest.mark.parametrize("old,new", [(b'>TC</td>', b'>FC</td>'),
                                      (b'colspan="3" rowspan="1"', b'colspan="2" rowspan="1"'),
                                      (b'<td colspan="3" rowspan="1">',
                                       b'<td class="taxonomy-context-value" colspan="3" rowspan="1">')])
def test_unproven_header_does_not_bind_date_or_dimension(old, new):
    raw = _report(_row("1", "", "2", "3", "4", "5"))
    result = _parse(raw.replace(old, new, 1))
    row = result.rows[-1]
    assert result.issues == (LayoutIssue.UNSUPPORTED_HEADER_GRID,)
    assert row.issue is LayoutIssue.VALUE_GRID_MISMATCH
    assert row.values[0].reported_amount == Decimal(1)
    assert all(cell.context is cell.dimension_context is None for cell in row.values)


def test_missing_physical_value_and_conflicting_markers_do_not_shift_other_cells():
    result = _parse(_report(_row("1", "2", "3", "4", "5"),
                            _row("1", "2", "3", "4", "5", "6", markers=(5, 4, 6, 7, 8, 9))))
    assert result.issues == ()
    for count, row in zip((5, 6), result.rows):
        assert row.issue is LayoutIssue.VALUE_GRID_MISMATCH
        assert len(row.values) == count
        assert all(cell.context is cell.dimension_context is None for cell in row.values)


def test_missing_date_and_unsupported_currency_stay_unresolved():
    result = _parse(_report(_row('1', '', '2', '', '3', '4'), currency="USD", current="31.02.2025"))
    assert result.issues == (LayoutIssue.UNRESOLVED_PERIOD,)
    assert result.presentation.currency is result.presentation.monetary_scale is None
    cell = result.rows[0].values[0]
    assert cell.context.end is None
    assert cell.dimension_context.qualifier is Qualifier.TC
    assert cell.reported_amount == Decimal(1)


def test_period_association_follows_source_when_comparative_is_first():
    result = _parse(_report(_row("1", "2", "3", "4", "5", "9"), previous_first=True))
    assert result.issues == ()
    row, = result.rows
    assert row.issue is None
    assert [cell.context.relation for cell in row.values] == (
        [PeriodRelation.PREVIOUS] * 3 + [PeriodRelation.CURRENT] * 3)


def test_replay_rejects_changed_source_and_general_role():
    raw = _report(_row("1", "", "2", "3", "4", "5"))
    _, enumeration, metadata = _inputs(raw)
    changed, changed_enumeration, _ = _inputs(raw.replace(b'>1</td>', b'>7</td>', 1))
    with pytest.raises(MetadataSourceVerificationError):
        parse_banking_balance_sheet(changed, changed_enumeration.interpretation, metadata.interpretation)
    with pytest.raises(ValueError, match="banking balance sheet"):
        _parse(fixture())
