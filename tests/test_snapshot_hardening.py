"""R1: snapshot keys, complete interpretation digests and collision policy."""
from dataclasses import FrozenInstanceError, replace
from datetime import date
from hashlib import sha256
import json
import subprocess
import sys

import pytest

from kapfinance.models import (
    Evidence, EvidenceKind, ReportMetadata, ResolutionStatus, Scope,
    SnapshotCollisionError, SourceReportRef, assert_snapshot_compatible,
)


def snapshot(**kwargs):
    return ReportMetadata(SourceReportRef('a' * 64, 0), '1', 'extractor', 'b' * 64, **kwargs)


@pytest.mark.parametrize('changes', [
    {'scope': Scope.CONSOLIDATED}, {'raw_scope': ''}, {'raw_issuer_name': 'Şirket'},
    {'filename_report_group': 'GROUP'}, {'candidate_filename_disclosure_id': '0001'},
    {'nominal_fiscal_year': 2024}, {'nominal_fiscal_quarter': 1},
    {'fiscal_start': date(2024, 1, 1)}, {'fiscal_end': date(2024, 3, 31)},
    {'publication_raw': ''}, {'language': 'tr'}, {'disclosure_type_raw': 'FR'},
    {'issues': ('unresolved',)}, {'verified_correction_of': SourceReportRef('c' * 64, 0)},
])
def test_same_key_conflicts_fail_closed(changes):
    first = snapshot()
    second = replace(first, **changes)
    assert first.snapshot_key == second.snapshot_key
    assert first.report_ref == second.report_ref
    assert first.evidence_revision == second.evidence_revision
    assert first.interpretation_fingerprint != second.interpretation_fingerprint
    with pytest.raises(SnapshotCollisionError):
        assert_snapshot_compatible(first, second)
    assert first == snapshot()


def test_roundtrip_and_cross_process_fingerprint():
    first = snapshot(raw_issuer_name='Şirket', issues=('a', 'b'))
    second = ReportMetadata.from_json(first.to_json())
    assert_snapshot_compatible(first, second)
    assert first.to_json() == second.to_json()
    assert first.interpretation_fingerprint == sha256(first.canonical_interpretation().encode('utf-8')).hexdigest()
    code = 'from kapfinance.models import ReportMetadata; import sys; print(ReportMetadata.from_json(sys.argv[1]).interpretation_fingerprint)'
    assert subprocess.check_output([sys.executable, '-c', code, first.to_json()], text=True).strip() == first.interpretation_fingerprint
    with pytest.raises(FrozenInstanceError):
        first.interpretation_fingerprint = 'c' * 64


def test_evidence_changes_and_key_mismatch():
    first = snapshot()
    ev = Evidence('scope', EvidenceKind.BODY, '', 'table', ResolutionStatus.OBSERVED)
    for second in (replace(first, evidence=(ev,)), replace(first, extractor_version='2'),
                   replace(first, schema_version='2'), replace(first, config_hash='c' * 64),
                   replace(first, report_ref=SourceReportRef('a' * 64, 1))):
        assert first.snapshot_key != second.snapshot_key
        assert first.interpretation_fingerprint != second.interpretation_fingerprint
        with pytest.raises(ValueError, match='keys differ'):
            assert_snapshot_compatible(first, second)
    assert replace(first, evidence=(ev,)).evidence_revision != first.evidence_revision


def test_tampered_interpretation_and_legacy_envelope_rejected():
    first = snapshot()
    obj = json.loads(first.to_json())
    obj['data']['scope'] = 'consolidated'
    with pytest.raises(ValueError, match='Interpretation fingerprint'):
        ReportMetadata.from_json(json.dumps(obj))
    obj = json.loads(first.to_json())
    obj['version'] = 1
    with pytest.raises(ValueError, match='envelope'):
        ReportMetadata.from_json(json.dumps(obj))


def test_guard_compares_payload_even_if_fingerprints_match():
    first = snapshot()
    assert first.snapshot_key == (first.report_ref.report_id, '1', 'extractor', 'b' * 64, first.evidence_revision)
    changed = replace(first, scope=Scope.CONSOLIDATED)
    # Simulate corruption or a hypothetical digest collision, not normal mutation.
    object.__setattr__(changed, 'interpretation_fingerprint', first.interpretation_fingerprint)
    with pytest.raises(SnapshotCollisionError):
        assert_snapshot_compatible(first, changed)
