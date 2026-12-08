"""Internal entry point for the banking statement of financial position."""

from ._general_statement import (
    BANKING_COLUMN_QUALIFIERS,
    GeneralStatement,
    StatementLayout,
    parse_statement,
)
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_LAYOUT = StatementLayout(
    "banks_role_210011", "balance sheet", PeriodKind.INSTANT, (6,),
    section_labels=("ASSETS", "LIABILITY AND EQUITY ITEMS"),
    column_qualifiers=BANKING_COLUMN_QUALIFIERS,
    family_name="banking",
)


def parse_banking_balance_sheet(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read the balance sheet with source-backed dates and TC/FC/Total dimensions."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
