"""Independent checks of the original HTML witnesses used by statement parsers."""

from dataclasses import dataclass, field
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser
import re
from typing import Dict, Iterator, List, Optional, Tuple

from ._general_statement import AmountCell, CellEvidence, GeneralStatement, LayoutIssue, ValueStatus
from .enumeration import (EvidenceKind, EnumerationInterpretation, _ARCHIVE_EQUITY_ROLES,
                          _ARCHIVE_QUALIFIED_ROLES, _COMPARATIVE_BALANCE_ROLES)
from .metadata import ContextKind, MetadataObservation, SourceSpan, SPACE, StatementContext


_VALUE = "taxonomy-context-value"
_ATTR = re.compile(rb"""([^\s=]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_DISPLAY = re.compile(r"-?(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]+)?")
_TITLE = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_ATTRIBUTES = ("class", "parent", "column-id", "colspan", "rowspan", "first-col-span")


@dataclass
class _Element:
    tag: str
    start: int
    content_start: int
    attrs: Dict[str, str]
    children: List["_Element"] = field(default_factory=list)
    content_end: int = 0
    end: int = 0

    def classes(self) -> List[str]:
        return re.findall(r"[^ \t\r\n\f]+", self.attrs.get("class", ""))

    def descendants(self) -> Iterator["_Element"]:
        yield self
        for child in self.children:
            yield from child.descendants()

    def text(self, raw: bytes) -> str:
        cursor = self.content_start
        parts = []
        for child in self.children:
            parts.extend((unescape(raw[cursor:child.start].decode()), child.text(raw)))
            cursor = child.end
        parts.append(unescape(raw[cursor:self.content_end].decode()))
        return "".join(parts)

    def span(self, raw: bytes) -> SourceSpan:
        return SourceSpan.from_slice(raw, self.start, self.end)


class _SourceReader(HTMLParser):
    """Use Latin-1 as an offset map and decode original UTF-8 witnesses separately."""

    def __init__(self, raw: bytes, start: int, end: int) -> None:
        super().__init__(convert_charrefs=False)
        fragment = raw[start:end]
        self._lines = [start, *(start + hit.end() for hit in re.finditer(b"\n", fragment))]
        self._raw = raw
        self.roots: List[_Element] = []
        self._stack: List[_Element] = []
        self.feed(fragment.decode("latin-1"))
        self.close()
        if self._stack:
            raise ValueError("Unclosed source element")

    def _offset(self) -> int:
        line, column = self.getpos()
        return self._lines[line - 1] + column

    def handle_starttag(self, tag: str, _attrs: list) -> None:
        start = self._offset()
        end = start + len(self.get_starttag_text())
        opening = self._raw[start:end]
        attrs = {
            match[1].decode().lower(): unescape((match[2] if match[2] is not None else match[3]).decode())
            for match in _ATTR.finditer(opening, 1 + len(tag))
        }
        element = _Element(tag, start, end, attrs, content_end=end, end=end)
        siblings = self._stack[-1].children if self._stack else self.roots
        siblings.append(element)
        if tag not in ("meta", "br"):
            self._stack.append(element)

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        if tag not in ("meta", "br"):
            raise ValueError("Unexpected self-closing source element")
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if not self._stack or self._stack[-1].tag != tag:
            raise ValueError("Unexpected source closing tag")
        element = self._stack.pop()
        element.content_end = self._offset()
        element.end = self._raw.index(b">", element.content_end) + 1


def _source_amount(text: str, titles: Tuple[str, ...], complex_content: bool
                   ) -> Tuple[ValueStatus, Optional[Decimal], bool]:
    text = text.strip(SPACE)
    if complex_content:
        return ValueStatus.UNSUPPORTED_VALUE, None, False
    if not text and not any(title.strip(SPACE) for title in titles):
        return ValueStatus.BLANK, None, False
    if _DISPLAY.fullmatch(text) is None:
        return ValueStatus.UNSUPPORTED_VALUE, None, False
    whole, comma, fraction = text.partition(",")
    amount = Decimal("".join(whole.split(".")) + ("." + fraction if comma else ""))
    numeric_titles = [Decimal(title) for title in titles if _TITLE.fullmatch(title)]
    discrepancy = any(title != amount for title in numeric_titles)
    if discrepancy or len(numeric_titles) != len(titles):
        return ValueStatus.CONFLICTING_TITLE, None, discrepancy
    return ValueStatus.PRESENT, amount, False


def _matches(raw: bytes, node: _Element, evidence: Optional[CellEvidence]) -> bool:
    return evidence is not None and evidence.span == node.span(raw) and evidence.raw_text == node.text(raw)


def _token(node: _Element, prefix: str) -> Optional[str]:
    tokens = [token[len(prefix):] for token in node.classes() if token.startswith(prefix)]
    return tokens[0] if len(tokens) == 1 else None


def _physical_paths(rows: List[_Element]) -> Dict[int, Tuple[int, ...]]:
    """Independently expand the early equity header into paths of source byte offsets."""
    if len(rows) < 6 or len(rows[0].children) != 1 or rows[0].children[0].attrs.get("rowspan") != "6":
        return {}
    paths: Dict[int, Tuple[int, ...]] = {}
    pending = [(slot, ()) for slot in range(48)]
    for level, row in enumerate(rows[1:6], 1):
        children = []
        previous_group = ()
        for node in row.children:
            span = node.attrs.get("colspan", "0")
            if not pending or not re.fullmatch(r"[0-9]{1,2}", span):
                return {}
            slot, parent = pending[0]
            width = int(span)
            if width:
                if (width > len(pending) or node.attrs.get("rowspan") is not None
                        or pending[:width] != [(slot + i, parent) for i in range(width)]):
                    return {}
                previous_group = parent + (node.start,)
                children.extend((slot + i, previous_group) for i in range(width))
            else:
                if node.attrs.get("rowspan") != str(6 - level):
                    return {}
                if "taxonomy-dimensional-header-abstract-cell" in node.classes():
                    if not previous_group or previous_group[:-1] != parent:
                        return {}
                    parent = previous_group
                paths[slot] = parent + (node.start,)
                previous_group = ()
            del pending[:max(1, width)]
        if pending:
            return {}
        pending = children
    return paths if not pending and len(paths) == 48 else {}


def _dimension_matches(raw: bytes, cell: AmountCell, node: _Element,
                       headers: Dict[int, _Element], value_index: int,
                       paths: Dict[int, Tuple[int, ...]]) -> bool:
    dimension = cell.column_dimension
    if dimension is None or not dimension.path:
        return False
    physical = dimension.source_index.startswith("physical:")
    parent = "0"
    for header in dimension.path:
        original = headers.get(header.evidence.span.start_byte)
        if (original is None or not _matches(raw, original, header.evidence)
                or tuple(original.attrs.get(key) for key in _ATTRIBUTES) != (
                    header.class_raw, header.parent_raw, header.column_id_raw,
                    header.colspan_raw, header.rowspan_raw, header.first_col_span_raw)):
            return False
        if physical:
            continue
        subtotal_parent = _token(original, "abstract-parent-")
        if (subtotal_parent if subtotal_parent is not None else original.attrs.get("parent")) != parent:
            return False
        parent = _token(original, "span-index-")
    if physical:
        return (dimension.source_index == f"physical:{value_index + 4}"
                and paths.get(value_index) == tuple(h.evidence.span.start_byte for h in dimension.path)
                and not any(token.startswith("col-order-class-") for token in node.classes())
                and dimension.is_subtotal == ("taxonomy-dimensional-header-abstract-cell" in original.classes()))
    index = _token(original, "col-index-") or _token(original, "col-abstract-index-")
    if index is None and parent and original.attrs.get("first-col-span", "").isdigit():
        index = str(int(parent) + int(original.attrs["first-col-span"]) + 1)
    return index == dimension.source_index == _token(node, "col-order-class-") and (
        dimension.is_subtotal == (_token(original, "col-index-") is None))


def _binding_matches(raw: bytes, result: GeneralStatement, cell: AmountCell,
                     row_index: int, value_index: int, node: _Element,
                     rows: List[_Element], contexts: Dict[str, StatementContext],
                     headers: Dict[int, _Element], paths: Dict[int, Tuple[int, ...]]) -> bool:
    context = cell.context
    if context is None or contexts.get(context.evidence_id) != context:
        return False
    role = result.presentation.role_raw
    if role in _ARCHIVE_EQUITY_ROLES:
        if context.kind is not ContextKind.PERIOD:
            return False
        anchor = rows[context.row_ordinal].children[context.cell_ordinal]
        rowspan = anchor.attrs.get("rowspan", "")
        return (rowspan.isascii() and rowspan.isdigit()
                and context.row_ordinal < row_index < context.row_ordinal + int(rowspan)
                and cell.dimension_context is None
                and _dimension_matches(raw, cell, node, headers, value_index, paths))

    marker = _token(node, "col-order-class-")
    if marker is not None and marker != str(value_index + 4):
        return False
    dimension = cell.dimension_context
    if role in _ARCHIVE_QUALIFIED_ROLES:
        qualifiers = [item for item in contexts.values() if item.kind is ContextKind.QUALIFIER]
        return (context.kind is ContextKind.PERIOD and value_index < len(qualifiers)
                and dimension == qualifiers[value_index]
                and dimension.parent_period_evidence_id == context.evidence_id
                and cell.column_dimension is None)
    # The value grid follows the period header from left to right.
    supported_kind = (context.kind is ContextKind.PERIOD or
                      (context.kind is ContextKind.UNCLASSIFIED and LayoutIssue.UNRESOLVED_PERIOD in result.issues))
    return (supported_kind and dimension is None and cell.column_dimension is None
            and context.row_ordinal < row_index
            and context.cell_ordinal == value_index
                + len(rows[context.row_ordinal].children) - len(contexts))


@dataclass
class StatementWitness:
    """Independent reading of the paired presentation header and financial table."""

    header: _Element
    table: _Element


def statement_rows(raw: bytes, enumeration: EnumerationInterpretation) -> Dict[str, StatementWitness]:
    """Index statement tables independently and compare roles and byte coverage."""
    reader = _SourceReader(raw, 0, len(raw))
    body, = [child for child in reader.roots[0].children if child.tag == "body"]
    tables = []
    headers = []
    for node in body.children:
        if node.tag != "table":
            continue
        role = [token[4:] for token in node.classes() if token.startswith("tbl_")]
        if role:
            tables.append((role[0], node))
        if "financial-header-table" in node.classes():
            headers.append(node)
    role_claims = [(item.literal, item.start_byte, item.end_byte_exclusive)
                   for item in enumeration.evidence if item.kind is EvidenceKind.STATEMENT_ROLE]
    header_claims = [(item.start_byte, item.end_byte_exclusive)
                     for item in enumeration.evidence if item.kind is EvidenceKind.STATEMENT_HEADER]
    if (role_claims != [(role, node.start, node.end) for role, node in tables]
            or header_claims != [(node.start, node.end) for node in headers]
            or len(headers) != len(tables)):
        raise ValueError("Enumeration statement coverage differs from original HTML")
    return {role: StatementWitness(header, table) for header, (role, table) in zip(headers, tables)}


def _observation_matches(raw: bytes, node: _Element, proof: MetadataObservation) -> bool:
    return node.span(raw) == proof.span and node.text(raw) == proof.evidence.original_literal


def has_third_balance_header(raw: bytes, tables: Dict[str, StatementWitness]) -> bool:
    """Select the new replay profile only for the observed third-instant header cue."""
    for role in _COMPARATIVE_BALANCE_ROLES.intersection(tables):
        table = tables[role].table
        rows = [row for group in table.children if group.tag == "tbody" for row in group.children]
        if rows and len(rows[0].children) == 4:
            third = rows[0].children[3]
            if ("context-header" in third.classes()
                    and re.match(r"Pre-Previous[ \t\r\n\f]*Period", third.text(raw).lstrip(SPACE))):
                return True
    return False


def verify_cells(raw: bytes, result: GeneralStatement, witness: StatementWitness) -> Iterator[Tuple[str, str]]:
    """Emit aggregate-safe counters for physical coverage, amounts and bindings."""
    table, header = witness.table, witness.header
    presentation = result.presentation
    if table.span(raw) != presentation.statement_span or header.span(raw) != presentation.header_span:
        yield "parser_defect", "statement_span"
        return
    monetary = {item.evidence.field: item for item in result.metadata.observations
                if item.statement_ordinal == presentation.statement_ordinal
                and item.evidence.field in ("presentation_raw", "raw_scope")}
    header_rows = [row for group in header.children if group.tag == "tbody" for row in group.children]
    for row, field in zip(header_rows, ("presentation_raw", "raw_scope")):
        if field not in monetary or not _observation_matches(raw, row.children[1], monetary[field]):
            yield "parser_defect", "presentation_evidence"
    rows = [row for group in table.children if group.tag == "tbody" for row in group.children]
    headers = {cell.start: cell for row in rows for cell in row.children
               if any(token.startswith("taxonomy-dimensional-header") for token in cell.classes())}
    paths = _physical_paths(rows) if presentation.role_raw in _ARCHIVE_EQUITY_ROLES else {}
    witnesses = {item.observation_id: item for item in result.metadata.observations}
    contexts = {context.evidence_id: context for context in result.presentation.contexts}
    for context in contexts.values():
        node = rows[context.row_ordinal].children[context.cell_ordinal]
        proof = witnesses[context.evidence_id]
        if not _observation_matches(raw, node, proof) or node.text(raw) != context.raw_literal:
            yield "parser_defect", "context_evidence"

    parsed = {}
    for row in result.rows:
        if row.row_ordinal in parsed or row.row_ordinal >= len(rows):
            yield "parser_defect", "row_ordinal"
            continue
        parsed[row.row_ordinal] = row
        node = rows[row.row_ordinal]
        if row.span != node.span(raw) or row.raw_class != node.attrs.get("class"):
            yield "parser_defect", "row_evidence"
        for marker, evidence in (("taxonomy-footnote-cell", row.footnote),
                                 ("taxonomy-field-title", row.label)):
            candidates = [child for child in node.children if marker in child.classes()]
            if marker == "taxonomy-field-title" and "new-type-row" in node.classes():
                candidates = [child for child in node.descendants()
                              if "typed-dimension-field-caption" in child.classes()]
            if (row.issue is None and len(candidates) == 1 and evidence is None
                    or evidence is not None and not any(_matches(raw, child, evidence) for child in candidates)):
                yield "parser_defect", "label_or_note_evidence"

    for row_index, row in enumerate(rows):
        physical = {index: node for index, node in enumerate(row.children) if _VALUE in node.classes()}
        result_row = parsed.get(row_index)
        extracted = {cell.cell_ordinal: cell for cell in result_row.values} if result_row else {}
        if (physical.keys() != extracted.keys()
                or result_row is not None and len(extracted) != len(result_row.values)):
            yield "parser_defect", "physical_cell_coverage"
        for value_index, (position, node) in enumerate(physical.items()):
            yield "cells", "source"
            descendants = tuple(node.descendants())
            titles = tuple(item.attrs["title"] for item in descendants if "title" in item.attrs)
            text = node.text(raw)
            status, amount, discrepancy = _source_amount(
                text, titles, any(item.tag in ("table", "br") for item in descendants))
            if status in (ValueStatus.PRESENT, ValueStatus.BLANK):
                yield "cells", "source_numeric" if status is ValueStatus.PRESENT else "source_blank"
                if amount == 0:
                    yield "cells", "source_explicit_zero"
            else:
                yield "cells", "source_value_unresolved"
            cell = extracted.get(position)
            if cell is None:
                continue
            yield "cells", "extracted"
            if not _matches(raw, node, cell.evidence) or cell.raw_titles != titles:
                yield "parser_defect", "value_evidence"
                continue
            yield "cells", "evidence_verified"
            if result_row.issue is not None and cell.context is not None:
                yield "parser_defect", "binding_on_unsupported_row"
            if result_row.issue is None:
                if _binding_matches(raw, result, cell, row_index, value_index,
                                    node, rows, contexts, headers, paths):
                    yield "cells", "binding_verified"
                else:
                    yield "parser_defect", "context_or_dimension_binding"
            if cell.status is ValueStatus.UNSUPPORTED_ROW and result_row.issue is not None:
                continue
            if cell.status is not status or (
                    (cell.reported_amount.as_tuple() if cell.reported_amount is not None else None)
                    != (amount.as_tuple() if amount is not None else None)):
                yield "parser_defect", "amount_or_missing_value"
                continue
            if status is ValueStatus.BLANK:
                yield "cells", "blank"
            elif status is ValueStatus.PRESENT:
                yield "cells", "numeric"
                if amount == 0:
                    yield "cells", "explicit_zero"
            elif discrepancy:
                yield "source_discrepancy", "display_title_disagreement"
            elif not text.strip(SPACE) and any(_TITLE.fullmatch(title) for title in titles):
                yield "unsupported_layout", "title_without_display"
            else:
                yield "unsupported_layout", "value_" + status.value.lower()
