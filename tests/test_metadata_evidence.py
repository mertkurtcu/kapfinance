"""Exact literal, provenance and explicit resource failure tests."""
from dataclasses import replace
from hashlib import sha256
import pytest
from kapfinance.enumeration import enumerate_source
from kapfinance.metadata import extract_metadata, MetadataConfig, ExtractionStatus
from test_metadata_resolution import fixture,extract
from test_report_enumeration import source


def test_literal_crlf_entity_and_multibyte_span():
    raw=fixture().replace('Örnek &amp; Co.'.encode(), 'Örnek\r\n&#13;&#10; &amp; Co.'.encode())
    i=extract(raw);o=next(o for o in i.observations if o.evidence.field=='raw_issuer_name')
    assert o.evidence.original_literal=='Örnek\r\n\r\n & Co.'
    assert sha256(raw[o.span.start_byte:o.span.end_byte_exclusive]).hexdigest()==o.span.span_sha256


def test_context_br_parse_view():
    i=extract(fixture().replace(b'Current Period 01.04.2025',b'Current Period<br>01.04.2025'))
    assert i.current_coverage_start.isoformat()=='2025-04-01'
    assert any('Current Period01.04.2025' in c.raw_literal for s in i.statements for c in s.contexts)

@pytest.mark.parametrize('name,policy,known',[('TEST_00042_2025_4.xls','original-name-v1',True),('path/TEST_00042_2025_4.xls','original-name-v1',False),('TEST_00042_2025_4.xls','unavailable-v1',False),('temporary.bin','original-name-v1',False)],ids=['leading-zero','path','unavailable','bad-suffix'])
def test_original_name_policy(name,policy,known):
    i=extract(fixture(),name,config=MetadataConfig(filename_policy=policy));assert i.report_metadata.candidate_filename_disclosure_id==('00042' if known else None)
    assert i.report_metadata.verified_kap_id is None

@pytest.mark.parametrize('setting', ['max_observations','max_contexts','max_literal_utf8_bytes','max_issues','max_canonical_bytes'])
def test_budget_failure(setting):
    s=source(fixture());e=enumerate_source(s).interpretation;r=extract_metadata(s,e,config=replace(MetadataConfig(),**{setting:1}))
    assert r.status is ExtractionStatus.RESOURCE_LIMIT and r.interpretation is None and len(r.attempt_issues)==1
