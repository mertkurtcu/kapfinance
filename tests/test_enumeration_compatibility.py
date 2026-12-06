"""Strict record, replay and mapping-guard regression cases."""
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from kapfinance.enumeration import (BoundaryEvidence, BoundaryScheme, EnumerationConfig,
                                    EnumerationInterpretation, EnumerationInterpretationCollisionError,
                                    EnumerationIssue, EnumerationMappingConflictError, EnumerationRun,
                                    EnumerationSourceVerificationError, EvidenceKind, IssueCode,
                                    ParserProfile, ReportBoundary, Severity, Stage, Status,
                                    assert_enumeration_compatible, assert_physical_mapping_compatible,
                                    enumerate_source, verify_source_interpretation)
from kapfinance.formats import EnumerationRecordError, _canonical, _sha
from test_report_enumeration import markup, source


@pytest.fixture
def good():
    return enumerate_source(source(markup())).interpretation


@pytest.mark.parametrize("field", ["max_source_bytes", "max_elements", "max_depth", "max_outer_tables",
                                    "max_evidence", "max_token_bytes", "max_lexical_tokens"])
@pytest.mark.parametrize("kind", ["zero", "negative", "bool", "float", "none", "over-upper"])
def test_config_rejects_invalid_budget(field, kind):
    config = EnumerationConfig()
    values = {"zero": 0, "negative": -1, "bool": True, "float": 1.0,
              "none": None, "over-upper": getattr(config, field)+1}
    with pytest.raises(EnumerationRecordError):
        replace(config, **{field: values[kind]})


@pytest.mark.parametrize("field", ["adapter_id", "detector_version", "parser_policy"])
def test_config_policy_not_switchable(field):
    with pytest.raises(EnumerationRecordError):
        replace(EnumerationConfig(), **{field: "unknown"})


def test_exact_domains_and_nested_roundtrips(good):
    envelope = json.loads(good.to_json())
    data = envelope["data"]
    assert good.config_hash == _sha(_canonical(data["config"]))
    assert good.parser_profile_hash == _sha(_canonical(data["parser_profile"]))
    fingerprint = data.pop("interpretation_fingerprint")
    assert fingerprint == _sha(_canonical({"type":"EnumerationInterpretationPayload", "version":1, "data":data}))
    assert EnumerationInterpretation.from_json(good.to_json()) == good
    assert EnumerationInterpretation.from_json(json.dumps(json.loads(good.to_json()), indent=2)).to_json() == good.to_json()
    for record in (good.config, good.parser_profile, good.format, *good.boundaries, *good.evidence):
        assert type(record).from_json(record.to_json()) == record
    failed = enumerate_source(source(b"invalid"))
    assert EnumerationRun.from_json(failed.to_json()) == failed
    assert EnumerationIssue.from_json(failed.interpretation.diagnostics[0].to_json()) == failed.interpretation.diagnostics[0]
    with pytest.raises(FrozenInstanceError):
        good.status = Status.EMPTY


@pytest.mark.parametrize("field,value", [
    ("document_sha256", "0"*64), ("size_bytes", True), ("size_bytes", 1.0),
    ("config_hash", "0"*64), ("parser_profile_hash", "0"*64),
    ("interpretation_fingerprint", "0"*64), ("status", "UNKNOWN"),
    ("family", None), ("evidence", []), ("diagnostics", [None]), ("boundaries", []),
], ids=["document", "bool-size", "float-size", "config-hash", "profile-hash", "fingerprint", "status", "family", "evidence", "diagnostics", "boundaries"])
def test_tampered_interpretation_json(good, field, value):
    payload = json.loads(good.to_json())
    payload['data'][field] = value
    with pytest.raises(EnumerationRecordError):
        EnumerationInterpretation.from_json(json.dumps(payload))


@pytest.mark.parametrize("mutator", [
    lambda x: x['data']['config'].update(version=2),
    lambda x: x['data']['parser_profile']['data'].update(python_version=[True, 1, 2]),
    lambda x: x['data']['format']['data'].update(extra=True),
    lambda x: x['data']['boundaries'][0]['data'].update(scheme='UNAPPROVED'),
    lambda x: x['data']['evidence'][0]['data'].update(start_byte=-1),
    lambda x: x['data']['evidence'][0]['data'].update(end_byte_exclusive=999999),
    lambda x: x['data']['evidence'][0]['data'].update(source_line=0),
], ids=["nested-version", "bool-profile", "unknown-field", "scheme", "negative-span", "outside-span", "line"])
def test_invalid_nested_fields(good, mutator):
    data = json.loads(good.to_json())
    mutator(data)
    with pytest.raises(EnumerationRecordError):
        EnumerationInterpretation.from_json(json.dumps(data))


def test_duplicate_nested_key_and_nonfinite(good):
    raw = good.to_json()
    for mutated in (raw.replace('"max_depth":64', '"max_depth":64,"max_depth":64'),
                    raw.replace('"max_depth":64', '"max_depth":Infinity'),
                    raw.replace('"max_depth":64', '"max_depth":NaN')):
        assert mutated != raw
        with pytest.raises(EnumerationRecordError):
            EnumerationInterpretation.from_json(mutated)


def test_incomplete_caller_evidence_rejected(good):
    with pytest.raises(EnumerationRecordError):
        replace(good, evidence=())
    with pytest.raises(EnumerationRecordError):
        replace(good, boundaries=())
    with pytest.raises(EnumerationRecordError):
        replace(good, evidence=list(good.evidence))
    with pytest.raises(EnumerationRecordError):
        replace(good, evidence=tuple(reversed(good.evidence)))
    with pytest.raises(EnumerationRecordError):
        replace(good, evidence=good.evidence + (good.evidence[-1],))
    with pytest.raises(EnumerationRecordError):
        replace(good, status=Status.AMBIGUOUS)


def test_coordinate_relationships(good):
    with pytest.raises(EnumerationRecordError):
        BoundaryEvidence(EvidenceKind.ISSUER_ANCHOR, 0, None, None, None, None)
    with pytest.raises(EnumerationRecordError):
        ReportBoundary(BoundaryScheme.WHOLE_DOCUMENT_V1, 1, good.size_bytes, good.document_sha256)
    with pytest.raises(EnumerationRecordError):
        replace(good, boundaries=(replace(good.boundaries[0], end_byte_exclusive=good.size_bytes-1),))
    with pytest.raises(EnumerationRecordError):
        replace(good, boundaries=good.boundaries * 2)
    with pytest.raises(EnumerationRecordError):
        replace(good, evidence=tuple(replace(x, end_byte_exclusive=good.size_bytes+1)
                                     if x.kind is EvidenceKind.REPORT_TITLE else x for x in good.evidence))


def fabricated(good):
    return replace(good, evidence=tuple(replace(e, dom_path='/fabricated')
                                        if e.kind is EvidenceKind.REPORT_TITLE else e for e in good.evidence))


def test_structural_validity_not_source_verification(good):
    # Self-consistent hash, correct envelope shape, forged source evidence.
    wrong = fabricated(good)
    decoded = EnumerationInterpretation.from_json(wrong.to_json())
    assert decoded == wrong and decoded.boundaries == good.boundaries
    with pytest.raises(EnumerationSourceVerificationError) as caught:
        verify_source_interpretation(source(markup()), decoded)
    assert caught.value.incoming == decoded
    # Also catch a plausible yet incorrect, in-range original byte offset.
    moved = replace(good, evidence=tuple(replace(e, start_byte=e.start_byte+1)
                                        if e.kind is EvidenceKind.REPORT_TITLE else e for e in good.evidence))
    with pytest.raises(EnumerationSourceVerificationError):
        verify_source_interpretation(source(markup()), moved)
    verified = verify_source_interpretation(source(markup()), good)
    assert verified.interpretation == good


def test_forged_complete_on_nonreport_bytes(good):
    bad = b'x' * good.size_bytes
    sha = hashlib.sha256(bad).hexdigest()
    fake = replace(good, document_sha256=sha, format=replace(good.format, document_sha256=sha),
                   boundaries=(replace(good.boundaries[0], span_sha256=sha),))
    assert EnumerationInterpretation.from_json(fake.to_json()) == fake
    with pytest.raises(EnumerationSourceVerificationError):
        verify_source_interpretation(source(bad), fake)


def test_same_key_collision_despite_equal_map(good):
    wrong = fabricated(good)
    assert_physical_mapping_compatible(good, wrong)  # pure map comparison, not validation
    with pytest.raises(EnumerationInterpretationCollisionError) as caught:
        assert_enumeration_compatible(good, wrong)
    assert caught.value.incoming == wrong
    # Force a digest collision in memory: complete payload comparison still fails.
    object.__setattr__(wrong, 'interpretation_fingerprint', good.interpretation_fingerprint)
    with pytest.raises(EnumerationInterpretationCollisionError):
        assert_enumeration_compatible(good, wrong)
    with pytest.raises(EnumerationInterpretationCollisionError) as caught:
        enumerate_source(source(markup()), established=wrong)
    assert caught.value.incoming == good


def test_cross_profile_and_version_guard(good):
    profile = replace(good.parser_profile, python_version=(9, 0, 0))
    other = replace(good, parser_profile=profile, enumerator_version='enumeration-v2')
    assert other.interpretation_key != good.interpretation_key
    assert_physical_mapping_compatible(good, other)
    with pytest.raises(EnumerationRecordError):
        assert_enumeration_compatible(good, other)
    with pytest.raises(EnumerationSourceVerificationError):
        verify_source_interpretation(source(markup()), other)
    assert enumerate_source(source(markup()), established=other).interpretation == good


def test_promotion_fails_over_established_complete_map(good):
    failed_config = replace(good.config, max_source_bytes=1)
    failed = enumerate_source(source(markup()), config=failed_config).interpretation
    assert failed.status is Status.RESOURCE_LIMIT
    with pytest.raises(EnumerationMappingConflictError) as caught:
        enumerate_source(source(markup()), config=failed_config, established=good)
    assert caught.value.incoming == failed
    assert good.status is Status.COMPLETE
    assert enumerate_source(source(markup()), established=failed).interpretation == good
    with pytest.raises(EnumerationMappingConflictError):
        assert_physical_mapping_compatible(failed, good)
    with pytest.raises(EnumerationMappingConflictError):
        enumerate_source(source(markup(cell='changed')), established=good)


def test_same_digest_wrong_size_rejected(good):
    changed = replace(good, size_bytes=good.size_bytes+1,
                      format=replace(good.format, size_bytes=good.size_bytes+1),
                      status=Status.RESOURCE_LIMIT, family=None, boundaries=(), evidence=(),
                      diagnostics=(EnumerationIssue(IssueCode.RESOURCE_LIMIT_EXCEEDED, Stage.FORMAT,
                                                    Severity.ERROR, None,None,None,'SOURCE_BYTES'),))
    with pytest.raises(EnumerationMappingConflictError):
        enumerate_source(source(markup()), established=changed)


def test_distinct_import_replay_and_unchanged_media_type(good):
    raw = markup()
    a, b = source(raw, 'source.xls'), source(raw, 'source.bin')
    first, second = enumerate_source(a), enumerate_source(b, established=good)
    assert first.capture.capture_id != second.capture.capture_id
    assert first.capture.location != second.capture.location
    assert first.interpretation.to_json() == second.interpretation.to_json()
    assert first.interpretation.proposed_report_refs == second.interpretation.proposed_report_refs
    assert EnumerationRun.from_json(first.to_json()) == first
    assert a.document.detected_media_type is b.document.detected_media_type is None
    assert a.raw_bytes == b.raw_bytes == raw
    assert enumerate_source(source(markup(cell='changed'), 'source.xls')).interpretation.proposed_report_refs != good.proposed_report_refs


def test_revalidate_tampered_ingested_source():
    src = source(markup())
    object.__setattr__(src, 'raw_bytes', b'other')
    with pytest.raises(ValueError):
        enumerate_source(src)


def test_separate_process_canonical_equality(tmp_path, good):
    # Invoke the actual source or installed package in a fresh process;
    # source path is the actual imported package parent, not a hardcoded checkout.
    import kapfinance
    import os
    target = tmp_path / 'synthetic.bin'
    target.write_bytes(markup())
    code = ('from pathlib import Path; from kapfinance.source import ingest_bytes,SourceDescriptor; '
            'from kapfinance.enumeration import enumerate_source; import sys; '
            'b=Path(sys.argv[1]).read_bytes(); s=ingest_bytes(b,source=SourceDescriptor("s","local","a","a")); '
            'print(enumerate_source(s).interpretation.to_json())')
    env = dict(os.environ, PYTHONPATH=str(Path(kapfinance.__file__).resolve().parent.parent))
    results = [subprocess.check_output([sys.executable, '-c', code, str(target)], cwd=tmp_path,
                                       env=dict(env, PYTHONHASHSEED=seed)).strip() for seed in ('1','2')]
    assert results[0] == results[1] == good.to_json().encode('ascii')


def test_native_logs_bounded_and_not_canonical(good):
    from kapfinance.enumeration import _native_log
    class Parser:
        error_log = ['x'*1000]*100
    logs, truncated = _native_log(Parser())
    assert len(logs) == 32 and max(map(len,logs)) == 512 and truncated
    run = enumerate_source(source(markup()))
    changed = replace(run, native_diagnostics=logs, native_log_truncated=True)
    assert changed.interpretation.interpretation_fingerprint == good.interpretation_fingerprint
    assert EnumerationRun.from_json(changed.to_json()) == changed
    with pytest.raises(EnumerationRecordError):
        replace(run, native_diagnostics=('x'*513,))


def test_stable_issue_codes_despite_native_wording(monkeypatch):
    from kapfinance import _html_boundary as lexical
    from lxml import etree
    original = etree.fromstring
    def fail(raw, parser):
        raise etree.XMLSyntaxError('native string 1', 1, 1, 1)
    monkeypatch.setattr(etree, 'fromstring', fail)
    a = enumerate_source(source(markup())).interpretation
    def fail2(raw, parser):
        raise etree.XMLSyntaxError('native string 2', 1, 1, 1)
    monkeypatch.setattr(etree, 'fromstring', fail2)
    b = enumerate_source(source(markup())).interpretation
    assert a.status is Status.MALFORMED and a.diagnostics[0].code is IssueCode.PARSER_DIAGNOSTIC
    assert a == b
    monkeypatch.setattr(etree, 'fromstring', original)


def test_newline_correction_has_distinct_enumerator_version(good):
    assert good.enumerator_version == 'enumeration-v2'
    former = replace(good, enumerator_version='enumeration-v1')
    assert former.interpretation_key != good.interpretation_key
    assert former.interpretation_fingerprint != good.interpretation_fingerprint
    assert_physical_mapping_compatible(former, good)
    with pytest.raises(EnumerationSourceVerificationError):
        verify_source_interpretation(source(markup()), former)
    assert verify_source_interpretation(source(markup()), good, established=former).interpretation == good
