"""Synthetic regression cases for identity and immutable provenance."""
from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime, timedelta, timezone
import json
from zoneinfo import ZoneInfo

import pytest

from kapfinance.models import (
    Evidence, EvidenceKind, PublicationTimeResolution, ReportMetadata, ResolutionStatus, Scope,
    SourceDocument, SourceLocation, SourceReportRef, TimezoneProvenance,
)

DIGEST = "a" * 64
REF = SourceReportRef(DIGEST, 0)
EVIDENCE = Evidence("scope", EvidenceKind.BODY, "Konsolide", "table[0]", ResolutionStatus.CONFLICT)


def metadata(**kwargs):
    return ReportMetadata(REF, "1", "extractor-1", DIGEST, **kwargs)


@pytest.mark.parametrize("raw,expected", [
    (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
    (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
])
def test_hash_vectors(raw, expected):
    source = SourceDocument.from_bytes(raw)
    assert source.sha256 == expected
    assert source.size_bytes == len(raw)
    assert source.detected_media_type is None


def test_exact_bytes_and_versions():
    docs = [SourceDocument.from_bytes(raw) for raw in (b"abc", b"abc\n", b"abc\r\n", b"\xef\xbb\xbfabc")]
    assert len({doc.sha256 for doc in docs}) == 4
    assert SourceDocument.from_bytes(b"abc") == docs[0]
    snapshots = [replace(metadata(candidate_filename_disclosure_id="00042"),
                         report_ref=SourceReportRef(doc.sha256, 0)) for doc in docs]
    assert len({item.report_ref.report_id for item in snapshots}) == 4
    assert {item.candidate_filename_disclosure_id for item in snapshots} == {"00042"}
    assert len({SourceLocation(doc.sha256, "archive", "file", "same.xls", "same.xls").location_key for doc in docs}) == 4
    with pytest.raises(TypeError):
        SourceDocument.from_bytes("abc")


def test_locations_and_captures():
    loc = SourceLocation(DIGEST, "archive", "zip_member", "a/report.xls", "report.xls", 0)
    assert loc.location_key != replace(loc, original_locator="b/report.xls").location_key
    assert loc.location_key != replace(loc, member_occurrence=1).location_key
    capture1 = replace(loc, retrieved_at=datetime(2024, 1, 1, tzinfo=timezone.utc))
    capture2 = replace(capture1, retrieved_at=capture1.retrieved_at + timedelta(days=1))
    assert capture1.location_key == capture2.location_key == loc.location_key
    assert capture1 != capture2
    assert SourceLocation.from_json(capture1.to_json()) == capture1


def test_report_identity_independent_of_interpretation():
    first = metadata(evidence=(EVIDENCE,))
    second = replace(first, extractor_version="extractor-2", scope=Scope.CONSOLIDATED)
    third = replace(second, evidence=(EVIDENCE, replace(EVIDENCE, original_literal="Other")))
    assert first.report_ref.report_id == f"sha256:{DIGEST}:report:0"
    assert first.report_ref == second.report_ref == third.report_ref
    assert len({first.snapshot_key, second.snapshot_key, third.snapshot_key}) == 3
    assert first.evidence_revision == second.evidence_revision != third.evidence_revision
    assert REF.report_id != SourceReportRef(DIGEST, 1).report_id
    with pytest.raises(TypeError):
        SourceReportRef(DIGEST)  # No implicit ordinal for unconfirmed structures.


@pytest.mark.parametrize("bad", ["", "a" * 63, "G" * 64, "A" * 64, 123])
def test_reject_digest(bad):
    with pytest.raises(ValueError):
        SourceDocument(bad, 0)
    with pytest.raises(ValueError):
        SourceReportRef(bad, 0)


@pytest.mark.parametrize("bad", [-1, True, 1.5])
def test_reject_negative_or_noninteger(bad):
    with pytest.raises(ValueError):
        SourceDocument(DIGEST, bad)
    with pytest.raises(ValueError):
        SourceReportRef(DIGEST, bad)
    with pytest.raises(ValueError):
        SourceLocation(DIGEST, "archive", "file", "a", "a", bad)


@pytest.mark.parametrize("kwargs", [
    {"nominal_fiscal_quarter": 0}, {"nominal_fiscal_quarter": 5},
    {"nominal_fiscal_quarter": True}, {"nominal_fiscal_year": 0},
    {"fiscal_start": date(2024, 2, 1), "fiscal_end": date(2024, 1, 1)},
    {"fiscal_start": datetime(2024, 1, 1)}, {"scope": "consolidated"},
    {"candidate_filename_disclosure_id": 42}, {"evidence": [EVIDENCE]},
    {"evidence": ({"field": "scope"},)}, {"issues": ["bad"]},
    {"issues": ([],)}, {"verified_correction_of": REF},
    {"publication_local": datetime(2024, 1, 1, tzinfo=timezone.utc)},
    {"publication_utc": datetime(2024, 1, 1, tzinfo=timezone.utc)},
    {"publication_timezone": "Europe/Istanbul"},
    {"publication_timezone_provenance": TimezoneProvenance.ASSUMED},
])
def test_invalid_metadata(kwargs):
    with pytest.raises(ValueError):
        metadata(**kwargs)


def test_deep_immutability():
    item = metadata(evidence=(EVIDENCE,), issues=("unresolved",))
    for obj, attr, value in [(item, "scope", Scope.CONSOLIDATED),
                             (item.report_ref, "source_report_ordinal", 2),
                             (item.evidence[0], "original_literal", "changed"),
                             (SourceDocument(DIGEST, 5), "size_bytes", 0),
                             (SourceLocation(DIGEST, "ns", "file", "a", "a"), "original_name", "b")]:
        with pytest.raises(FrozenInstanceError):
            setattr(obj, attr, value)
    assert isinstance(hash(item), int)


def test_unknowns_conflicts_and_roundtrip():
    unknown = metadata()
    payload = json.loads(unknown.to_json())["data"]
    for field in ("verified_kap_id", "nominal_fiscal_year", "publication_utc", "language", "raw_scope"):
        assert payload[field] is None
    assert unknown.scope is Scope.UNKNOWN
    conflict = Evidence("scope", EvidenceKind.FILENAME, "Solo", "filename", ResolutionStatus.CONFLICT)
    verification = Evidence("verified_kap_id", EvidenceKind.AUTHORITATIVE, "0043", "official locator", ResolutionStatus.VERIFIED)
    item = metadata(candidate_filename_disclosure_id="00042", verified_kap_id="0043",
                    raw_issuer_name="Şirket", evidence=(EVIDENCE, conflict, verification), issues=("conflict",),
                    fiscal_start=date(2024, 1, 1), fiscal_end=date(2024, 3, 31), nominal_fiscal_quarter=1,
                    verified_correction_of=SourceReportRef("b" * 64, 0))
    restored = ReportMetadata.from_json(item.to_json())
    assert restored == item
    assert restored.to_json() == item.to_json()
    assert restored.evidence_revision == item.evidence_revision
    assert restored.verified_kap_id == "0043"
    assert restored.candidate_filename_disclosure_id == "00042"
    assert restored.evidence == (EVIDENCE, conflict, verification)
    assert restored.scope is Scope.UNKNOWN
    for record in (SourceDocument(DIGEST, 1), REF, EVIDENCE):
        assert type(record).from_json(record.to_json()) == record


def test_publication_and_retrieval_are_separate():
    local = datetime(2024, 5, 1, 12)
    raw = metadata(publication_raw="01.05.2024 12:00", publication_local=local)
    assert raw.publication_utc is None and raw.publication_timezone is None
    resolution = PublicationTimeResolution.from_zoneinfo(local, ZoneInfo("Europe/Istanbul"), rules_source="test zone rules")
    assumed = replace(raw, publication_timezone="Europe/Istanbul",
                      publication_time_resolution=resolution,
                      publication_timezone_provenance=TimezoneProvenance.ASSUMED,
                      publication_utc=datetime(2024, 5, 1, 9, tzinfo=timezone.utc))
    verified = replace(assumed, publication_timezone_provenance=TimezoneProvenance.VERIFIED)
    assert assumed != verified
    assert ReportMetadata.from_json(assumed.to_json()) == assumed
    loc = SourceLocation(DIGEST, "ns", "file", "a", "a", retrieved_at=datetime(2025, 1, 1, tzinfo=timezone.utc))
    assert loc.retrieved_at.year == 2025 and raw.publication_utc is None
    with pytest.raises(ValueError):
        replace(loc, retrieved_at=local)
    with pytest.raises(ValueError):
        replace(assumed, publication_utc=local)


def test_reject_unknown_json_versions_and_fields():
    data = json.loads(REF.to_json())
    data["version"] = 2
    with pytest.raises(ValueError):
        SourceReportRef.from_json(json.dumps(data))
    data["version"] = 1
    data["data"]["extra"] = 1
    with pytest.raises(ValueError):
        SourceReportRef.from_json(json.dumps(data))
    with pytest.raises(ValueError):
        SourceReportRef.from_json(REF.to_json().replace('"version":1', '"version":1,"version":1'))


def test_evidence_revision_is_serialized_and_validated():
    item = metadata(evidence=(EVIDENCE,))
    obj = json.loads(item.to_json())
    assert obj["data"]["evidence_revision"] == item.evidence_revision
    obj["data"]["evidence"][0]["original_literal"] = "tampered"
    with pytest.raises(ValueError, match="Evidence revision"):
        ReportMetadata.from_json(json.dumps(obj))
    updated = replace(item, config_hash="b" * 64)
    assert updated.report_ref == item.report_ref
    assert updated.snapshot_key != item.snapshot_key
