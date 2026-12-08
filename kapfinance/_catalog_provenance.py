"""Validate the 04C portable v1 export against an independent trust anchor."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
import re
from typing import FrozenSet, Optional, Tuple, Type, TypeVar, Union
from uuid import UUID

from ._catalog import CatalogError
from .capture import CaptureEvent, _validate_capture_id
from .enumeration import EnumerationRun, ParserProfile, Status, assert_enumeration_compatible
from .metadata import MetadataConfig, MetadataInterpretation, MetadataRun, assert_metadata_compatible
from .models import SourceDocument
from .source import DEFAULT_MAX_BYTES, IngestedSource


class UntrustedManifest(CatalogError):
    """The manifest digest is absent from the caller's trust anchors."""


MAX_PROOF_BYTES = 16 << 20
_DIGEST = re.compile(r"[0-9a-f]{64}")
_PortableRecord = TypeVar("_PortableRecord", ParserProfile, SourceDocument, CaptureEvent,
                          EnumerationRun, MetadataRun, MetadataConfig)


@dataclass(frozen=True)
class PortableDocument:
    """Validated external identities and canonical source/run records."""

    manifest_digest: str
    profile: ParserProfile
    sources: Tuple[IngestedSource, ...]
    runs: Tuple[Tuple[UUID, Union[EnumerationRun, MetadataRun], Optional[MetadataConfig]], ...]
    identities: Tuple[Tuple[str, str], ...]


def sha(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def wire(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _object(value: object, fields: str) -> dict:
    if type(value) is not dict or set(value) != set(fields.split()):
        raise ValueError("Invalid portable record fields")
    return value


def _json(raw: bytes) -> dict:
    value = json.loads(raw)
    if type(value) is not dict or wire(value) != raw:
        raise ValueError("Expected canonical portable JSON")
    return value


def _canonical(cls: Type[_PortableRecord], text: str) -> _PortableRecord:
    record = cls.from_json(text)
    if record.to_json() != text:
        raise ValueError("Expected canonical domain record")
    return record


def _stamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("Expected explicit UTC timestamp")
    return stamp


def _manifest_profile(manifest: bytes, content: bytes, path: str) -> ParserProfile:
    parsed = _json(manifest)
    fields = "type version kind created_at document_count profile files"
    _object(parsed, fields + (" provenance" if "provenance" in parsed else ""))
    if (parsed["type"] != "KapfinancePrivateProfileExportResearch"
            or type(parsed["version"]) is not int or parsed["version"] != 1
            or parsed["kind"] not in ("synthetic", "private-corpus")):
        raise ValueError("Unsupported external manifest format")
    _stamp(parsed["created_at"])
    profile = _canonical(ParserProfile, parsed["profile"])
    count = parsed["document_count"]
    if type(count) is not int or not 0 < count <= 24:
        raise ValueError("Invalid external document count")
    paths = {f"documents/{index:03d}.json" for index in range(count)}
    if parsed["kind"] == "private-corpus":
        provenance = parsed.get("provenance")
        if type(provenance) is not dict or provenance.get("actual_profile") != profile.to_json():
            raise ValueError("Manifest actual parser profile mismatch")
        paths.update(("comparison-batch.json", "comparison-v2.json"))
    if type(parsed["files"]) is not list or len(parsed["files"]) != len(paths):
        raise ValueError("Invalid manifest membership")
    entries = {}
    for value in parsed["files"]:
        entry = _object(value, "path bytes sha256")
        name, size, digest = entry["path"], entry["bytes"], entry["sha256"]
        if (type(name) is not str or name not in paths or name in entries
                or type(size) is not int or not 0 <= size <= MAX_PROOF_BYTES
                or type(digest) is not str or not _DIGEST.fullmatch(digest)):
            raise ValueError("Invalid manifest member")
        entries[name] = (size, digest)
    if (type(path) is not str or not re.fullmatch(r"documents/[0-9]{3}\.json", path)
            or entries.get(path) != (len(content), sha(content))):
        raise ValueError("External content membership mismatch")
    return profile


def validate_portable(manifest: bytes, path: str, content: bytes, raw: bytes,
                      trusted_manifests: FrozenSet[str]) -> PortableDocument:
    """Check provenance, domain wires, identity bindings and physical witnesses."""
    for value, cap in ((manifest, 1 << 20), (content, MAX_PROOF_BYTES), (raw, DEFAULT_MAX_BYTES)):
        if type(value) is not bytes or len(value) > cap:
            raise ValueError("Invalid or oversized portable input")
    digest = sha(manifest)
    if digest not in trusted_manifests:
        raise UntrustedManifest("An independently trusted manifest digest is required")
    profile = _manifest_profile(manifest, content, path)
    record = _object(_json(content), "position source_document source_binding captures runs")
    if type(record["position"]) is not int or record["position"] != int(path[10:13]):
        raise ValueError("External content position mismatch")
    document = _canonical(SourceDocument, record["source_document"])
    binding = {"sha256": sha(raw), "size_bytes": len(raw)}
    if (record["source_binding"] != binding
            or (document.sha256, document.size_bytes) != (binding["sha256"], len(raw))):
        raise ValueError("External source binding mismatch")
    if (type(record["captures"]) is not list or len(record["captures"]) != 2
            or type(record["runs"]) is not list or len(record["runs"]) != 6):
        raise ValueError("Unsupported portable document population")
    identities = {}

    def add_id(literal: str, kind: str) -> UUID:
        if type(literal) is not str:
            raise ValueError("Expected canonical external UUID4")
        identifier = UUID(literal)
        _validate_capture_id(identifier)
        if str(identifier) != literal or literal in identities:
            raise ValueError("Invalid or repeated external operational identity")
        identities[literal] = kind
        return identifier

    sources = {}
    for value in record["captures"]:
        entry = _object(value, "operation capture_wire created_at provenance")
        add_id(entry["operation"], "operation")
        capture = _canonical(CaptureEvent, entry["capture_wire"])
        capture_id = add_id(str(capture.capture_id), "capture")
        _stamp(entry["created_at"])
        if entry["provenance"] != "new_local_capture":
            raise ValueError("Unexpected capture provenance")
        sources[capture_id] = IngestedSource(document, capture, raw)

    runs, enumeration, metadata, enumeration_count = [], None, None, 0
    for value in record["runs"]:
        entry = _object(value, "stage execution operation wire attempt_config started_at verified_at "
                               "provenance source_verification")
        add_id(entry["operation"], "operation")
        stage = entry["stage"]
        execution_id = add_id(entry["execution"], stage)
        if (_stamp(entry["started_at"]) > _stamp(entry["verified_at"])
                or entry["provenance"] != "new_local_execution"
                or entry["source_verification"] != "ACTUAL_MATCHING_PROFILE_REPLAY"):
            raise ValueError("Unexpected execution provenance")
        if stage == "enumeration":
            run = _canonical(EnumerationRun, entry["wire"])
            candidate = run.interpretation
            if (entry["attempt_config"] is not None or candidate.status is not Status.COMPLETE
                    or candidate.parser_profile != profile or candidate.size_bytes != len(raw)):
                raise ValueError("Invalid external enumeration")
            if enumeration is not None:
                if enumeration.interpretation_key != candidate.interpretation_key:
                    raise ValueError("Expected one portable enumeration key")
                assert_enumeration_compatible(enumeration, candidate)
            enumeration, config = candidate, None
            enumeration_count += 1
        elif stage == "metadata":
            run = _canonical(MetadataRun, entry["wire"])
            config = _canonical(MetadataConfig, entry["attempt_config"])
            candidate = run.interpretation
            if (candidate is None or enumeration is None or candidate.config != config
                    or candidate.document_size_bytes != len(raw)
                    or run.enumeration_key != enumeration.interpretation_key
                    or run.enumeration_fingerprint != enumeration.interpretation_fingerprint):
                raise ValueError("Invalid external metadata dependency")
            if metadata is not None:
                if metadata.snapshot_key != candidate.snapshot_key:
                    raise ValueError("Expected one portable snapshot key")
                assert_metadata_compatible(metadata, candidate)
            _check_spans(candidate, raw)
            metadata = candidate
        else:
            raise ValueError("Unknown external execution stage")
        source = sources.get(run.capture.capture_id)
        if source is None or source.capture != run.capture:
            raise ValueError("External execution capture mismatch")
        runs.append((execution_id, run, config))
    if enumeration_count != 3 or metadata is None:
        raise ValueError("Unexpected portable execution population")
    return PortableDocument(digest, profile, tuple(sources.values()), tuple(runs), tuple(identities.items()))


def _check_spans(candidate: MetadataInterpretation, raw: bytes) -> None:
    spans = [item.span for item in (*candidate.observations, *candidate.issues) if item.span is not None]
    for statement in candidate.statements:
        spans.extend((statement.header_span, statement.statement_span))
    if any(sha(raw[span.start_byte:span.end_byte_exclusive]) != span.span_sha256 for span in spans):
        raise ValueError("Imported source span mismatch")
