"""Internal entry point for the general-company indirect cash flow statement."""

from ._general_statement import GeneralStatement, StatementLayout, parse_statement
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_LAYOUT = StatementLayout("general_role_520003", "cash flow statement", PeriodKind.DURATION, (2,))


def parse_cash_flow_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read the current and comparative cash flow columns as reported."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
