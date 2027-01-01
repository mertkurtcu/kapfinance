"""Synthetic end-to-end checks for the fourth local archive adapter."""

from collections import Counter
from dataclasses import replace
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest

import kapfinance as kf
from kapfinance._archive_evidence import statement_rows, verify_cells
from kapfinance._archive_validation import _run
from kapfinance._balance_sheet import parse_balance_sheet
from kapfinance._cash_flow_statement import parse_cash_flow_statement
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance._equity_statement import parse_equity_statement
from kapfinance.enumeration import (
    Family, Status, _ARCHIVE_CONFIG, _CELL_ARCHIVE_CONFIG, _HISTORICAL_CONFIG, _REMEDIATION_CONFIG,
    _enumerate_archive, enumerate_source,
)
from kapfinance.metadata import extract_metadata
from test_archive_targeted_remediation import _role_source
from test_archive_validation import _manifest_line
from test_company import balance, cash_report, cash_row, equity_report, income_report, income_row, _cumulative
from test_report_enumeration import source


NOTE = b'<h1 style="font-size: medium">General Information About Financial Statements</h1><p>Interim report</p>'
NAME = "TEST_42_2025_4.xls"


def _historical(*, note: bool = False) -> bytes:
    """Combine synthetic tables with original-style role, row and column tokens."""
    parts = [
        (b"210015", balance()),
        (b"310003", income_report(income_row(3, "Revenue", ("5", "4")), headers=_cumulative())),
        (b"520003", cash_report(cash_row(2, "Operating cash", "-1.234,500", ""))),
        (b"610000", equity_report(Family.GENERAL)),
    ]
    header = b'<table class="financial-header-table">'
    raw = parts[0][1].split(header)[0] + (NOTE if note else b"")
    for role, document in parts:
        position = document.index(b"tbl_general_role_" + role)
        start = document.rindex(header, 0, position)
        end = document.find(header, position)
        raw += document[start:end if end >= 0 else document.index(b"</body>")]
    return (raw + b"</body></html>").replace(b"role_210015", b"role_210000").replace(
        b"role_520003", b"role_520000")


@pytest.mark.parametrize("prefix,sequence,family", [
    ("general", "210000 310003 520000 610000", Family.GENERAL),
    ("general", "210000 310000 420000 520000 610000", Family.GENERAL),
    ("holding", "210000 310004 420000 520000 610000", Family.HOLDING),
    ("holding", "210000 310004 410000 520000 610000", Family.HOLDING),
])
def test_only_new_profile_accepts_complete_historical_sequences(prefix, sequence, family):
    roles = tuple(f"{prefix}_role_{code}" for code in sequence.split())
    raw = _role_source(roles)
    capture = source(raw, NAME)
    for config in (_ARCHIVE_CONFIG, _CELL_ARCHIVE_CONFIG, _REMEDIATION_CONFIG):
        old = enumerate_source(capture, config=config).interpretation
        assert old.status is Status.AMBIGUOUS and not old.proposed_report_refs
    current = _enumerate_archive(capture).interpretation
    assert current.config == _HISTORICAL_CONFIG and current.family is family
    assert current.proposed_report_refs[0].document_sha256 == capture.document.sha256
    assert tuple(statement_rows(raw, current)) == roles
    metadata = extract_metadata(capture, current).interpretation
    assert tuple(item.role_raw for item in metadata.statements) == roles


@pytest.mark.parametrize("old,new", [
    (b"role_210000", b"role_210015"), (b"role_520000", b"role_520003"),
    (b"role_520000", b"role_520001"), (b"general_role_520000", b"holding_role_520000"),
    (b"role_310003", b"role_310000"), (b"role_610000", b"role_520000"),
])
def test_partial_and_mixed_historical_sequences_are_rejected(old: bytes, new: bytes) -> None:
    result = _enumerate_archive(source(_historical().replace(old, new))).interpretation
    assert result.status is Status.AMBIGUOUS
    assert not result.proposed_report_refs


@pytest.mark.parametrize("replacement", [
    NOTE.replace(b"General Information About Financial Statements", b"Financial Report"),
    NOTE.replace(b"Interim report", b"Year:2024"), NOTE + NOTE, b"<p>Unassigned</p>",
    NOTE.replace(b"<p>", b'<p class="unexpected">'), NOTE.replace(b"Interim report", b"<script></script>"),
])
def test_optional_information_block_cannot_hide_other_content(replacement: bytes) -> None:
    raw = _historical(note=True).replace(NOTE, replacement)
    result = _enumerate_archive(source(raw)).interpretation
    assert result.status is not Status.COMPLETE and not result.proposed_report_refs


def test_historical_directory_and_catalog_keep_physical_evidence(tmp_path: Path) -> None:
    raw = _historical(note=True)
    (tmp_path / NAME).write_bytes(raw)
    path = tmp_path / "test.sqlite"
    catalog = SQLiteCatalog(path)
    summary = _run(BytesIO(_manifest_line(NAME, raw)), tmp_path, catalog, 1, "synthetic").result()
    assert summary["reports"]["metadata_extracted"] == 1
    assert not summary["findings"].get("parser_defect")
    assert summary["coverage"]["cells"]["binding_verified"] == summary["coverage"]["cells"]["source"]
    for company in (kf.Company("TEST", data_path=tmp_path), kf.Company("TEST", catalog=path)):
        frame = company.balance_sheet(period="2025-Q4", standardized=True)
        assert set(frame.statement_role) == {"general_role_210000"}
        assert frame.amount.tolist() == [Decimal("1234.5600"), Decimal(0), None]
        assert set(frame.mapping_status) == {"unmapped"}
        assert set(frame.period_end) == {date(2025, 12, 31)}
        assert set(frame.scale) == {1000}
        assert set(frame.currency) == {"TRY"}
        span = frame.iloc[0].value_span
        assert b"1.234,5600" in raw[span.start_byte:span.end_byte_exclusive]
        cash = company.cash_flow(comparative=True)
        assert set(cash.statement_role) == {"general_role_520000"}
        assert cash.amount.iloc[0].as_tuple() == Decimal("-1234.500").as_tuple()
        assert cash.amount.iloc[1] is None
        assert cash.period_relation.tolist() == ["CURRENT", "PREVIOUS"]
        assert cash.period_start.iloc[0] == date(2025, 1, 1)
        assert cash.report_id.iloc[0] == frame.report_id.iloc[0]
        assert company.income_statement().amount.iloc[0] == Decimal(5)
        assert company.equity_statement().column_dimension.iloc[0].source_index == "4"


def test_previous_decisions_and_new_executions_replay_together(tmp_path: Path) -> None:
    capture = source(_historical(), NAME)
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    catalog.store_source(capture)
    old = enumerate_source(capture, config=_REMEDIATION_CONFIG)
    current = _enumerate_archive(capture)
    assert old.interpretation.interpretation_key != current.interpretation.interpretation_key
    first, second, execution = uuid4(), uuid4(), uuid4()
    catalog.store_enumeration(first, old)
    catalog.store_enumeration(second, current)
    run = extract_metadata(capture, current.interpretation)
    catalog.store_metadata(execution, run)
    reopened = SQLiteCatalog(path)
    assert reopened.get_enumeration_run(first) == old
    for key in (first, second):
        assert reopened.replay_execution("enumeration", key) == "VERIFIED"
    assert reopened.replay_execution("metadata", execution) == "VERIFIED"
    for parser in (parse_balance_sheet, parse_cash_flow_statement):
        assert not parser(capture, current.interpretation, run.interpretation).issues
    modern = source(balance(), NAME)
    assert _enumerate_archive(modern) == enumerate_source(modern, config=_REMEDIATION_CONFIG)


def _physical_equity() -> bytes:
    """Generate the five-level unnumbered header and two complete row blocks."""
    raw = _historical()
    start = raw.index(b"<tr", raw.index(b"tbl_general_role_610000"))
    end = raw.index(b"</tbody>", start)
    grid = [
        "47 S", "45 S 0", "0 0 0 0 0 0 0 0 0 0 0 11 S 14 S 0 0 0 0 2 S",
        "0 4 S 0 0 0 0 0 0 3 S 3 S 0 0 0 0 0 0 0", "0 0 0 0 0 0 0 0 0 0",
    ]
    rows = ['<tr><td rowspan="6" colspan="3"></td></tr>']
    for level, pattern in enumerate(grid):
        cells = []
        for index, width in enumerate(pattern.split()):
            height = f'rowspan="{5 - level}"'
            if width == "S":
                cells.append('<td class="taxonomy-dimensional-header-abstract-cell '
                             f'taxonomy-dimensional-header-last-cell" {height}></td>')
            else:
                span = height if width == "0" else ""
                cells.append(f'<td class="taxonomy-dimensional-header-cell" colspan="{width}" {span}>'
                             f'Header {level}.{index}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    for relation, year in (("Previous", 2024), ("Current", 2025)):
        rows.append(f'<tr><td></td><td class="taxonomy-context-cell" rowspan="2">'
                    f'{relation} Period 01.01.{year} - 31.12.{year}</td></tr>')
        values = "".join(f'<td class="taxonomy-context-value">{i}</td>' for i in range(48))
        rows.append(f'<tr class="general_role_610000-row-{len(rows)}">'
                    '<td class="taxonomy-field-title">Equity at end of period</td>'
                    f'<td class="taxonomy-footnote-cell"></td>{values}</tr>')
    return raw[:start] + "".join(rows).encode() + raw[end:]


def test_physical_equity_paths_have_independent_witnesses() -> None:
    raw = _physical_equity()
    capture = source(raw, NAME)
    enum = _enumerate_archive(capture).interpretation
    metadata = extract_metadata(capture, enum).interpretation
    result = parse_equity_statement(capture, enum, metadata)
    assert not result.issues and all(row.issue is None for row in result.rows)
    assert [col.source_index for col in result.columns] == [f"physical:{i}" for i in range(4, 52)]
    assert result.columns[-1].is_subtotal
    assert [h.evidence.raw_text for h in result.columns[-1].path] == ["Header 0.0", ""]
    prior, current = result.rows
    assert prior.values[-1].context.end == date(2024, 12, 31)
    assert current.values[-1].context.end == date(2025, 12, 31)
    assert current.values[-1].reported_amount == Decimal(47)
    table = statement_rows(raw, enum)["general_role_610000"]
    assert Counter(verify_cells(raw, result, table))["cells", "binding_verified"] == 96
    wrong_path = replace(result.columns[0], path=result.columns[1].path)
    wrong = replace(current.values[0], column_dimension=wrong_path)
    damaged = replace(result, rows=(prior, replace(current, values=(wrong, *current.values[1:]))))
    assert Counter(verify_cells(raw, damaged, table))["parser_defect", "context_or_dimension_binding"] == 1


@pytest.mark.parametrize("old,new", [
    (b'colspan="47"', b'colspan="46"'), (b'rowspan="5"', b'rowspan="4"'),
    (b'colspan="45"', b'parent="1" colspan="45"'),
    (b'taxonomy-context-value">47', b'taxonomy-context-value col-order-class-51">47'),
    (b'<td class="taxonomy-context-value">47</td>', b''),
])
def test_damaged_historical_grid_never_returns_partial_equity(tmp_path: Path, old: bytes, new: bytes) -> None:
    raw = _physical_equity()
    assert old in raw
    (tmp_path / NAME).write_bytes(raw.replace(old, new, 1))
    with pytest.raises(kf.UnsupportedStatementError):
        kf.Company("TEST", data_path=tmp_path).equity_statement()
