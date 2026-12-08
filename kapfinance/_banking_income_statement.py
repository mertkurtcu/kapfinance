"""Internal entry point for the banking statement of profit or loss."""

from ._general_statement import GeneralStatement, StatementLayout, parse_statement
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_LAYOUT = StatementLayout(
    "banks_role_310017", "income statement", PeriodKind.DURATION, (2, 4),
    section_labels=("INCOME AND EXPENSE ITEMS", "Profit (loss) per share", "Profit (Loss) per Share"),
    typed_rows=True,
    family_name="banking",
)


def parse_banking_income_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read cumulative and explicit three-month profit or loss observations as reported."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
