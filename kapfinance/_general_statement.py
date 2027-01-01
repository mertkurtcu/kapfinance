"""Shared cell-level parser for supported financial statements."""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
import re
from typing import Optional, Tuple

from lxml.etree import _Element

from ._metadata_evidence import Acquisition
from .capture import CaptureEvent
from .enumeration import EnumerationInterpretation, _COMPARATIVE_BALANCE_ROLES
from .metadata import (
    SPACE,
    ContextAxis,
    ContextKind,
    MetadataInterpretation,
    PeriodKind,
    PeriodRelation,
    Qualifier,
    SourceSpan,
    StatementContext,
    StatementPresentation,
    _ordered_comparative_instants,
    verify_source_metadata,
)
from .source import IngestedSource


_VALUE = "taxonomy-context-value"
_LABEL = "taxonomy-field-title"
_NOTE = "taxonomy-footnote-cell"
_TYPED_CAPTION = "typed-dimension-field-caption"
_COLUMN_ORDER = "col-order-class-"
_DISPLAY_AMOUNT = re.compile(r"-?(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]+)?")
_TITLE_AMOUNT = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
BANKING_COLUMN_QUALIFIERS = (Qualifier.TC, Qualifier.FC, Qualifier.Total) * 2


class ValueStatus(str, Enum):
    PRESENT = "PRESENT"
    BLANK = "BLANK"
    UNSUPPORTED_VALUE = "UNSUPPORTED_VALUE"
    CONFLICTING_TITLE = "CONFLICTING_TITLE"
    UNSUPPORTED_ROW = "UNSUPPORTED_ROW"


class LayoutIssue(str, Enum):
    UNSUPPORTED_HEADER_GRID = "UNSUPPORTED_HEADER_GRID"
    UNRESOLVED_PERIOD = "UNRESOLVED_PERIOD"
    UNSUPPORTED_ROW_BLOCK = "UNSUPPORTED_ROW_BLOCK"
    UNSUPPORTED_ROW = "UNSUPPORTED_ROW"
    VALUE_GRID_MISMATCH = "VALUE_GRID_MISMATCH"
    NO_VALUE_CELLS = "NO_VALUE_CELLS"


@dataclass(frozen=True)
class CellEvidence:
    """An original decoded literal and the span of its complete source element."""

    raw_text: str
    span: SourceSpan



@dataclass(frozen=True)
class DimensionHeader:
    """A physical header and its original structure attributes."""

    evidence: CellEvidence
    class_raw: Optional[str]
    parent_raw: Optional[str]
    column_id_raw: Optional[str]
    colspan_raw: Optional[str]
    rowspan_raw: Optional[str]
    first_col_span_raw: Optional[str]


@dataclass(frozen=True)
class ColumnDimension:
    """A value-column token and its complete source header path."""

    source_index: str
    path: Tuple[DimensionHeader, ...]
    is_subtotal: bool


@dataclass(frozen=True)
class AmountCell:
    """A physical value cell with optional period and dimension evidence."""

    cell_ordinal: int
    evidence: CellEvidence
    raw_titles: Tuple[str, ...]
    context: Optional[StatementContext]
    reported_amount: Optional[Decimal]
    status: ValueStatus
    dimension_context: Optional[StatementContext] = None
    column_dimension: Optional[ColumnDimension] = None


@dataclass(frozen=True)
class StatementRow:
    """An account row or unsupported row, identified by physical occurrence."""

    row_ordinal: int
    span: SourceSpan
    raw_class: Optional[str]
    label: Optional[CellEvidence]
    footnote: Optional[CellEvidence]
    values: Tuple[AmountCell, ...]
    issue: Optional[LayoutIssue]
    section_heading: Optional[CellEvidence]
    typed_parent_row_ordinal: Optional[int]
    uses_presentation_units: bool
    row_block_context: Optional[StatementContext] = None


@dataclass(frozen=True)
class GeneralStatement:
    """An immutable reading of one captured statement and its metadata."""

    capture: CaptureEvent
    metadata: MetadataInterpretation
    presentation: StatementPresentation
    rows: Tuple[StatementRow, ...]
    issues: Tuple[LayoutIssue, ...]


@dataclass(frozen=True)
class StatementLayout:
    """Approved role, column geometry and optional layout features."""

    role: str
    name: str
    period_kind: PeriodKind
    column_counts: Tuple[int, ...]
    section_labels: Tuple[str, ...] = ()
    typed_rows: bool = False
    column_qualifiers: Tuple[Qualifier, ...] = ()
    family_name: str = "general-company"
    section_end_labels: Tuple[str, ...] = ()
    row_block_periods: bool = False


@dataclass(frozen=True)
class _ValueColumn:
    period: StatementContext
    dimension: Optional[StatementContext] = None
    column_dimension: Optional[ColumnDimension] = None


def _cell_evidence(source: Acquisition, cell: _Element) -> CellEvidence:
    return CellEvidence(source.literal(cell, bounded=False), source.span(cell))


def _amount_cell(
    source: Acquisition, cell: _Element, ordinal: int,
    column: Optional[_ValueColumn], supported_row: bool,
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
    return AmountCell(ordinal, evidence, titles, column.period if column else None,
                      amount, status, column.dimension if column else None,
                      column.column_dimension if column else None)


def _unit_spans(source: Acquisition, cell: _Element) -> bool:
    return (source.attr(cell, "colspan") in (None, "1")
            and source.attr(cell, "rowspan") in (None, "1"))


def _column_order_agrees(classes: Tuple[str, ...], logical_column: int, column: _ValueColumn) -> bool:
    """Check the optional one-based source marker against the physical grid."""
    markers = tuple(token for token in classes if token.startswith(_COLUMN_ORDER))
    dimension = column.column_dimension
    if dimension is not None:
        if dimension.source_index.startswith("physical:"):
            return not markers and dimension.source_index == f"physical:{logical_column}"
        return markers == (f"{_COLUMN_ORDER}{dimension.source_index}",)
    return not markers or markers == (f"{_COLUMN_ORDER}{logical_column}",)


def _column_contexts(
    source: Acquisition, rows: Tuple[_Element, ...], presentation: StatementPresentation,
    layout: StatementLayout,
) -> Tuple[Tuple[int, ...], Tuple[_ValueColumn, ...]]:
    """Prove value slots using the supported header geometry."""
    if any(source.attr(cell, "rowspan") not in (None, "1") for row in rows for cell in row):
        return (), ()
    contexts = presentation.contexts
    third = (source.comparative_grids and layout.role in _COMPARATIVE_BALANCE_ROLES
             and any(context.relation is PeriodRelation.PRE_PREVIOUS for context in contexts))
    if third and not _ordered_comparative_instants(
            tuple(context for context in contexts if context.kind is ContextKind.PERIOD)):
        return (), ()
    if layout.column_qualifiers:
        qualifiers = layout.column_qualifiers
        if third:
            qualifiers += qualifiers[:3]
        return _qualified_columns(source, rows, contexts, qualifiers)
    width = len(contexts)
    if width not in (layout.column_counts + (3,) if third else layout.column_counts):
        return (), ()
    first = contexts[0]
    if any(context.row_ordinal != first.row_ordinal
           or context.axis is not ContextAxis.COLUMN_HEADER for context in contexts):
        return (), ()
    row = rows[first.row_ordinal]
    if (tuple(context.cell_ordinal for context in contexts) != tuple(range(len(row) - width, len(row)))
            or any(_VALUE in source.classes(cell) for cell in row)
            or not all(_unit_spans(source, cell) for cell in row[-width:])):
        return (), ()
    stub_spans = tuple(source.attr(cell, "colspan") for cell in row[:-width])
    if any(span not in (None, "1", "2", "3") for span in stub_spans):
        return (), ()
    if sum(int(span or "1") for span in stub_spans) != 3:
        return (), ()
    return (first.row_ordinal,), tuple(_ValueColumn(context) for context in contexts)


def _qualified_columns(
    source: Acquisition, rows: Tuple[_Element, ...], contexts: Tuple[StatementContext, ...],
    qualifiers: Tuple[Qualifier, ...],
) -> Tuple[Tuple[int, ...], Tuple[_ValueColumn, ...]]:
    """Bind child slots only when replay proved their two-row parent grid."""
    periods = len(qualifiers) // 3
    parents = {context.evidence_id: context for context in contexts[:periods]
               if context.kind is ContextKind.PERIOD and context.row_ordinal == 0}
    children = contexts[periods:]
    if (len(parents) != periods or len(contexts) != periods + len(qualifiers)
            or tuple(child.qualifier for child in children) != qualifiers
            or any(child.parent_period_evidence_id not in parents for child in children)
            or any(_VALUE in source.classes(cell) for row in rows[:2] for cell in row)):
        return (), ()
    # Verified parent evidence binds both the physical slot and its period.
    return (0, 1), tuple(_ValueColumn(parents[child.parent_period_evidence_id], child)
                         for child in children)


def _typed_caption(source: Acquisition, row: _Element) -> Optional[_Element]:
    """Recognize the inserted caption cell and its two empty leading cells."""
    if (len(row) < 4 or "bordered-cell" not in source.classes(row[2])
            or any(len(cell) or source.literal(cell, bounded=False).strip(SPACE)
                   for cell in row[:2])):
        return None
    captions = [element for element in row[2].iterdescendants()
                if _TYPED_CAPTION in source.classes(element)]
    return captions[0] if len(captions) == 1 else None


def _row_number(classes: Tuple[str, ...], role: str) -> Optional[str]:
    """Read the physical row token used by this template and its controls."""
    prefix = f"{role}-row-"
    candidates = [token[len(prefix):] for token in classes if token.startswith(prefix)]
    if len(candidates) == 1 and re.fullmatch(r"[0-9]+", candidates[0]):
        return candidates[0]
    return None


def source_row_token(row: StatementRow, role: str) -> Optional[str]:
    """Read the template's row number using HTML class separators."""
    return _row_number(tuple(re.split(r"[ \t\r\n\f]+", row.raw_class or "")), role)


def _typed_parent(source: Acquisition, row: _Element, role: str) -> bool:
    """Recognize the control that inserts following typed rows in this template."""
    classes = source.classes(row)
    number = _row_number(classes, role)
    return (number is not None and {"typed-dimension-row", "with-plus-row"}.issubset(classes)
            and any(f"{role}-typed-dimension-btn-{number}" in source.classes(anchor)
                    for anchor in row.iterdescendants("a")))


def _parse_row(
    source: Acquisition, row: _Element, ordinal: int,
    headers: Tuple[int, ...], columns: Tuple[_ValueColumn, ...],
    layout: StatementLayout, section_heading: Optional[CellEvidence],
    typed_parent: Optional[int], row_block: Optional[StatementContext] = None,
) -> Optional[StatementRow]:
    row_classes = source.classes(row)
    classes = tuple(source.classes(cell) for cell in row)
    value_positions = tuple(index for index, tokens in enumerate(classes) if _VALUE in tokens)
    if not value_positions and (ordinal in headers or "abstract-row" in row_classes):
        return None

    labels = [cell for cell, tokens in zip(row, classes) if _LABEL in tokens]
    notes = [cell for cell, tokens in zip(row, classes) if _NOTE in tokens]
    label = labels[0] if len(labels) == 1 else None
    note = notes[0] if len(notes) == 1 else None
    if layout.typed_rows and "new-type-row" in row_classes:
        label = _typed_caption(source, row)
        first_value = 4
        supported_row = (typed_parent is not None and label is not None
                         and note is not None and note is row[3]
                         and not any(index < first_value for index in value_positions))
        uses_presentation_units = False
    else:
        # The leading physical slot is occupied by the spanning period cell
        # in equity blocks, so only the label and note occur in each row.
        first_value = 2 if layout.row_block_periods else 3
        supported_row = (
            _row_number(row_classes, layout.role) is not None
            and not {"abstract-row", "new-type-row"}.intersection(row_classes)
            and label is not None and note is not None and len(row) >= first_value
            and (layout.row_block_periods or "taxonomy-nondimensional-context-cell" in classes[0])
            and label is row[first_value - 2] and note is row[first_value - 1]
            and not any(index < first_value for index in value_positions)
            and not any(_TYPED_CAPTION in tokens for tokens in classes)
        )
        uses_presentation_units = supported_row and "typed-dimension-row" not in row_classes
    aligned = (supported_row and columns and headers and ordinal > headers[-1]
               and len(row) == first_value + len(columns)
               and value_positions == tuple(range(first_value, len(row)))
               and all(_column_order_agrees(classes[index], number, column)
                       for number, (index, column) in enumerate(zip(value_positions, columns), 4))
               and all(_unit_spans(source, cell) for cell in row))
    issue = None
    if not supported_row:
        issue = LayoutIssue.UNSUPPORTED_ROW
    elif not aligned:
        issue = LayoutIssue.VALUE_GRID_MISMATCH
    bindings = dict(zip(value_positions, columns)) if aligned else {}
    values = tuple(_amount_cell(source, row[index], index, bindings.get(index), supported_row)
                   for index in value_positions)
    return StatementRow(
        ordinal, source.span(row), source.attr(row, "class"),
        _cell_evidence(source, label) if label is not None else None,
        _cell_evidence(source, note) if note is not None else None,
        values, issue, section_heading,
        typed_parent if supported_row and first_value == 4 else None,
        uses_presentation_units, row_block,
    )


def _section_heading(
    source: Acquisition, row: _Element, layout: StatementLayout,
    current: Optional[CellEvidence],
) -> Optional[CellEvidence]:
    """Return the source heading applicable to this row."""
    abstract = "abstract-row" in source.classes(row)
    titles = layout.section_labels if abstract else layout.section_end_labels
    if not titles:
        return current
    labels = [cell for cell in row if _LABEL in source.classes(cell)]
    if len(labels) != 1 or source.literal(labels[0], bounded=False).strip(SPACE) not in titles:
        return current
    if not abstract:
        return None
    if not any(_VALUE in source.classes(cell) for cell in row):
        return _cell_evidence(source, labels[0])
    return current


@dataclass(frozen=True)
class _VerifiedStatementSource:
    """Proof and original acquisition shared by statement reads of one capture."""

    source: IngestedSource
    enumeration: EnumerationInterpretation
    metadata: MetadataInterpretation
    acquisition: Acquisition = field(init=False)

    def __post_init__(self) -> None:
        verify_source_metadata(self.source, self.enumeration, self.metadata)
        object.__setattr__(self, "acquisition", Acquisition(
            self.source, self.enumeration, self.metadata.config))


def _statement_source(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation, layout: StatementLayout, *,
    verified_source: Optional[_VerifiedStatementSource] = None,
) -> Tuple[Acquisition, StatementPresentation, Tuple[_Element, ...]]:
    """Replay upstream proofs and locate the exact statement by byte span."""
    if verified_source is None:
        verified_source = _VerifiedStatementSource(source, enumeration, metadata)
    elif (verified_source.source is not source or verified_source.enumeration is not enumeration
          or verified_source.metadata is not metadata):
        raise ValueError("Statement inputs differ from the verified source")
    acquisition = verified_source.acquisition
    presentation = next((item for item in metadata.statements if item.role_raw == layout.role), None)
    if presentation is None:
        raise ValueError(f"Expected an enumerated {layout.family_name} {layout.name}")
    table = next(element for element in acquisition.statement_tables
                 if acquisition.span(element) == presentation.statement_span)
    return acquisition, presentation, tuple(table.xpath("./tbody/tr"))


def parse_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation, layout: StatementLayout, *,
    verified_source: Optional[_VerifiedStatementSource] = None,
) -> GeneralStatement:
    """Replay upstream proofs and read the selected statement in source order."""
    acquisition, presentation, rows = _statement_source(
        source, enumeration, metadata, layout, verified_source=verified_source)
    headers, columns = _column_contexts(acquisition, rows, presentation, layout)
    issues = []
    if not headers:
        issues.append(LayoutIssue.UNSUPPORTED_HEADER_GRID)
    elif any(period.period_kind is not layout.period_kind or period.end is None
             or (layout.period_kind is PeriodKind.DURATION and period.start is None)
             for period in (column.period for column in columns)):
        issues.append(LayoutIssue.UNRESOLVED_PERIOD)
    parsed = []
    heading = None
    parent = None
    for ordinal, row in enumerate(rows):
        if layout.section_labels:
            heading = _section_heading(acquisition, row, layout, heading)
        typed = layout.typed_rows and "new-type-row" in acquisition.classes(row)
        result = _parse_row(acquisition, row, ordinal, headers, columns, layout, heading,
                            parent if typed else None)
        if result is not None:
            parsed.append(result)
        if not typed:
            parent = (ordinal if layout.typed_rows and result is not None
                      and result.issue is not LayoutIssue.UNSUPPORTED_ROW
                      and _typed_parent(acquisition, row, layout.role) else None)
        elif result is None or result.issue is not None:
            parent = None
    if not any(row.values for row in parsed):
        issues.append(LayoutIssue.NO_VALUE_CELLS)
    return GeneralStatement(source.capture, metadata, presentation, tuple(parsed), tuple(issues))
