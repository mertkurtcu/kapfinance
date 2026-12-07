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

@pytest.mark.parametrize('family',list(Family),ids=['general','banks','insurance'])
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
