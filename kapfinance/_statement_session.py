"""Read several statement roles against one verified capture at a time."""

from typing import Dict, Iterator, List, Optional, Tuple

from ._company_catalog import CatalogFiling
from ._equity_statement import parse_equity_statement
from ._filing_selection import Filing, nominal_period
from ._general_statement import GeneralStatement, _VerifiedStatementSource, parse_statement
from ._local_archive import LocalFiling
from ._statement_layouts import _LAYOUTS
from .metadata import MetadataInterpretation, StatementPresentation, verify_source_metadata
from .models import EvidenceKind, ResolutionStatus, SourceLocation


def read_statements(
    record: Filing, presentations: Dict[str, StatementPresentation], *, allow_profile_replay: bool,
) -> Iterator[Tuple[Tuple[str, ...], GeneralStatement]]:
    """Load and verify once, then parse each selected physical statement exactly once."""
    inputs = record.statement_inputs(allow_profile_replay=allow_profile_replay)
    verified = _VerifiedStatementSource(*inputs)
    # A combined income statement can supply two requested views.
    views: Dict[int, List[str]] = {}
    for kind, presentation in presentations.items():
        views.setdefault(presentation.statement_ordinal, []).append(kind)
    for ordinal, kinds in views.items():
        kind = kinds[0]
        presentation = presentations[kind]
        if kind == "equity statement":
            statement = parse_equity_statement(*inputs, verified_source=verified)
        else:
            statement = parse_statement(*inputs, _LAYOUTS[presentation.role_raw], verified_source=verified)
        if statement.presentation != verified.metadata.statements[ordinal]:
            raise ValueError("Parser returned a different statement")
        yield tuple(kinds), statement


def verified_disclosure_id(location: SourceLocation) -> Optional[str]:
    """Return a unique authoritative disclosure ID, independent of the filename."""
    ids = {item.original_literal for item in location.evidence
           if item.field == "kap_disclosure_id" and item.kind is EvidenceKind.AUTHORITATIVE
           and item.resolution_status is ResolutionStatus.VERIFIED}
    return next(iter(ids)) if len(ids) == 1 else None


def report_units(metadata: MetadataInterpretation) -> Tuple[Optional[str], Optional[int]]:
    """Expose each unit only when all statement headers agree on it."""
    currencies = {s.currency for s in metadata.statements}
    scales = {s.monetary_scale for s in metadata.statements}
    return (next(iter(currencies)) if len(currencies) == 1 else None,
            next(iter(scales)) if len(scales) == 1 else None)


def bind_filing(record: Filing, *, allow_profile_replay: bool) -> LocalFiling:
    """Detach a verified filing from its provider without creating a new capture."""
    if not isinstance(record, CatalogFiling):
        return record
    source, enumeration, metadata = record.statement_inputs(allow_profile_replay=allow_profile_replay)
    verify_source_metadata(source, enumeration, metadata)
    replay = metadata if metadata is not record.metadata else None
    return LocalFiling(source, enumeration, record.metadata, record.execution_id, replay_metadata=replay)


def report_row(record: LocalFiling, ticker: Optional[str]) -> dict:
    """Summarize verified metadata without parsing any statement value cells."""
    source, metadata = record.source, record.metadata
    report = metadata.report_metadata
    currency, scale = report_units(metadata)
    return {
        "period": nominal_period(record),
        "ticker": ticker,
        "candidate_disclosure_id": report.candidate_filename_disclosure_id,
        "kap_disclosure_id": verified_disclosure_id(source.location),
        "publication_date": metadata.publication_date,
        "publication_raw": report.publication_raw,
        "scope": report.scope.value,
        "currency": currency,
        "scale": scale,
        "report_id": report.report_ref.report_id,
        "source": source.location.original_locator,
        "status": "metadata_extracted",
        "issues": report.issues,
        "statement_roles": tuple(s.role_raw for s in metadata.statements),
        "document_sha256": source.document.sha256,
        "capture_id": str(source.capture.capture_id),
        "source_location": source.location,
        "metadata_execution_id": str(record.execution_id),
        "metadata_fingerprint": record.metadata.interpretation_fingerprint,
    }
