"""Internal evidence-first metadata records (Phase 2B.3B).

Structural validity never establishes source authority. Physical identity is
separate from versioned interpretations and capture provenance.
"""
from dataclasses import dataclass, field, fields
from datetime import date, datetime
from enum import Enum
from functools import lru_cache
from hashlib import sha256
import json
from io import StringIO
import re
from typing import Optional, Tuple, Union, get_args, get_origin, get_type_hints
import unicodedata
from uuid import UUID

from .capture import CaptureEvent
from .models import (Evidence, EvidenceKind, ReportMetadata, ResolutionStatus,
                     Scope, SnapshotCollisionError, SourceLocation, assert_snapshot_compatible)
from .enumeration import (EnumerationInterpretation, FAMILIES, Status, _ARCHIVE_FAMILIES,
                          _ARCHIVE_QUALIFIED_ROLES, _COMPARATIVE_BALANCE_ROLES, _FINANCE_ROLES, _LEGACY_QUALIFIED_ROLES,
                          _HISTORICAL_FAMILIES, _REMEDIATION_FAMILIES,
                          verify_source_interpretation)
from .source import IngestedSource

Digest = str
SnapshotKey = Tuple[str, str, str, str, str]
EnumerationKey = Tuple[str, int, str, str, str]
SCHEMA = 'metadata-schema-v1'
EXTRACTOR = 'metadata-extractor-v1'
MAX_WIRE = 4194304
MAX_RUN_WIRE = 8388608
SPACE = ' \t\r\n\f'


class MetadataRecordError(ValueError):
    """Malformed, inconsistent, or out-of-budget metadata record."""


class _Conflict(ValueError):
    def __init__(self, message, existing=None, incoming=None, *, reason=None):
        super().__init__(message)
        self.existing, self.incoming = existing, incoming
        # Resolve at construction time, after the diagnostic enums/record
        # have been defined. A failed proof never becomes an interpretation.
        if type(self) is MetadataCollisionError:
            expected = (ReasonCode.SAME_KEY_COLLISION,)
        elif type(self) is StatementMappingConflictError:
            expected = (ReasonCode.MAPPING_CHANGED,)
        else:
            expected = (ReasonCode.INVALID_SOURCE_PROOF, ReasonCode.SOURCE_MISMATCH,
                        ReasonCode.PROFILE_MISMATCH)
        reason = expected[0] if reason is None else reason
        _require(type(reason) is ReasonCode and reason in expected,
                 'Exception diagnostic reason mismatch')
        code, severity, stage = _ISSUE_RULES[reason]
        self.diagnostic = MetadataIssue(code, stage, severity, EvidenceScope.REPORT,
                                        None, 'extraction', (), None, reason)


class MetadataCollisionError(_Conflict):
    pass


class StatementMappingConflictError(_Conflict):
    pass


class MetadataSourceVerificationError(_Conflict):
    pass


class _Token(str, Enum):
    pass


def _require(condition, message):
    if not condition:
        raise MetadataRecordError(message)


def _digest(value):
    _require(type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value),
             'Invalid digest')


def _nonnegative(value):
    _require(type(value) is int and value >= 0, 'Expected nonnegative int')


def _utf8_size(value, limit=None):
    _require(type(value) is str, 'Expected string')
    if limit is not None and len(value) > limit:
        raise _Budget(ReasonCode.LIMIT_LITERAL)
    size = 0
    try:
        for start in range(0, len(value), 4096):
            size += len(value[start:start + 4096].encode('utf-8', 'strict'))
            if limit is not None and size > limit:
                raise _Budget(ReasonCode.LIMIT_LITERAL)
    except UnicodeError as exc:
        raise MetadataRecordError('Invalid Unicode scalar string') from exc
    return size


def _text(value):
    _utf8_size(value)


def _literal(value, limit=4096):
    if value is not None:
        _utf8_size(value, limit)


def _name_valid(value):
    return (type(value) is str and bool(value.strip(SPACE)) and value not in ('.', '..')
            and not any(c in '/\\:' or unicodedata.category(c) in ('Cc', 'Cs') for c in value))


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'Duplicate JSON key')
        result[key] = value
    return result


def _nonfinite(_value):
    raise MetadataRecordError('Nonfinite JSON number')


def _preflight(raw, maximum):
    """Bound UTF-8 wire bytes and structural depth before JSON allocation."""
    _require(type(raw) is str, 'Expected JSON text')
    _require(len(raw) <= maximum, 'JSON wire limit exceeded')
    # Encode only bounded chunks: no full temporary UTF-8 copy of the wire.
    if not raw.isascii():
        size = 0
        for start in range(0, len(raw), 4096):
            try:
                size += len(raw[start:start + 4096].encode('utf-8', 'strict'))
            except UnicodeError as exc:
                raise MetadataRecordError('Invalid Unicode scalar string') from exc
            _require(size <= maximum, 'JSON wire limit exceeded')
    stack = []
    quoted = escaped = False
    for char in raw:
        if quoted:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in '[{':
            stack.append(char)
            _require(len(stack) <= 64, 'JSON nesting limit exceeded')
        elif char in ']}':
            _require(bool(stack) and stack.pop() == ('[' if char == ']' else '{'),
                     'Invalid JSON nesting')
    _require(not stack and not quoted, 'Incomplete JSON')


def _integer(token):
    # Explicitly bound expensive integer conversion even on runtimes without
    # CPython's default decimal conversion guard. Valid source coordinates,
    # sizes and accounting metadata never require thousands of digits.
    _require(len(token.lstrip('-')) <= 4300, 'Excessive JSON integer token')
    return int(token)


def _read(raw, maximum=MAX_WIRE):
    _preflight(raw, maximum)
    value = json.loads(raw, object_pairs_hook=_unique, parse_constant=_nonfinite,
                       parse_float=_nonfinite, parse_int=_integer)

    def scalars(obj):
        if type(obj) is str:
            _text(obj)
        elif type(obj) is dict:
            for k, v in obj.items():
                _text(k)
                scalars(v)
        elif type(obj) is list:
            for v in obj:
                scalars(v)
    scalars(value)
    return value


@dataclass(frozen=True)
class _LegacyProjection:
    """Lazy flat accepted-model data (not a new wire record)."""
    value: object


def _canonical(value, maximum=MAX_WIRE, *, count_only=False):
    """Stream exact ASCII JSON; never expand a whole nested record tree first.

    Large strings are escaped in bounded chunks, including legacy capture
    provenance. Only the admitted output is retained. This is not an OS cap.
    """
    out = None if count_only else StringIO()
    size = 0

    def emit(part):
        nonlocal size
        size += len(part)
        if size > maximum:
            raise _Budget(ReasonCode.LIMIT_CANONICAL_BYTES)
        if out is not None:
            out.write(part)

    def string(text):
        emit('"')
        for start in range(0, len(text), 4096):
            chunk = text[start:start + 4096]
            _text(chunk)
            emit(json.encoder.encode_basestring_ascii(chunk)[1:-1])
        emit('"')

    def visit(obj, legacy=False, depth=0):
        if isinstance(obj, _LegacyProjection):
            visit(obj.value, True, depth)
            return
        if legacy and hasattr(type(obj), '__dataclass_fields__'):
            obj = {f.name: getattr(obj, f.name) for f in fields(obj)}
        else:
            obj = _encode(obj)
        if isinstance(obj, _LegacyProjection):
            visit(obj, legacy, depth)
        elif type(obj) is dict:
            _require(depth < 64, 'JSON nesting limit exceeded')
            emit('{')
            for index, key in enumerate(sorted(obj)):
                if index:
                    emit(',')
                string(key)
                emit(':')
                visit(obj[key], legacy, depth + 1)
            emit('}')
        elif type(obj) in (tuple, list):
            _require(depth < 64, 'JSON nesting limit exceeded')
            emit('[')
            for index, child in enumerate(obj):
                if index:
                    emit(',')
                visit(child, legacy, depth + 1)
            emit(']')
        elif type(obj) is str:
            string(obj)
        elif obj is None:
            emit('null')
        elif type(obj) is bool:
            emit('true' if obj else 'false')
        elif type(obj) is int:
            emit(str(obj))
        else:
            raise MetadataRecordError('Unsupported canonical scalar')

    visit(value)
    return size if count_only else out.getvalue()



class _ProjectedSize:
    """Exact sizes of disjoint materialized JSON fragments, a lower bound.

    Saturate rather than fail early: acquisition/count and issue limits have
    precedence over the final canonical-size stage. Do not estimate unbuilt
    fields, and never use projection to accept a record. Final full envelope
    is independently measured including the derived fingerprint.
    """
    def __init__(self, limit):
        self.limit = limit
        self.size = 0
        self.counts = {}

    def append(self, name, fragment):
        # Array brackets are counted by the owning record skeleton.
        n = self.counts.get(name, 0)
        self.counts[name] = n + 1
        if n:
            self.size = min(self.limit + 1, self.size + 1)
        self.add(fragment)

    def add(self, *fragments):
        for fragment in fragments:
            if self.size > self.limit:
                return
            try:
                self.size += _canonical(fragment, self.limit-self.size, count_only=True)
            except _Budget:
                self.size = self.limit+1

    def check(self):
        if self.size > self.limit:
            raise _Budget(ReasonCode.LIMIT_CANONICAL_BYTES)

def _envelope(name, data):
    return {'type': name, 'version': 1, 'data': data}


def _hash(value):
    return sha256(_canonical(value).encode('ascii')).hexdigest()


def _encode(value):
    # Shallow projection only. _canonical traverses sequences and records
    # incrementally, including flat legacy data nested inside legacy envelopes.
    if isinstance(value, _Record):
        return value._envelope()
    if isinstance(value, Enum):
        return value.value
    if type(value) in (date, datetime):
        return value.isoformat()
    if type(value) is UUID:
        return str(value)
    if type(value) in (Evidence, ReportMetadata, SourceLocation):
        return {'type': type(value).__name__, 'version': value._json_version,
                'data': _LegacyProjection(value)}
    if type(value) is CaptureEvent:
        return _envelope('CaptureEvent', {f.name: getattr(value, f.name)
                                          for f in fields(value)})
    return value


@lru_cache(maxsize=16)
def _hints(cls):
    return get_type_hints(cls)


def _accepted_shape(obj, cls, *, envelope=True):
    """Validate legacy wire shape without changing accepted reader APIs."""
    if envelope:
        version = 1 if cls is CaptureEvent else cls._json_version
        _require(type(obj) is dict and set(obj) == {'type', 'version', 'data'}
                 and obj['type'] == cls.__name__ and type(obj['version']) is int
                 and obj['version'] == version, 'Invalid accepted nested envelope')
        obj = obj['data']
    _require(type(obj) is dict and set(obj) == {f.name for f in fields(cls)},
             'Invalid accepted nested fields')

    def check(value, hint, nested=False):
        origin, args = get_origin(hint), get_args(hint)
        if origin is Union and type(None) in args:
            if value is not None:
                check(value, next(x for x in args if x is not type(None)), nested)
        elif origin is tuple:
            _require(type(value) is list, 'Invalid accepted nested array')
            if len(args) == 2 and args[1] is Ellipsis:
                for item in value:
                    check(item, args[0], nested)
            else:
                _require(len(value) == len(args), 'Invalid accepted fixed tuple')
                for item, subtype in zip(value, args):
                    check(item, subtype, nested)
        elif hasattr(hint, '__dataclass_fields__'):
            _accepted_shape(value, hint, envelope=nested)
        elif isinstance(hint, type) and issubclass(hint, Enum):
            _require(type(value) is str, 'Invalid accepted enum scalar')
            hint(value)
        elif hint in (date, datetime, UUID):
            _require(type(value) is str, 'Invalid accepted date/UUID scalar')
            if hint is UUID:
                UUID(value)
            else:
                hint.fromisoformat(value)
        else:
            _require(type(value) is hint, 'Invalid accepted scalar')
            if hint is str:
                _text(value)

    hints = _hints(cls)
    for name, value in obj.items():
        check(value, hints[name], cls is CaptureEvent)


def _typed(value, hint, decode=False):
    origin, args = get_origin(hint), get_args(hint)
    if origin is Union and type(None) in args:
        return None if value is None else _typed(value, next(x for x in args if x is not type(None)), decode)
    if origin is tuple:
        _require(type(value) is (list if decode else tuple), 'Expected tuple/array')
        _require(len(value) <= 1024, 'Array limit exceeded')
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_typed(x, args[0], decode) for x in value)
        _require(len(value) == len(args), 'Invalid fixed tuple length')
        return tuple(_typed(x, t, decode) for x, t in zip(value, args))
    if isinstance(hint, type) and issubclass(hint, _Record):
        if decode:
            return hint._decode(value)
        _require(type(value) is hint, 'Wrong nested record type')
        return value
    if isinstance(hint, type) and issubclass(hint, Enum):
        if decode:
            _require(type(value) is str, 'Expected enum string')
            return hint(value)
        _require(type(value) is hint, 'Wrong enum type')
        return value
    if hint is date and decode:
        _require(type(value) is str and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value), 'Invalid date encoding')
        parsed = date.fromisoformat(value)
        _require(parsed.isoformat() == value, 'Noncanonical date')
        return parsed
    if hint in (Evidence, ReportMetadata, CaptureEvent) and decode:
        _accepted_shape(value, hint)
        text = _canonical(value, MAX_RUN_WIRE if hint is CaptureEvent else MAX_WIRE)
        try:
            parsed = hint.from_json(text)
        except OverflowError as exc:
            # Legacy UTC normalization can overflow at the representable
            # calendar boundary even for a syntactically valid timestamp.
            raise MetadataRecordError('Accepted nested datetime out of range') from exc
        _require(_canonical(_encode(parsed), MAX_RUN_WIRE) == text, 'Noncanonical accepted nested record')
        return parsed
    _require(type(value) is hint, 'Wrong scalar or accepted record type')
    if hint is str:
        _text(value)
    return value


class _Record:
    def __post_init__(self):
        for item in fields(self):
            if item.init:
                _typed(getattr(self, item.name), _hints(type(self))[item.name])

    def _data(self, exclude=None):
        return {f.name: getattr(self, f.name) for f in fields(self) if f.name != exclude}

    def _envelope(self):
        return _envelope(type(self).__name__, self._data())

    def _fingerprint(self, exclude):
        return _hash(_envelope(type(self).__name__ + 'Payload', self._data(exclude)))

    def to_json(self):
        return _canonical(self._envelope(), MAX_RUN_WIRE if type(self).__name__ == 'MetadataRun' else MAX_WIRE)

    @classmethod
    def _decode(cls, obj):
        _require(type(obj) is dict and set(obj) == {'type', 'version', 'data'} and
                 obj['type'] == cls.__name__ and type(obj['version']) is int and obj['version'] == 1,
                 'Invalid metadata envelope')
        data = obj['data']
        _require(type(data) is dict and set(data) == {f.name for f in fields(cls)}, 'Invalid metadata fields')
        # Admission before nested construction. Cardinalities are properties
        # of owning record fields, not a generic array-size guess.
        limits = {'observations': 1024, 'statements': 16, 'issues': 256,
                  'contexts': 256, 'native_notes': 32, 'attempt_issues': 1,
                  'report_decisions': 40, 'decisions': 8 if cls.__name__ == 'StatementContext' else 13}
        for name, limit in limits.items():
            if name in data:
                _require(type(data[name]) is list and len(data[name]) <= limit,
                         'Nested array budget exceeded: ' + name)
        record = cls(**{f.name: _typed(data[f.name], _hints(cls)[f.name], True) for f in fields(cls) if f.init})
        maximum = MAX_RUN_WIRE if cls.__name__ == 'MetadataRun' else MAX_WIRE
        _require(_canonical(record._envelope(), maximum) == _canonical(obj, maximum),
                 'Noncanonical nested values or derived fingerprint mismatch')
        return record

    @classmethod
    def from_json(cls, raw):
        try:
            return cls._decode(_read(raw, MAX_RUN_WIRE if cls.__name__ == 'MetadataRun' else MAX_WIRE))
        except MetadataRecordError:
            raise
        except ValueError as exc:
            raise MetadataRecordError('Invalid metadata record') from exc


class EvidenceScope(_Token):
    REPORT = 'REPORT'
    STATEMENT = 'STATEMENT'
    HEAD = 'HEAD'
    FILENAME = 'FILENAME'


class Selector(_Token):
    ELEMENT_TEXT = 'ELEMENT_TEXT'
    AFTER_LABEL_COLON = 'AFTER_LABEL_COLON'
    ATTRIBUTE = 'ATTRIBUTE'
    CLASS_TOKEN = 'CLASS_TOKEN'
    INERT_COMMENT_PROPERTY = 'INERT_COMMENT_PROPERTY'
    FILENAME_TOKEN = 'FILENAME_TOKEN'
    ORIGINAL_NAME = 'ORIGINAL_NAME'


class FieldState(_Token):
    OBSERVED = 'OBSERVED'
    DERIVED = 'DERIVED'
    VERIFIED = 'VERIFIED'
    UNVERIFIED = 'UNVERIFIED'
    MISSING = 'MISSING'
    UNSUPPORTED = 'UNSUPPORTED'
    AMBIGUOUS = 'AMBIGUOUS'
    CONFLICT = 'CONFLICT'
    UNKNOWN = 'UNKNOWN'


class ContextAxis(_Token):
    COLUMN_HEADER = 'COLUMN_HEADER'
    ROW_BLOCK = 'ROW_BLOCK'


class ContextKind(_Token):
    PERIOD = 'PERIOD'
    QUALIFIER = 'QUALIFIER'
    UNCLASSIFIED = 'UNCLASSIFIED'


class PeriodRelation(_Token):
    CURRENT = 'CURRENT'
    PREVIOUS = 'PREVIOUS'
    PRE_PREVIOUS = 'PRE_PREVIOUS'


_PERIOD_RELATIONS = {'Current': PeriodRelation.CURRENT, 'Previous': PeriodRelation.PREVIOUS,
                     'Pre-Previous': PeriodRelation.PRE_PREVIOUS}
_COMPARATIVE_RELATIONS = (PeriodRelation.PREVIOUS, PeriodRelation.PRE_PREVIOUS)


class PeriodKind(_Token):
    INSTANT = 'INSTANT'
    DURATION = 'DURATION'


class Qualifier(_Token):
    TC = 'TC'
    FC = 'FC'
    Total = 'Total'


class ReportType(_Token):
    FINANCIAL_REPORT = 'FINANCIAL_REPORT'


class MetadataStage(_Token):
    SOURCE = 'SOURCE'
    ACQUISITION = 'ACQUISITION'
    RESOLUTION = 'RESOLUTION'
    COMPATIBILITY = 'COMPATIBILITY'


class MetadataSeverity(_Token):
    INFO = 'INFO'
    WARNING = 'WARNING'
    ERROR = 'ERROR'


class ExtractionStatus(_Token):
    EXTRACTED = 'EXTRACTED'
    NOT_ENUMERATED = 'NOT_ENUMERATED'
    UNSUPPORTED_EXTRACTION_PROFILE = 'UNSUPPORTED_EXTRACTION_PROFILE'
    RESOURCE_LIMIT = 'RESOURCE_LIMIT'


class ReasonCode(_Token):
    DIRECT_LITERAL = 'DIRECT_LITERAL'
    EXACT_TOKEN_MAP = 'EXACT_TOKEN_MAP'
    STRICT_DATE_PARSE = 'STRICT_DATE_PARSE'
    STRICT_INTEGER_PARSE = 'STRICT_INTEGER_PARSE'
    EXPLICIT_LABEL = 'EXPLICIT_LABEL'
    EXACT_GRID = 'EXACT_GRID'
    COMPLETE_CONSENSUS = 'COMPLETE_CONSENSUS'
    APPROVED_PROFILE = 'APPROVED_PROFILE'
    POSITIVE_CUE = 'POSITIVE_CUE'
    NOT_APPLICABLE = 'NOT_APPLICABLE'
    FILENAME_CANDIDATE = 'FILENAME_CANDIDATE'
    NAME_UNAVAILABLE = 'NAME_UNAVAILABLE'
    NAME_UNAVAILABLE_OR_PATH = 'NAME_UNAVAILABLE_OR_PATH'
    UNSUPPORTED_NAME = 'UNSUPPORTED_NAME'
    ABSENT = 'ABSENT'
    BLANK = 'BLANK'
    UNSUPPORTED_TOKEN = 'UNSUPPORTED_TOKEN'
    INVALID_CALENDAR = 'INVALID_CALENDAR'
    INVALID_CLOCK = 'INVALID_CLOCK'
    UNSUPPORTED_LAYOUT = 'UNSUPPORTED_LAYOUT'
    DATE_ONLY = 'DATE_ONLY'
    AMBIGUOUS_ASSOCIATION = 'AMBIGUOUS_ASSOCIATION'
    AMBIGUOUS_DATE = 'AMBIGUOUS_DATE'
    CONTRADICTORY = 'CONTRADICTORY'
    REVERSED_INTERVAL = 'REVERSED_INTERVAL'
    BODY_PRIMARY_WITH_DISAGREEMENT = 'BODY_PRIMARY_WITH_DISAGREEMENT'
    CALENDAR_BUCKET_DIFFERENCE = 'CALENDAR_BUCKET_DIFFERENCE'
    NO_AUTHORITY = 'NO_AUTHORITY'
    NO_ZONE_RULES = 'NO_ZONE_RULES'
    NO_CORRECTION_AUTHORITY = 'NO_CORRECTION_AUTHORITY'
    NO_DIRECT_FISCAL_BOUNDS = 'NO_DIRECT_FISCAL_BOUNDS'
    NO_PRESENTATION_TOKEN = 'NO_PRESENTATION_TOKEN'
    SCOPE_HETEROGENEITY = 'SCOPE_HETEROGENEITY'
    INCOMPLETE_SCOPED_EVIDENCE = 'INCOMPLETE_SCOPED_EVIDENCE'
    PRESENTATION_HETEROGENEITY = 'PRESENTATION_HETEROGENEITY'
    MISSING_REQUIRED_CONTEXT = 'MISSING_REQUIRED_CONTEXT'
    NO_MIXED_CUE = 'NO_MIXED_CUE'
    NOT_MODELED = 'NOT_MODELED'
    CAPTION_ONLY = 'CAPTION_ONLY'
    ACCOUNTING_BASIS_NOT_ESTABLISHED = 'ACCOUNTING_BASIS_NOT_ESTABLISHED'
    MIXED_LANGUAGE_CUE = 'MIXED_LANGUAGE_CUE'
    UPSTREAM_NONCOMPLETE = 'UPSTREAM_NONCOMPLETE'
    UNVERIFIED_PROFILE = 'UNVERIFIED_PROFILE'
    LIMIT_OBSERVATIONS = 'LIMIT_OBSERVATIONS'
    LIMIT_CONTEXTS = 'LIMIT_CONTEXTS'
    LIMIT_LITERAL = 'LIMIT_LITERAL'
    LIMIT_ISSUES = 'LIMIT_ISSUES'
    LIMIT_CANONICAL_BYTES = 'LIMIT_CANONICAL_BYTES'
    SOURCE_MISMATCH = 'SOURCE_MISMATCH'
    PROFILE_MISMATCH = 'PROFILE_MISMATCH'
    INVALID_SOURCE_PROOF = 'INVALID_SOURCE_PROOF'
    SAME_KEY_COLLISION = 'SAME_KEY_COLLISION'
    MAPPING_CHANGED = 'MAPPING_CHANGED'


class MetadataIssueCode(_Token):
    ORIGINAL_NAME_UNAVAILABLE = 'ORIGINAL_NAME_UNAVAILABLE'
    UNSUPPORTED_FIELD_FORMAT = 'UNSUPPORTED_FIELD_FORMAT'
    MISSING_FIELD = 'MISSING_FIELD'
    BLANK_VALUE = 'BLANK_VALUE'
    LOCAL_TIME_UNAVAILABLE = 'LOCAL_TIME_UNAVAILABLE'
    AMBIGUOUS_CONTEXT = 'AMBIGUOUS_CONTEXT'
    AMBIGUOUS_DATE = 'AMBIGUOUS_DATE'
    CONFLICTING_EVIDENCE = 'CONFLICTING_EVIDENCE'
    FILENAME_BODY_MISMATCH = 'FILENAME_BODY_MISMATCH'
    NOMINAL_CALENDAR_BUCKET_DIFFERENCE = 'NOMINAL_CALENDAR_BUCKET_DIFFERENCE'
    UNVERIFIED_IDENTIFIER = 'UNVERIFIED_IDENTIFIER'
    UNKNOWN_TIMEZONE = 'UNKNOWN_TIMEZONE'
    UNVERIFIED_CORRECTION = 'UNVERIFIED_CORRECTION'
    MISSING_FISCAL_BOUNDS = 'MISSING_FISCAL_BOUNDS'
    UNKNOWN_CURRENCY = 'UNKNOWN_CURRENCY'
    UNKNOWN_MONETARY_SCALE = 'UNKNOWN_MONETARY_SCALE'
    INCONSISTENT_STATEMENT_SCOPE = 'INCONSISTENT_STATEMENT_SCOPE'
    INCOMPLETE_SCOPED_EVIDENCE = 'INCOMPLETE_SCOPED_EVIDENCE'
    MIXED_PRESENTATION = 'MIXED_PRESENTATION'
    INCOMPLETE_CURRENT_COVERAGE = 'INCOMPLETE_CURRENT_COVERAGE'
    ACCOUNTING_BASIS_UNKNOWN = 'ACCOUNTING_BASIS_UNKNOWN'
    MIXED_LANGUAGE_CUE = 'MIXED_LANGUAGE_CUE'
    NOT_ENUMERATED = 'NOT_ENUMERATED'
    UNSUPPORTED_PROFILE = 'UNSUPPORTED_PROFILE'
    RESOURCE_LIMIT_EXCEEDED = 'RESOURCE_LIMIT_EXCEEDED'
    SOURCE_VERIFICATION_FAILED = 'SOURCE_VERIFICATION_FAILED'
    SNAPSHOT_COLLISION = 'SNAPSHOT_COLLISION'
    STATEMENT_MAPPING_CONFLICT = 'STATEMENT_MAPPING_CONFLICT'


_ISSUE_RULES = {
    ReasonCode.NAME_UNAVAILABLE: (MetadataIssueCode.ORIGINAL_NAME_UNAVAILABLE, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.NAME_UNAVAILABLE_OR_PATH: (MetadataIssueCode.ORIGINAL_NAME_UNAVAILABLE, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.UNSUPPORTED_NAME: (MetadataIssueCode.UNSUPPORTED_FIELD_FORMAT, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.ABSENT: (MetadataIssueCode.MISSING_FIELD, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.BLANK: (MetadataIssueCode.BLANK_VALUE, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.UNSUPPORTED_TOKEN: (MetadataIssueCode.UNSUPPORTED_FIELD_FORMAT, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.INVALID_CALENDAR: (MetadataIssueCode.UNSUPPORTED_FIELD_FORMAT, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.INVALID_CLOCK: (MetadataIssueCode.UNSUPPORTED_FIELD_FORMAT, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.UNSUPPORTED_LAYOUT: (MetadataIssueCode.UNSUPPORTED_FIELD_FORMAT, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.DATE_ONLY: (MetadataIssueCode.LOCAL_TIME_UNAVAILABLE, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.AMBIGUOUS_ASSOCIATION: (MetadataIssueCode.AMBIGUOUS_CONTEXT, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.AMBIGUOUS_DATE: (MetadataIssueCode.AMBIGUOUS_DATE, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.CONTRADICTORY: (MetadataIssueCode.CONFLICTING_EVIDENCE, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.REVERSED_INTERVAL: (MetadataIssueCode.CONFLICTING_EVIDENCE, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.BODY_PRIMARY_WITH_DISAGREEMENT: (MetadataIssueCode.FILENAME_BODY_MISMATCH, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.CALENDAR_BUCKET_DIFFERENCE: (MetadataIssueCode.NOMINAL_CALENDAR_BUCKET_DIFFERENCE, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.NO_AUTHORITY: (MetadataIssueCode.UNVERIFIED_IDENTIFIER, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.NO_ZONE_RULES: (MetadataIssueCode.UNKNOWN_TIMEZONE, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.NO_CORRECTION_AUTHORITY: (MetadataIssueCode.UNVERIFIED_CORRECTION, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.NO_DIRECT_FISCAL_BOUNDS: (MetadataIssueCode.MISSING_FISCAL_BOUNDS, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.SCOPE_HETEROGENEITY: (MetadataIssueCode.INCONSISTENT_STATEMENT_SCOPE, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.INCOMPLETE_SCOPED_EVIDENCE: (MetadataIssueCode.INCOMPLETE_SCOPED_EVIDENCE, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.PRESENTATION_HETEROGENEITY: (MetadataIssueCode.MIXED_PRESENTATION, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.MISSING_REQUIRED_CONTEXT: (MetadataIssueCode.INCOMPLETE_CURRENT_COVERAGE, MetadataSeverity.WARNING, MetadataStage.RESOLUTION),
    ReasonCode.CAPTION_ONLY: (MetadataIssueCode.ACCOUNTING_BASIS_UNKNOWN, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.ACCOUNTING_BASIS_NOT_ESTABLISHED: (MetadataIssueCode.ACCOUNTING_BASIS_UNKNOWN, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.MIXED_LANGUAGE_CUE: (MetadataIssueCode.MIXED_LANGUAGE_CUE, MetadataSeverity.INFO, MetadataStage.RESOLUTION),
    ReasonCode.UPSTREAM_NONCOMPLETE: (MetadataIssueCode.NOT_ENUMERATED, MetadataSeverity.ERROR, MetadataStage.SOURCE),
    ReasonCode.UNVERIFIED_PROFILE: (MetadataIssueCode.UNSUPPORTED_PROFILE, MetadataSeverity.ERROR, MetadataStage.ACQUISITION),
    ReasonCode.LIMIT_OBSERVATIONS: (MetadataIssueCode.RESOURCE_LIMIT_EXCEEDED, MetadataSeverity.ERROR, MetadataStage.ACQUISITION),
    ReasonCode.LIMIT_CONTEXTS: (MetadataIssueCode.RESOURCE_LIMIT_EXCEEDED, MetadataSeverity.ERROR, MetadataStage.ACQUISITION),
    ReasonCode.LIMIT_LITERAL: (MetadataIssueCode.RESOURCE_LIMIT_EXCEEDED, MetadataSeverity.ERROR, MetadataStage.ACQUISITION),
    ReasonCode.LIMIT_ISSUES: (MetadataIssueCode.RESOURCE_LIMIT_EXCEEDED, MetadataSeverity.ERROR, MetadataStage.ACQUISITION),
    ReasonCode.LIMIT_CANONICAL_BYTES: (MetadataIssueCode.RESOURCE_LIMIT_EXCEEDED, MetadataSeverity.ERROR, MetadataStage.ACQUISITION),
    ReasonCode.SOURCE_MISMATCH: (MetadataIssueCode.SOURCE_VERIFICATION_FAILED, MetadataSeverity.ERROR, MetadataStage.SOURCE),
    ReasonCode.PROFILE_MISMATCH: (MetadataIssueCode.SOURCE_VERIFICATION_FAILED, MetadataSeverity.ERROR, MetadataStage.SOURCE),
    ReasonCode.INVALID_SOURCE_PROOF: (MetadataIssueCode.SOURCE_VERIFICATION_FAILED, MetadataSeverity.ERROR, MetadataStage.SOURCE),
    ReasonCode.SAME_KEY_COLLISION: (MetadataIssueCode.SNAPSHOT_COLLISION, MetadataSeverity.ERROR, MetadataStage.COMPATIBILITY),
    ReasonCode.MAPPING_CHANGED: (MetadataIssueCode.STATEMENT_MAPPING_CONFLICT, MetadataSeverity.ERROR, MetadataStage.COMPATIBILITY),
}


class _Budget(MetadataRecordError):
    def __init__(self, reason):
        super().__init__(reason.value)
        self.reason = reason


class _Profile(MetadataRecordError):
    pass


REPORT_FIELDS = frozenset('''original_name filename_report_group candidate_filename_disclosure_id
    filename_nominal_year filename_nominal_quarter verified_kap_id verified_issuer_id raw_issuer_name
    disclosure_type_raw publication_raw report_title_raw report_type_candidate nominal_fiscal_year
    nominal_fiscal_quarter fiscal_start fiscal_end publication_date publication_local publication_timezone
    publication_timezone_provenance publication_time_resolution publication_utc scope raw_scope language
    mixed_language_content office_businessgroup office_businessgroupid source_encoding office_generator
    current_coverage_start current_coverage_end comparative_contexts verified_correction_of amendment_indicator
    ias29_application restatement_status accounting_caption_cues report_currency report_monetary_scale'''.split())
STATEMENT_FIELDS = frozenset('''role_raw presentation_raw currency monetary_scale raw_scope scope language
    mixed_language_content first_abstract_caption_raw contexts accounting_caption_cues functional_currency per_cell_currency'''.split())
CONTEXT_FIELDS = frozenset('kind relation period_kind duration_label start end qualifier parent_period'.split())
_OBSERVATION_RULES = {}


def _rule(names, scope, selector, argument=None):
    for name in names.split():
        _OBSERVATION_RULES[name] = scope, selector, argument


_rule('raw_issuer_name report_title_raw', EvidenceScope.REPORT, Selector.ELEMENT_TEXT)
for _name, _arg in zip(('publication_raw', 'disclosure_type_raw', 'nominal_fiscal_year', 'nominal_fiscal_quarter'),
                       ('Publish Date', 'Disclosure Type', 'Year', 'Period')):
    _rule(_name, EvidenceScope.REPORT, Selector.AFTER_LABEL_COLON, _arg)
_rule('original_name', EvidenceScope.FILENAME, Selector.ORIGINAL_NAME)
for _name, _arg in zip(('filename_report_group', 'candidate_filename_disclosure_id', 'filename_nominal_year', 'filename_nominal_quarter'),
                       ('GROUP', 'DISCLOSURE_ID', 'YEAR', 'QUARTER')):
    _rule(_name, EvidenceScope.FILENAME, Selector.FILENAME_TOKEN, _arg)
for _name, _arg in (('office_businessgroup', 'BUSINESSGROUP'), ('office_businessgroupid', 'BUSINESSGROUPID')):
    _rule(_name, EvidenceScope.HEAD, Selector.INERT_COMMENT_PROPERTY, _arg)
_rule('source_encoding', EvidenceScope.HEAD, Selector.ATTRIBUTE, 'charset')
_rule('office_generator', EvidenceScope.HEAD, Selector.ATTRIBUTE, 'content')
_rule('statement_role language_marker', EvidenceScope.STATEMENT, Selector.CLASS_TOKEN, '*')
_rule('presentation_raw_label presentation_raw raw_scope_label raw_scope period_context column_qualifier unclassified_context first_abstract_caption_raw accounting_caption_cue mixed_language_caption identity_or_correction_search_cue',
      EvidenceScope.STATEMENT, Selector.ELEMENT_TEXT)
ROLE_SEQUENCES = (*FAMILIES.values(), *_ARCHIVE_FAMILIES, _FINANCE_ROLES,
                  *_REMEDIATION_FAMILIES, *_HISTORICAL_FAMILIES)
ROLES = frozenset(r for sequence in ROLE_SEQUENCES for r in sequence)
ALL_FIELDS = REPORT_FIELDS | STATEMENT_FIELDS | CONTEXT_FIELDS | frozenset(_OBSERVATION_RULES) | {'extraction'}


def _references(values):
    _require(type(values) is tuple and len(values) <= 1024, 'Invalid evidence reference tuple')
    for value in values:
        _digest(value)
    _require(len(values) == len(set(values)), 'Duplicate evidence reference')


def _key(key):
    _require(len(key) == 5 and re.fullmatch(r'sha256:[0-9a-f]{64}:report:(?:0|[1-9][0-9]*)', key[0])
             and bool(key[1].strip()) and bool(key[2].strip()), 'Invalid report snapshot key')
    _digest(key[3]); _digest(key[4])


def _enum_key(key):
    _digest(key[0]); _digest(key[3]); _digest(key[4])
    _require(type(key[1]) is int and key[1] == 1 and bool(key[2].strip()), 'Invalid enumeration key')


@dataclass(frozen=True)
class SourceSpan(_Record):
    start_byte: int
    end_byte_exclusive: int
    span_sha256: Digest

    def __post_init__(self):
        super().__post_init__()
        _nonnegative(self.start_byte)
        _require(self.start_byte < self.end_byte_exclusive, 'Empty or reversed source span')
        _digest(self.span_sha256)

    def contains(self, other):
        return self.start_byte <= other.start_byte < other.end_byte_exclusive <= self.end_byte_exclusive

    @classmethod
    def from_slice(cls, raw, start, end):
        _require(type(raw) is bytes and type(start) is int and type(end) is int and 0 <= start < end <= len(raw),
                 'Invalid original byte slice')
        return cls(start, end, sha256(raw[start:end]).hexdigest())


def _locator(digest, scope, ordinal, span, selector, argument, original_name):
    return _canonical(_envelope('MetadataEvidenceLocator', dict(document_sha256=digest, scope=scope.value,
        statement_ordinal=ordinal, span=_encode(span), selector=selector.value,
        selector_argument=argument, original_name=original_name)))


@dataclass(frozen=True)
class MetadataObservation(_Record):
    evidence: Evidence
    scope: EvidenceScope
    statement_ordinal: Optional[int]
    span: Optional[SourceSpan]
    selector: Selector
    selector_argument: Optional[str]
    observation_id: Digest = field(init=False)

    def __post_init__(self):
        super().__post_init__()
        e = self.evidence
        _literal(e.original_literal)
        _require(e.field in _OBSERVATION_RULES and e.resolution_status is ResolutionStatus.OBSERVED,
                 'Invalid raw observation field/status')
        scope, selector, argument = _OBSERVATION_RULES[e.field]
        _require((self.scope, self.selector) == (scope, selector), 'Observation ownership/selector mismatch')
        if argument == '*':
            prefix = 'tbl_' if e.field == 'statement_role' else 'content-'
            _require(type(self.selector_argument) is str and self.selector_argument == e.original_literal
                     and self.selector_argument.startswith(prefix) and not any(c in SPACE for c in self.selector_argument), 'Invalid class token')
            if e.field == 'statement_role':
                _require(self.selector_argument[4:] in ROLES, 'Unknown structural role')
        else:
            _require(self.selector_argument == argument, 'Wrong selector argument')
        if self.scope is EvidenceScope.STATEMENT:
            _nonnegative(self.statement_ordinal)
        else:
            _require(self.statement_ordinal is None, 'Unexpected statement owner')
        filename = self.scope is EvidenceScope.FILENAME
        _require((self.span is None) == filename and e.kind is (EvidenceKind.FILENAME if filename else EvidenceKind.BODY), 'Wrong evidence provenance')
        try:
            parsed = _read(e.locator)
            data = parsed['data']
            digest, name = data['document_sha256'], data['original_name']
            _digest(digest)
            _require(_name_valid(name) if filename else name is None, 'Invalid original-name locator')
            _require(e.locator == _locator(digest, self.scope, self.statement_ordinal, self.span,
                                           self.selector, self.selector_argument, name), 'Noncanonical locator')
            if self.selector is Selector.ORIGINAL_NAME:
                _require(e.original_literal == name, 'Original-name evidence mismatch')
            elif self.selector is Selector.FILENAME_TOKEN:
                match = _FILENAME.fullmatch(name)
                _require(match is not None and e.original_literal == match[('GROUP','DISCLOSURE_ID','YEAR','QUARTER').index(self.selector_argument)+1], 'Filename token mismatch')
        except MetadataRecordError:
            raise
        except (TypeError, ValueError, KeyError) as exc:
            raise MetadataRecordError('Invalid observation locator') from exc
        object.__setattr__(self, 'observation_id', self._fingerprint('observation_id'))

    @property
    def anchor_key(self):
        name = json.loads(self.evidence.locator)['data']['original_name']
        return (self.scope, self.statement_ordinal, self.span, self.evidence.field, self.selector,
                self.selector_argument, name)

    @property
    def order_key(self):
        arg = (self.selector_argument is not None, self.selector_argument or '')
        e = self.evidence
        if self.span is None:
            return (1, e.field, self.selector.value, arg, e.original_literal)
        return (0, self.span.start_byte, self.span.end_byte_exclusive, self.scope.value,
                -1 if self.statement_ordinal is None else self.statement_ordinal, e.field,
                self.selector.value, arg, e.original_literal)


# Closed reason/state pairs; owner-specific field checks below further constrain them.
_STATE_REASONS = {
    FieldState.OBSERVED: 'DIRECT_LITERAL POSITIVE_CUE MIXED_LANGUAGE_CUE',
    FieldState.DERIVED: 'EXACT_TOKEN_MAP STRICT_DATE_PARSE STRICT_INTEGER_PARSE EXPLICIT_LABEL EXACT_GRID COMPLETE_CONSENSUS APPROVED_PROFILE BODY_PRIMARY_WITH_DISAGREEMENT',
    FieldState.UNVERIFIED: 'FILENAME_CANDIDATE NO_AUTHORITY NO_CORRECTION_AUTHORITY',
    FieldState.MISSING: 'ABSENT BLANK NO_PRESENTATION_TOKEN MISSING_REQUIRED_CONTEXT',
    FieldState.UNSUPPORTED: 'UNSUPPORTED_NAME UNSUPPORTED_TOKEN INVALID_CALENDAR INVALID_CLOCK UNSUPPORTED_LAYOUT NO_PRESENTATION_TOKEN',
    FieldState.AMBIGUOUS: 'AMBIGUOUS_ASSOCIATION AMBIGUOUS_DATE',
    FieldState.CONFLICT: 'CONTRADICTORY REVERSED_INTERVAL SCOPE_HETEROGENEITY',
    FieldState.UNKNOWN: 'NAME_UNAVAILABLE NAME_UNAVAILABLE_OR_PATH NOT_APPLICABLE ABSENT DATE_ONLY NO_ZONE_RULES NO_DIRECT_FISCAL_BOUNDS NO_CORRECTION_AUTHORITY INCOMPLETE_SCOPED_EVIDENCE NO_MIXED_CUE NOT_MODELED CAPTION_ONLY ACCOUNTING_BASIS_NOT_ESTABLISHED',
}


# E3: field-specific state/reason contracts. Shared field names have distinct
# owner rules; a standalone FieldDecision accepts only their union, while each
# owning record selects the exact applicable matrix.
_RAW_RULE = 'O:DIRECT_LITERAL M:ABSENT M:BLANK C:CONTRADICTORY'
_CUES = 'O:POSITIVE_CUE N:NOT_APPLICABLE'
_MIXED = 'O:MIXED_LANGUAGE_CUE N:NO_MIXED_CUE'
_NAME_UNAVAILABLE = 'N:NAME_UNAVAILABLE N:NAME_UNAVAILABLE_OR_PATH'
_FILENAME_RULE = 'U:FILENAME_CANDIDATE S:UNSUPPORTED_NAME ' + _NAME_UNAVAILABLE
_NOMINAL = ('D:STRICT_INTEGER_PARSE D:BODY_PRIMARY_WITH_DISAGREEMENT '
            'M:ABSENT M:BLANK S:UNSUPPORTED_TOKEN S:INVALID_CALENDAR C:CONTRADICTORY')
_PUBLICATION = ('D:STRICT_DATE_PARSE M:ABSENT M:BLANK S:INVALID_CALENDAR '
                'S:UNSUPPORTED_TOKEN C:CONTRADICTORY A:AMBIGUOUS_DATE')
_COVERAGE = ('D:COMPLETE_CONSENSUS M:MISSING_REQUIRED_CONTEXT S:INVALID_CALENDAR '
             'S:UNSUPPORTED_TOKEN S:UNSUPPORTED_LAYOUT A:AMBIGUOUS_ASSOCIATION '
             'C:CONTRADICTORY C:REVERSED_INTERVAL')
_UNCLASSIFIED = 'M:BLANK S:UNSUPPORTED_TOKEN A:AMBIGUOUS_ASSOCIATION'
_REPORT_RULES = {
    'original_name': 'O:DIRECT_LITERAL ' + _NAME_UNAVAILABLE,
    'filename_report_group': _FILENAME_RULE,
    'candidate_filename_disclosure_id': _FILENAME_RULE,
    'filename_nominal_year': _FILENAME_RULE + ' S:INVALID_CALENDAR',
    'filename_nominal_quarter': _FILENAME_RULE,
    'verified_kap_id': 'U:NO_AUTHORITY', 'verified_issuer_id': 'U:NO_AUTHORITY',
    'raw_issuer_name': _RAW_RULE, 'disclosure_type_raw': _RAW_RULE,
    'publication_raw': _RAW_RULE, 'report_title_raw': _RAW_RULE,
    'report_type_candidate': 'D:EXACT_TOKEN_MAP M:ABSENT M:BLANK S:UNSUPPORTED_TOKEN C:CONTRADICTORY',
    'nominal_fiscal_year': _NOMINAL, 'nominal_fiscal_quarter': _NOMINAL,
    'fiscal_start': 'N:NO_DIRECT_FISCAL_BOUNDS', 'fiscal_end': 'N:NO_DIRECT_FISCAL_BOUNDS',
    'publication_date': _PUBLICATION,
    'publication_local': _PUBLICATION + ' N:DATE_ONLY S:INVALID_CLOCK',
    **{name: 'N:NO_ZONE_RULES' for name in ('publication_timezone', 'publication_timezone_provenance',
                                             'publication_time_resolution', 'publication_utc')},
    'scope': 'D:COMPLETE_CONSENSUS C:SCOPE_HETEROGENEITY N:INCOMPLETE_SCOPED_EVIDENCE',
    'raw_scope': 'D:COMPLETE_CONSENSUS C:SCOPE_HETEROGENEITY C:CONTRADICTORY N:INCOMPLETE_SCOPED_EVIDENCE',
    'language': 'D:APPROVED_PROFILE N:INCOMPLETE_SCOPED_EVIDENCE',
    'mixed_language_content': _MIXED,
    **{name: 'O:DIRECT_LITERAL M:ABSENT M:BLANK S:UNSUPPORTED_TOKEN S:UNSUPPORTED_LAYOUT'
       for name in ('office_businessgroup', 'office_businessgroupid', 'source_encoding', 'office_generator')},
    'current_coverage_start': _COVERAGE, 'current_coverage_end': _COVERAGE,
    'comparative_contexts': _CUES, 'verified_correction_of': 'U:NO_CORRECTION_AUTHORITY',
    'amendment_indicator': 'N:NO_CORRECTION_AUTHORITY',
    'ias29_application': 'N:CAPTION_ONLY N:ACCOUNTING_BASIS_NOT_ESTABLISHED',
    'restatement_status': 'N:CAPTION_ONLY N:ACCOUNTING_BASIS_NOT_ESTABLISHED',
    'accounting_caption_cues': _CUES,
    'report_currency': 'N:NOT_MODELED', 'report_monetary_scale': 'N:NOT_MODELED',
}
_STATEMENT_RULES = {
    'role_raw': 'D:EXPLICIT_LABEL', 'presentation_raw': _RAW_RULE, 'raw_scope': _RAW_RULE,
    'currency': 'D:EXACT_TOKEN_MAP M:NO_PRESENTATION_TOKEN S:NO_PRESENTATION_TOKEN C:CONTRADICTORY',
    'monetary_scale': 'D:EXACT_TOKEN_MAP M:NO_PRESENTATION_TOKEN S:NO_PRESENTATION_TOKEN C:CONTRADICTORY',
    'scope': 'D:EXACT_TOKEN_MAP M:ABSENT M:BLANK S:UNSUPPORTED_TOKEN C:CONTRADICTORY',
    'language': 'D:APPROVED_PROFILE N:ABSENT', 'mixed_language_content': _MIXED,
    'first_abstract_caption_raw': _RAW_RULE, 'contexts': 'O:POSITIVE_CUE M:ABSENT',
    'accounting_caption_cues': _CUES,
    'functional_currency': 'N:NOT_MODELED', 'per_cell_currency': 'N:NOT_MODELED',
}
_CONTEXT_RULES = {
    'kind': 'D:EXPLICIT_LABEL S:UNSUPPORTED_LAYOUT ' + _UNCLASSIFIED,
    'relation': 'D:EXPLICIT_LABEL N:NOT_APPLICABLE ' + _UNCLASSIFIED,
    'period_kind': 'D:EXPLICIT_LABEL N:NOT_APPLICABLE ' + _UNCLASSIFIED,
    'duration_label': 'O:DIRECT_LITERAL N:NOT_APPLICABLE ' + _UNCLASSIFIED,
    'start': 'D:STRICT_DATE_PARSE N:NOT_APPLICABLE S:INVALID_CALENDAR C:REVERSED_INTERVAL ' + _UNCLASSIFIED,
    'end': 'D:STRICT_DATE_PARSE N:NOT_APPLICABLE S:INVALID_CALENDAR C:REVERSED_INTERVAL ' + _UNCLASSIFIED,
    'qualifier': 'D:EXACT_TOKEN_MAP N:NOT_APPLICABLE ' + _UNCLASSIFIED,
    'parent_period': 'D:EXACT_GRID N:NOT_APPLICABLE A:AMBIGUOUS_ASSOCIATION S:UNSUPPORTED_LAYOUT',
}
_STATE_SHORT = {FieldState.OBSERVED: 'O', FieldState.DERIVED: 'D', FieldState.UNVERIFIED: 'U',
                FieldState.MISSING: 'M', FieldState.UNSUPPORTED: 'S', FieldState.AMBIGUOUS: 'A',
                FieldState.CONFLICT: 'C', FieldState.UNKNOWN: 'N'}


def _state_from_token(token):
    return next(state for state, short in _STATE_SHORT.items() if short == token[0])


def _decision_token(decision):
    return f'{_STATE_SHORT.get(decision.state, "!")}:{decision.reason_code.value}'


def _check_decision(decision, token, evidence_ids=None):
    """Match a particular resolution, not just a permitted generic state."""
    _require(_decision_token(decision) == token, f'{decision.field}: inconsistent resolution')
    if evidence_ids is not None:
        _require(decision.evidence_ids == evidence_ids, f'{decision.field}: inconsistent supporting evidence')


@dataclass(frozen=True)
class FieldDecision(_Record):
    field: str
    state: FieldState
    evidence_ids: Tuple[Digest, ...]
    reason_code: ReasonCode

    def __post_init__(self):
        super().__post_init__()
        _require(self.field in REPORT_FIELDS | STATEMENT_FIELDS | CONTEXT_FIELDS, 'Unknown decision field')
        _require(self.reason_code.value in _STATE_REASONS.get(self.state, '').split(), 'Invalid state/reason combination')
        _require(any(_decision_token(self) in rules.get(self.field, '').split()
                     for rules in (_REPORT_RULES, _STATEMENT_RULES, _CONTEXT_RULES)),
                 'Field-specific state/reason mismatch')
        _references(self.evidence_ids)
        if self.reason_code in (ReasonCode.NAME_UNAVAILABLE, ReasonCode.NAME_UNAVAILABLE_OR_PATH, ReasonCode.NO_MIXED_CUE):
            _require(not self.evidence_ids, 'Unresolved decision has prohibited evidence')
        if self.reason_code is ReasonCode.FILENAME_CANDIDATE:
            _require(len(self.evidence_ids) == 2, 'Filename candidate requires name and token')
        if self.field == 'role_raw' or (self.field == 'original_name' and self.state is FieldState.OBSERVED):
            _require(len(self.evidence_ids) == 1, 'Field requires exactly one observation')
        if self.reason_code is ReasonCode.UNSUPPORTED_NAME:
            _require(len(self.evidence_ids) == 1, 'Unsupported filename requires original name')
        if self.field in ('comparative_contexts', 'accounting_caption_cues') and self.reason_code is ReasonCode.NOT_APPLICABLE:
            _require(not self.evidence_ids, 'Absent cue summary has prohibited evidence')
        # Cardinality independent of owning records. In particular a missing
        # anchor is not an observed blank, unsupported token or ambiguity.
        n = len(self.evidence_ids)
        if (self.state in (FieldState.OBSERVED, FieldState.DERIVED, FieldState.CONFLICT,
                           FieldState.UNSUPPORTED, FieldState.AMBIGUOUS)
                or self.reason_code in (ReasonCode.FILENAME_CANDIDATE, ReasonCode.BLANK,
                                       ReasonCode.DATE_ONLY, ReasonCode.CAPTION_ONLY)):
            _require(n > 0, 'Decision lacks evidence')
        if self.reason_code in (ReasonCode.CONTRADICTORY, ReasonCode.SCOPE_HETEROGENEITY):
            _require(n >= 2, 'Conflicting decision requires multiple observations')
        if self.field in CONTEXT_FIELDS:
            if self.field != 'parent_period':
                _require(n == 1, f'{self.field}: context decision requires own cell only')
            elif self.reason_code is ReasonCode.EXACT_GRID:
                _require(n == 2, 'Exact grid requires child and parent')
            elif self.reason_code is ReasonCode.NOT_APPLICABLE:
                _require(n == 1, 'Inapplicable parent requires own cell only')
            else:
                maximum = 4 if self.reason_code is ReasonCode.AMBIGUOUS_ASSOCIATION else 3
                _require(1 <= n <= maximum, 'Unresolved parent requires child and possible parents')
        if self.reason_code is ReasonCode.ABSENT and self.field not in (
                'presentation_raw', 'raw_scope', 'scope', 'report_type_candidate', 'language'):
            _require(n == 0, 'Absent field has prohibited evidence')
        if self.field == 'filename_nominal_year' and self.reason_code is ReasonCode.INVALID_CALENDAR:
            _require(n == 2, 'Invalid filename year requires name and token')
        if self.reason_code is ReasonCode.BODY_PRIMARY_WITH_DISAGREEMENT:
            _require(n >= 2, 'Disagreement requires body and filename evidence')
        if self.reason_code is ReasonCode.ACCOUNTING_BASIS_NOT_ESTABLISHED:
            _require(n == 0, 'Absent accounting cues have prohibited evidence')


def _decisions(decisions, rules):
    _require(tuple(d.field for d in decisions) == tuple(sorted(rules)), 'Missing, duplicated or unordered decisions')
    for decision in decisions:
        _require(_decision_token(decision) in rules[decision.field].split(),
                 f'{decision.field}: owner-specific state/reason mismatch')
    return {d.field: d for d in decisions}


def _value(decisions, name, value, *, raw=False, unknown=None):
    d = decisions[name]
    resolved = d.state in (FieldState.OBSERVED, FieldState.DERIVED) or d.reason_code is ReasonCode.FILENAME_CANDIDATE
    if resolved:
        _require(value is not None and (unknown is None or value != unknown), 'Resolved field has unknown value')
        if raw:
            _require(type(value) is str and bool(value.strip(SPACE)), 'Resolved raw field is blank')
    elif raw and d.reason_code is ReasonCode.BLANK:
        _require(type(value) is str and not value.strip(SPACE), 'Nonblank value for blank field')
    else:
        _require(value is None or (unknown is not None and value == unknown), 'Unresolved field has a typed value')


@dataclass(frozen=True)
class StatementContext(_Record):
    evidence_id: Digest
    axis: ContextAxis
    row_ordinal: int
    cell_ordinal: int
    kind: ContextKind
    raw_literal: str
    relation: Optional[PeriodRelation]
    period_kind: Optional[PeriodKind]
    duration_label: Optional[str]
    start: Optional[date]
    end: Optional[date]
    class_raw: Optional[str]
    column_id_raw: Optional[str]
    colspan_raw: Optional[str]
    rowspan_raw: Optional[str]
    parent_raw: Optional[str]
    qualifier: Optional[Qualifier]
    parent_period_evidence_id: Optional[Digest]
    decisions: Tuple[FieldDecision, ...]

    def __post_init__(self):
        super().__post_init__()
        _digest(self.evidence_id); _nonnegative(self.row_ordinal); _nonnegative(self.cell_ordinal)
        for name in ('raw_literal','class_raw','column_id_raw','colspan_raw','rowspan_raw','parent_raw'):
            _literal(getattr(self,name))
        d = _decisions(self.decisions, _CONTEXT_RULES)
        for decision in self.decisions:
            _require(self.evidence_id in decision.evidence_ids, 'Context decision not linked to own cell')
        for name in ('relation','period_kind','duration_label','start','end','qualifier'):
            _value(d, name, getattr(self,name))
        _value(d, 'parent_period', self.parent_period_evidence_id)
        _require(self.duration_label in (None,'3 Months'), 'Unsupported duration label')
        if self.kind is ContextKind.PERIOD:
            _require(self.relation is not None and self.period_kind is not None and self.qualifier is None and self.parent_period_evidence_id is None, 'Invalid period context')
            if self.period_kind is PeriodKind.INSTANT:
                _require(self.start is None and self.duration_label is None, 'Invalid instant context')
            if self.start is not None and self.end is not None:
                _require(self.start <= self.end, 'Reversed typed interval')
        elif self.kind is ContextKind.QUALIFIER:
            _require(self.axis is ContextAxis.COLUMN_HEADER and self.qualifier is not None and all(x is None for x in (self.relation,self.period_kind,self.duration_label,self.start,self.end)), 'Invalid qualifier context')
        else:
            _require(all(x is None for x in (self.period_kind,self.duration_label,self.start,self.end,self.qualifier,self.parent_period_evidence_id)), 'Invalid unclassified context')
        _validate_context_fields(self, d)
        if self.parent_period_evidence_id is not None:
            _digest(self.parent_period_evidence_id)
            _require(self.parent_period_evidence_id != self.evidence_id and self.parent_period_evidence_id in d['parent_period'].evidence_ids, 'Invalid qualifier parent link')


@dataclass(frozen=True)
class StatementPresentation(_Record):
    report_snapshot_key: SnapshotKey
    report_snapshot_fingerprint: Digest
    statement_ordinal: int
    role_raw: str
    header_span: SourceSpan
    statement_span: SourceSpan
    role_evidence_id: Digest
    presentation_raw: Optional[str]
    currency: Optional[str]
    monetary_scale: Optional[int]
    raw_scope: Optional[str]
    scope: Scope
    language: Optional[str]
    mixed_language_content: Optional[bool]
    first_abstract_caption_raw: Optional[str]
    decisions: Tuple[FieldDecision, ...]
    contexts: Tuple[StatementContext, ...]
    interpretation_fingerprint: Digest = field(init=False)

    def __post_init__(self):
        super().__post_init__()
        _key(self.report_snapshot_key); _digest(self.report_snapshot_fingerprint); _digest(self.role_evidence_id)
        _nonnegative(self.statement_ordinal)
        _require(self.role_raw in ROLES and self.header_span.end_byte_exclusive <= self.statement_span.start_byte, 'Invalid statement witness')
        _require(self.currency in (None,'TRY') and self.monetary_scale in (None,1,1000,1000000) and (self.currency is None)==(self.monetary_scale is None), 'Invalid presentation mapping')
        _require(self.language in (None,'en') and self.mixed_language_content is not False, 'Invalid language interpretation')
        for v in (self.presentation_raw,self.raw_scope,self.first_abstract_caption_raw):_literal(v)
        d = _decisions(self.decisions, _STATEMENT_RULES)
        for name in ('role_raw','presentation_raw','currency','monetary_scale','raw_scope','scope','language','mixed_language_content','first_abstract_caption_raw'):
            _value(d,name,getattr(self,name),raw=name in ('presentation_raw','raw_scope','first_abstract_caption_raw'),unknown=Scope.UNKNOWN if name=='scope' else None)
        _require(d['role_raw'].evidence_ids == (self.role_evidence_id,), 'Invalid role evidence')
        if self.presentation_raw is not None or d['presentation_raw'].reason_code is ReasonCode.ABSENT:
            literals = () if self.presentation_raw is None else (self.presentation_raw,)
            expected, token = _token_result(literals, _MONEY_TOKENS, monetary=True, unknown=(None, None))
            for name, value in zip(('currency', 'monetary_scale'), expected):
                _check_value_decision(d, name, getattr(self, name), value, token)
        if self.raw_scope is not None or d['raw_scope'].reason_code is ReasonCode.ABSENT:
            literals = () if self.raw_scope is None else (self.raw_scope,)
            expected, token = _token_result(literals, _SCOPE_TOKENS, unknown=Scope.UNKNOWN)
            _check_value_decision(d, 'scope', self.scope, expected, token)
        context_ids = tuple(c.evidence_id for c in self.contexts)
        _check_decision(d['contexts'], 'O:POSITIVE_CUE' if context_ids else 'M:ABSENT', context_ids)
        positions = [(c.row_ordinal,c.cell_ordinal) for c in self.contexts]
        _require(len(positions)<=256 and positions==sorted(set(positions)), 'Invalid context order')
        by_id = {c.evidence_id:c for c in self.contexts}
        _require(len(by_id)==len(positions), 'Duplicate context observation')
        for c in self.contexts:
            if c.relation is PeriodRelation.PRE_PREVIOUS:
                _require(self.role_raw in _COMPARATIVE_BALANCE_ROLES, 'Third instant is outside an approved role')
            if c.kind is ContextKind.UNCLASSIFIED:
                kind_decision = next(d for d in c.decisions if d.field == 'kind')
                if kind_decision.reason_code is ReasonCode.UNSUPPORTED_LAYOUT:
                    tokens = set(re.split(r'[ \t\r\n\f]+', c.class_raw or ''))
                    _require(not (self.role_raw in _LEGACY_QUALIFIED_ROLES
                                  and c.axis is ContextAxis.COLUMN_HEADER
                                  and 'taxonomy-dimensional-header-cell' in tokens),
                             'Recognized qualifier has an admissible layout')
            if c.kind is ContextKind.QUALIFIER:
                _require(self.role_raw in _ARCHIVE_QUALIFIED_ROLES,
                         'Qualifier is outside an approved banking role')
            if c.parent_period_evidence_id is not None:
                parent = by_id.get(c.parent_period_evidence_id)
                _require(parent is not None and parent.kind is ContextKind.PERIOD
                         and parent.period_kind is PeriodKind.INSTANT
                         and parent.axis is ContextAxis.COLUMN_HEADER
                         and parent.row_ordinal < c.row_ordinal, 'Invalid context parent')
        _validate_parent_links(self)
        object.__setattr__(self,'interpretation_fingerprint',self._fingerprint('interpretation_fingerprint'))

    @property
    def statement_key(self):
        return self.report_snapshot_key,self.statement_ordinal

    @property
    def physical_witness(self):
        h,t=self.header_span,self.statement_span
        return (self.report_snapshot_key[0],self.statement_ordinal,h.start_byte,h.end_byte_exclusive,h.span_sha256,
                t.start_byte,t.end_byte_exclusive,t.span_sha256)


def _ordered_comparative_instants(contexts: Tuple[StatementContext, ...]) -> bool:
    """Require the three independently dated instants in source order."""
    return (tuple(c.relation for c in contexts) == (PeriodRelation.CURRENT, *_COMPARATIVE_RELATIONS)
            and all(c.period_kind is PeriodKind.INSTANT and c.end is not None for c in contexts)
            and contexts[0].end > contexts[1].end > contexts[2].end)


def _validate_parent_links(statement):
    """Validate every represented portion of the approved two-row grid.

    Unmarked cells and actual row/cell counts are not in this record. Exact
    physical grid proof still requires source-backed replay of Acquisition.
    """
    cells = {(c.row_ordinal, c.cell_ordinal): c for c in statement.contexts}
    third = cells.get((0, 3))
    width = 3 if third is not None and third.relation is PeriodRelation.PRE_PREVIOUS else 2
    parents = tuple(cells[(0,j)] for j in range(1,width+1) if (0,j) in cells)
    qualifiers = tuple(c for c in statement.contexts if c.kind is ContextKind.QUALIFIER)
    children = tuple(cells.get((1, j)) for j in range(1, 3*width+1))
    represented_grid = (
        len(parents) == width
        and all(p.kind is ContextKind.PERIOD and p.period_kind is PeriodKind.INSTANT
                and p.axis is ContextAxis.COLUMN_HEADER and p.colspan_raw == '3'
                and p.rowspan_raw in (None, '1') for p in parents)
        and (_ordered_comparative_instants(parents) if width == 3
             else {p.relation for p in parents} == {PeriodRelation.CURRENT, PeriodRelation.PREVIOUS})
        and len(qualifiers) == 3*width
        and all(c is not None and c.kind is ContextKind.QUALIFIER
                and c.qualifier.value == ('TC', 'FC', 'Total')[j % 3]
                and c.colspan_raw in (None, '1') and c.rowspan_raw in (None, '1')
                for j, c in enumerate(children))
    )
    for c in qualifiers:
        d = next(d for d in c.decisions if d.field == 'parent_period')
        if c.parent_period_evidence_id is not None:
            _require(represented_grid and c.row_ordinal == 1 and 1 <= c.cell_ordinal <= 3*width,
                     'Invalid represented qualifier grid')
            expected = parents[(c.cell_ordinal - 1) // 3].evidence_id
            _require(c.parent_period_evidence_id == expected, 'Wrong qualifier grid parent')
        else:
            expected = {c.evidence_id, *(p.evidence_id for p in parents)}
            _require(set(d.evidence_ids) == expected, 'Incomplete or unrelated qualifier parent candidates')
    _require(not qualifiers or all(c.parent_period_evidence_id is None for c in qualifiers)
             or all(c.parent_period_evidence_id is not None for c in qualifiers),
             'Partially resolved qualifier grid')


@dataclass(frozen=True)
class MetadataConfig(_Record):
    profile_id: str = 'kap-excel-html-metadata-v1'
    literal_policy: str = 'observed-tl-map-v1'
    period_policy: str = 'scoped-current-coverage-v1'
    filename_policy: str = 'original-name-v1'
    scope_policy: str = 'all-statements-consensus-v1'
    max_observations: int = 1024
    max_contexts: int = 256
    max_literal_utf8_bytes: int = 4096
    max_issues: int = 256
    max_canonical_bytes: int = MAX_WIRE

    def __post_init__(self):
        super().__post_init__()
        for name,value in (('profile_id','kap-excel-html-metadata-v1'),('literal_policy','observed-tl-map-v1'),('period_policy','scoped-current-coverage-v1'),('scope_policy','all-statements-consensus-v1')):
            _require(getattr(self,name)==value,'Unsupported metadata policy')
        _require(self.filename_policy in ('original-name-v1','unavailable-v1'),'Unsupported name policy')
        for name,cap in (('max_observations',1024),('max_contexts',256),('max_literal_utf8_bytes',4096),('max_issues',256),('max_canonical_bytes',MAX_WIRE)):
            _require(0<getattr(self,name)<=cap,'Invalid metadata budget')


@dataclass(frozen=True)
class MetadataIssue(_Record):
    code: MetadataIssueCode
    stage: MetadataStage
    severity: MetadataSeverity
    scope: EvidenceScope
    statement_ordinal: Optional[int]
    field: str
    evidence_ids: Tuple[Digest, ...]
    span: Optional[SourceSpan]
    reason_code: ReasonCode

    def __post_init__(self):
        super().__post_init__()
        _require(self.field in ALL_FIELDS,'Unknown issue field')
        _references(self.evidence_ids)
        if self.scope is EvidenceScope.STATEMENT:_nonnegative(self.statement_ordinal)
        else:_require(self.statement_ordinal is None,'Unexpected issue owner')
        expected = _ISSUE_RULES.get(self.reason_code)
        if self.reason_code is ReasonCode.NO_PRESENTATION_TOKEN:
            _require(self.field in ('currency','monetary_scale'),'Invalid monetary issue field')
            expected = (MetadataIssueCode.UNKNOWN_CURRENCY if self.field=='currency' else MetadataIssueCode.UNKNOWN_MONETARY_SCALE,MetadataSeverity.WARNING,MetadataStage.RESOLUTION)
        _require(expected == (self.code,self.severity,self.stage),'Issue reason/severity/stage mismatch')
        if self.severity is MetadataSeverity.ERROR:
            _require(self.field == 'extraction' and self.scope is EvidenceScope.REPORT
                     and self.span is None and not self.evidence_ids,
                     'Fatal issue must be a standalone extraction diagnostic')
        else:
            _require(self.stage is MetadataStage.RESOLUTION and self.scope in
                     (EvidenceScope.REPORT, EvidenceScope.STATEMENT), 'Invalid field diagnostic owner')
            rules = _REPORT_RULES if self.scope is EvidenceScope.REPORT else {**_STATEMENT_RULES, **_CONTEXT_RULES}
            extra = ((self.field == 'current_coverage_end' and self.scope is EvidenceScope.REPORT
                      and self.reason_code is ReasonCode.CALENDAR_BUCKET_DIFFERENCE)
                     or (self.field in ('report_currency','report_monetary_scale') and self.scope is EvidenceScope.REPORT
                         and self.reason_code is ReasonCode.PRESENTATION_HETEROGENEITY)
                     or (self.field == 'contexts' and self.scope is EvidenceScope.STATEMENT
                         and self.reason_code is ReasonCode.CONTRADICTORY))
            _require(extra or any(t.split(':')[1] == self.reason_code.value
                                  for t in rules.get(self.field, '').split()),
                     'Issue field/reason ownership mismatch')
            is_context = self.scope is EvidenceScope.STATEMENT and self.field in CONTEXT_FIELDS
            _require((self.span is not None) == is_context, 'Issue context span mismatch')
            if is_context:
                _require(bool(self.evidence_ids), 'Context issue lacks own cell evidence')

    @property
    def order_key(self):
        return (list(MetadataStage).index(self.stage),('REPORT','HEAD','STATEMENT','FILENAME').index(self.scope.value),
                -1 if self.statement_ordinal is None else self.statement_ordinal,self.field,
                (0,) if self.span is None else (1,self.span.start_byte,self.span.end_byte_exclusive,self.span.span_sha256),
                self.code.value,self.reason_code.value,self.evidence_ids,self.severity.value)

    @property
    def projection(self):
        return _canonical(dict(scope=self.scope.value,statement_ordinal=self.statement_ordinal,field=self.field,code=self.code.value,reason_code=self.reason_code.value))


def _effective_config(config,key):
    return _hash(_envelope('MetadataEffectiveConfig',dict(config=config._envelope(),enumeration_schema_version=key[1],enumerator_version=key[2],enumeration_config_hash=key[3],parser_profile_hash=key[4])))


_FILENAME = re.compile(r'([A-Za-z0-9_-]+)_([0-9]+)_([0-9]{4})_([1-4])\.xls')


@dataclass(frozen=True)
class MetadataInterpretation(_Record):
    document_size_bytes: int
    enumeration_key: EnumerationKey
    enumeration_fingerprint: Digest
    config: MetadataConfig
    report_metadata: ReportMetadata
    report_title_raw: Optional[str]
    report_type_candidate: Optional[ReportType]
    filename_nominal_year: Optional[int]
    filename_nominal_quarter: Optional[int]
    publication_date: Optional[date]
    current_coverage_start: Optional[date]
    current_coverage_end: Optional[date]
    mixed_language_content: Optional[bool]
    observations: Tuple[MetadataObservation, ...]
    report_decisions: Tuple[FieldDecision, ...]
    statements: Tuple[StatementPresentation, ...]
    issues: Tuple[MetadataIssue, ...]
    interpretation_fingerprint: Digest = field(init=False)

    def __post_init__(self):
        super().__post_init__()
        _enum_key(self.enumeration_key);_digest(self.enumeration_fingerprint)
        _require(0<self.document_size_bytes<=8388608 and self.enumeration_key[2]=='enumeration-v2','Invalid upstream profile/size')
        base=self.report_metadata
        _require(base.report_ref.document_sha256==self.enumeration_key[0] and base.report_ref.source_report_ordinal==0 and base.schema_version==SCHEMA and base.extractor_version==EXTRACTOR and base.config_hash==_effective_config(self.config,self.enumeration_key),'Report snapshot binding mismatch')
        _require(all(getattr(base,x) is None for x in ('verified_kap_id','verified_issuer_id','verified_correction_of','publication_timezone','publication_timezone_provenance','publication_time_resolution','publication_utc','fiscal_start','fiscal_end')),'Unauthorized authority/fiscal value')
        _require(base.language in (None,'en') and self.mixed_language_content is not False,'Invalid report language')
        _require(self.filename_nominal_year is None or 1<=self.filename_nominal_year<=9999,'Invalid filename year')
        _require(self.filename_nominal_quarter is None or 1<=self.filename_nominal_quarter<=4,'Invalid filename quarter')
        _require(base.publication_local is None or base.publication_local.date()==self.publication_date,'Publication date mismatch')
        _require(self.current_coverage_start is None or self.current_coverage_end is None or self.current_coverage_start<=self.current_coverage_end,'Reversed coverage')
        # Aggregate admission uses the same precedence for simultaneous limits
        # as acquisition at a single operation: literal before counts.
        for value in (o.evidence.original_literal for o in self.observations):
            _literal(value, self.config.max_literal_utf8_bytes)
        for statement in self.statements:
            for context in statement.contexts:
                for value in (context.raw_literal, context.class_raw, context.column_id_raw,
                              context.colspan_raw, context.rowspan_raw, context.parent_raw):
                    _literal(value, self.config.max_literal_utf8_bytes)
        if len(self.observations)>self.config.max_observations:raise _Budget(ReasonCode.LIMIT_OBSERVATIONS)
        if sum(len(s.contexts) for s in self.statements)>self.config.max_contexts:raise _Budget(ReasonCode.LIMIT_CONTEXTS)
        if len(self.issues)>self.config.max_issues:raise _Budget(ReasonCode.LIMIT_ISSUES)
        obs=self.observations
        _require(tuple(o.order_key for o in obs)==tuple(sorted(o.order_key for o in obs)), 'Noncanonical observation order')
        _require(len({o.anchor_key for o in obs})==len(obs) and len({o.observation_id for o in obs})==len(obs),'Duplicate observations')
        _require(base.evidence==tuple(o.evidence for o in obs),'Report evidence projection mismatch')
        _require(tuple(s.role_raw for s in self.statements) in ROLE_SEQUENCES,'Incomplete statement family')
        _require(tuple(s.statement_ordinal for s in self.statements)==tuple(range(len(self.statements))),'Nonconsecutive statement ordinals')
        _require(tuple(i.order_key for i in self.issues)==tuple(sorted(set(i.order_key for i in self.issues))) and all(i.severity is not MetadataSeverity.ERROR for i in self.issues),'Invalid canonical issues')
        _require(base.issues==tuple(i.projection for i in self.issues),'Report issue projection mismatch')
        index={o.observation_id:i for i,o in enumerate(obs)}
        def links(ids,ordinal=None):
            _require(all(x in index for x in ids),'Dangling evidence ID')
            _require(tuple(index[x] for x in ids)==tuple(sorted(index[x] for x in ids)),'Unordered evidence references')
            if ordinal is not None:
                _require(all(obs[index[x]].statement_ordinal==ordinal for x in ids),'Cross-statement evidence link')
        def get(eid):
            _require(eid in index,'Missing linked observation');return obs[index[eid]]
        names=set()
        for o in obs:
            data=json.loads(o.evidence.locator)['data']
            _require(data['document_sha256']==base.report_ref.document_sha256,'Observation document mismatch')
            if o.span is not None:_require(o.span.end_byte_exclusive<=self.document_size_bytes,'Out-of-range evidence')
            if o.scope is EvidenceScope.FILENAME:names.add(data['original_name'])
            if o.scope is EvidenceScope.STATEMENT:
                _require(o.statement_ordinal<len(self.statements),'Unknown statement owner')
                s=self.statements[o.statement_ordinal]
                owner=s.header_span if o.evidence.field in ('presentation_raw_label','presentation_raw','raw_scope_label','raw_scope') else s.statement_span
                _require(owner.contains(o.span),'Evidence outside owned statement region')
        _require(len(names)<=1 and (self.config.filename_policy!='unavailable-v1' or not names),'Filename policy mismatch')
        _validate_observation_geometry(self)
        prior=0
        for s in self.statements:
            _require(s.report_snapshot_key==base.snapshot_key and s.report_snapshot_fingerprint==base.interpretation_fingerprint,'Statement snapshot binding mismatch')
            _require(prior<=s.header_span.start_byte<s.header_span.end_byte_exclusive<=s.statement_span.start_byte<s.statement_span.end_byte_exclusive<=self.document_size_bytes,'Overlapping or out-of-range statement pairs')
            prior=s.statement_span.end_byte_exclusive
            role=get(s.role_evidence_id)
            _require(role.statement_ordinal==s.statement_ordinal and role.evidence.field=='statement_role' and role.span==s.statement_span and role.evidence.original_literal=='tbl_'+s.role_raw,'Statement role witness mismatch')
            for d in s.decisions:links(d.evidence_ids,s.statement_ordinal)
            _validate_statement_fields(s, _decisions(s.decisions, _STATEMENT_RULES),
                                       tuple(o for o in obs if o.statement_ordinal == s.statement_ordinal))
            for c in s.contexts:
                e=get(c.evidence_id)
                _require(e.statement_ordinal==s.statement_ordinal and e.evidence.field=={ContextKind.PERIOD:'period_context',ContextKind.QUALIFIER:'column_qualifier',ContextKind.UNCLASSIFIED:'unclassified_context'}[c.kind] and e.evidence.original_literal==c.raw_literal,'Context cell evidence mismatch')
                for d in c.decisions:links(d.evidence_ids,s.statement_ordinal)
        ds=_decisions(self.report_decisions,_REPORT_RULES)
        for d in self.report_decisions:links(d.evidence_ids)
        for i in self.issues:
            links(i.evidence_ids,i.statement_ordinal)
            _require(i.span is None or i.span.end_byte_exclusive<=self.document_size_bytes,'Issue span out of range')
        for n in ('raw_issuer_name','disclosure_type_raw','publication_raw','nominal_fiscal_year','nominal_fiscal_quarter','filename_report_group','candidate_filename_disclosure_id','scope','raw_scope','language','publication_local'):
            _value(ds,n,getattr(base,n),raw=n in ('raw_issuer_name','disclosure_type_raw','publication_raw','raw_scope'),unknown=Scope.UNKNOWN if n=='scope' else None)
        for n in ('report_title_raw','report_type_candidate','filename_nominal_year','filename_nominal_quarter','publication_date','current_coverage_start','current_coverage_end','mixed_language_content'):
            _value(ds,n,getattr(self,n),raw=n=='report_title_raw')
        _validate_report_fields(self, ds)
        _require(self.issues == _expected_issues(self), 'Missing, unrelated or incorrect canonical diagnostic')
        object.__setattr__(self,'interpretation_fingerprint',self._fingerprint('interpretation_fingerprint'))
        _canonical(self._envelope(),self.config.max_canonical_bytes, count_only=True)

    @property
    def snapshot_key(self):
        return self.report_metadata.snapshot_key

    @property
    def physical_mapping(self):
        return tuple(s.physical_witness for s in self.statements)


@dataclass(frozen=True)
class MetadataRun(_Record):
    capture: CaptureEvent
    enumeration_key: EnumerationKey
    enumeration_fingerprint: Digest
    status: ExtractionStatus
    interpretation: Optional[MetadataInterpretation]
    attempt_issues: Tuple[MetadataIssue, ...]
    native_notes: Tuple[str, ...]
    native_notes_truncated: bool

    def __post_init__(self):
        super().__post_init__()
        _enum_key(self.enumeration_key);_digest(self.enumeration_fingerprint)
        _require(self.capture.location.document_sha256==self.enumeration_key[0],'Capture document mismatch')
        _require(len(self.native_notes)<=32 and all(len(x.encode('utf-8'))<=512 for x in self.native_notes),'Native note budget exceeded')
        if self.status is ExtractionStatus.EXTRACTED:
            _require(self.interpretation is not None and not self.attempt_issues and self.interpretation.enumeration_key==self.enumeration_key and self.interpretation.enumeration_fingerprint==self.enumeration_fingerprint,'Invalid successful run')
            original_name = self.capture.location.original_name
            expected_names = ((original_name,) if self.interpretation.config.filename_policy == 'original-name-v1'
                              and _name_valid(original_name) else ())
            actual_names = tuple(o.evidence.original_literal for o in self.interpretation.observations
                                 if o.evidence.field == 'original_name')
            _require(actual_names == expected_names, 'Capture original-name evidence mismatch')
        else:
            _require(self.interpretation is None and len(self.attempt_issues)==1,'Partial failed run')
            issue=self.attempt_issues[0]
            _require(issue.severity is MetadataSeverity.ERROR and issue.field=='extraction' and issue.scope is EvidenceScope.REPORT and issue.span is None and not issue.evidence_ids and issue.code=={ExtractionStatus.NOT_ENUMERATED:MetadataIssueCode.NOT_ENUMERATED,ExtractionStatus.UNSUPPORTED_EXTRACTION_PROFILE:MetadataIssueCode.UNSUPPORTED_PROFILE,ExtractionStatus.RESOURCE_LIMIT:MetadataIssueCode.RESOURCE_LIMIT_EXCEEDED}[self.status],'Invalid attempt diagnostic')


def _decision_issue(field_name, reason, ids, ordinal=None, span=None):
    """E2 diagnostic mapping, with no dependency on resolver insertion order."""
    rules = _ISSUE_RULES.get(reason)
    if reason is ReasonCode.NO_PRESENTATION_TOKEN:
        rules = (MetadataIssueCode.UNKNOWN_CURRENCY if field_name == 'currency'
                 else MetadataIssueCode.UNKNOWN_MONETARY_SCALE,
                 MetadataSeverity.WARNING, MetadataStage.RESOLUTION)
    if rules is None:
        return None
    code, severity, stage = rules
    return MetadataIssue(code, stage, severity,
                         EvidenceScope.STATEMENT if ordinal is not None else EvidenceScope.REPORT,
                         ordinal, field_name, ids, span, reason)


def _short_conflict_links(role, contexts):
    """C: local short-interval conflict only in approved short-period roles."""
    if role.rsplit('_', 1)[1] not in ('310003', '310017', '420005', '310010'):
        return ()
    short = tuple(c for c in contexts if c.kind is ContextKind.PERIOD
                  and c.axis is ContextAxis.COLUMN_HEADER and c.relation is PeriodRelation.CURRENT
                  and c.duration_label == '3 Months')
    return tuple(c.evidence_id for c in short) if len({c.start for c in short if c.start is not None}) > 1 else ()


def _expected_issues(i):
    """Rebuild the complete canonical diagnostic inventory from validated fields.

    This is structural consistency, not independent original-source proof.
    Exact diagnostic identity includes owner, reason, cell span and all links.
    """
    issues = set()
    obs = {o.observation_id: o for o in i.observations}
    order = {o.observation_id: j for j, o in enumerate(i.observations)}
    def add(name, reason, links, ordinal=None, span=None):
        issue = _decision_issue(name, reason, tuple(sorted(set(links), key=order.__getitem__)), ordinal, span)
        if issue is not None and issue not in issues:
            if len(issues) >= i.config.max_issues:
                raise _Budget(ReasonCode.LIMIT_ISSUES)
            issues.add(issue)
    def decisions(items, ordinal=None, span=None):
        for d in items:
            add(d.field, d.reason_code, d.evidence_ids, ordinal, span)
    decisions(i.report_decisions)
    for st in i.statements:
        decisions(st.decisions, st.statement_ordinal)
        for ctx in st.contexts:
            decisions(ctx.decisions, st.statement_ordinal, obs[ctx.evidence_id].span)
        links = _short_conflict_links(st.role_raw, st.contexts)
        if links:
            add('contexts', ReasonCode.CONTRADICTORY, links, st.statement_ordinal)
    ds = {d.field: d for d in i.report_decisions}
    for name, attr in (('report_currency', 'currency'), ('report_monetary_scale', 'monetary_scale')):
        if len({getattr(st, attr) for st in i.statements if getattr(st, attr) is not None}) > 1:
            add(name, ReasonCode.PRESENTATION_HETEROGENEITY, ds[name].evidence_ids)
    end = i.current_coverage_end
    year, quarter = i.report_metadata.nominal_fiscal_year, i.report_metadata.nominal_fiscal_quarter
    if end and ((year is not None and year != end.year)
                or (quarter is not None and quarter != (end.month - 1)//3 + 1)):
        nominal = tuple(o.observation_id for o in i.observations
                        if o.evidence.field in ('nominal_fiscal_year', 'nominal_fiscal_quarter'))
        add('current_coverage_end', ReasonCode.CALENDAR_BUCKET_DIFFERENCE,
            ds['current_coverage_end'].evidence_ids + nominal)
    return tuple(sorted(issues, key=lambda issue: issue.order_key))


def _validate_observation_geometry(i):
    """Reject contradictory claimed source geometry without authenticating it."""
    first_header = i.statements[0].header_span.start_byte
    observed = {}
    spans = []
    for o in i.observations:
        if o.span is not None:
            spans.append(o.span)
    for st in i.statements:
        spans.extend((st.header_span, st.statement_span))
    for span in spans:
        coords = (span.start_byte, span.end_byte_exclusive)
        _require(observed.setdefault(coords, span.span_sha256) == span.span_sha256,
                 'Conflicting hashes for the same source interval')
    report = tuple(o for o in i.observations if o.scope is EvidenceScope.REPORT)
    head = tuple(o for o in i.observations if o.scope is EvidenceScope.HEAD)
    prior = 0
    report_fields = ('raw_issuer_name', 'report_title_raw', 'publication_raw',
                     'disclosure_type_raw', 'nominal_fiscal_year', 'nominal_fiscal_quarter')
    ranks = tuple(report_fields.index(o.evidence.field) for o in report)
    _require(ranks == tuple(sorted(ranks)), 'Report anchor ordering contradicts direct field layout')
    for o in report:
        _require(prior <= o.span.start_byte and o.span.end_byte_exclusive <= first_header,
                 'Report anchor outside direct report region or overlapping')
        prior = o.span.end_byte_exclusive
    first_report = report[0].span.start_byte if report else first_header
    _require(all(o.span.end_byte_exclusive <= first_report for o in head),
             'Head anchor outside head region')
    by_id = {o.observation_id: o for o in i.observations}
    for st in i.statements:
        prior = st.statement_span.start_byte
        for c in st.contexts:
            _require(c.evidence_id in by_id, 'Missing context cell observation')
            span = by_id[c.evidence_id].span
            _require(span is not None and prior <= span.start_byte < span.end_byte_exclusive
                     <= st.statement_span.end_byte_exclusive, 'Context cell intervals overlap or disagree with position order')
            prior = span.end_byte_exclusive
        header = tuple(o for o in i.observations if o.statement_ordinal == st.statement_ordinal
                       and o.evidence.field in ('presentation_raw_label','presentation_raw','raw_scope_label','raw_scope'))
        prior = st.header_span.start_byte
        header_fields = ('presentation_raw_label', 'presentation_raw', 'raw_scope_label', 'raw_scope')
        ranks = tuple(header_fields.index(o.evidence.field) for o in header)
        _require(ranks == tuple(sorted(ranks)), 'Header selector order mismatch')
        labels = {'presentation_raw_label': 'Presentation Currency',
                  'raw_scope_label': 'Nature of Financial Statements'}
        for o in header:
            _require(prior <= o.span.start_byte and o.span.end_byte_exclusive <= st.header_span.end_byte_exclusive,
                     'Header cells overlap or are outside own header')
            if o.evidence.field in labels:
                _require(' '.join(o.evidence.original_literal.split()) == labels[o.evidence.field],
                         'Incorrect header label')
            prior = o.span.end_byte_exclusive


def assert_statement_presentation_compatible(existing,incoming):
    _require(type(existing) is type(incoming) is StatementPresentation,'Expected statement presentations')
    _require(existing.statement_key==incoming.statement_key,'Statement keys differ')
    if existing.interpretation_fingerprint!=incoming.interpretation_fingerprint or existing.to_json()!=incoming.to_json():
        raise MetadataCollisionError('Statement interpretation collision',existing,incoming)


def assert_metadata_compatible(existing,incoming):
    _require(type(existing) is type(incoming) is MetadataInterpretation,'Expected metadata interpretations')
    _require(existing.snapshot_key==incoming.snapshot_key,'Snapshot keys differ')
    try:
        assert_snapshot_compatible(existing.report_metadata,incoming.report_metadata)
        for old,new in zip(existing.statements,incoming.statements):
            assert_statement_presentation_compatible(old,new)
    except (SnapshotCollisionError,MetadataCollisionError,MetadataRecordError) as exc:
        raise MetadataCollisionError('Metadata snapshot collision',existing,incoming) from exc
    if existing.interpretation_fingerprint!=incoming.interpretation_fingerprint or existing.to_json()!=incoming.to_json():
        raise MetadataCollisionError('Aggregate interpretation collision',existing,incoming)


def assert_statement_mapping_compatible(established,incoming):
    _require(type(established) is type(incoming) is MetadataInterpretation,'Expected metadata interpretations')
    _require(established.report_metadata.report_ref==incoming.report_metadata.report_ref and established.document_size_bytes==incoming.document_size_bytes,'Different physical source reports')
    if established.enumeration_key==incoming.enumeration_key and established.enumeration_fingerprint!=incoming.enumeration_fingerprint:
        raise MetadataCollisionError('Upstream enumeration fingerprint collision',established,incoming)
    if established.physical_mapping!=incoming.physical_mapping:
        raise StatementMappingConflictError('Physical statement mapping changed',established,incoming)


# Resolution works on original-source observations only. No amount parsing.
class _Resolution:
    def __init__(self, acquisition):
        self.a=acquisition
        self.obs=acquisition.observations
        self.index={o.observation_id:i for i,o in enumerate(self.obs)}
        self.issues=[]

    def select(self, *names, ordinal=None):
        return tuple(o for o in self.obs if o.evidence.field in names and (ordinal is None or o.statement_ordinal==ordinal))

    def ids(self, observations):
        return tuple(o.observation_id for o in observations)

    def order(self, ids):
        return tuple(sorted(set(ids),key=self.index.__getitem__))

    def issue(self, name, reason, ids=(), ordinal=None, span=None):
        issue = _decision_issue(name, reason, self.order(ids), ordinal, span)
        if issue is None:
            return
        if issue not in self.issues:
            if len(self.issues)>=self.a.config.max_issues:raise _Budget(ReasonCode.LIMIT_ISSUES)
            self.issues.append(issue)
            self.a.projected.append("issues", issue)
            self.a.projected.append("base_issues", issue.projection)

    def put(self,d,name,state,reason,ids=(),ordinal=None,span=None):
        state=FieldState(state);reason=ReasonCode(reason)
        d[name]=FieldDecision(name,state,self.order(ids),reason)
        self.issue(name,reason,ids,ordinal,span)

    def raw(self,d,name,ordinal=None,labels=False):
        values=self.select(name,ordinal=ordinal)
        ids=self.ids(self.select(name,*((name+'_label',) if labels else ()),ordinal=ordinal))
        value, token = _raw_result(o.evidence.original_literal for o in values)
        self.put(d, name, _state_from_token(token), token.split(':', 1)[1], ids, ordinal)
        return value

    def contexts(self,pair,ordinal):
        from ._metadata_evidence import period_match
        cells=pair.cells; results=[]
        by_pos={(c.row,c.column):c for c in cells}
        q=[c for c in cells if c.observation.evidence.field=='column_qualifier']
        third = by_pos.get((0,3))
        comparative = bool(third and third.observation.evidence.field=='period_context'
                           and third.view.startswith('Pre-Previous Period '))
        width = 3 if comparative else 2
        parents=[by_pos.get((0,i)) for i in range(1,width+1)]
        grid=pair.grid
        def parent_period(c):
            match=period_match(c.view, comparative) if c else None
            return ((match[1],_parse_date(match[3])) if match and not match[2] and not match[4]
                    and c.axis is ContextAxis.COLUMN_HEADER
                    and c.observation.evidence.field=='period_context' else (None,None))
        names, dates = zip(*(parent_period(c) for c in parents))
        ordered = (names == ('Current Period','Previous Period','Pre-Previous Period')
                   and all(dates) and dates[0] > dates[1] > dates[2]) if comparative else (
                       set(names) == {'Current Period','Previous Period'})
        good_grid=(pair.role in self.a.qualified_roles and len(grid)==2 and
                   tuple(x[0] for x in grid[0])==('3',)*(width+1) and len(grid[1])==3*width+1 and grid[1][0][0]=='3' and
                   all(x[0] in (None,'1') for x in grid[1][1:]) and all(x[1] in (None,'1') for row in grid for x in row) and
                   ordered and
                   [(c.row,c.column,c.view) for c in q]==[(1,i,v) for i,v in enumerate(('TC','FC','Total')*width,1)])
        for cell in cells:
            obs=cell.observation;eid=obs.observation_id;ids=(eid,);d={}
            kind={'period_context':ContextKind.PERIOD,'column_qualifier':ContextKind.QUALIFIER,'unclassified_context':ContextKind.UNCLASSIFIED}[obs.evidence.field]
            def put(name,state,reason,extra=()):self.put(d,name,state,reason,ids+extra,ordinal,obs.span)
            def na(name):put(name,'UNKNOWN','NOT_APPLICABLE')
            match=period_match(cell.view, comparative)
            relation=period_kind=duration=start=end=qualifier=parent=None
            if kind is ContextKind.PERIOD:
                relation=_PERIOD_RELATIONS[match[1].removesuffix(' Period')]
                period_kind=PeriodKind.DURATION if match[4] else PeriodKind.INSTANT
                duration='3 Months' if match[2] else None
                for name in ('kind','relation','period_kind'):put(name,'DERIVED','EXPLICIT_LABEL')
                if duration:put('duration_label','OBSERVED','DIRECT_LITERAL')
                else:na('duration_label')
                start=_parse_date(match[3]) if match[4] else None;end=_parse_date(match[4] or match[3])
                if start and end and start>end:
                    start=end=None
                    for name in ('start','end'):put(name,'CONFLICT','REVERSED_INTERVAL')
                else:
                    for name,value in (('start',start),('end',end)):
                        if name=='start' and period_kind is PeriodKind.INSTANT:na(name)
                        else:put(name,'DERIVED' if value else 'UNSUPPORTED','STRICT_DATE_PARSE' if value else 'INVALID_CALENDAR')
                na('qualifier');na('parent_period')
            elif kind is ContextKind.QUALIFIER:
                qualifier=Qualifier(cell.view);put('kind','DERIVED','EXPLICIT_LABEL');put('qualifier','DERIVED','EXACT_TOKEN_MAP')
                for name in ('relation','period_kind','duration_label','start','end'):na(name)
                if good_grid:
                    # Child unit span contained by exactly one parent colspan.
                    child_start=3+cell.column-1
                    parent=next(p.observation.observation_id for j,p in enumerate(parents) if 3+3*j<=child_start<child_start+1<=6+3*j)
                    put('parent_period','DERIVED','EXACT_GRID',(parent,))
                else:put('parent_period','AMBIGUOUS','AMBIGUOUS_ASSOCIATION',tuple(p.observation.observation_id for p in parents if p is not None))
            else:
                prefix=re.match(r'(Current Period|Previous Period)(?: |$)',cell.view)
                if prefix and not cell.both_axes:relation=PeriodRelation.CURRENT if prefix[1]=='Current Period' else PeriodRelation.PREVIOUS
                dimensional = cell.view in ('TC', 'FC', 'Total') and not cell.both_axes
                state,reason=('AMBIGUOUS','AMBIGUOUS_ASSOCIATION') if cell.both_axes else ('MISSING','BLANK') if not cell.view else ('UNSUPPORTED','UNSUPPORTED_TOKEN')
                for name in ('kind','relation','period_kind','duration_label','start','end','qualifier'):
                    if name=='relation' and relation is not None:put(name,'DERIVED','EXPLICIT_LABEL')
                    elif name=='qualifier' and relation is not None:na(name)
                    elif dimensional and name=='kind':put(name,'UNSUPPORTED','UNSUPPORTED_LAYOUT')
                    elif dimensional and name in ('relation','period_kind','duration_label','start','end'):na(name)
                    else:put(name,state,reason)
                na('parent_period')
            result = StatementContext(eid,cell.axis,cell.row,cell.column,kind,obs.evidence.original_literal,relation,period_kind,duration,start,end,*cell.attrs,qualifier,parent,tuple(d[k] for k in sorted(d)))
            self.a.projected.append(("contexts", ordinal), result)
            results.append(result)
        return tuple(results)

    def statement(self,pair,i):
        d={}; role=self.select('statement_role',ordinal=i)[0];role_id=role.observation_id
        def ids(*names):return self.ids(self.select(*names,ordinal=i))
        def put(name,state,reason,links=()):self.put(d,name,state,reason,links,i)
        put('role_raw','DERIVED','EXPLICIT_LABEL',(role_id,))
        raw=self.raw(d,'presentation_raw',i,True); raw_scope=self.raw(d,'raw_scope',i,True)
        mapped, token = _token_result((o.evidence.original_literal for o in self.select('presentation_raw', ordinal=i)),
                                      _MONEY_TOKENS, monetary=True, unknown=(None, None))
        for name in ('currency', 'monetary_scale'):
            put(name, _state_from_token(token), token.split(':', 1)[1], ids('presentation_raw','presentation_raw_label'))
        scope, token = _token_result((o.evidence.original_literal for o in self.select('raw_scope', ordinal=i)),
                                     _SCOPE_TOKENS, unknown=Scope.UNKNOWN)
        put('scope', _state_from_token(token), token.split(':', 1)[1], ids('raw_scope','raw_scope_label'))
        markers=self.select('language_marker',ordinal=i); tokens={o.evidence.original_literal for o in markers}
        language='en' if 'content-en' in tokens else None
        put('language','DERIVED' if language else 'UNKNOWN','APPROVED_PROFILE' if language else 'ABSENT',self.ids(markers))
        mixed_ids=ids('mixed_language_caption')+(self.ids(markers) if {'content-en','content-tr'}<=tokens else ())
        mixed=True if mixed_ids else None
        put('mixed_language_content','OBSERVED' if mixed else 'UNKNOWN','MIXED_LANGUAGE_CUE' if mixed else 'NO_MIXED_CUE',mixed_ids)
        caption=self.raw(d,'first_abstract_caption_raw',i)
        contexts=self.contexts(pair,i)
        short_links = _short_conflict_links(pair.role, contexts)
        if short_links:
            self.issue('contexts', ReasonCode.CONTRADICTORY, short_links, i)
        put('contexts','OBSERVED' if contexts else 'MISSING','POSITIVE_CUE' if contexts else 'ABSENT',tuple(c.evidence_id for c in contexts))
        cues=ids('accounting_caption_cue');put('accounting_caption_cues','OBSERVED' if cues else 'UNKNOWN','POSITIVE_CUE' if cues else 'NOT_APPLICABLE',cues)
        for name in ('functional_currency','per_cell_currency'):put(name,'UNKNOWN','NOT_MODELED',ids('presentation_raw','presentation_raw_label','column_qualifier'))
        result = dict(statement_ordinal=i,role_raw=pair.role,header_span=pair.header,statement_span=pair.statement,role_evidence_id=role_id,presentation_raw=raw,currency=mapped[0],monetary_scale=mapped[1],raw_scope=raw_scope,scope=scope,language=language,mixed_language_content=mixed,first_abstract_caption_raw=caption,decisions=tuple(d[k] for k in sorted(d)),contexts=contexts)
        # The report key and both derived hashes have known encoded lengths,
        # independent of their eventual contents (ASCII SHA-256 digests).
        key = (f'sha256:{self.a.digest}:report:0', SCHEMA, EXTRACTOR, '0'*64, '0'*64)
        skeleton = dict(result, contexts=(), report_snapshot_key=key,
                        report_snapshot_fingerprint='0'*64, interpretation_fingerprint='0'*64)
        self.a.projected.append('statements', _envelope('StatementPresentation', skeleton))
        return result

    def report(self,source,enumeration):
        statements=[self.statement(p,i) for i,p in enumerate(self.a.pairs)]
        d={};base={};extra={}
        def ids(*names):return self.ids(self.select(*names))
        def put(name,state,reason,links=()):self.put(d,name,state,reason,links)
        for name in ('raw_issuer_name','disclosure_type_raw','publication_raw'):base[name]=self.raw(d,name)
        extra['report_title_raw']=self.raw(d,'report_title_raw')
        extra['report_type_candidate'], token = _report_type_result(
            (o.evidence.original_literal for o in self.select('report_title_raw')),
            (o.evidence.original_literal for o in self.select('disclosure_type_raw')))
        put('report_type_candidate', _state_from_token(token), token.split(':', 1)[1],
            ids('report_title_raw', 'disclosure_type_raw'))
        name_reason=self.a.name_reason
        put('original_name','UNKNOWN' if name_reason else 'OBSERVED',name_reason or ReasonCode.DIRECT_LITERAL,ids('original_name'))
        for name in ('filename_report_group','candidate_filename_disclosure_id','filename_nominal_year','filename_nominal_quarter'):
            selected=self.select(name);v=selected[0].evidence.original_literal if selected else None
            if v is not None and name.startswith('filename_nominal_'):v=int(v)
            state,reason=('UNKNOWN',name_reason) if name_reason else ('UNSUPPORTED','UNSUPPORTED_NAME') if v is None else ('UNSUPPORTED','INVALID_CALENDAR') if v==0 else ('UNVERIFIED','FILENAME_CANDIDATE')
            if v==0:v=None
            (extra if name.startswith('filename_nominal_') else base)[name]=v
            put(name,state,reason,ids(name,'original_name'))
        for name,fn,grammar in (('nominal_fiscal_year','filename_nominal_year',r'[0-9]{4}'),('nominal_fiscal_quarter','filename_nominal_quarter',r'[1-4]')):
            v, token = _nominal_result((o.evidence.original_literal for o in self.select(name)), extra[fn], year=name=='nominal_fiscal_year')
            base[name] = v
            put(name, _state_from_token(token), token.split(':', 1)[1], ids(name, fn) if token=='D:BODY_PRIMARY_WITH_DISAGREEMENT' else ids(name))
        (pdate, dt), (local, lt) = _publication_results(o.evidence.original_literal for o in self.select('publication_raw'))
        extra['publication_date']=pdate; base['publication_local']=local
        put('publication_date', _state_from_token(dt), dt.split(':',1)[1], ids('publication_raw'))
        put('publication_local', _state_from_token(lt), lt.split(':',1)[1], ids('publication_raw'))
        for name in ('publication_timezone','publication_timezone_provenance','publication_time_resolution','publication_utc'):put(name,'UNKNOWN','NO_ZONE_RULES',ids('publication_raw'))
        scope_ids = ids('raw_scope', 'raw_scope_label')
        for name, (v, token) in zip(('scope', 'raw_scope'), _scope_consensus(
                tuple(s['scope'] for s in statements), tuple(s['raw_scope'] for s in statements),
                (o.evidence.original_literal for o in self.select('raw_scope')))):
            base[name] = v
            put(name, _state_from_token(token), token.split(':', 1)[1], scope_ids)
        base['language']='en' if all(s['language']=='en' for s in statements) else None
        put('language','DERIVED' if base['language'] else 'UNKNOWN','APPROVED_PROFILE' if base['language'] else 'INCOMPLETE_SCOPED_EVIDENCE',ids('language_marker','report_title_raw'))
        mixed=tuple(e for s in statements for dec in s['decisions'] if dec.field=='mixed_language_content' and dec.state is FieldState.OBSERVED for e in dec.evidence_ids)
        extra['mixed_language_content']=True if mixed else None;put('mixed_language_content','OBSERVED' if mixed else 'UNKNOWN','MIXED_LANGUAGE_CUE' if mixed else 'NO_MIXED_CUE',mixed)
        for name in ('office_businessgroup','office_businessgroupid','source_encoding','office_generator'):
            _, token = _raw_result(o.evidence.original_literal for o in self.select(name))
            if token == 'C:CONTRADICTORY':
                token = 'S:UNSUPPORTED_LAYOUT'
            put(name, _state_from_token(token), token.split(':',1)[1], ids(name))
        for name,link in (('verified_kap_id',ids('candidate_filename_disclosure_id','identity_or_correction_search_cue')),('verified_issuer_id',ids('raw_issuer_name','office_businessgroup','office_businessgroupid','identity_or_correction_search_cue'))):put(name,'UNVERIFIED','NO_AUTHORITY',link)
        put('verified_correction_of', 'UNVERIFIED', 'NO_CORRECTION_AUTHORITY',
            ids('identity_or_correction_search_cue'))
        put('amendment_indicator', 'UNKNOWN', 'NO_CORRECTION_AUTHORITY',
            ids('identity_or_correction_search_cue', 'disclosure_type_raw'))
        cue=ids('accounting_caption_cue')
        for name in ('ias29_application','restatement_status'):put(name,'UNKNOWN','CAPTION_ONLY' if cue else 'ACCOUNTING_BASIS_NOT_ESTABLISHED',cue)
        put('accounting_caption_cues','OBSERVED' if cue else 'UNKNOWN','POSITIVE_CUE' if cue else 'NOT_APPLICABLE',cue)
        for name,value in (('report_currency','currency'),('report_monetary_scale','monetary_scale')):
            links=ids('presentation_raw','presentation_raw_label');put(name,'UNKNOWN','NOT_MODELED',links)
            if len({s[value] for s in statements if s[value] is not None})>1:self.issue(name,ReasonCode.PRESENTATION_HETEROGENEITY,links)
        coverage=_coverage(statements)
        for name,(value,state,reason,links) in zip(('current_coverage_start','current_coverage_end'),coverage):
            extra[name]=value;put(name,state,reason,links)
        for name,coverage_name in (('fiscal_start','current_coverage_start'),('fiscal_end','current_coverage_end')):put(name,'UNKNOWN','NO_DIRECT_FISCAL_BOUNDS',d[coverage_name].evidence_ids)
        previous=tuple(c.evidence_id for s in statements for c in s['contexts'] if c.relation in _COMPARATIVE_RELATIONS)
        put('comparative_contexts','OBSERVED' if previous else 'UNKNOWN','POSITIVE_CUE' if previous else 'NOT_APPLICABLE',previous)
        end=extra['current_coverage_end'];year=base['nominal_fiscal_year'];quarter=base['nominal_fiscal_quarter']
        if end and ((year is not None and year!=end.year) or (quarter is not None and quarter!=(end.month-1)//3+1)):
            self.issue('current_coverage_end',ReasonCode.CALENDAR_BUCKET_DIFFERENCE,d['current_coverage_end'].evidence_ids+ids('nominal_fiscal_year','nominal_fiscal_quarter'))
        issues=tuple(sorted(self.issues,key=lambda i:i.order_key))
        key=enumeration.interpretation_key
        for decision in d.values():
            self.a.projected.append('report_decisions', decision)
        # Do not construct the accepted legacy model after an already proven
        # canonical overflow. Issue admission has now finished.
        self.a.projected.check()
        _canonical({'evidence': tuple(_LegacyProjection(o.evidence) for o in self.obs),
                    'issues': tuple(i.projection for i in issues)},
                   self.a.config.max_canonical_bytes)
        report=ReportMetadata(enumeration.proposed_report_refs[0],SCHEMA,EXTRACTOR,_effective_config(self.a.config,key),**base,evidence=tuple(o.evidence for o in self.obs),issues=tuple(i.projection for i in issues))
        legacy = {f.name: getattr(report,f.name) for f in fields(report)}
        legacy.update(evidence=(), issues=())
        skeleton = _envelope('MetadataInterpretation', dict(
            document_size_bytes=len(source.raw_bytes), enumeration_key=key,
            enumeration_fingerprint=enumeration.interpretation_fingerprint,
            config=self.a.config, report_metadata={'type':'ReportMetadata','version':2,'data':_LegacyProjection(legacy)},
            observations=(), report_decisions=(), statements=(), issues=(),
            interpretation_fingerprint='0'*64, **extra))
        self.a.projected.add(skeleton)
        self.a.projected.check()
        companions=tuple(StatementPresentation(report.snapshot_key,report.interpretation_fingerprint,**s) for s in statements)
        return MetadataInterpretation(len(source.raw_bytes),key,enumeration.interpretation_fingerprint,self.a.config,report,**extra,observations=self.obs,report_decisions=tuple(d[k] for k in sorted(d)),statements=companions,issues=issues)


def _parse_date(value):
    if not re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}',value):return None
    try:return date(int(value[6:]),int(value[3:5]),int(value[:2]))
    except ValueError:return None


def _publication(value):
    match=re.fullmatch(r'([0-9]{2}\.[0-9]{2}\.[0-9]{4})(?: ([0-9]{2}):([0-9]{2}):([0-9]{2}))?',value)
    if not match:return None,None,'UNSUPPORTED_TOKEN','UNSUPPORTED_TOKEN'
    day=_parse_date(match[1])
    if day is None:return None,None,'INVALID_CALENDAR','INVALID_CALENDAR'
    if match[2] is None:return day,None,'STRICT_DATE_PARSE','DATE_ONLY'
    try:local=datetime(day.year,day.month,day.day,*map(int,match.groups()[1:]))
    except ValueError:return day,None,'STRICT_DATE_PARSE','INVALID_CLOCK'
    return day,local,'STRICT_DATE_PARSE','STRICT_DATE_PARSE'


# Raw source literals and their ASCII-edge parse views are distinct. These
# helpers are used by both resolution and structural consistency checks.
_MONEY_TOKENS = {'TL': ('TRY', 1), '1.000 TL': ('TRY', 1000),
                 '1.000.000 TL': ('TRY', 1000000)}
_SCOPE_TOKENS = {'Consolidated': Scope.CONSOLIDATED,
                 'Unconsolidated': Scope.UNCONSOLIDATED}


def _raw_result(literals):
    values = set(literals)
    if not values:
        return None, 'M:ABSENT'
    if len(values) != 1:
        return None, 'C:CONTRADICTORY'
    value = next(iter(values))
    return value, 'O:DIRECT_LITERAL' if value.strip(SPACE) else 'M:BLANK'


def _token_result(literals, mapping, *, monetary=False, unknown=None):
    views = {value.strip(SPACE) for value in literals}
    if len(views) > 1:
        return unknown, 'C:CONTRADICTORY'
    if not views or views == {''}:
        reason = 'NO_PRESENTATION_TOKEN' if monetary else 'BLANK' if views else 'ABSENT'
        return unknown, 'M:' + reason
    token = next(iter(views))
    if token in mapping:
        return mapping[token], 'D:EXACT_TOKEN_MAP'
    return unknown, 'S:NO_PRESENTATION_TOKEN' if monetary else 'S:UNSUPPORTED_TOKEN'


def _report_type_result(titles, disclosure_types):
    title = {v.strip(SPACE) for v in titles}
    dtype = {v.strip(SPACE) for v in disclosure_types}
    if len(title) > 1 or len(dtype) > 1:
        return None, 'C:CONTRADICTORY'
    if not title or not dtype:
        return None, 'M:ABSENT'
    if title == {''} or dtype == {''}:
        return None, 'M:BLANK'
    if title == {'Financial Report'} and dtype == {'FR'}:
        return ReportType.FINANCIAL_REPORT, 'D:EXACT_TOKEN_MAP'
    return None, 'S:UNSUPPORTED_TOKEN'


def _scope_consensus(scopes, raw_scopes, literals):
    known = {v for v in scopes if v is not Scope.UNKNOWN}
    complete = len(known) == 1 and all(v is not Scope.UNKNOWN for v in scopes)
    scope = next(iter(known)) if complete else Scope.UNKNOWN
    scope_token = ('D:COMPLETE_CONSENSUS' if complete else 'C:SCOPE_HETEROGENEITY'
                   if len(known) > 1 else 'N:INCOMPLETE_SCOPED_EVIDENCE')
    raws = set(raw_scopes)
    raw = next(iter(raws)) if complete and len(raws) == 1 and all(
        v is not None and v.strip(SPACE) for v in raws) else None
    raw_token = ('D:COMPLETE_CONSENSUS' if raw is not None else 'C:SCOPE_HETEROGENEITY'
                 if len(known) > 1 else 'C:CONTRADICTORY' if len(set(literals)) > 1
                 else 'N:INCOMPLETE_SCOPED_EVIDENCE')
    return (scope, scope_token), (raw, raw_token)


def _nominal_result(literals, filename, *, year):
    views = {value.strip(SPACE) for value in literals}
    if len(views) > 1:
        return None, 'C:CONTRADICTORY'
    if not views or views == {''}:
        return None, 'M:BLANK' if views else 'M:ABSENT'
    token = next(iter(views))
    if not re.fullmatch(r'[0-9]{4}' if year else r'[1-4]', token):
        return None, 'S:UNSUPPORTED_TOKEN'
    value = int(token)
    if value == 0:
        return None, 'S:INVALID_CALENDAR'
    return value, ('D:BODY_PRIMARY_WITH_DISAGREEMENT' if filename is not None and filename != value
                   else 'D:STRICT_INTEGER_PARSE')


def _publication_results(literals):
    views = {value.strip(SPACE) for value in literals}
    if len(views) > 1:
        return (None, 'C:CONTRADICTORY'), (None, 'C:CONTRADICTORY')
    if not views or views == {''}:
        missing = (None, 'M:BLANK' if views else 'M:ABSENT')
        return missing, missing
    day, local, dr, lr = _publication(next(iter(views)))
    return ((day, ('D:' if day is not None else 'S:') + dr),
            (local, ('D:' if local is not None else 'N:' if lr == 'DATE_ONLY' else 'S:') + lr))


def _check_value_decision(decisions, name, actual, expected, token, evidence_ids=None):
    _require(type(actual) is type(expected) and actual == expected,
             f'{name}: typed value contradicts evidence')
    _check_decision(decisions[name], token, evidence_ids)


def _validate_context_fields(context, decisions):
    """Validate local component semantics; exact br placement needs source replay.

    A recognized period's literal must admit the grammar with only ASCII
    whitespace/virtual br at separators. Do not infer a parse view for an
    unclassified cell from the literal alone.
    """
    c = context
    tokens = set(re.split(r'[ \t\r\n\f]+', c.class_raw or ''))
    col, row = 'context-header' in tokens, 'taxonomy-context-cell' in tokens
    _require(col or row, 'Context lacks a marked axis')
    _require(c.axis is (ContextAxis.COLUMN_HEADER if col else ContextAxis.ROW_BLOCK),
             'Context axis contradicts class markers')
    own = (c.evidence_id,)
    def check(name, token):
        _check_decision(decisions[name], token, own)
    def na(*names):
        for name in names:
            check(name, 'N:NOT_APPLICABLE')
    if c.kind is ContextKind.PERIOD:
        _require(not (col and row), 'Period has ambiguous axis')
        # A br can supply a space that is absent from the decoded literal.
        # Only the grammar's separators can be supplied this way, never digits.
        dmy = r'([0-9]{2}\.[0-9]{2}\.[0-9]{4})'
        literal = c.raw_literal.strip(SPACE)
        ws = r'[ \t\r\n\f]*'
        match = re.fullmatch(r'(Current|Previous|Pre-Previous)' + ws + r'Period(?:' + ws + r'(3' + ws + r'Months))?' + ws + dmy + r'(?:' + ws + '-' + ws + dmy + r')?', literal)
        _require(match is not None and not (match[2] and not match[4]),
                 'Period literal cannot support the claimed grammar')
        relation = _PERIOD_RELATIONS[match[1]]
        _require(relation is not PeriodRelation.PRE_PREVIOUS or (col and c.row_ordinal == 0
                 and c.cell_ordinal == 3 and not match[2] and not match[4]), 'Invalid third instant anchor')
        kind = PeriodKind.DURATION if match[4] else PeriodKind.INSTANT
        _require(c.relation is relation and c.period_kind is kind and
                 c.duration_label == ('3 Months' if match[2] else None),
                 'Period components contradict literal')
        for name in ('kind', 'relation', 'period_kind'):
            check(name, 'D:EXPLICIT_LABEL')
        check('duration_label', 'O:DIRECT_LITERAL' if match[2] else 'N:NOT_APPLICABLE')
        start = _parse_date(match[3]) if match[4] else None
        end = _parse_date(match[4] or match[3])
        reverse = start is not None and end is not None and start > end
        for name, value in (('start', start), ('end', end)):
            token = ('C:REVERSED_INTERVAL' if reverse else 'N:NOT_APPLICABLE' if name == 'start' and not match[4]
                     else 'D:STRICT_DATE_PARSE' if value is not None else 'S:INVALID_CALENDAR')
            _check_value_decision(decisions, name, getattr(c, name), None if reverse else value, token, own)
        na('qualifier', 'parent_period')
    elif c.kind is ContextKind.QUALIFIER:
        _require(col and not row and 'taxonomy-dimensional-header-cell' in tokens and
                 c.raw_literal.strip(SPACE) == c.qualifier.value, 'Qualifier contradicts literal or class')
        check('kind', 'D:EXPLICIT_LABEL')
        check('qualifier', 'D:EXACT_TOKEN_MAP')
        na('relation', 'period_kind', 'duration_label', 'start', 'end')
        if c.parent_period_evidence_id is not None:
            _require(set(decisions['parent_period'].evidence_ids) == {c.evidence_id, c.parent_period_evidence_id},
                     'Resolved qualifier must cite only child and parent')
            _check_decision(decisions['parent_period'], 'D:EXACT_GRID')
        else:
            _require(_decision_token(decisions['parent_period']) in
                     ('A:AMBIGUOUS_ASSOCIATION', 'S:UNSUPPORTED_LAYOUT'), 'Unresolved qualifier parent state')
    else:
        literal = re.sub(r'[ \t\r\n\f]+', ' ', c.raw_literal).strip(SPACE)
        # A raw token may contain an invisible markup boundary: T<br>C
        # decodes to TC but its parse view is T C. Layout versus unsupported
        # token therefore cannot always be determined from the literal alone.
        dim = decisions['kind'].reason_code is ReasonCode.UNSUPPORTED_LAYOUT
        _require(not dim or (literal in ('TC', 'FC', 'Total') and not (col and row)),
                 'Unsupported layout requires a recognized dimensional cue')
        reason = ('A:AMBIGUOUS_ASSOCIATION' if col and row else
                  'M:BLANK' if not literal else
                  'S:UNSUPPORTED_LAYOUT' if dim else 'S:UNSUPPORTED_TOKEN')
        check('kind', reason)
        # Exact recognized relation prefix (including virtual br separators)
        # is established by the source selector, not by decoded text alone.
        for name in ('relation', 'period_kind', 'duration_label', 'start', 'end', 'qualifier'):
            if name == 'relation' and c.relation is not None:
                prefix = 'Current' if c.relation is PeriodRelation.CURRENT else 'Previous'
                _require(not (col and row) and re.match(prefix + r'[ \t\r\n\f]*Period', c.raw_literal.strip(SPACE)),
                         'Unclassified relation contradicts literal')
                check(name, 'D:EXPLICIT_LABEL')
            elif name == 'qualifier' and c.relation is not None:
                na(name)
            elif dim and not (col and row) and name in ('relation', 'period_kind', 'duration_label', 'start', 'end'):
                na(name)
            else:
                check(name, 'S:UNSUPPORTED_TOKEN' if reason == 'S:UNSUPPORTED_LAYOUT' else reason)
        na('parent_period')


def _validate_statement_fields(statement, decisions, observations):
    s = statement
    def select(*names):
        return tuple(o for o in observations if o.evidence.field in names)
    def ids(*names):
        return tuple(o.observation_id for o in select(*names))
    def literals(name):
        return tuple(o.evidence.original_literal for o in select(name))
    def value(name, expected, token, links=None):
        _check_value_decision(decisions, name, getattr(s, name), expected, token, links)
    _require(ids('statement_role') == (s.role_evidence_id,), 'Statement must have exactly one role anchor')
    _require(len(ids('first_abstract_caption_raw')) <= 1, 'Multiple first abstract captions')
    for name in ('presentation_raw', 'raw_scope', 'first_abstract_caption_raw'):
        expected, token = _raw_result(literals(name))
        value(name, expected, token, ids(name, name + '_label'))
    money, token = _token_result(literals('presentation_raw'), _MONEY_TOKENS, monetary=True, unknown=(None, None))
    for name, expected in zip(('currency', 'monetary_scale'), money):
        value(name, expected, token, ids('presentation_raw', 'presentation_raw_label'))
    scope, token = _token_result(literals('raw_scope'), _SCOPE_TOKENS, unknown=Scope.UNKNOWN)
    value('scope', scope, token, ids('raw_scope', 'raw_scope_label'))
    markers = set(literals('language_marker'))
    _require(len(markers) == len(ids('language_marker')), 'Repeated statement language token')
    language = 'en' if 'content-en' in markers else None
    value('language', language, 'D:APPROVED_PROFILE' if language else 'N:ABSENT', ids('language_marker'))
    mixed_links = ids('mixed_language_caption', *('language_marker',) if {'content-en', 'content-tr'} <= markers else ())
    value('mixed_language_content', True if mixed_links else None,
          'O:MIXED_LANGUAGE_CUE' if mixed_links else 'N:NO_MIXED_CUE', mixed_links)
    _check_decision(decisions['role_raw'], 'D:EXPLICIT_LABEL', (s.role_evidence_id,))
    context_ids = tuple(c.evidence_id for c in s.contexts)
    _check_decision(decisions['contexts'], 'O:POSITIVE_CUE' if context_ids else 'M:ABSENT', context_ids)
    _require(set(context_ids) == set(ids('period_context', 'column_qualifier', 'unclassified_context')),
             'Context inventory is incomplete or unrelated')
    cues = ids('accounting_caption_cue')
    _check_decision(decisions['accounting_caption_cues'], 'O:POSITIVE_CUE' if cues else 'N:NOT_APPLICABLE', cues)
    for name in ('functional_currency', 'per_cell_currency'):
        _check_decision(decisions[name], 'N:NOT_MODELED', ids('presentation_raw', 'presentation_raw_label', 'column_qualifier'))


def _validate_report_fields(interpretation, decisions):
    i, base = interpretation, interpretation.report_metadata
    obs = i.observations
    def select(*names):
        return tuple(o for o in obs if o.evidence.field in names)
    def ids(*names):
        return tuple(o.observation_id for o in select(*names))
    def literals(name):
        return tuple(o.evidence.original_literal for o in select(name))
    def value(owner, name, expected, token, links=None):
        _check_value_decision(decisions, name, getattr(owner, name), expected, token, links)
    for owner, name in ((base, 'raw_issuer_name'), (base, 'disclosure_type_raw'), (base, 'publication_raw'), (i, 'report_title_raw')):
        expected, token = _raw_result(literals(name))
        value(owner, name, expected, token, ids(name))
    report_type, token = _report_type_result(literals('report_title_raw'), literals('disclosure_type_raw'))
    value(i, 'report_type_candidate', report_type, token, ids('report_title_raw', 'disclosure_type_raw'))
    names = literals('original_name')
    _require(len(names) <= 1, 'Multiple original names')
    name = names[0] if names else None
    name_reason = _decision_token(decisions['original_name'])
    if name is not None:
        _check_decision(decisions['original_name'], 'O:DIRECT_LITERAL', ids('original_name'))
        _require(i.config.filename_policy == 'original-name-v1', 'Unexpected filename evidence')
    else:
        _require(name_reason == ('N:NAME_UNAVAILABLE' if i.config.filename_policy == 'unavailable-v1' else 'N:NAME_UNAVAILABLE_OR_PATH'), 'Wrong unavailable-name decision')
        _check_decision(decisions['original_name'], name_reason, ())
    match = _FILENAME.fullmatch(name) if name is not None else None
    for index, (owner, field_name) in enumerate(((base, 'filename_report_group'), (base, 'candidate_filename_disclosure_id'),
                                                (i, 'filename_nominal_year'), (i, 'filename_nominal_quarter')), 1):
        expected_literal = match[index] if match else None
        _require(literals(field_name) == ((expected_literal,) if match else ()), 'Filename token inventory mismatch')
        expected = int(expected_literal) if match and index >= 3 else expected_literal
        token = name_reason if name is None else 'S:UNSUPPORTED_NAME' if not match else 'S:INVALID_CALENDAR' if expected == 0 else 'U:FILENAME_CANDIDATE'
        value(owner, field_name, None if expected == 0 else expected, token, ids('original_name', field_name))
    for field_name, filename, year in (('nominal_fiscal_year','filename_nominal_year',True), ('nominal_fiscal_quarter','filename_nominal_quarter',False)):
        expected, token = _nominal_result(literals(field_name), getattr(i, filename), year=year)
        value(base, field_name, expected, token, ids(field_name, filename) if token == 'D:BODY_PRIMARY_WITH_DISAGREEMENT' else ids(field_name))
    for (owner, field_name), (expected, token) in zip(((i,'publication_date'), (base,'publication_local')), _publication_results(literals('publication_raw'))):
        value(owner, field_name, expected, token, ids('publication_raw'))
    for field_name in ('publication_timezone','publication_timezone_provenance','publication_time_resolution','publication_utc'):
        value(base, field_name, None, 'N:NO_ZONE_RULES', ids('publication_raw'))
    for field_name in ('office_businessgroup','office_businessgroupid','source_encoding','office_generator'):
        _, token = _raw_result(literals(field_name))
        if token == 'C:CONTRADICTORY':
            token = 'S:UNSUPPORTED_LAYOUT'
        _check_decision(decisions[field_name], token, ids(field_name))
    scope_links = ids('raw_scope', 'raw_scope_label')
    for field_name, (expected, token) in zip(('scope', 'raw_scope'), _scope_consensus(
            tuple(s.scope for s in i.statements), tuple(s.raw_scope for s in i.statements), literals('raw_scope'))):
        value(base, field_name, expected, token, scope_links)
    language = 'en' if all(s.language == 'en' for s in i.statements) else None
    value(base, 'language', language, 'D:APPROVED_PROFILE' if language else 'N:INCOMPLETE_SCOPED_EVIDENCE', ids('language_marker','report_title_raw'))
    mixed = {eid for s in i.statements for d in s.decisions if d.field == 'mixed_language_content' and d.state is FieldState.OBSERVED for eid in d.evidence_ids}
    value(i, 'mixed_language_content', True if mixed else None, 'O:MIXED_LANGUAGE_CUE' if mixed else 'N:NO_MIXED_CUE', tuple(o.observation_id for o in obs if o.observation_id in mixed))
    for field_name, names in (('verified_kap_id', ('candidate_filename_disclosure_id','identity_or_correction_search_cue')),
                              ('verified_issuer_id', ('raw_issuer_name','office_businessgroup','office_businessgroupid','identity_or_correction_search_cue'))):
        value(base, field_name, None, 'U:NO_AUTHORITY', ids(*names))
    value(base, 'verified_correction_of', None, 'U:NO_CORRECTION_AUTHORITY', ids('identity_or_correction_search_cue'))
    _check_decision(decisions['amendment_indicator'], 'N:NO_CORRECTION_AUTHORITY', ids('identity_or_correction_search_cue','disclosure_type_raw'))
    cues = ids('accounting_caption_cue')
    for field_name in ('ias29_application','restatement_status'):
        _check_decision(decisions[field_name], 'N:CAPTION_ONLY' if cues else 'N:ACCOUNTING_BASIS_NOT_ESTABLISHED', cues)
    _check_decision(decisions['accounting_caption_cues'], 'O:POSITIVE_CUE' if cues else 'N:NOT_APPLICABLE', cues)
    for field_name in ('report_currency','report_monetary_scale'):
        _check_decision(decisions[field_name], 'N:NOT_MODELED', ids('presentation_raw','presentation_raw_label'))
    previous = {c.evidence_id for s in i.statements for c in s.contexts if c.relation in _COMPARATIVE_RELATIONS}
    _check_decision(decisions['comparative_contexts'], 'O:POSITIVE_CUE' if previous else 'N:NOT_APPLICABLE', tuple(o.observation_id for o in obs if o.observation_id in previous))
    # Check consistency with the currently implemented coverage algorithm. Its
    # independent C1 behavior and remaining design cases are CP04's remit.
    coverage = _coverage([{'role_raw':s.role_raw, 'contexts':s.contexts} for s in i.statements])
    for field_name, (expected, state, reason, links) in zip(('current_coverage_start','current_coverage_end'), coverage):
        token = _STATE_SHORT[FieldState(state)] + ':' + reason
        value(i, field_name, expected, token, tuple(o.observation_id for o in obs if o.observation_id in set(links)))
    for field_name, coverage_name in (('fiscal_start','current_coverage_start'),('fiscal_end','current_coverage_end')):
        value(base, field_name, None, 'N:NO_DIRECT_FISCAL_BOUNDS', decisions[coverage_name].evidence_ids)


# Structural roles are not official taxonomy identifiers. These sets match
# the reviewed enumeration role profiles, including equity's different axis.
_INSTANT_ROLES = frozenset(('210015', '210011', '210500', '210004'))
_EQUITY_ROLES = frozenset(('610000', '610003', '610004'))
_SHORT_ROLES = frozenset(('310003', '310017', '420005', '310010', '310002', '310004', '310030', '410000'))


def _coverage(statements):
    """Independent endpoints, with physical-position tie-breaks for blockers."""
    endpoints = []
    for attr in ('start', 'end'):
        values, links, blockers, shorts = [], [], [], []

        def block(priority, position, state, reason):
            blockers.append((priority, position, state, reason))

        for ordinal, statement in enumerate(statements):
            suffix = statement['role_raw'].rsplit('_', 1)[1]
            instant = suffix in _INSTANT_ROLES
            if attr == 'start' and instant:
                continue
            axis = ContextAxis.ROW_BLOCK if suffix in _EQUITY_ROLES else ContextAxis.COLUMN_HEADER
            expected = PeriodKind.INSTANT if instant else PeriodKind.DURATION
            eligible = False
            for ctx in statement['contexts']:
                if ctx.relation in _COMPARATIVE_RELATIONS or ctx.kind is ContextKind.QUALIFIER:
                    continue
                position = (ordinal, ctx.row_ordinal, ctx.cell_ordinal)
                links.append(ctx.evidence_id)
                if (ctx.kind is ContextKind.PERIOD and ctx.relation is PeriodRelation.CURRENT
                        and ctx.axis is axis and ctx.period_kind is expected):
                    if ctx.duration_label is not None:
                        if suffix in _SHORT_ROLES:
                            shorts.append((position, ctx))
                        else:
                            block(2, position, 'UNSUPPORTED', 'UNSUPPORTED_LAYOUT')
                        continue
                    eligible = True
                    value = getattr(ctx, attr)
                    if value is not None:
                        values.append((position, value))
                    else:
                        dec = next(d for d in ctx.decisions if d.field == attr)
                        if dec.state is FieldState.CONFLICT:
                            block(4, position, 'CONFLICT', 'REVERSED_INTERVAL')
                        else:
                            block(2, position, 'UNSUPPORTED', dec.reason_code.value)
                else:
                    dec = next(d for d in ctx.decisions if d.field == 'kind')
                    if dec.reason_code is ReasonCode.UNSUPPORTED_LAYOUT or ctx.kind is ContextKind.PERIOD:
                        block(2, position, 'UNSUPPORTED', 'UNSUPPORTED_LAYOUT')
                    elif dec.reason_code is ReasonCode.BLANK:
                        block(1, position, 'MISSING', 'MISSING_REQUIRED_CONTEXT')
                    elif dec.state is FieldState.AMBIGUOUS or ctx.relation is None:
                        block(3, position, 'AMBIGUOUS', 'AMBIGUOUS_ASSOCIATION')
                    else:
                        block(2, position, 'UNSUPPORTED', dec.reason_code.value)
            if not eligible:
                block(1, (ordinal, -1, -1), 'MISSING', 'MISSING_REQUIRED_CONTEXT')
        known = {value for _, value in values}
        if len(known) > 1:
            # All incompatible required anchors participate; the earliest
            # contributing position supplies the physical tie-break.
            block(4, values[0][0], 'CONFLICT', 'CONTRADICTORY')
        consensus = values[0][1] if values and not blockers else None
        # Supplementary periods can contradict known required evidence but
        # cannot supply missing required dates. Start containment compares
        # only against an independently established full start.
        for position, ctx in shorts:
            if attr == 'end':
                if ctx.end is None:
                    dec = next(d for d in ctx.decisions if d.field == 'end')
                    if dec.state is FieldState.CONFLICT:
                        block(4, position, 'CONFLICT', 'REVERSED_INTERVAL')
                    else:
                        block(2, position, 'UNSUPPORTED', dec.reason_code.value)
                elif any(ctx.end != value for _, value in values):
                    conflict_pos = min([position] + [p for p, value in values if value != ctx.end])
                    block(4, conflict_pos, 'CONFLICT', 'CONTRADICTORY')
            elif ctx.start is not None and consensus is not None and ctx.start < consensus:
                block(4, min(position, values[0][0]), 'CONFLICT', 'CONTRADICTORY')
        if blockers:
            _, _, state, reason = min(blockers, key=lambda x: (-x[0], x[1]))
            endpoints.append([None, state, reason, tuple(links)])
        else:
            endpoints.append([values[0][1], 'DERIVED', 'COMPLETE_CONSENSUS', tuple(links)])
    if endpoints[0][0] is not None and endpoints[1][0] is not None and endpoints[0][0] > endpoints[1][0]:
        for endpoint in endpoints:
            endpoint[:3] = [None, 'CONFLICT', 'REVERSED_INTERVAL']
    return tuple(tuple(endpoint) for endpoint in endpoints)


def _bounded_notes(notes, truncated=False):
    """Run-only native notes, retaining a UTF-8 prefix, never canonical data."""
    result = []
    for note in notes:
        if len(result) == 32:
            truncated = True
            break
        # At most 512 characters can fit into 512 UTF-8 bytes.
        raw = note[:512].encode('utf-8')
        truncated = truncated or len(note) > 512 or len(raw) > 512
        result.append(raw[:512].decode('utf-8', 'ignore'))
    return tuple(result), truncated


def extract_metadata(source: IngestedSource, enumeration: EnumerationInterpretation, *, config: MetadataConfig=MetadataConfig(), established_enumeration: Optional[EnumerationInterpretation]=None, established_metadata: Optional[MetadataInterpretation]=None) -> MetadataRun:
    """Replay exact physical proof, acquire and resolve a candidate, check guards."""
    from ._metadata_evidence import Acquisition
    from .enumeration import (EnumerationSourceVerificationError, EnumerationInterpretationCollisionError,
                              EnumerationMappingConflictError, ParserProfile)
    _require(type(source) is IngestedSource and type(enumeration) is EnumerationInterpretation and type(config) is MetadataConfig,'Invalid extractor arguments')
    _require(established_metadata is None or type(established_metadata) is MetadataInterpretation,'Invalid established metadata')
    try:verified=verify_source_interpretation(source,enumeration,established=established_enumeration)
    except EnumerationSourceVerificationError as exc:
        reason = (ReasonCode.SOURCE_MISMATCH
                  if source.document.sha256 != enumeration.document_sha256
                  or len(source.raw_bytes) != enumeration.size_bytes else
                  ReasonCode.PROFILE_MISMATCH
                  if enumeration.parser_profile != ParserProfile.current() else
                  ReasonCode.INVALID_SOURCE_PROOF)
        raise MetadataSourceVerificationError('Enumeration replay failed', established_metadata,
                                              enumeration, reason=reason) from exc
    except EnumerationInterpretationCollisionError as exc:raise MetadataCollisionError('Enumeration collision',established_metadata,enumeration) from exc
    except EnumerationMappingConflictError as exc:raise StatementMappingConflictError('Enumeration mapping conflict',established_metadata,enumeration) from exc
    enum=verified.interpretation; key=enum.interpretation_key; fingerprint=enum.interpretation_fingerprint
    if established_metadata is not None:
        _require(established_metadata.enumeration_key[0]==key[0] and established_metadata.document_size_bytes==enum.size_bytes,'Different established source')
        if established_metadata.enumeration_key==key and established_metadata.enumeration_fingerprint!=fingerprint:raise MetadataCollisionError('Upstream enumeration fingerprint collision',established_metadata,enum)
    reason=None;interpretation=None
    if enum.status is not Status.COMPLETE:status=ExtractionStatus.NOT_ENUMERATED;reason=ReasonCode.UPSTREAM_NONCOMPLETE
    elif enum.enumerator_version!='enumeration-v2':status=ExtractionStatus.UNSUPPORTED_EXTRACTION_PROFILE;reason=ReasonCode.UNVERIFIED_PROFILE
    else:
        try:
            interpretation=_Resolution(Acquisition(source,enum,config)).report(source,enum)
            status=ExtractionStatus.EXTRACTED
        except _Budget as exc:status=ExtractionStatus.RESOURCE_LIMIT;reason=exc.reason
        except _Profile:status=ExtractionStatus.UNSUPPORTED_EXTRACTION_PROFILE;reason=ReasonCode.UNVERIFIED_PROFILE
    issues=()
    if reason:
        code,severity,stage=_ISSUE_RULES[reason];issues=(MetadataIssue(code,stage,severity,EvidenceScope.REPORT,None,'extraction',(),None,reason),)
    notes,truncated=_bounded_notes(verified.native_diagnostics, verified.native_log_truncated)
    run=MetadataRun(source.capture,key,fingerprint,status,interpretation,issues,notes,truncated)
    if established_metadata is not None:
        if interpretation is None:raise StatementMappingConflictError('Failed metadata promotion',established_metadata,run)
        assert_statement_mapping_compatible(established_metadata,interpretation)
        if established_metadata.snapshot_key==interpretation.snapshot_key:assert_metadata_compatible(established_metadata,interpretation)
    return run


def verify_source_metadata(source: IngestedSource, enumeration: EnumerationInterpretation, candidate: MetadataInterpretation, *, established_enumeration: Optional[EnumerationInterpretation]=None, established_metadata: Optional[MetadataInterpretation]=None) -> MetadataRun:
    _require(type(candidate) is MetadataInterpretation,'Expected metadata candidate')
    run=extract_metadata(source,enumeration,config=candidate.config,established_enumeration=established_enumeration,established_metadata=established_metadata)
    actual=run.interpretation
    if actual is None or actual.snapshot_key!=candidate.snapshot_key or actual.interpretation_fingerprint!=candidate.interpretation_fingerprint or actual.to_json()!=candidate.to_json():
        raise MetadataSourceVerificationError('Metadata source replay disagrees with candidate',candidate,run)
    return run
