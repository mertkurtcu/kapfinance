"""Local, exact-byte ingestion without format detection or interpretation."""
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re
import stat
import sys
from typing import Optional, Tuple, Union
from uuid import UUID

from .capture import (CaptureCollisionError, CaptureEvent, CaptureIdentityError,
                      _validate_capture_details, _validate_capture_id,
                      assert_capture_compatible)
from .diagnostics import Diagnostic, IssueCode, SourceIngestionError
from .models import (Evidence, SourceDocument, SourceLocation, _aware_utc,
                     _nonnegative, _require_verified_evidence, _string,
                     _validate_evidence, _validate_url)

DEFAULT_MAX_BYTES = 64 * 1024 * 1024


def _error(code: IssueCode, message: str, namespace: object = None,
           locator: object = None, capture_id: object = None) -> SourceIngestionError:
    return SourceIngestionError(Diagnostic(
        code, message, namespace if type(namespace) is str else None,
        locator if type(locator) is str else None,
        capture_id if type(capture_id) is UUID else None))


@dataclass(frozen=True)
class SourceDescriptor:
    """Caller-provided source provenance; never used to open archive members."""

    source_namespace: str
    locator_kind: str
    original_locator: str
    original_name: str
    member_occurrence: Optional[int] = None
    verified_url: Optional[str] = None
    evidence: Tuple[Evidence, ...] = ()

    def __post_init__(self) -> None:
        try:
            for value in (self.source_namespace, self.locator_kind,
                          self.original_locator, self.original_name):
                _string(value)
            if self.member_occurrence is not None:
                _nonnegative(self.member_occurrence)
            _validate_evidence(self.evidence)
            if self.verified_url is not None:
                _validate_url(self.verified_url)
                _require_verified_evidence("verified_url", self.verified_url,
                                           self.evidence)
        except ValueError as exc:
            raise _error(IssueCode.INVALID_ARGUMENT, str(exc),
                         self.source_namespace, self.original_locator) from exc


@dataclass(frozen=True)
class IngestedSource:
    """An immutable successful in-memory import, not a catalog insertion."""

    document: SourceDocument
    capture: CaptureEvent
    raw_bytes: bytes

    def __post_init__(self) -> None:
        if (type(self.document) is not SourceDocument
                or type(self.capture) is not CaptureEvent
                or type(self.raw_bytes) is not bytes):
            raise _error(IssueCode.INVALID_ARGUMENT,
                         "Expected document, capture and immutable bytes")
        actual = SourceDocument.from_bytes(self.raw_bytes)
        if (self.document.sha256 != actual.sha256
                or self.document.size_bytes != actual.size_bytes
                or self.capture.location.document_sha256 != actual.sha256):
            raise _error(IssueCode.INCONSISTENT_SOURCE,
                         "Document, capture location and exact bytes disagree",
                         self.location.source_namespace,
                         self.location.original_locator, self.capture.capture_id)

    @property
    def location(self) -> SourceLocation:
        """The complete location is stored exactly once, inside the capture."""
        return self.capture.location

    @property
    def diagnostics(self) -> Tuple[Diagnostic, ...]:
        if self.raw_bytes:
            return ()
        return (Diagnostic(IssueCode.EMPTY_SOURCE, "Source has zero bytes",
                           self.location.source_namespace,
                           self.location.original_locator,
                           self.capture.capture_id),)


def _validate_options(source: SourceDescriptor, retrieved_at: Optional[datetime],
                      capture_id: Optional[UUID], capture_method: str,
                      provenance: Optional[str], capture_evidence: Tuple[Evidence, ...],
                      max_bytes: int) -> Optional[datetime]:
    if type(source) is not SourceDescriptor:
        raise _error(IssueCode.INVALID_ARGUMENT, "Expected a SourceDescriptor")
    context = (source.source_namespace, source.original_locator, capture_id)
    try:
        if capture_id is not None:
            _validate_capture_id(capture_id)
    except CaptureIdentityError as exc:
        raise _error(IssueCode.INVALID_CAPTURE_ID, str(exc), *context) from exc
    try:
        if retrieved_at is not None:
            retrieved_at = _aware_utc(retrieved_at)
        _validate_capture_details(capture_method, provenance, capture_evidence)
        if type(max_bytes) is not int or not 0 <= max_bytes < sys.maxsize:
            raise ValueError("max_bytes must be a nonnegative integer below sys.maxsize")
    except (ValueError, OverflowError) as exc:
        raise _error(IssueCode.INVALID_ARGUMENT, str(exc), *context) from exc
    return retrieved_at


def _construct_source(raw: bytes, source: SourceDescriptor,
                      retrieved_at: Optional[datetime], capture_id: Optional[UUID],
                      capture_method: str, provenance: Optional[str],
                      capture_evidence: Tuple[Evidence, ...]) -> IngestedSource:
    document = SourceDocument.from_bytes(raw)
    location = SourceLocation(
        document.sha256, source.source_namespace, source.locator_kind,
        source.original_locator, source.original_name, source.member_occurrence,
        source.verified_url, retrieved_at, source.evidence)
    # An ID is generated only when constructing a successful capture; no clock
    # or file modification timestamp is consulted.
    if capture_id is None:
        capture = CaptureEvent(location, capture_method, provenance=provenance,
                               evidence=capture_evidence)
    else:
        capture = CaptureEvent(location, capture_method, capture_id,
                               provenance, capture_evidence)
    return IngestedSource(document, capture, raw)


def ingest_bytes(raw: bytes, *, source: SourceDescriptor,
                 retrieved_at: Optional[datetime] = None,
                 capture_id: Optional[UUID] = None,
                 capture_method: str = "supplied_bytes",
                 provenance: Optional[str] = None,
                 capture_evidence: Tuple[Evidence, ...] = (),
                 max_bytes: int = DEFAULT_MAX_BYTES) -> IngestedSource:
    """Preserve supplied bytes, including opaque archive members and empty data.

    No format, report identity, filename metadata or archive contents are
    interpreted. A caller-supplied ID requests replay; it does not enforce it.
    """
    retrieved_at = _validate_options(
        source, retrieved_at, capture_id, capture_method, provenance,
        capture_evidence, max_bytes)
    context = (source.source_namespace, source.original_locator, capture_id)
    if type(raw) is not bytes:
        raise _error(IssueCode.INVALID_ARGUMENT, "Expected exact immutable bytes",
                     *context)
    if len(raw) > max_bytes:
        raise _error(IssueCode.RESOURCE_LIMIT_EXCEEDED,
                     "Source exceeds byte limit; full preservation not performed",
                     *context)
    return _construct_source(raw, source, retrieved_at, capture_id,
                             capture_method, provenance, capture_evidence)


def ingest_file(path: Union[str, Path], *, source_namespace: str,
                retrieved_at: Optional[datetime] = None,
                capture_id: Optional[UUID] = None,
                verified_url: Optional[str] = None,
                location_evidence: Tuple[Evidence, ...] = (),
                provenance: Optional[str] = None,
                capture_evidence: Tuple[Evidence, ...] = (),
                max_bytes: int = DEFAULT_MAX_BYTES) -> IngestedSource:
    """Read a trusted local regular file in binary mode, following symlinks.

    A str locator is retained verbatim; a Path is retained as its native text
    representation. The caller must prevent concurrent source modifications
    and supply only trusted paths on local filesystems (not network mounts).
    No directory traversal is performed.
    """
    if not (type(path) is str or isinstance(path, Path)):
        raise _error(IssueCode.INVALID_ARGUMENT, "Expected str or pathlib.Path",
                     source_namespace, capture_id=capture_id)
    original = os.fspath(path)
    context = (source_namespace, original, capture_id)
    # Reject obvious remote and device namespaces before touching the path.
    # Mapped/network mounts are the caller's responsibility.
    if (original.startswith(("\\\\", "//"))
            or re.match(r"^[A-Za-z][A-Za-z0-9+.-]+://", original)):
        raise _error(IssueCode.INVALID_ARGUMENT, "Remote/device locators are not local file paths",
                     *context)
    if not original.strip() or "\x00" in original:
        raise _error(IssueCode.INVALID_ARGUMENT, "Invalid local source path",
                     *context)
    try:
        source = SourceDescriptor(source_namespace, "file", original,
                                  Path(original).name, verified_url=verified_url,
                                  evidence=location_evidence)
    except SourceIngestionError as exc:
        raise _error(exc.diagnostic.code, exc.diagnostic.message, *context) from exc
    retrieved_at = _validate_options(
        source, retrieved_at, capture_id, "local_file", provenance,
        capture_evidence, max_bytes)
    try:
        # Reject nonregular sources before opening (e.g. directories/FIFOs).
        # This is not a race-proof security boundary for untrusted paths.
        if not stat.S_ISREG(os.stat(original).st_mode):
            raise OSError("Expected a regular local file")
        with open(original, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise OSError("Expected a regular local file")
            chunks = []
            remaining = max_bytes + 1
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            if remaining == 0:
                raise _error(IssueCode.RESOURCE_LIMIT_EXCEEDED,
                             "Source exceeds byte limit; full preservation not performed",
                             *context)
            raw = b"".join(chunks)
            del chunks
    except FileNotFoundError as exc:
        raise _error(IssueCode.SOURCE_NOT_FOUND, "Local source not found",
                     *context) from exc
    except (OSError, UnicodeError) as exc:
        raise _error(IssueCode.SOURCE_READ_FAILED, "Cannot read local source",
                     *context) from exc
    return _construct_source(raw, source, retrieved_at, capture_id, "local_file",
                             provenance, capture_evidence)


def assert_source_compatible(existing: IngestedSource,
                             incoming: IngestedSource) -> None:
    """Require capture compatibility and exact raw-byte/document equality."""
    if type(existing) is not IngestedSource or type(incoming) is not IngestedSource:
        raise TypeError("Expected two IngestedSource records")
    assert_capture_compatible(existing.capture, incoming.capture)
    if existing.document != incoming.document or existing.raw_bytes != incoming.raw_bytes:
        raise CaptureCollisionError(Diagnostic(
            IssueCode.CAPTURE_PAYLOAD_COLLISION,
            "Conflicting document or exact bytes for the same capture",
            incoming.location.source_namespace, incoming.location.original_locator,
            incoming.capture.capture_id))
