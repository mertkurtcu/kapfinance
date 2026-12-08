"""Focused synthetic tests for the two banking statement roles."""

from datetime import date
from decimal import Decimal

import pytest

from kapfinance._banking_income_statement import parse_banking_income_statement
from kapfinance._banking_off_balance_sheet import parse_banking_off_balance_sheet
from kapfinance._general_statement import LayoutIssue, ValueStatus
from kapfinance.enumeration import FAMILIES, Family
from kapfinance.metadata import PeriodRelation, Qualifier

from test_balance_sheet import _checked_slice, _inputs
from test_banking_balance_sheet import _report as dimensional_report, _row as dimensional_row
from test_income_statement import _cumulative, _row as income_row, _typed_row
from test_metadata_resolution import duration, fixture


_OFF_BALANCE = "banks_role_210500"
_INCOME = "banks_role_310017"


def _parse(parser, raw):
    source, enumeration, metadata = _inputs(raw)
    return parser(source, enumeration.interpretation, metadata.interpretation)


def _duration_report(*rows, headers, role=_INCOME):
    index = FAMILIES[Family.BANKS].index(role)
    raw = fixture(Family.BANKS, change={index: headers}, header={index: ("1.000.000 TL", "Consolidated")})
    start = raw.index(f'tbl_{role}'.encode())
    end = raw.index(b'</tbody>', start)
    table = raw[start:end].replace(
        b'<td class="taxonomy-field-title"><span class="content-en">Example</span></td>',
        b'<td colspan="3" rowspan="1"></td>', 1,
    )
    return raw[:start] + table + ''.join(rows).encode() + raw[end:]


def test_off_balance_sheet_binds_separate_role_and_preserves_reported_components():
    values = ('<div title="-1234.500">-1.234,500</div>', '', '7', '0', '2', '')
    raw = dimensional_report(dimensional_row(*values, role=_OFF_BALANCE), role=_OFF_BALANCE)
    result = _parse(parse_banking_off_balance_sheet, raw)
    row, = result.rows
    assert result.issues == () and row.issue is None
    assert result.presentation.role_raw == _OFF_BALANCE
    assert (result.presentation.currency, result.presentation.monetary_scale,
            result.presentation.scope.value) == ('TRY', 1000, 'unconsolidated')
    assert b'Loans &amp; advances' in _checked_slice(raw, row.label.span)
    assert row.footnote.raw_text == ' Note 1 '
    assert [c.reported_amount for c in row.values] == [Decimal('-1234.500'), None, Decimal(7),
                                                      Decimal(0), Decimal(2), None]
    assert row.values[0].reported_amount.as_tuple() == Decimal('-1234.500').as_tuple()
    assert row.values[1].status is row.values[-1].status is ValueStatus.BLANK
    assert [c.dimension_context.qualifier for c in row.values] == (
        [Qualifier.TC, Qualifier.FC, Qualifier.Total] * 2)
    assert [c.context.end for c in row.values] == [date(2025, 12, 31)] * 3 + [date(2024, 12, 31)] * 3


def test_off_balance_sheet_refuses_dimension_bindings_for_invalid_header():
    raw = dimensional_report(dimensional_row('1', '', '4', '2', '', '8', role=_OFF_BALANCE), role=_OFF_BALANCE)
    start = raw.index(f'tbl_{_OFF_BALANCE}'.encode())
    result = _parse(parse_banking_off_balance_sheet, raw[:start] + raw[start:].replace(b'>FC</td>', b'>TC</td>', 1))
    row = result.rows[-1]
    assert result.issues == (LayoutIssue.UNSUPPORTED_HEADER_GRID,)
    assert row.issue is LayoutIssue.VALUE_GRID_MISMATCH
    assert row.values[2].reported_amount == Decimal(4)
    assert all(c.context is c.dimension_context is None for c in row.values)


@pytest.mark.parametrize('four_columns', [False, True])
def test_income_reports_exact_periods_and_per_share_without_monetary_scale(four_columns):
    headers = _cumulative() if four_columns else _cumulative('31.03.2025', '31.03.2024')
    if four_columns:
        headers.extend((duration('01.07.2025', '30.09.2025', short=True),
                        duration('01.07.2024', '30.09.2024', short=True, previous=True)))
    width = len(headers)
    raw = _duration_report(
        f'<tr class="{_INCOME}-row-2 abstract-row"><td></td>'
        '<td class="taxonomy-field-title">INCOME AND EXPENSE ITEMS</td></tr>',
        income_row(3, 'Profit &amp; loss', ('-1.234,5000', '', '0', '6')[:width], role=_INCOME),
        income_row(4, 'Per share', ('',) * width, typed_parent=True, role=_INCOME),
        _typed_row(*('1,12000000', '', '-0,25000000', '0')[:width]),
        headers=headers,
    )
    result = _parse(parse_banking_income_statement, raw)
    ordinary, parent, per_share = result.rows
    assert result.issues == () and all(r.issue is None for r in result.rows)
    assert result.presentation.role_raw == _INCOME
    assert (result.presentation.currency, result.presentation.monetary_scale) == ('TRY', 1000000)
    assert ordinary.section_heading.raw_text == 'INCOME AND EXPENSE ITEMS'
    assert ordinary.label.raw_text == 'Profit & loss'
    assert b'Profit &amp; loss' in _checked_slice(raw, ordinary.label.span)
    assert ordinary.values[0].reported_amount.as_tuple() == Decimal('-1234.5000').as_tuple()
    assert ordinary.values[1].status is ValueStatus.BLANK and ordinary.values[1].reported_amount is None
    contexts = [c.context for c in ordinary.values]
    assert [c.raw_literal for c in contexts] == headers
    assert [c.relation for c in contexts] == [PeriodRelation.CURRENT, PeriodRelation.PREVIOUS] * (width // 2)
    assert [c.duration_label for c in contexts] == [None, None, '3 Months', '3 Months'][:width]
    assert [c.start for c in contexts] == [date(2025, 1, 1), date(2024, 1, 1),
                                           date(2025, 7, 1), date(2024, 7, 1)][:width]
    assert [c.context for c in per_share.values] == contexts
    assert all(c.dimension_context is None for r in result.rows for c in r.values)
    assert ordinary.uses_presentation_units
    assert not parent.uses_presentation_units and not per_share.uses_presentation_units
    assert per_share.typed_parent_row_ordinal == parent.row_ordinal
    assert per_share.label.raw_text.encode() in _checked_slice(raw, per_share.label.span)
    assert per_share.values[0].reported_amount.as_tuple() == Decimal('1.12000000').as_tuple()
