"""Internal entry point for general-company profit, loss and OCI."""

from ._general_statement import GeneralStatement, StatementLayout, parse_statement
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_OCI_SECTION = "OTHER COMPREHENSIVE INCOME"
_LAYOUT = StatementLayout(
    "general_role_310003", "income statement", PeriodKind.DURATION, (2, 4),
    section_labels=("PROFIT (LOSS)", _OCI_SECTION), typed_rows=True,
)


def parse_income_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read cumulative and explicitly headed three-month observations as reported."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
