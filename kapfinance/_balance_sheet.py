"""Internal entry point for the general-company balance sheet."""

from ._general_statement import GeneralStatement as BalanceSheet
from ._general_statement import StatementRow as BalanceSheetRow
from ._general_statement import LayoutIssue, StatementLayout, ValueStatus, parse_statement
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation, PeriodKind
from .source import IngestedSource


_LAYOUT = StatementLayout(
    "general_role_210015", "balance sheet", PeriodKind.INSTANT, (2,),
    section_labels=(
        "CURRENT ASSETS", "NON-CURRENT ASSETS", "CURRENT LIABILITIES",
        "NON-CURRENT LIABILITIES", "EQUITY",
        "DÖNEN VARLIKLAR", "DURAN VARLIKLAR", "KISA VADELİ YÜKÜMLÜLÜKLER",
        "UZUN VADELİ YÜKÜMLÜLÜKLER", "ÖZKAYNAKLAR",
    ),
)


def parse_balance_sheet(
    source: IngestedSource, enumeration: EnumerationInterpretation,
    metadata: MetadataInterpretation,
) -> BalanceSheet:
    """Replay upstream proofs and read the general balance sheet in source order."""
    return parse_statement(source, enumeration, metadata, _LAYOUT)
