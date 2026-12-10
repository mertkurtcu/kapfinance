"""Synthetic coverage for the source-backed equity matrix."""

from datetime import date
from decimal import Decimal, localcontext

import pytest

from kapfinance._equity_statement import EquityRowKind, equity_row_kind, parse_equity_statement
from kapfinance._general_statement import LayoutIssue, ValueStatus
from kapfinance.enumeration import FAMILIES, Family
from kapfinance.metadata import PeriodRelation

from test_balance_sheet import _checked_slice, _inputs
from test_metadata_resolution import duration, fixture


def _group(index, parent, width, caption):
    return (f'<td class="taxonomy-dimensional-header-cell span-elem span-index-{index}" '
            f'colspan="{width}" parent="{parent}">{caption}</td>')


def _leaf(index, parent, depth, caption):
    return (f'<td class="taxonomy-dimensional-header-cell col-index-{index}" '
            f'column-id="source-{index}" parent="{parent}" colspan="0" rowspan="{depth}">'
            f'{caption}</td>')


def _subtotal(index, parent, depth):
    return (f'<td class="taxonomy-dimensional-header-abstract-cell col-abstract-index-{index} '
            f'abstract-parent-{parent}" rowspan="{depth}"></td>')


def _report(family):
    role = FAMILIES[family][-1]
    index = len(FAMILIES[family]) - 1
    raw = fixture(family, header={index: ("1.000 TL", "Unconsolidated")})
    anchor = raw.index(f'tbl_{role}'.encode())
    start = raw.index(b'<tr', anchor)
    end = raw.index(b'</tbody>', start)
    rows = [
        '<tr><td colspan="3" rowspan="3"></td></tr>',
        '<tr>' + _group(3, 0, 1, 'Owners &amp; parent') + _subtotal(7, 3, 2)
        + _group(7, 0, 1, 'Other interests') + _subtotal(10, 7, 2) + '</tr>',
        '<tr>' + _leaf(4, 3, 1, 'Reserves') + _leaf(8, 7, 1, 'Reserves') + '</tr>',
    ]
    for previous, year in ((True, 2024), (False, 2025)):
        first = "Equity at End of Prior Period" if family is Family.INSURANCE else "Equity at beginning of period"
        restated = {Family.GENERAL: "Restated Balances", Family.INSURANCE: "Restated Balance",
                    Family.BANKS: "Adjusted Beginning Balance"}[family]
        last = "Equity at the End" if family is Family.INSURANCE else "Equity at end of period"
        period = duration(f"01.01.{year}", f"31.12.{year}", previous=previous)
        rows.append(f'<tr><td></td><td rowspan="6" class="taxonomy-context-cell">{period}</td></tr>')
        rows.append(f'<tr class="{role}-row-{len(rows)} abstract-row">'
                    '<td class="taxonomy-field-title">Changes in equity</td></tr>')
        for label in (first, restated, "Other movements", last):
            amounts = ('<span title="-1234567.8900">-1.234.567,8900</span>', '', '0', str(year))
            cells = ''.join(f'<td class="taxonomy-context-value col-order-class-{slot}">{amount}</td>'
                            for slot, amount in zip((4, 7, 8, 10), amounts))
            rows.append(f'<tr class="{role}-row-{len(rows)} data-input-row">'
                        f'<td class="taxonomy-field-title">{label}</td>'
                        f'<td class="taxonomy-footnote-cell">Note &amp; proof</td>{cells}</tr>')
    return raw[:start] + ''.join(rows).encode() + raw[end:]


def _parse(raw):
    source, enumeration, metadata = _inputs(raw)
    return parse_equity_statement(source, enumeration.interpretation, metadata.interpretation)


@pytest.mark.parametrize("family", tuple(FAMILIES))
def test_equity_cell_keeps_its_full_path_period_and_exact_amount(family):
    raw = _report(family)
    with localcontext() as ctx:
        ctx.prec = 3
        statement = _parse(raw)
    assert not statement.issues and all(row.issue is None for row in statement.rows)
    assert (statement.presentation.currency, statement.presentation.monetary_scale) == ("TRY", 1000)
    assert [block.context.relation for block in statement.blocks] == [PeriodRelation.PREVIOUS, PeriodRelation.CURRENT]
    assert [block.end_row_exclusive for block in statement.blocks] == [9, 15]
    assert [equity_row_kind(row) for row in statement.rows] == [
        EquityRowKind.OPENING, EquityRowKind.RESTATED_OPENING, EquityRowKind.MOVEMENT,
        EquityRowKind.CLOSING,
    ] * 2
    prior, current = statement.rows[0], statement.rows[4]
    assert prior.label.raw_text == current.label.raw_text
    assert prior.label.span != current.label.span
    assert current.footnote.raw_text == "Note & proof"
    assert prior.row_block_context.start == date(2024, 1, 1)
    assert current.row_block_context.end == date(2025, 12, 31)
    assert prior.values[-1].reported_amount != current.values[-1].reported_amount
    first, subtotal, duplicate, _ = current.values
    assert first.context is current.row_block_context
    assert first.reported_amount.as_tuple() == Decimal("-1234567.8900").as_tuple()
    assert first.raw_titles == ("-1234567.8900",)
    assert subtotal.status is ValueStatus.BLANK and subtotal.reported_amount is None
    assert duplicate.status is ValueStatus.PRESENT and duplicate.reported_amount == 0
    assert [[node.evidence.raw_text for node in cell.column_dimension.path]
            for cell in (first, subtotal, duplicate)] == [
        ["Owners & parent", "Reserves"], ["Owners & parent", ""], ["Other interests", "Reserves"],
    ]
    assert subtotal.column_dimension.is_subtotal
    header = first.column_dimension.path[-1]
    assert header.column_id_raw == "source-4"
    assert b'Owners &amp; parent' in _checked_slice(raw, first.column_dimension.path[0].evidence.span)
    assert b'-1.234.567,8900' in _checked_slice(raw, first.evidence.span)


def test_conflicting_column_marker_quarantines_one_row_without_shifting_cells():
    raw = _report(Family.BANKS).replace(b'col-order-class-7', b'col-order-class-8', 1)
    first, second, *_ = _parse(raw).rows
    assert first.issue is LayoutIssue.VALUE_GRID_MISMATCH
    assert first.row_block_context is not None
    assert len(first.values) == 4
    assert all(cell.column_dimension is None and cell.context is None for cell in first.values)
    assert second.values[1].column_dimension.source_index == "7"


def test_bad_header_parent_retains_values_without_dimension_bindings():
    raw = _report(Family.GENERAL).replace(b'parent="3" colspan="0"', b'parent="7" colspan="0"', 1)
    result = _parse(raw)
    assert result.issues == (LayoutIssue.UNSUPPORTED_HEADER_GRID,)
    assert not result.columns and len(result.rows) == 8
    assert all(cell.column_dimension is None for row in result.rows for cell in row.values)
    assert result.rows[0].values[0].reported_amount == Decimal("-1234567.8900")


def test_collapsed_group_uses_its_terminal_value_marker():
    raw = _report(Family.GENERAL).replace(
        b'col-index-8" column-id="source-8"',
        b'span-elem span-index-7 last-add" first-col-span="1" column-id="source-8"',
    ).replace(b'col-order-class-8', b'col-order-class-9')
    result = _parse(raw)
    assert not result.issues and all(row.issue is None for row in result.rows)
    assert result.columns[2].source_index == "9"
    assert result.columns[2].is_subtotal
    assert result.columns[2].path[-1].first_col_span_raw == "1"


def test_overlapping_row_blocks_do_not_produce_period_bindings():
    raw = _report(Family.INSURANCE).replace(b'rowspan="6"', b'rowspan="7"', 1)
    result = _parse(raw)
    assert result.issues == (LayoutIssue.UNSUPPORTED_ROW_BLOCK,)
    assert len(result.columns) == 4 and not result.blocks
    assert len([cell for row in result.rows for cell in row.values]) == 32
    assert all(cell.context is None for row in result.rows for cell in row.values)


@pytest.mark.parametrize("span", ["0", "100"])
def test_invalid_period_span_cannot_shift_a_later_block_into_a_valid_grid(span):
    raw = _report(Family.INSURANCE).replace(b'rowspan="6"', f'rowspan="{span}"'.encode(), 1)
    result = _parse(raw)
    assert result.issues == (LayoutIssue.UNSUPPORTED_ROW_BLOCK,)
    assert not result.blocks
    cells = [cell for row in result.rows for cell in row.values]
    assert len(cells) == 32 and all(cell.context is None for cell in cells)


def test_non_period_rowspan_blocks_only_the_value_rows_it_overlaps():
    raw = _report(Family.BANKS).replace(
        b'<td class="taxonomy-footnote-cell">', b'<td rowspan="2" class="taxonomy-footnote-cell">', 1,
    )
    result = _parse(raw)
    first, shifted, following = result.rows[:3]
    assert first.issue is shifted.issue is LayoutIssue.VALUE_GRID_MISMATCH
    assert shifted.row_block_context is first.row_block_context
    assert shifted.values[0].reported_amount == Decimal("-1234567.8900")
    assert all(cell.context is None and cell.column_dimension is None for cell in shifted.values)
    assert following.issue is None and following.values[0].column_dimension.source_index == "4"


def test_restated_observations_from_separate_captures_keep_their_own_bytes():
    raw = _report(Family.INSURANCE)
    later = raw.replace(b'06.02.2026 10:20:30', b'10.02.2026 10:20:30').replace(
        b'<td class="taxonomy-context-value col-order-class-10">2024</td>',
        b'<td class="taxonomy-context-value col-order-class-10">2027</td>',
    )
    original, subsequent = _parse(raw), _parse(later)
    previous, revised = original.rows[1].values[-1], subsequent.rows[1].values[-1]
    assert previous.context.start == revised.context.start == date(2024, 1, 1)
    assert previous.reported_amount == Decimal("2024") and revised.reported_amount == Decimal("2027")
    assert original.capture.location.document_sha256 != subsequent.capture.location.document_sha256
    assert b'>2024<' in _checked_slice(raw, previous.evidence.span)
    assert b'>2027<' in _checked_slice(later, revised.evidence.span)
