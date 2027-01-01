"""Read several statement roles against one verified capture at a time."""

from typing import Dict, Iterator, List, Tuple

from ._company_catalog import CatalogFiling
from ._equity_statement import parse_equity_statement
from ._filing_selection import Filing, nominal_period
from ._general_statement import GeneralStatement, _VerifiedStatementSource, parse_statement
from ._statement_layouts import _LAYOUTS
from .metadata import StatementPresentation, verify_source_metadata
from .models import EvidenceKind, ResolutionStatus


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


def report_row(record: Filing, ticker: str, *, allow_profile_replay: bool) -> dict:
    """Summarize verified metadata without parsing any statement value cells."""
    source, enumeration, metadata = record.statement_inputs(allow_profile_replay=allow_profile_replay)
    # Directory reads already extracted metadata from these exact bytes in this query.
    if isinstance(record, CatalogFiling):
        verify_source_metadata(source, enumeration, metadata)
    report = metadata.report_metadata
    currencies = {s.currency for s in metadata.statements}
    scales = {s.monetary_scale for s in metadata.statements}
    ids = {item.original_literal for item in source.location.evidence
           if item.field == "kap_disclosure_id" and item.kind is EvidenceKind.AUTHORITATIVE
           and item.resolution_status is ResolutionStatus.VERIFIED}
    return {
        "period": nominal_period(record),
        "ticker": ticker,
        "candidate_disclosure_id": report.candidate_filename_disclosure_id,
        "kap_disclosure_id": next(iter(ids)) if len(ids) == 1 else None,
        "publication_date": metadata.publication_date,
        "publication_raw": report.publication_raw,
        "scope": report.scope.value,
        "currency": next(iter(currencies)) if len(currencies) == 1 else None,
        "scale": next(iter(scales)) if len(scales) == 1 else None,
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
