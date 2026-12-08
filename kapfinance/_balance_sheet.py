"""Internal cell-level parser for the general-company balance sheet."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
import re
from typing import Optional, Tuple

from lxml.etree import _Element

from ._metadata_evidence import Acquisition
from .capture import CaptureEvent
from .enumeration import EnumerationInterpretation
from .metadata import (
    SPACE,
    ContextAxis,
    MetadataInterpretation,
    PeriodKind,
    SourceSpan,
    StatementContext,
    StatementPresentation,
    verify_source_metadata,
)
from .source import IngestedSource


_ROLE = "general_role_210015"
_ACCOUNT_ROW = re.compile(_ROLE + r"-row-[0-9]+")
_VALUE = "taxonomy-context-value"
_LABEL = "taxonomy-field-title"
_NOTE = "taxonomy-footnote-cell"
_DISPLAY_AMOUNT = re.compile(r"-?(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]+)?")
_TITLE_AMOUNT = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


class ValueStatus(str, Enum):
    PRESENT = "PRESENT"
    BLANK = "BLANK"
    UNSUPPORTED_VALUE = "UNSUPPORTED_VALUE"
    CONFLICTING_TITLE = "CONFLICTING_TITLE"
    UNSUPPORTED_ROW = "UNSUPPORTED_ROW"


class LayoutIssue(str, Enum):
    UNSUPPORTED_HEADER_GRID = "UNSUPPORTED_HEADER_GRID"
    UNRESOLVED_PERIOD = "UNRESOLVED_PERIOD"
    UNSUPPORTED_ROW = "UNSUPPORTED_ROW"
    VALUE_GRID_MISMATCH = "VALUE_GRID_MISMATCH"
    NO_VALUE_CELLS = "NO_VALUE_CELLS"


@dataclass(frozen=True)
class CellEvidence:
    """An original decoded literal and the span of its complete source cell."""

    raw_text: str
    span: SourceSpan


@dataclass(frozen=True)
class AmountCell:
    """A physical value cell and its optional proven column association."""

    cell_ordinal: int
    evidence: CellEvidence
    raw_titles: Tuple[str, ...]
    context: Optional[StatementContext]
    reported_amount: Optional[Decimal]
    status: ValueStatus


@dataclass(frozen=True)
class BalanceSheetRow:
    """An account row or unsupported row, identified by physical occurrence."""

    row_ordinal: int
    span: SourceSpan
    raw_class: Optional[str]
    label: Optional[CellEvidence]
    footnote: Optional[CellEvidence]
    values: Tuple[AmountCell, ...]
    issue: Optional[LayoutIssue]


@dataclass(frozen=True)
class BalanceSheet:
    """An immutable reading of one captured statement and its metadata."""

    capture: CaptureEvent
    metadata: MetadataInterpretation
    presentation: StatementPresentation
    rows: Tuple[BalanceSheetRow, ...]
    issues: Tuple[LayoutIssue, ...]


def _cell_evidence(source: Acquisition, cell: _Element) -> CellEvidence:
    return CellEvidence(source.literal(cell, bounded=False), source.span(cell))


def _amount_cell(
    source: Acquisition, cell: _Element, ordinal: int,
    context: Optional[StatementContext], supported_row: bool,
) -> AmountCell:
    evidence = _cell_evidence(source, cell)
    titles = tuple(title for element in cell.iter()
                   if (title := source.attr(element, "title")) is not None)
    text = evidence.raw_text.strip(SPACE)
    amount = None
    if not supported_row:
        status = ValueStatus.UNSUPPORTED_ROW
    elif any(element.tag in ("br", "table") for element in cell.iterdescendants()):
        status = ValueStatus.UNSUPPORTED_VALUE
    elif not text and not any(title.strip(SPACE) for title in titles):
        status = ValueStatus.BLANK
    elif not _DISPLAY_AMOUNT.fullmatch(text):
        status = ValueStatus.UNSUPPORTED_VALUE
    else:
        # The documented export uses dot grouping and decimal commas, even
        # with English headings. Decimal construction does not round.
        displayed = Decimal(text.replace(".", "").replace(",", "."))
        if any(not _TITLE_AMOUNT.fullmatch(title) or Decimal(title) != displayed
               for title in titles):
            status = ValueStatus.CONFLICTING_TITLE
        else:
            status, amount = ValueStatus.PRESENT, displayed
    return AmountCell(ordinal, evidence, titles, context, amount, status)


def _unit_spans(source: Acquisition, cell: _Element) -> bool:
    return (source.attr(cell, "colspan") in (None, "1")
            and source.attr(cell, "rowspan") in (None, "1"))


def _column_contexts(
    source: Acquisition, rows: Tuple[_Element, ...], presentation: StatementPresentation,
) -> Tuple[Optional[int], Tuple[StatementContext, ...]]:
    """Prove the two value slots from a single unmerged context-header row."""
    contexts = presentation.contexts
    if len(contexts) != 2:
        return None, ()
    first, second = contexts
    if (first.row_ordinal != second.row_ordinal
            or any(context.axis is not ContextAxis.COLUMN_HEADER for context in contexts)
            or any(source.attr(cell, "rowspan") not in (None, "1")
                   for row in rows for cell in row)):
        return None, ()
    row = rows[first.row_ordinal]
    if (first.cell_ordinal != len(row) - 2 or second.cell_ordinal != len(row) - 1
            or any(_VALUE in source.classes(cell) for cell in row)
            or not all(_unit_spans(source, cell) for cell in row[-2:])):
        return None, ()
    stub_spans = tuple(source.attr(cell, "colspan") for cell in row[:-2])
    if any(span not in (None, "1", "2", "3") for span in stub_spans):
        return None, ()
    if sum(int(span or "1") for span in stub_spans) != 3:
        return None, ()
    return first.row_ordinal, contexts


def _parse_row(
    source: Acquisition, row: _Element, ordinal: int,
    header: Optional[int], contexts: Tuple[StatementContext, ...],
) -> Optional[BalanceSheetRow]:
    row_classes = source.classes(row)
    classes = tuple(source.classes(cell) for cell in row)
    value_positions = tuple(index for index, tokens in enumerate(classes) if _VALUE in tokens)
    if not value_positions and (ordinal == header or "abstract-row" in row_classes):
        return None

    labels = [cell for cell, tokens in zip(row, classes) if _LABEL in tokens]
    notes = [cell for cell, tokens in zip(row, classes) if _NOTE in tokens]
    supported_row = (
        any(_ACCOUNT_ROW.fullmatch(token) for token in row_classes)
        and not {"abstract-row", "new-type-row"}.intersection(row_classes)
        and len(labels) == len(notes) == 1 and len(row) >= 3
        and "taxonomy-nondimensional-context-cell" in classes[0]
        and labels[0] is row[1] and notes[0] is row[2]
        and not any(index < 3 for index in value_positions)
        and not any("typed-dimension-field-caption" in tokens for tokens in classes)
    )
    aligned = (supported_row and header is not None and ordinal > header
               and len(row) == 5 and value_positions == (3, 4)
               and all(_unit_spans(source, cell) for cell in row))
    issue = None
    if not supported_row:
        issue = LayoutIssue.UNSUPPORTED_ROW
    elif not aligned:
        issue = LayoutIssue.VALUE_GRID_MISMATCH
    bindings = dict(zip(value_positions, contexts)) if aligned else {}
    values = tuple(_amount_cell(source, row[index], index, bindings.get(index), supported_row)
                   for index in value_positions)
    return BalanceSheetRow(
        ordinal, source.span(row), source.attr(row, "class"),
        _cell_evidence(source, labels[0]) if len(labels) == 1 else None,
        _cell_evidence(source, notes[0]) if len(notes) == 1 else None,
        values, issue,
    )


def parse_balance_sheet(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> BalanceSheet:
    """Replay upstream proofs and read the general balance sheet in source order."""
    verify_source_metadata(source, enumeration, metadata)
    presentation = next((item for item in metadata.statements if item.role_raw == _ROLE), None)
    if presentation is None:
        raise ValueError("Expected an enumerated general-company balance sheet")
    acquisition = Acquisition(source, enumeration, metadata.config)
    table = next(element for element in acquisition.root.xpath("./body/table")
                 if acquisition.span(element) == presentation.statement_span)
    rows = tuple(table.xpath("./tbody/tr"))
    header, contexts = _column_contexts(acquisition, rows, presentation)
    issues = []
    if header is None:
        issues.append(LayoutIssue.UNSUPPORTED_HEADER_GRID)
    elif any(context.period_kind is not PeriodKind.INSTANT or context.end is None
             for context in contexts):
        issues.append(LayoutIssue.UNRESOLVED_PERIOD)
    parsed = tuple(result for ordinal, row in enumerate(rows)
                   if (result := _parse_row(acquisition, row, ordinal, header, contexts)) is not None)
    if not any(row.values for row in parsed):
        issues.append(LayoutIssue.NO_VALUE_CELLS)
    return BalanceSheet(source.capture, metadata, presentation, parsed, tuple(issues))
