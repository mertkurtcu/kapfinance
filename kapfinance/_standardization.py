"""Lossless internal account standardization over parsed source observations."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import Enum
import re
from typing import Iterator, Mapping, Optional, Tuple

from ._account_registry import AccountRegistry, AccountRule, CanonicalAccount, REGISTRY_V1_1
from ._general_statement import AmountCell, CellEvidence, GeneralStatement, StatementRow, _row_number
from .enumeration import Family, _ARCHIVE_QUALIFIED_ROLES, _REMEDIATION_CONFIG, _role_family
from .metadata import ContextAxis, PeriodKind, SPACE


class MappingStatus(str, Enum):
    MAPPED = "mapped"
    UNMAPPED = "unmapped"
    AMBIGUOUS = "ambiguous"
    CONFLICTING = "conflicting"


@dataclass(frozen=True)
class AccountMapping:
    """Versioned decision with retained candidates and stable rule references."""

    registry_version: str
    status: MappingStatus
    account: Optional[CanonicalAccount]
    candidate_account_ids: Tuple[str, ...]
    rule_ids: Tuple[str, ...]
    source_row_token: Optional[str]
    reason: str


@dataclass(frozen=True)
class StandardizedRow:
    """The original account row and its separate mapping decision."""

    original: StatementRow
    mapping: AccountMapping


@dataclass(frozen=True)
class StandardizedObservation:
    """One physical value cell with its unchanged reporting basis and provenance."""

    statement: GeneralStatement = field(repr=False)
    row: StandardizedRow = field(repr=False)
    original: AmountCell

    @property
    def mapping(self) -> AccountMapping:
        return self.row.mapping

    @property
    def reported_amount(self) -> Optional[Decimal]:
        return self.original.reported_amount

    @property
    def currency(self) -> Optional[str]:
        return self.statement.presentation.currency if self.row.original.uses_presentation_units else None

    @property
    def monetary_scale(self) -> Optional[int]:
        return self.statement.presentation.monetary_scale if self.row.original.uses_presentation_units else None


@dataclass(frozen=True)
class StandardizedStatement:
    """Every parsed row in source order, including rows without value cells."""

    original: GeneralStatement = field(repr=False)
    registry_version: str
    family: Optional[Family]
    rows: Tuple[StandardizedRow, ...]

    def observations(self) -> Iterator[StandardizedObservation]:
        """Yield every original cell with its account decision in physical order."""
        for row in self.rows:
            for cell in row.original.values:
                yield StandardizedObservation(self.original, row, cell)


def _literal(evidence: Optional[CellEvidence]) -> Optional[str]:
    return evidence.raw_text.strip(SPACE) if evidence is not None else None


def _map_row(
    row: StatementRow, family: Optional[Family], role: str, token: Optional[str],
    counts: Mapping[str, int], anchors: Mapping[str, StatementRow], registry: AccountRegistry,
) -> AccountMapping:
    rules = registry.by_locator.get((family, role, token), ())

    def decision(status: MappingStatus, reason: str, selected: Tuple[AccountRule, ...] = rules) -> AccountMapping:
        candidates = tuple(sorted({rule.account_id for rule in selected}))
        account = registry.by_account[candidates[0]] if status is MappingStatus.MAPPED else None
        return AccountMapping(registry.version, status, account, candidates,
                              tuple(sorted(rule.rule_id for rule in selected)), token, reason)

    if not rules:
        return decision(MappingStatus.UNMAPPED, "no_rule_for_source_locator")
    if counts[token] != 1:
        return decision(MappingStatus.CONFLICTING, "duplicate_source_locator")
    if row.issue is not None or not row.uses_presentation_units:
        return decision(MappingStatus.UNMAPPED, "unsupported_row_context")
    if not row.values or any(cell.context is None or cell.context.end is None
                             or (cell.context.period_kind is PeriodKind.DURATION
                                 and cell.context.start is None) for cell in row.values):
        return decision(MappingStatus.UNMAPPED, "unresolved_period_context")
    if role in _ARCHIVE_QUALIFIED_ROLES and any(
        cell.dimension_context is None or cell.dimension_context.qualifier is None
        or cell.dimension_context.parent_period_evidence_id != cell.context.evidence_id
        for cell in row.values
    ):
        return decision(MappingStatus.UNMAPPED, "unresolved_dimension_context")

    label = _literal(row.label)
    section = _literal(row.section_heading)
    period_kinds = {cell.context.period_kind for cell in row.values}
    compatible = []
    for rule in rules:
        if label not in rule.labels or section not in rule.sections or period_kinds != {rule.period_kind}:
            continue
        if rule.block_relation is not None:
            block = row.row_block_context
            if (block is None or block.axis is not ContextAxis.ROW_BLOCK or block.relation is not rule.block_relation
                    or any(cell.context != block or cell.column_dimension is None for cell in row.values)):
                continue
        if rule.preceding is not None:
            anchor_token, anchor_label = rule.preceding
            anchor = anchors.get(anchor_token)
            if (anchor is None or _literal(anchor.label) != anchor_label or anchor.issue is not None
                    or anchor.section_heading != row.section_heading
                    or row.row_ordinal - anchor.row_ordinal != int(token) - int(anchor_token)):
                continue
        compatible.append(rule)
    matches = tuple(compatible)
    if not matches:
        return decision(MappingStatus.CONFLICTING, "locator_disagrees_with_label_or_context")
    if len({rule.account_id for rule in matches}) > 1:
        return decision(MappingStatus.AMBIGUOUS, "multiple_compatible_accounts", matches)
    return decision(MappingStatus.MAPPED, "matched_source_layout", matches)


def _flag_account_collisions(rows: Tuple[StandardizedRow, ...]) -> Tuple[StandardizedRow, ...]:
    """Flag competing rows for the same account and physical context in one statement."""
    contexts = defaultdict(set)
    for index, row in enumerate(rows):
        if row.mapping.account is None:
            continue
        for cell in row.original.values:
            key = (
                row.mapping.account.account_id, cell.context.evidence_id,
                cell.dimension_context.evidence_id if cell.dimension_context is not None else None,
                cell.column_dimension.source_index if cell.column_dimension is not None else None,
            )
            contexts[key].add(index)
    collisions = {index for indices in contexts.values() if len(indices) > 1 for index in indices}
    return tuple(
        replace(row, mapping=replace(row.mapping, status=MappingStatus.CONFLICTING, account=None,
                                     reason="competing_rows_for_account_context"))
        if index in collisions else row
        for index, row in enumerate(rows)
    )


def standardize_statement(
    statement: GeneralStatement, *, registry: AccountRegistry = REGISTRY_V1_1,
) -> StandardizedStatement:
    """Apply one account registry to parser output without rewriting source facts."""
    presentation = statement.presentation
    if presentation not in statement.metadata.statements:
        raise ValueError("Statement presentation is outside the report metadata")
    roles = tuple(item.role_raw for item in statement.metadata.statements)
    family = _role_family(roles, _REMEDIATION_CONFIG)
    role = presentation.role_raw
    tokens = tuple(_row_number(tuple(re.split(r"[ \t\r\n\f]+", row.raw_class or "")), role)
                   for row in statement.rows)
    counts = Counter(token for token in tokens if token is not None)
    anchors = {token: row for token, row in zip(tokens, statement.rows)
               if token is not None and counts[token] == 1}
    rows = tuple(StandardizedRow(row, _map_row(row, family, role, token, counts, anchors, registry))
                 for row, token in zip(statement.rows, tokens))
    return StandardizedStatement(statement, registry.version, family, _flag_account_collisions(rows))
