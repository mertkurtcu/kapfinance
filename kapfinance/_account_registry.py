"""Versioned internal account definitions and source-layout mapping rules."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping, Optional, Tuple

from .enumeration import Family, _REMEDIATION_CONFIG, _role_family
from .metadata import PeriodKind, ROLE_SEQUENCES, SPACE


@dataclass(frozen=True)
class CanonicalAccount:
    """Stable Kapfinance identifier and its English and Turkish display labels."""

    account_id: str
    label_en: str
    label_tr: str


@dataclass(frozen=True)
class AccountRule:
    """Require a source row token, exact caption and the expected financial context.

    The token is role-scoped KAP HTML presentation evidence. It is provisional
    and does not attest to an official taxonomy concept identifier.
    """

    family: Family
    role: str
    row_token: str
    account_id: str
    period_kind: PeriodKind
    labels: Tuple[str, ...]
    sections: Tuple[Optional[str], ...]
    preceding: Optional[Tuple[str, str]] = None

    @property
    def rule_id(self) -> str:
        return f"{self.role}-row-{self.row_token}/{self.account_id}"


@dataclass(frozen=True)
class AccountRegistry:
    """An immutable rule release. Keep prior releases available by version."""

    version: str
    accounts: Tuple[CanonicalAccount, ...]
    rules: Tuple[AccountRule, ...]
    by_account: Mapping[str, CanonicalAccount] = field(init=False, repr=False, compare=False)
    by_locator: Mapping[Tuple[Family, str, str], Tuple[AccountRule, ...]] = field(
        init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        accounts = {account.account_id: account for account in self.accounts}
        if (not self.version or len(accounts) != len(self.accounts)
                or any(not all((a.account_id, a.label_en, a.label_tr)) for a in self.accounts)):
            raise ValueError("Invalid canonical account registry")
        eligible = {(family, role) for roles in ROLE_SEQUENCES
                    if (family := _role_family(roles, _REMEDIATION_CONFIG)) is not None
                    for role in roles}
        locators = {}
        ids = set()
        for rule in self.rules:
            if (rule.rule_id in ids or rule.account_id not in accounts
                    or (rule.family, rule.role) not in eligible
                    or not rule.row_token.isascii() or not rule.row_token.isdecimal()
                    or not rule.labels or any(not label or label != label.strip(SPACE)
                                              for label in rule.labels)
                    or not rule.sections):
                raise ValueError(f"Invalid account rule {rule.rule_id}")
            ids.add(rule.rule_id)
            locators.setdefault((rule.family, rule.role, rule.row_token), []).append(rule)
        object.__setattr__(self, "by_account", MappingProxyType(accounts))
        object.__setattr__(self, "by_locator", MappingProxyType(
            {key: tuple(value) for key, value in locators.items()}))


_ACCOUNTS = (
    CanonicalAccount("assets.total", "Total assets", "Toplam varlıklar"),
    CanonicalAccount("liabilities.total", "Total liabilities", "Toplam yükümlülükler"),
    CanonicalAccount("equity.total", "Total equity", "Toplam özkaynaklar"),
    CanonicalAccount("equity.noncontrolling", "Non-controlling interests", "Kontrol gücü olmayan paylar"),
    CanonicalAccount("liabilities_equity.total", "Total liabilities and equity", "Toplam kaynaklar"),
    CanonicalAccount("assets.cash_equivalents", "Cash and cash equivalents", "Nakit ve nakit benzerleri"),
    CanonicalAccount("assets.current.trade_receivables", "Current trade receivables", "Kısa vadeli ticari alacaklar"),
    CanonicalAccount("assets.noncurrent.trade_receivables", "Non-current trade receivables", "Uzun vadeli ticari alacaklar"),
    CanonicalAccount("assets.current.inventories", "Current inventories", "Dönen varlıklar içindeki stoklar"),
    CanonicalAccount("assets.noncurrent.inventories", "Non-current inventories", "Duran varlıklar içindeki stoklar"),
    CanonicalAccount("assets.ppe", "Property, plant and equipment", "Maddi duran varlıklar"),
    CanonicalAccount("assets.goodwill", "Goodwill", "Şerefiye"),
    CanonicalAccount("liabilities.current.trade_payables", "Current trade payables", "Kısa vadeli ticari borçlar"),
    CanonicalAccount("liabilities.noncurrent.trade_payables", "Non-current trade payables", "Uzun vadeli ticari borçlar"),
    CanonicalAccount("liabilities.current.borrowings", "Current borrowings", "Kısa vadeli borçlanmalar"),
    CanonicalAccount("liabilities.noncurrent.borrowings", "Non-current borrowings", "Uzun vadeli borçlanmalar"),
    CanonicalAccount("income.commercial_revenue", "Revenue from commercial operations", "Ticari faaliyetlerden hasılat"),
    CanonicalAccount("income.cost_of_sales", "Cost of sales", "Satışların maliyeti"),
    CanonicalAccount("income.gross_profit", "Gross profit or loss", "Brüt kâr veya zarar"),
    CanonicalAccount("income.operating_profit", "Operating profit or loss", "Esas faaliyet kârı veya zararı"),
    CanonicalAccount("income.continuing_before_tax", "Profit or loss from continuing operations before tax",
                     "Sürdürülen faaliyetler vergi öncesi kârı veya zararı"),
    CanonicalAccount("income.net_profit", "Profit or loss for the period", "Dönem kârı veya zararı"),
    CanonicalAccount("income.net_profit.owners", "Profit or loss attributable to owners of the parent",
                     "Ana ortaklık paylarına düşen dönem kârı veya zararı"),
    CanonicalAccount("income.net_profit.noncontrolling", "Profit or loss attributable to non-controlling interests",
                     "Kontrol gücü olmayan paylara düşen dönem kârı veya zararı"),
    CanonicalAccount("oci.total", "Other comprehensive income or loss", "Diğer kapsamlı gelir veya gider"),
    CanonicalAccount("comprehensive_income.total", "Total comprehensive income or loss", "Toplam kapsamlı gelir veya gider"),
    CanonicalAccount("comprehensive_income.owners", "Comprehensive income attributable to owners of the parent",
                     "Ana ortaklık paylarına düşen toplam kapsamlı gelir veya gider"),
    CanonicalAccount("comprehensive_income.noncontrolling", "Comprehensive income attributable to non-controlling interests",
                     "Kontrol gücü olmayan paylara düşen toplam kapsamlı gelir veya gider"),
    CanonicalAccount("cash_flow.operating", "Net cash flow from operating activities", "İşletme faaliyetlerinden net nakit akışı"),
    CanonicalAccount("cash_flow.investing", "Net cash flow from investing activities", "Yatırım faaliyetlerinden net nakit akışı"),
    CanonicalAccount("cash_flow.financing", "Net cash flow from financing activities", "Finansman faaliyetlerinden net nakit akışı"),
    CanonicalAccount("cash_flow.cash_change", "Net change in cash and cash equivalents", "Nakit ve nakit benzerlerindeki net değişim"),
    CanonicalAccount("cash_flow.cash_opening", "Opening cash and cash equivalents", "Dönem başı nakit ve nakit benzerleri"),
    CanonicalAccount("cash_flow.cash_closing", "Closing cash and cash equivalents", "Dönem sonu nakit ve nakit benzerleri"),
    CanonicalAccount("cash_flow.cash_inflation_effect", "Inflation effect on cash and cash equivalents",
                     "Nakit ve nakit benzerleri üzerindeki enflasyon etkisi"),
    CanonicalAccount("bank.assets.loans", "Bank loans to customers", "Banka tarafından kullandırılan krediler"),
    CanonicalAccount("bank.liabilities.deposits", "Deposits", "Mevduat"),
    CanonicalAccount("bank.income.interest", "Interest income", "Faiz gelirleri"),
    CanonicalAccount("bank.income.interest_expense", "Interest expenses", "Faiz giderleri"),
    CanonicalAccount("bank.income.net_interest", "Net interest income or expense", "Net faiz geliri veya gideri"),
    CanonicalAccount("bank.income.net_fee_commission", "Net fee and commission income or expense",
                     "Net ücret ve komisyon geliri veya gideri"),
    CanonicalAccount("bank.cash_flow.banking", "Net cash from banking operations", "Bankacılık faaliyetlerinden net nakit akışı"),
    CanonicalAccount("insurance.nonlife.earned_premiums_net", "Non-life earned premiums net of reinsurer share",
                     "Hayat dışı kazanılmış primler (reasürör payı düşülmüş)"),
    CanonicalAccount("insurance.nonlife.written_premiums_net", "Non-life written premiums net of reinsurer share",
                     "Hayat dışı yazılan primler (reasürör payı düşülmüş)"),
    CanonicalAccount("insurance.life.earned_premiums_net", "Life earned premiums net of reinsurer share",
                     "Hayat kazanılmış primleri (reasürör payı düşülmüş)"),
    CanonicalAccount("insurance.life.written_premiums_net", "Life written premiums net of reinsurer share",
                     "Hayat yazılan primleri (reasürör payı düşülmüş)"),
    CanonicalAccount("finance.assets.cash_and_central_bank", "Cash, cash equivalents and central bank balances",
                     "Nakit, nakit benzerleri ve merkez bankası bakiyeleri"),
    CanonicalAccount("finance.assets.factoring_receivables", "Factoring receivables", "Faktoring alacakları"),
    CanonicalAccount("finance.assets.finance_lease_receivables", "Finance lease receivables", "Finansal kiralama alacakları"),
    CanonicalAccount("finance.liabilities.factoring_payables", "Factoring payables", "Faktoring borçları"),
    CanonicalAccount("finance.income.factoring", "Factoring income", "Faktoring gelirleri"),
    CanonicalAccount("finance.income.financing_loans", "Income from financing loans", "Finansman kredilerinden gelirler"),
    CanonicalAccount("finance.income.leases", "Lease income", "Kiralama gelirleri"),
)


def _rules(
    family: Family, role: str, period: PeriodKind, sections: Tuple[Optional[str], ...],
    entries: Tuple[Tuple[int, str, Tuple[str, ...]], ...],
) -> Tuple[AccountRule, ...]:
    return tuple(AccountRule(family, role, str(token), account, period, labels, sections)
                 for token, account, labels in entries)


_GENERAL = Family.GENERAL
_BANK = Family.BANKS
_INSURANCE = Family.INSURANCE
_FINANCE = Family.FINANCE
_INSTANT = PeriodKind.INSTANT
_DURATION = PeriodKind.DURATION
_GENERAL_BALANCE = "general_role_210015"
_GENERAL_INCOME = "general_role_310003"
_BANK_BALANCE = "banks_role_210011"
_BANK_INCOME = "banks_role_310017"
_INSURANCE_BALANCE = "insurance_role_210004"
_INSURANCE_INCOME = "insurance_role_310010"
_FINANCE_BALANCE = "finance_role_210014"
_FINANCE_INCOME = "finance_role_310020"
_ASSETS = ("ASSETS",)
_BANK_LIABILITIES = ("LIABILITY AND EQUITY ITEMS",)
_BANK_RESULTS = ("INCOME AND EXPENSE ITEMS",)


_RULES_V1 = (
    *_rules(_GENERAL, _GENERAL_BALANCE, _INSTANT, ("CURRENT ASSETS", "DÖNEN VARLIKLAR"), (
        (4, "assets.cash_equivalents", ("Cash and cash equivalents", "Nakit ve Nakit Benzerleri")),
        (22, "assets.current.trade_receivables", ("Trade Receivables", "Ticari Alacaklar")),
        (40, "assets.current.inventories", ("Inventories", "Stoklar")),
    )),
    *_rules(_GENERAL, _GENERAL_BALANCE, _INSTANT, ("NON-CURRENT ASSETS", "DURAN VARLIKLAR"), (
        (73, "assets.noncurrent.trade_receivables", ("Trade Receivables", "Ticari Alacaklar")),
        (90, "assets.noncurrent.inventories", ("Inventories", "Stoklar")),
        (95, "assets.ppe", ("Property, plant and equipment", "Maddi Duran Varlıklar")),
        (110, "assets.goodwill", ("Goodwill", "Şerefiye")),
        (129, "assets.total", ("Total assets", "TOPLAM VARLIKLAR")),
    )),
    *_rules(_GENERAL, _GENERAL_BALANCE, _INSTANT, ("CURRENT LIABILITIES", "KISA VADELİ YÜKÜMLÜLÜKLER"), (
        (132, "liabilities.current.borrowings", ("Current Borrowings", "Kısa Vadeli Borçlanmalar")),
        (158, "liabilities.current.trade_payables", ("Trade Payables", "Ticari Borçlar")),
    )),
    *_rules(_GENERAL, _GENERAL_BALANCE, _INSTANT, ("NON-CURRENT LIABILITIES", "UZUN VADELİ YÜKÜMLÜLÜKLER"), (
        (193, "liabilities.noncurrent.borrowings", ("Long Term Borrowings", "Uzun Vadeli Borçlanmalar")),
        (208, "liabilities.noncurrent.trade_payables", ("Trade Payables", "Ticari Borçlar")),
        (242, "liabilities.total", ("Total liabilities", "TOPLAM YÜKÜMLÜLÜKLER")),
    )),
    *_rules(_GENERAL, _GENERAL_BALANCE, _INSTANT, ("EQUITY", "ÖZKAYNAKLAR"), (
        (295, "equity.noncontrolling", ("Non-controlling interests", "Kontrol Gücü Olmayan Paylar")),
        (296, "equity.total", ("Total equity", "TOPLAM ÖZKAYNAKLAR")),
        (297, "liabilities_equity.total", ("Total Liabilities and Equity", "TOPLAM KAYNAKLAR")),
    )),
    *_rules(_GENERAL, _GENERAL_INCOME, _DURATION, ("PROFIT (LOSS)",), (
        (3, "income.commercial_revenue", ("Revenue",)),
        (4, "income.cost_of_sales", ("Cost of sales",)),
        (31, "income.gross_profit", ("GROSS PROFIT (LOSS)",)),
        (38, "income.operating_profit", ("PROFIT (LOSS) FROM OPERATING ACTIVITIES",)),
        (53, "income.continuing_before_tax", ("PROFIT (LOSS) FROM CONTINUING OPERATIONS, BEFORE TAX",)),
        (59, "income.net_profit", ("PROFIT (LOSS)",)),
        (61, "income.net_profit.noncontrolling", ("Non-controlling Interests",)),
        (62, "income.net_profit.owners", ("Owners of Parent",)),
    )),
    *_rules(_GENERAL, _GENERAL_INCOME, _DURATION, ("OTHER COMPREHENSIVE INCOME",), (
        (147, "oci.total", ("OTHER COMPREHENSIVE INCOME (LOSS)",)),
        (148, "comprehensive_income.total", ("TOTAL COMPREHENSIVE INCOME (LOSS)",)),
        (150, "comprehensive_income.noncontrolling", ("Non-controlling Interests",)),
        (151, "comprehensive_income.owners", ("Owners of Parent",)),
    )),
    *_rules(_GENERAL, "general_role_520003", _DURATION, (None,), (
        (2, "cash_flow.operating", ("CASH FLOWS FROM (USED IN) OPERATING ACTIVITIES",)),
        (120, "cash_flow.investing", ("CASH FLOWS FROM (USED IN) INVESTING ACTIVITIES",)),
        (162, "cash_flow.financing", ("CASH FLOWS FROM (USED IN) FINANCING ACTIVITIES",)),
        (206, "cash_flow.cash_change", ("Net increase (decrease) in cash and cash equivalents",)),
        (207, "cash_flow.cash_opening", ("CASH AND CASH EQUIVALENTS AT THE BEGINNING OF THE PERIOD",)),
        (208, "cash_flow.cash_inflation_effect", ("INFLATION EFFECT ON CASH AND CASH EQUIVALENTS",)),
        (209, "cash_flow.cash_closing", ("CASH AND CASH EQUIVALENTS AT THE END OF THE PERIOD",)),
    )),
    *_rules(_BANK, _BANK_BALANCE, _INSTANT, _ASSETS, (
        (5, "assets.cash_equivalents", ("Cash and cash equivalents",)),
        (22, "bank.assets.loans", ("Loans",)),
        (44, "assets.goodwill", ("Goodwill",)),
        (50, "assets.total", ("TOTAL ASSETS",)),
    )),
    *_rules(_BANK, _BANK_BALANCE, _INSTANT, _BANK_LIABILITIES, (
        (52, "bank.liabilities.deposits", ("DEPOSITS",)),
        (82, "equity.total", ("EQUITY",)),
        (98, "equity.noncontrolling", ("Non-controlling Interests",)),
        (99, "liabilities_equity.total", ("Total equity and liabilities",)),
    )),
    *_rules(_BANK, _BANK_INCOME, _DURATION, _BANK_RESULTS, (
        (3, "bank.income.interest", ("INTEREST INCOME",)),
        (14, "bank.income.interest_expense", ("INTEREST EXPENSES (-)",)),
        (21, "bank.income.net_interest", ("NET INTEREST INCOME OR EXPENSE",)),
        (22, "bank.income.net_fee_commission", ("NET FEE AND COMMISSION INCOME OR EXPENSES",)),
        (44, "income.continuing_before_tax", ("PROFIT (LOSS) FROM CONTINUING OPERATIONS, BEFORE TAX",)),
        (64, "income.net_profit", ("NET PROFIT OR LOSS FOR THE PERIOD",)),
        (65, "income.net_profit.owners", ("Profit (Loss) Attributable to Group",)),
        (66, "income.net_profit.noncontrolling", ("Profit (loss), attributable to non-controlling interests",)),
    )),
    *_rules(_BANK, "banks_role_420005", _DURATION, (None,), (
        (3, "oci.total", ("OTHER COMPREHENSIVE INCOME",)),
        (17, "comprehensive_income.total", ("TOTAL COMPREHENSIVE INCOME (LOSS)",)),
    )),
    *_rules(_BANK, "banks_role_510007", _DURATION, ("CASH FLOWS FROM USED IN BANKING OPERATIONS",), (
        (24, "bank.cash_flow.banking", ("Net Cash Provided From Banking Operations",)),
    )),
    *_rules(_BANK, "banks_role_510007", _DURATION, ("CASH FLOWS FROM (USED IN) INVESTING ACTIVITIES",), (
        (26, "cash_flow.investing", ("Net Cash Flows from (used in) Investing Activities",)),
    )),
    *_rules(_BANK, "banks_role_510007", _DURATION, ("CASH FLOWS FROM (USED IN) FINANCING ACTIVITIES",), (
        (37, "cash_flow.financing", ("Net cash flows from (used in) financing activities",)),
    )),
    *_rules(_BANK, "banks_role_510007", _DURATION, (None,), (
        (46, "cash_flow.cash_opening", ("Cash and Cash Equivalents at Beginning of the Period",)),
        (47, "cash_flow.cash_closing", ("Cash and Cash Equivalents at End of the Period",)),
    )),
    *_rules(_INSURANCE, _INSURANCE_BALANCE, _INSTANT, ("CURRENT ASSETS",), (
        (4, "assets.cash_equivalents", ("CASH AND CASH EQUIVALENTS",)),
    )),
    *_rules(_INSURANCE, _INSURANCE_BALANCE, _INSTANT, ("NON-CURRENT ASSETS",), (
        (118, "assets.goodwill", ("Goodwill",)),
    )),
    *_rules(_INSURANCE, _INSURANCE_BALANCE, _INSTANT, ("EQUITY",), (
        (275, "equity.total", ("TOTAL EQUITY",)),
    )),
    *_rules(_INSURANCE, _INSURANCE_BALANCE, _INSTANT, (None,), (
        (138, "assets.total", ("Total assets",)),
        (276, "liabilities_equity.total", ("TOTAL LIABILITIES AND EQUITY",)),
    )),
    *(AccountRule(_INSURANCE, _INSURANCE_INCOME, str(token), f"insurance.{branch}.{basis}_premiums_net",
                  _DURATION, (f"{basis.title()} Premiums (Net of Reinsurer Share)",), ("I-TECHNICAL PART",),
                  (str(anchor), anchor_label))
      for branch, anchor, anchor_label in (("nonlife", 3, "NON-LIFE TECHNICAL INCOME"),
                                           ("life", 41, "LIFE TECHNICAL INCOME"))
      for token, basis in ((anchor + 1, "earned"), (anchor + 2, "written"))),
    *_rules(_INSURANCE, _INSURANCE_INCOME, _DURATION, ("II- NON TECHNICAL PART",), (
        (133, "income.net_profit", ("NET PROFIT OR LOSS FOR THE PERIOD",)),
        (137, "income.net_profit.owners", ("Owners of Parent",)),
    )),
    *_rules(_INSURANCE, "insurance_role_510004", _DURATION, ("CASH FLOWS FROM OPERATING ACTIVITIES",), (
        (14, "cash_flow.operating", ("Net Cash Generated from Operating Activities",)),
    )),
    *_rules(_INSURANCE, "insurance_role_510004", _DURATION, ("CASH FLOWS FROM INVESTING ACTIVITIES",), (
        (24, "cash_flow.investing", ("Net Cash Generated from Investing Activities",)),
    )),
    *_rules(_INSURANCE, "insurance_role_510004", _DURATION, ("CASH FLOWS FROM FINANCING ACTIVITIES",), (
        (32, "cash_flow.financing", ("Net Cash Generated from Financing Activities",)),
    )),
    *_rules(_INSURANCE, "insurance_role_510004", _DURATION, (None,), (
        (35, "cash_flow.cash_opening", ("Cash and Cash Equivalents at Beginning of the Period",)),
        (36, "cash_flow.cash_closing", ("Cash and Cash Equivalents at End of the Period",)),
    )),
    *_rules(_FINANCE, _FINANCE_BALANCE, _INSTANT, _ASSETS, (
        (4, "finance.assets.cash_and_central_bank", ("CASH, CASH EQUIVALENTS AND BALANCES AT CENTRAL BANK",)),
        (9, "finance.assets.factoring_receivables", ("Factoring Receivables",)),
        (20, "finance.assets.finance_lease_receivables", ("Finance lease receivables",)),
        (40, "assets.total", ("TOTAL ASSETS",)),
    )),
    *_rules(_FINANCE, _FINANCE_BALANCE, _INSTANT, _BANK_LIABILITIES, (
        (43, "finance.liabilities.factoring_payables", ("FACTORING PAYABLES",)),
        (62, "equity.total", ("EQUITY",)),
        (78, "equity.noncontrolling", ("Non-controlling interests",)),
        (79, "liabilities_equity.total", ("Total equity and liabilities",)),
    )),
    *_rules(_FINANCE, _FINANCE_INCOME, _DURATION, _BANK_RESULTS, (
        (4, "finance.income.factoring", ("FACTORING INCOME",)),
        (11, "finance.income.financing_loans", ("INCOME FROM FINANCING LOANS",)),
        (14, "finance.income.leases", ("LEASE INCOME",)),
        (29, "income.gross_profit", ("GROSS PROFIT (LOSS)",)),
        (61, "income.continuing_before_tax", ("PROFIT (LOSS) FROM CONTINUING OPERATIONS, BEFORE TAX",)),
        (81, "income.net_profit", ("NET PROFIT OR LOSS FOR THE PERIOD",)),
        (83, "income.net_profit.noncontrolling", ("Non-controlling Interests",)),
        (84, "income.net_profit.owners", ("Owners of Parent",)),
    )),
    *_rules(_FINANCE, "finance_role_420005", _DURATION, (None,), (
        (3, "oci.total", ("OTHER COMPREHENSIVE INCOME",)),
        (17, "comprehensive_income.total", ("TOTAL COMPREHENSIVE INCOME (LOSS)",)),
    )),
)

REGISTRY_V1 = AccountRegistry("1.0.0", _ACCOUNTS, _RULES_V1)
REGISTRIES = MappingProxyType({REGISTRY_V1.version: REGISTRY_V1})
