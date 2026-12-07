"""Strict record and replay contracts; no private sources embedded."""
from dataclasses import replace
import json
import pytest
from kapfinance.enumeration import enumerate_source
from kapfinance.metadata import (MetadataInterpretation,MetadataRun,MetadataConfig,SourceSpan,MetadataRecordError,MetadataSourceVerificationError,MetadataCollisionError,StatementMappingConflictError,extract_metadata,verify_source_metadata,assert_metadata_compatible,assert_statement_mapping_compatible)
from test_metadata_resolution import fixture,extract
from test_report_enumeration import source

@pytest.mark.parametrize('value', [True,0,-1,1025])
def test_config_bounds(value):
    with pytest.raises(ValueError):MetadataConfig(max_observations=value)

@pytest.mark.parametrize('raw',['{"type":"SourceSpan","type":"SourceSpan"}','['*65+']'*65,'{"type":"SourceSpan","version":true,"data":{}}','{"type":"SourceSpan","version":1,"data":{"start_byte":NaN}}'],ids=['duplicate','depth','bool-version','nonfinite'])
def test_reject_bad_wire(raw):
    with pytest.raises(MetadataRecordError):SourceSpan.from_json(raw)


def test_roundtrip_replay_and_rename():
    raw=fixture();s=source(raw,'A_0042_2025_4.xls');e=enumerate_source(s).interpretation;r=extract_metadata(s,e);i=r.interpretation
    assert MetadataInterpretation.from_json(i.to_json())==i
    assert MetadataRun.from_json(r.to_json())==r
    other=source(raw,'A_0042_2025_4.xls');assert other.capture.capture_id!=s.capture.capture_id
    assert verify_source_metadata(other,e,i).interpretation==i
    renamed=source(raw,'A_0043_2025_4.xls');new=extract_metadata(renamed,e,established_metadata=i).interpretation
    assert new.snapshot_key!=i.snapshot_key and new.physical_mapping==i.physical_mapping
    with pytest.raises(MetadataSourceVerificationError):verify_source_metadata(renamed,e,i)


def test_wrong_source_and_fabricated_upstream():
    s=source(fixture());e=enumerate_source(s).interpretation
    with pytest.raises(MetadataSourceVerificationError):extract_metadata(source(fixture(year='2026')),e)
    fake=replace(e);object.__setattr__(fake,'interpretation_fingerprint','0'*64)
    with pytest.raises(MetadataSourceVerificationError):extract_metadata(s,fake)


def test_same_key_collision_equal_mapping():
    i=extract(fixture());fake=replace(i);object.__setattr__(fake,'current_coverage_end',None)
    assert fake.physical_mapping==i.physical_mapping and fake.snapshot_key==i.snapshot_key
    with pytest.raises(MetadataCollisionError):assert_metadata_compatible(i,fake)


def test_changed_statement_mapping():
    i=extract(fixture());fake=replace(i);s=replace(i.statements[0]);object.__setattr__(s,'header_span',SourceSpan(s.header_span.start_byte,s.header_span.end_byte_exclusive,'a'*64));object.__setattr__(fake,'statements',(s,*i.statements[1:]))
    with pytest.raises(StatementMappingConflictError):assert_statement_mapping_compatible(i,fake)


def test_actual_parser_profile_required():
    s = source(fixture())
    e = enumerate_source(s).interpretation
    altered = replace(e.parser_profile, libxml_runtime=(0, 0, 0))
    fake = replace(e, parser_profile=altered)
    with pytest.raises(MetadataSourceVerificationError):
        extract_metadata(s, fake)


def test_upstream_fingerprint_collision_different_filename():
    raw = fixture()
    s = source(raw, 'A_0042_2025_4.xls')
    e = enumerate_source(s).interpretation
    i = extract_metadata(s, e).interpretation
    fake = replace(i)
    object.__setattr__(fake, 'enumeration_fingerprint', 'a' * 64)
    renamed = source(raw, 'A_0043_2025_4.xls')
    with pytest.raises(MetadataCollisionError):
        extract_metadata(renamed, e, established_metadata=fake)


def test_c30_lf_crlf_identity():
    from test_metadata_resolution import START, END
    a = fixture().replace(b'Current Period 01.04.2025', b'Current Period\n01.04.2025')
    b = a.replace(b'\n', b'\r\n')
    first, second = extract(a), extract(b)
    assert (first.current_coverage_start, first.current_coverage_end) == (START, END)
    assert (second.current_coverage_start, second.current_coverage_end) == (START, END)
    assert first.report_metadata.report_ref != second.report_metadata.report_ref
    assert first.physical_mapping != second.physical_mapping
