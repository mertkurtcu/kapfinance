"""Internal entry point for the separate banking comprehensive income statement."""

from ._general_statement import GeneralStatement, StatementLayout, parse_statement
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_LAYOUT = StatementLayout(
    "banks_role_420005", "other comprehensive income statement", PeriodKind.DURATION, (2, 4),
    family_name="banking",
)


def parse_banking_oci_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read reported profit, OCI components and totals in their source periods."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
