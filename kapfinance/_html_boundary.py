"""Bounded lexical admission for the narrow explicit HTML export profile.

This is not a general HTML parser. It never repairs, renders or loads a URL.
Coordinates are byte indexes into the immutable input, not encoded DOM text.
"""
from dataclasses import dataclass, field
from html import unescape
import re
from typing import Dict, List, Optional

from lxml import etree


class AdmissionFailure(ValueError):
    def __init__(self, status, code, stage, detail, span=None):
        super().__init__(code)
        self.status, self.code, self.stage = status, code, stage
        self.detail, self.span = detail, span


def reject(status, code, stage, detail, span=None):
    raise AdmissionFailure(status, code, stage, detail, span)


def limited(detail):
    reject("RESOURCE_LIMIT", "RESOURCE_LIMIT_EXCEEDED", "LEXICAL", detail)


_TAG = re.compile(br"<(/?)([A-Za-z][A-Za-z0-9:-]*)")
_ATTR = re.compile(br"[ \t\r\n]+([A-Za-z_:][A-Za-z0-9_.:-]*)[ \t\r\n]*=[ \t\r\n]*")
_WS = re.compile(br"[ \t\r\n]*")
_ALLOWED = frozenset("html head meta title body h1 div table tbody tr td br a i span".split())
_VOID = frozenset(("meta", "br"))
_WEB_EXPORT_ADAPTER = "kap-public-excel-export-v1"
_HISTORICAL_ADAPTER = "kap-excel-html-single-archive-v4"
_EXPORT_STYLE = "body { text-align: left; }"
_ATTRS = frozenset("xmlns xmlns:v xmlns:o xmlns:x http-equiv content charset name class style align border cellspacing cellpadding aria-hidden title rowspan colspan parent first-col-span href column-id".split())
_PARENTS = {
    "html": {None}, "head": {"html"}, "body": {"html"},
    "meta": {"head"}, "title": {"head"}, "h1": {"body"}, "p": {"body"},
    "div": {"body", "td", "div", "span"},
    "table": {"body", "td"}, "tbody": {"table"}, "tr": {"tbody"},
    "td": {"tr"}, "br": {"div", "td", "span"},
    "a": {"td", "div"}, "i": {"a"}, "span": {"td", "div", "span"},
}
_SPECIAL = re.compile(br"[<>\"']")
_OFFICE_COMMENT = re.compile(
    br'\[if gte mso 9\]><xml><o:CustomDocumentProperties>'
    br'<o:BUSINESSGROUP dt:dt="string">[^<>]*</o:BUSINESSGROUP>'
    br'<o:BUSINESSGROUPID dt:dt="string">[^<>]*</o:BUSINESSGROUPID>'
    br'</o:CustomDocumentProperties></xml><!\[endif\]'
)
_RESOURCE_STYLE = re.compile(r"url\s*\(|@import|expression\s*\(|\\", re.I)


def _text(raw):
    # Normalize only literal source newlines, before entity decoding.
    return unescape(raw.decode("utf-8").replace("\r\n", "\n"))


def _preserved_text(raw):
    return unescape(raw.decode("utf-8"))


def _matches_newline_variants(actual, normalized, preserved):
    """Accept only source-derived representations, never normalize DOM text.

    Older HTML parsers preserve literal CRLF; newer parsers normalize it to LF.
    Decoded character references are identical in both expected representations.
    No arbitrary whitespace, CR, or Unicode equivalence is introduced.
    """
    return actual == normalized or (preserved is not None and actual == preserved)


@dataclass
class Node:
    tag: str
    parent: Optional[int]
    start: int
    end: int
    attrs: Dict[str, str]
    text_parts: List[str] = field(default_factory=list)
    raw_meta_attrs: Optional[Dict[str, str]] = None
    preserved_text_parts: Dict[int, str] = field(default_factory=dict)
    preserved_attrs: Dict[str, str] = field(default_factory=dict)

    @property
    def direct_text(self):
        return "".join(self.text_parts)

    def matches_direct_text(self, actual):
        normalized = self.direct_text
        if actual == normalized:
            return True
        if not self.preserved_text_parts:
            return False
        preserved = "".join(self.preserved_text_parts.get(i, part)
                            for i, part in enumerate(self.text_parts))
        return actual == preserved

    def matches_attributes(self, actual):
        return (actual.keys() == self.attrs.keys()
                and all(_matches_newline_variants(actual[name], value,
                                                  self.preserved_attrs.get(name))
                        for name, value in self.attrs.items()))


@dataclass
class LexicalTree:
    nodes: List[Node]
    comments: List[tuple]
    closure: int
    token_count: int
    max_depth: int
    outer_count: int


def _tag_end(raw, start, stop):
    """Bound a complete quoted tag before parsing any of its attributes."""
    p = start + 1
    while p < stop:
        match = _SPECIAL.search(raw, p, stop)
        if match is None:
            break
        c = match[0]
        if c == b">":
            return match.end()
        if c == b"<":
            reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "NESTED_TAG_TOKEN")
        end = raw.find(c, match.end(), stop)
        if end < 0:
            break
        p = end + 1
    if stop < len(raw):
        limited("TOKEN_BYTES")
    reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "UNCLOSED_TAG")


def scan(raw, config, on_head=None):
    """Validate complete explicit tokens before native parser admission."""
    web_export = config.adapter_id == _WEB_EXPORT_ADAPTER
    if b"\x00" in raw or b"\r" in raw.replace(b"\r\n", b""):
        reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "INVALID_CONTROL_OR_NEWLINE")
    nodes, stack, comments = [], [], []
    i = tokens = outer = depth = table_depth = 0
    closure = -1
    n = len(raw)
    while i < n:
        start = i
        tokens += 1
        if tokens > config.max_lexical_tokens:
            limited("LEXICAL_TOKENS")
        stop = min(n, i + config.max_token_bytes)
        if raw[i] != 60:  # '<'
            end = raw.find(b"<", i, min(n, stop + 1))
            if end < 0:
                if stop < n:
                    limited("TOKEN_BYTES")
                end = n
            part = _text(raw[i:end])
            if not stack:
                reject("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "LEXICAL", "OUTSIDE_ROOT", (i, end))
            node = nodes[stack[-1]]
            if node.tag in ("html", "head", "body", "table", "tbody", "tr") and part.strip():
                reject("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "LEXICAL", "DIRECT_REGION_TEXT", (i, end))
            # Record a second representation only for literal CRLF tokens.
            # Byte ranges and normalized lexical structure are not changed.
            if b"\r\n" in raw[i:end]:
                node.preserved_text_parts[len(node.text_parts)] = _preserved_text(raw[i:end])
            node.text_parts.append(part)
            i = end
            continue
        if raw.startswith(b"<!--", i):
            end = raw.find(b"-->", i + 4, stop)
            if end < 0:
                if stop < n:
                    limited("TOKEN_BYTES")
                reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "UNCLOSED_COMMENT")
            end += 3
            content = raw[i+4:end-3]
            if (len(stack) != 2 or [nodes[x].tag for x in stack] != ["html", "head"]
                    or comments or not _OFFICE_COMMENT.fullmatch(content) or b"--" in content):
                reject("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "LEXICAL", "UNAPPROVED_COMMENT", (i,end))
            literal = content.decode("utf-8")
            comments.append((stack[-1], i, end, literal.replace("\r\n", "\n"), literal))
            i = end
            continue
        stop = _tag_end(raw, i, stop)
        match = _TAG.match(raw, i, stop)
        if not match:
            reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "UNEXPECTED_MARKUP")
        tag = match[2].decode("ascii").lower()
        closing = bool(match[1])
        p = match.end()
        if closing:
            p = _WS.match(raw, p, stop).end()
            if p >= stop and stop < n:
                limited("TOKEN_BYTES")
            if p >= n or raw[p:p+1] != b">" or not stack or nodes[stack[-1]].tag != tag:
                reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "MISMATCHED_CLOSE")
            idx = stack.pop()
            nodes[idx].end = p + 1
            if tag == "table":
                table_depth -= 1
            if tag == "body":
                closure = start
            if tag == "head" and on_head is not None:
                on_head(nodes)
            i = p + 1
            continue
        historical_note = tag == "p" and config.adapter_id == _HISTORICAL_ADAPTER
        if tag not in _ALLOWED and not historical_note and not (web_export and tag == "style"):
            if tag in {"script", "iframe", "object", "embed", "form", "frameset", "link", "base", "img", "style", "input", "svg", "video", "audio"}:
                reject("UNSUPPORTED", "EXTERNAL_RESOURCE_REFUSED", "LEXICAL", "ACTIVE_OR_EXTERNAL_TAG")
            reject("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "LEXICAL", "UNAPPROVED_TAG")
        attrs = {}
        preserved_attrs = {}
        raw_meta_attrs = {} if tag == "meta" else None
        while True:
            q = _WS.match(raw, p, stop).end()
            if q >= stop:
                reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "UNCLOSED_TAG")
            if raw[q:q+1] == b">":
                end = q+1
                break
            a = _ATTR.match(raw, p, stop)
            if a is None:
                reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "ATTRIBUTE_SYNTAX")
            name = a[1].decode("ascii").lower()
            if name in attrs:
                reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "DUPLICATE_ATTRIBUTE")
            q = a.end()
            quote = raw[q:q+1]
            if quote not in (b"'", b'"'):
                reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "UNQUOTED_ATTRIBUTE")
            v_end = raw.find(quote, q+1, stop)
            if v_end < 0:
                reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "UNCLOSED_ATTRIBUTE")
            value = _text(raw[q+1:v_end])
            if name not in _ATTRS or (name == "href" and value != "javascript:;") or (name == "style" and _RESOURCE_STYLE.search(value)):
                reject("UNSUPPORTED", "EXTERNAL_RESOURCE_REFUSED", "LEXICAL", "UNAPPROVED_ATTRIBUTE")
            attrs[name] = value
            if b"\r\n" in raw[q+1:v_end]:
                preserved_attrs[name] = _preserved_text(raw[q+1:v_end])
            if raw_meta_attrs is not None:
                raw_meta_attrs[name] = raw[q+1:v_end].decode("utf-8", "strict")
            p = v_end + 1
        if not stack and (nodes or tag != "html" or i != 0):
            reject("AMBIGUOUS", "COMPETING_REPORT_ANCHOR", "LEXICAL", "COMPETING_ROOT")
        if tag in ("html", "head", "body") and any(x.tag == tag for x in nodes[:5]):
            reject("AMBIGUOUS", "COMPETING_REPORT_ANCHOR", "LEXICAL", "COMPETING_ENVELOPE")
        parent_tag = nodes[stack[-1]].tag if stack else None
        export_parent = web_export and (tag, parent_tag) in {
            ("style", "head"), ("table", "div"), ("br", "body"),
        }
        if not export_parent and parent_tag not in _PARENTS[tag]:
            reject("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "LEXICAL", "UNAPPROVED_PARENT", (i, end))
        if tag == "style" and (attrs or not raw.startswith(
                (" " + _EXPORT_STYLE + " </style>").encode("ascii"), end)):
            reject("UNSUPPORTED", "EXTERNAL_RESOURCE_REFUSED", "LEXICAL", "UNAPPROVED_STYLE")
        # Root/head/body cardinality is independently checked after scanning.
        if len(nodes) >= config.max_elements:
            limited("ELEMENTS")
        parent = stack[-1] if stack else None
        nodes.append(Node(tag, parent, i, end, attrs, raw_meta_attrs=raw_meta_attrs,
                          preserved_attrs=preserved_attrs))
        if tag == "table":
            if not table_depth:
                outer += 1
                if outer > config.max_outer_tables:
                    limited("OUTER_TABLES")
            table_depth += 1
        if tag not in _VOID:
            stack.append(len(nodes)-1)
            depth = max(depth, len(stack))
            if depth > config.max_depth:
                limited("DEPTH")
        i = end
    if stack or not nodes or nodes[0].end != n:
        reject("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "INCOMPLETE_ENVELOPE")
    raw.decode("utf-8", "strict")
    return LexicalTree(nodes, comments, closure, tokens, depth, outer)


class ExternalResourceRefused(OSError):
    pass


class RefuseResolver(etree.Resolver):
    def resolve(self, url, public_id, context):
        raise ExternalResourceRefused("External resource resolution refused")


def restricted_parser():
    parser = etree.HTMLParser(no_network=True, recover=False, huge_tree=False,
                              collect_ids=False, default_doctype=False)
    parser.resolvers.add(RefuseResolver())
    return parser


def corroborate(root, lex, config):
    """Check full lexical/DOM preorder, parent, attributes and direct text."""
    pairs = []
    indexes = {}
    for elem in root.iter():
        if not isinstance(elem.tag, str):
            continue
        if len(pairs) >= config.max_elements:
            limited("DOM_ELEMENTS")
        idx = len(pairs)
        if idx >= len(lex.nodes):
            reject("MALFORMED", "LEXICAL_DOM_MISMATCH", "STRUCTURE", "EXTRA_DOM_ELEMENT")
        node = lex.nodes[idx]
        parent = elem.getparent()
        direct_text = (elem.text or "") + "".join(child.tail or "" for child in elem)
        if (elem.tag != node.tag or indexes.get(parent) != node.parent
                or not node.matches_attributes(dict(elem.attrib))
                or not node.matches_direct_text(direct_text)):
            reject("MALFORMED", "LEXICAL_DOM_MISMATCH", "STRUCTURE", "NODE_CORRESPONDENCE", (node.start,node.end))
        indexes[elem] = idx
        pairs.append(elem)
    comments = [(indexes.get(c.getparent()), c.text) for c in root.iter(etree.Comment)]
    if (len(pairs) != len(lex.nodes) or root.getprevious() is not None
            or root.getnext() is not None or len(comments) != len(lex.comments)
            or any(actual_parent != expected_parent
                   or not _matches_newline_variants(actual, normalized, preserved)
                   for (actual_parent, actual), (expected_parent, _, _, normalized, preserved)
                   in zip(comments, lex.comments))):
        reject("MALFORMED", "LEXICAL_DOM_MISMATCH", "STRUCTURE", "TREE_CORRESPONDENCE")
    return pairs, indexes
