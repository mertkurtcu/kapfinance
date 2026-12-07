"""Immutable record contract tests (no extraction)."""
import pytest
from kapfinance import metadata as md
from kapfinance.metadata import MetadataConfig, MetadataRecordError, SourceSpan

@pytest.mark.parametrize('value', [True,0,-1,1025])
def test_config_bounds(value):
    with pytest.raises(ValueError):MetadataConfig(max_observations=value)


@pytest.mark.parametrize('raw',['{"type":"SourceSpan","type":"SourceSpan"}','['*65+']'*65,'{"type":"SourceSpan","version":true,"data":{}}','{"type":"SourceSpan","version":1,"data":{"start_byte":NaN}}'],ids=['duplicate','depth','bool-version','nonfinite'])
def test_reject_bad_wire(raw):
    with pytest.raises(MetadataRecordError):SourceSpan.from_json(raw)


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
