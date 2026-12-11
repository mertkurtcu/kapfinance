"""Versioned internal account definitions and source-layout mapping rules."""

from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Mapping, Optional, Tuple

from .enumeration import Family, _ARCHIVE_EQUITY_ROLES, _REMEDIATION_CONFIG, _role_family
from .metadata import PeriodKind, PeriodRelation, ROLE_SEQUENCES, SPACE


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
    block_relation: Optional[PeriodRelation] = None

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
                    or not rule.sections
                    or (rule.role in _ARCHIVE_EQUITY_ROLES) != (rule.block_relation is not None)
                    or (rule.block_relation is not None and rule.period_kind is not PeriodKind.DURATION)):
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

_ADDED_ACCOUNTS = (
    CanonicalAccount("equity.opening", "Opening equity", "Dönem başı özkaynaklar"),
    CanonicalAccount("equity.restated_opening", "Restated opening equity", "Yeniden düzenlenmiş dönem başı özkaynaklar"),
    CanonicalAccount("equity.closing", "Closing equity", "Dönem sonu özkaynaklar"),
    CanonicalAccount("equity.movement.profit", "Equity movement from profit or loss", "Kâr veya zarardan özkaynak değişimi"),
    CanonicalAccount("equity.movement.comprehensive_income", "Equity movement from total comprehensive income",
                     "Toplam kapsamlı gelirden özkaynak değişimi"),
    CanonicalAccount("equity.movement.dividends", "Equity movement from dividends paid", "Ödenen temettülerden özkaynak değişimi"),
    CanonicalAccount("equity.movement.cash_capital_increase", "Cash capital increase", "Nakit sermaye artırımı"),
    CanonicalAccount("bank.liabilities.participation_funds", "Participation funds collected", "Toplanan katılım fonları"),
    CanonicalAccount("bank.income.profit_share", "Profit share income", "Kâr payı gelirleri"),
    CanonicalAccount("bank.income.profit_share_expense", "Profit share expenses", "Kâr payı giderleri"),
)


def _equity_rules(
    family: Family, role: str, block_offset: int, entries: Tuple[Tuple[int, str, str], ...],
) -> Tuple[AccountRule, ...]:
    """Use reviewed paired block locators and require the original period relation."""
    return tuple(
        AccountRule(family, role, str(token + offset), account, _DURATION, (caption,), (None,),
                    block_relation=relation)
        for relation, offset in ((PeriodRelation.PREVIOUS, 0), (PeriodRelation.CURRENT, block_offset))
        for token, account, caption in entries
    )


_GENERAL_EQUITY = (
    (9, "equity.opening", "Equity at beginning of period"),
    (15, "equity.restated_opening", "Restated Balances"),
    (17, "equity.movement.comprehensive_income", "Total Comprehensive Income (Loss)"),
    (18, "equity.movement.profit", "Profit (loss)"),
    (26, "equity.movement.dividends", "Dividends Paid"),
    (39, "equity.closing", "Equity at end of period"),
)
_BANK_EQUITY = (
    (6, "equity.opening", "Equity at beginning of period"),
    (10, "equity.restated_opening", "Adjusted Beginning Balance"),
    (11, "equity.movement.comprehensive_income", "Total Comprehensive Income (Loss)"),
    (12, "equity.movement.cash_capital_increase", "Capital Increase in Cash"),
    (19, "equity.movement.dividends", "Dividends Paid"),
    (22, "equity.closing", "Equity at end of period"),
)
_INSURANCE_EQUITY = (
    (5, "equity.opening", "Equity at End of Prior Period"),
    (7, "equity.restated_opening", "Restated Balance"),
    (9, "equity.movement.cash_capital_increase", "Cash Capital Increase"),
    (17, "equity.movement.profit", "Profit (loss) for the Period"),
    (18, "equity.movement.dividends", "Dividends Paid"),
    (20, "equity.closing", "Equity at the End"),
)
_FINANCE_EQUITY = tuple((token, account, "Cash Capital Increase" if token == 12 else caption)
                        for token, account, caption in _BANK_EQUITY)

_GENERAL_INCOME_CORE = (
    (3, "income.commercial_revenue", ("Revenue",)),
    (4, "income.cost_of_sales", ("Cost of sales",)),
    (31, "income.gross_profit", ("GROSS PROFIT (LOSS)",)),
    (59, "income.net_profit", ("PROFIT (LOSS)",)),
)
_HOLDING_INCOME_CORE = (
    (3, "income.commercial_revenue", ("Revenue",)),
    (16, "income.cost_of_sales", ("Cost of sales",)),
    (33, "income.gross_profit", ("GROSS PROFIT (LOSS)",)),
    (61, "income.net_profit", ("PROFIT (LOSS)",)),
)
_BANK_VARIANT_CASH_ROLES = ("banks_role_510006", "par-banks_role_510009")

_ADDED_RULES = (
    *_equity_rules(_GENERAL, "general_role_610000", 34, _GENERAL_EQUITY),
    *_equity_rules(Family.HOLDING, "holding_role_610000", 34, _GENERAL_EQUITY),
    *(rule for role in ("banks_role_610003", "banks_role_610002", "par-banks_role_610005")
      for rule in _equity_rules(_BANK, role, 20, _BANK_EQUITY)),
    *_equity_rules(_INSURANCE, "insurance_role_610004", 19, _INSURANCE_EQUITY),
    *_equity_rules(_FINANCE, "finance_role_610006", 20, _FINANCE_EQUITY),
    *(rule for role in ("general_role_310000", "general_role_310002")
      for rule in _rules(_GENERAL, role, _DURATION, ("PROFIT (LOSS)",), _GENERAL_INCOME_CORE)),
    *(rule for role in ("holding_role_310004", "holding_role_310030")
      for rule in _rules(Family.HOLDING, role, _DURATION, ("PROFIT (LOSS)",), _HOLDING_INCOME_CORE)),
    *(rule for family, role, token, sections in (
          (_GENERAL, "general_role_310002", 121, ("OTHER COMPREHENSIVE INCOME",)),
          (_GENERAL, "general_role_420000", 79, (None,)),
          (_GENERAL, "general_role_410000", 53, (None,)),
          (Family.HOLDING, "holding_role_420000", 79, (None,)),
          (Family.HOLDING, "holding_role_410000", 53, (None,)),
      ) for rule in _rules(family, role, _DURATION, sections, (
          (token, "oci.total", ("OTHER COMPREHENSIVE INCOME (LOSS)",)),
          (token + 1, "comprehensive_income.total", ("TOTAL COMPREHENSIVE INCOME (LOSS)",)),
      ))),
    *_rules(_GENERAL, "general_role_510011", _DURATION, (None,), (
        (2, "cash_flow.operating", ("CASH FLOWS FROM (USED IN) OPERATING ACTIVITIES",)),
        (32, "cash_flow.investing", ("CASH FLOWS FROM (USED IN) INVESTING ACTIVITIES",)),
        (74, "cash_flow.financing", ("CASH FLOWS FROM (USED IN) FINANCING ACTIVITIES",)),
        (119, "cash_flow.cash_opening", ("CASH AND CASH EQUIVALENTS AT THE BEGINNING OF THE PERIOD",)),
        (121, "cash_flow.cash_closing", ("CASH AND CASH EQUIVALENTS AT THE END OF THE PERIOD",)),
    )),
    # These holding locators and captions were witnessed in the reviewed holding exports.
    *(replace(rule, family=Family.HOLDING, role=rule.role.replace("general_", "holding_", 1),
              labels=rule.labels[:1], sections=rule.sections[:1])
      for rule in _RULES_V1 if
      (rule.role == _GENERAL_BALANCE and rule.account_id in {
          "assets.cash_equivalents", "assets.total", "liabilities.total", "equity.total", "liabilities_equity.total",
      }) or (rule.role == "general_role_520003" and rule.account_id in {
          "cash_flow.operating", "cash_flow.investing", "cash_flow.financing",
          "cash_flow.cash_opening", "cash_flow.cash_closing",
      })),
    *_rules(_BANK, "banks_role_210010", _INSTANT, _ASSETS, (
        (5, "assets.cash_equivalents", ("Cash and cash equivalents",)),
        (21, "bank.assets.loans", ("Loans",)),
        (50, "assets.total", ("TOTAL ASSETS",)),
    )),
    *_rules(_BANK, "banks_role_210010", _INSTANT, _BANK_LIABILITIES, (
        (52, "bank.liabilities.deposits", ("DEPOSITS",)),
        (83, "equity.total", ("EQUITY",)),
        (100, "liabilities_equity.total", ("Total equity and liabilities",)),
    )),
    *_rules(_BANK, "par-banks_role_210013", _INSTANT, _ASSETS, (
        (5, "assets.cash_equivalents", ("Cash and cash equivalents",)),
        (22, "bank.assets.loans", ("Loans",)),
        (49, "assets.total", ("TOTAL ASSETS",)),
    )),
    *_rules(_BANK, "par-banks_role_210013", _INSTANT, _BANK_LIABILITIES, (
        (51, "bank.liabilities.participation_funds", ("FUNDS COLLECTED",)),
        (74, "equity.total", ("EQUITY",)),
        (91, "liabilities_equity.total", ("Total equity and liabilities",)),
    )),
    *_rules(_BANK, "banks_role_310016", _DURATION, _BANK_RESULTS, (
        (3, "bank.income.interest", ("INTEREST INCOME",)),
        (21, "bank.income.net_interest", ("NET INTEREST INCOME OR EXPENSE",)),
        (63, "income.net_profit", ("NET PROFIT OR LOSS FOR THE PERIOD",)),
    )),
    *_rules(_BANK, "par-banks_role_310019", _DURATION, _BANK_RESULTS, (
        (3, "bank.income.profit_share", ("PROFIT SHARE INCOME",)),
        (14, "bank.income.profit_share_expense", ("PROFIT SHARE EXPENSES (-)",)),
        (64, "income.net_profit", ("NET PROFIT OR LOSS FOR THE PERIOD",)),
    )),
    *(replace(rule, role=role) for role in ("banks_role_420004", "par-banks_role_420005")
      for rule in _RULES_V1 if rule.role == "banks_role_420005"),
    *(replace(rule, role=role) for role in _BANK_VARIANT_CASH_ROLES
      for rule in _RULES_V1 if rule.role == "banks_role_510007"),
    *_rules(_FINANCE, "finance_role_510010", _DURATION, (None,), (
        (25, "cash_flow.operating", ("Cash flows from (used in) operating activities",)),
        (46, "cash_flow.cash_change", ("Net Increase (decrease) in cash and cash equivalents",)),
        (47, "cash_flow.cash_opening", ("Cash and Cash Equivalents at Beginning of the Period",)),
        (48, "cash_flow.cash_closing", ("Cash and Cash Equivalents at End of the Period",)),
    )),
    *_rules(_FINANCE, "finance_role_510010", _DURATION, ("CASH FLOWS FROM (USED IN) INVESTING ACTIVITIES",), (
        (36, "cash_flow.investing", ("Net cash flows from (used in) investing activities",)),
    )),
    *_rules(_FINANCE, "finance_role_510010", _DURATION, ("CASH FLOWS FROM (USED IN) FINANCING ACTIVITIES",), (
        (44, "cash_flow.financing", ("Net cash flows from (used in) financing activities",)),
    )),
)

_RELEASE_ACCOUNTS = tuple(
    replace(account, label_en="Loans reported as bank assets", label_tr="Banka varlıklarında raporlanan krediler")
    if account.account_id == "bank.assets.loans" else account
    for account in _ACCOUNTS
)
REGISTRY_V1_1 = AccountRegistry("1.1.0", _RELEASE_ACCOUNTS + _ADDED_ACCOUNTS, _RULES_V1 + _ADDED_RULES)


# Captions and locators verified against the original THYAO 2026-Q3 export.
# Keep separate IDs for current/non-current rows and investing/financing flows.
_GENERAL_CORE = (
    (_GENERAL_BALANCE, _INSTANT, ("CURRENT ASSETS",), (
        (6, "assets.current.financial_investments", "Financial Investments", "Kısa vadeli finansal yatırımlar"),
        (43, "assets.current.prepayments", "Prepayments", "Kısa vadeli peşin ödenmiş giderler"),
        (47, "assets.current.tax", "Current Tax Assets", "Cari dönem vergi varlıkları"),
        (55, "assets.current.total", "Total current assets", "Toplam dönen varlıklar"),
    )),
    (_GENERAL_BALANCE, _INSTANT, ("NON-CURRENT ASSETS",), (
        (57, "assets.noncurrent.financial_investments", "Financial Investments", "Uzun vadeli finansal yatırımlar"),
        (91, "assets.equity_method_investments", "Investments accounted for using equity method",
         "Özkaynak yöntemiyle değerlenen yatırımlar"),
        (93, "assets.investment_property", "Investment property", "Yatırım amaçlı gayrimenkuller"),
        (108, "assets.right_of_use", "Right of Use Assets", "Kullanım hakkı varlıkları"),
        (118, "assets.other_intangibles", "Other intangible assets", "Diğer maddi olmayan duran varlıklar"),
        (119, "assets.noncurrent.prepayments", "Prepayments", "Uzun vadeli peşin ödenmiş giderler"),
        (122, "assets.deferred_tax", "Deferred Tax Asset", "Ertelenmiş vergi varlığı"),
        (128, "assets.noncurrent.total", "Total non-current assets", "Toplam duran varlıklar"),
    )),
    (_GENERAL_BALANCE, _INSTANT, ("CURRENT LIABILITIES",), (
        (143, "liabilities.current.portion_of_noncurrent_borrowings", "Current Portion of Non-current Borrowings",
         "Uzun vadeli borçlanmaların kısa vadeli kısımları"),
        (151, "liabilities.current.lease", "Lease Liabilities", "Kısa vadeli kiralama yükümlülükleri"),
        (180, "liabilities.current.tax", "Current tax liabilities, current", "Dönem kârı vergi yükümlülüğü"),
        (191, "liabilities.current.total", "Total current liabilities", "Toplam kısa vadeli yükümlülükler"),
    )),
    (_GENERAL_BALANCE, _INSTANT, ("NON-CURRENT LIABILITIES",), (
        (201, "liabilities.noncurrent.lease", "Lease Liabilities", "Uzun vadeli kiralama yükümlülükleri"),
        (237, "liabilities.deferred_tax", "Deferred Tax Liabilities", "Ertelenmiş vergi yükümlülüğü"),
        (241, "liabilities.noncurrent.total", "Total non-current liabilities", "Toplam uzun vadeli yükümlülükler"),
    )),
    (_GENERAL_BALANCE, _INSTANT, ("EQUITY",), (
        (244, "equity.owners", "Equity attributable to owners of parent", "Ana ortaklığa ait özkaynaklar"),
        (245, "equity.issued_capital", "Issued capital", "Ödenmiş sermaye"),
    )),
    ("general_role_520003", _DURATION, (None,), (
        (7, "cash_flow.adjustments.depreciation_amortization", "Adjustments for depreciation and amortisation expense",
         "Amortisman ve itfa gideri düzeltmeleri"),
        (65, "cash_flow.working_capital_change", "Changes in Working Capital", "İşletme sermayesindeki değişimler"),
        (116, "cash_flow.operating.income_taxes", "Income taxes refund (paid)", "Vergi iadeleri (ödemeleri)"),
        (131, "cash_flow.investing.ppe_disposals", "Proceeds from sales of property, plant and equipment",
         "Maddi duran varlık satışlarından nakit girişleri"),
        (134, "cash_flow.investing.ppe_purchases", "Purchase of property, plant and equipment",
         "Maddi duran varlık alımlarından nakit çıkışları"),
        (178, "cash_flow.financing.borrowing_proceeds", "Proceeds from borrowings",
         "Borçlanmadan kaynaklanan nakit girişleri"),
        (183, "cash_flow.financing.borrowing_repayments", "Repayments of borrowings",
         "Borç ödemelerinden kaynaklanan nakit çıkışları"),
        (190, "cash_flow.financing.lease_payments", "Payments of Lease Liabilities",
         "Kiralama yükümlülüklerine ilişkin ödemeler"),
        (194, "cash_flow.financing.dividends_paid", "Dividends Paid", "Ödenen temettüler"),
        (205, "cash_flow.exchange_rate_effect", "Effect of exchange rate changes on cash and cash equivalents",
         "Kur değişiminin nakit ve nakit benzerleri üzerindeki etkisi"),
    )),
)

REGISTRY_V1_2 = AccountRegistry(
    "1.2.0",
    REGISTRY_V1_1.accounts + tuple(CanonicalAccount(account_id, en, tr)
                                   for _, _, _, entries in _GENERAL_CORE for _, account_id, en, tr in entries),
    REGISTRY_V1_1.rules + tuple(
        rule for role, period, sections, entries in _GENERAL_CORE
        for rule in _rules(_GENERAL, role, period, sections,
                           tuple((token, account_id, (en,)) for token, account_id, en, _ in entries))
    ),
)
REGISTRIES = MappingProxyType({registry.version: registry for registry in (REGISTRY_V1, REGISTRY_V1_1, REGISTRY_V1_2)})
