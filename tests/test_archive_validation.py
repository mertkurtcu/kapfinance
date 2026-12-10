"""Synthetic end-to-end and independent witness checks for archive validation."""

from collections import Counter
from dataclasses import replace
from decimal import Decimal, localcontext
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys

import pytest

from kapfinance._archive_evidence import statement_rows, verify_cells
from kapfinance._archive_reconciliation import reconcile
from kapfinance._archive_validation import _MAX_LINE, _members
from kapfinance._equity_statement import parse_equity_statement
from kapfinance._general_statement import LayoutIssue, _VerifiedStatementSource
from kapfinance.enumeration import FAMILIES, Family

from test_balance_sheet import _inputs
from test_balance_sheet import _parse as parse_balance, _report as balance_report, _row as balance_row, _value
from test_banking_balance_sheet import _parse as parse_bank, _report as bank_report, _row as bank_row
from test_cash_flow_statement import _parse as parse_cash, _report as cash_report, _row as cash_row
from test_equity_statement import _parse as parse_equity, _report as equity_report
from test_income_statement import (
    _cumulative, _parse as parse_income, _report as income_report, _row as income_row, _typed_row,
)


def _witnesses(raw, result):
    _, enumeration, _ = _inputs(raw)
    tables = statement_rows(raw, enumeration.interpretation)
    return Counter(verify_cells(raw, result, tables[result.presentation.role_raw]))


@pytest.mark.parametrize("family", tuple(FAMILIES))
def test_equity_witnesses_detect_missing_cells_and_wrong_dimension(family):
    raw = equity_report(family)
    result = parse_equity(raw)
    verified = _witnesses(raw, result)
    assert verified["cells", "source"] == verified["cells", "evidence_verified"] == 32
    assert verified["cells", "blank"] == 8
    assert verified["cells", "explicit_zero"] == 8
    row, *others = result.rows
    first, second, third, _ = row.values
    wrong = replace(first, column_dimension=second.column_dimension)
    damaged = replace(result, rows=(replace(row, values=(wrong, second, third)), *others))
    issues = _witnesses(raw, damaged)
    assert issues["parser_defect", "physical_cell_coverage"] == 1
    assert issues["parser_defect", "context_or_dimension_binding"] == 1


def test_banking_dimension_and_value_witnesses_detect_false_zero():
    raw = bank_report(bank_row("1", "", "1", "0", "3", "3"))
    result = parse_bank(raw)
    baseline = _witnesses(raw, result)
    assert baseline["cells", "binding_verified"] == 6
    assert baseline["cells", "blank"] == baseline["cells", "explicit_zero"] == 1
    row, = result.rows
    first, second, *others = row.values
    damaged = replace(result, rows=(replace(
        row, values=(first, replace(second, reported_amount=Decimal(0)), *others)),))
    assert _witnesses(raw, damaged)["parser_defect", "amount_or_missing_value"] == 1
    assert ("unavailable", "banking_tc_plus_fc.blank_operand") in tuple(reconcile(result, True))
    assert ("exact", "banking_tc_plus_fc") in tuple(reconcile(result, True))


def test_unclassified_period_retains_proven_column_position():
    raw = balance_report(balance_row(_value("1"), _value("0")),
                         contexts=["Current Period 31.12.2025", "Unclassified"])
    statement = parse_balance(raw)
    assert statement.issues == (LayoutIssue.UNRESOLVED_PERIOD,)
    findings = _witnesses(raw, statement)
    assert findings["cells", "binding_verified"] == 2
    assert not any(category == "parser_defect" for category, _ in findings)

    row, = statement.rows
    first, second = row.values
    shifted = replace(statement, rows=(replace(row, values=(first, replace(second, context=first.context))),))
    assert _witnesses(raw, shifted)["parser_defect", "context_or_dimension_binding"] == 1


def test_nested_typed_caption_keeps_binding_without_monetary_units():
    raw = income_report(income_row(2, "Per-share parent", ["", ""], typed_parent=True),
                        _typed_row("0", ""), headers=_cumulative())
    result = parse_income(raw)
    assert all(not row.uses_presentation_units for row in result.rows)
    findings = _witnesses(raw, result)
    assert findings["cells", "binding_verified"] == 4
    assert findings["cells", "explicit_zero"] == 1
    assert not any(key[0] == "parser_defect" for key in findings)


def test_shared_statement_input_can_only_be_used_for_its_verified_capture():
    raw = equity_report(Family.GENERAL)
    source, enumeration, metadata = _inputs(raw)
    verified = _VerifiedStatementSource(source, enumeration.interpretation, metadata.interpretation)
    result = parse_equity_statement(source, enumeration.interpretation, metadata.interpretation,
                                    verified_source=verified)
    assert result.capture == source.capture and len(result.rows) == 8
    other, _, _ = _inputs(raw)
    with pytest.raises(ValueError, match="differ from the verified source"):
        parse_equity_statement(other, enumeration.interpretation, metadata.interpretation,
                               verified_source=verified)


def test_cash_checks_exact_precision_and_distinguishes_source_conflicts():
    raw = cash_report(
        cash_row(2, "Cash and Cash Equivalents at Beginning of the Period", "1000000000000000000", "3"),
        cash_row(3, "Net Increase in Cash and Cash Equivalents", "0,01", "2"),
        cash_row(4, "Cash and Cash Equivalents at End of the Period", "1000000000000000000,01", "4"),
        cash_row(5, "Another account", '<span title="8">7</span>', ""),
    )
    statement = parse_cash(raw)
    findings = _witnesses(raw, statement)
    assert findings["source_discrepancy", "display_title_disagreement"] == 1
    assert not any(key[0] == "parser_defect" for key in findings)
    with localcontext() as context:
        context.prec = 2
        assert tuple(reconcile(statement, True)) == (
            ("exact", "cash_opening_plus_change"), ("source_discrepancy", "cash_opening_plus_change"))
    assert tuple(reconcile(statement, False)) == (("unavailable", "cash_opening_plus_change.unverified_statement"),)


def test_separate_cash_inflation_effect_is_required_when_reported():
    raw = cash_report(
        cash_row(2, "Net Increase in Cash and Cash Equivalents", "4", "4"),
        cash_row(3, "Cash and Cash Equivalents at the Beginning of the Period", "9", "9"),
        cash_row(4, "Inflation Effect on Cash and Cash Equivalents", "-2", ""),
        cash_row(5, "Cash and Cash Equivalents at the End of the Period", "11", "13"),
    )
    assert tuple(reconcile(parse_cash(raw), True)) == (
        ("exact", "cash_opening_plus_change"), ("unavailable", "cash_opening_plus_change.blank_operand"))


def test_cash_effect_outside_reported_balance_bridge_is_unavailable():
    raw = cash_report(
        cash_row(2, "Inflation Effect on Cash and Cash Equivalents", "-2", "0"),
        cash_row(3, "Net Increase in Cash and Cash Equivalents", "4", "4"),
        cash_row(4, "Cash and Cash Equivalents at the Beginning of the Period", "9", "9"),
        cash_row(5, "Cash and Cash Equivalents at the End of the Period", "11", "13"),
    )
    assert tuple(reconcile(parse_cash(raw), True)) == (
        ("unavailable", "cash_opening_plus_change.unverified_inflation_placement"),) * 2


def _manifest_line(path: str, raw: bytes) -> bytes:
    return json.dumps({"path": path, "locator": path, "occurrence": 0,
                       "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}).encode() + b"\n"


def test_oversized_and_duplicate_key_manifest_entries_are_isolated():
    good = _manifest_line("test.xls", b"abc")
    bad = good.replace(b'"size": 3', b'"size": 0, "size": 3')
    first, second, third = _members(BytesIO(b"x" * (_MAX_LINE + 8) + b"\n" + bad + good))
    assert first is second is None
    assert third.path == "test.xls"


def test_cli_catalog_roundtrip_aggregate_limit_and_privacy(tmp_path):
    locator = "PrivateArchiveName/SECRETFIRM_0042_2025_4.xls"
    member = tmp_path / locator
    member.parent.mkdir()
    raw = equity_report(Family.GENERAL)
    member.write_bytes(raw)
    manifest = tmp_path / "private.jsonl"
    good = _manifest_line(locator, raw)
    wrong = _manifest_line(locator, raw[:-1] + b"!")
    traversal = _manifest_line("../missing.xls", raw)
    manifest.write_bytes(good + wrong + traversal + b"broken JSON beyond the limit\n")
    result = subprocess.run([
        sys.executable, "-m", "kapfinance._archive_validation", "--root", str(tmp_path),
        "--manifest", str(manifest), "--limit", "3",
    ], check=False, capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1])
    assert result.returncode == 1
    assert result.stderr == ""
    output = json.loads(result.stdout)
    assert output["reports"]["attempted"] == 3
    assert output["reports"]["identity_verified"] == output["reports"]["catalog_source_verified"] == 1
    assert output["reports"]["enumerated"] == output["reports"]["metadata_extracted"] == 1
    assert output["coverage"]["verified_roles"]["general_role_610000"] == 1
    assert output["reports_with_findings"]["source_identity_failure"] == 2
    assert output["findings"]["source_identity_failure"] == {
        "member_digest_or_size_mismatch": 1, "member_unreadable_or_outside_root": 1}
    for private in (locator, hashlib.sha256(raw).hexdigest(), "-1.234.567,8900", "Note & proof"):
        assert private not in result.stdout
