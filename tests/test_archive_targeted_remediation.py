"""Regression checks for the exact role sequences and third comparative balance grids."""

from collections import Counter
from datetime import date
from io import BytesIO
from uuid import uuid4

import pytest

from kapfinance._archive_evidence import has_third_balance_header, statement_rows, verify_cells
from kapfinance._archive_validation import _LAYOUTS, _run
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance._general_statement import LayoutIssue, ValueStatus, parse_statement
from kapfinance.enumeration import (
    FAMILIES, Family, Status, _CELL_ARCHIVE_CONFIG, _FINANCE_ROLES, _REMEDIATION_CONFIG,
    _REMEDIATION_FAMILIES, assert_physical_mapping_compatible, enumerate_source,
)
from kapfinance.metadata import ContextKind, PeriodRelation, Qualifier, extract_metadata

from test_archive_enumeration import _paired_roles
from test_archive_validation import _manifest_line
from test_balance_sheet import _report as general_report, _row as general_row, _value
from test_banking_balance_sheet import _report as bank_report, _row as bank_row
from test_metadata_resolution import fixture, instant
from test_report_enumeration import source


def _role_source(roles):
    canonical = FAMILIES[Family.GENERAL]
    if len(roles) == len(canonical):
        raw = fixture()
        for old, new in zip(canonical, roles):
            raw = raw.replace(old.encode(), new.encode())
        return raw
    return _paired_roles(roles, Family.GENERAL)


@pytest.mark.parametrize("roles,family", tuple(_REMEDIATION_FAMILIES.items()))
def test_exact_reviewed_role_sequence_keeps_original_physical_anchors(roles, family):
    raw = _role_source(roles)
    capture = source(raw)
    before = enumerate_source(capture, config=_CELL_ARCHIVE_CONFIG).interpretation
    after = enumerate_source(capture, config=_REMEDIATION_CONFIG).interpretation
    assert before.status is Status.AMBIGUOUS and before.proposed_report_refs == ()
    assert after.status is Status.COMPLETE and after.family is family
    assert after.proposed_report_refs[0].document_sha256 == capture.document.sha256
    assert after.proposed_report_refs[0].source_report_ordinal == 0
    assert tuple(statement_rows(raw, after)) == roles
    metadata = extract_metadata(capture, after).interpretation
    assert tuple(p.role_raw for p in metadata.statements) == roles


@pytest.mark.parametrize("mutation", ["mixed_role", "reordered_roles", "incomplete_pair"])
def test_review_does_not_admit_unproven_holding_sequences(mutation):
    roles = next(roles for roles, f in _REMEDIATION_FAMILIES.items() if f is Family.HOLDING)
    if mutation == "mixed_role":
        raw = _role_source((*roles[:2], "general_role_420000", *roles[3:]))
    elif mutation == "reordered_roles":
        raw = _role_source((roles[0], roles[2], roles[1], *roles[3:]))
    else:
        raw = _role_source(roles).replace(b"financial-header-table", b"unknown-header", 1)
    interpretation = enumerate_source(source(raw), config=_REMEDIATION_CONFIG).interpretation
    assert interpretation.status is Status.AMBIGUOUS
    assert not interpretation.proposed_report_refs


def _ordinary(third="31.12.2023"):
    return general_report(general_row(_value("1"), _value('<div title="0"></div>'), _value("0")),
                          contexts=[instant(), instant("31.12.2024", previous=True), f"Pre-Previous Period {third}"])


def _dimensional(finance=False):
    raw = bank_report(bank_row("1", "2", "3", "", "0", "0", "3", "2", "5", markers=range(4, 13)))
    parent = b'Previous Period 31.12.2024</td>'
    extra = (b'<td colspan="3" class="context-header taxonomy-dimensional-header-cell">'
             b'Pre-Previous Period<br>31.12.2023</td>')
    raw = raw.replace(parent, parent + extra, 1)
    marker = b'<td class="context-header taxonomy-dimensional-header-cell">'
    children = b''.join(marker + item + b'</td>' for item in (b'TC', b'FC', b'Total'))
    raw = raw.replace(children + children, children * 3, 1)
    if finance:
        for default, variant in zip(FAMILIES[Family.BANKS], _FINANCE_ROLES):
            raw = raw.replace(default.encode(), variant.encode())
    return raw


@pytest.mark.parametrize("kind", ["general", "banking", "finance"])
def test_reviewed_third_instant_preserves_witnesses_and_values(kind):
    dimensional = kind != "general"
    raw = _dimensional(kind == "finance") if dimensional else _ordinary()
    capture = source(raw)
    enum = enumerate_source(capture, config=_REMEDIATION_CONFIG).interpretation
    meta = extract_metadata(capture, enum).interpretation
    role = meta.statements[0].role_raw
    tables = statement_rows(raw, enum)
    assert has_third_balance_header(raw, tables)
    result = parse_statement(capture, enum, meta, _LAYOUTS[role])
    row, = result.rows
    assert len(row.values) == (9 if dimensional else 3)
    assert all(cell.context is not None for cell in row.values)
    third = row.values[-1].context
    assert (third.relation, third.end) == (PeriodRelation.PRE_PREVIOUS, date(2023, 12, 31))
    if dimensional:
        assert [cell.dimension_context.qualifier for cell in row.values[-3:]] == [Qualifier.TC, Qualifier.FC, Qualifier.Total]
    else:
        assert row.values[1].status is ValueStatus.UNSUPPORTED_VALUE and row.values[1].reported_amount is None
        assert row.values[1].raw_titles == ("0",)
        assert row.values[-1].reported_amount == 0
    findings = Counter(verify_cells(raw, result, tables[role]))
    assert findings["cells", "binding_verified"] == len(row.values)
    assert not any(category == "parser_defect" for category, _ in findings)


@pytest.mark.parametrize("raw", [_ordinary("31.12.2024"), _ordinary("31.02.2023"),
                                 _dimensional().replace(b">TC</td>", b">FC</td>", 1)],
                         ids=["duplicate-date", "invalid-date", "duplicate-qualifier"])
def test_invalid_date_or_qualifier_geometry_keeps_values_unbound(raw):
    capture = source(raw)
    enum = enumerate_source(capture, config=_REMEDIATION_CONFIG).interpretation
    meta = extract_metadata(capture, enum).interpretation
    parse = parse_statement(capture, enum, meta, _LAYOUTS[meta.statements[0].role_raw])
    assert LayoutIssue.UNSUPPORTED_HEADER_GRID in parse.issues
    assert all(cell.context is None for row in parse.rows for cell in row.values)


def test_cli_promotes_opted_in_grid_and_keeps_historical_catalog_replay(tmp_path):
    raw = _ordinary()
    capture = source(raw)
    old_enum = enumerate_source(capture)
    old_meta = extract_metadata(capture, old_enum.interpretation)
    assert old_meta.interpretation.statements[0].contexts[-1].kind is ContextKind.UNCLASSIFIED
    path = tmp_path / "archive.sqlite"
    catalog = SQLiteCatalog(path)
    catalog.store_source(capture)
    old_enum_id, old_meta_id = uuid4(), uuid4()
    catalog.store_enumeration(old_enum_id, old_enum)
    catalog.store_metadata(old_meta_id, old_meta)
    member = tmp_path / "SYN_1_2025_4.xls"
    member.write_bytes(raw)
    summary = _run(BytesIO(_manifest_line(member.name, raw)), tmp_path, catalog, 1, "synthetic").result()
    assert summary["coverage"]["cells"]["binding_verified"] == 3
    reopened = SQLiteCatalog(path)
    assert reopened.replay_execution("enumeration", old_enum_id) == "VERIFIED"
    assert reopened.replay_execution("metadata", old_meta_id) == "VERIFIED"
    assert reopened.get_metadata_run(old_meta_id)[0] == old_meta
    new = enumerate_source(capture, config=_REMEDIATION_CONFIG).interpretation
    assert new.interpretation_key != old_enum.interpretation.interpretation_key
    assert_physical_mapping_compatible(old_enum.interpretation, new)
