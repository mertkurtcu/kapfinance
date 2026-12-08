"""Independent capture-event identity and pure replay compatibility."""
from dataclasses import dataclass, field
import json
from typing import Optional, Tuple
from uuid import RFC_4122, UUID, uuid4

from .diagnostics import Diagnostic, IssueCode, SourceContractError
from .models import Evidence, SourceLocation, _string, _validate_evidence


class CaptureIdentityError(SourceContractError):
    """The supplied identity is not an RFC 4122 variant, version 4 UUID."""


class CaptureRecordError(SourceContractError):
    """An invalid capture payload or unsupported serialized record."""


class CaptureCollisionError(SourceContractError):
    """Conflicting immutable payloads claim a single capture ID."""


def _validate_capture_id(value: UUID) -> None:
    if (type(value) is not UUID or value.variant != RFC_4122
            or value.version != 4):
        raise CaptureIdentityError(Diagnostic(
            IssueCode.INVALID_CAPTURE_ID, "Expected an RFC 4122 UUID4 object"))


def _validate_capture_details(method: str, provenance: Optional[str],
                              evidence: Tuple[Evidence, ...]) -> None:
    # The method describes the local import, not a verified acquisition claim.
    _string(method)
    if provenance is not None:
        _string(provenance)
    _validate_evidence(evidence)


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-JSON constant: {value}")


@dataclass(frozen=True)
class CaptureEvent:
    """An independent event, not evidence of successful catalog acceptance.

    Retrieval time belongs to the complete SourceLocation; first catalog
    acceptance and import timestamps are deliberately not modeled here.
    """

    location: SourceLocation
    capture_method: str
    capture_id: UUID = field(default_factory=uuid4)
    provenance: Optional[str] = None
    evidence: Tuple[Evidence, ...] = ()

    def __post_init__(self) -> None:
        _validate_capture_id(self.capture_id)
        try:
            if type(self.location) is not SourceLocation:
                raise ValueError("Expected an immutable SourceLocation")
            _validate_capture_details(self.capture_method, self.provenance,
                                      self.evidence)
        except ValueError as exc:
            raise CaptureRecordError(Diagnostic(
                IssueCode.INVALID_CAPTURE_RECORD, str(exc),
                capture_id=self.capture_id)) from exc

    def to_json(self) -> str:
        """Version 1 envelope, embedding complete existing versioned records."""
        return _canonical({
            "type": "CaptureEvent",
            "version": 1,
            "data": {
                "capture_id": str(self.capture_id),
                "location": json.loads(self.location.to_json()),
                "capture_method": self.capture_method,
                "provenance": self.provenance,
                "evidence": [json.loads(item.to_json()) for item in self.evidence],
            },
        })

    @classmethod
    def from_json(cls, value: str) -> "CaptureEvent":
        """Validate this envelope and its nested Phase 2A record envelopes."""
        try:
            if type(value) is not str:
                raise ValueError("Capture JSON must be text")
            obj = json.loads(value, object_pairs_hook=_unique_pairs,
                             parse_constant=_reject_constant)
            if (type(obj) is not dict or set(obj) != {"type", "version", "data"}
                    or obj["type"] != "CaptureEvent"
                    or type(obj["version"]) is not int or obj["version"] != 1):
                raise ValueError("Unsupported capture envelope")
            data = obj["data"]
            if (type(data) is not dict or set(data) != {
                    "capture_id", "location", "capture_method", "provenance", "evidence"}):
                raise ValueError("Invalid capture fields")
            literal = data["capture_id"]
            try:
                if type(literal) is not str:
                    raise ValueError("Capture UUID must be a canonical string")
                capture_id = UUID(literal)
                if str(capture_id) != literal:
                    raise ValueError("Capture UUID must use lowercase hyphenated form")
            except ValueError as exc:
                raise CaptureIdentityError(Diagnostic(
                    IssueCode.INVALID_CAPTURE_ID, "Invalid serialized capture UUID")) from exc
            _validate_capture_id(capture_id)
            location = SourceLocation.from_json(_canonical(data["location"]))
            # Require the canonical nested representation, including the UTC
            # timestamp form. JSON whitespace and object-key order are immaterial.
            if _canonical(data["location"]) != _canonical(json.loads(location.to_json())):
                raise ValueError("Noncanonical nested source location")
            if type(data["evidence"]) is not list:
                raise ValueError("Expected a JSON array for capture evidence")
            evidence = tuple(Evidence.from_json(_canonical(item))
                             for item in data["evidence"])
            return cls(location, data["capture_method"], capture_id,
                       data["provenance"], evidence)
        except CaptureIdentityError:
            raise
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
            # Existing nested record validation has heterogeneous exceptions
            # (R5); normalize only expected malformed-input failures here.
            raise CaptureRecordError(Diagnostic(
                IssueCode.INVALID_CAPTURE_RECORD, "Invalid capture JSON")) from exc


def assert_capture_compatible(existing: CaptureEvent,
                              incoming: CaptureEvent) -> None:
    """Validate replay of the same ID by full canonical payload comparison.

    Different IDs represent independent events and must not be compared as
    replays. This guard stores nothing and performs no deduplication. The
    document identity here is its accepted SHA-256; raw byte comparison is
    available at the ingestion-result boundary.
    """
    if type(existing) is not CaptureEvent or type(incoming) is not CaptureEvent:
        raise TypeError("Expected two CaptureEvent records")
    if existing.capture_id != incoming.capture_id:
        raise SourceContractError(Diagnostic(
            IssueCode.CAPTURE_ID_MISMATCH, "Capture IDs differ"))
    if existing.to_json() != incoming.to_json():
        raise CaptureCollisionError(Diagnostic(
            IssueCode.CAPTURE_PAYLOAD_COLLISION,
            "Conflicting immutable capture payload",
            incoming.location.source_namespace, incoming.location.original_locator,
            incoming.capture_id))
