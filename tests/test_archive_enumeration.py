"""Synthetic archive-profile regressions for source geometry and proof replay."""

from collections import Counter
from uuid import uuid4

import pytest

from kapfinance._archive_evidence import statement_rows, verify_cells
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance._equity_statement import parse_equity_statement
from kapfinance._general_statement import ValueStatus
from kapfinance.enumeration import (
    EvidenceKind, FAMILIES, Family, IssueCode, Status, _ARCHIVE_CONFIG, _ARCHIVE_FAMILIES,
    _FINANCE_ROLES, assert_physical_mapping_compatible, enumerate_source, verify_source_interpretation,
)
from kapfinance.metadata import extract_metadata

from test_equity_statement import _report as equity_report
from test_income_statement import _cumulative, _parse as parse_income, _report as income_report, _row as income_row
from test_metadata_resolution import fixture
from test_report_enumeration import source


def _paired_roles(sequence, family):
    raw = fixture(family)
    accepted = enumerate_source(source(raw)).interpretation
    old_roles = FAMILIES[family]
    headers = [w for w in accepted.evidence if w.kind is EvidenceKind.STATEMENT_HEADER]
    roles = [w for w in accepted.evidence if w.kind is EvidenceKind.STATEMENT_ROLE]
    positions = ((0, 1, 1, 2, 3) if family is Family.GENERAL else range(len(old_roles)))
    pairs = []
    for old, new in zip(positions, sequence):
        block = raw[headers[old].start_byte:roles[old].end_byte_exclusive]
        pairs.append(block.replace(old_roles[old].encode(), new.encode()))
    return raw[:headers[0].start_byte] + b"".join(pairs) + raw[roles[-1].end_byte_exclusive:]


@pytest.mark.parametrize("sequence,family", tuple(_ARCHIVE_FAMILIES.items()))
def test_reviewed_sequences_keep_raw_identity_and_are_replayable(tmp_path, sequence, family):
    raw = _paired_roles(sequence, family)
    capture = source(raw)
    former = enumerate_source(capture)
    assert former.interpretation.status is Status.AMBIGUOUS
    current = enumerate_source(capture, config=_ARCHIVE_CONFIG)
    result = current.interpretation
    assert result.status is Status.COMPLETE and result.family is family
    assert current.capture == former.capture
    assert result.interpretation_key != former.interpretation.interpretation_key
    assert result.proposed_report_refs[0].document_sha256 == capture.document.sha256
    assert result.proposed_report_refs[0].source_report_ordinal == 0
    assert tuple(statement_rows(raw, result)) == sequence

    catalog = SQLiteCatalog(tmp_path / "validation.sqlite")
    catalog.store_source(capture)
    original_id, recovered_id, metadata_id = uuid4(), uuid4(), uuid4()
    catalog.store_enumeration(original_id, former)
    catalog.store_enumeration(recovered_id, current)
    metadata = extract_metadata(capture, result)
    assert tuple(s.role_raw for s in metadata.interpretation.statements) == sequence
    catalog.store_metadata(metadata_id, metadata)
    assert catalog.replay_execution("enumeration", original_id) == "VERIFIED"
    assert catalog.replay_execution("enumeration", recovered_id) == "VERIFIED"
    assert catalog.replay_execution("metadata", metadata_id) == "VERIFIED"


def test_archive_profile_does_not_admit_reordered_or_mixed_roles():
    sequence = next(iter(_ARCHIVE_FAMILIES))
    for changed in (
        (sequence[1], sequence[0], *sequence[2:]),
        (sequence[0], sequence[1], "banks_role_420005", *sequence[3:]),
    ):
        result = enumerate_source(source(_paired_roles(changed, Family.GENERAL)),
                                  config=_ARCHIVE_CONFIG).interpretation
        assert result.status is Status.AMBIGUOUS
        assert result.diagnostics[0].code is IssueCode.ROLE_CONFLICT
        assert not result.proposed_report_refs


def test_complete_finance_profile_is_recognized_but_stays_unsupported():
    raw = _paired_roles(_FINANCE_ROLES, Family.BANKS)
    known = enumerate_source(source(raw), config=_ARCHIVE_CONFIG).interpretation
    assert known.status is Status.UNSUPPORTED
    assert known.diagnostics[0].detail_code == "FINANCE_ROLE_SEQUENCE"
    assert not known.proposed_report_refs
    broken = raw.replace(b'<table class="financial-header-table"', b'<table class="unknown-header"', 1)
    uncertain = enumerate_source(source(broken), config=_ARCHIVE_CONFIG).interpretation
    assert uncertain.status is Status.AMBIGUOUS
    assert uncertain.diagnostics[0].code is IssueCode.INCOMPLETE_STATEMENT_PAIR


def _continued_equity_header():
    raw = equity_report(Family.GENERAL)
    start = raw.index(b'<tr><td colspan="3" rowspan="3"></td></tr>')
    end = raw.index(b'<tr><td></td><td rowspan="6"', start)
    header = (raw[start:end].replace(b'rowspan="3"', b'rowspan="4"', 1)
              .replace(b'rowspan="2"', b'rowspan="3"')
              .replace(b'rowspan="1"', b'rowspan="2"'))
    return raw[:start] + header + b"<tr></tr>" + raw[end:]


def test_empty_equity_continuation_preserves_real_cell_and_row_ordinals():
    raw = _continued_equity_header()
    capture = source(raw)
    former = enumerate_source(capture).interpretation
    assert former.diagnostics[0].detail_code == "ROW_CELLS"
    verified = enumerate_source(capture, config=_ARCHIVE_CONFIG).interpretation
    assert verified.status is Status.COMPLETE
    assert verify_source_interpretation(capture, former).interpretation == former
    metadata = extract_metadata(capture, verified).interpretation
    statement = parse_equity_statement(capture, verified, metadata)
    assert statement.blocks[0].context.row_ordinal == 4
    assert statement.rows[0].row_ordinal == 6
    original = statement_rows(raw, verified)[statement.presentation.role_raw]
    findings = Counter(verify_cells(raw, statement, original))
    assert findings["cells", "binding_verified"] == 32
    assert not any(category == "parser_defect" for category, _ in findings)


@pytest.mark.parametrize("update", [
    lambda raw: raw.replace(b'column-id="source-4" parent="3" colspan="0" rowspan="2"',
                            b'column-id="source-4" parent="3" colspan="0" rowspan="1"', 1),
    lambda raw: raw.replace(b"<tr></tr>", b'<tr class="data-input-row"></tr>', 1),
    lambda raw: raw.replace(b"<tr></tr>", b"<tr></tr><tr></tr>", 1),
])
def test_unproven_empty_rows_keep_report_ambiguous(update):
    result = enumerate_source(source(update(_continued_equity_header())), config=_ARCHIVE_CONFIG).interpretation
    assert result.status is Status.AMBIGUOUS
    assert result.diagnostics[0].detail_code == "ROW_CELLS"
    assert not result.proposed_report_refs


def test_existing_physical_mapping_is_identical_under_archive_profile():
    capture = source(fixture())
    legacy = enumerate_source(capture).interpretation
    archive = enumerate_source(capture, config=_ARCHIVE_CONFIG, established=legacy).interpretation
    assert archive.evidence == legacy.evidence
    assert archive.proposed_report_refs == legacy.proposed_report_refs
    assert_physical_mapping_compatible(legacy, archive)


def test_display_title_conflict_retains_both_witnesses_and_no_amount():
    raw = income_report(income_row(2, "Synthetic amount", ['<span title="23">17</span>', "0"]),
                        headers=_cumulative())
    statement = parse_income(raw)
    conflict, zero = statement.rows[0].values
    assert conflict.status is ValueStatus.CONFLICTING_TITLE and conflict.reported_amount is None
    assert conflict.evidence.raw_text == "17" and conflict.raw_titles == ("23",)
    span = conflict.evidence.span
    assert b'<span title="23">17</span>' in raw[span.start_byte:span.end_byte_exclusive]
    assert zero.reported_amount == 0
