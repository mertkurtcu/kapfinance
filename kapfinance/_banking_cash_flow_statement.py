"""Internal entry point for the banking cash flow statement."""

from ._general_statement import GeneralStatement, StatementLayout, parse_statement
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_LAYOUT = StatementLayout(
    "banks_role_510007", "cash flow statement", PeriodKind.DURATION, (2,),
    section_labels=(
        "CASH FLOWS FROM USED IN BANKING OPERATIONS",
        "CASH FLOWS FROM (USED IN) INVESTING ACTIVITIES",
        "CASH FLOWS FROM (USED IN) FINANCING ACTIVITIES",
    ),
    section_end_labels=(
        "Effect of Change in Foreign Exchange Rate on Cash and Cash Equivalents",
        "INFLATION EFFECT ON CASH AND CASH EQUIVALENTS",
        "Net Increase (Decrease) in Cash and Cash Equivalents",
    ),
    family_name="banking",
)


def parse_banking_cash_flow_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read the reported cash flows, effects and cash balances in source order."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
