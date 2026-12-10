"""Synthetic exact-token and independent-coverage regressions."""
from datetime import date
from dataclasses import replace
import pytest
from kapfinance.enumeration import enumerate_source, FAMILIES, Family, Status
from kapfinance.metadata import extract_metadata, ExtractionStatus, MetadataConfig, FieldState
from test_report_enumeration import HEAD, source

S='01.04.2025';E='31.12.2025';X='01.03.2025';Y='30.11.2025'
START=date(2025,4,1);END=date(2025,12,31)

def duration(s=S,e=E,short=False,previous=False):
    return ('Previous' if previous else 'Current')+' Period'+(' 3 Months' if short else '')+' '+s+' - '+e

def instant(e=E,previous=False):return ('Previous' if previous else 'Current')+' Period '+e

def fixture(family=Family.GENERAL,change=None,header=None,year='2025',period='4',publication='06.02.2026 10:20:30'):
    parts=['<html>',HEAD,'<body><h1>Örnek &amp; Co.</h1><h1>Financial Report</h1>',f'<div>Publish Date:{publication}</div><div>Disclosure Type:FR</div><div>Year:{year}</div><div>Period:{period}</div>']
    roles=FAMILIES[family]
    for i,role in enumerate(roles):
        instant_role=role.rsplit('_',1)[1] in ('210015','210011','210500','210004')
        axis='taxonomy-context-cell' if i==len(roles)-1 else 'context-header'
        contexts=[instant() if instant_role else duration(),instant('31.12.2024',True) if instant_role else duration('01.04.2024','31.12.2024',previous=True)]
        if change and i in change:contexts=change[i]
        p,sc=header.get(i,('TL','Consolidated')) if header else ('TL','Consolidated')
        parts.append(f'<table class="financial-header-table"><tbody><tr><td>Presentation Currency</td><td>{p}</td></tr><tr><td>Nature of Financial Statements</td><td>{sc}</td></tr></tbody></table>')
        parts.append(f'<table class="financial-table tbl_{role}"><tbody><tr class="{role}-row-1 abstract-row"><td class="taxonomy-field-title"><span class="content-en">Example</span></td>')
        for item in contexts:
            a,v=item if isinstance(item,tuple) else (axis,item)
            parts.append(f'<td class="{a}">{v}</td>')
        parts.append('</tr></tbody></table>')
    return (''.join(parts)+'</body></html>').encode('utf-8')

def extract(raw, name='TEST_0042_2025_4.xls', **kwargs):
    s=source(raw,name);enum=enumerate_source(s).interpretation
    assert enum.status is Status.COMPLETE
    r=extract_metadata(s,enum,**kwargs)
    assert r.status is ExtractionStatus.EXTRACTED
    return r.interpretation

CASES=[
 ('C01',{},START,END),('C02',{0:[]},START,None),
 ('C04',{1:[duration('31.02.2025')]},None,END),('C05',{1:[duration(e='31.11.2025')]},START,None),
 ('C06',{3:[duration('01.04.2024','31.12.2024',previous=True)]},None,None),('C07',{1:[duration(X)]},None,END),('C08',{1:[duration(e=Y)]},START,None),('C09',{1:[duration(E,S)]},None,None),
 ('C10',{1:[duration(),duration()]},START,END),('C11',{1:[duration(),duration(e=Y)]},START,None),
 ('C12',{1:[duration(),duration('01.10.2025',short=True)]},START,END),('C13',{1:[duration(),duration('01.10.2025',Y,True)]},START,None),('C14',{1:[duration(),duration(X,E,True)]},None,END),
 ('C15',{1:[duration(),duration('31.02.2025',E,True)]},START,END),('C16',{1:[duration(),duration('01.10.2025','31.11.2025',True)]},START,None),('C17',{1:[duration('01.10.2025',E,True)]},None,None),
 ('C18',{1:[duration(),'Unrecognized context']},None,None),('C19',{1:[duration(),'Previous Period unsupported']},START,END),('C20',{1:[instant()]},None,None),('C27',{2:[duration(),duration('01.10.2025',short=True)]},None,None),('C28',{1:[duration(),duration('01.01.2024','31.12.2024',previous=True),duration('01.10.2024','31.12.2024',True,True)]},START,END),
]
@pytest.mark.parametrize('case,change,start,end',CASES,ids=[x[0] for x in CASES])
def test_coverage_cases(case,change,start,end):
    i=extract(fixture(change=change));assert (i.current_coverage_start,i.current_coverage_end)==(start,end)
    assert i.report_metadata.fiscal_start is i.report_metadata.fiscal_end is None

@pytest.mark.parametrize('family',tuple(FAMILIES),ids=['general','banks','insurance'])
def test_families(family):
    i=extract(fixture(family));assert (i.current_coverage_start,i.current_coverage_end)==(START,END)
    assert len(i.statements)==len(FAMILIES[family])

@pytest.mark.parametrize('literal,expected', [('TL',1),('1.000 TL',1000),('1.000.000 TL',1000000),('USD',None),('1000 TL',None),('tl',None),('',None)],ids=['tl','thousand','million','usd','unsupported-number','lowercase','blank'])
def test_exact_money_tokens(literal,expected):
    i=extract(fixture(header={0:(literal,'Consolidated')}));assert i.statements[0].monetary_scale==expected
    assert i.statements[0].currency==('TRY' if expected else None)
    assert i.statements[1].monetary_scale==1

@pytest.mark.parametrize('raw,day,local',[('06.02.2026',date(2026,2,6),False),('06.02.2026 25:00:00',date(2026,2,6),False),('31.02.2026 12:00:00',None,False),('06.02.2026 12:00:00',date(2026,2,6),True),('2026-02-06',None,False)],ids=['date-only','bad-clock','bad-date','valid','unsupported'])
def test_publication(raw,day,local):
    i=extract(fixture(publication=raw));assert i.publication_date==day;assert bool(i.report_metadata.publication_local)==local
    assert i.report_metadata.publication_utc is i.report_metadata.publication_timezone is None

def test_nominal_body_disagreement():
    i=extract(fixture(year='2026',period='1'));assert i.current_coverage_end==END;assert i.report_metadata.nominal_fiscal_year==2026
    assert any(x.code.value=='NOMINAL_CALENDAR_BUCKET_DIFFERENCE' for x in i.issues)
    assert any(x.code.value=='FILENAME_BODY_MISMATCH' for x in i.issues)

def test_invalid_body_no_filename_backfill():
    i=extract(fixture(period='9'));assert i.report_metadata.nominal_fiscal_quarter is None;assert i.filename_nominal_quarter==4;assert i.current_coverage_end==END

def test_bank_instant_disagreement():
    i=extract(fixture(Family.BANKS,change={1:[instant(Y)]}));assert i.current_coverage_start==START and i.current_coverage_end is None


# CP01 typed parse rules when raw spellings disagree. These are resolver
# fragment cases, not assertions of broader enumeration admission.
@pytest.mark.parametrize('literals,value,reason', [
    ((),(None,None),'M:NO_PRESENTATION_TOKEN'),
    (('',' '),(None,None),'M:NO_PRESENTATION_TOKEN'),
    (('TL',' TL '),('TRY',1),'D:EXACT_TOKEN_MAP'),
    (('TL','1.000 TL'),(None,None),'C:CONTRADICTORY'),
    (('TL',''),(None,None),'C:CONTRADICTORY'),
    (('USD',' USD '),(None,None),'S:NO_PRESENTATION_TOKEN'),
],ids=['absent','blank','same-view','distinct-supported','blank-vs-supported','unsupported'])
def test_cp01_money_parse_view_consensus(literals,value,reason):
    from kapfinance import metadata as m
    assert m._token_result(literals,m._MONEY_TOKENS,monetary=True,unknown=(None,None))==(value,reason)
    if len(set(literals))>1:
        assert m._raw_result(literals)==(None,'C:CONTRADICTORY')


def test_cp01_br_period_literals_remain_exact():
    i=extract(fixture().replace(b'Current Period 01.04.2025',b'Current Period<br>01.04.2025'))
    c=i.statements[1].contexts[0]
    assert c.raw_literal=='Current Period01.04.2025 - 31.12.2025'
    assert c.start==START and c.end==END
    assert (i.current_coverage_start,i.current_coverage_end)==(START,END)


# CP02 M03: exact local diagnostic-only inventory. Endpoint algorithm
# verification against all thirty independent cases remains CP04.
def test_cp02_m03_short_conflict_includes_invalid_anchor():
    from kapfinance.metadata import ReasonCode
    i=extract(fixture(change={1:[duration(),duration('01.09.2025',short=True),
                                duration('01.10.2025',short=True),duration('31.02.2025',short=True)]}))
    st=i.statements[1]
    x,=tuple(x for x in i.issues if x.field=='contexts' and x.reason_code is ReasonCode.CONTRADICTORY)
    assert x.statement_ordinal==1
    assert x.evidence_ids==tuple(c.evidence_id for c in st.contexts if c.duration_label=='3 Months')
    assert (i.current_coverage_start,i.current_coverage_end)==(START,END)


def test_cp02_m03_unapproved_role_no_local_short_conflict():
    from kapfinance.metadata import ReasonCode
    i=extract(fixture(change={2:[duration(),duration('01.09.2025',short=True),duration('01.10.2025',short=True)]}))
    assert not any(x.field=='contexts' and x.reason_code is ReasonCode.CONTRADICTORY for x in i.issues)
    assert i.current_coverage_start is None and i.current_coverage_end is None


def test_cp02_m03_simultaneous_independent_issues():
    from kapfinance.metadata import ReasonCode
    i=extract(fixture(publication='06.02.2026 25:00:00',
                      change={1:[duration('31.02.2025')]},
                      header={0:('USD','Consolidated'),1:('1.000 TL','Unconsolidated')}))
    assert i.publication_date==date(2026,2,6) and i.report_metadata.publication_local is None
    assert i.current_coverage_start is None and i.current_coverage_end==END
    assert i.statements[0].currency is None and i.statements[1].monetary_scale==1000
    assert any(x.field=='publication_local' and x.reason_code is ReasonCode.INVALID_CLOCK for x in i.issues)
    assert any(x.field=='currency' and x.statement_ordinal==0 and x.reason_code is ReasonCode.NO_PRESENTATION_TOKEN for x in i.issues)
    assert any(x.field=='scope' and x.statement_ordinal is None and x.reason_code is ReasonCode.SCOPE_HETEROGENEITY for x in i.issues)
    assert any(x.field=='start' and x.statement_ordinal==1 and x.reason_code is ReasonCode.INVALID_CALENDAR and x.span for x in i.issues)
    assert tuple(x.order_key for x in i.issues)==tuple(sorted(set(x.order_key for x in i.issues)))


# CP04: independent C01-C30 expectations. These descriptions are test data,
# never calculated with the production temporal resolver.
from kapfinance import metadata as _md
from datetime import datetime, timezone


def _cp04_period(raw, start, end, *, previous=False, short=False, axis='COLUMN_HEADER',
                 instant_shape=False, reversed_interval=False, invalid_start=False, invalid_end=False):
    return (raw, 'PERIOD', axis, 'PREVIOUS' if previous else 'CURRENT',
            'INSTANT' if instant_shape else 'DURATION', '3 Months' if short else None,
            start, end, 'EXPLICIT_LABEL',
            'NOT_APPLICABLE' if instant_shape else 'REVERSED_INTERVAL' if reversed_interval else 'INVALID_CALENDAR' if invalid_start else 'STRICT_DATE_PARSE',
            'REVERSED_INTERVAL' if reversed_interval else 'INVALID_CALENDAR' if invalid_end else 'STRICT_DATE_PARSE')


def _cp04_unknown(raw, *, relation=None, reason='UNSUPPORTED_TOKEN', axis='COLUMN_HEADER'):
    endpoint_reason = 'NOT_APPLICABLE' if reason == 'UNSUPPORTED_LAYOUT' else reason
    return (raw, 'UNCLASSIFIED', axis, relation, None, None, None, None,
            reason, endpoint_reason, endpoint_reason)


_C04_S = START
_C04_E = END
_C04_X = date(2025,3,1)
_C04_Y = date(2025,11,30)
_C04_O = date(2025,10,1)
_C04_PS = date(2024,4,1)
_C04_PE = date(2024,12,31)
_C04_D = _cp04_period(duration(), START, END)
_C04_I = _cp04_period(instant(), None, END, instant_shape=True)
_C04_PREVD = _cp04_period(duration('01.04.2024','31.12.2024',previous=True), _C04_PS,_C04_PE,previous=True)
_C04_PREVI = _cp04_period(instant('31.12.2024',True),None,_C04_PE,previous=True,instant_shape=True)
_C04_OK = ('DERIVED','COMPLETE_CONSENSUS')
_C04_MISSING = ('MISSING','MISSING_REQUIRED_CONTEXT')
_C04_CONFLICT = ('CONFLICT','CONTRADICTORY')
_C04_INVALID = ('UNSUPPORTED','INVALID_CALENDAR')
_C04_REVERSE = ('CONFLICT','REVERSED_INTERVAL')
_C04_AMBIG = ('AMBIGUOUS','AMBIGUOUS_ASSOCIATION')
_C04_LAYOUT = ('UNSUPPORTED','UNSUPPORTED_LAYOUT')
_C04_SHORT = _cp04_period(duration('01.10.2025',short=True),_C04_O,END,short=True)

# Each scenario specifies changed cells independently, both typed endpoints,
# and exact decision-state/reason pairs. Unchanged roles are explicit below.
_CP04_CASES = [
 ('C01',{},START,END,_C04_OK,_C04_OK),
 ('C02',{0:[]},START,None,_C04_OK,_C04_MISSING),
 ('C03',{1:[_cp04_period(instant(Y),None,_C04_Y,instant_shape=True)]},START,None,_C04_OK,_C04_CONFLICT),
 ('C04',{1:[_cp04_period(duration('31.02.2025'),None,END,invalid_start=True)]},None,END,_C04_INVALID,_C04_OK),
 ('C05',{1:[_cp04_period(duration(e='31.11.2025'),START,None,invalid_end=True)]},START,None,_C04_OK,_C04_INVALID),
 ('C06',{3:[_C04_PREVD]},None,None,_C04_MISSING,_C04_MISSING),
 ('C07',{1:[_cp04_period(duration(X),_C04_X,END)]},None,END,_C04_CONFLICT,_C04_OK),
 ('C08',{1:[_cp04_period(duration(e=Y),START,_C04_Y)]},START,None,_C04_OK,_C04_CONFLICT),
 ('C09',{1:[_cp04_period(duration(E,S),None,None,reversed_interval=True)]},None,None,_C04_REVERSE,_C04_REVERSE),
 ('C10',{1:[_C04_D,_C04_D]},START,END,_C04_OK,_C04_OK),
 ('C11',{1:[_C04_D,_cp04_period(duration(e=Y),START,_C04_Y)]},START,None,_C04_OK,_C04_CONFLICT),
 ('C12',{1:[_C04_D,_C04_SHORT]},START,END,_C04_OK,_C04_OK),
 ('C13',{1:[_C04_D,_cp04_period(duration('01.10.2025',Y,True),_C04_O,_C04_Y,short=True)]},START,None,_C04_OK,_C04_CONFLICT),
 ('C14',{1:[_C04_D,_cp04_period(duration(X,E,True),_C04_X,END,short=True)]},None,END,_C04_CONFLICT,_C04_OK),
 ('C15',{1:[_C04_D,_cp04_period(duration('31.02.2025',E,True),None,END,short=True,invalid_start=True)]},START,END,_C04_OK,_C04_OK),
 ('C16',{1:[_C04_D,_cp04_period(duration('01.10.2025','31.11.2025',True),_C04_O,None,short=True,invalid_end=True)]},START,None,_C04_OK,_C04_INVALID),
 ('C17',{1:[_C04_SHORT]},None,None,_C04_MISSING,_C04_MISSING),
 ('C18',{1:[_C04_D,_cp04_unknown('Unrecognized context')]},None,None,_C04_AMBIG,_C04_AMBIG),
 ('C19',{1:[_C04_D,_cp04_unknown('Previous Period unsupported',relation='PREVIOUS')]},START,END,_C04_OK,_C04_OK),
 ('C20',{1:[_C04_I]},None,None,_C04_LAYOUT,_C04_LAYOUT),
 ('C23',{},START,END,_C04_OK,_C04_OK),
 ('C24',{},START,END,_C04_OK,_C04_OK),
 ('C25',{},START,END,_C04_OK,_C04_OK),
 ('C27',{2:[_C04_D,_C04_SHORT]},None,None,_C04_LAYOUT,_C04_LAYOUT),
 ('C28',{1:[_C04_D,_cp04_period(duration('01.01.2024','31.12.2024',previous=True),date(2024,1,1),_C04_PE,previous=True),_cp04_period(duration('01.10.2024','31.12.2024',True,True),date(2024,10,1),_C04_PE,previous=True,short=True)]},START,END,_C04_OK,_C04_OK),
]

_CP04_ISSUES = {'MISSING_REQUIRED_CONTEXT':'INCOMPLETE_CURRENT_COVERAGE',
    'INVALID_CALENDAR':'UNSUPPORTED_FIELD_FORMAT','UNSUPPORTED_LAYOUT':'UNSUPPORTED_FIELD_FORMAT',
    'UNSUPPORTED_TOKEN':'UNSUPPORTED_FIELD_FORMAT','AMBIGUOUS_ASSOCIATION':'AMBIGUOUS_CONTEXT',
    'CONTRADICTORY':'CONFLICTING_EVIDENCE','REVERSED_INTERVAL':'CONFLICTING_EVIDENCE',
    'BLANK':'BLANK_VALUE'}


def _cp04_assert_issue(i,field,reason,ids,ordinal=None,span=None):
    found=[x for x in i.issues if x.field==field and x.statement_ordinal==ordinal and x.span==span
           and x.reason_code.value==reason]
    assert len(found)==1
    issue=found[0]
    assert issue.evidence_ids==ids and issue.code.value==_CP04_ISSUES[reason]
    assert issue.stage.value=='RESOLUTION' and issue.severity.value=='WARNING'


def _cp04_assert_cells(i,ordinal,expected):
    st=i.statements[ordinal]
    assert len(st.contexts)==len(expected)
    obs={o.observation_id:o for o in i.observations}
    for pos,(c,e) in enumerate(zip(st.contexts,expected),1):
        raw,kind,axis,relation,shape,label,start,end,kr,sr,er=e
        assert (c.row_ordinal,c.cell_ordinal)==(0,pos)
        assert (c.raw_literal,c.kind.value,c.axis.value,c.relation.value if c.relation else None,
                c.period_kind.value if c.period_kind else None,c.duration_label,c.start,c.end)==e[:8]
        ds={d.field:d for d in c.decisions}
        for field,reason in (('kind',kr),('start',sr),('end',er)):
            assert ds[field].reason_code.value==reason
            state={'EXPLICIT_LABEL':'DERIVED','STRICT_DATE_PARSE':'DERIVED','NOT_APPLICABLE':'UNKNOWN',
                   'UNSUPPORTED_TOKEN':'UNSUPPORTED','UNSUPPORTED_LAYOUT':'UNSUPPORTED',
                   'INVALID_CALENDAR':'UNSUPPORTED','REVERSED_INTERVAL':'CONFLICT',
                   'AMBIGUOUS_ASSOCIATION':'AMBIGUOUS','BLANK':'MISSING'}[reason]
            assert ds[field].state.value==state and ds[field].evidence_ids==(c.evidence_id,)
            if reason in _CP04_ISSUES:
                _cp04_assert_issue(i,field,reason,(c.evidence_id,),ordinal,obs[c.evidence_id].span)
        assert obs[c.evidence_id].statement_ordinal==ordinal and obs[c.evidence_id].evidence.original_literal==raw
    assert len({c.evidence_id for c in st.contexts})==len(expected)


def _cp04_assert_coverage(i,start,end,sd,ed,expected_start_ids,expected_end_ids):
    assert (i.current_coverage_start,i.current_coverage_end)==(start,end)
    assert i.report_metadata.fiscal_start is None and i.report_metadata.fiscal_end is None
    ds={d.field:d for d in i.report_decisions}
    for field,expect,links,fiscal in (('current_coverage_start',sd,expected_start_ids,'fiscal_start'),
                                     ('current_coverage_end',ed,expected_end_ids,'fiscal_end')):
        decision=ds[field]
        assert (decision.state.value,decision.reason_code.value)==expect
        assert decision.evidence_ids==tuple(links)
        assert ds[fiscal].state.value=='UNKNOWN' and ds[fiscal].reason_code.value=='NO_DIRECT_FISCAL_BOUNDS'
        assert ds[fiscal].evidence_ids==tuple(links)
        if expect[1] in _CP04_ISSUES:
            _cp04_assert_issue(i,field,expect[1],tuple(links))
        else:
            assert not any(x.field==field and x.reason_code.value in _CP04_ISSUES for x in i.issues)


@pytest.mark.parametrize('case,change,start,end,sd,ed',_CP04_CASES,ids=[x[0] for x in _CP04_CASES])
def test_cp04_m06_coverage_design(case,change,start,end,sd,ed):
    family=Family.BANKS if case=='C03' else Family.GENERAL
    instant_roles=(0,1) if family is Family.BANKS else (0,)
    equity=len(FAMILIES[family])-1
    options={'year':'2026','period':'1'} if case=='C23' else {'period':'9'} if case=='C25' else {}
    name='TEST_0042_2026_1.xls' if case=='C23' else 'TEST_0042_2024_3.xls' if case=='C24' else 'TEST_0042_2025_4.xls'
    i=extract(fixture(family,change={n:[e[0] for e in cells] for n,cells in change.items()},**options),name)
    starts=[];ends=[];previous=[]
    for n in range(len(FAMILIES[family])):
        expected=change.get(n,[_C04_I,_C04_PREVI] if n in instant_roles else [_C04_D,_C04_PREVD])
        if n==equity:
            expected=[(e[0],e[1],'ROW_BLOCK',*e[3:]) for e in expected]
        _cp04_assert_cells(i,n,expected)
        for c,e in zip(i.statements[n].contexts,expected):
            if e[3]=='PREVIOUS':previous.append(c.evidence_id)
            else:
                ends.append(c.evidence_id)
                if n not in instant_roles:starts.append(c.evidence_id)
    _cp04_assert_coverage(i,start,end,sd,ed,starts,ends)
    ds={d.field:d for d in i.report_decisions}
    assert ds['comparative_contexts'].evidence_ids==tuple(previous)
    assert not any(x.code.value=='NOMINAL_CALENDAR_BUCKET_DIFFERENCE' for x in i.issues) or case=='C23'
    if case=='C23':
        assert (i.report_metadata.nominal_fiscal_year,i.report_metadata.nominal_fiscal_quarter)==(2026,1)
        assert [x.code.value for x in i.issues if x.field=='current_coverage_end']==['NOMINAL_CALENDAR_BUCKET_DIFFERENCE']
        assert not any(x.code.value=='FILENAME_BODY_MISMATCH' for x in i.issues)
    if case=='C24':
        assert (i.filename_nominal_year,i.filename_nominal_quarter)==(2024,3)
        assert (i.report_metadata.nominal_fiscal_year,i.report_metadata.nominal_fiscal_quarter)==(2025,4)
        for f in ('nominal_fiscal_year','nominal_fiscal_quarter'):
            assert ds[f].reason_code.value=='BODY_PRIMARY_WITH_DISAGREEMENT'
            assert any(x.field==f and x.code.value=='FILENAME_BODY_MISMATCH' and x.evidence_ids==ds[f].evidence_ids for x in i.issues)
    if case=='C25':
        assert i.report_metadata.nominal_fiscal_quarter is None and i.filename_nominal_quarter==4
        assert ds['nominal_fiscal_quarter'].state.value=='UNSUPPORTED'
        assert ds['nominal_fiscal_quarter'].reason_code.value=='UNSUPPORTED_TOKEN'


@pytest.mark.parametrize('unknown',[False,True],ids=['C21','C22'])
def test_cp04_m06_coverage_bank_grid(unknown):
    from test_statement_presentation import _bank_grid
    i=extract(_bank_grid(bad_grid=True,unknown=unknown))
    s=i.statements[0];parents=s.contexts[:2];children=s.contexts[2:]
    assert [(c.row_ordinal,c.cell_ordinal,c.period_kind.value,c.relation.value,c.end) for c in parents]==[(0,1,'INSTANT','CURRENT',END),(0,2,'INSTANT','PREVIOUS',_C04_PE)]
    assert len(children)==6
    for j,c in enumerate(children,1):
        assert (c.row_ordinal,c.cell_ordinal)==(1,j)
        if unknown and j==1:
            assert c.kind.value=='UNCLASSIFIED' and c.relation is None and c.start is c.end is None
            assert next(d for d in c.decisions if d.field=='kind').reason_code.value=='UNSUPPORTED_TOKEN'
        else:
            assert c.kind.value=='QUALIFIER' and c.qualifier.value==('TC','FC','Total')[(j-1)%3]
            assert c.parent_period_evidence_id is None
            d=next(d for d in c.decisions if d.field=='parent_period')
            assert (d.state.value,d.reason_code.value)==_C04_AMBIG
            assert d.evidence_ids==tuple(p.evidence_id for p in parents)+(c.evidence_id,)
            _cp04_assert_issue(i,'parent_period','AMBIGUOUS_ASSOCIATION',d.evidence_ids,0,next(o.span for o in i.observations if o.observation_id==c.evidence_id))
        assert c.start is c.end is None
    starts=[];ends=[parents[0].evidence_id]+([children[0].evidence_id] if unknown else [])
    for n in range(1,6):
        expected=[_C04_I,_C04_PREVI] if n==1 else [_C04_D,_C04_PREVD]
        if n==5:expected=[(e[0],e[1],'ROW_BLOCK',*e[3:]) for e in expected]
        _cp04_assert_cells(i,n,expected)
        ends.append(i.statements[n].contexts[0].evidence_id)
        if n>1:starts.append(i.statements[n].contexts[0].evidence_id)
    _cp04_assert_coverage(i,START,None if unknown else END,_C04_OK,_C04_AMBIG if unknown else _C04_OK,starts,ends)


def test_cp04_m06_C26_defensive_reversed_global_consensus():
    # A globally reversed pair cannot arise from a valid full duration: each
    # eligible duration is itself ordered. Exercise the defensive branch in
    # the actual resolver using deliberately inconsistent internal fragments,
    # not an admitted StatementContext or fabricated source proof.
    from types import SimpleNamespace
    i=extract(fixture());statements=[]
    for j,s in enumerate(i.statements):
        c=s.contexts[0]
        bad=SimpleNamespace(**{**c.__dict__,'start':END if j else None,'end':START})
        statements.append({'role_raw':s.role_raw,'contexts':(bad,)})
    a,b=_md._coverage(statements)
    ids=[s['contexts'][0].evidence_id for s in statements]
    assert a==(None,'CONFLICT','REVERSED_INTERVAL',tuple(ids[1:]))
    assert b==(None,'CONFLICT','REVERSED_INTERVAL',tuple(ids))
    with pytest.raises(_md.MetadataRecordError):replace(i.statements[1].contexts[0],start=END,end=START)
    assert i.report_metadata.fiscal_start is i.report_metadata.fiscal_end is None


def test_cp04_m06_C29_collision():
    i=extract(fixture());starts=[s.contexts[0].evidence_id for s in i.statements[1:]];ends=[s.contexts[0].evidence_id for s in i.statements]
    for j in range(4):
        expected=[_C04_I,_C04_PREVI] if j==0 else [_C04_D,_C04_PREVD]
        if j==3:expected=[(e[0],e[1],'ROW_BLOCK',*e[3:]) for e in expected]
        _cp04_assert_cells(i,j,expected)
    _cp04_assert_coverage(i,START,END,_C04_OK,_C04_OK,starts,ends)
    bad=replace(i);object.__setattr__(bad,'current_coverage_end',date(2025,11,30))
    assert bad.snapshot_key==i.snapshot_key and bad.physical_mapping==i.physical_mapping
    with pytest.raises(_md.MetadataCollisionError):_md.assert_metadata_compatible(i,bad)


def test_cp04_m06_C30_distinct_bytes_and_replay():
    from kapfinance.metadata import verify_source_metadata
    a=fixture().replace(b'Current Period 01.04.2025',b'Current Period\n01.04.2025')
    b=a.replace(b'\n',b'\r\n');results=[]
    for raw in (a,b):
        s=source(raw,'TEST_0042_2025_4.xls');e=enumerate_source(s).interpretation
        i=extract_metadata(s,e).interpretation;results.append(i)
        starts=[st.contexts[0].evidence_id for st in i.statements[1:]];ends=[st.contexts[0].evidence_id for st in i.statements]
        for j in range(4):
            expected=[_C04_I,_C04_PREVI] if j==0 else [_C04_D,_C04_PREVD]
            if j!=0:
                cell=expected[0];sep='\r\n' if raw is b else '\n'
                expected=[(cell[0].replace('Current Period ','Current Period'+sep),*cell[1:]),expected[1]]
            if j==3:expected=[(x[0],x[1],'ROW_BLOCK',*x[3:]) for x in expected]
            _cp04_assert_cells(i,j,expected)
        _cp04_assert_coverage(i,START,END,_C04_OK,_C04_OK,starts,ends)
        assert verify_source_metadata(s,e,i).interpretation==i
    assert results[0].snapshot_key!=results[1].snapshot_key
    assert results[0].physical_mapping!=results[1].physical_mapping
    assert results[0].report_metadata.report_ref!=results[1].report_metadata.report_ref


@pytest.mark.parametrize('literal,day,local,dr,lr',[
    ('29.02.2024',date(2024,2,29),None,'STRICT_DATE_PARSE','DATE_ONLY'),
    ('29.02.2025',None,None,'INVALID_CALENDAR','INVALID_CALENDAR'),
    ('29.02.1900 10:00:00',None,None,'INVALID_CALENDAR','INVALID_CALENDAR'),
    ('29.02.2000 23:59:59',date(2000,2,29),datetime(2000,2,29,23,59,59),'STRICT_DATE_PARSE','STRICT_DATE_PARSE'),
    ('01.01.0000',None,None,'INVALID_CALENDAR','INVALID_CALENDAR'),
    ('01.01.0001',date(1,1,1),None,'STRICT_DATE_PARSE','DATE_ONLY'),
    (' 06.02.2026 00:00:00 \n',date(2026,2,6),datetime(2026,2,6),'STRICT_DATE_PARSE','STRICT_DATE_PARSE'),
    ('06.02.2026 24:00:00',date(2026,2,6),None,'STRICT_DATE_PARSE','INVALID_CLOCK'),
    ('06.02.2026 23:60:00',date(2026,2,6),None,'STRICT_DATE_PARSE','INVALID_CLOCK'),
    ('06.02.2026 23:59:60',date(2026,2,6),None,'STRICT_DATE_PARSE','INVALID_CLOCK'),
    ('6.2.2026 1:2:3',None,None,'UNSUPPORTED_TOKEN','UNSUPPORTED_TOKEN'),
    ('06.02.2026 10:20:30+03:00',None,None,'UNSUPPORTED_TOKEN','UNSUPPORTED_TOKEN'),
],ids=['leap','nonleap','1900','2000','zero-year','year-one','raw-whitespace','hour','minute','second','width','zone-suffix'])
def test_cp04_m06_publication_exact(literal,day,local,dr,lr):
    i=extract(fixture(publication=literal));base=i.report_metadata
    assert base.publication_raw==literal and i.publication_date==day and base.publication_local==local
    ds={d.field:d for d in i.report_decisions}
    for f,r,value in [('publication_date',dr,day),('publication_local',lr,local)]:
        d=ds[f];assert d.reason_code.value==r
        assert d.state.value==('DERIVED' if value is not None else 'UNKNOWN' if r=='DATE_ONLY' else 'UNSUPPORTED')
        assert d.evidence_ids==tuple(o.observation_id for o in i.observations if o.evidence.field=='publication_raw')
    assert base.publication_utc is base.publication_timezone is base.publication_time_resolution is None
    assert base.fiscal_start is base.fiscal_end is None


@pytest.mark.parametrize('family,role,axis',[(Family.GENERAL,3,'context-header'),(Family.BANKS,5,'context-header'),(Family.INSURANCE,3,'context-header')],ids=['general-equity','bank-equity','insurance-equity'])
def test_cp04_m06_wrong_equity_axis(family,role,axis):
    i=extract(fixture(family,change={role:[(axis,duration())]}))
    ds={d.field:d for d in i.report_decisions}
    assert i.current_coverage_start is i.current_coverage_end is None
    assert i.statements[role].contexts[0].axis.value=='COLUMN_HEADER'
    assert all((ds[f].state.value,ds[f].reason_code.value)==_C04_LAYOUT for f in ('current_coverage_start','current_coverage_end'))


def test_cp04_m06_unsupported_token_vs_layout_and_tie():
    # Earliest physical invalid required start precedes later misplaced axis.
    i=extract(fixture(change={1:[duration('31.02.2025'),instant()],2:['Current Period unsupported']}))
    ds={d.field:d for d in i.report_decisions}
    assert ds['current_coverage_start'].reason_code.value=='INVALID_CALENDAR'
    assert ds['current_coverage_end'].reason_code.value=='UNSUPPORTED_LAYOUT'
    j=extract(fixture(change={1:['Current Period unsupported']}))
    assert next(d for d in j.report_decisions if d.field=='current_coverage_start').reason_code.value=='UNSUPPORTED_TOKEN'
    k=extract(fixture(change={1:['TC']}))
    assert next(d for d in k.report_decisions if d.field=='current_coverage_start').reason_code.value=='UNSUPPORTED_LAYOUT'


def test_cp04_m06_conflict_over_missing():
    i=extract(fixture(change={0:[],1:[duration(e=Y)]}))
    assert i.current_coverage_start==START and i.current_coverage_end is None
    d=next(d for d in i.report_decisions if d.field=='current_coverage_end')
    assert (d.state.value,d.reason_code.value)==_C04_CONFLICT


@pytest.mark.parametrize('family,role',[(Family.GENERAL,1),(Family.BANKS,2),(Family.BANKS,3),(Family.INSURANCE,1)],ids=['general-s','bank-income-s','bank-comprehensive-s','insurance-s'])
def test_cp04_m06_allowed_short_roles(family,role):
    i=extract(fixture(family,change={role:[duration(),duration('01.10.2025',short=True)]}))
    _cp04_assert_cells(i,role,[_C04_D,_C04_SHORT])
    assert (i.current_coverage_start,i.current_coverage_end)==(START,END)
    for name in ('current_coverage_start','current_coverage_end'):
        d=next(d for d in i.report_decisions if d.field==name)
        assert (d.state.value,d.reason_code.value)==_C04_OK
        assert all(c.evidence_id in d.evidence_ids for c in i.statements[role].contexts)


def test_cp04_m06_previous_invalid_calendar_retained():
    i=extract(fixture(change={1:[duration(),duration('31.02.2024','31.12.2024',previous=True)]}))
    expected=_cp04_period(duration('31.02.2024','31.12.2024',previous=True),None,_C04_PE,previous=True,invalid_start=True)
    _cp04_assert_cells(i,1,[_C04_D,expected])
    assert (i.current_coverage_start,i.current_coverage_end)==(START,END)
    previous=i.statements[1].contexts[1].evidence_id
    ds={d.field:d for d in i.report_decisions}
    assert previous in ds['comparative_contexts'].evidence_ids
    assert previous not in ds['current_coverage_start'].evidence_ids and previous not in ds['current_coverage_end'].evidence_ids


def test_cp04_m06_publication_independent_capture_time():
    from kapfinance.source import SourceDescriptor, ingest_bytes
    raw=fixture(publication='29.02.2024')
    descriptor=SourceDescriptor('synthetic','archive_member','TEST_0042_2025_4.xls','TEST_0042_2025_4.xls',0)
    first=ingest_bytes(raw,source=descriptor);now=datetime(2026,12,7,11,0,tzinfo=timezone.utc)
    second=ingest_bytes(raw,source=descriptor,retrieved_at=now)
    e=enumerate_source(first).interpretation
    a,b=[extract_metadata(x,e) for x in (first,second)]
    assert a.capture.location.retrieved_at is None and b.capture.location.retrieved_at==now
    assert a.interpretation.to_json()==b.interpretation.to_json()
    assert b.interpretation.publication_date==date(2024,2,29)
    assert b.interpretation.report_metadata.publication_local is b.interpretation.report_metadata.publication_utc is None


def test_cp04_m06_financial_uncertainty_and_scoped_consensus():
    from kapfinance.models import Scope
    raw=fixture(header={0:('USD','Unknown'),1:('1.000 TL','Unconsolidated'),2:('1.000.000 TL','Consolidated')})
    raw=raw.replace(b'>Example</span>',b'>Inflation Restated Effect of Corrections</span>',1)
    i=extract(raw);base=i.report_metadata
    assert [(s.currency,s.monetary_scale,s.scope) for s in i.statements]==[(None,None,Scope.UNKNOWN),('TRY',1000,Scope.UNCONSOLIDATED),('TRY',1000000,Scope.CONSOLIDATED),('TRY',1,Scope.CONSOLIDATED)]
    assert base.scope is Scope.UNKNOWN and base.raw_scope is None
    assert not hasattr(base,'currency') and not hasattr(base,'monetary_scale')
    assert base.verified_kap_id is base.verified_issuer_id is base.verified_correction_of is None
    assert base.candidate_filename_disclosure_id=='0042'
    ds={d.field:d for d in i.report_decisions}
    assert ds['candidate_filename_disclosure_id'].state.value=='UNVERIFIED'
    assert ds['ias29_application'].state.value==ds['restatement_status'].state.value=='UNKNOWN'
    assert ds['amendment_indicator'].state.value=='UNKNOWN'
