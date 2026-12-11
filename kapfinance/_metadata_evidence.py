"""Bounded original-source selectors for the approved enumeration profile.

Only invoked after replay of the caller's physical interpretation. No financial
observation values, network operations, or alternate parser are used.
"""
from dataclasses import dataclass
from html import unescape
import re
from typing import Optional, Tuple

from lxml import etree

from . import _html_boundary as lexical
from . import metadata as m
from .enumeration import _COMPARATIVE_BALANCE_ROLES, _REMEDIATION_ADAPTER, _qualified_roles, _statement_regions

DATE = r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}'
PERIOD = re.compile(rf'(Current Period|Previous Period)( 3 Months)? ({DATE})(?: - ({DATE}))?')
COMPARATIVE_PERIOD = re.compile(rf'(Pre-Previous Period)() ({DATE})()')
INFL = re.compile(r'inflation|restat(?:ed|ement)|effect of corrections|adjustments related to tms 8|adjustments related to accounting policy changes|changes in accounting policy|adjusted beginning balance|IAS\s*29|TMS\s*29|TAS\s*29|hyperinflation|enflasyon|düzeltme', re.I)
IDENT = re.compile(r'\b(?:issuer|disclosure|notification|registration|company|tax)\s*(?:id|identifier|number|no\.?)(?:\b|:)|\b(?:ISIN|MERSIS|MERSİS|VKN|LEI)\b|\bKAP\s*(?:ID|disclosure)|\b(?:amendment|correction|corrected disclosure|timezone|time zone)\b', re.I)
TURKISH = re.compile(r'Hisse Başına|Pay Başına|Sürdürülen Faaliyetlerden')
ATTRS = ('class', 'column-id', 'colspan', 'rowspan', 'parent')


def layout(value):
    return re.sub(r'[ \t\r\n\f]+', ' ', value).strip(m.SPACE)


def period_match(view: str, comparative: bool = False) -> Optional[re.Match]:
    """Match the verified caption grammar and the optional third-instant label."""
    return PERIOD.fullmatch(view) or (COMPARATIVE_PERIOD.fullmatch(view) if comparative else None)


@dataclass(frozen=True)
class Cell:
    observation: m.MetadataObservation
    row: int
    column: int
    axis: m.ContextAxis
    view: str
    attrs: Tuple[Optional[str], ...]
    both_axes: bool


@dataclass(frozen=True)
class Pair:
    role: str
    header: m.SourceSpan
    statement: m.SourceSpan
    cells: Tuple[Cell, ...]
    grid: Tuple[Tuple[Tuple[Optional[str], Optional[str]], ...], ...]


class Acquisition:
    def __init__(self, source, enumeration, config):
        self.raw, self.digest, self.config = source.raw_bytes, source.document.sha256, config
        self.qualified_roles = _qualified_roles(enumeration.config)
        self.comparative_grids = enumeration.config.adapter_id == _REMEDIATION_ADAPTER
        self.lex = lexical.scan(self.raw, enumeration.config)
        parser = lexical.restricted_parser()
        self.root = etree.fromstring(self.raw, parser)
        if parser.error_log:
            raise m._Profile('Unexpected parser diagnostics during acquisition')
        self.elems, self.indexes = lexical.corroborate(self.root, self.lex, enumeration.config)
        self.observations = []
        self.count_contexts = 0
        self.projected = m._ProjectedSize(config.max_canonical_bytes)
        self._spans = {}
        self.name = source.location.original_name
        self.name_reason = None
        if config.filename_policy == 'unavailable-v1':
            self.name_reason = m.ReasonCode.NAME_UNAVAILABLE
        elif not m._name_valid(self.name):
            self.name_reason = m.ReasonCode.NAME_UNAVAILABLE_OR_PATH
        self.pairs = self._collect(enumeration)

    def attr(self, elem, name):
        n = self.lex.nodes[self.indexes[elem]]
        return n.preserved_attrs.get(name, n.attrs.get(name))

    def classes(self, elem):
        return tuple(x for x in re.split(r'[ \t\r\n\f]+', self.attr(elem, 'class') or '') if x)

    def span(self, elem):
        index = self.indexes[elem]
        if index not in self._spans:
            n = self.lex.nodes[index]
            self._spans[index] = m.SourceSpan.from_slice(self.raw, n.start, n.end)
        return self._spans[index]

    def literal(self, elem, *, view=False, bounded=True, after_label=None, compact=False):
        """Walk lexical gaps between corroborated child spans, not DOM text."""
        parts = []
        size = 0
        prefix = []
        found = after_label is None
        pending_space = False
        compact_size = 0
        # A valid admitted raw cell can contain at most one virtual space
        # between each pair of original characters after collapse. Longer
        # parse views cannot be recognized periods or qualifiers. Keep a
        # bounded prefix and a nonmatching sentinel even for oversized cells.
        compact_limit = 2*self.config.max_literal_utf8_bytes+64
        def append(piece):
            nonlocal size, found, pending_space, compact_size
            if not found:
                label, sep, piece = piece.partition(':')
                prefix.append(label)
                if not sep:
                    return
                if ''.join(prefix).strip(m.SPACE) != after_label:
                    raise m._Profile('Report field selector mismatch')
                found = True
            if compact:
                if compact_size > compact_limit:
                    return
                for token in re.finditer(r'[ \t\r\n\f]+|[^ \t\r\n\f]+', piece):
                    text=token.group()
                    if text[0] in m.SPACE:
                        pending_space=bool(parts)
                        continue
                    if pending_space:
                        parts.append(' ')
                        compact_size+=1
                        pending_space=False
                    remaining=compact_limit-compact_size
                    if len(text)>remaining:
                        parts.append(text[:max(0,remaining)]+'\uffff')
                        compact_size=compact_limit+1
                        return
                    parts.append(text)
                    compact_size+=len(text)
                return
            size += len(piece.encode('utf-8'))
            if bounded and size > self.config.max_literal_utf8_bytes:
                raise m._Budget(m.ReasonCode.LIMIT_LITERAL)
            parts.append(piece)
        def visit(e):
            node = self.lex.nodes[self.indexes[e]]
            if node.tag in lexical._VOID:
                if view and node.tag == 'br':
                    append(' ')
                return
            cursor = lexical._tag_end(self.raw, node.start, node.end)
            for child in e:
                if child not in self.indexes:
                    raise m._Profile('Unexpected non-element in source selector')
                n = self.lex.nodes[self.indexes[child]]
                append(unescape(self.raw[cursor:n.start].decode('utf-8')))
                visit(child)
                cursor = n.end
            end = self.raw.rfind(b'</', cursor, node.end)
            if end < cursor:
                raise m._Profile('Missing lexical closing token')
            append(unescape(self.raw[cursor:end].decode('utf-8')))
        visit(elem)
        if not found:
            raise m._Profile('Missing report field separator')
        return ''.join(parts)

    def add(self, field, *, elem=None, span=None, ordinal=None, value=None, argument=None):
        scope, selector, expected = m._OBSERVATION_RULES[field]
        argument = argument if argument is not None else expected
        if span is None and elem is not None:
            span = self.span(elem)
        if value is None:
            value = self.literal(elem)
        m._literal(value, self.config.max_literal_utf8_bytes)
        if len(self.observations) >= self.config.max_observations:
            raise m._Budget(m.ReasonCode.LIMIT_OBSERVATIONS)
        filename = scope is m.EvidenceScope.FILENAME
        locator = m._locator(self.digest, scope, ordinal, span, selector, argument, self.name if filename else None)
        result = m.MetadataObservation(m.Evidence(field, m.EvidenceKind.FILENAME if filename else m.EvidenceKind.BODY,
            value, locator, m.ResolutionStatus.OBSERVED), scope, ordinal, span, selector, argument)
        self.projected.append("observations", result)
        self.projected.append("base_evidence", m._LegacyProjection(result.evidence))
        self.observations.append(result)
        return result

    def _collect(self, enumeration):
        head, body = self.root.find('head'), self.root.find('body')
        direct = list(body)
        # Head selectors and inert properties precede body selectors. Sort
        # by original interval; equal-span semantic fields use canonical order.
        head_events = []
        for field, elem, key in (('source_encoding', head.xpath('./meta[@charset]')[0], 'charset'),
                                 ('office_generator', head.xpath('./meta[@name="Generator"]')[0], 'content')):
            head_events.append((self.span(elem), field, self.attr(elem, key)))
        _, a, b, _, literal = self.lex.comments[0]
        for key in ('BUSINESSGROUP', 'BUSINESSGROUPID'):
            matches = re.findall(r'<o:'+key+r' dt:dt="string">([^<>]*)</o:'+key+r'>', literal)
            openings = re.findall(r'<o:'+key+r'(?=[\s>])', literal)
            if len(matches) > 1 or len(matches) != len(openings):
                raise m._Profile('Unresolved Office property selector')
            if matches:
                head_events.append((m.SourceSpan.from_slice(self.raw,a,b), 'office_'+key.lower(), matches[0]))
        for span, field, value in sorted(head_events, key=lambda event: (event[0].start_byte, event[0].end_byte_exclusive, event[1])):
            self.add(field, span=span, value=value)
        for field, elem in zip(('raw_issuer_name', 'report_title_raw'), direct[:2]):
            self.add(field, elem=elem)
        for field, elem in zip(('publication_raw', 'disclosure_type_raw', 'nominal_fiscal_year', 'nominal_fiscal_quarter'), direct[2:6]):
            suffix = self.literal(elem, after_label=m._OBSERVATION_RULES[field][2])
            self.add(field, elem=elem, value=suffix)
        headers = sorted((e for e in enumeration.evidence if e.kind.value=='STATEMENT_HEADER'),key=lambda e:e.start_byte)
        roles = sorted((e for e in enumeration.evidence if e.kind.value=='STATEMENT_ROLE'),key=lambda e:e.start_byte)
        pairs = []
        tables = _statement_regions(direct, enumeration.config)
        self.statement_tables = tables[1::2]
        if len(headers)!=len(roles) or len(tables)!=2*len(roles):
            raise m._Profile('Enumeration statement cardinality mismatch')
        for i,(h,t,he,te) in enumerate(zip(tables[::2],tables[1::2],headers,roles)):
            hs,ts=self.span(h),self.span(t)
            if ((hs.start_byte,hs.end_byte_exclusive)!=(he.start_byte,he.end_byte_exclusive) or
                (ts.start_byte,ts.end_byte_exclusive)!=(te.start_byte,te.end_byte_exclusive) or 'tbl_'+te.literal not in self.classes(t)):
                raise m._Profile('Enumeration statement span mismatch')
            role=te.literal
            for name,row in zip(('presentation_raw','raw_scope'),h.xpath('./tbody/tr')):
                self.add(name+'_label',elem=row[0],ordinal=i)
                self.add(name,elem=row[1],ordinal=i)
            rows=t.xpath('./tbody/tr')
            positions={td:(ri,ci,row) for ri,row in enumerate(rows) for ci,td in enumerate(row)}
            cells=[]; caption=False; seen=set()
            # Preorder is original start-byte order under the corroborated
            # explicit HTML profile. Process all selected fields at each node
            # before descending, including nested language/caption selectors.
            for elem in t.iter():
                classes=self.classes(elem)
                events=[]
                if elem is t:
                    events.append(('statement_role','tbl_'+role,'tbl_'+role,None))
                for token in classes:
                    if token.startswith('content-') and token not in seen:
                        events.append(('language_marker',token,token,None));seen.add(token)
                if elem in positions:
                    ri,ci,row=positions[elem]
                    col='context-header' in classes; rb='taxonomy-context-cell' in classes
                    if col or rb:
                        attrs=tuple(self.attr(elem,key) for key in ATTRS)
                        # Classify with a bounded normalized view, but defer
                        # the raw literal/attribute cap to this selector's
                        # exact equal-span position in the event order.
                        view=self.literal(elem,view=True,bounded=False,compact=True)
                        comparative = (self.comparative_grids and role in _COMPARATIVE_BALANCE_ROLES
                                       and col and not rb and (ri, ci) == (0, 3))
                        match=period_match(view, comparative)
                        is_period=bool(match and not (match[2] and not match[4]) and not (col and rb))
                        is_qual=col and not rb and view in ('TC','FC','Total') and 'taxonomy-dimensional-header-cell' in classes and role in self.qualified_roles
                        field='period_context' if is_period else 'column_qualifier' if is_qual else 'unclassified_context'
                        events.append((field,None,None,(ri,ci,m.ContextAxis.COLUMN_HEADER if col else m.ContextAxis.ROW_BLOCK,view,attrs,col and rb)))
                    if not caption and 'abstract-row' in self.classes(row) and 'taxonomy-field-title' in classes:
                        events.append(('first_abstract_caption_raw',None,None,None));caption=True
                if not len(elem) and not any('taxonomy-context-value' in self.classes(a) for a in (elem,*elem.iterancestors('td'))) and (
                        'gwt-Label' in classes or 'typed-dimension-field-caption' in classes or 'taxonomy-field-title' in classes):
                    view=layout(self.literal(elem,view=True,bounded=False))
                    if INFL.search(view):events.append(('accounting_caption_cue',None,None,None))
                    if IDENT.search(view):events.append(('identity_or_correction_search_cue',None,None,None))
                    if 'typed-dimension-field-caption' in classes and TURKISH.search(view):events.append(('mixed_language_caption',None,None,None))
                for field,value,argument,cell in sorted(events,key=lambda event:(event[0],event[2] or '',event[1] or '')):
                    if value is None:
                        value=self.literal(elem)
                    m._literal(value,self.config.max_literal_utf8_bytes)
                    if cell is not None:
                        for attribute in cell[4]:
                            m._literal(attribute,self.config.max_literal_utf8_bytes)
                    if len(self.observations)>=self.config.max_observations:
                        raise m._Budget(m.ReasonCode.LIMIT_OBSERVATIONS)
                    if cell is not None and self.count_contexts>=self.config.max_contexts:
                        raise m._Budget(m.ReasonCode.LIMIT_CONTEXTS)
                    obs=self.add(field,elem=elem,ordinal=i,value=value,argument=argument)
                    if cell is not None:
                        self.count_contexts+=1
                        cells.append(Cell(obs,*cell))
            grid=tuple(tuple((self.attr(td,'colspan'),self.attr(td,'rowspan')) for td in row) for row in rows[:2])
            pairs.append(Pair(role,hs,ts,tuple(cells),grid))
        # Nonphysical filename selectors follow every source-relative event.
        if self.name_reason is None:
            tokens=[('original_name',self.name)]
            match=m._FILENAME.fullmatch(self.name)
            if match:
                tokens.extend(zip(('filename_report_group','candidate_filename_disclosure_id','filename_nominal_year','filename_nominal_quarter'),match.groups()))
            for field,value in sorted(tokens):
                self.add(field,value=value)
        # Collection order must match the canonical physical/filename ordering.
        self.observations=tuple(self.observations)
        m._require(tuple(o.order_key for o in self.observations)==tuple(sorted(o.order_key for o in self.observations)), 'Acquisition event order mismatch')
        return tuple(pairs)
