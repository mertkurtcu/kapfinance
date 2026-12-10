"""Focused proof, version and value regressions for the reviewed archive cell roles."""

from collections import Counter
from uuid import uuid4

import pytest

from kapfinance._archive_evidence import statement_rows, verify_cells
from kapfinance._archive_validation import _LAYOUTS
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance._general_statement import LayoutIssue, ValueStatus, parse_statement
from kapfinance.enumeration import (
    FAMILIES, Family, Status, _ALTERNATE_BANK_ROLES, _ARCHIVE_CONFIG, _CELL_ARCHIVE_CONFIG,
    _FINANCE_ROLES, _PARTICIPATION_ROLES, _SPLIT_GENERAL_ROLES,
    assert_physical_mapping_compatible, enumerate_source,
)
from kapfinance.metadata import ContextKind, Qualifier, extract_metadata

from test_archive_enumeration import _paired_roles
from test_balance_sheet import _parse as parse_balance, _report as balance_report, _row as balance_row, _value
from test_banking_balance_sheet import _report as bank_report, _row as bank_row
from test_report_enumeration import source


def _dimension_report(roles):
    raw = bank_report(bank_row("1", "2", "3", "", "0", "0"))
    for canonical, variant in zip(FAMILIES[Family.BANKS], roles):
        raw = raw.replace(canonical.encode(), variant.encode())
    return raw


def _witness_counts(raw, enumeration, statement):
    witness = statement_rows(raw, enumeration)[statement.presentation.role_raw]
    return Counter(verify_cells(raw, statement, witness))


@pytest.mark.parametrize("roles", [_PARTICIPATION_ROLES, _ALTERNATE_BANK_ROLES, _FINANCE_ROLES])
def test_reviewed_dimensional_roles_bind_exact_source_columns(roles):
    raw = _dimension_report(roles)
    capture = source(raw)
    run = enumerate_source(capture, config=_CELL_ARCHIVE_CONFIG)
    enumeration = run.interpretation
    expected_family = Family.FINANCE if roles == _FINANCE_ROLES else Family.BANKS
    assert enumeration.family is expected_family
    metadata = extract_metadata(capture, enumeration).interpretation
    statement = parse_statement(capture, enumeration, metadata, _LAYOUTS[roles[0]])

    assert statement.presentation.role_raw == roles[0]
    row, = statement.rows
    assert [cell.dimension_context.qualifier for cell in row.values] == [
        Qualifier.TC, Qualifier.FC, Qualifier.Total] * 2
    assert all(cell.dimension_context.parent_period_evidence_id == cell.context.evidence_id
               for cell in row.values)
    findings = _witness_counts(raw, enumeration, statement)
    assert findings["cells", "binding_verified"] == 6
    assert findings["cells", "blank"] == 1 and findings["cells", "explicit_zero"] == 2
    assert not any(category == "parser_defect" for category, _ in findings)


def test_archive_cell_profile_keeps_historical_catalog_interpretations(tmp_path):
    capture = source(_dimension_report(_PARTICIPATION_ROLES))
    legacy, current = (enumerate_source(capture, config=config)
                       for config in (_ARCHIVE_CONFIG, _CELL_ARCHIVE_CONFIG))
    old_meta, new_meta = (extract_metadata(capture, record.interpretation) for record in (legacy, current))
    assert legacy.interpretation.interpretation_key != current.interpretation.interpretation_key
    assert_physical_mapping_compatible(legacy.interpretation, current.interpretation)
    old, new = old_meta.interpretation, new_meta.interpretation
    assert tuple(s.physical_witness for s in old.statements) == tuple(s.physical_witness for s in new.statements)
    assert old.report_metadata.report_ref == new.report_metadata.report_ref
    assert old.report_metadata.snapshot_key != new.report_metadata.snapshot_key
    assert sum(c.kind is ContextKind.UNCLASSIFIED for c in old.statements[0].contexts) == 6
    assert sum(c.kind is ContextKind.QUALIFIER for c in new.statements[0].contexts) == 6

    path = tmp_path / "versions.sqlite"
    catalog = SQLiteCatalog(path)
    catalog.store_source(capture)
    ids = {}
    for label, enumeration, metadata in (("old", legacy, old_meta), ("new", current, new_meta)):
        enum_id, meta_id = uuid4(), uuid4()
        catalog.store_enumeration(enum_id, enumeration)
        catalog.store_metadata(meta_id, metadata)
        ids[label] = (enum_id, meta_id, metadata)
    reopened = SQLiteCatalog(path)
    for enum_id, meta_id, original in ids.values():
        assert reopened.replay_execution("enumeration", enum_id) == "VERIFIED"
        assert reopened.replay_execution("metadata", meta_id) == "VERIFIED"
        assert reopened.get_metadata_run(meta_id)[0] == original


def test_finance_profile_preserves_legacy_unsupported_result():
    capture = source(_dimension_report(_FINANCE_ROLES))
    old = enumerate_source(capture, config=_ARCHIVE_CONFIG).interpretation
    new = enumerate_source(capture, config=_CELL_ARCHIVE_CONFIG).interpretation
    assert old.status is Status.UNSUPPORTED and old.diagnostics[0].detail_code == "FINANCE_ROLE_SEQUENCE"
    assert new.status is Status.COMPLETE and new.family is Family.FINANCE
    assert old.interpretation_key != new.interpretation_key


def test_reviewed_role_does_not_bind_broken_qualifier_order():
    raw = _dimension_report(_FINANCE_ROLES).replace(b">TC</td>", b">Total</td>", 1)
    capture = source(raw)
    enum = enumerate_source(capture, config=_CELL_ARCHIVE_CONFIG).interpretation
    metadata = extract_metadata(capture, enum).interpretation
    statement = parse_statement(capture, enum, metadata, _LAYOUTS[_FINANCE_ROLES[0]])
    assert LayoutIssue.UNSUPPORTED_HEADER_GRID in statement.issues
    assert all(cell.context is None and cell.dimension_context is None
               for row in statement.rows for cell in row.values)
    assert _witness_counts(raw, enum, statement)["cells", "evidence_verified"] == 6


def test_split_income_and_oci_keep_distinct_physical_roles():
    raw = _paired_roles(_SPLIT_GENERAL_ROLES, Family.GENERAL)
    capture = source(raw)
    enum = enumerate_source(capture, config=_CELL_ARCHIVE_CONFIG).interpretation
    metadata = extract_metadata(capture, enum).interpretation
    profit, oci = metadata.statements[1:3]
    assert profit.role_raw == _SPLIT_GENERAL_ROLES[1] and oci.role_raw == _SPLIT_GENERAL_ROLES[2]
    assert profit.statement_span.end_byte_exclusive <= oci.header_span.start_byte
    assert profit.statement_key != oci.statement_key


def test_title_only_cells_preserve_empty_display_and_numeric_attribute():
    raw = balance_report(balance_row(_value('<div> <div title="0"></div> </div>'), _value("0")))
    capture = source(raw)
    enum = enumerate_source(capture).interpretation
    statement = parse_balance(raw)
    title_only, zero = statement.rows[0].values
    assert title_only.status is ValueStatus.UNSUPPORTED_VALUE and title_only.reported_amount is None
    assert title_only.evidence.raw_text == "  " and title_only.raw_titles == ("0",)
    span = title_only.evidence.span
    assert b'<div title="0"></div>' in raw[span.start_byte:span.end_byte_exclusive]
    assert zero.reported_amount == 0
    findings = _witness_counts(raw, enum, statement)
    assert findings["unsupported_layout", "title_without_display"] == 1
    assert findings["cells", "evidence_verified"] == 2
    assert findings["cells", "blank"] == 0
    assert findings["cells", "explicit_zero"] == 1
