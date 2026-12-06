"""Source bytes and capture provenance are independent of interpretation."""
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os

import pytest

from kapfinance.capture import CaptureCollisionError, CaptureEvent
from kapfinance.diagnostics import IssueCode, SourceIngestionError
from kapfinance.models import (Evidence, EvidenceKind, ResolutionStatus,
                               SourceDocument)
from kapfinance.source import (IngestedSource, SourceDescriptor,
                               assert_source_compatible, ingest_bytes, ingest_file)

RAW_CASES = [b"\xef\xbb\xbfhello", b"a\r\nb\r\n", b"a\nb\n", "İstanbul Şirket".encode("utf-8"),
             bytes(range(256)), b"", b"<html><broken", b"PK\x03\x04opaque"]
LOCATOR = "archive.rar::../D/Şirket_00042_2026_3.xls"
EVIDENCE = Evidence("member", EvidenceKind.FILENAME, LOCATOR, "manifest:1", ResolutionStatus.OBSERVED)
CAPTURE_EVIDENCE = Evidence("manifest", EvidenceKind.AUTHORITATIVE, "batch-A", "manifest:2", ResolutionStatus.OBSERVED)


def descriptor(**kwargs):
    fields = dict(source_namespace="archive-A", locator_kind="archive_member",
                  original_locator=LOCATOR, original_name="Şirket_00042_2026_3.xls",
                  member_occurrence=0, evidence=(EVIDENCE,))
    fields.update(kwargs)
    return SourceDescriptor(**fields)


@pytest.mark.parametrize("raw", RAW_CASES)
def test_exact_bytes_from_memory_and_file(tmp_path, raw):
    path = tmp_path / "Şirket_2026_3.xls"
    path.write_bytes(raw)
    # Supply an intentionally non-normalized locator; preserve the exact str.
    original = str(tmp_path) + os.sep + "." + os.sep + path.name
    memory = ingest_bytes(raw, source=descriptor())
    file = ingest_file(original, source_namespace="local-A")
    for result in (memory, file):
        assert result.raw_bytes == raw
        assert result.document.sha256 == sha256(raw).hexdigest()
        assert result.document.size_bytes == len(raw)
        assert result.document.detected_media_type is None
        assert result.location.retrieved_at is None
        assert result.location.verified_url is None
        assert result.location is result.capture.location
        assert not hasattr(result, "report_ref")
        assert not hasattr(result, "metadata")
        assert not hasattr(result, "verified_kap_id")
        assert [issue.code for issue in result.diagnostics] == ([IssueCode.EMPTY_SOURCE] if not raw else [])
    assert memory.raw_bytes is raw  # immutable supplied buffer is retained
    assert file.location.original_locator == original
    assert file.location.original_name == path.name
    assert file.capture.capture_method == "local_file"
    assert memory.document == file.document
    assert memory.capture.capture_id != file.capture.capture_id


def test_archive_provenance_and_replay(tmp_path):
    first = ingest_bytes(b"content", source=descriptor(), capture_method="archive_member",
                         provenance="batch-A", capture_evidence=(CAPTURE_EVIDENCE,))
    second = ingest_bytes(first.raw_bytes, source=descriptor(member_occurrence=1), capture_method="archive_member")
    assert first.location.original_locator == LOCATOR
    assert first.location.source_namespace == "archive-A"
    assert first.location.member_occurrence == 0 and second.location.member_occurrence == 1
    assert first.location.location_key != second.location.location_key
    assert first.location.evidence == (EVIDENCE,)
    assert first.capture.evidence == (CAPTURE_EVIDENCE,)
    assert first.capture.provenance == "batch-A"
    replay = ingest_bytes(first.raw_bytes, source=descriptor(), capture_method="archive_member",
                          provenance="batch-A", capture_evidence=(CAPTURE_EVIDENCE,),
                          capture_id=first.capture.capture_id)
    assert replay == first
    assert_source_compatible(first, replay)
    assert CaptureEvent.from_json(first.capture.to_json()) == first.capture
    assert list(tmp_path.iterdir()) == []


def test_file_replay_and_independent_captures(tmp_path):
    path = tmp_path / "report.xls"
    path.write_bytes(b"abc")
    when = datetime(2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=3)))
    options = dict(source_namespace="local", retrieved_at=when, provenance="batch",
                   location_evidence=(EVIDENCE,), capture_evidence=(CAPTURE_EVIDENCE,))
    first = ingest_file(path, **options)
    second = ingest_file(path, **options)
    assert first.location == second.location
    assert first.capture.capture_id != second.capture.capture_id
    assert first.location.retrieved_at == datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
    assert first.location.evidence == (EVIDENCE,)
    assert first.capture.evidence == (CAPTURE_EVIDENCE,)
    replay = ingest_file(path, capture_id=first.capture.capture_id, **options)
    assert_source_compatible(first, replay)
    path.write_bytes(b"abd")
    changed = ingest_file(path, capture_id=first.capture.capture_id, **options)
    assert changed.document.sha256 != first.document.sha256
    assert changed.location.original_locator == first.location.original_locator
    with pytest.raises(CaptureCollisionError):
        assert_source_compatible(first, changed)
    assert first.raw_bytes == b"abc"


def test_same_bytes_different_locators():
    first = ingest_bytes(b"abc", source=descriptor())
    second = ingest_bytes(b"abc", source=descriptor(original_locator="elsewhere"))
    assert first.document == second.document
    assert first.location.location_key != second.location.location_key
    assert first.capture.capture_id != second.capture.capture_id


def test_file_mtime_not_retrieval_time(tmp_path):
    path = tmp_path / "file.xls"
    path.write_bytes(b"abc")
    os.utime(path, (1_600_000_000, 1_600_000_000))
    result = ingest_file(path, source_namespace="local")
    assert result.location.retrieved_at is None
    assert not hasattr(result.capture, "ingested_at")
    assert not hasattr(result.capture, "accepted_at")


def test_explicit_url_evidence_preserved_without_network():
    url = "https://example.test/file"
    ev = Evidence("verified_url", EvidenceKind.AUTHORITATIVE, url, "caller manifest", ResolutionStatus.VERIFIED)
    result = ingest_bytes(b"abc", source=descriptor(verified_url=url, evidence=(EVIDENCE, ev)))
    assert result.location.verified_url == url
    assert result.location.evidence == (EVIDENCE, ev)
    with pytest.raises(SourceIngestionError) as error:
        descriptor(verified_url=url)
    assert error.value.diagnostic.code is IssueCode.INVALID_ARGUMENT


@pytest.mark.parametrize("kind", ["document_digest", "document_size", "capture_digest", "raw_bytes"])
def test_cross_record_inconsistency_rejected(kind):
    first = ingest_bytes(b"abc", source=descriptor())
    document, capture, raw = first.document, first.capture, first.raw_bytes
    if kind == "document_digest":
        document = replace(document, sha256="a" * 64)
    elif kind == "document_size":
        document = replace(document, size_bytes=4)
    elif kind == "capture_digest":
        capture = replace(capture, location=replace(capture.location, document_sha256="b" * 64))
    else:
        raw = b"def"
    with pytest.raises(SourceIngestionError) as error:
        IngestedSource(document, capture, raw)
    assert error.value.diagnostic.code is IssueCode.INCONSISTENT_SOURCE


def test_byte_comparison_even_if_identity_is_forged():
    first = ingest_bytes(b"abc", source=descriptor())
    replay = ingest_bytes(b"abc", source=descriptor(), capture_id=first.capture.capture_id)
    # Simulate corruption after constructor validation, not supported mutation.
    object.__setattr__(replay, "raw_bytes", b"abd")
    with pytest.raises(CaptureCollisionError):
        assert_source_compatible(first, replay)


def test_document_media_type_is_not_ignored_on_replay():
    first = ingest_bytes(b"abc", source=descriptor())
    other = replace(first, document=SourceDocument.from_bytes(b"abc", "caller/type"))
    with pytest.raises(CaptureCollisionError):
        assert_source_compatible(first, other)


@pytest.mark.parametrize("raw", ["abc", bytearray(b"abc"), memoryview(b"abc"), None, 1])
def test_invalid_input_bytes(raw):
    with pytest.raises(SourceIngestionError) as error:
        ingest_bytes(raw, source=descriptor())
    assert error.value.diagnostic.code is IssueCode.INVALID_ARGUMENT


@pytest.mark.parametrize("kwargs,code", [
    ({"retrieved_at": datetime(2026, 1, 1)}, IssueCode.INVALID_ARGUMENT),
    ({"retrieved_at": "now"}, IssueCode.INVALID_ARGUMENT),
    ({"retrieved_at": datetime.min.replace(tzinfo=timezone(timedelta(hours=1)))}, IssueCode.INVALID_ARGUMENT),
    ({"capture_id": "not a UUID"}, IssueCode.INVALID_CAPTURE_ID),
    ({"capture_method": ""}, IssueCode.INVALID_ARGUMENT),
    ({"provenance": []}, IssueCode.INVALID_ARGUMENT),
    ({"capture_evidence": [CAPTURE_EVIDENCE]}, IssueCode.INVALID_ARGUMENT),
    ({"max_bytes": True}, IssueCode.INVALID_ARGUMENT),
    ({"max_bytes": -1}, IssueCode.INVALID_ARGUMENT),
    ({"max_bytes": 1.5}, IssueCode.INVALID_ARGUMENT),
])
def test_invalid_options(kwargs, code):
    with pytest.raises(SourceIngestionError) as error:
        ingest_bytes(b"abc", source=descriptor(), **kwargs)
    assert error.value.diagnostic.code is code
    assert error.value.diagnostic.original_locator == LOCATOR


@pytest.mark.parametrize("changes", [{"source_namespace": ""}, {"locator_kind": ""},
                                      {"original_locator": ""}, {"original_name": ""},
                                      {"member_occurrence": True}, {"member_occurrence": -1},
                                      {"evidence": [EVIDENCE]}])
def test_invalid_source_descriptor(changes):
    with pytest.raises(SourceIngestionError) as error:
        descriptor(**changes)
    assert error.value.diagnostic.code is IssueCode.INVALID_ARGUMENT


@pytest.mark.parametrize(
    "raw,limit,accepted",
    [(b"", 0, True), (b"a", 0, False), (b"abc", 2, False),
     (b"abc", 3, True), (b"a" * (1024 * 1024 + 1), 1024 * 1024, False)],
    ids=["empty-at-zero-limit", "one-byte-over-zero-limit", "three-bytes-over-two-limit",
         "three-bytes-at-limit", "one-byte-over-1mib-limit"],
)
def test_limits_do_not_hash_truncated_data(tmp_path, monkeypatch, raw, limit, accepted):
    path = tmp_path / "file.xls"
    path.write_bytes(raw)
    if not accepted:
        def forbidden(*args, **kwargs):
            raise AssertionError("No hash or document creation on over-limit inputs")
        monkeypatch.setattr(SourceDocument, "from_bytes", forbidden)
    for func in (lambda: ingest_file(path, source_namespace="local", max_bytes=limit),
                 lambda: ingest_bytes(raw, source=descriptor(), max_bytes=limit)):
        if accepted:
            assert func().raw_bytes == raw
        else:
            with pytest.raises(SourceIngestionError) as error:
                func()
            assert error.value.diagnostic.code is IssueCode.RESOURCE_LIMIT_EXCEEDED
            assert error.value.diagnostic.capture_id is None


def test_source_and_diagnostics_are_frozen():
    result = ingest_bytes(b"", source=descriptor())
    for obj, attr, value in ((result, "raw_bytes", b"abc"),
                              (result.document, "size_bytes", 3),
                              (result.diagnostics[0], "message", "changed")):
        with pytest.raises(FrozenInstanceError):
            setattr(obj, attr, value)


def test_symlink_policy(tmp_path):
    path = tmp_path / "file.xls"
    path.write_bytes(b"abc")
    link = tmp_path / "link.xls"
    try:
        link.symlink_to(path)
    except (OSError, NotImplementedError):
        # Platform may disallow symlink creation (notably Windows without
        # Developer Mode). Exercise the explicitly trusted regular-file path.
        assert ingest_file(path, source_namespace="local").raw_bytes == b"abc"
        return
    result = ingest_file(link, source_namespace="local")
    assert result.raw_bytes == b"abc"
    assert result.location.original_locator == str(link)
    assert result.location.original_name == link.name
