"""Focused synthetic coverage for the internal general balance sheet path."""

from datetime import date
from decimal import Decimal, localcontext
from uuid import uuid4

import pytest

from kapfinance._balance_sheet import LayoutIssue, ValueStatus, parse_balance_sheet
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.enumeration import Family, enumerate_source
from kapfinance.metadata import MetadataSourceVerificationError, PeriodRelation, SourceSpan, extract_metadata

from test_metadata_resolution import fixture, instant
from test_report_enumeration import source


def _value(content=""):
    return f'<td class="taxonomy-context-value">{content}</td>'


def _row(*values, extra_class=""):
    return (f'<tr class="general_role_210015-row-4{extra_class}">'
            '<td class="taxonomy-nondimensional-context-cell"></td>'
            '<td class="taxonomy-field-title"><table class="taxonomy-title-panel">'
            '<tbody><tr><td><span class="content-en"> Cash &amp; receivables </span></td></tr>'
            '</tbody></table></td><td class="taxonomy-footnote-cell"> 3 </td>'
            + "".join(values) + "</tr>")


def _report(*rows, presentation="1.000 TL", contexts=None):
    header_label = b'<td class="taxonomy-field-title"><span class="content-en">Example</span></td>'
    raw = fixture(header={0: (presentation, "Consolidated")},
                  change={} if contexts is None else {0: contexts})
    raw = raw.replace(header_label, header_label.replace(b"<td ", b'<td colspan="3" '), 1)
    start = raw.index(b'<table class="financial-table tbl_general_role_210015">')
    end = raw.index(b"</tbody></table>", start)
    return raw[:end] + "".join(rows).encode() + raw[end:]


def _inputs(raw):
    capture = source(raw, "TEST_0042_2025_4.xls")
    enumeration = enumerate_source(capture)
    metadata = extract_metadata(capture, enumeration.interpretation)
    return capture, enumeration, metadata


def _parse(raw):
    capture, enumeration, metadata = _inputs(raw)
    return parse_balance_sheet(capture, enumeration.interpretation, metadata.interpretation)


def _checked_slice(raw, span):
    assert SourceSpan.from_slice(raw, span.start_byte, span.end_byte_exclusive) == span
    return raw[span.start_byte:span.end_byte_exclusive]


def test_reopen_catalog_and_parse_both_historical_captures(tmp_path):
    current = "12.345.678.901.234.567.890.123.456.789,1200"
    title = "12345678901234567890123456789.1200"
    raw = _report(
        _row(_value(f'<span title="{title}">{current}</span>'), _value("-1.234,50")),
        _row(_value("0"), _value(), extra_class=" presentation-disabled"),
    )
    revised = raw.replace(b"-1.234,50", b"-2.234,50", 1)
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    executions = []
    for document in (raw, revised):
        capture, enumeration, metadata = _inputs(document)
        enum_id, meta_id = uuid4(), uuid4()
        assert catalog.store_source(capture)
        assert catalog.store_enumeration(enum_id, enumeration)
        assert catalog.store_metadata(meta_id, metadata)
        executions.append((capture.capture.capture_id, enum_id, meta_id, document))

    catalog = SQLiteCatalog(path)
    parsed = []
    for capture_id, enum_id, meta_id, document in reversed(executions):
        capture = catalog.get_source(capture_id)
        assert capture.raw_bytes == document
        enumeration = catalog.get_enumeration_run(enum_id).interpretation
        metadata = catalog.get_metadata_run(meta_id)[0].interpretation
        with localcontext() as context:
            context.prec = 3
            parsed.append(parse_balance_sheet(capture, enumeration, metadata))

    newest, original = parsed
    assert original.capture != newest.capture
    assert original.metadata.report_metadata.report_ref != newest.metadata.report_metadata.report_ref
    assert original.issues == ()
    assert original.presentation.presentation_raw == "1.000 TL"
    assert (original.presentation.currency, original.presentation.monetary_scale) == ("TRY", 1000)
    assert original.presentation.scope.value == "consolidated"
    first, second = original.rows
    assert first.issue is second.issue is None
    assert first.label.raw_text == second.label.raw_text == " Cash & receivables "
    assert (first.row_ordinal, second.row_ordinal) == (1, 2)
    assert second.raw_class.endswith("presentation-disabled")
    assert b"Cash &amp; receivables" in _checked_slice(raw, first.label.span)
    assert first.footnote.raw_text == " 3 "
    value, comparative = first.values
    assert value.evidence.raw_text == current and value.raw_titles == (title,)
    assert value.reported_amount.as_tuple() == Decimal(title).as_tuple()
    assert title.encode() in _checked_slice(raw, value.evidence.span)
    assert value.context.relation is PeriodRelation.CURRENT and value.context.end == date(2025, 12, 31)
    assert comparative.context.relation is PeriodRelation.PREVIOUS
    assert comparative.context.end == date(2024, 12, 31)
    context_evidence = next(item for item in original.metadata.observations
                            if item.observation_id == comparative.context.evidence_id)
    assert b"Previous Period 31.12.2024" in _checked_slice(raw, context_evidence.span)
    assert comparative.reported_amount == Decimal("-1234.50")
    assert newest.rows[0].values[1].reported_amount == Decimal("-2234.50")
    assert second.values[0].status is ValueStatus.PRESENT and second.values[0].reported_amount == Decimal(0)
    assert second.values[1].status is ValueStatus.BLANK and second.values[1].reported_amount is None


def test_unsupported_values_and_title_conflicts_keep_source_literals():
    result = _parse(_report(
        _row(_value('<span title="1235">1.234</span>'), _value("-")),
        _row(_value('<span title="1234"></span>'), _value("12.34")),
        _row(_value("12<br>34"), _value("1,234.56")),
    ))
    cells = [value for row in result.rows for value in row.values]
    assert [value.status for value in cells] == [ValueStatus.CONFLICTING_TITLE] + [ValueStatus.UNSUPPORTED_VALUE] * 5
    assert all(value.reported_amount is None for value in cells)
    assert [value.evidence.raw_text for value in cells] == ["1.234", "-", "", "12.34", "1234", "1,234.56"]
    assert cells[2].raw_titles == ("1234",)


def test_unknown_metadata_stays_unknown_and_unclassified_header_stays_linked():
    result = _parse(_report(_row(_value("1234"), _value("0")),
                            presentation="USD", contexts=[instant("31.02.2025"), "Unclassified"]))
    assert result.presentation.presentation_raw == "USD"
    assert result.presentation.currency is result.presentation.monetary_scale is None
    assert result.issues == (LayoutIssue.UNRESOLVED_PERIOD,)
    first, second = result.rows[0].values
    assert first.reported_amount == Decimal("1234")
    assert first.context.raw_literal == "Current Period 31.02.2025" and first.context.end is None
    assert second.context.raw_literal == "Unclassified" and second.context.end is None


def test_missing_and_merged_cells_are_never_shifted_into_other_periods():
    result = _parse(_report(
        _row(_value("234")),
        _row(_value("0").replace('<td ', '<td colspan="2" '), _value("7")),
        _row(),
        _row(_value("8"), _value("9"), extra_class=" new-type-row"),
    ))
    missing, merged, empty, typed = result.rows
    assert result.issues == ()
    assert [row.issue for row in (missing, merged, empty)] == [LayoutIssue.VALUE_GRID_MISMATCH] * 3
    assert len(missing.values) == 1 and missing.values[0].reported_amount == Decimal("234")
    assert all(cell.context is None for row in result.rows for cell in row.values)
    assert empty.values == ()
    assert typed.issue is LayoutIssue.UNSUPPORTED_ROW
    assert all(cell.status is ValueStatus.UNSUPPORTED_ROW and cell.reported_amount is None for cell in typed.values)


def test_unproven_header_grid_preserves_values_without_period_bindings():
    raw = _report(_row(_value("0"), _value("1")))
    result = _parse(raw.replace(b'<td colspan="3"', b'<td colspan="2"', 1))
    assert result.issues == (LayoutIssue.UNSUPPORTED_HEADER_GRID,)
    assert result.rows[0].issue is LayoutIssue.VALUE_GRID_MISMATCH
    assert [cell.reported_amount for cell in result.rows[0].values] == [Decimal(0), Decimal(1)]
    assert all(cell.context is None for cell in result.rows[0].values)


def test_duplicate_context_literals_preserve_independent_column_evidence():
    result = _parse(_report(_row(_value("1"), _value("2")), contexts=[instant(), instant()]))
    first, second = result.rows[0].values
    assert result.issues == ()
    assert first.context.raw_literal == second.context.raw_literal
    assert first.context.evidence_id != second.context.evidence_id
    assert (first.reported_amount, second.reported_amount) == (Decimal(1), Decimal(2))


@pytest.mark.parametrize("order, aligned", [((4, 5), True), ((5, 4), False), ((4, 4), False)])
def test_column_order_markers_must_agree_with_physical_period_slots(order, aligned):
    cells = tuple(_value(str(amount)).replace("taxonomy-context-value",
                                               f"taxonomy-context-value col-order-class-{marker}")
                  for amount, marker in zip((11, 22), order))
    row, = _parse(_report(_row(*cells))).rows
    assert [cell.reported_amount for cell in row.values] == [Decimal(11), Decimal(22)]
    if aligned:
        assert row.issue is None
        assert [cell.context.relation for cell in row.values] == [PeriodRelation.CURRENT, PeriodRelation.PREVIOUS]
    else:
        assert row.issue is LayoutIssue.VALUE_GRID_MISMATCH
        assert all(cell.context is None for cell in row.values)


def test_export_header_stub_with_explicit_unit_rowspan():
    raw = _report(_row(_value('<div title="-1234">-1.234</div>'), _value()))
    raw = raw.replace(b'<td colspan="3" class="taxonomy-field-title">',
                      b'<td colspan="3" rowspan="1">', 1)

    result = _parse(raw)
    current, comparative = result.rows[0].values
    assert result.issues == () and result.rows[0].issue is None
    assert current.context.relation is PeriodRelation.CURRENT
    assert current.reported_amount == Decimal("-1234")
    assert comparative.context.relation is PeriodRelation.PREVIOUS
    assert comparative.status is ValueStatus.BLANK


def test_statement_without_value_cells_reports_the_gap():
    result = _parse(_report())
    assert result.rows == ()
    assert result.issues == (LayoutIssue.NO_VALUE_CELLS,)


def test_replay_rejects_metadata_from_another_source_and_another_capture_name():
    capture, enumeration, metadata = _inputs(_report(_row(_value("3"), _value("4"))))
    other, other_enumeration, _ = _inputs(_report(_row(_value("2"), _value("4"))))
    with pytest.raises(MetadataSourceVerificationError):
        parse_balance_sheet(other, other_enumeration.interpretation, metadata.interpretation)
    renamed = source(capture.raw_bytes, "TEST_0043_2025_4.xls")
    with pytest.raises(MetadataSourceVerificationError):
        parse_balance_sheet(renamed, enumeration.interpretation, metadata.interpretation)


def test_other_families_are_outside_parser_scope():
    with pytest.raises(ValueError, match="general-company balance sheet"):
        _parse(fixture(Family.BANKS))
