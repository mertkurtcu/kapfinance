"""Conservative exact arithmetic over verified, same-statement source operands."""

from fractions import Fraction
from typing import Iterator, Optional, Tuple

from ._general_statement import AmountCell, ColumnDimension, GeneralStatement, ValueStatus
from .metadata import Qualifier
from .models import Scope


_BALANCE = ("balance_sheet_identity", (
    ("total assets",),
    ("total liabilities and equity", "total equity and liabilities"),
))
_BALANCE_COMPONENTS = ("liabilities_plus_equity", (
    ("total liabilities",), ("total equity",), ("total assets",),
))
_CASH = ("cash_opening_plus_change", (
    ("cash and cash equivalents at beginning of the period",
     "cash and cash equivalents at the beginning of the period", "beginning cash"),
    ("net increase (decrease) in cash and cash equivalents", "net increase in cash and cash equivalents"),
    ("cash and cash equivalents at end of the period",
     "cash and cash equivalents at the end of the period", "ending cash"),
))
_CASH_INFLATION = ("inflation effect on cash and cash equivalents",)
_ATTRIBUTION = ("profit_attribution", (
    ("profit (loss) attributable to group", "owners of parent",
     "profit (loss), attributable to owners of parent", "equity holders of the parent"),
    ("non-controlling interests", "profit (loss), attributable to non-controlling interests"),
    ("profit (loss)", "profit (loss) for the period", "net profit (loss)",
     "net profit (loss) for the period", "net profit or loss for the period"),
))
_OCI = ("profit_plus_oci", (
    ("profit (loss)", "profit (loss) for the period", "net profit (loss) for the period"),
    ("other comprehensive income", "other comprehensive income (loss)"),
    ("total comprehensive income", "total comprehensive income (loss)"),
))
_RULES = {
    "general_role_210000": (_BALANCE, _BALANCE_COMPONENTS), "holding_role_210000": (_BALANCE, _BALANCE_COMPONENTS),
    "general_role_520000": (_CASH,), "holding_role_520000": (_CASH,),
    "general_role_210015": (_BALANCE, _BALANCE_COMPONENTS), "banks_role_210011": (_BALANCE,),
    "insurance_role_210004": (_BALANCE,),
    "general_role_520003": (_CASH,), "banks_role_510007": (_CASH,), "insurance_role_510004": (_CASH,),
    "general_role_310003": (_ATTRIBUTION, _OCI), "banks_role_310017": (_ATTRIBUTION,),
    "insurance_role_310010": (_ATTRIBUTION,), "banks_role_420005": (_OCI,),
}
_EQUITY_CAPTIONS = (
    ("equity attributable to owners of parent [member]", "equity attributable to owners of parent",
     "equity of parent company", "equity attributable to parent", "total equity except from non-controlling interests"),
    ("non-controlling interests [member]", "non-controlling interests", "non-controlling interest",
     "minority interests", "minority interests [member]"),
    ("equity", "total equity", "equity [member]"),
)


def _caption(raw: str) -> str:
    return " ".join(raw.split()).casefold()


def _unique(cells: Tuple[AmountCell, ...]) -> Optional[AmountCell]:
    return cells[0] if len(cells) == 1 else None


def _compare(cells: Tuple[Optional[AmountCell], ...]) -> str:
    if any(cell is None for cell in cells):
        return "missing_or_ambiguous_operand"
    if any(cell.status is ValueStatus.BLANK for cell in cells):
        return "blank_operand"
    if any(cell.status is not ValueStatus.PRESENT for cell in cells):
        return "unverified_operand"
    amounts = [cell.reported_amount for cell in cells]
    if any(max(len(parts.digits), abs(parts.exponent)) > 4096
           for parts in (amount.as_tuple() for amount in amounts)):
        return "precision_limit"
    exact = [Fraction(amount) for amount in amounts]
    return "exact" if sum(exact[:-1]) == exact[-1] else "source_discrepancy"


def _record(rule: str, outcome: str) -> Tuple[str, str]:
    if outcome in ("exact", "source_discrepancy"):
        return outcome, rule
    return "unavailable", f"{rule}.{outcome}"


def _qualifier_equations(statement: GeneralStatement) -> Iterator[Tuple[str, str]]:
    for row in statement.rows:
        groups = {}
        for cell in row.values:
            if cell.context is not None and cell.dimension_context is not None:
                groups.setdefault(cell.context.evidence_id, {})[cell.dimension_context.qualifier] = cell
        for group in groups.values():
            yield _record("banking_tc_plus_fc", _compare(tuple(
                group.get(key) for key in (Qualifier.TC, Qualifier.FC, Qualifier.Total))))


def _dimension_caption(dimension: ColumnDimension) -> str:
    last = _caption(dimension.path[-1].evidence.raw_text)
    if last or len(dimension.path) < 2:
        return last
    return _caption(dimension.path[-2].evidence.raw_text)


def _equity_equations(statement: GeneralStatement) -> Iterator[Tuple[str, str]]:
    for row in statement.rows:
        if not row.values:
            continue
        by_caption = {}
        for cell in row.values:
            if cell.column_dimension is not None:
                by_caption.setdefault(_dimension_caption(cell.column_dimension), []).append(cell)
        operands = tuple(_unique(tuple(cell for caption in captions
                                       for cell in by_caption.get(caption, ())))
                         for captions in _EQUITY_CAPTIONS)
        yield _record("equity_ownership_split", _compare(operands))


def _cash_inflation_placement(statement: GeneralStatement) -> Optional[bool]:
    """Identify a separate cash bridge operand by its placement between the balances."""
    by_caption = {}
    for row in statement.rows:
        if row.label is not None:
            by_caption.setdefault(_caption(row.label.raw_text), []).append(row.row_ordinal)
    effect = by_caption.get(_CASH_INFLATION[0], ())
    if not effect:
        return None
    opening, _, closing = _CASH[1]
    start = [ordinal for caption in opening for ordinal in by_caption.get(caption, ())]
    end = [ordinal for caption in closing for ordinal in by_caption.get(caption, ())]
    return len(start) == len(effect) == len(end) == 1 and start[0] < effect[0] < end[0]


def reconcile(statement: GeneralStatement, witnesses_agree: bool) -> Iterator[Tuple[str, str]]:
    """Run registered equations on reported units within individual physical contexts."""
    role = statement.presentation.role_raw
    rules = _RULES.get(role, ())
    bank_dimensions = role in ("banks_role_210011", "banks_role_210500")
    equity = role.endswith(("_610000", "_610003", "_610004"))
    identifiers = [name for name, _ in rules]
    if bank_dimensions:
        identifiers.append("banking_tc_plus_fc")
    if equity:
        identifiers.append("equity_ownership_split")
    if not witnesses_agree or statement.issues:
        for rule in identifiers:
            yield _record(rule, "unverified_statement")
        return
    money = statement.presentation
    if money.currency is None or money.monetary_scale is None or money.scope is Scope.UNKNOWN:
        for rule in identifiers:
            yield _record(rule, "unresolved_presentation")
        return

    if bank_dimensions:
        yield from _qualifier_equations(statement)
    if equity:
        yield from _equity_equations(statement)

    contexts = {}
    for row in statement.rows:
        if row.issue is not None or row.label is None or not row.uses_presentation_units:
            continue
        for cell in row.values:
            if cell.context is None or (
                    bank_dimensions and (cell.dimension_context is None
                                         or cell.dimension_context.qualifier is not Qualifier.Total)):
                continue
            by_caption = contexts.setdefault(cell.context.evidence_id, {})
            by_caption.setdefault(_caption(row.label.raw_text), []).append(cell)
    for rule, operands in rules:
        if rule == _CASH[0]:
            placement = _cash_inflation_placement(statement)
            if placement is False:
                for _ in range(len(contexts) or 1):
                    yield _record(rule, "unverified_inflation_placement")
                continue
            if placement:
                operands = (*operands[:-1], _CASH_INFLATION, operands[-1])
        if not contexts:
            yield _record(rule, "no_bound_context")
        for captions_to_cells in contexts.values():
            yield _record(rule, _compare(tuple(_unique(tuple(
                cell for caption in captions for cell in captions_to_cells.get(caption, ())
            )) for captions in operands)))
