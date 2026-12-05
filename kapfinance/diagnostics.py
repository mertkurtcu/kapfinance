"""Internal, nonpersistent source-ingestion diagnostics."""
from dataclasses import dataclass
from enum import Enum
from typing import Optional
from uuid import UUID


class IssueCode(str, Enum):
    SOURCE_NOT_FOUND = "SOURCE_NOT_FOUND"
    SOURCE_READ_FAILED = "SOURCE_READ_FAILED"
    EMPTY_SOURCE = "EMPTY_SOURCE"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    INVALID_CAPTURE_ID = "INVALID_CAPTURE_ID"
    INVALID_CAPTURE_RECORD = "INVALID_CAPTURE_RECORD"
    CAPTURE_ID_MISMATCH = "CAPTURE_ID_MISMATCH"
    CAPTURE_PAYLOAD_COLLISION = "CAPTURE_PAYLOAD_COLLISION"
    INCONSISTENT_SOURCE = "INCONSISTENT_SOURCE"
    RESOURCE_LIMIT_EXCEEDED = "RESOURCE_LIMIT_EXCEEDED"


@dataclass(frozen=True)
class Diagnostic:
    """An issue with available attempt context, not a durable catalog record.

    A capture_id here may be a caller-supplied attempted identity. It does not
    imply that a capture was successfully constructed or stored.
    """

    code: IssueCode
    message: str
    source_namespace: Optional[str] = None
    original_locator: Optional[str] = None
    capture_id: Optional[UUID] = None

    def __post_init__(self) -> None:
        if type(self.code) is not IssueCode:
            raise ValueError("Expected an IssueCode")
        if type(self.message) is not str or not self.message.strip():
            raise ValueError("Expected a nonblank diagnostic message")
        for value in (self.source_namespace, self.original_locator):
            if value is not None and type(value) is not str:
                raise ValueError("Diagnostic source context must be text or None")
        if self.capture_id is not None and type(self.capture_id) is not UUID:
            raise ValueError("Diagnostic capture identity must be UUID or None")


class SourceContractError(ValueError):
    """A typed failure carrying an immutable, in-memory diagnostic."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(f"{diagnostic.code.value}: {diagnostic.message}")


class SourceIngestionError(SourceContractError):
    """An ingestion attempt failed; no successful result is returned."""
