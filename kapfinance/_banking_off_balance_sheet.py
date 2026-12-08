"""Internal entry point for banking off-balance-sheet items."""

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
    "banks_role_210500", "off-balance-sheet statement", PeriodKind.INSTANT, (6,),
    column_qualifiers=BANKING_COLUMN_QUALIFIERS,
    family_name="banking",
)


def parse_banking_off_balance_sheet(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read reported off-balance-sheet values with their date and dimension evidence."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
