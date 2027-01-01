"""Project verified statement cells and apply the public DataFrame contracts."""

from typing import List, NamedTuple, Optional

import pandas as pd

from ._equity_statement import equity_row_kind
from ._filing_selection import (
    Filing, FilingQuery, SelectionConflict, income_periods, quarter, requested_quarters,
)
from ._general_statement import GeneralStatement
from ._query_contracts import (
    AmbiguousDataError, CoverageError, DataUnavailableError, PeriodCoverage, UnsupportedStatementError,
    _coverage,
)
from ._standardization import standardize_statement
from ._statement_layouts import _COMPANY_ROLES
from ._wide import row_keys, wide_frame
from .metadata import PeriodKind, PeriodRelation, SourceSpan
from .models import SourceLocation


def observations(
    statement: GeneralStatement, filing: Filing, ticker: Optional[str], query: FilingQuery, *,
    standardized: bool, income_duration: str, wide: bool,
) -> List[dict]:
    """Project bound physical observations without combining rows or values."""
    start, end, comparative = query.start, query.end, query.comparative
    metadata = statement.metadata
    report = metadata.report_metadata
    presentation = statement.presentation
    report_id = report.report_ref.report_id
    issues = {issue.value for issue in statement.issues}
    issues.update(row.issue.value for row in statement.rows if row.issue is not None)
    if issues:
        raise UnsupportedStatementError(
            f"{presentation.role_raw} in {report_id} has unsupported source structure "
            f"({', '.join(sorted(issues))})"
        )

    selected_periods = (income_periods(presentation, income_duration, comparative)
                        if income_duration != "all" else None)
    mappings = {}
    if standardized:
        mapped = standardize_statement(statement)
        mappings = {row.original.row_ordinal: row.mapping for row in mapped.rows}

    source_rows = row_keys(statement) if wide else None
    result = []
    source = {
        "ticker": ticker,
        "report_id": report_id,
        "filing_year": report.nominal_fiscal_year,
        "filing_quarter": report.nominal_fiscal_quarter,
        "publication_date": metadata.publication_date,
        "publication_raw": report.publication_raw,
        "scope": presentation.scope.value,
        "statement_role": presentation.role_raw,
        "statement_ordinal": presentation.statement_ordinal,
        "statement_span": presentation.statement_span,
        "document_sha256": report.report_ref.document_sha256,
        "capture_id": str(statement.capture.capture_id),
        "source_location": statement.capture.location,
        # Identify the original execution, including transient directory reads.
        "metadata_execution_id": str(filing.execution_id),
        "metadata_fingerprint": filing.metadata.interpretation_fingerprint,
    }

    for row in statement.rows:
        account_label = " ".join(row.label.raw_text.split())
        mapping = mappings.get(row.row_ordinal)
        equity_kind = equity_row_kind(row) if presentation.role_raw in _COMPANY_ROLES["equity statement"] else None
        row_contexts = set()
        for cell in row.values:
            period = cell.context
            if (period is None or period.relation is None or period.end is None
                    or period.period_kind is None
                    or (period.period_kind is PeriodKind.DURATION and period.start is None)):
                raise UnsupportedStatementError(f"Unbound reporting period in {report_id}, row {row.row_ordinal}")
            qualifier = cell.dimension_context.qualifier if cell.dimension_context is not None else None
            dimension = cell.column_dimension
            key = (period.relation, period.period_kind, period.start, period.end, period.duration_label,
                   qualifier, dimension.source_index if dimension is not None else None)
            if key in row_contexts:
                raise AmbiguousDataError(f"Competing value columns in {report_id}, row {row.row_ordinal}")
            row_contexts.add(key)
            if not comparative and period.relation is not PeriodRelation.CURRENT:
                continue
            if selected_periods is not None and period.evidence_id not in selected_periods:
                continue
            if (start is not None and period.end < start) or (end is not None and period.end > end):
                continue

            fact = {
                "account": account_label,
                "amount": cell.reported_amount,
                "period_start": period.start,
                "period_end": period.end,
                "period_kind": period.period_kind.value,
                "period_relation": period.relation.value,
                "duration_label": period.duration_label,
                "currency": presentation.currency if row.uses_presentation_units else None,
                "scale": presentation.monetary_scale if row.uses_presentation_units else None,
                "qualifier": qualifier.value if qualifier is not None else None,
                "column_dimension": dimension,
                "equity_row_kind": equity_kind.value if equity_kind is not None else None,
                "section": row.section_heading.raw_text if row.section_heading else None,
                "typed_parent_row_ordinal": row.typed_parent_row_ordinal,
                "footnote": row.footnote.raw_text if row.footnote else None,
                "value_status": cell.status.value,
                "raw_amount": cell.evidence.raw_text,
                "raw_titles": cell.raw_titles,
                **source,
                "row_ordinal": row.row_ordinal,
                "cell_ordinal": cell.cell_ordinal,
                "row_span": row.span,
                "account_span": row.label.span,
                "value_span": cell.evidence.span,
                "period_evidence_id": period.evidence_id,
                "dimension_evidence_id": (cell.dimension_context.evidence_id
                                          if cell.dimension_context is not None else None),
            }
            if source_rows is not None:
                fact["source_row"] = source_rows[row.row_ordinal]
            if mapping is not None:
                account = mapping.account
                fact.update(
                    account_id=account.account_id if account is not None else None,
                    account_label=account.label_en if account is not None else None,
                    mapping_status=mapping.status.value,
                    mapping_reason=mapping.reason,
                    candidate_account_ids=mapping.candidate_account_ids,
                    mapping_rule_ids=mapping.rule_ids,
                    registry_version=mapping.registry_version,
                )
            result.append(fact)
    return result


class _ValueSource(NamedTuple):
    document_sha256: str
    capture_id: str
    source_location: SourceLocation
    metadata_execution_id: str
    metadata_fingerprint: str
    account_span: SourceSpan
    value_span: SourceSpan


def _simple_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Present one row per physical value, keeping the units and source locator."""
    columns = ["account", "amount", "period_start", "period_end", "period_kind",
               "period_relation", "duration_label", "currency", "scale", "scope", "section",
               "qualifier", "column_dimension", "equity_row_kind", "value_status", "raw_amount", "report_id"]
    columns.extend(column for column in ("account_id", "account_label", "mapping_status") if column in frame)
    result = frame[columns].copy()
    for column in ("account", "period_kind", "period_relation", "value_status", "report_id"):
        result[column] = result[column].astype("string")
    result["scale"] = result["scale"].astype("Int64")
    result["source"] = [_ValueSource(*values)
                        for values in frame[list(_ValueSource._fields)].itertuples(index=False, name=None)]
    return result


def _result_frame(
    rows: List[dict], coverage: PeriodCoverage, kap_coverage: Optional[str], *, wide: bool = False,
) -> pd.DataFrame:
    """Attach coverage after projection, preserving the original column order and types."""
    try:
        frame = wide_frame(rows) if wide else pd.DataFrame(rows, dtype=object)
    except SelectionConflict as exc:
        raise AmbiguousDataError(str(exc)) from exc
    frame.attrs["period_coverage"] = coverage
    if kap_coverage is not None:
        frame.attrs["kap_coverage"] = kap_coverage
    return frame


def report_frame(
    rows: List[dict], query: FilingQuery, ticker: Optional[str], *, kap_coverage: Optional[str],
) -> pd.DataFrame:
    """List nominal coverage, including gaps when at least one filing is available."""
    available = [row["period"] for row in rows if row["period"] is not None]
    coverage = _coverage(query.requested, available)
    if not rows:
        if coverage.missing:
            raise CoverageError(coverage)
        raise DataUnavailableError(f"No reports for {ticker} match the query.")
    return _result_frame(rows, coverage, kap_coverage)


def statement_frame(
    kind: str, rows: List[dict], query: FilingQuery, ticker: Optional[str], *,
    presentation: str, kap_coverage: Optional[str], guidance: str,
) -> pd.DataFrame:
    """Require current observations for unpinned ranges before projecting a table."""
    requested = query.requested
    if query.report_id is None and query.period is None and (query.start or query.end):
        current_ends = [row["period_end"] for row in rows
                        if row["period_relation"] == PeriodRelation.CURRENT.value]
        available = [quarter(day) for day in current_ends]
        if current_ends and (query.start is None or query.end is None):
            requested = requested_quarters(query.start or min(current_ends), query.end or max(current_ends))
    else:
        available = [f'{row["filing_year"]:04d}-Q{row["filing_quarter"]}' for row in rows
                     if row["filing_year"] is not None and row["filing_quarter"] is not None]
    coverage = _coverage(requested, available)
    if coverage.missing:
        raise CoverageError(coverage, guidance=guidance)
    if not rows:
        raise DataUnavailableError(f"No {kind} observations for {ticker} match the query.")
    frame = _result_frame(rows, coverage, kap_coverage, wide=presentation == "wide")
    return _simple_frame(frame) if presentation == "simple" else frame
