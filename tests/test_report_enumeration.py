"""Authored synthetic markup, exercising the narrow structural contract."""
from dataclasses import replace
import hashlib

import pytest
from lxml import etree

from kapfinance import _html_boundary as lexical
from kapfinance.enumeration import (BoundaryScheme, EnumerationConfig, EvidenceKind,
                                    Family, FAMILIES, FormatStatus, IssueCode, Status,
                                    enumerate_source)
from kapfinance.source import SourceDescriptor, ingest_bytes


HEAD = ('<head><meta http-equiv="Content-Type" content="text/html;" charset="utf-8">'
        '<meta name="ProgId" content="Excel.Sheet">'
        '<meta name="Generator" content="Microsoft Excel 11"><title>Synthetic export</title>'
        '<!--[if gte mso 9]><xml><o:CustomDocumentProperties>'
        '<o:BUSINESSGROUP dt:dt="string">TEST</o:BUSINESSGROUP>'
        '<o:BUSINESSGROUPID dt:dt="string">99</o:BUSINESSGROUPID>'
        '</o:CustomDocumentProperties></xml><![endif]--></head>')
HEADER = ('<h1>Example İhracat &amp; Co.</h1><h1>Financial Report</h1>'
          '<div>Publish Date:placeholder</div><div>Disclosure Type:example</div>'
          '<div>Year:unknown</div><div>Period:unknown</div>')
SECTION = ('<table class="financial-header-table"><tbody><tr><td>Presentation Currency</td>'
           '<td></td></tr><tr><td>Nature of Financial Statements</td><td>varied</td></tr>'
           '</tbody></table>')


def markup(family=Family.GENERAL, cell="Example", rows=1, nested=True):
    tables = []
    for role in FAMILIES[family]:
        contents = ('<table class="taxonomy-title-panel"><tbody><tr><td>' + cell +
                    '</td></tr></tbody></table>') if nested else cell
        row = f'<tr class="{role}-row-17"><td>{contents}</td></tr>'
        tables.append(SECTION + f'<table class="financial-table tbl_{role}"><tbody>' +
                      row * rows + '</tbody></table>')
    return ('<html>' + HEAD + '<body>' + HEADER + ''.join(tables) + '</body></html>').encode('utf-8')


def source(raw, name="misleading.xlsx"):
    return ingest_bytes(raw, source=SourceDescriptor("synthetic", "archive_member", name, name, 0))


def run(raw, config=EnumerationConfig()):
    src = source(raw)
    result = enumerate_source(src, config=config).interpretation
    assert src.raw_bytes == raw
    assert src.document.detected_media_type is None
    assert result.document_sha256 == hashlib.sha256(raw).hexdigest()
    if result.status is not Status.COMPLETE:
        assert not result.boundaries and not result.proposed_report_refs
        assert result.diagnostics
    return result


@pytest.mark.parametrize("family", list(Family), ids=["general", "banks", "insurance"])
@pytest.mark.parametrize("rows,nested", [(1, True), (3, False)], ids=["nested", "variable-rows"])
def test_all_family_shapes(family, rows, nested):
    raw = markup(family, rows=rows, nested=nested)
    result = run(raw)
    assert result.status is Status.COMPLETE
    assert result.family is family
    assert result.format.format_status is FormatStatus.CONFIRMED_HTML
    boundary, = result.boundaries
    assert (boundary.scheme, boundary.start_byte, boundary.end_byte_exclusive,
            boundary.span_sha256) == (BoundaryScheme.WHOLE_DOCUMENT_V1, 0, len(raw),
                                      hashlib.sha256(raw).hexdigest())
    ref, = result.proposed_report_refs
    assert ref.source_report_ordinal == 0
    assert ref.document_sha256 == boundary.span_sha256
    assert len([x for x in result.evidence if x.kind is EvidenceKind.STATEMENT_ROLE]) == len(FAMILIES[family])


@pytest.mark.parametrize("raw,status,code", [
    (b"", Status.EMPTY, IssueCode.EMPTY_SOURCE),
    (b"\xef\xbb\xbf"+markup(), Status.UNSUPPORTED, IssueCode.UNSUPPORTED_ENCODING),
    (b"\xff\xfe"+markup(), Status.UNSUPPORTED, IssueCode.UNSUPPORTED_ENCODING),
    (b"PK\x03\x04<html>", Status.UNSUPPORTED, IssueCode.UNSUPPORTED_CONTAINER),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", Status.UNSUPPORTED, IssueCode.UNSUPPORTED_CONTAINER),
    (b"<?xml version='1.0'?><html/>", Status.UNSUPPORTED, IssueCode.UNKNOWN_SIGNATURE),
    (b"\xff\x00", Status.UNSUPPORTED, IssueCode.UNKNOWN_SIGNATURE),
    (markup().replace(b'charset="utf-8"', b'charset="windows-1254"'), Status.UNSUPPORTED, IssueCode.UNSUPPORTED_ENCODING),
    (markup().replace(b'charset="utf-8"', b'charset="utf-8"').replace(b'content="text/html;"', b'content="text/html;charset=latin1"'), Status.AMBIGUOUS, IssueCode.ENCODING_CONFLICT),
    (markup().replace(b'charset="utf-8"', b'charset=""'), Status.UNSUPPORTED, IssueCode.UNSUPPORTED_ENCODING),
    (markup().replace(b'Example', b'\xff'), Status.MALFORMED, IssueCode.MALFORMED_MARKUP),
    (markup().replace(b'Financial Report', b'Finansal Rapor'), Status.UNSUPPORTED, IssueCode.UNSUPPORTED_TEMPLATE),
    (markup().replace(b'Excel.Sheet', b'Other'), Status.UNSUPPORTED, IssueCode.UNSUPPORTED_TEMPLATE),
    (markup().replace(b'<!--', b'<!--other'), Status.AMBIGUOUS, IssueCode.UNASSIGNED_REPORT_REGION),
    (markup()[:-7], Status.MALFORMED, IssueCode.MALFORMED_MARKUP),
    (markup()+markup(), Status.AMBIGUOUS, IssueCode.COMPETING_REPORT_ANCHOR),
    (markup()+b'outside', Status.AMBIGUOUS, IssueCode.UNASSIGNED_REPORT_REGION),
    (markup().replace(b'</body>', b'<div>unrelated</div></body>'), Status.AMBIGUOUS, IssueCode.INCOMPLETE_STATEMENT_PAIR),
    (markup().replace(b'Example', b'<h1>Competing</h1>', 1), Status.AMBIGUOUS, IssueCode.UNASSIGNED_REPORT_REGION),
    (markup(cell='<span>Financial</span> Report'), Status.AMBIGUOUS, IssueCode.COMPETING_REPORT_ANCHOR),
    (markup(cell='<div>Publish Date:other</div>'), Status.AMBIGUOUS, IssueCode.COMPETING_REPORT_ANCHOR),
    (markup().replace(b'taxonomy-title-panel', b'unknown-layout', 1), Status.AMBIGUOUS, IssueCode.UNASSIGNED_REPORT_REGION),
    (markup().replace(b'general_role_310003', b'general_role_210015'), Status.AMBIGUOUS, IssueCode.ROLE_CONFLICT),
    (markup().replace(b'general_role_310003-row-17', b'banks_role_210011-row-17'), Status.AMBIGUOUS, IssueCode.INCOMPLETE_STATEMENT_PAIR),
    (markup().replace(b'tbl_general_role_210015', b'tbl_general_role_210015 tbl_other_role_1'), Status.AMBIGUOUS, IssueCode.ROLE_CONFLICT),
    (markup().replace(b'financial-header-table', b'unknown-header', 1), Status.AMBIGUOUS, IssueCode.INCOMPLETE_STATEMENT_PAIR),
    (markup().replace(b'Presentation Currency', b'Unrelated', 1), Status.AMBIGUOUS, IssueCode.INCOMPLETE_STATEMENT_PAIR),
    (markup().replace(b'<table class=', b'<table class="x" class=', 1), Status.MALFORMED, IssueCode.MALFORMED_MARKUP),
    (markup().replace(b'</body>', b'<script>evil</script></body>'), Status.UNSUPPORTED, IssueCode.EXTERNAL_RESOURCE_REFUSED),
    (markup().replace(b'</body>', b'<iframe src="https://example.invalid"></iframe></body>'), Status.UNSUPPORTED, IssueCode.EXTERNAL_RESOURCE_REFUSED),
    (markup(cell='<a href="file:///secret"><i>text</i></a>'), Status.UNSUPPORTED, IssueCode.EXTERNAL_RESOURCE_REFUSED),
    (markup(cell='<div style="background:url(http://example.invalid)">text</div>'), Status.UNSUPPORTED, IssueCode.EXTERNAL_RESOURCE_REFUSED),
    (b'<!DOCTYPE html SYSTEM "http://example.invalid">'+markup(), Status.MALFORMED, IssueCode.MALFORMED_MARKUP),
    (markup().replace(b'<td>Example</td>', b'<td>Example</tr>', 1), Status.MALFORMED, IssueCode.MALFORMED_MARKUP),
], ids=["empty", "utf8-bom", "utf16-bom", "zip", "ole", "xml", "unknown", "other-encoding",
        "conflicting-encoding", "empty-encoding", "invalid-utf8", "turkish-header", "other-generator",
        "unknown-comment", "truncated", "concatenated-roots", "trailing-text", "extra-region", "nested-heading",
        "split-title", "embedded-field", "unknown-nested-table", "duplicate-role", "foreign-role", "unknown-role",
        "wrong-pair-class", "wrong-header-label", "duplicate-attribute", "script", "iframe", "file-uri", "css-uri",
        "doctype", "mismatched-tags"])
def test_fail_closed(raw, status, code):
    result = run(raw)
    assert result.status is status
    assert result.diagnostics[0].code is code


def test_multiple_identical_regions_no_partial_identity():
    raw = markup()
    repeated = raw.replace(b'</body>', HEADER.encode('utf-8')+b'</body>')
    assert run(repeated).status is Status.AMBIGUOUS


def test_unrelated_attribute_title_is_not_report_anchor():
    assert run(markup(cell='<div title="Financial Report">Cell</div>')).status is Status.COMPLETE


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_exact_multibyte_coordinates(newline):
    raw = markup(cell='Çığ şükrü')
    for before, after in ((b'</head>', b'<body>'), (b'</h1>', b'<h1>'),
                          (b'</table>', b'<table>'), (b'<body>', b'<h1>')):
        raw = raw.replace(before+after, before+newline+after)
    result = run(raw)
    assert result.status is Status.COMPLETE
    title = next(x for x in result.evidence if x.kind is EvidenceKind.REPORT_TITLE)
    assert raw[title.start_byte:title.end_byte_exclusive] == b'<h1>Financial Report</h1>'
    assert title.start_byte == raw.index(b'<h1>Financial Report')
    assert all(0 <= e.start_byte < e.end_byte_exclusive <= len(raw) for e in result.evidence)


def test_long_single_line_exact_offsets():
    raw = markup(rows=50, cell='Çığ'*200)
    assert b'\n' not in raw and len(raw) > 100_000
    result = run(raw)
    assert result.status is Status.COMPLETE
    for anchor in result.evidence:
        assert raw[anchor.start_byte:anchor.end_byte_exclusive].startswith(b'<')
        assert raw[anchor.start_byte:anchor.end_byte_exclusive].endswith(b'>')


@pytest.mark.parametrize("budget", ["max_source_bytes", "max_elements", "max_depth",
                                    "max_outer_tables", "max_evidence", "max_token_bytes",
                                    "max_lexical_tokens"])
def test_every_budget_boundary(budget, monkeypatch):
    raw = markup()
    tree = lexical.scan(raw, EnumerationConfig())
    complete = run(raw)
    measured = dict(max_source_bytes=len(raw), max_elements=len(tree.nodes),
                    max_depth=tree.max_depth, max_outer_tables=tree.outer_count,
                    max_evidence=len(complete.evidence),
                    max_token_bytes=max(1, max(len(x) for x in raw.split(b'<'))+1),
                    max_lexical_tokens=tree.token_count)
    if budget == "max_token_bytes":
        # Find exact minimal accepted token cap, including the comment token.
        lo, hi = 1, len(raw)
        while lo < hi:
            mid = (lo+hi)//2
            if run(raw, replace(EnumerationConfig(), max_token_bytes=mid)).status is Status.COMPLETE:
                hi = mid
            else:
                lo = mid+1
        measured[budget] = lo
    bound = measured[budget]
    assert run(raw, replace(EnumerationConfig(), **{budget: bound})).status is Status.COMPLETE
    if budget != "max_evidence":
        def forbidden():
            pytest.fail("Native parser admitted an over-budget lexical source")
        monkeypatch.setattr(lexical, "restricted_parser", forbidden)
    result = run(raw, replace(EnumerationConfig(), **{budget: bound-1}))
    assert result.status is Status.RESOURCE_LIMIT
    assert result.diagnostics[0].code is IssueCode.RESOURCE_LIMIT_EXCEEDED


def test_large_token_no_automatic_node_id():
    raw = markup(cell='a' * 65_537)
    assert run(raw).status is Status.RESOURCE_LIMIT


def test_oversized_source_before_parser(monkeypatch):
    raw = b'<html>' + b'a' * 8_388_608
    monkeypatch.setattr(lexical, 'scan', lambda *a: pytest.fail('over-budget scan'))
    assert run(raw).status is Status.RESOURCE_LIMIT


def test_independent_lexical_dom_mismatch(monkeypatch):
    original = lexical.corroborate
    def change(root, lex, config):
        root.find('body')[0].set('style', 'changed')
        return original(root, lex, config)
    monkeypatch.setattr(lexical, 'corroborate', change)
    result = run(markup())
    assert result.status is Status.MALFORMED
    assert result.diagnostics[0].code is IssueCode.LEXICAL_DOM_MISMATCH


def test_resolver_refuses():
    with pytest.raises(lexical.ExternalResourceRefused):
        lexical.RefuseResolver().resolve('file:///secret', None, None)


def test_unexpected_programming_error_propagates(monkeypatch):
    def broken(*args):
        raise RuntimeError('programming error')
    monkeypatch.setattr(lexical, 'scan', broken)
    with pytest.raises(RuntimeError, match='programming error'):
        run(markup())


def test_alternative_encoding_with_non_utf8_body():
    raw = markup().replace(b'charset="utf-8"', b'charset="windows-1254"').replace(b'Example', b'\xfd')
    result = run(raw)
    assert result.status is Status.UNSUPPORTED
    assert result.format.encoding_declarations == ('windows-1254',)


def test_encoded_charset_literal_not_guessed():
    raw = markup().replace(b'charset="utf-8"', b'charset="utf&#45;8"')
    result = run(raw)
    assert result.status is Status.UNSUPPORTED
    assert result.format.encoding_declarations == ('utf&#45;8',)


def test_bom_container_conflict():
    result = run(b'\xef\xbb\xbfPK\x03\x04')
    assert result.status is Status.AMBIGUOUS
    assert result.diagnostics[0].code is IssueCode.ENCODING_CONFLICT
