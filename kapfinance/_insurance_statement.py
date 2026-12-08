"""Internal entry points for the supported insurance statement layouts."""

from ._general_statement import GeneralStatement, StatementLayout, parse_statement
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_BALANCE_SHEET = StatementLayout(
    "insurance_role_210004", "balance sheet", PeriodKind.INSTANT, (2,),
    section_labels=(
        "ASSETS", "CURRENT ASSETS", "NON-CURRENT ASSETS",
        "LIABILITIES AND EQUITY", "LIABILITIES", "CURRENT LIABILITIES",
        "LONG TERM LIABILITIES", "EQUITY",
    ),
    section_end_labels=("Total assets", "TOTAL LIABILITIES AND EQUITY"),
    family_name="insurance",
)

_INCOME_STATEMENT = StatementLayout(
    "insurance_role_310010", "income statement", PeriodKind.DURATION, (2, 4),
    section_labels=("I-TECHNICAL PART", "II- NON TECHNICAL PART"),
    family_name="insurance",
)

_CASH_FLOW_STATEMENT = StatementLayout(
    "insurance_role_510004", "cash flow statement", PeriodKind.DURATION, (2,),
    section_labels=(
        "CASH FLOWS FROM OPERATING ACTIVITIES",
        "CASH FLOWS FROM INVESTING ACTIVITIES",
        "CASH FLOWS FROM FINANCING ACTIVITIES",
    ),
    section_end_labels=(
        "EFFECTS OF EXCHANGE RATE DIFFERENCES ON CASH AND CASH EQUIVALENTS",
        "Net Increase In Cash and Cash Equivalents",
    ),
    family_name="insurance",
)


def parse_insurance_balance_sheet(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read insurance balances with their reported instant contexts."""
    return parse_statement(source, enumeration, metadata, _BALANCE_SHEET)


def parse_insurance_income_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read technical and nontechnical results with their reported duration contexts."""
    return parse_statement(source, enumeration, metadata, _INCOME_STATEMENT)


def parse_insurance_cash_flow_statement(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> GeneralStatement:
    """Read insurance cash flows, exchange effects and balances in source order."""
    return parse_statement(source, enumeration, metadata, _CASH_FLOW_STATEMENT)
