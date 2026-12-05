"""Internal, immutable source identities and metadata snapshots.

No acquisition, metadata inference, or financial statement parsing occurs here.
"""
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from datetime import date, datetime, timezone
from enum import Enum
from hashlib import sha256
import json
import re
from typing import Optional, Tuple


def _digest(value: str) -> None:
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Expected a lowercase SHA-256 hex digest")


def _nonnegative(value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative integer")


def _string(value: str, *, blank: bool = False) -> None:
    if type(value) is not str or (not blank and not value.strip()):
        raise ValueError("Expected a string" if blank else "Expected nonblank text")


def _optional_text(value: Optional[str]) -> None:
    if value is not None:
        _string(value, blank=True)


def _json_default(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")


def _canonical(value) -> str:
    return json.dumps(value, default=_json_default, ensure_ascii=False,
                      sort_keys=True, separators=(",", ":"), allow_nan=False)


def _json_hash(value) -> str:
    return sha256(_canonical(value).encode("utf-8")).hexdigest()


def _plain(value):
    if is_dataclass(value):
        return asdict(value)
    if type(value) is tuple:
        return tuple(_plain(item) for item in value)
    return value


def _aware_utc(value: datetime) -> datetime:
    if type(value) is not datetime or value.utcoffset() is None:
        raise ValueError("Expected an aware datetime")
    return value.astimezone(timezone.utc)


class _Record:
    """Stable JSON envelope; reject unknown serialization versions."""

    _json_version = 1

    def to_json(self) -> str:
        return _canonical({"version": self._json_version, "type": type(self).__name__,
                           "data": asdict(self)})

    @classmethod
    def from_json(cls, value: str):
        def unique(pairs):
            result = {}
            for key, item in pairs:
                if key in result:
                    raise ValueError(f"Duplicate JSON key: {key}")
                result[key] = item
            return result

        obj = json.loads(value, object_pairs_hook=unique)
        if (not isinstance(obj, dict) or set(obj) != {"version", "type", "data"}
                or type(obj["version"]) is not int or obj["version"] != cls._json_version
                or obj["type"] != cls.__name__):
            raise ValueError("Unsupported record envelope")
        data = obj["data"]
        if not isinstance(data, dict) or set(data) != {f.name for f in fields(cls)}:
            raise ValueError("Invalid record fields")
        return cls._from_data(data)

    @classmethod
    def _from_data(cls, data):
        return cls(**data)


@dataclass(frozen=True)
class SourceDocument(_Record):
    """Identity of exact, undecoded bytes; media type is optional evidence."""

    sha256: str
    size_bytes: int
    detected_media_type: Optional[str] = None

    def __post_init__(self):
        _digest(self.sha256)
        _nonnegative(self.size_bytes)
        _optional_text(self.detected_media_type)

    @classmethod
    def from_bytes(cls, raw: bytes, detected_media_type: Optional[str] = None):
        if type(raw) is not bytes:
            raise TypeError("Source must be exact bytes, not decoded text")
        return cls(sha256(raw).hexdigest(), len(raw), detected_media_type)


@dataclass(frozen=True)
class SourceLocation(_Record):
    """A location/capture record; never use it as the document identity."""

    document_sha256: str
    source_namespace: str
    locator_kind: str
    original_locator: str
    original_name: str
    member_occurrence: Optional[int] = None
    verified_url: Optional[str] = None
    retrieved_at: Optional[datetime] = None

    def __post_init__(self):
        _digest(self.document_sha256)
        for value in (self.source_namespace, self.locator_kind,
                      self.original_locator, self.original_name):
            _string(value)
        if self.member_occurrence is not None:
            _nonnegative(self.member_occurrence)
        _optional_text(self.verified_url)
        if self.retrieved_at is not None:
            object.__setattr__(self, "retrieved_at", _aware_utc(self.retrieved_at))

    @property
    def location_key(self) -> Tuple[str, str, str, Optional[int], str]:
        return (self.source_namespace, self.locator_kind, self.original_locator,
                self.member_occurrence, self.document_sha256)

    @classmethod
    def _from_data(cls, data):
        if data["retrieved_at"] is not None:
            data["retrieved_at"] = datetime.fromisoformat(data["retrieved_at"])
        return cls(**data)


@dataclass(frozen=True)
class SourceReportRef(_Record):
    """Physical report reference; caller must establish the source ordinal."""

    document_sha256: str
    source_report_ordinal: int

    def __post_init__(self):
        _digest(self.document_sha256)
        _nonnegative(self.source_report_ordinal)

    @property
    def report_id(self) -> str:
        return f"sha256:{self.document_sha256}:report:{self.source_report_ordinal}"


class EvidenceKind(str, Enum):
    FILENAME = "filename"
    BODY = "body"
    AUTHORITATIVE = "authoritative"
    EXPLICIT_ASSUMPTION = "explicit_assumption"


class ResolutionStatus(str, Enum):
    UNKNOWN = "unknown"
    OBSERVED = "observed"
    VERIFIED = "verified"
    ASSUMED = "assumed"
    CONFLICT = "conflict"


class Scope(str, Enum):
    UNKNOWN = "unknown"
    CONSOLIDATED = "consolidated"
    UNCONSOLIDATED = "unconsolidated"


class TimezoneProvenance(str, Enum):
    VERIFIED = "verified"
    ASSUMED = "assumed"


@dataclass(frozen=True)
class Evidence(_Record):
    """Original literal, location, and interpretation status; conflicts coexist."""

    field: str
    kind: EvidenceKind
    original_literal: str
    locator: str
    resolution_status: ResolutionStatus

    def __post_init__(self):
        _string(self.field)
        _string(self.original_literal, blank=True)
        _string(self.locator)
        if type(self.kind) is not EvidenceKind:
            raise ValueError("Invalid evidence kind")
        if type(self.resolution_status) is not ResolutionStatus:
            raise ValueError("Invalid resolution status")

    @classmethod
    def _from_data(cls, data):
        data["kind"] = EvidenceKind(data["kind"])
        data["resolution_status"] = ResolutionStatus(data["resolution_status"])
        return cls(**data)


@dataclass(frozen=True)
class ReportMetadata(_Record):
    """Versioned interpretation, separate from physical report identity.

    Evidence revision is derived from the ordered evidence tuple. No currency,
    scale, timezone, or official identifier is inferred by the model.
    """

    report_ref: SourceReportRef
    schema_version: str
    extractor_version: str
    config_hash: str
    filename_report_group: Optional[str] = None
    candidate_filename_disclosure_id: Optional[str] = None
    verified_kap_id: Optional[str] = None
    raw_issuer_name: Optional[str] = None
    verified_issuer_id: Optional[str] = None
    nominal_fiscal_year: Optional[int] = None
    nominal_fiscal_quarter: Optional[int] = None
    fiscal_start: Optional[date] = None
    fiscal_end: Optional[date] = None
    publication_raw: Optional[str] = None
    publication_local: Optional[datetime] = None
    publication_timezone: Optional[str] = None
    publication_timezone_provenance: Optional[TimezoneProvenance] = None
    publication_utc: Optional[datetime] = None
    scope: Scope = Scope.UNKNOWN
    raw_scope: Optional[str] = None
    language: Optional[str] = None
    disclosure_type_raw: Optional[str] = None
    verified_correction_of: Optional[SourceReportRef] = None
    evidence: Tuple[Evidence, ...] = ()
    issues: Tuple[str, ...] = ()
    evidence_revision: str = field(init=False)
    interpretation_fingerprint: str = field(init=False)

    _json_version = 2

    def __post_init__(self):
        if type(self.report_ref) is not SourceReportRef:
            raise ValueError("A physical report reference is required")
        _string(self.schema_version)
        _string(self.extractor_version)
        _digest(self.config_hash)
        for name in ("filename_report_group", "candidate_filename_disclosure_id",
                     "verified_kap_id", "raw_issuer_name", "verified_issuer_id",
                     "publication_raw", "raw_scope", "language", "disclosure_type_raw"):
            _optional_text(getattr(self, name))
        if self.nominal_fiscal_year is not None:
            if type(self.nominal_fiscal_year) is not int or not 1 <= self.nominal_fiscal_year <= 9999:
                raise ValueError("Invalid fiscal year")
        if self.nominal_fiscal_quarter is not None:
            if type(self.nominal_fiscal_quarter) is not int or not 1 <= self.nominal_fiscal_quarter <= 4:
                raise ValueError("Invalid fiscal quarter")
        for value in (self.fiscal_start, self.fiscal_end):
            if value is not None and type(value) is not date:
                raise ValueError("Fiscal bounds must be dates")
        if self.fiscal_start is not None and self.fiscal_end is not None:
            if self.fiscal_start > self.fiscal_end:
                raise ValueError("Fiscal start follows fiscal end")
        if type(self.scope) is not Scope:
            raise ValueError("Invalid consolidation scope")
        if self.publication_local is not None:
            if type(self.publication_local) is not datetime or self.publication_local.tzinfo is not None:
                raise ValueError("Local publication must be a naive datetime")
            if self.publication_local.fold:
                raise ValueError("Local publication fold must be represented by explicit UTC evidence")
        if self.publication_timezone is not None:
            _string(self.publication_timezone)
            if type(self.publication_timezone_provenance) is not TimezoneProvenance:
                raise ValueError("Timezone requires explicit provenance")
        elif self.publication_timezone_provenance is not None:
            raise ValueError("Timezone provenance requires a timezone")
        if self.publication_utc is not None:
            if self.publication_local is None or self.publication_timezone is None:
                raise ValueError("UTC requires local time and timezone evidence")
            if type(self.publication_utc) is not datetime or self.publication_utc.utcoffset() != timezone.utc.utcoffset(None):
                raise ValueError("Publication UTC must have a zero offset")
            object.__setattr__(self, "publication_utc", _aware_utc(self.publication_utc))
        if self.verified_correction_of is not None:
            if type(self.verified_correction_of) is not SourceReportRef or self.verified_correction_of == self.report_ref:
                raise ValueError("Invalid correction reference")
        if type(self.evidence) is not tuple or any(type(item) is not Evidence for item in self.evidence):
            raise ValueError("Evidence must be a tuple of Evidence records")
        if type(self.issues) is not tuple:
            raise ValueError("Issues must be a tuple")
        for issue in self.issues:
            _string(issue)
        object.__setattr__(self, "evidence_revision",
                           _json_hash([asdict(item) for item in self.evidence]))

        object.__setattr__(self, "interpretation_fingerprint",
                           sha256(self.canonical_interpretation().encode("utf-8")).hexdigest())

    def canonical_interpretation(self) -> str:
        """Versioned complete snapshot payload, excluding only the fingerprint."""
        payload = {item.name: getattr(self, item.name) for item in fields(self)
                   if item.name != "interpretation_fingerprint"}
        # asdict handles nested immutable records, without reading the unset digest.
        payload = {key: _plain(value) for key, value in payload.items()}
        return _canonical({"type": "ReportMetadataInterpretation", "version": 1,
                           "data": payload})

    @property
    def snapshot_key(self) -> Tuple[str, str, str, str, str]:
        return (self.report_ref.report_id, self.schema_version,
                self.extractor_version, self.config_hash, self.evidence_revision)

    @classmethod
    def _from_data(cls, data):
        expected_fingerprint = data.pop("interpretation_fingerprint")
        _digest(expected_fingerprint)
        expected_revision = data.pop("evidence_revision")
        _digest(expected_revision)
        data["report_ref"] = SourceReportRef(**data["report_ref"])
        if data["verified_correction_of"] is not None:
            data["verified_correction_of"] = SourceReportRef(**data["verified_correction_of"])
        for name in ("fiscal_start", "fiscal_end"):
            if data[name] is not None:
                data[name] = date.fromisoformat(data[name])
        for name in ("publication_local", "publication_utc"):
            if data[name] is not None:
                data[name] = datetime.fromisoformat(data[name])
        data["scope"] = Scope(data["scope"])
        if data["publication_timezone_provenance"] is not None:
            data["publication_timezone_provenance"] = TimezoneProvenance(data["publication_timezone_provenance"])
        if type(data["evidence"]) is not list or type(data["issues"]) is not list:
            raise ValueError("Expected JSON arrays for evidence and issues")
        data["evidence"] = tuple(Evidence._from_data(item) for item in data["evidence"])
        data["issues"] = tuple(data["issues"])
        result = cls(**data)
        if result.evidence_revision != expected_revision:
            raise ValueError("Evidence revision does not match serialized evidence")
        if result.interpretation_fingerprint != expected_fingerprint:
            raise ValueError("Interpretation fingerprint does not match serialized metadata")
        return result


class SnapshotCollisionError(ValueError):
    """Different interpretations claim the same five-part snapshot key."""


def assert_snapshot_compatible(existing: ReportMetadata, incoming: ReportMetadata) -> None:
    """Guard reuse of an existing key; no mutation, storage, or implicit selection.

    Different keys are a caller error. Compare both canonical payload and digest
    so even a hypothetical digest collision cannot authorize replacement.
    """
    if type(existing) is not ReportMetadata or type(incoming) is not ReportMetadata:
        raise TypeError("Expected two ReportMetadata records")
    if existing.snapshot_key != incoming.snapshot_key:
        raise ValueError("Snapshot keys differ; compare only records sharing a key")
    if (existing.interpretation_fingerprint != incoming.interpretation_fingerprint
            or existing.canonical_interpretation() != incoming.canonical_interpretation()):
        raise SnapshotCollisionError("Conflicting interpretations for snapshot key")
