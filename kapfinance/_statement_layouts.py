"""Supported statement layouts shared by the Company API and archive tooling."""

from dataclasses import replace

from ._balance_sheet import _HISTORICAL_LAYOUT as _EARLY_BALANCE, _LAYOUT as _GENERAL_BALANCE
from ._banking_balance_sheet import _LAYOUT as _BANK_BALANCE
from ._banking_cash_flow_statement import _LAYOUT as _BANK_CASH
from ._banking_income_statement import _LAYOUT as _BANK_INCOME
from ._banking_oci_statement import _LAYOUT as _BANK_OCI
from ._banking_off_balance_sheet import _LAYOUT as _BANK_OFF_BALANCE
from ._cash_flow_statement import _HISTORICAL_LAYOUT as _EARLY_CASH, _LAYOUT as _GENERAL_CASH
from ._income_statement import _LAYOUT as _GENERAL_INCOME
from ._insurance_statement import (
    _BALANCE_SHEET as _INSURANCE_BALANCE, _CASH_FLOW_STATEMENT as _INSURANCE_CASH,
    _INCOME_STATEMENT as _INSURANCE_INCOME,
)
from .enumeration import (
    _ALTERNATE_BANK_ROLES, _ARCHIVE_EQUITY_ROLES, _FINANCE_ROLES,
    _HOLDING_VARIANTS, _PARTICIPATION_ROLES, _SPLIT_GENERAL_ROLES,
)


_LAYOUTS = {layout.role: layout for layout in (
    _GENERAL_BALANCE, _GENERAL_INCOME, _GENERAL_CASH, _BANK_BALANCE, _BANK_OFF_BALANCE,
    _BANK_INCOME, _BANK_OCI, _BANK_CASH, _INSURANCE_BALANCE, _INSURANCE_INCOME, _INSURANCE_CASH,
)}
_BANK_LAYOUTS = (_BANK_BALANCE, _BANK_OFF_BALANCE, _BANK_INCOME, _BANK_OCI, _BANK_CASH)
for _roles, _family_name in ((_PARTICIPATION_ROLES, "participation banking"),
                             (_ALTERNATE_BANK_ROLES, "banking"), (_FINANCE_ROLES, "finance company")):
    _LAYOUTS.update({role: replace(layout, role=role, family_name=_family_name)
                     for role, layout in zip(_roles[:-1], _BANK_LAYOUTS)})
_LAYOUTS[_SPLIT_GENERAL_ROLES[1]] = replace(_GENERAL_INCOME, role=_SPLIT_GENERAL_ROLES[1],
                                           section_labels=("PROFIT (LOSS)",))
_LAYOUTS[_SPLIT_GENERAL_ROLES[2]] = replace(_BANK_OCI, role=_SPLIT_GENERAL_ROLES[2],
                                           family_name="general-company")
_LAYOUTS["general_role_310002"] = replace(_GENERAL_INCOME, role="general_role_310002")
_LAYOUTS["general_role_410000"] = replace(_LAYOUTS[_SPLIT_GENERAL_ROLES[2]], role="general_role_410000")
_LAYOUTS["general_role_510011"] = replace(_GENERAL_CASH, role="general_role_510011")
for _holding in _HOLDING_VARIANTS:
    _LAYOUTS.update({role: replace(layout, role=role, family_name="holding company")
                     for role, layout in zip(_holding, (_GENERAL_BALANCE, _GENERAL_INCOME,
                                            _LAYOUTS[_SPLIT_GENERAL_ROLES[2]], _GENERAL_CASH))})

for _early in (_EARLY_BALANCE, _EARLY_CASH):
    _LAYOUTS[_early.role] = _early
    _role = _early.role.replace("general_role_", "holding_role_")
    _LAYOUTS[_role] = replace(_early, role=_role, family_name="holding company")

_BALANCE_LAYOUTS = (_GENERAL_BALANCE, _BANK_BALANCE, _INSURANCE_BALANCE)
_INCOME_LAYOUTS = (_GENERAL_INCOME, _BANK_INCOME, _INSURANCE_INCOME)
_CASH_LAYOUTS = (_GENERAL_CASH, _BANK_CASH, _INSURANCE_CASH)

# Layout variants retain their original semantic name.
_COMPANY_ROLES = {
    kind: frozenset(role for role, layout in _LAYOUTS.items()
                    if layout.name in {base.name for base in layouts})
    for kind, layouts in (("balance sheet", _BALANCE_LAYOUTS),
                          ("income statement", _INCOME_LAYOUTS), ("cash flow", _CASH_LAYOUTS))
}
_COMPANY_ROLES["equity statement"] = _ARCHIVE_EQUITY_ROLES

# Separate comprehensive income statements are optional in supported exports.
# Keep them outside the four required roles used by public KAP discovery.
_COMPREHENSIVE_INCOME = "comprehensive income statement"
_OCI_ROLES = frozenset(role for role, layout in _LAYOUTS.items() if layout.name == _BANK_OCI.name)
