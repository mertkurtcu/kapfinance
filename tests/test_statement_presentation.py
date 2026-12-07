"""Statement-specific metadata stays scoped to the physical statement."""
from kapfinance.models import Scope
from test_metadata_resolution import fixture,extract


def test_scope_and_scale_heterogeneity():
    i=extract(fixture(header={0:('1.000 TL','Unconsolidated'),1:('1.000.000 TL','Consolidated')}))
    assert i.statements[0].scope is Scope.UNCONSOLIDATED
    assert i.statements[1].scope is Scope.CONSOLIDATED
    assert [s.monetary_scale for s in i.statements]==[1000,1000000,1,1]
    assert i.report_metadata.scope is Scope.UNKNOWN
    assert i.report_metadata.raw_scope is None
    assert not hasattr(i.report_metadata,'currency')
    assert any(x.code.value=='MIXED_PRESENTATION' for x in i.issues)


def test_duplicate_periods_not_collapsed():
    i=extract(fixture(change={1:['Current Period 01.04.2025 - 31.12.2025']*2}));s=i.statements[1]
    assert len(s.contexts)==2 and s.contexts[0].evidence_id!=s.contexts[1].evidence_id
    assert s.contexts[0].start==s.contexts[1].start


def _bank_grid(bad_grid=False, unknown=False):
    from kapfinance.enumeration import Family
    from test_metadata_resolution import instant
    raw = fixture(Family.BANKS)
    role = 'banks_role_210011'
    anchor = f'<tr class="{role}-row-1 abstract-row">'.encode()
    start = raw.index(anchor)
    end = raw.index(b'</tr>', start) + len(b'</tr>')
    first = (f'<tr class="{role}-row-1 abstract-row">'
             '<td colspan="3" class="taxonomy-field-title"><span class="content-en">Example</span></td>'
             f'<td class="context-header" colspan="3">{instant()}</td>'
             f'<td class="context-header" colspan="3">{instant("31.12.2024", True)}</td></tr>')
    second = f'<tr class="{role}-row-2"><td colspan="3">Context</td>'
    for j, token in enumerate(('TC', 'FC', 'Total') * 2):
        span = ' colspan="2"' if bad_grid and j == 0 else ''
        klass = 'context-header taxonomy-dimensional-header-cell'
        if unknown and j == 0:
            token = 'Unrecognized period'
            klass = 'context-header'
        second += f'<td class="{klass}"{span}>{token}</td>'
    second += '</tr>'
    return raw[:start] + (first + second).encode() + raw[end:]


def test_bank_grid_parent_proof():
    from kapfinance.metadata import ContextKind
    i = extract(_bank_grid())
    s = i.statements[0]
    parents = [c.evidence_id for c in s.contexts if c.kind is ContextKind.PERIOD]
    children = [c for c in s.contexts if c.kind is ContextKind.QUALIFIER]
    assert len(children) == 6
    assert [c.parent_period_evidence_id for c in children] == [parents[0]] * 3 + [parents[1]] * 3


def test_c21_unknown_bank_grid_preserves_dates():
    from test_metadata_resolution import START, END
    i = extract(_bank_grid(bad_grid=True))
    assert (i.current_coverage_start, i.current_coverage_end) == (START, END)
    assert all(c.parent_period_evidence_id is None for c in i.statements[0].contexts if c.qualifier)


def test_c22_unclassified_bank_context_blocks_end():
    from test_metadata_resolution import START
    i = extract(_bank_grid(bad_grid=True, unknown=True))
    assert i.current_coverage_start == START
    assert i.current_coverage_end is None


# CP01 local statement/context invariants and aggregate cross-checks.
from dataclasses import replace
from datetime import date, datetime
import pytest
from kapfinance import metadata as md


@pytest.fixture(scope='module')
def cp01_scoped():
    return extract(fixture())


def _change(decisions, name, **changes):
    return tuple(replace(d, **changes) if d.field == name else d for d in decisions)


@pytest.mark.parametrize('changes', [
    {'monetary_scale':1000}, {'monetary_scale':True}, {'currency':'USD'},
    {'currency':None}, {'presentation_raw':'USD'}, {'presentation_raw':''},
    {'raw_scope':'Unconsolidated'}, {'scope':Scope.UNCONSOLIDATED},
    {'language':None}, {'mixed_language_content':False}, {'statement_ordinal':True},
    {'role_raw':'unapproved'}, {'first_abstract_caption_raw':''},
], ids=['wrong-supported-scale','bool-scale','currency','half-map','unmapped-raw','blank-observed',
        'raw-scope','scope','language-null','mixed-false','bool-ordinal','role','blank-caption'])
def test_cp01_statement_local_value_invariants(cp01_scoped,changes):
    with pytest.raises(md.MetadataRecordError):
        replace(cp01_scoped.statements[0], **changes)


def test_cp01_coherent_forged_statement_rejected_by_aggregate(cp01_scoped):
    i=cp01_scoped;s=i.statements[0]
    forged=replace(s,presentation_raw='1.000 TL',monetary_scale=1000)
    assert forged.currency=='TRY'
    with pytest.raises(md.MetadataRecordError,match='presentation_raw'):
        replace(i,statements=(forged,*i.statements[1:]))
    forged=replace(s,raw_scope='Unconsolidated',scope=Scope.UNCONSOLIDATED)
    with pytest.raises(md.MetadataRecordError,match='raw_scope'):
        replace(i,statements=(forged,*i.statements[1:]))


@pytest.mark.parametrize('name', ['presentation_raw','currency','monetary_scale','raw_scope','scope',
                                  'first_abstract_caption_raw','language','functional_currency','per_cell_currency'],ids=str)
def test_cp01_statement_decision_support(cp01_scoped,name):
    i=cp01_scoped;s=i.statements[0]
    # Same statement; the role token is not a substitute for its typed field.
    forged=replace(s,decisions=_change(s.decisions,name,evidence_ids=(s.role_evidence_id,)))
    with pytest.raises(md.MetadataRecordError,match=name):
        replace(i,statements=(forged,*i.statements[1:]))


def test_cp01_context_cardinality_and_inventory(cp01_scoped):
    i=cp01_scoped;s=i.statements[0]
    with pytest.raises(md.MetadataRecordError, match='contexts'):
        replace(s,contexts=s.contexts[1:])
    forged=replace(s,contexts=s.contexts[1:],decisions=_change(s.decisions,'contexts',
                   evidence_ids=tuple(c.evidence_id for c in s.contexts[1:])))
    with pytest.raises(md.MetadataRecordError,match='Context inventory'):
        replace(i,statements=(forged,*i.statements[1:]))


@pytest.mark.parametrize('changes', [
    {'start':date(2025,1,1)}, {'end':date(2025,11,30)}, {'end':datetime(2025,12,31)},
    {'relation':md.PeriodRelation.PREVIOUS}, {'axis':md.ContextAxis.ROW_BLOCK},
    {'class_raw':'unmarked'}, {'row_ordinal':True}, {'cell_ordinal':-1},
    {'raw_literal':'Current Period 01.04.2025 - 30.11.2025'},
    {'duration_label':'3 Months'}, {'kind':md.ContextKind.UNCLASSIFIED},
], ids=['start','end','datetime','relation','axis','unmarked','bool-row','negative-cell','raw-end','duration','kind'])
def test_cp01_context_components_match_raw(cp01_scoped,changes):
    with pytest.raises(md.MetadataRecordError):
        replace(cp01_scoped.statements[1].contexts[0],**changes)


def test_cp01_context_own_cell_only(cp01_scoped):
    s=cp01_scoped.statements[1];c=s.contexts[0]
    with pytest.raises(md.MetadataRecordError,match='end'):
        replace(c,decisions=_change(c.decisions,'end',evidence_ids=(c.evidence_id,s.contexts[1].evidence_id)))
    with pytest.raises(md.MetadataRecordError,match='kind'):
        replace(c,decisions=_change(c.decisions,'kind',state=md.FieldState.UNSUPPORTED,reason_code=md.ReasonCode.UNSUPPORTED_TOKEN))


def test_cp01_qualifier_literal_and_approved_role():
    s=extract(_bank_grid()).statements[0]
    q=next(c for c in s.contexts if c.qualifier is md.Qualifier.TC)
    with pytest.raises(md.MetadataRecordError,match='Qualifier contradicts'):
        replace(q,qualifier=md.Qualifier.FC)
    with pytest.raises(md.MetadataRecordError,match='approved banking role'):
        replace(s,role_raw='general_role_210015')
    parent=next(c for c in s.contexts if c.evidence_id==q.parent_period_evidence_id)
    forged=replace(parent,period_kind=md.PeriodKind.DURATION,start=date(2025,4,1),
                   raw_literal='Current Period 01.04.2025 - 31.12.2025',
                   decisions=_change(parent.decisions,'start',state=md.FieldState.DERIVED,reason_code=md.ReasonCode.STRICT_DATE_PARSE))
    with pytest.raises(md.MetadataRecordError,match='Invalid context parent'):
        replace(s,contexts=tuple(forged if c is parent else c for c in s.contexts))


def test_cp01_ambiguous_axis_column_convention():
    from test_metadata_resolution import duration
    i=extract(fixture(change={1:[('context-header taxonomy-context-cell',duration())]}))
    c=i.statements[1].contexts[0]
    assert c.kind is md.ContextKind.UNCLASSIFIED and c.axis is md.ContextAxis.COLUMN_HEADER
    assert c.relation is None and c.start is None and c.end is None
    assert i.current_coverage_start is None and i.current_coverage_end is None


# CP02 M01-R1: actual admitted cells with malformed or inapplicable components.
@pytest.mark.parametrize('literal,kind_reason,relation,qualifier_reason', [
    ('','BLANK',None,'BLANK'),
    ('Unknown','UNSUPPORTED_TOKEN',None,'UNSUPPORTED_TOKEN'),
    ('Current Period 3 Months 31.12.2025','UNSUPPORTED_TOKEN',md.PeriodRelation.CURRENT,'NOT_APPLICABLE'),
    ('Previous Period unsupported','UNSUPPORTED_TOKEN',md.PeriodRelation.PREVIOUS,'NOT_APPLICABLE'),
    ('Current Period 6 Months 01.04.2025 - 31.12.2025','UNSUPPORTED_TOKEN',md.PeriodRelation.CURRENT,'NOT_APPLICABLE'),
    ('TC','UNSUPPORTED_LAYOUT',None,'UNSUPPORTED_TOKEN'),
    ('T<br>C','UNSUPPORTED_TOKEN',None,'UNSUPPORTED_TOKEN'),
    ('Cur<br>rent Period unsupported','UNSUPPORTED_TOKEN',None,'UNSUPPORTED_TOKEN'),
],ids=['blank','unknown','short-instant','previous','bad-duration-label','misplaced-dimension',
       'split-token','split-relation'])
def test_cp02_m01_unclassified_variants(literal,kind_reason,relation,qualifier_reason):
    i=extract(fixture(change={1:[literal]}))
    c=i.statements[1].contexts[0]
    assert c.kind is md.ContextKind.UNCLASSIFIED and c.relation is relation
    assert all(getattr(c,n) is None for n in ('period_kind','duration_label','start','end','qualifier','parent_period_evidence_id'))
    ds={d.field:d for d in c.decisions}
    assert ds['kind'].reason_code.value==kind_reason
    assert ds['qualifier'].reason_code.value==qualifier_reason
    assert ds['parent_period'].reason_code is md.ReasonCode.NOT_APPLICABLE
    if kind_reason=='UNSUPPORTED_LAYOUT':
        assert all(ds[n].reason_code is md.ReasonCode.NOT_APPLICABLE for n in ('relation','period_kind','duration_label','start','end'))
    with pytest.raises(md.MetadataRecordError):
        replace(c,duration_label='3 Months')
    with pytest.raises(md.MetadataRecordError):
        replace(c,end=date(2025,12,31))
    with pytest.raises(md.MetadataRecordError):
        replace(c,decisions=_change(c.decisions,'kind',state=md.FieldState.DERIVED,reason_code=md.ReasonCode.EXPLICIT_LABEL))


def test_cp02_m01_unclassified_not_applicable_and_relation():
    c=extract(fixture(change={1:['Previous Period unsupported']})).statements[1].contexts[0]
    with pytest.raises(md.MetadataRecordError):
        replace(c,relation=md.PeriodRelation.CURRENT)
    with pytest.raises(md.MetadataRecordError):
        replace(c,decisions=_change(c.decisions,'qualifier',state=md.FieldState.UNSUPPORTED,
                                     reason_code=md.ReasonCode.UNSUPPORTED_TOKEN))
    dim=extract(fixture(change={1:['TC']})).statements[1].contexts[0]
    with pytest.raises(md.MetadataRecordError):
        replace(dim,raw_literal='Unrelated cue')
    with pytest.raises(md.MetadataRecordError):
        replace(dim,decisions=_change(dim.decisions,'start',state=md.FieldState.UNSUPPORTED,
                                       reason_code=md.ReasonCode.UNSUPPORTED_TOKEN))


def test_cp02_m01_independent_endpoints_and_inapplicable_start():
    from test_metadata_resolution import duration, END
    c=extract(fixture(change={1:[duration('31.02.2025')]})).statements[1].contexts[0]
    assert c.start is None and c.end==END
    ds={d.field:d for d in c.decisions}
    assert ds['start'].reason_code is md.ReasonCode.INVALID_CALENDAR
    assert ds['end'].reason_code is md.ReasonCode.STRICT_DATE_PARSE
    with pytest.raises(md.MetadataRecordError):
        replace(c,decisions=_change(c.decisions,'start',state=md.FieldState.UNKNOWN,
                                     reason_code=md.ReasonCode.NOT_APPLICABLE))
    instant=extract(fixture()).statements[0].contexts[0]
    with pytest.raises(md.MetadataRecordError):
        replace(instant,decisions=_change(instant.decisions,'start',state=md.FieldState.UNSUPPORTED,
                                           reason_code=md.ReasonCode.INVALID_CALENDAR))


def test_cp02_m02_wrong_existing_grid_parent():
    st=extract(_bank_grid()).statements[0]
    c=next(c for c in st.contexts if c.kind is md.ContextKind.QUALIFIER)
    wrong=next(p for p in st.contexts if p.kind is md.ContextKind.PERIOD and p.evidence_id!=c.parent_period_evidence_id)
    forged=replace(c,parent_period_evidence_id=wrong.evidence_id,
                   decisions=_change(c.decisions,'parent_period',evidence_ids=(wrong.evidence_id,c.evidence_id)))
    with pytest.raises(md.MetadataRecordError,match='Wrong qualifier grid parent'):
        replace(st,contexts=tuple(forged if x is c else x for x in st.contexts))


@pytest.mark.parametrize('change',[{'colspan_raw':'2'},{'rowspan_raw':'2'},{'cell_ordinal':7}],ids=['colspan','rowspan','position'])
def test_cp02_m02_grid_claim_requires_geometry(change):
    st=extract(_bank_grid()).statements[0]
    c=st.contexts[-1]
    forged=replace(c,**change)
    with pytest.raises(md.MetadataRecordError,match='grid'):
        replace(st,contexts=(*st.contexts[:-1],forged))


def test_cp02_m02_unresolved_grid_requires_all_competing_parents():
    st=extract(_bank_grid(bad_grid=True)).statements[0]
    c=next(c for c in st.contexts if c.kind is md.ContextKind.QUALIFIER)
    d=next(d for d in c.decisions if d.field=='parent_period')
    assert len(d.evidence_ids)==3
    forged=replace(c,decisions=_change(c.decisions,'parent_period',evidence_ids=(c.evidence_id,)))
    with pytest.raises(md.MetadataRecordError,match='parent candidates'):
        replace(st,contexts=tuple(forged if x is c else x for x in st.contexts))


def test_cp02_m02_context_position_order_agrees_with_source_spans(cp01_scoped):
    i=cp01_scoped;st=i.statements[1]
    a,b=st.contexts
    # Move first cell to the later row and second to earlier, rebinding order.
    moved=(replace(b,row_ordinal=0,cell_ordinal=1),replace(a,row_ordinal=0,cell_ordinal=2))
    forged=replace(st,contexts=moved,decisions=_change(st.decisions,'contexts',
                    evidence_ids=tuple(c.evidence_id for c in moved)))
    with pytest.raises(md.MetadataRecordError):
        replace(i,statements=(i.statements[0],forged,*i.statements[2:]))


def test_cp02_m02_shared_language_and_overlapping_selectors(cp01_scoped):
    i=cp01_scoped;st=i.statements[0]
    marker=next(o for o in i.observations if o.evidence.field=='language_marker' and o.statement_ordinal==0)
    caption=next(o for o in i.observations if o.evidence.field=='first_abstract_caption_raw' and o.statement_ordinal==0)
    assert caption.span.contains(marker.span)
    assert marker.observation_id in next(d for d in st.decisions if d.field=='language').evidence_ids
    assert marker.observation_id in next(d for d in i.report_decisions if d.field=='language').evidence_ids
    assert sum(o.observation_id==marker.observation_id for o in i.observations)==1


def test_cp02_m02_legitimate_equal_span_office_properties(cp01_scoped):
    i=cp01_scoped
    a,b=(next(o for o in i.observations if o.evidence.field==name)
         for name in ('office_businessgroup','office_businessgroupid'))
    assert a.span==b.span and a.selector_argument!=b.selector_argument
    assert a.observation_id!=b.observation_id
    assert md.MetadataInterpretation.from_json(i.to_json())==i


def test_cp02_m02_unmarked_grid_cell_requires_actual_source_proof():
    from test_metadata_resolution import START, END
    raw=_bank_grid().replace(b'<td colspan="3">Context</td>',b'<td colspan="2">Context</td>',1)
    i=extract(raw)
    assert (i.current_coverage_start,i.current_coverage_end)==(START,END)
    st=i.statements[0]
    qs=tuple(c for c in st.contexts if c.kind is md.ContextKind.QUALIFIER)
    assert len(qs)==6 and all(c.parent_period_evidence_id is None for c in qs)
    for c in qs:
        d=next(d for d in c.decisions if d.field=='parent_period')
        assert d.reason_code is md.ReasonCode.AMBIGUOUS_ASSOCIATION
        assert len(d.evidence_ids)==3


@pytest.mark.parametrize('variant', ['unit-spans','bad-rowspan','missing-cell','duplicate-qualifier','unknown-token','dual-axis','competing-parents','unmarked-stub','current-parent-axis','previous-parent-axis'],ids=['unit-spans','rowspan','missing','duplicate','unknown','axis','parents','stub','current-parent-axis','previous-parent-axis'])
def test_cp04_m06_grid_variants(variant):
    from test_metadata_resolution import START, END
    raw=_bank_grid()
    marker=b'<td class="context-header taxonomy-dimensional-header-cell">TC</td>'
    if variant=='unit-spans':raw=raw.replace(b'class="context-header taxonomy-dimensional-header-cell"',b'class="context-header taxonomy-dimensional-header-cell" colspan="1" rowspan="1"')
    elif variant=='bad-rowspan':raw=raw.replace(b'<td colspan="3">Context</td>',b'<td colspan="3" rowspan="2">Context</td>',1)
    elif variant=='missing-cell':raw=raw.replace(marker,b'',1)
    elif variant=='duplicate-qualifier':raw=raw.replace(marker,marker+marker,1)
    elif variant=='unknown-token':raw=raw.replace(marker,marker.replace(b'>TC<',b'>Unknown<'),1)
    elif variant=='dual-axis':raw=raw.replace(marker,marker.replace(b'context-header ',b'context-header taxonomy-context-cell '),1)
    elif variant=='competing-parents':raw=raw.replace(b'Previous Period 31.12.2024',b'Current Period 31.12.2025',1)
    elif variant=='unmarked-stub':raw=raw.replace(b'<td colspan="3">Context</td>',b'<td colspan="2">Context</td>',1)
    elif variant=='current-parent-axis':raw=raw.replace(b'class="context-header" colspan="3">Current Period',b'class="taxonomy-context-cell" colspan="3">Current Period',1)
    elif variant=='previous-parent-axis':raw=raw.replace(b'class="context-header" colspan="3">Previous Period',b'class="taxonomy-context-cell" colspan="3">Previous Period',1)
    i=extract(raw);s=i.statements[0]
    qualifiers=[c for c in s.contexts if c.kind is md.ContextKind.QUALIFIER]
    expected_count={'missing-cell':5,'duplicate-qualifier':7,'unknown-token':5,'dual-axis':5}.get(variant,6)
    assert len(qualifiers)==expected_count and len({c.evidence_id for c in qualifiers})==expected_count
    for c in qualifiers:
        d=next(d for d in c.decisions if d.field=='parent_period')
        assert c.start is c.end is None and c.qualifier.value in ('TC','FC','Total')
        if variant=='unit-spans':
            assert c.parent_period_evidence_id==s.contexts[0 if c.cell_ordinal<=3 else 1].evidence_id
            assert d.reason_code.value=='EXACT_GRID'
        else:
            assert c.parent_period_evidence_id is None and d.reason_code.value=='AMBIGUOUS_ASSOCIATION'
            assert d.evidence_ids==(s.contexts[0].evidence_id,s.contexts[1].evidence_id,c.evidence_id)
    assert i.current_coverage_start==START
    assert i.current_coverage_end==(None if variant in ('unknown-token','dual-axis','current-parent-axis') else END)
    assert i.report_metadata.fiscal_start is i.report_metadata.fiscal_end is None
