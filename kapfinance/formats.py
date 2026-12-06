"""Internal byte-format observations; signatures never imply report support."""
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from functools import lru_cache
import hashlib
import json
import re
from typing import Optional, Tuple, Union, get_args, get_origin, get_type_hints


class EnumerationRecordError(ValueError):
    """Malformed or inconsistent enumeration record."""


def _require(condition, message):
    if not condition:
        raise EnumerationRecordError(message)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _digest(value):
    _require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value),
             "Expected lowercase SHA-256 digest")


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def _nonfinite(value):
    raise EnumerationRecordError("Nonfinite JSON number")


def _string(value):
    _require(type(value) is str and bool(value.strip()) and
             not any(0xD800 <= ord(c) <= 0xDFFF for c in value),
             "Expected nonblank Unicode scalar string")


class _Token(str, Enum):
    """String-valued internal enum."""


@lru_cache(maxsize=16)
def _hints(cls):
    return get_type_hints(cls)


class _Record:
    """Private exact v1 envelope codec shared by the new frozen records only."""

    def __post_init__(self):
        for field in fields(self):
            if field.init:
                _typed(getattr(self, field.name),
                       _hints(type(self))[field.name], False)

    def _data(self):
        return {field.name: _encode(getattr(self, field.name))
                for field in fields(self)}

    def _envelope(self):
        return {"type": type(self).__name__, "version": 1, "data": self._data()}

    def to_json(self) -> str:
        return _canonical(self._envelope()).decode("ascii")

    @classmethod
    def _decode(cls, envelope):
        _require(type(envelope) is dict and set(envelope) == {"type", "version", "data"}
                 and envelope["type"] == cls.__name__
                 and type(envelope["version"]) is int and envelope["version"] == 1,
                 "Invalid record envelope")
        data = envelope["data"]
        _require(type(data) is dict and set(data) == {f.name for f in fields(cls)},
                 "Invalid record fields")
        hints = _hints(cls)
        obj = cls(**{f.name: _typed(data[f.name], hints[f.name], True)
                     for f in fields(cls) if f.init})
        _require(_canonical(obj._envelope()) == _canonical(envelope),
                 "Noncanonical values or inconsistent derived fields")
        return obj

    @classmethod
    def from_json(cls, raw: str):
        try:
            _require(type(raw) is str, "Expected JSON text")
            return cls._decode(json.loads(raw, object_pairs_hook=_unique,
                                          parse_constant=_nonfinite))
        except EnumerationRecordError:
            raise
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
            raise EnumerationRecordError("Invalid enumeration JSON") from exc


def _encode(value):
    if isinstance(value, _Record):
        return value._envelope()
    if isinstance(value, Enum):
        return value.value
    if type(value) is tuple:
        return [_encode(v) for v in value]
    if is_dataclass(value):  # accepted CaptureEvent; preserve its exact envelope
        return json.loads(value.to_json())
    return value


def _typed(value, hint, decode):
    origin = get_origin(hint)
    args = get_args(hint)
    if origin is Union and type(None) in args:
        if value is None:
            return None
        return _typed(value, next(t for t in args if t is not type(None)), decode)
    if origin is tuple:
        _require(type(value) is (list if decode else tuple), "Invalid tuple field")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_typed(x, args[0], decode) for x in value)
        _require(len(value) == len(args), "Invalid fixed tuple length")
        return tuple(_typed(x, h, decode) for x, h in zip(value, args))
    if isinstance(hint, type) and issubclass(hint, _Record):
        if decode:
            return hint._decode(value)
        _require(type(value) is hint, "Invalid nested record")
        return value
    if isinstance(hint, type) and issubclass(hint, Enum):
        if decode:
            _require(type(value) is str, "Invalid enum value")
            return hint(value)
        _require(type(value) is hint, "Invalid enum type")
        return value
    if hint in (str, int, bool):
        _require(type(value) is hint, "Invalid scalar type")
        if hint is str:
            _string(value)
        return value
    # The sole external nested type is the accepted CaptureEvent.
    from .capture import CaptureEvent
    _require(hint is CaptureEvent, "Unsupported field type")
    if decode:
        return CaptureEvent.from_json(_canonical(value).decode("ascii"))
    _require(type(value) is CaptureEvent, "Invalid capture")
    return value


class Signature(_Token):
    EMPTY = "EMPTY"
    HTML_PREFIX = "HTML_PREFIX"
    OLE_MAGIC = "OLE_MAGIC"
    ZIP_MAGIC = "ZIP_MAGIC"
    XML_PREFIX = "XML_PREFIX"
    OTHER_TEXT = "OTHER_TEXT"
    UNKNOWN = "UNKNOWN"
    CONFLICT = "CONFLICT"


class BOM(_Token):
    NONE = "NONE"
    UTF8 = "UTF8"
    UTF16_LE = "UTF16_LE"
    UTF16_BE = "UTF16_BE"
    UTF32_LE = "UTF32_LE"
    UTF32_BE = "UTF32_BE"
    OTHER = "OTHER"


class FormatStatus(_Token):
    EMPTY = "EMPTY"
    CANDIDATE = "CANDIDATE"
    CONFIRMED_HTML = "CONFIRMED_HTML"
    AMBIGUOUS = "AMBIGUOUS"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class FormatObservation(_Record):
    document_sha256: str
    size_bytes: int
    detector_version: str
    signature: Signature
    bom: BOM
    encoding_declarations: Tuple[str, ...]
    selected_encoding: Optional[str]
    format_status: FormatStatus

    def __post_init__(self):
        super().__post_init__()
        _digest(self.document_sha256)
        _require(self.size_bytes >= 0, "Negative size")
        _require(len(self.encoding_declarations) <= 256 and
                 all(len(x) <= 256 for x in self.encoding_declarations),
                 "Encoding evidence exceeds v1 bounds")
        _require(self.selected_encoding in (None, "utf-8"), "Unknown encoding")
        _require((self.size_bytes == 0) == (self.signature is Signature.EMPTY)
                 == (self.format_status is FormatStatus.EMPTY), "Empty mismatch")
        _require((self.selected_encoding == "utf-8") ==
                 (self.format_status is FormatStatus.CONFIRMED_HTML),
                 "Encoding confirmation mismatch")
        if self.format_status is FormatStatus.CONFIRMED_HTML:
            _require(self.signature is Signature.HTML_PREFIX and self.bom is BOM.NONE
                     and bool(self.encoding_declarations) and
                     all(x.lower() == "utf-8" for x in self.encoding_declarations),
                     "HTML confirmation lacks encoding evidence")
        if self.format_status is FormatStatus.EMPTY:
            _require(self.bom is BOM.NONE and not self.encoding_declarations
                     and self.document_sha256 == _sha(b""),
                     "Empty observation contains inconsistent evidence")
        candidates = {Signature.HTML_PREFIX, Signature.OLE_MAGIC, Signature.ZIP_MAGIC,
                      Signature.XML_PREFIX}
        if self.format_status is FormatStatus.CANDIDATE:
            _require(self.signature in candidates, "Invalid candidate signature")
        if self.format_status is FormatStatus.UNKNOWN:
            _require(self.signature in {Signature.OTHER_TEXT, Signature.UNKNOWN},
                     "Invalid unknown signature")
        if self.format_status is FormatStatus.AMBIGUOUS:
            _require(self.signature is Signature.CONFLICT or
                     (self.signature is Signature.HTML_PREFIX and
                      len({x.lower() for x in self.encoding_declarations}) > 1),
                     "Missing format conflict evidence")
        if self.signature is Signature.CONFLICT:
            _require(self.format_status is FormatStatus.AMBIGUOUS, "Signature conflict")
        _require(not self.encoding_declarations or self.signature is Signature.HTML_PREFIX,
                 "Encoding declarations require HTML lexical evidence")


_BOMS = ((b"\x00\x00\xfe\xff", BOM.UTF32_BE), (b"\xff\xfe\x00\x00", BOM.UTF32_LE),
         (b"\xef\xbb\xbf", BOM.UTF8), (b"\xff\xfe", BOM.UTF16_LE),
         (b"\xfe\xff", BOM.UTF16_BE))


def observe_format(raw: bytes) -> FormatObservation:
    """Preliminary bounded byte signature, independent of filename or capture.

    Encoding declarations are added only by the bounded lexical stage; a
    prefix hit is deliberately not a confirmed HTML format.
    """
    _require(type(raw) is bytes, "Expected exact immutable bytes")
    bom = BOM.NONE
    prefix = raw[:4096]
    for magic, value in _BOMS:
        if prefix.startswith(magic):
            bom, prefix = value, prefix[len(magic):]
            break
    if bom is BOM.NONE and prefix.startswith((b"+/v8", b"+/v9", b"+/v+", b"+/v/")):
        bom = BOM.OTHER
    p = prefix.lstrip(b" \t\r\n").lower()
    if not raw:
        sig, status = Signature.EMPTY, FormatStatus.EMPTY
    elif bom is not BOM.NONE and prefix.startswith((b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
                                                     b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        sig, status = Signature.CONFLICT, FormatStatus.AMBIGUOUS
    elif raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        sig, status = Signature.OLE_MAGIC, FormatStatus.CANDIDATE
    elif raw.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        sig, status = Signature.ZIP_MAGIC, FormatStatus.CANDIDATE
    elif re.match(br"(?:<html(?=[\s>])|<!doctype\s+html\b)", p):
        sig, status = Signature.HTML_PREFIX, FormatStatus.CANDIDATE
    elif p.startswith(b"<?xml"):
        sig, status = Signature.XML_PREFIX, FormatStatus.CANDIDATE
    else:
        # Do not decode the complete input before the enumeration byte budget.
        try:
            text = prefix.decode("utf-8", errors="strict")
            printable = bool(text) and all(c.isprintable() or c in "\t\r\n" for c in text)
        except UnicodeError:
            printable = False
        sig = Signature.OTHER_TEXT if printable else Signature.UNKNOWN
        status = FormatStatus.UNKNOWN
    return FormatObservation(_sha(raw), len(raw), "format-v1", sig, bom, (), None, status)
