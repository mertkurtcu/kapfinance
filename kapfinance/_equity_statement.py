"""Read source-backed changes in equity across the three KAP report families."""

from dataclasses import dataclass
from enum import Enum
import re
from typing import Dict, List, Optional, Set, Tuple

from lxml.etree import _Element

from ._general_statement import (
    _LABEL, _VALUE, CellEvidence, ColumnDimension, DimensionHeader, GeneralStatement,
    LayoutIssue, StatementLayout, StatementRow, _ValueColumn, _VerifiedStatementSource, _cell_evidence,
    _parse_row, _statement_source,
)
from ._metadata_evidence import Acquisition
from .enumeration import EnumerationInterpretation, _ARCHIVE_EQUITY_ROLES, _HISTORICAL_FAMILIES
from .metadata import SPACE, ContextAxis, MetadataInterpretation, PeriodKind, StatementContext
from .source import IngestedSource


_HEADER = "taxonomy-dimensional-header-cell"
_SUBTOTAL = "taxonomy-dimensional-header-abstract-cell"
_LAST = "taxonomy-dimensional-header-last-cell"

# The early 48-column matrix carries spans but no parent or column IDs.
# Positive entries are groups, zero is a leaf, None is a blank subtotal.
_HISTORICAL_SPANS = (
    (47, None),
    (45, None, 0),
    (0,) * 11 + (11, None, 14, None) + (0,) * 4 + (2, None),
    (0, 4, None) + (0,) * 6 + (3, None, 3, None) + (0,) * 7,
    (0,) * 10,
)


class EquityRowKind(str, Enum):
    OPENING = "OPENING"
    OPENING_ADJUSTMENT = "OPENING_ADJUSTMENT"
    RESTATED_OPENING = "RESTATED_OPENING"
    MOVEMENT = "MOVEMENT"
    CLOSING = "CLOSING"


_ROW_KINDS = {
    "Equity at beginning of period": EquityRowKind.OPENING,
    "Equity at End of Prior Period": EquityRowKind.OPENING,
    "Adjustments Related to Accounting Policy Changes": EquityRowKind.OPENING_ADJUSTMENT,
    "Adjustments Related to Required Changes in Accounting Policies": EquityRowKind.OPENING_ADJUSTMENT,
    "Adjustments Related to Voluntary Changes in Accounting Policies": EquityRowKind.OPENING_ADJUSTMENT,
    "Adjustments Related to Errors": EquityRowKind.OPENING_ADJUSTMENT,
    "Other Restatements": EquityRowKind.OPENING_ADJUSTMENT,
    "Adjustments Related to TMS 8": EquityRowKind.OPENING_ADJUSTMENT,
    "Effect Of Corrections": EquityRowKind.OPENING_ADJUSTMENT,
    "Effect Of Changes In Accounting Policy": EquityRowKind.OPENING_ADJUSTMENT,
    "Changes In Accounting Policy": EquityRowKind.OPENING_ADJUSTMENT,
    "Restated Balances": EquityRowKind.RESTATED_OPENING,
    "Restated Balance": EquityRowKind.RESTATED_OPENING,
    "Adjusted Beginning Balance": EquityRowKind.RESTATED_OPENING,
    "Equity at end of period": EquityRowKind.CLOSING,
    "Equity at the End": EquityRowKind.CLOSING,
}


def equity_row_kind(row: StatementRow) -> Optional[EquityRowKind]:
    """Classify reviewed balance captions and retain individual movement labels on rows."""
    if row.label is None or row.row_block_context is None or row.issue is not None:
        return None
    return _ROW_KINDS.get(" ".join(row.label.raw_text.split()), EquityRowKind.MOVEMENT)


@dataclass(frozen=True)
class EquityRowBlock:
    """One period anchor, its exclusive row boundary and original abstract captions."""

    context: StatementContext
    end_row_exclusive: int
    headings: Tuple[CellEvidence, ...]


@dataclass(frozen=True)
class EquityStatement(GeneralStatement):
    """One filing's ordered matrix, retaining its column paths and row blocks."""

    columns: Tuple[ColumnDimension, ...]
    blocks: Tuple[EquityRowBlock, ...]


def _number(raw: Optional[str], default: int, limit: int) -> int:
    """Read a bounded source span count. Invalid explicit tokens return -1."""
    if raw is None:
        return default
    if re.fullmatch(r"0|[1-9][0-9]*", raw) and len(raw) <= len(str(limit)):
        value = int(raw)
        if value <= limit:
            return value
    return -1


def _marker(classes: Tuple[str, ...], prefix: str) -> Optional[str]:
    values = [token[len(prefix):] for token in classes if token.startswith(prefix)]
    return values[0] if len(values) == 1 and re.fullmatch(r"[1-9][0-9]*", values[0]) else None


def _header_depth(source: Acquisition, rows: Tuple[_Element, ...]) -> int:
    if not rows or len(rows[0]) != 1:
        return 0
    stub = rows[0][0]
    depth = _number(source.attr(stub, "rowspan"), 0, len(rows))
    if (depth >= 2 and source.attr(stub, "colspan") == "3"
            and not source.literal(stub, bounded=False).strip(SPACE)):
        return depth
    return 0


def _dimensions(
    source: Acquisition, headers: Tuple[_Element, ...], *, physical: bool = False,
) -> Tuple[ColumnDimension, ...]:
    """Prove the physical grid and its parent tokens before binding value cells."""
    if not headers:
        return ()
    if physical:
        spans = tuple(tuple(source.attr(cell, "colspan") for cell in row) for row in headers)
        expected = tuple(tuple(None if n is None else str(n) for n in row) for row in _HISTORICAL_SPANS)
        if spans != expected:
            return ()
    limit = sum(map(len, headers))
    width = sum(max(1, _number(source.attr(cell, "colspan"), 1, limit)) for cell in headers[0])
    if not 0 < width <= limit:
        return ()
    depth = len(headers)
    paths: List[Tuple[DimensionHeader, ...]] = [()] * width
    ends = [0] * width
    leaves: Dict[int, ColumnDimension] = {}
    for level, row in enumerate(headers):
        slot = 0
        for cell in row:
            while slot < width and ends[slot] > level:
                slot += 1
            classes = source.classes(cell)
            node = DimensionHeader(_cell_evidence(source, cell), *(source.attr(cell, key) for key in
                                   ("class", "parent", "column-id", "colspan", "rowspan", "first-col-span")))
            colspan = _number(node.colspan_raw, 1, width)
            rowspan = _number(node.rowspan_raw, 1, depth)
            stop = slot + max(1, colspan)
            bottom = level + rowspan
            subtotal = _SUBTOTAL in classes
            group = _HEADER in classes and colspan > 0 and (physical or "span-elem" in classes)
            if physical:
                if (set(classes) - {_HEADER, _SUBTOTAL, _LAST}
                        or any(attr is not None for attr in (
                            node.parent_raw, node.first_col_span_raw, node.column_id_raw))
                        or subtotal != (node.colspan_raw is None)
                        or (subtotal and _LAST not in classes)
                        or node.rowspan_raw != (None if group else str(depth - level))):
                    return ()
            if (subtotal == (_HEADER in classes) or _VALUE in classes or colspan < 0 or rowspan < 1
                    or stop > width or bottom > depth or any(end > level for end in ends[slot:stop])):
                return ()
            parent = paths[slot]
            if any(path != parent for path in paths[slot:stop]):
                return ()
            if subtotal:
                # A blank header immediately follows the group whose subtotal it reports.
                group_path = paths[slot - 1] if slot else ()
                if (colspan != 1 or not group_path or group_path[:-1] != parent
                        or ends[slot - 1] != level + 1 or node.parent_raw is not None
                        or node.evidence.raw_text.strip(SPACE)
                        or (not physical and _marker(classes, "abstract-parent-") != _group_index(group_path))):
                    return ()
                parent = group_path
                index = _marker(classes, "col-abstract-index-")
            else:
                if (not node.evidence.raw_text.strip(SPACE)
                        or (not physical and node.parent_raw != (_group_index(parent) if parent else "0"))):
                    return ()
                index = _marker(classes, "span-index-" if "span-elem" in classes else "col-index-")
            if physical:
                index = f"physical:{slot + 4}"
            if index is None:
                return ()
            collapsed = not group and "span-elem" in classes
            if collapsed:
                # A collapsed group renders its own subtotal as the only leaf.
                # The span index names the group, while the value marker names
                # the slot after its original child-column range.
                first = _number(index, 0, 2**31 - 1)
                children = _number(node.first_col_span_raw, 0, 2**31 - 1)
                if "last-add" not in classes or min(first, children) < 1:
                    return ()
                index = str(first + children + 1)
            path = parent + (node,)
            if group:
                if rowspan != 1 or bottom == depth:
                    return ()
            else:
                if stop != slot + 1 or bottom != depth or (not subtotal and colspan != 0):
                    return ()
                leaves[slot] = ColumnDimension(index, path, subtotal or collapsed)
            paths[slot:stop] = [path] * (stop - slot)
            ends[slot:stop] = [bottom] * (stop - slot)
            slot = stop
        if any(end <= level for end in ends):
            return ()
    dimensions = tuple(leaves[slot] for slot in range(width))
    indices = tuple(dimension.source_index for dimension in dimensions)
    return dimensions if indices == tuple(sorted(set(indices), key=lambda index: (len(index), index))) else ()


def _group_index(path: Tuple[DimensionHeader, ...]) -> Optional[str]:
    return _marker(tuple((path[-1].class_raw or "").split()), "span-index-")


def _block(
    source: Acquisition, rows: Tuple[_Element, ...], context: StatementContext, boundary: int,
) -> Optional[EquityRowBlock]:
    """Validate a row block against the anchor and its explicit rowspan."""
    start = context.row_ordinal
    row = rows[start]
    count = _number(context.rowspan_raw, 0, len(rows))
    if (context.axis is not ContextAxis.ROW_BLOCK or context.cell_ordinal != 1
            or len(row) != 2 or count < 2 or start + count > boundary
            or context.colspan_raw not in (None, "1")
            or source.attr(row[0], "rowspan") not in (None, "1")
            or source.attr(row[0], "colspan") not in (None, "1")
            or source.literal(row[0], bounded=False).strip(SPACE)
            or any(_VALUE in source.classes(cell) for cell in row)):
        return None
    headings = tuple(_cell_evidence(source, cell) for item in rows[start + 1:start + count]
                     if "abstract-row" in source.classes(item)
                     for cell in item if _LABEL in source.classes(cell))
    return EquityRowBlock(context, start + count, headings)


def _span_end(raw: Optional[str], start: int, row_count: int) -> int:
    """Bound the affected rows even when a span is unusable as a period anchor."""
    count = _number(raw, 1, row_count)
    return min(start + count, row_count) if count > 0 else row_count


def _overlapped_rows(
    source: Acquisition, rows: Tuple[_Element, ...], depth: int,
    contexts: Tuple[StatementContext, ...],
) -> Set[int]:
    """Find rows whose physical grid is shifted by a non-period rowspan."""
    context_cells = {(context.row_ordinal, context.cell_ordinal) for context in contexts}
    end = depth
    overlapping = set()
    for ordinal in range(depth, len(rows)):
        if ordinal < end:
            overlapping.add(ordinal)
        for column, cell in enumerate(rows[ordinal]):
            if (ordinal, column) not in context_cells:
                end = max(end, _span_end(source.attr(cell, "rowspan"), ordinal, len(rows)))
    return overlapping


def parse_equity_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation, *, verified_source: Optional[_VerifiedStatementSource] = None,
) -> EquityStatement:
    """Read the enumerated sector's equity role using the shared amount reader."""
    roles = [item.role_raw for item in metadata.statements if item.role_raw in _ARCHIVE_EQUITY_ROLES]
    if len(roles) != 1:
        raise ValueError("Expected one enumerated statement of changes in equity")
    layout = StatementLayout(roles[0], "statement of changes in equity", PeriodKind.DURATION, (),
                             row_block_periods=True)
    acquisition, presentation, rows = _statement_source(
        source, enumeration, metadata, layout, verified_source=verified_source)
    depth = _header_depth(acquisition, rows)
    headers = rows[1:depth]
    physical = (tuple(item.role_raw for item in metadata.statements) in _HISTORICAL_FAMILIES
                and bool(headers and len(headers[0])) and acquisition.attr(headers[0][0], "parent") is None)
    columns = _dimensions(acquisition, headers, physical=physical)
    issues = [] if columns else [LayoutIssue.UNSUPPORTED_HEADER_GRID]
    contexts = presentation.contexts
    overlapping = _overlapped_rows(acquisition, rows, depth, contexts)
    blocks = []
    bindings: Dict[int, EquityRowBlock] = {}
    block_starts = set()
    through = depth
    for position, context in enumerate(contexts):
        boundary = contexts[position + 1].row_ordinal if position + 1 < len(contexts) else len(rows)
        block = _block(acquisition, rows, context, boundary)
        start = context.row_ordinal
        blocked = start < through or start in overlapping
        through = max(through, _span_end(context.rowspan_raw, start, len(rows)))
        if block is None or blocked:
            continue
        blocks.append(block)
        block_starts.add(context.row_ordinal)
        for ordinal in range(context.row_ordinal + 1, block.end_row_exclusive):
            bindings[ordinal] = block
    if not blocks or len(blocks) != len(contexts):
        issues.append(LayoutIssue.UNSUPPORTED_ROW_BLOCK)
    if any(block.context.period_kind is not PeriodKind.DURATION or block.context.start is None
           or block.context.end is None for block in blocks):
        issues.append(LayoutIssue.UNRESOLVED_PERIOD)
    headers = tuple(range(depth))
    column_bindings = {block.context.row_ordinal: tuple(
        _ValueColumn(block.context, column_dimension=column) for column in columns
    ) for block in blocks}
    parsed = []
    for ordinal, row in enumerate(rows):
        if ordinal in block_starts:
            continue
        block = bindings.get(ordinal)
        context = block.context if block else None
        values = column_bindings[context.row_ordinal] if context and ordinal not in overlapping else ()
        result = _parse_row(acquisition, row, ordinal, headers, values, layout, None, None, context)
        if result is not None:
            parsed.append(result)
    if not any(row.values for row in parsed):
        issues.append(LayoutIssue.NO_VALUE_CELLS)
    return EquityStatement(source.capture, metadata, presentation, tuple(parsed), tuple(issues),
                           columns, tuple(blocks))
