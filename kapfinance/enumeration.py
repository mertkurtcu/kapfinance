"""Internal single-occurrence physical enumeration, not a catalog transaction.

Record validity is not source verification. Use enumerate_source or
verify_source_interpretation to establish a source-backed result. Pure guards
compare supplied records; callers must retain verified established mappings.
"""
from dataclasses import dataclass, field, fields, replace
import platform
from itertools import islice
import re
import sys
from typing import Optional, Tuple

from lxml import etree

from . import _html_boundary as lexical
from .capture import CaptureEvent
from .formats import (BOM, EnumerationRecordError, FormatObservation, FormatStatus,
                      Signature, _Record, _Token, _canonical, _digest, _require,
                      _sha, observe_format)
from .models import SourceReportRef
from .source import IngestedSource


_ARCHIVE_ADAPTER = "kap-excel-html-single-archive-v1"
_CELL_ARCHIVE_ADAPTER = "kap-excel-html-single-archive-v2"
_REMEDIATION_ADAPTER = "kap-excel-html-single-archive-v3"
_HISTORICAL_ADAPTER = lexical._HISTORICAL_ADAPTER
_WEB_EXPORT_ADAPTER = lexical._WEB_EXPORT_ADAPTER
_EXTENDED_ADAPTERS = (_REMEDIATION_ADAPTER, _HISTORICAL_ADAPTER)
_ARCHIVE_ADAPTERS = (_ARCHIVE_ADAPTER, _CELL_ARCHIVE_ADAPTER, *_EXTENDED_ADAPTERS)
_DIMENSIONAL_ADAPTERS = (_CELL_ARCHIVE_ADAPTER, *_EXTENDED_ADAPTERS, _WEB_EXPORT_ADAPTER)


@dataclass(frozen=True)
class EnumerationConfig(_Record):
    adapter_id: str = "kap-excel-html-single-v1"
    detector_version: str = "format-v1"
    parser_policy: str = "restricted-explicit-html-v1"
    max_source_bytes: int = 8_388_608
    max_elements: int = 100_000
    max_depth: int = 64
    max_outer_tables: int = 32
    max_evidence: int = 256
    max_token_bytes: int = 65_536
    max_lexical_tokens: int = 1_000_000

    def __post_init__(self):
        super().__post_init__()
        _require(self.adapter_id in (type(self).adapter_id, *_ARCHIVE_ADAPTERS, _WEB_EXPORT_ADAPTER),
                 "Unknown adapter")
        for name in ("detector_version", "parser_policy"):
            _require(getattr(self, name) == getattr(type(self), name), "Unknown policy")
        for name in ("max_source_bytes", "max_elements", "max_depth", "max_outer_tables",
                     "max_evidence", "max_token_bytes", "max_lexical_tokens"):
            _require(0 < getattr(self, name) <= getattr(type(self), name), "Invalid resource budget")

    @property
    def config_hash(self):
        return _sha(self.to_json().encode("ascii"))


@dataclass(frozen=True)
class ParserProfile(_Record):
    python_implementation: str
    python_version: Tuple[int, int, int]
    lxml_version: Tuple[int, int, int, int]
    libxml_runtime: Tuple[int, int, int]
    libxml_compiled: Tuple[int, int, int]
    parser_policy: str

    def __post_init__(self):
        super().__post_init__()
        _require(all(v >= 0 for seq in (self.python_version, self.lxml_version,
                                        self.libxml_runtime, self.libxml_compiled) for v in seq),
                 "Negative parser version")

    @classmethod
    def current(cls):
        return cls(platform.python_implementation(), tuple(sys.version_info[:3]),
                   etree.LXML_VERSION, etree.LIBXML_VERSION, etree.LIBXML_COMPILED_VERSION,
                   "restricted-explicit-html-v1")

    @property
    def parser_profile_hash(self):
        return _sha(self.to_json().encode("ascii"))


class EvidenceKind(_Token):
    ENVELOPE = "ENVELOPE"
    HEAD_PROFILE = "HEAD_PROFILE"
    ISSUER_ANCHOR = "ISSUER_ANCHOR"
    REPORT_TITLE = "REPORT_TITLE"
    REPORT_FIELD_LABEL = "REPORT_FIELD_LABEL"
    STATEMENT_HEADER = "STATEMENT_HEADER"
    STATEMENT_ROLE = "STATEMENT_ROLE"
    CLOSURE = "CLOSURE"
    UNASSIGNED_REGION = "UNASSIGNED_REGION"
    COMPETING_ANCHOR = "COMPETING_ANCHOR"


class BoundaryScheme(_Token):
    WHOLE_DOCUMENT_V1 = "WHOLE_DOCUMENT_V1"


class Status(_Token):
    COMPLETE = "COMPLETE"
    EMPTY = "EMPTY"
    UNSUPPORTED = "UNSUPPORTED"
    AMBIGUOUS = "AMBIGUOUS"
    MALFORMED = "MALFORMED"
    RESOURCE_LIMIT = "RESOURCE_LIMIT"


class Family(_Token):
    GENERAL = "GENERAL"
    BANKS = "BANKS"
    INSURANCE = "INSURANCE"
    FINANCE = "FINANCE"
    HOLDING = "HOLDING"


FAMILIES = {
    Family.GENERAL: tuple("general_role_" + x for x in ("210015", "310003", "520003", "610000")),
    Family.BANKS: tuple("banks_role_" + x for x in ("210011", "210500", "310017", "420005", "510007", "610003")),
    Family.INSURANCE: tuple("insurance_role_" + x for x in ("210004", "310010", "510004", "610004")),
}
_SPLIT_GENERAL_ROLES = ("general_role_210015", "general_role_310000", "general_role_420000",
                        "general_role_520003", "general_role_610000")
_PARTICIPATION_ROLES = tuple("par-banks_role_" + suffix for suffix in
                             ("210013", "210501", "310019", "420005", "510009", "610005"))
_ALTERNATE_BANK_ROLES = tuple("banks_role_" + suffix for suffix in
                              ("210010", "210501", "310016", "420004", "510006", "610002"))
_FINANCE_ROLES = tuple("finance_role_" + suffix for suffix in
                       ("210014", "210502", "310020", "420005", "510010", "610006"))
_ARCHIVE_FAMILIES = {_SPLIT_GENERAL_ROLES: Family.GENERAL,
                     _PARTICIPATION_ROLES: Family.BANKS, _ALTERNATE_BANK_ROLES: Family.BANKS}
_GENERAL_VARIANTS = (
    ("general_role_210015", "general_role_310003", "general_role_510011", "general_role_610000"),
    ("general_role_210015", "general_role_310000", "general_role_420000", "general_role_510011", "general_role_610000"),
    ("general_role_210015", "general_role_310000", "general_role_410000", "general_role_520003", "general_role_610000"),
    ("general_role_210015", "general_role_310002", "general_role_520003", "general_role_610000"),
)
_HOLDING_VARIANTS = tuple(tuple(f"holding_role_{suffix}" for suffix in
                                ("210015", income, oci, "520003", "610000"))
                          for income, oci in (("310004", "420000"), ("310004", "410000"), ("310030", "420000")))
_REMEDIATION_FAMILIES = {**dict.fromkeys(_GENERAL_VARIANTS, Family.GENERAL),
                         **dict.fromkeys(_HOLDING_VARIANTS, Family.HOLDING)}
# The two historical roles occur together. Admit only the reviewed complete
# sequences and retain the original tokens in every physical witness.
_HISTORICAL_FAMILIES = {
    ("general_role_210000", "general_role_310003", "general_role_520000",
     "general_role_610000"): Family.GENERAL,
    ("general_role_210000", "general_role_310000", "general_role_420000",
     "general_role_520000", "general_role_610000"): Family.GENERAL,
    ("holding_role_210000", "holding_role_310004", "holding_role_420000",
     "holding_role_520000", "holding_role_610000"): Family.HOLDING,
    ("holding_role_210000", "holding_role_310004", "holding_role_410000",
     "holding_role_520000", "holding_role_610000"): Family.HOLDING,
}
_ARCHIVE_CONFIG = EnumerationConfig(adapter_id=_ARCHIVE_ADAPTER)
_CELL_ARCHIVE_CONFIG = EnumerationConfig(adapter_id=_CELL_ARCHIVE_ADAPTER)
_REMEDIATION_CONFIG = EnumerationConfig(adapter_id=_REMEDIATION_ADAPTER)
_HISTORICAL_CONFIG = EnumerationConfig(adapter_id=_HISTORICAL_ADAPTER)
_WEB_EXPORT_CONFIG = EnumerationConfig(adapter_id=_WEB_EXPORT_ADAPTER)
_COMPARATIVE_BALANCE_ROLES = frozenset(("general_role_210015", "banks_role_210011", "finance_role_210014"))
_LEGACY_QUALIFIED_ROLES = frozenset(FAMILIES[Family.BANKS][:2])
_ARCHIVE_QUALIFIED_ROLES = _LEGACY_QUALIFIED_ROLES.union(
    _PARTICIPATION_ROLES[:2], _ALTERNATE_BANK_ROLES[:2], _FINANCE_ROLES[:2])
_ARCHIVE_EQUITY_ROLES = frozenset(sequence[-1] for sequence in (
    *FAMILIES.values(), *_ARCHIVE_FAMILIES, *_REMEDIATION_FAMILIES, _FINANCE_ROLES,
))
_FIELDS = ("Publish Date", "Disclosure Type", "Year", "Period")
_ROLE = re.compile(r"(?:general|banks|insurance)_role_\d+")
_ARCHIVE_ROLE = re.compile(r"(?:general|banks|insurance|par-banks|finance)_role_\d+")
_REMEDIATION_ROLE = re.compile(r"(?:general|banks|insurance|par-banks|finance|holding)_role_\d+")
_ROLE_LIKE = re.compile(r"(?:tbl_|_role_)")


def _role_family(roles: Tuple[str, ...], config: EnumerationConfig) -> Optional[Family]:
    if config.adapter_id == _HISTORICAL_ADAPTER and roles in _HISTORICAL_FAMILIES:
        return _HISTORICAL_FAMILIES[roles]
    if config.adapter_id in _DIMENSIONAL_ADAPTERS and roles == _FINANCE_ROLES:
        return Family.FINANCE
    if config.adapter_id in _EXTENDED_ADAPTERS and roles in _REMEDIATION_FAMILIES:
        return _REMEDIATION_FAMILIES[roles]
    if config.adapter_id in _ARCHIVE_ADAPTERS and roles in _ARCHIVE_FAMILIES:
        return _ARCHIVE_FAMILIES[roles]
    return next((family for family, sequence in FAMILIES.items() if sequence == roles), None)


def _qualified_roles(config: EnumerationConfig) -> frozenset:
    """Keep the historical metadata interpretation of earlier archive adapters."""
    return (_ARCHIVE_QUALIFIED_ROLES if config.adapter_id in _DIMENSIONAL_ADAPTERS
            else _LEGACY_QUALIFIED_ROLES)


class IssueCode(_Token):
    EMPTY_SOURCE = "EMPTY_SOURCE"
    UNKNOWN_SIGNATURE = "UNKNOWN_SIGNATURE"
    UNSUPPORTED_CONTAINER = "UNSUPPORTED_CONTAINER"
    UNSUPPORTED_ENCODING = "UNSUPPORTED_ENCODING"
    ENCODING_CONFLICT = "ENCODING_CONFLICT"
    UNSUPPORTED_TEMPLATE = "UNSUPPORTED_TEMPLATE"
    MALFORMED_MARKUP = "MALFORMED_MARKUP"
    PARSER_DIAGNOSTIC = "PARSER_DIAGNOSTIC"
    LEXICAL_DOM_MISMATCH = "LEXICAL_DOM_MISMATCH"
    EXTERNAL_RESOURCE_REFUSED = "EXTERNAL_RESOURCE_REFUSED"
    RESOURCE_LIMIT_EXCEEDED = "RESOURCE_LIMIT_EXCEEDED"
    AMBIGUOUS_REPORT_BOUNDARY = "AMBIGUOUS_REPORT_BOUNDARY"
    UNASSIGNED_REPORT_REGION = "UNASSIGNED_REPORT_REGION"
    COMPETING_REPORT_ANCHOR = "COMPETING_REPORT_ANCHOR"
    INCOMPLETE_STATEMENT_PAIR = "INCOMPLETE_STATEMENT_PAIR"
    ROLE_CONFLICT = "ROLE_CONFLICT"
    ENUMERATION_INTERPRETATION_COLLISION = "ENUMERATION_INTERPRETATION_COLLISION"
    ENUMERATION_MAPPING_CONFLICT = "ENUMERATION_MAPPING_CONFLICT"


class Stage(_Token):
    FORMAT = "FORMAT"
    LEXICAL = "LEXICAL"
    PARSE = "PARSE"
    STRUCTURE = "STRUCTURE"
    BOUNDARY = "BOUNDARY"
    COMPATIBILITY = "COMPATIBILITY"


class Severity(_Token):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


def _span(start, end):
    _require((start is None) == (end is None), "Unpaired coordinates")
    if start is not None:
        _require(0 <= start < end, "Invalid byte interval")


def _nullable(x):
    return (x is None, x)


@dataclass(frozen=True)
class BoundaryEvidence(_Record):
    kind: EvidenceKind
    start_byte: Optional[int]
    end_byte_exclusive: Optional[int]
    literal: Optional[str]
    dom_path: Optional[str]
    source_line: Optional[int]

    def __post_init__(self):
        super().__post_init__()
        _span(self.start_byte, self.end_byte_exclusive)
        _require(self.source_line is None or self.source_line > 0, "Invalid source line")

    def sort_key(self):
        return (_nullable(self.start_byte), _nullable(self.end_byte_exclusive), self.kind.value,
                _nullable(self.literal), _nullable(self.dom_path), _nullable(self.source_line))


@dataclass(frozen=True)
class ReportBoundary(_Record):
    scheme: BoundaryScheme
    start_byte: int
    end_byte_exclusive: int
    span_sha256: str

    def __post_init__(self):
        super().__post_init__()
        _span(self.start_byte, self.end_byte_exclusive)
        _require(self.start_byte == 0, "Whole document starts at zero")
        _digest(self.span_sha256)


@dataclass(frozen=True)
class EnumerationIssue(_Record):
    code: IssueCode
    stage: Stage
    severity: Severity
    start_byte: Optional[int]
    end_byte_exclusive: Optional[int]
    dom_path: Optional[str]
    detail_code: Optional[str]

    def __post_init__(self):
        super().__post_init__()
        _span(self.start_byte, self.end_byte_exclusive)
        _require(self.detail_code is None or re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", self.detail_code),
                 "Invalid diagnostic detail tag")

    def sort_key(self):
        return (list(Stage).index(self.stage), _nullable(self.start_byte),
                _nullable(self.end_byte_exclusive), self.code.value, _nullable(self.dom_path),
                _nullable(self.detail_code), self.severity.value)


def _ordered(values):
    return tuple(sorted(set(values), key=lambda x: x.sort_key()))


def _positive_evidence(evidence, family, size, config):
    """Structural checks only. Replaying bytes is necessary to trust evidence."""
    by_kind = {k: [x for x in evidence if x.kind is k] for k in EvidenceKind}
    roles = tuple(x.literal for x in by_kind[EvidenceKind.STATEMENT_ROLE])
    _require(_role_family(roles, config) is family, "Role evidence disagrees")
    expected = {EvidenceKind.ENVELOPE: 2, EvidenceKind.HEAD_PROFILE: 1,
                EvidenceKind.ISSUER_ANCHOR: 1, EvidenceKind.REPORT_TITLE: 1,
                EvidenceKind.REPORT_FIELD_LABEL: 4, EvidenceKind.STATEMENT_HEADER: len(roles),
                EvidenceKind.STATEMENT_ROLE: len(roles), EvidenceKind.CLOSURE: 1}
    _require(all(len(by_kind[k]) == expected.get(k, 0) for k in EvidenceKind),
             "Incomplete positive evidence shape")
    _require(all(x.start_byte is not None for x in evidence), "Missing positive coordinates")
    root, body = by_kind[EvidenceKind.ENVELOPE]
    head = by_kind[EvidenceKind.HEAD_PROFILE][0]
    closure = by_kind[EvidenceKind.CLOSURE][0]
    _require((root.start_byte, root.end_byte_exclusive, root.literal) == (0, size, "html")
             and body.literal == "body" and head.literal == "Excel.Sheet;Microsoft Excel 11;utf-8"
             and closure.end_byte_exclusive == size and closure.literal == "body/html"
             and root.start_byte < head.start_byte < head.end_byte_exclusive <= body.start_byte
             and body.start_byte < closure.start_byte < body.end_byte_exclusive < size,
             "Invalid envelope coordinates")
    _require(tuple(x.literal for x in by_kind[EvidenceKind.REPORT_FIELD_LABEL]) == _FIELDS,
             "Report field labels disagree")
    _require(by_kind[EvidenceKind.REPORT_TITLE][0].literal == "Financial Report"
             and by_kind[EvidenceKind.ISSUER_ANCHOR][0].literal == "issuer-heading",
             "Invalid report anchors")
    _require(all(x.literal == "financial-header-table" for x in by_kind[EvidenceKind.STATEMENT_HEADER]),
             "Header evidence disagrees")
    direct = (by_kind[EvidenceKind.ISSUER_ANCHOR] + by_kind[EvidenceKind.REPORT_TITLE]
              + by_kind[EvidenceKind.REPORT_FIELD_LABEL])
    for h, t in zip(by_kind[EvidenceKind.STATEMENT_HEADER], by_kind[EvidenceKind.STATEMENT_ROLE]):
        direct.extend((h, t))
    end = body.start_byte
    for anchor in direct:
        _require(end <= anchor.start_byte < anchor.end_byte_exclusive <= closure.start_byte,
                 "Overlapping or unordered positive body regions")
        end = anchor.end_byte_exclusive


_STATUS_CODES = {
    Status.EMPTY: {IssueCode.EMPTY_SOURCE},
    Status.UNSUPPORTED: {IssueCode.UNKNOWN_SIGNATURE, IssueCode.UNSUPPORTED_CONTAINER,
                         IssueCode.UNSUPPORTED_ENCODING, IssueCode.UNSUPPORTED_TEMPLATE,
                         IssueCode.EXTERNAL_RESOURCE_REFUSED},
    Status.AMBIGUOUS: {IssueCode.ENCODING_CONFLICT, IssueCode.AMBIGUOUS_REPORT_BOUNDARY,
                       IssueCode.UNASSIGNED_REPORT_REGION, IssueCode.COMPETING_REPORT_ANCHOR,
                       IssueCode.INCOMPLETE_STATEMENT_PAIR, IssueCode.ROLE_CONFLICT},
    Status.MALFORMED: {IssueCode.MALFORMED_MARKUP, IssueCode.PARSER_DIAGNOSTIC,
                       IssueCode.LEXICAL_DOM_MISMATCH},
    Status.RESOURCE_LIMIT: {IssueCode.RESOURCE_LIMIT_EXCEEDED},
}


@dataclass(frozen=True)
class EnumerationInterpretation(_Record):
    document_sha256: str
    size_bytes: int
    enumerator_version: str
    config: EnumerationConfig
    parser_profile: ParserProfile
    format: FormatObservation
    status: Status
    family: Optional[Family]
    boundaries: Tuple[ReportBoundary, ...]
    evidence: Tuple[BoundaryEvidence, ...]
    diagnostics: Tuple[EnumerationIssue, ...]
    config_hash: str = field(init=False)
    parser_profile_hash: str = field(init=False)
    interpretation_fingerprint: str = field(init=False)

    def __post_init__(self):
        super().__post_init__()
        _digest(self.document_sha256)
        _require(self.size_bytes >= 0 and (self.size_bytes == 0) == (self.status is Status.EMPTY), "Empty mismatch")
        _require((self.document_sha256, self.size_bytes) == (self.format.document_sha256, self.format.size_bytes), "Format document mismatch")
        _require(self.config.detector_version == self.format.detector_version and self.config.parser_policy == self.parser_profile.parser_policy, "Policy mismatch")
        _require(len(self.evidence) <= self.config.max_evidence and len(self.diagnostics) <= self.config.max_evidence, "Evidence budget exceeded")
        _require(self.evidence == _ordered(self.evidence) and self.diagnostics == _ordered(self.diagnostics), "Noncanonical evidence or diagnostics")
        for anchor in (*self.evidence, *self.diagnostics):
            _require(anchor.end_byte_exclusive is None or anchor.end_byte_exclusive <= self.size_bytes, "Out-of-range coordinate")
        if self.status is Status.COMPLETE:
            _require(self.family is not None and self.format.format_status is FormatStatus.CONFIRMED_HTML
                     and self.size_bytes <= self.config.max_source_bytes and not any(d.severity is Severity.ERROR for d in self.diagnostics), "Invalid complete result")
            _require(self.boundaries == (ReportBoundary(BoundaryScheme.WHOLE_DOCUMENT_V1, 0, self.size_bytes, self.document_sha256),), "Invalid whole-document mapping")
            _positive_evidence(self.evidence, self.family, self.size_bytes, self.config)
        else:
            _require(not self.boundaries and self.family is None and any(d.severity is Severity.ERROR and d.code in _STATUS_CODES[self.status] for d in self.diagnostics), "Missing failure diagnostic or partial mapping")
        object.__setattr__(self, "config_hash", self.config.config_hash)
        object.__setattr__(self, "parser_profile_hash", self.parser_profile.parser_profile_hash)
        object.__setattr__(self, "interpretation_fingerprint", _sha(self.canonical_payload()))

    def canonical_payload(self):
        # Derived hashes exist before computing fingerprint; do not encode it.
        data = {f.name: getattr(self, f.name) for f in fields(self)
                if f.name != "interpretation_fingerprint"}
        from .formats import _encode
        return _canonical({"type": "EnumerationInterpretationPayload", "version": 1,
                           "data": {k: _encode(v) for k,v in data.items()}})

    @property
    def interpretation_key(self):
        return (self.document_sha256, 1, self.enumerator_version, self.config_hash, self.parser_profile_hash)

    @property
    def proposed_report_refs(self):
        """Untrusted proposals on decoded/caller-built records; replay to verify."""
        return tuple(SourceReportRef(self.document_sha256, i) for i, _ in enumerate(self.boundaries))


@dataclass(frozen=True)
class EnumerationRun(_Record):
    capture: CaptureEvent
    interpretation: EnumerationInterpretation
    runtime_platform: str
    native_diagnostics: Tuple[str, ...]
    native_log_truncated: bool

    def __post_init__(self):
        super().__post_init__()
        _require(self.capture.location.document_sha256 == self.interpretation.document_sha256, "Capture document mismatch")
        _require(len(self.native_diagnostics) <= 32 and all(len(x) <= 512 for x in self.native_diagnostics), "Native log budget exceeded")


class EnumerationConflictError(EnumerationRecordError):
    def __init__(self, message, incoming):
        super().__init__(message)
        self.incoming = incoming


class EnumerationInterpretationCollisionError(EnumerationConflictError):
    pass


class EnumerationMappingConflictError(EnumerationConflictError):
    pass


class EnumerationSourceVerificationError(EnumerationConflictError):
    pass


def assert_enumeration_compatible(existing: EnumerationInterpretation, incoming: EnumerationInterpretation) -> None:
    _require(type(existing) is type(incoming) is EnumerationInterpretation, "Expected interpretations")
    _require(existing.interpretation_key == incoming.interpretation_key, "Different interpretation keys")
    if (existing.interpretation_fingerprint != incoming.interpretation_fingerprint
            or existing.canonical_payload() != incoming.canonical_payload()):
        raise EnumerationInterpretationCollisionError("Same-key interpretation collision", incoming)


def assert_physical_mapping_compatible(established: EnumerationInterpretation, incoming: EnumerationInterpretation) -> None:
    """Pure compatibility, not verification of either record's source evidence."""
    _require(type(established) is type(incoming) is EnumerationInterpretation, "Expected interpretations")
    expected = (BoundaryScheme.WHOLE_DOCUMENT_V1, 0, established.size_bytes, established.document_sha256)
    def witness_map(record):
        return tuple((b.scheme, b.start_byte, b.end_byte_exclusive, b.span_sha256)
                     for b in record.boundaries)
    if ((established.document_sha256, established.size_bytes) != (incoming.document_sha256, incoming.size_bytes)
            or established.status is not Status.COMPLETE or incoming.status is not Status.COMPLETE
            or witness_map(established) != (expected,) or witness_map(incoming) != (expected,)):
        raise EnumerationMappingConflictError("Incompatible physical mapping", incoming)


def _validate_established(established, incoming):
    if established is None:
        return
    _require(type(established) is EnumerationInterpretation, "Expected established interpretation")
    if (established.document_sha256, established.size_bytes) != (incoming.document_sha256, incoming.size_bytes):
        raise EnumerationMappingConflictError("Different established document", incoming)
    if established.interpretation_key == incoming.interpretation_key:
        assert_enumeration_compatible(established, incoming)
    if established.status is Status.COMPLETE:
        assert_physical_mapping_compatible(established, incoming)


def _norm(value):
    return " ".join(value.split())


def _classes(elem):
    return set(elem.get("class", "").split())


def _content(elem):
    return _norm("".join(elem.itertext()))


def _fail(status, code, detail, stage="STRUCTURE", span=None):
    lexical.reject(status, code, stage, detail, span)


def _declarations(nodes):
    """Raw declaration literals in source order; do not scan arbitrary text."""
    declarations = []
    for node in nodes:
        if node.tag == "meta":
            raw_attrs = node.raw_meta_attrs
            # Preserve literal values, not entity-decoded interpretations.
            for key, value in raw_attrs.items():
                if key == "charset":
                    declarations.append(value)
                elif key == "content" and node.attrs.get("http-equiv", "").lower() == "content-type":
                    declarations.extend(re.findall(r"charset\s*=\s*([^;\s]+)", value, re.I))
    if len(declarations) > 256 or any(len(x) > 256 for x in declarations):
        lexical.limited("ENCODING_EVIDENCE")
    return tuple(declarations)


def _envelope(lex, raw):
    nodes = lex.nodes
    roots = [x for x in nodes if x.tag in ("html", "head", "body")]
    if [x.tag for x in roots] != ["html", "head", "body"] or any(x.parent != 0 for x in roots[1:]):
        _fail("AMBIGUOUS", "COMPETING_REPORT_ANCHOR", "ENVELOPE_CARDINALITY")
    head = roots[1]
    body = roots[2]
    children = [x for x in nodes if x.parent == 0]
    if children != [head, body]:
        _fail("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "ROOT_CHILDREN")
    return head, body


def _header_span(raw: Optional[str], maximum: int) -> int:
    if raw is None:
        return 1
    if len(raw) <= len(str(maximum)) and re.fullmatch(r"0|[1-9][0-9]*", raw):
        return int(raw)
    return -1


def _equity_header_continuation(rows, role: str) -> bool:
    """Prove that the empty physical row is filled by the equity header's row spans."""
    empty = [index for index, row in enumerate(rows) if not len(row)]
    if len(empty) != 1 or role not in _ARCHIVE_EQUITY_ROLES or len(rows[0]) != 1:
        return False
    index = empty[0]
    stub = rows[0][0]
    depth = index + 1
    if (index < 2 or depth >= len(rows) or rows[index].attrib or _content(rows[index])
            or stub.get("colspan") != "3" or stub.get("rowspan") != str(depth) or _content(stub)
            or len(rows[depth]) != 2 or "taxonomy-context-cell" not in _classes(rows[depth][1])):
        return False

    # These cells remain in the original row numbering. Zero colspan is the
    # export's explicit one-slot dimensional leaf.
    headers = rows[1:index]
    limit = sum(map(len, headers))
    dimensions = {"taxonomy-dimensional-header-cell", "taxonomy-dimensional-header-abstract-cell"}
    width = sum(max(1, _header_span(cell.get("colspan"), limit)) for cell in headers[0])
    if not 0 < width <= limit:
        return False
    occupied_until = [1] * width
    for level, row in enumerate(rows[1:depth], 1):
        slot = 0
        for cell in row:
            while slot < width and occupied_until[slot] > level:
                slot += 1
            tokens = _classes(cell)
            columns = _header_span(cell.get("colspan"), width)
            height = _header_span(cell.get("rowspan"), depth)
            stop = slot + max(1, columns)
            if (len(tokens & dimensions) != 1 or "taxonomy-context-value" in tokens
                    or columns < 0 or height < 1 or stop > width or level + height > depth
                    or any(end > level for end in occupied_until[slot:stop])):
                return False
            occupied_until[slot:stop] = [level + height] * (stop - slot)
            slot = stop
        if any(end <= level for end in occupied_until):
            return False
    return True


def _statement_regions(direct, config):
    """Return the physical statement tables, validating public-export wrappers."""
    outer = direct[6:]
    if config.adapter_id == _HISTORICAL_ADAPTER and outer and outer[0].tag == "h1":
        if (len(outer) < 2 or outer[1].tag != "p" or len(outer[0]) or len(outer[1])
                or dict(outer[0].attrib) != {"style": "font-size: medium"} or outer[1].attrib
                or _content(outer[0]) != "General Information About Financial Statements"
                or not _content(outer[1])):
            _fail("AMBIGUOUS", "COMPETING_REPORT_ANCHOR", "HISTORICAL_NOTE")
        return outer[2:]
    if config.adapter_id != _WEB_EXPORT_ADAPTER:
        return outer
    if not outer or len(outer) % 6:
        _fail("AMBIGUOUS", "INCOMPLETE_STATEMENT_PAIR", "EXPORT_WRAPPERS")
    tables = []
    for index in range(0, len(outer), 6):
        wrapper, before, after, divider, first, second = outer[index:index + 6]
        if ([elem.tag for elem in outer[index:index + 6]] != ["div", "br", "br", "div", "br", "br"]
                or wrapper.attrib or (wrapper.text or "").strip()
                or [elem.tag for elem in wrapper] != ["table", "table"]
                or any((elem.tail or "").strip() for elem in wrapper)
                or any(elem.attrib or len(elem) for elem in (before, after, first, second))
                or len(divider) or not re.fullmatch(r"-+", _content(divider))
                or dict(divider.attrib) != {"style": "margin: 10px 0; text-align: center; font-weight: bold;"}):
            _fail("AMBIGUOUS", "INCOMPLETE_STATEMENT_PAIR", "EXPORT_WRAPPER_SHAPE")
        tables.extend(wrapper)
    return tables


def _structure(raw, lex, elems, indexes, config):
    web_export = config.adapter_id == _WEB_EXPORT_ADAPTER
    archive_profile = config.adapter_id in _ARCHIVE_ADAPTERS or web_export
    role_pattern = (_REMEDIATION_ROLE if config.adapter_id in _EXTENDED_ADAPTERS
                    else _ARCHIVE_ROLE if archive_profile else _ROLE)
    root = elems[0]
    head, body = root.find("head"), root.find("body")
    if list(root) != [head, body] or head is None or body is None:
        _fail("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "ROOT_CHILDREN")
    meta = [x for x in head if isinstance(x.tag, str)]
    if web_export:
        if (len(head) != 6 or head[-1].tag != "style" or head[-1].attrib
                or _content(head[-1]) != lexical._EXPORT_STYLE):
            _fail("UNSUPPORTED", "UNSUPPORTED_TEMPLATE", "EXPORT_STYLE")
        meta = meta[:-1]
    if ([x.tag for x in meta] != ["meta", "meta", "meta", "title"]
            or len(lex.comments) != 1 or len(head) != (6 if web_export else 5)
            or not isinstance(head[4], etree._Comment)
            or any(len(x) for x in meta) or meta[0].get("http-equiv", "").lower() != "content-type"
            or meta[0].get("content", "").lower().rstrip(";").strip() != "text/html"
            or meta[0].get("charset", "").lower() != "utf-8"
            or (meta[1].get("name"), meta[1].get("content")) != ("ProgId", "Excel.Sheet")
            or (meta[2].get("name"), meta[2].get("content")) != ("Generator", "Microsoft Excel 11")
            or not _content(meta[3])):
        _fail("UNSUPPORTED", "UNSUPPORTED_TEMPLATE", "HEAD_PROFILE")
    # No meta refresh, resource URI, extra attributes or unexpected head content.
    if (set(meta[0].attrib) != {"http-equiv", "content", "charset"}
            or any(set(m.attrib) != {"name", "content"} for m in meta[1:3])
            or meta[3].attrib):
        _fail("UNSUPPORTED", "UNSUPPORTED_TEMPLATE", "HEAD_ATTRIBUTES")
    direct = list(body)
    if len(direct) < 6 or [x.tag for x in direct[:6]] != ["h1", "h1", "div", "div", "div", "div"]:
        _fail("UNSUPPORTED", "UNSUPPORTED_TEMPLATE", "REPORT_HEADER")
    if (head.attrib or body.attrib or any(set(x.attrib) - {"style"} for x in direct[:2])
            or any(x.attrib for x in direct[2:6]) or any(len(x) for x in direct[:6])
            or not _content(direct[0]) or _content(direct[1]) != "Financial Report"):
        _fail("UNSUPPORTED", "UNSUPPORTED_TEMPLATE", "REPORT_HEADER")
    for elem, label in zip(direct[2:6], _FIELDS):
        text = _content(elem)
        if not text.startswith(label + ":") or not text[len(label)+1:].strip():
            _fail("AMBIGUOUS", "AMBIGUOUS_REPORT_BOUNDARY", "REPORT_FIELD")
    historical_note = (config.adapter_id == _HISTORICAL_ADAPTER and len(direct) > 6
                       and direct[6].tag == "h1")
    headings = direct[:2] + (direct[6:7] if historical_note else [])
    if [x for x in elems if x.tag == "h1"] != headings:
        _fail("AMBIGUOUS", "COMPETING_REPORT_ANCHOR", "EXTRA_HEADING")
    # Match complete and split report-level cues in descendant text. A bounded
    # prefix per node avoids repeatedly joining the entire statement subtree.
    prefixes = {}
    for elem in reversed(elems):
        value = (elem.text or "")[:256]
        for child in elem:
            if len(value) >= 256:
                break
            value += prefixes.get(child, "")[:256-len(value)]
            value += (child.tail or "")[:max(0,256-len(value))]
        prefixes[elem] = value
        if elem in direct[:6] or elem.tag in ("html", "head", "body", "table", "tbody", "tr"):
            continue
        text = _norm(value)
        if text == "Financial Report" or any(text.startswith(label + ":") for label in _FIELDS):
            node = lex.nodes[indexes[elem]]
            _fail("AMBIGUOUS", "COMPETING_REPORT_ANCHOR", "EMBEDDED_REPORT_HEADER", span=(node.start,node.end))
    outer = _statement_regions(direct, config)
    if not outer or len(outer) % 2 or any(x.tag != "table" for x in outer):
        _fail("AMBIGUOUS", "INCOMPLETE_STATEMENT_PAIR", "BODY_REGIONS")
    if len(outer) > config.max_outer_tables:
        lexical.limited("DOM_OUTER_TABLES")
    outer_set = set(outer)
    roles = []
    for h, t in zip(outer[::2], outer[1::2]):
        hc, tc = _classes(h), _classes(t)
        if "financial-header-table" not in hc or "financial-table" in hc or "financial-table" not in tc or "financial-header-table" in tc:
            _fail("AMBIGUOUS", "INCOMPLETE_STATEMENT_PAIR", "PAIR_CLASSES")
        header_rows = h.xpath("./tbody/tr")
        if ([x.tag for x in h] != ["tbody"] or [x.tag for x in h[0]] != ["tr", "tr"]
                or len(header_rows) != 2 or any([x.tag for x in row] != ["td", "td"] for row in header_rows)
                or [_content(row[0]) for row in header_rows] != ["Presentation Currency", "Nature of Financial Statements"]
                or any(x.tag == "table" for x in h.iterdescendants())):
            _fail("AMBIGUOUS", "INCOMPLETE_STATEMENT_PAIR", "HEADER_ROWS")
        r = [c[4:] for c in tc if c.startswith("tbl_") and role_pattern.fullmatch(c[4:])]
        if len(r) != 1 or len([c for c in tc if c.startswith("tbl_")]) != 1:
            _fail("AMBIGUOUS", "ROLE_CONFLICT", "STATEMENT_ROLE")
        role = r[0]
        rows = t.xpath("./tbody/tr")
        if [x.tag for x in t] != ["tbody"] or not rows or any(x.tag != "tr" for x in t[0]) or not any(any(re.fullmatch(re.escape(role) + r"-row-\d+", c) for c in _classes(row)) for row in rows):
            _fail("AMBIGUOUS", "INCOMPLETE_STATEMENT_PAIR", "STATEMENT_ROWS")
        if (any(cell.tag != "td" for row in rows for cell in row)
                or (any(not len(row) for row in rows)
                    and not (archive_profile and _equity_header_continuation(rows, role)))):
            _fail("AMBIGUOUS", "INCOMPLETE_STATEMENT_PAIR", "ROW_CELLS")
        role_set = set()
        for elem in t.iter():
            for token in elem.get("class", "").split():
                if _ROLE_LIKE.search(token) and not role_pattern.search(token):
                    _fail("AMBIGUOUS", "ROLE_CONFLICT", "UNKNOWN_ROLE_TOKEN")
                for match in role_pattern.finditer(token):
                    if not re.fullmatch(r"(?:tbl_)?" + re.escape(match[0]) + r"(?:-(?:row|typed-dimension-btn)-\d+)?", token):
                        _fail("AMBIGUOUS", "ROLE_CONFLICT", "ROLE_TOKEN_SYNTAX")
                    if token.startswith("tbl_") and elem is not t:
                        _fail("AMBIGUOUS", "ROLE_CONFLICT", "NESTED_ROLE_TABLE")
                    role_set.add(match[0])
        if role_set != {role} or any(_ROLE_LIKE.search(x.get("class", "")) for x in h.iter()):
            _fail("AMBIGUOUS", "ROLE_CONFLICT", "FOREIGN_ROLE")
        roles.append(role)
    for elem in elems:
        if elem.tag == "table" and elem not in outer_set:
            nearest = next(elem.iterancestors("table"), None)
            if ("taxonomy-title-panel" not in _classes(elem)
                    or _classes(elem) & {"financial-table", "financial-header-table"}
                    or nearest not in outer_set or "financial-table" not in _classes(nearest)
                    or [x.tag for x in elem] != ["tbody"]
                    or not len(elem[0]) or any(not len(row) for row in elem[0])):
                node = lex.nodes[indexes[elem]]
                _fail("AMBIGUOUS", "UNASSIGNED_REPORT_REGION", "NESTED_TABLE", span=(node.start,node.end))
        if _classes(elem) & {"financial-table", "financial-header-table"} and elem not in outer_set:
            _fail("AMBIGUOUS", "COMPETING_REPORT_ANCHOR", "NESTED_FINANCIAL_CONTAINER")
    if config.adapter_id == _ARCHIVE_ADAPTER and tuple(roles) == _FINANCE_ROLES:
        _fail("UNSUPPORTED", "UNSUPPORTED_TEMPLATE", "FINANCE_ROLE_SEQUENCE")
    family = _role_family(tuple(roles), config)
    if family is None or (historical_note and tuple(roles) not in _HISTORICAL_FAMILIES):
        _fail("AMBIGUOUS", "ROLE_CONFLICT", "ROLE_SEQUENCE")
    evidence = []
    def add(kind, elem, literal):
        if len(evidence) >= config.max_evidence:
            lexical.limited("EVIDENCE")
        node = lex.nodes[indexes[elem]]
        evidence.append(BoundaryEvidence(kind, node.start, node.end, literal,
                                         elem.getroottree().getpath(elem), None))
    add(EvidenceKind.ENVELOPE, root, "html")
    add(EvidenceKind.ENVELOPE, body, "body")
    add(EvidenceKind.HEAD_PROFILE, head, "Excel.Sheet;Microsoft Excel 11;utf-8")
    add(EvidenceKind.ISSUER_ANCHOR, direct[0], "issuer-heading")
    add(EvidenceKind.REPORT_TITLE, direct[1], "Financial Report")
    for label, elem in zip(_FIELDS, direct[2:6]):
        add(EvidenceKind.REPORT_FIELD_LABEL, elem, label)
    for role, h, t in zip(roles, outer[::2], outer[1::2]):
        add(EvidenceKind.STATEMENT_HEADER, h, "financial-header-table")
        add(EvidenceKind.STATEMENT_ROLE, t, role)
    if len(evidence) >= config.max_evidence:
        lexical.limited("EVIDENCE")
    evidence.append(BoundaryEvidence(EvidenceKind.CLOSURE, lex.closure, len(raw), "body/html", None, None))
    return family, _ordered(evidence)


def _native_log(parser):
    if parser is None:
        return (), False
    log = parser.error_log
    entries = []
    truncated = len(log) > 32
    for entry in islice(log, 32):
        message = str(entry).strip() or "Native parser diagnostic"
        truncated = truncated or len(message) > 512
        entries.append(message[:512])
    return tuple(entries), truncated


def enumerate_source(source: IngestedSource, *, config: EnumerationConfig = EnumerationConfig(),
                     established: Optional[EnumerationInterpretation] = None) -> EnumerationRun:
    """Revalidate bytes, derive local proposals only after complete proof.

    ``established`` must be a previously source-verified record retained by the
    caller. Its absence does not prove no previous mapping exists.
    """
    _require(type(source) is IngestedSource and type(config) is EnumerationConfig, "Invalid enumeration input")
    IngestedSource(source.document, source.capture, source.raw_bytes)
    _require(established is None or type(established) is EnumerationInterpretation, "Invalid established interpretation")
    raw = source.raw_bytes
    fmt = observe_format(raw)
    profile = ParserProfile.current()
    parser = None
    family, boundaries, evidence, issues = None, (), (), ()
    try:
        if not raw:
            _fail("EMPTY", "EMPTY_SOURCE", "EMPTY_BYTES", "FORMAT")
        if len(raw) > config.max_source_bytes:
            _fail("RESOURCE_LIMIT", "RESOURCE_LIMIT_EXCEEDED", "SOURCE_BYTES", "FORMAT")
        if fmt.signature is Signature.CONFLICT:
            _fail("AMBIGUOUS", "ENCODING_CONFLICT", "SIGNATURE_BOM_CONFLICT", "FORMAT")
        if fmt.bom is not BOM.NONE:
            _fail("UNSUPPORTED", "UNSUPPORTED_ENCODING", "BOM", "FORMAT")
        if fmt.signature in (Signature.OLE_MAGIC, Signature.ZIP_MAGIC):
            _fail("UNSUPPORTED", "UNSUPPORTED_CONTAINER", "CONTAINER_SIGNATURE", "FORMAT")
        if fmt.signature is not Signature.HTML_PREFIX:
            _fail("UNSUPPORTED", "UNKNOWN_SIGNATURE", "UNSUPPORTED_SIGNATURE", "FORMAT")
        def check_head_encoding(nodes):
            nonlocal fmt
            declarations = _declarations(nodes)
            if any(not x.strip() for x in declarations):
                _fail("UNSUPPORTED", "UNSUPPORTED_ENCODING", "EMPTY_DECLARATION", "FORMAT")
            fmt = replace(fmt, encoding_declarations=declarations)
            if len({x.lower() for x in declarations}) > 1:
                fmt = replace(fmt, format_status=FormatStatus.AMBIGUOUS)
                _fail("AMBIGUOUS", "ENCODING_CONFLICT", "DECLARATIONS", "FORMAT")
            if not declarations or any(x.lower() != "utf-8" for x in declarations):
                _fail("UNSUPPORTED", "UNSUPPORTED_ENCODING", "DECLARATION", "FORMAT")
        try:
            lex = lexical.scan(raw, config, check_head_encoding)
        except UnicodeError as exc:
            raise lexical.AdmissionFailure("MALFORMED", "MALFORMED_MARKUP", "LEXICAL", "INVALID_UTF8") from exc
        _envelope(lex, raw)
        parser = lexical.restricted_parser()
        try:
            root = etree.fromstring(raw, parser)
        except lexical.ExternalResourceRefused as exc:
            raise lexical.AdmissionFailure("UNSUPPORTED", "EXTERNAL_RESOURCE_REFUSED", "PARSE", "RESOLVER") from exc
        except etree.XMLSyntaxError as exc:
            resource = any(x.type_name in ("ERR_RESOURCE_LIMIT", "ERR_NO_MEMORY") for x in parser.error_log)
            raise lexical.AdmissionFailure("RESOURCE_LIMIT" if resource else "MALFORMED",
                                           "RESOURCE_LIMIT_EXCEEDED" if resource else "PARSER_DIAGNOSTIC", "PARSE", "NATIVE_PARSER") from exc
        if parser.error_log or root is None:
            if any(x.type_name in ("ERR_RESOURCE_LIMIT", "ERR_NO_MEMORY") for x in parser.error_log):
                _fail("RESOURCE_LIMIT", "RESOURCE_LIMIT_EXCEEDED", "NATIVE_PARSER", "PARSE")
            _fail("MALFORMED", "PARSER_DIAGNOSTIC", "NATIVE_PARSER", "PARSE")
        if (root.getroottree().docinfo.encoding or "").lower() != "utf-8":
            _fail("MALFORMED", "LEXICAL_DOM_MISMATCH", "PARSER_ENCODING", "PARSE")
        elems, indexes = lexical.corroborate(root, lex, config)
        fmt = replace(fmt, selected_encoding="utf-8", format_status=FormatStatus.CONFIRMED_HTML)
        family, evidence = _structure(raw, lex, elems, indexes, config)
        status = Status.COMPLETE
        boundaries = (ReportBoundary(BoundaryScheme.WHOLE_DOCUMENT_V1, 0, len(raw), fmt.document_sha256),)
    except lexical.AdmissionFailure as failure:
        status = Status(failure.status)
        start, end = failure.span or (None, None)
        issues = (EnumerationIssue(IssueCode(failure.code), Stage(failure.stage), Severity.ERROR,
                                   start, end, None, failure.detail),)
        if start is not None and status is Status.AMBIGUOUS:
            kind = EvidenceKind.COMPETING_ANCHOR if failure.code == "COMPETING_REPORT_ANCHOR" else EvidenceKind.UNASSIGNED_REGION
            evidence = (BoundaryEvidence(kind, start, end, None, None, None),)
    result = EnumerationInterpretation(fmt.document_sha256, len(raw), "enumeration-v2", config,
                                       profile, fmt, status, family, boundaries, evidence, issues)
    _validate_established(established, result)
    logs, truncated = _native_log(parser)
    return EnumerationRun(source.capture, result, platform.system(), logs, truncated)


def _enumerate_archive(source: IngestedSource) -> EnumerationRun:
    """Preserve v3 identities and retry only potential historical templates."""
    original = enumerate_source(source, config=_REMEDIATION_CONFIG)
    if any(issue.detail_code in ("ROLE_SEQUENCE", "UNAPPROVED_TAG")
           for issue in original.interpretation.diagnostics):
        historical = enumerate_source(source, config=_HISTORICAL_CONFIG)
        if historical.interpretation.status is Status.COMPLETE:
            return historical
    return original


def verify_source_interpretation(source: IngestedSource, candidate: EnumerationInterpretation,
                                 *, established: Optional[EnumerationInterpretation] = None) -> EnumerationRun:
    """Replay the source under the actual profile; never trust a serialized proof.

    Cross-profile verification requires reproducing that profile, or generating
    a new local interpretation and explicitly checking the established mapping.
    A valid JSON fingerprint alone is not source verification.
    """
    _require(type(candidate) is EnumerationInterpretation, "Expected candidate interpretation")
    run = enumerate_source(source, config=candidate.config)
    if (run.interpretation.interpretation_key != candidate.interpretation_key
            or run.interpretation.size_bytes != candidate.size_bytes):
        raise EnumerationSourceVerificationError("Source or runtime profile does not match", candidate)
    try:
        assert_enumeration_compatible(candidate, run.interpretation)
    except EnumerationInterpretationCollisionError as exc:
        raise EnumerationSourceVerificationError("Source replay disagrees with candidate", candidate) from exc
    _validate_established(established, run.interpretation)
    return run
