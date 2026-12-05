"""Internal, immutable source identities and metadata snapshots.

No acquisition, metadata inference, or financial statement parsing occurs here.
"""
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from hashlib import sha256
import ipaddress
import json
import re
from typing import Optional, Tuple
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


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
    evidence: Tuple["Evidence", ...] = ()

    _json_version = 2

    def __post_init__(self):
        _digest(self.document_sha256)
        for value in (self.source_namespace, self.locator_kind,
                      self.original_locator, self.original_name):
            _string(value)
        if self.member_occurrence is not None:
            _nonnegative(self.member_occurrence)
        _validate_evidence(self.evidence)
        if self.verified_url is not None:
            _validate_url(self.verified_url)
            _require_verified_evidence("verified_url", self.verified_url, self.evidence)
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
        data["evidence"] = _evidence_from_json(data["evidence"])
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


def _validate_evidence(evidence: Tuple[Evidence, ...]) -> None:
    if type(evidence) is not tuple or any(type(item) is not Evidence for item in evidence):
        raise ValueError("Evidence must be a tuple of Evidence records")


def _evidence_from_json(data) -> Tuple[Evidence, ...]:
    if type(data) is not list:
        raise ValueError("Expected JSON array for evidence")
    return tuple(Evidence._from_data(item) for item in data)


def _require_verified_evidence(name: str, value: str, evidence: Tuple[Evidence, ...]) -> None:
    """Check caller-supplied authority labels; never authenticate a source here."""
    _string(value)
    if any(char.isspace() or not char.isprintable() for char in value):
        raise ValueError(f"Invalid verified value for {name}")
    literals = {item.original_literal for item in evidence
                if item.field == name and item.kind is EvidenceKind.AUTHORITATIVE
                and item.resolution_status is ResolutionStatus.VERIFIED}
    if literals != {value}:
        raise ValueError(f"{name} requires matching, noncontradictory authoritative verification evidence")


def _validate_url(value: str) -> None:
    """Absolute HTTP(S) URI, no userinfo, valid host/port/percent encoding."""
    _string(value)
    if not re.fullmatch(r"[A-Za-z0-9:/?#\[\]@!$&'()*+,;=._~%-]+", value):
        raise ValueError("Invalid verified URL characters")
    if re.search(r"%(?![0-9A-Fa-f]{2})", value):
        raise ValueError("Invalid verified URL percent escape")
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
        if parts.scheme not in ("http", "https") or not host or parts.username is not None:
            raise ValueError("Expected absolute HTTP(S) URL without credentials")
        if port is not None and not 1 <= port <= 65535:
            raise ValueError("Invalid URL port")
        # RFC 3986 path/query/fragment characters; raw brackets are authority-only.
        if (not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:@%/\-]*", parts.path)
                or not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:@%/?\-]*", parts.query)
                or not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:@%/?\-]*", parts.fragment)):
            raise ValueError("Invalid URL path, query or fragment")
        if parts.netloc.startswith("["):
            if not re.fullmatch(r"\[[0-9A-Fa-f:.]+\](?::[0-9]+)?", parts.netloc):
                raise ValueError("Invalid IPv6 authority")
            ipaddress.IPv6Address(host)
        else:
            if not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]+)?", parts.netloc):
                raise ValueError("Invalid URL authority")
            # Reject invalid numeric IP literals rather than treating them as DNS.
            if re.fullmatch(r"[0-9.]+", host):
                ipaddress.IPv4Address(host)
            else:
                dns = host.rstrip(".") if host.endswith(".") else host
                if (len(dns) > 253 or any(not re.fullmatch(
                        r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                        for label in dns.split("."))):
                    raise ValueError("Invalid URL hostname")
    except ValueError as exc:
        raise ValueError(f"Invalid verified URL: {exc}") from exc


def _naive_local(value: datetime) -> None:
    if type(value) is not datetime or value.tzinfo is not None or value.fold:
        raise ValueError("Local publication must be a naive datetime with fold=0")


def _fixed_offset(name: str) -> Optional[int]:
    """Validate a zone label; fixed offsets have the canonical UTC+HH:MM form."""
    _string(name)
    if name == "UTC":
        return 0
    match = re.fullmatch(r"UTC([+-])([0-9]{2}):([0-9]{2})", name)
    if match:
        hours, minutes = int(match[2]), int(match[3])
        if hours >= 24 or minutes >= 60:
            raise ValueError("Invalid fixed timezone offset")
        seconds = 3600 * hours + 60 * minutes
        if not seconds:
            raise ValueError("Use UTC for a zero fixed offset")
        return seconds if match[1] == "+" else -seconds
    if not all(re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9_.+-]*", part)
               for part in name.split("/")) or name.startswith(("UTC+", "UTC-")):
        raise ValueError("Invalid timezone label")
    return None


@dataclass(frozen=True)
class PublicationTimeResolution(_Record):
    """Explicit caller-supplied local-time resolution; no implicit tzdb loading.

    Zero candidates means a nonexistent wall time; two means ambiguous.
    A named-zone claim is only as authoritative as the supplied rules source.
    """

    local: datetime
    timezone_name: str
    possible_offsets_seconds: Tuple[int, ...]
    rules_source: str

    def __post_init__(self):
        _naive_local(self.local)
        fixed = _fixed_offset(self.timezone_name)
        _string(self.rules_source)
        offsets = self.possible_offsets_seconds
        if (type(offsets) is not tuple or len(offsets) > 2
                or any(type(offset) is not int or not -86400 < offset < 86400
                       for offset in offsets)
                or offsets != tuple(sorted(set(offsets)))):
            raise ValueError("Expected zero, one or two unique sorted offset seconds within 24 hours")
        if fixed is not None and offsets != (fixed,):
            raise ValueError("Offsets contradict fixed timezone label")
        for offset in offsets:
            try:
                self.local - timedelta(seconds=offset)
            except OverflowError as exc:
                raise ValueError("Publication UTC outside representable range") from exc

    @classmethod
    def from_fixed_offset(cls, local: datetime, timezone_name: str):
        offset = _fixed_offset(timezone_name)
        if offset is None:
            raise ValueError("Named zones require explicitly supplied rules")
        return cls(local, timezone_name, (offset,), "explicit fixed offset")

    @classmethod
    def from_zoneinfo(cls, local: datetime, zone: ZoneInfo, *, rules_source: str):
        """Use an explicitly loaded ZoneInfo; enumerate valid folds by round trip."""
        _naive_local(local)
        if type(zone) is not ZoneInfo or zone.key is None:
            raise ValueError("Expected a caller-loaded, keyed ZoneInfo")
        offsets = set()
        for fold in (0, 1):
            aware = local.replace(tzinfo=zone, fold=fold)
            try:
                utc = aware.astimezone(timezone.utc)
                back = utc.astimezone(zone)
            except OverflowError as exc:
                raise ValueError("Publication UTC outside representable range") from exc
            if back.replace(tzinfo=None) == local:
                offsets.add(int(aware.utcoffset().total_seconds()))
        return cls(local, zone.key, tuple(sorted(offsets)), rules_source)

    @property
    def unique_utc(self) -> Optional[datetime]:
        if len(self.possible_offsets_seconds) != 1:
            return None
        return (self.local - timedelta(seconds=self.possible_offsets_seconds[0])).replace(tzinfo=timezone.utc)

    @classmethod
    def _from_data(cls, data):
        data["local"] = datetime.fromisoformat(data["local"])
        if type(data["possible_offsets_seconds"]) is not list:
            raise ValueError("Expected JSON array for offset candidates")
        data["possible_offsets_seconds"] = tuple(data["possible_offsets_seconds"])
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
    publication_time_resolution: Optional[PublicationTimeResolution] = None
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
                     "raw_issuer_name",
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
            _naive_local(self.publication_local)
        if self.publication_timezone is not None:
            _fixed_offset(self.publication_timezone)
            if type(self.publication_timezone_provenance) is not TimezoneProvenance:
                raise ValueError("Timezone requires explicit provenance")
        elif self.publication_timezone_provenance is not None:
            raise ValueError("Timezone provenance requires a timezone")
        resolution = self.publication_time_resolution
        if resolution is not None:
            if type(resolution) is not PublicationTimeResolution:
                raise ValueError("Expected an immutable publication time resolution")
            if (resolution.local != self.publication_local
                    or resolution.timezone_name != self.publication_timezone):
                raise ValueError("Publication resolution contradicts local time or timezone")
        if self.publication_utc is not None:
            if resolution is None:
                raise ValueError("UTC requires explicit local-time resolution and timezone provenance")
            if type(self.publication_utc) is not datetime or self.publication_utc.utcoffset() != timedelta(0):
                raise ValueError("Publication UTC must have a zero offset")
            if resolution.unique_utc is None:
                raise ValueError("Ambiguous or nonexistent local time cannot have normalized UTC")
            if self.publication_utc != resolution.unique_utc:
                raise ValueError("Publication UTC contradicts the resolved local time")
            object.__setattr__(self, "publication_utc", _aware_utc(self.publication_utc))
        if self.verified_correction_of is not None:
            if type(self.verified_correction_of) is not SourceReportRef or self.verified_correction_of == self.report_ref:
                raise ValueError("Invalid correction reference")
        _validate_evidence(self.evidence)
        for name in ("verified_kap_id", "verified_issuer_id"):
            value = getattr(self, name)
            if value is not None:
                _require_verified_evidence(name, value, self.evidence)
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
        if data["publication_time_resolution"] is not None:
            data["publication_time_resolution"] = PublicationTimeResolution._from_data(data["publication_time_resolution"])
        data["scope"] = Scope(data["scope"])
        if data["publication_timezone_provenance"] is not None:
            data["publication_timezone_provenance"] = TimezoneProvenance(data["publication_timezone_provenance"])
        if type(data["issues"]) is not list:
            raise ValueError("Expected JSON array for issues")
        data["evidence"] = _evidence_from_json(data["evidence"])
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
