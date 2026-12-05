"""R4 model-level identity, complete replay comparison and strict JSON."""
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
import json
import subprocess
import sys
from uuid import UUID, uuid4

import pytest

from kapfinance.capture import (CaptureCollisionError, CaptureEvent,
                                CaptureIdentityError, CaptureRecordError,
                                assert_capture_compatible)
from kapfinance.diagnostics import IssueCode, SourceContractError
from kapfinance.models import (Evidence, EvidenceKind, ResolutionStatus,
                               SourceLocation)

DIGEST = "a" * 64
LOCATION_EVIDENCE = Evidence("original_name", EvidenceKind.FILENAME,
                             "Şirket.xls", "manifest:1", ResolutionStatus.OBSERVED)
CAPTURE_EVIDENCE = Evidence("capture_method", EvidenceKind.AUTHORITATIVE,
                            "manual import", "manifest:2", ResolutionStatus.OBSERVED)
VERIFIED_URL = "https://example.test/report"
URL_EVIDENCE = Evidence("verified_url", EvidenceKind.AUTHORITATIVE,
                        VERIFIED_URL, "manifest:3", ResolutionStatus.VERIFIED)
FIXED_ID = UUID("12345678-1234-4567-9234-123456789abc")


def location(**kwargs):
    fields = dict(document_sha256=DIGEST, source_namespace="archive-A",
                  locator_kind="archive_member", original_locator="d/Şirket.xls",
                  original_name="Şirket.xls", member_occurrence=0,
                  evidence=(LOCATION_EVIDENCE,))
    fields.update(kwargs)
    return SourceLocation(**fields)


def event(**kwargs):
    fields = dict(location=location(), capture_method="archive_member",
                  capture_id=FIXED_ID, provenance="manifest-1",
                  evidence=(CAPTURE_EVIDENCE,))
    fields.update(kwargs)
    return CaptureEvent(**fields)


@pytest.mark.parametrize("retrieved_at", [None, datetime(2026, 1, 2, tzinfo=timezone.utc)])
def test_independent_events_same_location_and_time(retrieved_at):
    loc = location(retrieved_at=retrieved_at)
    first = CaptureEvent(loc, "archive_member")
    second = CaptureEvent(loc, "archive_member")
    assert first.capture_id.version == second.capture_id.version == 4
    assert first.capture_id != second.capture_id
    assert first.location == second.location == loc
    assert first.location.location_key == second.location.location_key
    assert first.location.retrieved_at == second.location.retrieved_at == retrieved_at
    assert len({first, second}) == 2
    with pytest.raises(SourceContractError) as error:
        assert_capture_compatible(first, second)
    assert error.value.diagnostic.code is IssueCode.CAPTURE_ID_MISMATCH


@pytest.mark.parametrize("bad_id", [None, "12345678-1234-4567-9234-123456789abc", 42, True,
                                    UUID(int=0), UUID("12345678-1234-1567-9234-123456789abc"),
                                    UUID("12345678-1234-4567-1234-123456789abc"),
                                    UUID("12345678-1234-4567-d234-123456789abc")])
def test_invalid_identity(bad_id):
    with pytest.raises(CaptureIdentityError) as error:
        event(capture_id=bad_id)
    assert error.value.diagnostic.code is IssueCode.INVALID_CAPTURE_ID


@pytest.mark.parametrize("changes", [
    {"location": None}, {"capture_method": ""}, {"capture_method": 1},
    {"provenance": " "}, {"provenance": []}, {"evidence": []},
    {"evidence": ({"field": "x"},)},
])
def test_invalid_capture_payload(changes):
    with pytest.raises(CaptureRecordError) as error:
        event(**changes)
    assert error.value.diagnostic.code is IssueCode.INVALID_CAPTURE_RECORD
    assert error.value.__cause__ is not None


@pytest.mark.parametrize("changes", [
    {"document_sha256": "b" * 64}, {"source_namespace": "archive-B"},
    {"locator_kind": "file"}, {"original_locator": "D/Şirket.xls"},
    {"original_name": "other.xls"}, {"member_occurrence": None},
    {"member_occurrence": 1},
    {"retrieved_at": datetime(2026, 1, 2, tzinfo=timezone.utc)},
    {"evidence": ()}, {"evidence": (replace(LOCATION_EVIDENCE, original_literal="other"),)},
    {"verified_url": VERIFIED_URL, "evidence": (LOCATION_EVIDENCE, URL_EVIDENCE)},
])
def test_same_id_location_payload_collision(changes):
    original = event()
    original_json = original.to_json()
    incoming = replace(original, location=replace(original.location, **changes))
    with pytest.raises(CaptureCollisionError) as error:
        assert_capture_compatible(original, incoming)
    assert error.value.diagnostic.code is IssueCode.CAPTURE_PAYLOAD_COLLISION
    assert original.to_json() == original_json


@pytest.mark.parametrize("changes", [
    {"capture_method": "supplied_bytes"}, {"provenance": "manifest-2"},
    {"provenance": None}, {"evidence": ()},
    {"evidence": (replace(CAPTURE_EVIDENCE, locator="different"),)},
])
def test_same_id_capture_payload_collision(changes):
    first = event()
    incoming = replace(first, **changes)
    with pytest.raises(CaptureCollisionError):
        assert_capture_compatible(first, incoming)
    assert first == event()


def test_ordered_evidence_matters():
    first = event(evidence=(CAPTURE_EVIDENCE, LOCATION_EVIDENCE))
    with pytest.raises(CaptureCollisionError):
        assert_capture_compatible(first, replace(first, evidence=first.evidence[::-1]))


def test_roundtrip_and_replay_of_complete_payload():
    first = event(location=location(verified_url=VERIFIED_URL,
                                     evidence=(LOCATION_EVIDENCE, URL_EVIDENCE),
                                     retrieved_at=datetime(2026, 1, 2, 3, tzinfo=timezone(timedelta(hours=3)))))
    original = first.to_json()
    payload = json.loads(original)
    assert payload["version"] == 1 and payload["data"]["location"]["version"] == 2
    assert payload["data"]["evidence"][0]["version"] == 1
    assert payload["data"]["location"]["data"]["retrieved_at"] == "2026-01-02T00:00:00+00:00"
    assert set(payload["data"]) == {"capture_id", "location", "capture_method", "provenance", "evidence"}
    restored = CaptureEvent.from_json(json.dumps(payload, indent=2))
    assert restored == first and restored.to_json() == original
    assert_capture_compatible(first, restored)
    assert_capture_compatible(first, replace(first, location=replace(first.location,
                              retrieved_at=datetime(2026, 1, 2, tzinfo=timezone.utc))))
    # The canonical output is ASCII, including the Unicode source name; this
    # keeps it deterministic in environments with different console encodings.
    assert original.isascii()
    code = "from kapfinance.capture import CaptureEvent; import sys; print(CaptureEvent.from_json(sys.argv[1]).to_json())"
    assert subprocess.check_output([sys.executable, "-c", code, original], text=True).strip() == original


def test_immutable_nested_records():
    first = event()
    for obj, field, value in ((first, "capture_id", uuid4()),
                              (first.location, "original_locator", "new"),
                              (first.location.evidence[0], "original_literal", "new"),
                              (first.evidence[0], "locator", "new")):
        with pytest.raises(FrozenInstanceError):
            setattr(obj, field, value)


@pytest.mark.parametrize("path,value", [
    (("version",), True), (("version",), 2), (("type",), "SourceLocation"),
    (("data",), []), (("data", "location"), None),
    (("data", "location", "version"), 1),
    (("data", "location", "data", "member_occurrence"), True),
    (("data", "location", "data", "retrieved_at"), "2026-01-02T00:00:00"),
    (("data", "location", "data", "retrieved_at"), "2026-01-02T03:00:00+03:00"),
    (("data", "location", "data", "evidence"), [None]),
    (("data", "location", "data", "evidence"), [{"field": "x"}]),
    (("data", "location", "data", "verified_url"), VERIFIED_URL),
    (("data", "evidence"), {}), (("data", "evidence"), [None]),
    (("data", "evidence", 0, "version"), 2),
    (("data", "evidence", 0, "data", "kind"), "invalid"),
    (("data", "provenance"), float("nan")),
    (("data", "extra"), 1),
])
def test_malformed_nested_serialization(path, value):
    payload = json.loads(event().to_json())
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(CaptureRecordError) as error:
        CaptureEvent.from_json(json.dumps(payload))
    assert error.value.diagnostic.code is IssueCode.INVALID_CAPTURE_RECORD
    assert error.value.__cause__ is not None


@pytest.mark.parametrize("value", [None, 5, "", "garbage", str(FIXED_ID).upper(),
                                    "12345678123445679234123456789abc", str(UUID("12345678-1234-1567-9234-123456789abc")), str(UUID(int=0))])
def test_invalid_serialized_id(value):
    payload = json.loads(event().to_json())
    payload["data"]["capture_id"] = value
    with pytest.raises(CaptureIdentityError):
        CaptureEvent.from_json(json.dumps(payload))


@pytest.mark.parametrize("literal", ["", "{", "null", b"{}", "[]"])
def test_invalid_serialized_record(literal):
    with pytest.raises(CaptureRecordError):
        CaptureEvent.from_json(literal)


def test_duplicate_and_missing_keys():
    raw = event().to_json()
    with pytest.raises(CaptureRecordError):
        CaptureEvent.from_json(raw.replace('"member_occurrence":0', '"member_occurrence":0,"member_occurrence":0'))
    payload = json.loads(raw)
    del payload["data"]["provenance"]
    with pytest.raises(CaptureRecordError):
        CaptureEvent.from_json(json.dumps(payload))
