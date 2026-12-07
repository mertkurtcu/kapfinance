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


# CP01: exercise constructors directly with well-typed semantic contradictions.
# These cases deliberately do not use object.__setattr__ to bypass construction.
from datetime import date, datetime
from kapfinance import metadata as md
from kapfinance.models import Scope, SourceReportRef, EvidenceKind


@pytest.fixture(scope='module')
def cp01_interpretation():
    return extract(fixture())


def _change_decision(decisions, field_name, **changes):
    return tuple(replace(d, **changes) if d.field == field_name else d for d in decisions)


def _decision_for(decisions, field_name):
    return next(d for d in decisions if d.field == field_name)


def _rebase(interpretation, **changes):
    """Recompute the accepted report fingerprint and bind all children to it."""
    base = replace(interpretation.report_metadata, **changes)
    children = tuple(replace(s, report_snapshot_key=base.snapshot_key,
                             report_snapshot_fingerprint=base.interpretation_fingerprint)
                     for s in interpretation.statements)
    return replace(interpretation, report_metadata=base, statements=children)


# Explicit field inventory from E3, independent of the implementation map.
_CP01_REPORT = '''original_name filename_report_group candidate_filename_disclosure_id
filename_nominal_year filename_nominal_quarter verified_kap_id verified_issuer_id raw_issuer_name
report_title_raw disclosure_type_raw publication_raw report_type_candidate nominal_fiscal_year
nominal_fiscal_quarter fiscal_start fiscal_end publication_date publication_local publication_timezone
publication_timezone_provenance publication_time_resolution publication_utc scope raw_scope language
mixed_language_content office_businessgroup office_businessgroupid source_encoding office_generator
current_coverage_start current_coverage_end comparative_contexts verified_correction_of amendment_indicator
ias29_application restatement_status accounting_caption_cues report_currency report_monetary_scale'''.split()
_CP01_STATEMENT = '''role_raw presentation_raw currency monetary_scale raw_scope scope language
mixed_language_content first_abstract_caption_raw contexts accounting_caption_cues functional_currency per_cell_currency'''.split()
_CP01_CONTEXT = 'kind relation period_kind duration_label start end qualifier parent_period'.split()
_CP01_FIELDS = sorted(set(_CP01_REPORT + _CP01_STATEMENT + _CP01_CONTEXT))


def test_cp01_fixed_field_inventories(cp01_interpretation):
    i = cp01_interpretation
    assert [d.field for d in i.report_decisions] == sorted(_CP01_REPORT)
    for s in i.statements:
        assert [d.field for d in s.decisions] == sorted(_CP01_STATEMENT)
        for c in s.contexts:
            assert [d.field for d in c.decisions] == sorted(_CP01_CONTEXT)


@pytest.mark.parametrize('field_name', _CP01_FIELDS, ids=_CP01_FIELDS)
def test_cp01_reject_field_specific_wrong_reason(field_name):
    # Each pair is valid for some other field, not the field under test.
    if field_name in ('verified_kap_id', 'verified_issuer_id'):
        state, reason = md.FieldState.DERIVED, md.ReasonCode.STRICT_DATE_PARSE
    else:
        state, reason = md.FieldState.UNVERIFIED, md.ReasonCode.NO_AUTHORITY
    with pytest.raises(md.MetadataRecordError, match='Field-specific'):
        md.FieldDecision(field_name, state, ('a' * 64,), reason)


@pytest.mark.parametrize('owner,field_name', [('report', f) for f in _CP01_REPORT]
                         + [('statement', f) for f in _CP01_STATEMENT]
                         + [('context', f) for f in _CP01_CONTEXT],
                         ids=[f'report-{f}' for f in _CP01_REPORT]
                         + [f'statement-{f}' for f in _CP01_STATEMENT]
                         + [f'context-{f}' for f in _CP01_CONTEXT])
def test_cp01_every_required_field_cardinality(cp01_interpretation, owner, field_name):
    i = cp01_interpretation
    record, attr = {'report': (i, 'report_decisions'), 'statement': (i.statements[0], 'decisions'),
                    'context': (i.statements[0].contexts[0], 'decisions')}[owner]
    decisions = getattr(record, attr)
    omitted = tuple(d for d in decisions if d.field != field_name)
    with pytest.raises(md.MetadataRecordError, match='Missing, duplicated or unordered'):
        replace(record, **{attr: omitted})


@pytest.mark.parametrize('owner', ['report', 'statement', 'context'], ids=['report','statement','context'])
def test_cp01_duplicate_and_unordered_decisions(cp01_interpretation, owner):
    i = cp01_interpretation
    r, attr = {'report': (i, 'report_decisions'), 'statement': (i.statements[0], 'decisions'),
               'context': (i.statements[0].contexts[0], 'decisions')}[owner]
    d = getattr(r, attr)
    for invalid in ((d[0],) + d, tuple(reversed(d))):
        with pytest.raises(md.MetadataRecordError, match='Missing, duplicated or unordered'):
            replace(r, **{attr: invalid})


@pytest.mark.parametrize('field_name,state,reason,ids', [
    ('original_name', md.FieldState.OBSERVED, md.ReasonCode.DIRECT_LITERAL, ()),
    ('original_name', md.FieldState.UNKNOWN, md.ReasonCode.NAME_UNAVAILABLE, ('a'*64,)),
    ('candidate_filename_disclosure_id', md.FieldState.UNVERIFIED, md.ReasonCode.FILENAME_CANDIDATE, ('a'*64,)),
    ('filename_nominal_year', md.FieldState.UNSUPPORTED, md.ReasonCode.UNSUPPORTED_NAME, ()),
    ('role_raw', md.FieldState.DERIVED, md.ReasonCode.EXPLICIT_LABEL, ('a'*64,'b'*64)),
    ('mixed_language_content', md.FieldState.UNKNOWN, md.ReasonCode.NO_MIXED_CUE, ('a'*64,)),
    ('comparative_contexts', md.FieldState.UNKNOWN, md.ReasonCode.NOT_APPLICABLE, ('a'*64,)),
    ('accounting_caption_cues', md.FieldState.UNKNOWN, md.ReasonCode.NOT_APPLICABLE, ('a'*64,)),
    ('publication_date', md.FieldState.DERIVED, md.ReasonCode.STRICT_DATE_PARSE, ()),
    ('nominal_fiscal_year', md.FieldState.CONFLICT, md.ReasonCode.CONTRADICTORY, ()),
    ('publication_raw', md.FieldState.OBSERVED, md.ReasonCode.DIRECT_LITERAL, ('a'*64,'a'*64)),
], ids=['missing-name','unavailable-has-name','missing-filename-token','unsupported-no-name',
        'extra-role','no-mixed-has-cue','no-comparative-has-cue','no-accounting-has-cue',
        'derived-no-evidence','conflict-no-evidence','duplicate-link'])
def test_cp01_field_support_cardinality(field_name, state, reason, ids):
    with pytest.raises(md.MetadataRecordError):
        md.FieldDecision(field_name, state, ids, reason)


def test_cp01_shared_field_names_use_owner_matrix(cp01_interpretation):
    i = cp01_interpretation
    # Both decisions are legitimate for the other owner only.
    s = i.statements[0]
    with pytest.raises(md.MetadataRecordError, match='owner-specific'):
        replace(s, decisions=_change_decision(s.decisions, 'scope', reason_code=md.ReasonCode.COMPLETE_CONSENSUS))
    with pytest.raises(md.MetadataRecordError, match='owner-specific'):
        replace(i, report_decisions=_change_decision(i.report_decisions, 'scope', reason_code=md.ReasonCode.EXACT_TOKEN_MAP))


@pytest.mark.parametrize('changes', [
    {'nominal_fiscal_year': 2026}, {'nominal_fiscal_quarter': 3},
    {'filename_report_group': 'OTHER'}, {'candidate_filename_disclosure_id': '42'},
    {'raw_issuer_name': 'Other issuer'}, {'disclosure_type_raw': 'NOT-FR'},
    {'publication_raw': '06.02.2026 00:00:00'}, {'publication_local': datetime(2026,2,6,0,0)},
    {'scope': Scope.UNCONSOLIDATED}, {'raw_scope': 'Unconsolidated'}, {'language': None},
    {'fiscal_start': date(2025,1,1)}, {'fiscal_end': date(2025,12,31)},
    {'verified_correction_of': SourceReportRef('a'*64,0)},
], ids=['body-year','body-quarter','filename-group','leading-zero-id','issuer','disclosure',
        'publication-literal','publication-clock','report-scope','report-raw-scope','report-language',
        'fiscal-start','fiscal-end','correction-authority'])
def test_cp01_report_values_rejected_even_with_rebound_children(cp01_interpretation, changes):
    with pytest.raises(md.MetadataRecordError):
        _rebase(cp01_interpretation, **changes)


@pytest.mark.parametrize('changes', [
    {'report_title_raw': 'Different title'}, {'report_type_candidate': None},
    {'filename_nominal_year': 2026}, {'filename_nominal_quarter': 2},
    {'publication_date': date(2026,2,5)}, {'current_coverage_start': date(2025,1,1)},
    {'current_coverage_end': date(2025,11,30)}, {'mixed_language_content': True},
    {'filename_nominal_year': True}, {'current_coverage_start': datetime(2025,4,1)},
], ids=['title','type-null','filename-year','filename-quarter','publication-day','coverage-start',
        'coverage-end','mixed-without-cue','bool-year','datetime-date'])
def test_cp01_aggregate_typed_values(cp01_interpretation, changes):
    with pytest.raises(md.MetadataRecordError):
        replace(cp01_interpretation, **changes)


@pytest.mark.parametrize('field_name', ['raw_issuer_name','report_title_raw','publication_raw',
    'disclosure_type_raw','publication_date','publication_local','nominal_fiscal_year',
    'nominal_fiscal_quarter','scope','raw_scope','language','verified_kap_id','verified_issuer_id',
    'verified_correction_of','amendment_indicator','report_currency','report_monetary_scale',
    'publication_timezone','publication_timezone_provenance','publication_time_resolution','publication_utc',
    'fiscal_start','fiscal_end','current_coverage_start','current_coverage_end','comparative_contexts'],
    ids=str)
def test_cp01_report_decision_evidence_not_interchangeable(cp01_interpretation, field_name):
    i = cp01_interpretation
    d = _decision_for(i.report_decisions, field_name)
    # Well-formed, existing observation, but unrelated to this field.
    other = next(o.observation_id for o in i.observations if o.evidence.field == 'source_encoding'
                 and o.observation_id not in d.evidence_ids)
    with pytest.raises(md.MetadataRecordError, match=field_name):
        replace(i, report_decisions=_change_decision(i.report_decisions, field_name, evidence_ids=(other,)))


def test_cp01_correction_and_amendment_evidence_distinct(cp01_interpretation):
    i = cp01_interpretation
    fr = next(o.observation_id for o in i.observations if o.evidence.field == 'disclosure_type_raw')
    assert _decision_for(i.report_decisions, 'verified_correction_of').evidence_ids == ()
    assert _decision_for(i.report_decisions, 'amendment_indicator').evidence_ids == (fr,)
    assert i.report_metadata.verified_correction_of is None
    with pytest.raises(md.MetadataRecordError, match='verified_correction_of'):
        replace(i, report_decisions=_change_decision(i.report_decisions,'verified_correction_of',evidence_ids=(fr,)))


def test_cp01_summary_claims_need_positive_cues(cp01_interpretation):
    i = cp01_interpretation
    anchor = i.observations[0].observation_id
    with pytest.raises(md.MetadataRecordError, match='accounting_caption_cues'):
        replace(i, report_decisions=_change_decision(i.report_decisions, 'accounting_caption_cues',
                state=md.FieldState.OBSERVED,reason_code=md.ReasonCode.POSITIVE_CUE,evidence_ids=(anchor,)))
    with pytest.raises(md.MetadataRecordError, match='ias29_application'):
        replace(i, report_decisions=_change_decision(i.report_decisions, 'ias29_application',
                reason_code=md.ReasonCode.CAPTION_ONLY,evidence_ids=(anchor,)))


def test_cp01_run_capture_name_consistency():
    raw = fixture()
    s = source(raw,'TEST_0042_2025_4.xls')
    e = enumerate_source(s).interpretation
    r = extract_metadata(s,e)
    renamed = source(raw,'TEST_0043_2025_4.xls')
    with pytest.raises(md.MetadataRecordError, match='Capture original-name'):
        replace(r,capture=renamed.capture)
    assert replace(r,capture=source(raw,'TEST_0042_2025_4.xls').capture).interpretation == r.interpretation
    with pytest.raises(md.MetadataRecordError):
        replace(r, status=md.ExtractionStatus.RESOURCE_LIMIT)


@pytest.mark.parametrize('changes', [{'start_byte': True},{'end_byte_exclusive': 1.0},
                                     {'start_byte': 4},{'span_sha256': 'A'*64}],
                         ids=['bool-offset','float-offset','reverse','bad-digest'])
def test_cp01_span_scalar_types(changes):
    with pytest.raises(md.MetadataRecordError):
        replace(md.SourceSpan(0,3,'a'*64), **changes)


def test_cp01_observation_scope_and_scalar_contract(cp01_interpretation):
    o = next(o for o in cp01_interpretation.observations if o.evidence.field == 'raw_issuer_name')
    for changes in ({'scope': md.EvidenceScope.HEAD}, {'span': None}, {'statement_ordinal': True},
                    {'selector': md.Selector.ATTRIBUTE}, {'selector_argument':'charset'},
                    {'evidence': replace(o.evidence,kind=EvidenceKind.FILENAME)},
                    {'evidence': replace(o.evidence,original_literal='\ud800')}):
        with pytest.raises(md.MetadataRecordError):
            replace(o,**changes)


def test_cp01_field_and_config_exact_scalar_types(cp01_interpretation):
    d = _decision_for(cp01_interpretation.report_decisions,'publication_date')
    for changes in ({'state':'DERIVED'},{'reason_code':'STRICT_DATE_PARSE'}, {'evidence_ids':list(d.evidence_ids)}):
        with pytest.raises(md.MetadataRecordError):
            replace(d,**changes)
    for changes in ({'max_contexts':True}, {'max_issues':1.0}, {'profile_id':'unapproved'}):
        with pytest.raises(md.MetadataRecordError):
            replace(md.MetadataConfig(),**changes)


# CP02 M01-R2: independent standalone evidence cardinality cases.
@pytest.mark.parametrize('field_name,state,reason,count', [
    ('publication_local','UNSUPPORTED','INVALID_CLOCK',0),
    ('publication_date','AMBIGUOUS','AMBIGUOUS_DATE',0),
    ('report_type_candidate','UNSUPPORTED','UNSUPPORTED_TOKEN',0),
    ('office_generator','UNSUPPORTED','UNSUPPORTED_LAYOUT',0),
    ('currency','UNSUPPORTED','NO_PRESENTATION_TOKEN',0),
    ('nominal_fiscal_year','MISSING','BLANK',0),
    ('publication_raw','MISSING','BLANK',0),
    ('current_coverage_end','AMBIGUOUS','AMBIGUOUS_ASSOCIATION',0),
    ('current_coverage_start','UNSUPPORTED','INVALID_CALENDAR',0),
    ('publication_local','UNKNOWN','DATE_ONLY',0),
    ('ias29_application','UNKNOWN','CAPTION_ONLY',0),
    ('restatement_status','UNKNOWN','ACCOUNTING_BASIS_NOT_ESTABLISHED',1),
    ('raw_issuer_name','MISSING','ABSENT',1),
    ('contexts','MISSING','ABSENT',1),
    ('nominal_fiscal_year','DERIVED','BODY_PRIMARY_WITH_DISAGREEMENT',1),
    ('raw_scope','CONFLICT','CONTRADICTORY',1),
    ('scope','CONFLICT','SCOPE_HETEROGENEITY',1),
    ('filename_nominal_year','UNSUPPORTED','INVALID_CALENDAR',1),
    ('filename_nominal_year','UNSUPPORTED','INVALID_CALENDAR',3),
    ('kind','MISSING','BLANK',0),
    ('start','UNSUPPORTED','INVALID_CALENDAR',2),
    ('period_kind','UNKNOWN','NOT_APPLICABLE',0),
    ('qualifier','AMBIGUOUS','AMBIGUOUS_ASSOCIATION',2),
    ('parent_period','DERIVED','EXACT_GRID',1),
    ('parent_period','DERIVED','EXACT_GRID',3),
    ('parent_period','AMBIGUOUS','AMBIGUOUS_ASSOCIATION',0),
    ('parent_period','UNSUPPORTED','UNSUPPORTED_LAYOUT',4),
    ('parent_period','UNKNOWN','NOT_APPLICABLE',2),
], ids=['clock-no-anchor','ambiguous-date','unsupported-type','head-layout',
        'money-token','blank-year','blank-publication','ambiguous-coverage',
        'bad-coverage-calendar','date-only','caption-only','no-accounting',
        'absent-issuer','absent-contexts','filename-disagreement','raw-conflict',
        'scope-conflict','filename-year-short','filename-year-long','blank-cell',
        'extra-start','missing-na','extra-qualifier','grid-short','grid-long',
        'ambiguous-parent','parent-candidates','na-parent'])
def test_cp02_m01_standalone_rejects_cardinality(field_name,state,reason,count):
    ids = tuple(str(j)*64 for j in range(1,count+1))
    with pytest.raises(md.MetadataRecordError):
        md.FieldDecision(field_name,md.FieldState(state),ids,md.ReasonCode(reason))


@pytest.mark.parametrize('field_name,state,reason,count', [
    ('publication_local','UNSUPPORTED','INVALID_CLOCK',1),
    ('publication_date','AMBIGUOUS','AMBIGUOUS_DATE',1),
    ('presentation_raw','MISSING','BLANK',2),
    ('currency','MISSING','NO_PRESENTATION_TOKEN',0),
    ('presentation_raw','MISSING','ABSENT',1),
    ('raw_issuer_name','MISSING','ABSENT',0),
    ('current_coverage_start','MISSING','MISSING_REQUIRED_CONTEXT',0),
    ('verified_correction_of','UNVERIFIED','NO_CORRECTION_AUTHORITY',0),
    ('scope','CONFLICT','SCOPE_HETEROGENEITY',2),
    ('kind','MISSING','BLANK',1),
    ('start','CONFLICT','REVERSED_INTERVAL',1),
    ('period_kind','UNKNOWN','NOT_APPLICABLE',1),
    ('parent_period','DERIVED','EXACT_GRID',2),
    ('parent_period','AMBIGUOUS','AMBIGUOUS_ASSOCIATION',3),
    ('parent_period','UNSUPPORTED','UNSUPPORTED_LAYOUT',1),
], ids=['clock','ambiguous-date','header-blank','money-missing','label-only',
        'issuer-absent','coverage-missing','correction-unknown','scope-conflict',
        'blank-kind','reversed','na','grid','ambiguous-parent','unsupported-parent'])
def test_cp02_m01_standalone_accepts_cardinality(field_name,state,reason,count):
    ids = tuple(str(j)*64 for j in range(1,count+1))
    decision = md.FieldDecision(field_name,md.FieldState(state),ids,md.ReasonCode(reason))
    assert decision.evidence_ids == ids


# CP02: rebuild all dependent identities when testing plausible forged records.
def _cp02_rebind(i, observations=None, statements=None, report_decisions=None, issues=None):
    observations = i.observations if observations is None else observations
    statements = i.statements if statements is None else statements
    report_decisions = i.report_decisions if report_decisions is None else report_decisions
    issues = i.issues if issues is None else issues
    base = replace(i.report_metadata,evidence=tuple(o.evidence for o in observations),
                   issues=tuple(x.projection for x in issues))
    statements = tuple(replace(st,report_snapshot_key=base.snapshot_key,
                               report_snapshot_fingerprint=base.interpretation_fingerprint)
                       for st in statements)
    return replace(i,observations=observations,statements=statements,
                   report_decisions=report_decisions,issues=issues,report_metadata=base)


def _cp02_move_observation(i, old, new):
    """Rebind references and all fingerprints; retain canonical evidence order."""
    observations = tuple(sorted((new if o is old else o for o in i.observations),
                                key=lambda o:o.order_key))
    order = {o.observation_id:j for j,o in enumerate(observations)}
    def ids(values):
        return tuple(sorted((new.observation_id if x==old.observation_id else x for x in values),
                            key=order.__getitem__))
    def decisions(items):
        return tuple(replace(d,evidence_ids=ids(d.evidence_ids)) for d in items)
    statements = []
    for st in i.statements:
        contexts = tuple(replace(c,evidence_id=new.observation_id if c.evidence_id==old.observation_id else c.evidence_id,
                                 decisions=decisions(c.decisions),
                                 parent_period_evidence_id=new.observation_id if c.parent_period_evidence_id==old.observation_id else c.parent_period_evidence_id)
                         for c in st.contexts)
        statements.append(replace(st,decisions=decisions(st.decisions),contexts=contexts))
    issues = tuple(sorted((replace(x,evidence_ids=ids(x.evidence_ids),
                                   span=new.span if x.span==old.span and old.observation_id in x.evidence_ids else x.span)
                           for x in i.issues),key=lambda x:x.order_key))
    return _cp02_rebind(i,observations,tuple(statements),decisions(i.report_decisions),issues)


def _cp02_with_span(i, o, span):
    locator = md._locator(i.enumeration_key[0],o.scope,o.statement_ordinal,span,o.selector,
                          o.selector_argument,None)
    return replace(o,span=span,evidence=replace(o.evidence,locator=locator))


@pytest.mark.parametrize('field_name,region', [
    ('raw_issuer_name','statement'),('source_encoding','statement'),
    ('presentation_raw','outside-header'),('period_context','overlap-context'),
],ids=['report','head','header','context'])
def test_cp02_m02_forged_source_regions(cp01_interpretation,field_name,region):
    i=cp01_interpretation
    o=next(o for o in i.observations if o.evidence.field==field_name)
    st=i.statements[0]
    if region in ('statement','outside-header'):
        span=st.statement_span
    else:
        span=next(x.span for x in i.observations if x.evidence.field=='period_context' and
                  x.statement_ordinal==0 and x is not o)
    # Distinct semantic observation with a perfectly valid, existing span hash.
    moved=_cp02_with_span(i,o,span)
    with pytest.raises(md.MetadataRecordError):
        _cp02_move_observation(i,o,moved)


def test_cp02_m02_equal_span_conflicting_hash(cp01_interpretation):
    i=cp01_interpretation
    o=next(o for o in i.observations if o.evidence.field=='language_marker')
    # Add another selector at the same span; the hash must agree for both.
    fake_span=replace(o.span,span_sha256='f'*64)
    other=replace(o,span=fake_span,selector_argument='content-fr',
                  evidence=replace(o.evidence,original_literal='content-fr',
                     locator=md._locator(i.enumeration_key[0],o.scope,o.statement_ordinal,
                                         fake_span,o.selector,'content-fr',None)))
    observations=tuple(sorted((*i.observations,other),key=lambda x:x.order_key))
    with pytest.raises(md.MetadataRecordError,match='Conflicting hashes'):
        _cp02_rebind(i,observations=observations)


def test_cp02_m02_structural_consistency_not_source_proof():
    raw=fixture()
    src=source(raw,'TEST_0042_2025_4.xls')
    enum=enumerate_source(src).interpretation
    i=extract_metadata(src,enum).interpretation
    o=next(o for o in i.observations if o.evidence.field=='raw_issuer_name')
    forged=_cp02_move_observation(i,o,_cp02_with_span(i,o,replace(o.span,span_sha256='f'*64)))
    assert forged.interpretation_fingerprint != i.interpretation_fingerprint
    assert md.MetadataInterpretation.from_json(forged.to_json())==forged
    with pytest.raises(md.MetadataSourceVerificationError):
        verify_source_metadata(src,enum,forged)


# CP02 M03: canonical diagnostics must be an exact inventory, not a
# code/severity existence check. Recompute accepted base and all child bindings.
@pytest.mark.parametrize('mutation',['missing','wrong-links','wrong-field','extra','duplicate','order'],
                         ids=['missing','wrong-links','wrong-field','extra','duplicate','order'])
def test_cp02_m03_report_diagnostic_inventory(cp01_interpretation,mutation):
    i=cp01_interpretation
    issues=list(i.issues)
    target=next(x for x in issues if x.field=='publication_timezone')
    if mutation=='missing':
        issues.remove(target)
    elif mutation=='wrong-links':
        other=next(o.observation_id for o in i.observations if o.evidence.field=='source_encoding')
        issues[issues.index(target)]=replace(target,evidence_ids=(other,))
    elif mutation=='wrong-field':
        # Same UNKNOWN_TIMEZONE code/severity, valid field, wrong required owner field.
        issues.remove(target)
        other=next(x for x in issues if x.field=='publication_utc')
        issues[issues.index(other)]=replace(other,field='publication_timezone')
    elif mutation=='extra':
        issues.append(replace(target,evidence_ids=()))
    elif mutation=='duplicate':
        issues.append(target)
    else:
        issues.reverse()
    if mutation!='order':
        issues.sort(key=lambda x:x.order_key)
    with pytest.raises(md.MetadataRecordError):
        _cp02_rebind(i,issues=tuple(issues))


@pytest.mark.parametrize('mutation',['span','links','owner','reason'],ids=['span','links','owner','reason'])
def test_cp02_m03_context_diagnostic_exact_cell(mutation):
    from test_metadata_resolution import duration
    i=extract(fixture(change={1:[duration('31.02.2025'),duration('31.02.2025')]}))
    issues=list(i.issues)
    errors=[x for x in issues if x.field=='start' and x.statement_ordinal==1]
    assert len(errors)==2 and errors[0].span!=errors[1].span
    a,b=errors
    with pytest.raises(md.MetadataRecordError):
        if mutation=='span':
            altered=replace(a,span=b.span)
        elif mutation=='links':
            altered=replace(a,evidence_ids=b.evidence_ids)
        elif mutation=='owner':
            altered=replace(a,statement_ordinal=2)
        else:
            altered=replace(a,reason_code=md.ReasonCode.UNSUPPORTED_TOKEN)
        issues[issues.index(a)]=altered
        _cp02_rebind(i,issues=tuple(sorted(issues,key=lambda x:x.order_key)))


@pytest.mark.parametrize('changes',[{'field':'publication_raw'},{'scope':md.EvidenceScope.HEAD},
                                    {'span':md.SourceSpan(0,1,'a'*64)},
                                    {'evidence_ids':('a'*64,)},{'statement_ordinal':0}],
                         ids=['field','scope','span','links','ordinal'])
def test_cp02_m03_fatal_issue_shape(changes):
    src=source(fixture())
    enum=enumerate_source(src).interpretation
    run=extract_metadata(src,enum,config=md.MetadataConfig(max_issues=1))
    assert run.status is md.ExtractionStatus.RESOURCE_LIMIT and run.interpretation is None
    issue,=run.attempt_issues
    assert issue.reason_code is md.ReasonCode.LIMIT_ISSUES
    with pytest.raises(md.MetadataRecordError):
        replace(issue,**changes)


@pytest.mark.parametrize('case,reason', [('source','SOURCE_MISMATCH'),('profile','PROFILE_MISMATCH'),
                                        ('proof','INVALID_SOURCE_PROOF')],
                         ids=['source','profile','proof'])
def test_cp02_m03_source_exception_diagnostic(case,reason):
    src=source(fixture())
    enum=enumerate_source(src).interpretation
    if case=='source':
        src=source(fixture(year='2026'))
    elif case=='profile':
        enum=replace(enum,parser_profile=replace(enum.parser_profile,libxml_runtime=(0,0,0)))
    else:
        enum=replace(enum)
        object.__setattr__(enum,'interpretation_fingerprint','0'*64)
    with pytest.raises(md.MetadataSourceVerificationError) as err:
        extract_metadata(src,enum)
    issue=err.value.diagnostic
    assert issue.code is md.MetadataIssueCode.SOURCE_VERIFICATION_FAILED
    assert issue.stage is md.MetadataStage.SOURCE and issue.severity is md.MetadataSeverity.ERROR
    assert issue.reason_code.value==reason
    assert issue.field=='extraction' and issue.span is None and issue.evidence_ids==()
    assert err.value.incoming is enum


def test_cp02_m03_collision_exception_diagnostics(cp01_interpretation):
    i=cp01_interpretation
    fake=replace(i)
    object.__setattr__(fake,'interpretation_fingerprint','0'*64)
    with pytest.raises(md.MetadataCollisionError) as exc:
        assert_metadata_compatible(i,fake)
    assert exc.value.diagnostic.reason_code is md.ReasonCode.SAME_KEY_COLLISION
    assert exc.value.diagnostic.stage is md.MetadataStage.COMPATIBILITY
    assert exc.value.existing is i and exc.value.incoming is fake
    st=replace(i.statements[0])
    object.__setattr__(st,'header_span',replace(st.header_span,span_sha256='f'*64))
    object.__setattr__(fake,'statements',(st,*i.statements[1:]))
    with pytest.raises(md.StatementMappingConflictError) as exc:
        assert_statement_mapping_compatible(i,fake)
    assert exc.value.diagnostic.reason_code is md.ReasonCode.MAPPING_CHANGED
    assert exc.value.diagnostic.stage is md.MetadataStage.COMPATIBILITY


@pytest.mark.parametrize('changes',[{'code':md.MetadataIssueCode.UNVERIFIED_IDENTIFIER},
                                    {'stage':md.MetadataStage.SOURCE},
                                    {'severity':md.MetadataSeverity.WARNING},
                                    {'reason_code':md.ReasonCode.NO_AUTHORITY},
                                    {'scope':md.EvidenceScope.FILENAME},
                                    {'span':md.SourceSpan(0,1,'a'*64)}],
                         ids=['code','stage','severity','reason','scope','span'])
def test_cp02_m03_standalone_issue_matrix(cp01_interpretation,changes):
    issue=next(x for x in cp01_interpretation.issues if x.field=='publication_timezone')
    with pytest.raises(md.MetadataRecordError):
        replace(issue,**changes)


@pytest.mark.parametrize('changes',[{'column_id_raw':'forged-id'},{'row_ordinal':5}],
                         ids=['attribute','position'])
def test_cp02_m02_source_replay_checks_unrepresented_markup(changes):
    src=source(fixture(),'TEST_0042_2025_4.xls')
    enum=enumerate_source(src).interpretation
    i=extract_metadata(src,enum).interpretation
    st=i.statements[1]
    # Last cell may structurally claim another row without contradicting
    # observed order. An attribute can likewise be fabricated coherently.
    changed=replace(st.contexts[-1],**changes)
    forged=replace(st,contexts=(*st.contexts[:-1],changed))
    candidate=replace(i,statements=(i.statements[0],forged,*i.statements[2:]))
    assert candidate.interpretation_fingerprint!=i.interpretation_fingerprint
    with pytest.raises(md.MetadataSourceVerificationError):
        verify_source_metadata(src,enum,candidate)


# CP03 — strict readers and exact wire/canonical resource admission.
import copy
import subprocess
import sys
from hashlib import sha256


@pytest.fixture(scope='module')
def cp03_records():
    s = source(fixture(), 'TEST_0042_2025_4.xls')
    r = extract_metadata(s, enumerate_source(s).interpretation)
    i = r.interpretation
    return dict(span=i.statements[0].header_span, observation=i.observations[0],
                decision=i.report_decisions[0], context=i.statements[0].contexts[0],
                statement=i.statements[0], config=i.config, issue=i.issues[0],
                interpretation=i, run=r)


_CP03_RECORDS = ('span', 'observation', 'decision', 'context', 'statement',
                 'config', 'issue', 'interpretation', 'run')


def _cp03_wire(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


@pytest.mark.parametrize('name', _CP03_RECORDS, ids=_CP03_RECORDS)
def test_cp03_m04_all_record_roundtrips(cp03_records, name):
    record = cp03_records[name]
    text = record.to_json()
    assert text.isascii()
    assert text == _cp03_wire(json.loads(text))
    assert type(record).from_json(text) == record
    assert type(record).from_json(json.dumps(json.loads(text), ensure_ascii=False)) == record


@pytest.mark.parametrize('name', _CP03_RECORDS, ids=_CP03_RECORDS)
@pytest.mark.parametrize('defect', ('type','version','bool-version','missing','extra','duplicate','bad-data'),
                         ids=('type','version','bool-version','missing','extra','duplicate','bad-data'))
def test_cp03_m04_all_record_envelopes(cp03_records, name, defect):
    record = cp03_records[name]
    obj = json.loads(record.to_json())
    if defect == 'type':
        obj['type'] = 'OtherRecord'
    elif defect == 'version':
        obj['version'] = 2
    elif defect == 'bool-version':
        obj['version'] = True
    elif defect == 'missing':
        del obj['data'][next(iter(obj['data']))]
    elif defect == 'extra':
        obj['data']['extra'] = None
    elif defect == 'bad-data':
        obj['data'] = []
    wire = _cp03_wire(obj)
    if defect == 'duplicate':
        wire = wire.replace('"data":{', '"data":{"extra":0,"extra":1,', 1)
    with pytest.raises(md.MetadataRecordError):
        type(record).from_json(wire)


@pytest.mark.parametrize('name,path,value', [
    ('span', ('start_byte',), True), ('span', ('end_byte_exclusive',), '8'),
    ('span', ('span_sha256',), 'A'*64),
    ('observation', ('evidence','data','kind'), 'invalid'),
    ('observation', ('evidence','data','original_literal'), False),
    ('observation', ('evidence','data','locator'), '\ud800'),
    ('observation', ('selector',), 'invalid'),
    ('observation', ('observation_id',), '0'*64),
    ('decision', ('state',), 1), ('decision', ('reason_code',), 'invalid'),
    ('decision', ('evidence_ids',), 'bad'),
    ('context', ('row_ordinal',), False), ('context', ('end',), '2025-02-30'),
    ('context', ('end',), '20251231'), ('context', ('axis',), 'invalid'),
    ('statement', ('monetary_scale',), True),
    ('statement', ('interpretation_fingerprint',), '0'*64),
    ('config', ('max_observations',), True),
    ('issue', ('severity',), 'invalid'), ('issue', ('statement_ordinal',), False),
    ('interpretation', ('report_metadata','data','report_ref'), []),
    ('interpretation', ('report_metadata','data','report_ref','source_report_ordinal'), True),
    ('interpretation', ('report_metadata','data','publication_local'), 123),
    ('interpretation', ('report_metadata','data','publication_local'), '2026-02-30T10:20:30'),
    ('interpretation', ('report_metadata','data','publication_local'), '2026-02-06 10:20:30'),
    ('interpretation', ('report_metadata','data','evidence',0,'resolution_status'), 'wrong'),
    ('interpretation', ('report_metadata','data','evidence',0,'original_literal'), '\udfff'),
    ('interpretation', ('report_metadata','data','evidence_revision'), '0'*64),
    ('interpretation', ('report_metadata','data','interpretation_fingerprint'), '0'*64),
    ('interpretation', ('report_metadata','data','issues'), {}),
    ('interpretation', ('interpretation_fingerprint',), '0'*64),
    ('run', ('capture','data','capture_id'), 'invalid'),
    ('run', ('capture','data','location','data','member_occurrence'), True),
    ('run', ('capture','data','location','data','retrieved_at'), []),
    ('run', ('capture','data','location','data','evidence'), {}),
    ('run', ('capture','data','provenance'), '\ud800'),
    ('run', ('capture','data','evidence'), {}),
    ('run', ('native_notes_truncated',), 0),
], ids=[f'bad-{i}' for i in range(38)])
def test_cp03_m04_nested_scalars(cp03_records, name, path, value):
    record = cp03_records[name]
    obj = json.loads(record.to_json())
    node = obj['data']
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    # Recompute the outer digest where possible, so a wrong hash alone is
    # not the only mechanism rejecting malformed nested data.
    for digest in ('observation_id', 'interpretation_fingerprint'):
        if digest in obj['data'] and path != (digest,):
            payload = copy.deepcopy(obj)
            del payload['data'][digest]
            payload['type'] += 'Payload'
            obj['data'][digest] = sha256(_cp03_wire(payload).encode('ascii')).hexdigest()
    with pytest.raises(md.MetadataRecordError):
        type(record).from_json(_cp03_wire(obj))


@pytest.mark.parametrize('name,path', [
    ('observation', ('evidence',)), ('interpretation', ('report_metadata',)),
    ('run', ('capture',)), ('run', ('capture','data','location')),
], ids=('evidence','report','capture','location'))
@pytest.mark.parametrize('defect', ('missing','extra','version','duplicate'))
def test_cp03_m04_nested_accepted_envelope(cp03_records, name, path, defect):
    record = cp03_records[name]
    obj = json.loads(record.to_json())
    node = obj['data']
    for part in path:
        node = node[part]
    if defect == 'missing':
        del node['data'][next(iter(node['data']))]
    elif defect == 'extra':
        node['data']['extra'] = None
    elif defect == 'version':
        node['version'] = True
    wire = _cp03_wire(obj)
    if defect == 'duplicate':
        original = _cp03_wire(node)
        wire = wire.replace(original, original.replace('"data":{','"data":{"extra":0,"extra":1,',1), 1)
    with pytest.raises(md.MetadataRecordError):
        type(record).from_json(wire)


@pytest.mark.parametrize('wire', [b'\xff', b'{}', '\ud800', '{"x":"\\udfff"}',
                                 '{"\\ud800":0}', 'NaN', 'Infinity', '-Infinity', '1e99999',
                                 '9'*4301, '[[}', '{"x":"unterminated', '{"x":1} trailing'],
                         ids=('utf8','bytes','surrogate','escaped-surrogate','key-surrogate','nan','inf','neg-inf','float-overflow','huge-int','nesting','quote','trailing'))
def test_cp03_m04_bad_json(wire):
    with pytest.raises(md.MetadataRecordError):
        md.SourceSpan.from_json(wire)


def test_cp03_m04_programming_error_not_swallowed(monkeypatch):
    def defect(cls, obj):
        raise AttributeError('deliberate programming defect')
    monkeypatch.setattr(md.SourceSpan, '_decode', classmethod(defect))
    with pytest.raises(AttributeError, match='programming defect'):
        md.SourceSpan.from_json('{}')


def test_cp03_m04_unicode_legacy_and_process(cp03_records):
    i = cp03_records['interpretation']
    text = i.to_json()
    base = i.report_metadata
    assert 'Örnek' in base.to_json() and '\\u00d6rnek' in text
    assert sha256(base.canonical_interpretation().encode('utf-8')).hexdigest() == base.interpretation_fingerprint
    assert json.loads(text)['data']['report_metadata'] == json.loads(base.to_json())
    code = ('import sys; from kapfinance.metadata import MetadataInterpretation; '
            'print(MetadataInterpretation.from_json(sys.stdin.read()).to_json(),end="")')
    assert subprocess.check_output([sys.executable, '-c', code], input=text, text=True) == text


@pytest.mark.parametrize('depth', (63,64,65), ids=('below','at','above'))
def test_cp03_m05_depth(depth):
    # Valid JSON string containing structural punctuation, escaped quotes and
    # backslashes must not affect admission. _read is the production reader.
    text = '['*depth + json.dumps('"\\[]{}}') + ']'*depth
    if depth > 64:
        with pytest.raises(md.MetadataRecordError, match='nesting limit'):
            md._read(text)
    else:
        assert md._read(text) is not None


@pytest.mark.parametrize('delta', (-1,0,1), ids=('below','at','above'))
def test_cp03_m05_new_wire_limit(cp03_records, delta):
    record = cp03_records['span']
    text = record.to_json()
    text += ' '*(md.MAX_WIRE + delta - len(text))
    if delta > 0:
        with pytest.raises(md.MetadataRecordError, match='wire limit'):
            md.SourceSpan.from_json(text)
    else:
        assert md.SourceSpan.from_json(text) == record


@pytest.mark.parametrize('delta', (-1,0,1), ids=('below','at','above'))
def test_cp03_m05_run_transport(cp03_records, delta):
    # Run-only capture provenance is allowed to remain large in memory. Use
    # a failed attempt to avoid charging capture bytes to aggregate limits.
    s = source(fixture())
    r = extract_metadata(s, enumerate_source(s).interpretation,
                         config=md.MetadataConfig(max_observations=1))
    r = replace(r, capture=replace(r.capture, provenance='x'))
    n = md.MAX_RUN_WIRE + delta - len(r.to_json()) + 1
    r = replace(r, capture=replace(r.capture, provenance='x'*n))
    if delta > 0:
        with pytest.raises(md.MetadataRecordError):
            r.to_json()
        # Wire gate also rejects before parsing, even if JSON is well formed.
        with pytest.raises(md.MetadataRecordError, match='wire limit'):
            md.MetadataRun.from_json(' '* (md.MAX_RUN_WIRE+1))
    else:
        text = r.to_json()
        assert len(text) == md.MAX_RUN_WIRE+delta
        assert md.MetadataRun.from_json(text) == r


@pytest.mark.parametrize('n', (31,32,33), ids=('below','at','above'))
def test_cp03_m05_notes_count(cp03_records, n):
    run = cp03_records['run']
    notes = ('note',)*n
    if n > 32:
        with pytest.raises(md.MetadataRecordError):
            replace(run, native_notes=notes)
    else:
        assert md.MetadataRun.from_json(replace(run,native_notes=notes).to_json()).native_notes == notes
    bounded, truncated = md._bounded_notes(notes)
    assert bounded == notes[:32] and truncated == (n>32)
    assert replace(run,native_notes=bounded,native_notes_truncated=truncated).interpretation == run.interpretation


@pytest.mark.parametrize('n', (511,512,513), ids=('below','at','above'))
def test_cp03_m05_note_bytes(cp03_records, n):
    note = 'é'*(n//2) + 'x'*(n%2)
    run = cp03_records['run']
    if n > 512:
        with pytest.raises(md.MetadataRecordError):
            replace(run,native_notes=(note,))
    else:
        assert md.MetadataRun.from_json(replace(run,native_notes=(note,)).to_json()).native_notes == (note,)
    bounded, truncated = md._bounded_notes((note,))
    assert len(bounded[0].encode('utf-8')) <= 512
    assert truncated == (n>512)
    assert note.startswith(bounded[0])


def _cp03_extract(raw, config=md.MetadataConfig()):
    s = source(raw, 'TEST_0042_2025_4.xls')
    e = enumerate_source(s).interpretation
    assert e.status.value == 'COMPLETE'
    return extract_metadata(s, e, config=config)


def _cp03_failed(run, reason):
    assert run.status is md.ExtractionStatus.RESOURCE_LIMIT
    assert run.interpretation is None
    assert len(run.attempt_issues) == 1
    issue = run.attempt_issues[0]
    assert issue.reason_code is reason
    assert issue.code is md.MetadataIssueCode.RESOURCE_LIMIT_EXCEEDED
    assert issue.field == 'extraction' and issue.scope is md.EvidenceScope.REPORT
    assert issue.span is issue.statement_ordinal is None and not issue.evidence_ids
    assert md.MetadataRun.from_json(run.to_json()) == run


@pytest.mark.parametrize('n', (4095,4096,4097), ids=('below','at','above'))
def test_cp03_m05_literal_utf8_max(n):
    # This literal contains astral code points that expand to twelve ASCII
    # JSON characters each. UTF-8 and escaped envelope size are distinct.
    literal = '😀'*(n//4) + 'x'*(n%4)
    raw = fixture().replace('Örnek &amp; Co.'.encode(), literal.encode())
    run = _cp03_extract(raw)
    if n > 4096:
        _cp03_failed(run, md.ReasonCode.LIMIT_LITERAL)
    else:
        assert run.status is md.ExtractionStatus.EXTRACTED
        assert run.interpretation.report_metadata.raw_issuer_name == literal
        assert '\\ud83d\\ude00' in run.interpretation.to_json()
        assert md.MetadataInterpretation.from_json(run.interpretation.to_json()) == run.interpretation


@pytest.mark.parametrize('n', (1023,1024,1025), ids=('below','at','above'))
def test_cp03_m05_observations_max(n, cp03_records):
    raw = fixture()
    count = n-len(cp03_records['interpretation'].observations)
    pos = raw.rfind(b'</tr>')
    raw = raw[:pos]+b'<td>'+b'<span class="gwt-Label">Inflation adjustment</span>'*count+b'</td>'+raw[pos:]
    run = _cp03_extract(raw)
    if n > 1024:
        _cp03_failed(run, md.ReasonCode.LIMIT_OBSERVATIONS)
    else:
        assert run.status is md.ExtractionStatus.EXTRACTED
        assert len(run.interpretation.observations) == n
        assert md.MetadataInterpretation.from_json(run.interpretation.to_json()) == run.interpretation


@pytest.mark.parametrize('n', (255,256,257), ids=('below','at','above'))
def test_cp03_m05_contexts_max(n):
    from test_metadata_resolution import duration
    raw = fixture(change={1:[duration()]+[duration(previous=True)]*(n-7)})
    run = _cp03_extract(raw)
    if n > 256:
        _cp03_failed(run, md.ReasonCode.LIMIT_CONTEXTS)
    else:
        assert run.status is md.ExtractionStatus.EXTRACTED
        assert sum(len(s.contexts) for s in run.interpretation.statements) == n
        assert md.MetadataInterpretation.from_json(run.interpretation.to_json()) == run.interpretation


@pytest.mark.parametrize('n', (255,256,257), ids=('below','at','above'))
def test_cp03_m05_issues_max(n):
    from test_metadata_resolution import duration
    raw = fixture(change={1:[duration()]+['Previous Period nonsense']*48+
                          [duration('31.02.2025',previous=True)]*(n-252)})
    run = _cp03_extract(raw)
    if n > 256:
        _cp03_failed(run, md.ReasonCode.LIMIT_ISSUES)
    else:
        assert run.status is md.ExtractionStatus.EXTRACTED
        assert len(run.interpretation.issues) == n
        assert md.MetadataInterpretation.from_json(run.interpretation.to_json()) == run.interpretation


@pytest.mark.parametrize('delta', (-1,0,1), ids=('below','at','above'))
def test_cp03_m05_complete_canonical_envelope(delta):
    raw = fixture().replace('Örnek &amp; Co.'.encode(), 'Örnek 😀'.encode())
    initial = _cp03_extract(raw, md.MetadataConfig(max_canonical_bytes=500000)).interpretation
    n = len(initial.to_json())
    # All compared configs have six decimal digits; changing the config
    # hash and derived fingerprints cannot change their encoded lengths.
    config = replace(initial.config, max_canonical_bytes=n+delta)
    run = _cp03_extract(raw, config)
    if delta < 0:
        _cp03_failed(run, md.ReasonCode.LIMIT_CANONICAL_BYTES)
    else:
        assert run.status is md.ExtractionStatus.EXTRACTED
        i = run.interpretation
        text = i.to_json()
        assert len(text.encode('ascii')) == n
        assert text == _cp03_wire(json.loads(text))
        assert md.MetadataInterpretation.from_json(text) == i


@pytest.mark.parametrize('delta', (-1,0,1), ids=('below','at','above'))
def test_cp03_m05_global_canonical_stream_limit(delta):
    # Production encoder's actual default ceiling, not the lowered aggregate
    # configuration. Astral characters exercise a large escaped fragment.
    n = md.MAX_WIRE + delta - 2  # two quote characters
    text = '😀'*(n//12) + 'x'*(n%12)
    if delta > 0:
        with pytest.raises(md.MetadataRecordError):
            md._canonical(text)
    else:
        assert len(md._canonical(text)) == md.MAX_WIRE+delta


def test_cp03_m05_large_aggregate_fails_no_partial():
    raw = fixture()
    pos = raw.rfind(b'</tr>')
    cue = ('<span class="gwt-Label">Inflation '+ '😀'*1000 + '</span>').encode()
    raw = raw[:pos]+b'<td>'+cue*400+b'</td>'+raw[pos:]
    _cp03_failed(_cp03_extract(raw), md.ReasonCode.LIMIT_CANONICAL_BYTES)


@pytest.mark.parametrize('config,reason', [
    (md.MetadataConfig(max_observations=1,max_contexts=1,max_literal_utf8_bytes=1,max_issues=1,max_canonical_bytes=1), md.ReasonCode.LIMIT_LITERAL),
    (md.MetadataConfig(max_observations=1,max_contexts=1,max_issues=1,max_canonical_bytes=1), md.ReasonCode.LIMIT_OBSERVATIONS),
    (md.MetadataConfig(max_contexts=1,max_issues=1,max_canonical_bytes=1), md.ReasonCode.LIMIT_CONTEXTS),
    (md.MetadataConfig(max_issues=1,max_canonical_bytes=1), md.ReasonCode.LIMIT_ISSUES),
    (md.MetadataConfig(max_canonical_bytes=1), md.ReasonCode.LIMIT_CANONICAL_BYTES),
], ids=('literal-first','observation-first','context-first','issue-first','canonical-last'))
def test_cp03_m05_simultaneous_failures(config,reason):
    _cp03_failed(_cp03_extract(fixture(),config), reason)


@pytest.mark.parametrize('delta', (-1,0,1), ids=('below','at','above'))
def test_cp03_m05_multibyte_wire_limit(cp03_records, delta):
    record = next(o for o in cp03_records['interpretation'].observations
                  if o.evidence.field == 'raw_issuer_name')
    text = json.dumps(json.loads(record.to_json()), ensure_ascii=False)
    assert len(text.encode('utf-8')) > len(text)
    text += ' '*(md.MAX_WIRE + delta - len(text.encode('utf-8')))
    if delta > 0:
        with pytest.raises(md.MetadataRecordError, match='wire limit'):
            md.MetadataObservation.from_json(text)
    else:
        assert md.MetadataObservation.from_json(text) == record


def test_cp03_m05_same_cell_precedence():
    # On this fixture the second context is the 19th physical observation. At this
    # operation the literal, observation and context limits all fail.
    raw = fixture().replace(b'class="context-header">Previous Period',
                            b'class="context-header" parent="'+b'x'*100+b'">Previous Period',1)
    config = md.MetadataConfig(max_observations=18,max_contexts=1,max_literal_utf8_bytes=99)
    _cp03_failed(_cp03_extract(raw,config), md.ReasonCode.LIMIT_LITERAL)
    _cp03_failed(_cp03_extract(raw,replace(config,max_literal_utf8_bytes=100)), md.ReasonCode.LIMIT_OBSERVATIONS)
    _cp03_failed(_cp03_extract(raw,replace(config,max_literal_utf8_bytes=100,max_observations=19)), md.ReasonCode.LIMIT_CONTEXTS)


def test_cp03_m05_literal_label_not_charged():
    raw = fixture(publication='x'*4096)
    run = _cp03_extract(raw)
    assert run.status is md.ExtractionStatus.EXTRACTED
    assert run.interpretation.report_metadata.publication_raw == 'x'*4096
    _cp03_failed(_cp03_extract(fixture(publication='x'*4097)), md.ReasonCode.LIMIT_LITERAL)


def test_cp03_m05_note_truncates_at_codepoint():
    value = 'x'*511+'é'
    notes, truncated = md._bounded_notes((value,))
    assert notes == ('x'*511,) and truncated is True


def test_cp03_m04_legacy_datetime_overflow(cp03_records):
    obj = json.loads(cp03_records['run'].to_json())
    loc = obj['data']['capture']['data']['location']['data']
    loc['retrieved_at'] = '0001-01-01T00:00:00+23:00'
    with pytest.raises(md.MetadataRecordError):
        md.MetadataRun.from_json(_cp03_wire(obj))


# CP04 M05-R1: limits in physically different regions, including selectors
# previously acquired in a separate pass or before their physical position.
@pytest.mark.parametrize('raw,name,cap,reason',[
    (fixture(publication='x'*150),'TEST_0042_2025_4.xls',1,'LIMIT_OBSERVATIONS'),
    (fixture(header={0:('x'*150,'Consolidated')}),'TEST_0042_2025_4.xls',10,'LIMIT_OBSERVATIONS'),
    (fixture().replace(b'class="context-header">Previous Period',b'class="context-header" parent="'+b'x'*150+b'">Previous Period',1),'TEST_0042_2025_4.xls',16,'LIMIT_OBSERVATIONS'),
    (fixture(),'x'*150+'.xls',18,'LIMIT_OBSERVATIONS'),
    (fixture().replace(b'>99</o:BUSINESSGROUPID>',b'>'+b'x'*150+b'</o:BUSINESSGROUPID>'),'TEST_0042_2025_4.xls',3,'LIMIT_LITERAL'),
],ids=['head-before-body','header-before-value','nested-marker-before-context','statement-before-filename','equal-span-property'])
def test_cp04_m05_physical_region_precedence(raw,name,cap,reason):
    s=source(raw,name);e=enumerate_source(s).interpretation
    run=extract_metadata(s,e,config=md.MetadataConfig(max_observations=cap,max_literal_utf8_bytes=100))
    _cp03_failed(run,md.ReasonCode(reason))


def test_cp04_m05_nested_cue_before_later_context_limit():
    raw=fixture().replace(b'</span></td>',b'</span><span class="gwt-Label">Inflation '+b'x'*150+b'</span></td>',1)
    _cp03_failed(_cp03_extract(raw,md.MetadataConfig(max_contexts=1,max_literal_utf8_bytes=100)),md.ReasonCode.LIMIT_LITERAL)


@pytest.mark.parametrize('family',['GENERAL','BANKS','INSURANCE'],ids=['general','banks','insurance'])
def test_cp04_m05_projected_exact_full_envelope(family):
    from kapfinance.enumeration import Family
    from kapfinance._metadata_evidence import Acquisition
    from test_statement_presentation import _bank_grid
    raw=(_bank_grid() if family=='BANKS' else fixture(Family(family))).replace('Örnek &amp; Co.'.encode(),'Örnek 😀 \\ &quot;'.encode())
    s=source(raw,'TEST_0042_2025_4.xls');e=enumerate_source(s).interpretation
    a=Acquisition(s,e,md.MetadataConfig(max_canonical_bytes=500000))
    initial=md._Resolution(a).report(s,e);n=len(initial.to_json().encode('ascii'))
    assert a.projected.size==n
    assert a.projected.counts['observations']==a.projected.counts['base_evidence']==len(initial.observations)
    assert a.projected.counts['report_decisions']==40
    assert a.projected.counts['issues']==a.projected.counts['base_issues']==len(initial.issues)
    for delta in (-1,0,1):
        run=extract_metadata(s,e,config=replace(initial.config,max_canonical_bytes=n+delta))
        if delta<0:_cp03_failed(run,md.ReasonCode.LIMIT_CANONICAL_BYTES)
        else:
            assert run.status is md.ExtractionStatus.EXTRACTED
            assert len(run.interpretation.to_json().encode('ascii'))==n


def test_cp04_m05_proven_projected_overflow_retains_earlier_stage_priority():
    from kapfinance._metadata_evidence import Acquisition
    s=source(fixture());e=enumerate_source(s).interpretation
    cfg=md.MetadataConfig(max_canonical_bytes=1,max_issues=1)
    a=Acquisition(s,e,cfg)
    assert a.projected.size==2  # saturated, no premature canonical failure
    _cp03_failed(extract_metadata(s,e,config=cfg),md.ReasonCode.LIMIT_ISSUES)


def test_cp04_m05_equal_span_marker_precedes_period_attributes():
    raw=fixture().replace(b'class="context-header">Current Period',
        b'class="context-header content-tr" parent="'+b'x'*150+b'">Current Period',1)
    # Marker and period have the same source interval; language_marker
    # sorts before period_context. Its own literal fits the budget.
    _cp03_failed(_cp03_extract(raw,md.MetadataConfig(max_observations=17,max_literal_utf8_bytes=100)),md.ReasonCode.LIMIT_OBSERVATIONS)
    _cp03_failed(_cp03_extract(raw,md.MetadataConfig(max_observations=18,max_literal_utf8_bytes=100)),md.ReasonCode.LIMIT_LITERAL)


def test_cp04_m05_compact_view_oversized_whitespace_still_classifies():
    raw=fixture().replace(b'Current Period 31.12.2025',b'Current Period'+b' '*5000+b'31.12.2025',1)
    # Even an oversized raw cell has a known compact parse view. Its raw
    # literal must fail, not be silently truncated or reclassified.
    _cp03_failed(_cp03_extract(raw),md.ReasonCode.LIMIT_LITERAL)
