"""Focused synthetic tests of account mapping and unchanged source observations."""

from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
import re

import pytest

from kapfinance._account_registry import REGISTRIES, REGISTRY_V1, REGISTRY_V1_1, REGISTRY_V1_2
from kapfinance._archive_validation import _LAYOUTS
from kapfinance._general_statement import ValueStatus, parse_statement
from kapfinance._insurance_statement import parse_insurance_income_statement
from kapfinance._standardization import MappingStatus, standardize_statement
from kapfinance.enumeration import (
    FAMILIES, Family, _CELL_ARCHIVE_CONFIG, _FINANCE_ROLES, _PARTICIPATION_ROLES, enumerate_source,
)
from kapfinance.metadata import PeriodKind, PeriodRelation, Qualifier, extract_metadata
from test_balance_sheet import _parse as parse_balance, _report as balance_report
from test_banking_balance_sheet import _heading as bank_heading, _report as bank_report, _row as bank_row
from test_equity_statement import _parse as parse_equity, _report as equity_report
from test_income_statement import (
    _cumulative, _heading, _parse as parse_income, _report as income_report, _row, _typed_row,
)
from test_insurance_statement import _heading as role_heading, _parse as parse_insurance, _report
from test_report_enumeration import source


_BALANCE = FAMILIES[Family.GENERAL][0]
_INSURANCE_INCOME = FAMILIES[Family.INSURANCE][1]


def _balance_row(number, label, *values):
    return _row(number, label, values, role=_BALANCE)


def test_bilingual_balance_labels_preserve_exact_source_context_and_maturity():
    raw = balance_report(
        role_heading(_BALANCE, 3, "DÖNEN VARLIKLAR"),
        _balance_row(4, " Nakit ve Nakit Benzerleri ", "0", ""),
        _balance_row(22, "Ticari Alacaklar", "1.234,5600", '<span title="8">9</span>'),
        role_heading(_BALANCE, 60, "NON-CURRENT ASSETS"),
        _balance_row(73, "Trade Receivables", "1", "2"),
        _balance_row(74, "Trade Receivables", "1", "2"),
    )
    original = parse_balance(raw)
    result = standardize_statement(original)
    cash, current, noncurrent, unknown = result.rows
    assert REGISTRIES[result.registry_version] is REGISTRY_V1_2
    assert cash.original.label.raw_text == " Nakit ve Nakit Benzerleri "
    assert cash.mapping.account.label_en == "Cash and cash equivalents"
    assert cash.mapping.account.label_tr == "Nakit ve nakit benzerleri"
    assert current.mapping.account.account_id == "assets.current.trade_receivables"
    assert noncurrent.mapping.account.account_id == "assets.noncurrent.trade_receivables"
    assert unknown.mapping.status is MappingStatus.UNMAPPED and unknown.mapping.account is None
    facts = list(result.observations())
    assert len(facts) == 8 and facts[0].reported_amount == Decimal(0)
    assert facts[1].original.status is ValueStatus.BLANK and facts[1].reported_amount is None
    assert facts[2].reported_amount.as_tuple() == Decimal("1234.5600").as_tuple()
    assert facts[3].original.status is ValueStatus.CONFLICTING_TITLE and facts[3].reported_amount is None
    assert facts[3].mapping.status is MappingStatus.MAPPED and facts[3].original.raw_titles == ("8",)
    assert facts[0].currency == "TRY" and facts[0].monetary_scale == 1000
    assert facts[0].original.context is original.rows[0].values[0].context
    assert facts[0].statement.capture.location.document_sha256 == sha256(raw).hexdigest()
    assert facts[0].statement.metadata is original.metadata


def test_locator_context_disagreement_and_duplicate_locator_are_conflicts():
    statement = parse_balance(balance_report(
        role_heading(_BALANCE, 3, "CURRENT ASSETS"),
        _balance_row(73, "Trade Receivables", "1", "2"),
        _balance_row(4, "Cash and cash equivalents", "1", "2"),
        _balance_row(4, "Wrong caption", "1", "2"),
        _balance_row(22, "Other receivables", "1", "2"),
    ))
    first, *duplicates, last = [row.mapping for row in standardize_statement(statement).rows]
    assert first.candidate_account_ids == ("assets.noncurrent.trade_receivables",)
    assert first.reason == last.reason == "locator_disagrees_with_label_or_context"
    assert all(m.status is MappingStatus.CONFLICTING and m.account is None for m in (first, last, *duplicates))
    assert all(m.reason == "duplicate_source_locator" for m in duplicates)


def test_new_maturity_rules_require_layout_locator_and_section():
    statement = parse_balance(balance_report(
        role_heading(_BALANCE, 3, "CURRENT ASSETS"),
        _balance_row(6, "Financial Investments", "9", ""),
        _balance_row(8, "Financial Investments", "3", "4"),
        role_heading(_BALANCE, 56, "NON-CURRENT ASSETS"),
        _balance_row(57, "Financial Investments", "8", ""),
        _balance_row(55, "Total current assets", "1", "2"),
    ))
    first, other, second, wrong_section = standardize_statement(statement).rows
    assert first.mapping.account.account_id == "assets.current.financial_investments"
    assert second.mapping.account.account_id == "assets.noncurrent.financial_investments"
    assert other.mapping.status is MappingStatus.UNMAPPED
    assert wrong_section.mapping.status is MappingStatus.CONFLICTING
    assert wrong_section.mapping.account is None
    assert first.original.values[1].reported_amount is None
    assert standardize_statement(statement, registry=REGISTRY_V1_1).rows[0].mapping.account is None


def test_registry_versions_and_ambiguous_candidates_are_order_independent():
    statement = parse_balance(balance_report(
        role_heading(_BALANCE, 3, "CURRENT ASSETS"),
        _balance_row(4, "Cash and cash equivalents", "0", ""),
    ))
    released = standardize_statement(statement)
    rule, = REGISTRY_V1.by_locator[(Family.GENERAL, _BALANCE, "4")]
    alternative = replace(rule, account_id="assets.total")
    proposed = replace(REGISTRY_V1, version="2.0.0-test", rules=(alternative, rule))
    ambiguous = standardize_statement(statement, registry=proposed).rows[0].mapping
    reversed_registry = replace(proposed, rules=(rule, alternative))
    assert ambiguous == standardize_statement(statement, registry=reversed_registry).rows[0].mapping
    assert ambiguous.status is MappingStatus.AMBIGUOUS and ambiguous.account is None
    assert ambiguous.candidate_account_ids == ("assets.cash_equivalents", "assets.total")
    assert len(ambiguous.rule_ids) == 2 and ambiguous.registry_version != released.registry_version
    assert released == standardize_statement(statement)
    original = standardize_statement(statement, registry=REGISTRIES["1.0.0"])
    assert original.rows[0].mapping.account == released.rows[0].mapping.account
    assert original.registry_version != released.registry_version
    with pytest.raises(ValueError, match="Invalid account rule"):
        replace(REGISTRY_V1, rules=(rule, rule))


def test_distinct_profit_and_comprehensive_income_and_unknown_typed_units():
    original = parse_income(income_report(
        _heading(2, "PROFIT (LOSS)"),
        _row(62, "Owners of Parent", ("3", "4")),
        _row(66, "Earnings per share", ("", ""), typed_parent=True),
        _typed_row("1", ""),
        _heading(71, "OTHER COMPREHENSIVE INCOME"),
        _row(151, "Owners of Parent", ("5", "6")),
        headers=_cumulative(),
    ))
    result = standardize_statement(original)
    profit, _, typed, comprehensive = result.rows
    assert profit.mapping.account.account_id == "income.net_profit.owners"
    assert comprehensive.mapping.account.account_id == "comprehensive_income.owners"
    assert typed.mapping.status is MappingStatus.UNMAPPED
    observation = next(o for o in result.observations() if o.row is typed)
    assert observation.reported_amount == Decimal(1)
    assert observation.currency is observation.monetary_scale is None
    assert observation.original.context.period_kind is PeriodKind.DURATION


@pytest.mark.parametrize("life_heading", ["LIFE TECHNICAL INCOME", "NON-LIFE TECHNICAL INCOME"])
def test_insurance_premiums_require_the_correct_physical_branch(life_heading):
    role = _INSURANCE_INCOME
    raw = _report(
        role,
        role_heading(role, 2, "I-TECHNICAL PART"),
        _row(3, "NON-LIFE TECHNICAL INCOME", ("1", "2"), role=role),
        _row(4, "Earned Premiums (Net of Reinsurer Share)", ("1", "2"), role=role),
        _row(5, "Written Premiums (Net of Reinsurer Share)", ("1", "2"), role=role),
        _row(41, life_heading, ("3", "4"), role=role),
        _row(42, "Earned Premiums (Net of Reinsurer Share)", ("3", "4"), role=role),
        _row(43, "Written Premiums (Net of Reinsurer Share)", ("3", "4"), role=role),
        headers=_cumulative(),
    )
    result = standardize_statement(parse_insurance(parse_insurance_income_statement, raw))
    assert result.rows[2].mapping.account.account_id == "insurance.nonlife.written_premiums_net"
    life = result.rows[-1].mapping
    if life_heading.startswith("LIFE"):
        assert life.account.account_id == "insurance.life.written_premiums_net"
    else:
        assert life.status is MappingStatus.CONFLICTING and life.account is None


def test_finance_roles_are_distinct_and_keep_all_reported_dimension_cells():
    raw = bank_report(bank_heading("ASSETS"), bank_row("1", "2", "3", "", "0", "0"))
    bank_roles = FAMILIES[Family.BANKS]
    # This fixture uses the same presentation grid as the finance adapter.
    raw = raw.replace(f"{bank_roles[0]}-row-3".encode(), f"{bank_roles[0]}-row-9".encode())
    raw = raw.replace(b"Loans &amp; advances", b"Factoring Receivables")
    bank = source(raw)
    bank_enumeration = enumerate_source(bank).interpretation
    bank_metadata = extract_metadata(bank, bank_enumeration).interpretation
    bank_result = standardize_statement(parse_statement(bank, bank_enumeration, bank_metadata,
                                                        _LAYOUTS[bank_roles[0]]))
    assert bank_result.rows[0].mapping.status is MappingStatus.UNMAPPED
    for canonical, variant in zip(bank_roles, _FINANCE_ROLES):
        raw = raw.replace(canonical.encode(), variant.encode())
    capture = source(raw)
    enumeration = enumerate_source(capture, config=_CELL_ARCHIVE_CONFIG).interpretation
    metadata = extract_metadata(capture, enumeration).interpretation
    statement = parse_statement(capture, enumeration, metadata, _LAYOUTS[_FINANCE_ROLES[0]])
    result = standardize_statement(statement)
    assert result.family is Family.FINANCE
    row, = result.rows
    assert row.mapping.account.account_id == "finance.assets.factoring_receivables"
    facts = list(result.observations())
    assert [f.original.dimension_context.qualifier for f in facts] == list(
        (Qualifier.TC, Qualifier.FC, Qualifier.Total) * 2)
    assert [f.reported_amount for f in facts] == [Decimal(1), Decimal(2), Decimal(3), None, Decimal(0), Decimal(0)]
    assert all(f.original.dimension_context.parent_period_evidence_id == f.original.context.evidence_id for f in facts)
    broken = replace(row.original, values=(replace(facts[0].original, dimension_context=None), *row.original.values[1:]))
    unresolved = standardize_statement(replace(statement, rows=(broken,)))
    assert unresolved.rows[0].mapping.reason == "unresolved_dimension_context"
    assert next(unresolved.observations()).reported_amount == Decimal(1)


def test_historical_filing_values_and_unknown_presentation_stay_separate():
    def parse(amount, units):
        return parse_balance(balance_report(
            role_heading(_BALANCE, 3, "CURRENT ASSETS"),
            _balance_row(4, "Cash and cash equivalents", amount, "1"),
            presentation=units,
        ))

    first = next(standardize_statement(parse("11", "1.000 TL")).observations())
    second = next(standardize_statement(parse("12", "Unknown denomination")).observations())
    assert first.mapping.account == second.mapping.account
    assert first.original.context.end == second.original.context.end
    assert first.statement.capture.location.document_sha256 != second.statement.capture.location.document_sha256
    assert first.statement.metadata.report_metadata.snapshot_key != second.statement.metadata.report_metadata.snapshot_key
    assert (first.reported_amount, second.reported_amount) == (Decimal(11), Decimal(12))
    assert (first.monetary_scale, second.monetary_scale, second.currency) == (1000, None, None)


def test_competing_source_rows_in_one_account_context_remain_conflicting():
    statement = parse_balance(balance_report(
        role_heading(_BALANCE, 3, "CURRENT ASSETS"),
        _balance_row(4, "Cash and cash equivalents", "1", ""),
        _balance_row(6, "Cash and cash equivalents", "3", "0"),
    ))
    rule, = REGISTRY_V1_1.by_locator[(Family.GENERAL, _BALANCE, "4")]
    registry = replace(REGISTRY_V1_1, version="2.0.0-test", rules=(rule, replace(rule, row_token="6")))
    result = standardize_statement(statement, registry=registry)
    assert all(row.mapping.status is MappingStatus.CONFLICTING and row.mapping.account is None
               and row.mapping.candidate_account_ids == ("assets.cash_equivalents",)
               and row.mapping.reason == "competing_rows_for_account_context" for row in result.rows)
    assert [obs.reported_amount for obs in result.observations()] == [Decimal(1), None, Decimal(3), Decimal(0)]


@pytest.mark.parametrize(("family", "tokens"), (
    (Family.GENERAL, (9, 39, 43, 73)),
    (Family.BANKS, (6, 22, 26, 42)),
    (Family.INSURANCE, (5, 20, 24, 39)),
))
def test_equity_accounts_keep_opening_closing_blocks_and_column_dimensions(family, tokens):
    def parse(locators):
        rule_tokens = dict(zip((5, 8, 11, 14), locators))
        return parse_equity(re.sub(
            rb"-row-(\d+) data-input-row",
            lambda match: f'-row-{rule_tokens.get(int(match[1]), 200 + int(match[1]))} data-input-row'.encode(),
            equity_report(family),
        ))

    result = standardize_statement(parse(tokens))
    rows = [row for row in result.rows if row.mapping.status is MappingStatus.MAPPED]
    assert [r.mapping.account.account_id for r in rows] == ["equity.opening", "equity.closing"] * 2
    assert [r.original.row_block_context.relation for r in rows] == [
        PeriodRelation.PREVIOUS, PeriodRelation.PREVIOUS, PeriodRelation.CURRENT, PeriodRelation.CURRENT,
    ]
    facts = [o for o in result.observations() if o.row is rows[0]]
    assert [o.original.column_dimension.source_index for o in facts] == ["4", "7", "8", "10"]
    assert facts[1].reported_amount is None and facts[2].reported_amount == Decimal(0)
    switched = standardize_statement(parse((*tokens[2:], *tokens[:2])))
    assert [r.mapping.status for r in switched.rows if r.mapping.rule_ids] == [MappingStatus.CONFLICTING] * 4


def test_participation_funds_require_their_own_role_and_caption():
    role = FAMILIES[Family.BANKS][0]
    row = bank_row("1", "2", "3", "1", "2", "3").replace(f"{role}-row-3", f"{role}-row-51")
    raw = bank_report(bank_heading("LIABILITY AND EQUITY ITEMS"), row.replace("Loans &amp; advances", "FUNDS COLLECTED"))
    for canonical, variant in zip(FAMILIES[Family.BANKS], _PARTICIPATION_ROLES):
        raw = raw.replace(canonical.encode(), variant.encode())

    def account(raw):
        capture = source(raw)
        enumeration = enumerate_source(capture, config=_CELL_ARCHIVE_CONFIG).interpretation
        metadata = extract_metadata(capture, enumeration).interpretation
        stmt = parse_statement(capture, enumeration, metadata, _LAYOUTS[_PARTICIPATION_ROLES[0]])
        return standardize_statement(stmt).rows[0].mapping

    assert account(raw).account.account_id == "bank.liabilities.participation_funds"
    assert account(raw.replace(b"FUNDS COLLECTED", b"DEPOSITS")).status is MappingStatus.CONFLICTING
