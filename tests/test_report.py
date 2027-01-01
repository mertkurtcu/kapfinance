"""Public Report contracts over synthetic files and pinned Company queries."""

from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import _local_archive, _statement_session
from kapfinance.enumeration import ParserProfile
from kapfinance.models import ReportMetadata
from kapfinance.report import Report
from test_banking_income_and_off_balance_sheet import _duration_report
from test_company import balance, bank_report, bank_row, income_row
from test_income_selection import _combined, _headers, _with_income
from test_kap_acquisition import _source
from test_statement_session import _complete, _revised


NAME = "TEST_0042_2025_4.xls"
OCI = "comprehensive_income_statement"
TABLES = ("balance_sheet", "income_statement", "cash_flow", "equity_statement", OCI)
TRANSIENT = ("capture_id", "metadata_execution_id")


@pytest.fixture(scope="module")
def report(tmp_path_factory: pytest.TempPathFactory) -> Report:
    """Use one bound historical capture across independent reads."""
    path = tmp_path_factory.mktemp("report") / NAME
    path.write_bytes(_with_income(_combined()))
    return kf.Report.from_file(path)


def test_open_verifies_metadata_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ignore sibling files, cache defaults and SQLite while opening a single path."""
    assert "Report" in kf.__all__ and kf.Report is Report
    path = tmp_path / NAME
    raw = _complete()
    path.write_bytes(raw)
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(b"unrelated")
    monkeypatch.setenv("KAPFINANCE_CATALOG", str(tmp_path / "missing.sqlite"))
    with patch.object(_local_archive, "_index", side_effect=AssertionError), \
            patch("sqlite3.connect", side_effect=AssertionError), \
            patch.object(_statement_session, "parse_statement", side_effect=AssertionError), \
            patch.object(_statement_session, "parse_equity_statement", side_effect=AssertionError):
        item = kf.Report.from_file(str(path))
        assert isinstance(item.metadata, ReportMetadata)
        assert item.period == "2025-Q4" and item.scope == "consolidated"
        assert item.publication_date == date(2026, 2, 6)
        assert item.parser_profile == ParserProfile.current()
        assert item.ticker == "TEST" and item.candidate_disclosure_id == "0042"
        assert item.kap_disclosure_id is None
        assert item.document_sha256 == sha256(raw).hexdigest()
        assert item.report_id == item.metadata.report_ref.report_id == f"sha256:{item.document_sha256}:report:0"
        assert item.source == item.source_location.original_locator == str(path)
        assert item.issues == item.metadata.issues
        assert item.statement_roles == tuple(f"general_role_{n}" for n in (210000, 310003, 520000, 610000))
        assert item.report_id in repr(item) and str(path) not in repr(item)
    assert path.read_bytes() == raw
    row = kf.Company("TEST", data_path=tmp_path, disclosure="0042").reports().iloc[0]
    for name in ("period", "ticker", "candidate_disclosure_id", "kap_disclosure_id", "publication_date",
                 "scope", "currency", "scale", "publication_raw", "source", "source_location",
                 "report_id", "document_sha256", "statement_roles",
                 "issues", "metadata_fingerprint"):
        assert getattr(item, name) == row[name]


def test_file_lifetime_and_identity(tmp_path: Path) -> None:
    """A same-size replacement with the original timestamp cannot change an open report."""
    path = tmp_path / NAME
    raw = balance(cash="11")
    path.write_bytes(raw)
    info = path.stat()
    first = Report.from_file(path)
    again = Report.from_file(path)
    assert first.report_id == again.report_id and first.metadata_fingerprint == again.metadata_fingerprint
    assert all(getattr(first, name) != getattr(again, name) for name in TRANSIENT)
    path.write_bytes(balance(cash="22"))
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    replacement = Report.from_file(path)
    assert replacement.report_id != first.report_id
    path.unlink()
    with patch.object(_local_archive, "ingest_file", side_effect=AssertionError):
        frame = first.balance_sheet()
        assert frame.amount.iloc[0] == Decimal(11)
        assert replacement.balance_sheet().amount.iloc[0] == Decimal(22)
        span = frame.value_span.iloc[0]
        assert b"11" in raw[span.start_byte:span.end_byte_exclusive]
        for name in (*TRANSIENT, "metadata_fingerprint", "report_id", "document_sha256"):
            assert set(frame[name]) == {getattr(first, name)}
        frame.loc[0, "amount"] = Decimal(0)
        frame.attrs.clear()
        assert first.balance_sheet().amount.iloc[0] == Decimal(11)


def test_no_rebinding(report: Report) -> None:
    """Keep metadata and identity immutable and construction source-backed."""
    with pytest.raises(TypeError):
        Report()
    with pytest.raises(FrozenInstanceError):
        report.report_id = "other"
    with pytest.raises(FrozenInstanceError):
        report.metadata.nominal_fiscal_year = 2001
    with pytest.raises(FrozenInstanceError):
        report.source_location.original_name = "unrelated.xls"


@pytest.mark.parametrize("name", ["test-a_0007_2025_4.xls", "TEST-A_0007_2025_4.XLS"])
def test_compound_group_and_original_name(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(balance(publication="unknown"))
    item = Report.from_file(path)
    assert item.source_location.original_name == name
    assert item.ticker == "TEST-A" and item.candidate_disclosure_id == "0007"
    assert item.kap_disclosure_id is None and item.publication_date is None
    assert set(item.balance_sheet().ticker) == {"TEST-A"}


@pytest.mark.parametrize("raw", [balance(), _source()])
def test_unnamed_group_stays_unknown(tmp_path: Path, raw: bytes) -> None:
    """Local copies of web exports carry no verified disclosure or ticker evidence."""
    path = tmp_path / "Bildirimler.xls"
    path.write_bytes(raw)
    item = Report.from_file(path)
    assert item.ticker is item.candidate_disclosure_id is item.kap_disclosure_id is None
    assert item.period == "2025-Q4"
    frame = item.balance_sheet()
    assert frame.ticker.isna().all()
    assert set(frame.document_sha256) == {sha256(raw).hexdigest()}


@pytest.mark.parametrize("method", TABLES)
@pytest.mark.parametrize("presentation", ["full", "simple", "wide"])
def test_pinned_company_parity(report: Report, method: str, presentation: str) -> None:
    """Compare all five tables, ignoring only IDs issued for each independent read."""
    company = kf.Company("TEST", data_path=Path(report.source).parent)
    filters = dict(presentation=presentation, standardized=True, comparative=True)
    actual = getattr(report, method)(**filters)
    expected = getattr(company, method)(report_id=report.report_id, **filters)
    assert actual.attrs["period_coverage"] == expected.attrs["period_coverage"]
    if presentation == "full":
        for name in TRANSIENT:
            assert set(actual[name]) == {getattr(report, name)}
        actual = actual.drop(columns=list(TRANSIENT))
        expected = expected.drop(columns=list(TRANSIENT))
    elif presentation == "simple":
        for left, right in zip(actual.source, expected.source):
            assert left.capture_id == report.capture_id
            assert left == right._replace(capture_id=report.capture_id, metadata_execution_id=report.metadata_execution_id)
        actual = actual.drop(columns="source")
        expected = expected.drop(columns="source")
    else:
        left = actual.attrs["observations"]
        right = expected.attrs["observations"]
        assert set(left) == set(right)
        for key in left:
            fact, other = left[key], right[key]
            for name in TRANSIENT:
                assert fact.pop(name) == getattr(report, name)
                other.pop(name)
            assert fact == other
    pd.testing.assert_frame_equal(actual, expected, check_exact=True)


def test_grouped_read_shares_capture_and_combined_role(report: Report) -> None:
    """A single verified source supplies four physical tables and five logical views."""
    with patch.object(_statement_session, "parse_statement", wraps=_statement_session.parse_statement) as parse, \
            patch.object(_statement_session, "_VerifiedStatementSource",
                         wraps=_statement_session._VerifiedStatementSource) as verify:
        tables = report.statements(include_comprehensive_income=True, income_duration="three_month")
    assert parse.call_count == 3 and verify.call_count == 1
    assert tuple(tables) == TABLES and tuple(report.statements()) == TABLES[:-1]
    for frame in tables.values():
        for name in (*TRANSIENT, "metadata_fingerprint", "report_id"):
            assert set(frame[name]) == {getattr(report, name)}
    pd.testing.assert_frame_equal(tables[OCI], report.comprehensive_income_statement(duration="three_month"))
    assert tables[OCI].amount.iloc[0] is None
    assert tables[OCI].amount.iloc[1].as_tuple() == Decimal("-1234.5600").as_tuple()
    assert set(report.income_statement(duration="cumulative").period_start) == {date(2025, 1, 1)}
    comparative = report.comprehensive_income_statement(
        duration="three_month", comparative=True, start="2024-09-30", end="2024-09-30",
    )
    assert comparative.amount.tolist() == [Decimal(0), Decimal(5)]
    assert set(comparative.period_relation) == {"PREVIOUS"}


def test_missing_intervals_and_scope_stay_explicit(tmp_path: Path) -> None:
    path = tmp_path / NAME
    path.write_bytes(_complete())
    item = Report.from_file(path)
    with pytest.raises(kf.DataUnavailableError):
        item.income_statement(duration="three_month")
    with pytest.raises(kf.DataUnavailableError):
        item.comprehensive_income_statement()
    with pytest.raises(kf.DataUnavailableError):
        item.balance_sheet(scope="unconsolidated")
    assert item.balance_sheet(scope="consolidated").amount.tolist() == [Decimal("1234.5600"), Decimal(0), None]


def test_qualifiers_and_units(tmp_path: Path) -> None:
    path = tmp_path / NAME
    path.write_bytes(bank_report(bank_row("1", "", "2", "3", "4", "5")))
    frame = Report.from_file(path).balance_sheet(scope="unconsolidated")
    assert frame.qualifier.tolist() == ["TC", "FC", "Total"]
    assert frame.amount.tolist() == [Decimal(1), None, Decimal(2)]


def test_separate_comprehensive_income(tmp_path: Path) -> None:
    """A separate banking role retains its own periods and explicit zero."""
    path = tmp_path / NAME
    role = "banks_role_420005"
    path.write_bytes(_duration_report(
        income_row(2, "Profit", ("11", "9", "3", "4"), role=role),
        income_row(3, "OTHER COMPREHENSIVE INCOME", ("7", "", "0", "5"), role=role),
        headers=_headers(), role=role,
    ))
    item = Report.from_file(path)
    frame = item.comprehensive_income_statement(duration="three_month", scope="consolidated")
    assert set(frame.statement_role) == {role}
    assert frame.amount.tolist() == [Decimal(3), Decimal(0)]
    assert frame.section.isna().all()


def test_unknown_units_remain_missing(tmp_path: Path) -> None:
    path = tmp_path / NAME
    path.write_bytes(balance(currency="Other"))
    item = Report.from_file(path)
    frame = item.balance_sheet()
    assert item.currency is None and item.scale is None
    assert frame.currency.tolist() == frame.scale.tolist() == [None] * 3


@pytest.mark.parametrize("token, diagnostic", [(b"", "REPORT_FIELD"), (b"9", "report period")])
def test_unresolved_period_without_filename(tmp_path: Path, token: bytes, diagnostic: str) -> None:
    path = tmp_path / "unnamed.xls"
    path.write_bytes(balance().replace(b"Period:4", b"Period:" + token))
    with pytest.raises(kf.UnsupportedStatementError, match=diagnostic):
        Report.from_file(path)


@pytest.mark.parametrize("keyword", ["filing", "report_id", "period", "as_of"])
@pytest.mark.parametrize("method", ["statements", *TABLES])
def test_pinned_methods_reject_filing_selection(report: Report, method: str, keyword: str) -> None:
    with pytest.raises(TypeError):
        getattr(report, method)(**{keyword: "other"})


@pytest.mark.parametrize("filters", [
    {"comparative": 1}, {"standardized": None}, {"presentation": "pivot"}, {"scope": "any"},
    {"start": "2026-03-01", "end": "2026-02-01"}, {"include_comprehensive_income": 1},
    {"income_duration": "derived"},
])
def test_invalid_options_fail_before_replay(report: Report, filters: dict) -> None:
    with patch.object(_statement_session, "_VerifiedStatementSource", side_effect=AssertionError), \
            pytest.raises(ValueError):
        report.statements(**filters)


@pytest.mark.parametrize("invalid", [None, 123, "", " ", "bad\x00file", "https://example.invalid/a.xls", "//server/a.xls"])
def test_local_paths_only(invalid: object) -> None:
    with patch.object(_local_archive, "ingest_file", side_effect=AssertionError), pytest.raises(ValueError):
        Report.from_file(invalid)


@pytest.mark.parametrize("raw", [
    b"", b"invalid", balance().replace(b"Period:4", b"Period:3"),
    balance().replace(b"Period:4", b"Period:"), balance().replace(b"role_210015", b"role_999999"),
])
def test_no_filename_fallback(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / NAME
    path.write_bytes(raw)
    with pytest.raises(kf.UnsupportedStatementError, match=NAME):
        Report.from_file(path)
    assert path.read_bytes() == raw


def test_unavailable_or_changing_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / NAME
    for missing in (tmp_path, path):
        with pytest.raises(kf.DataUnavailableError):
            Report.from_file(missing)
    path.write_bytes(_complete())
    original = _local_archive.ingest_file

    def changed(path, **kwargs):
        source = original(path, **kwargs)
        path.write_bytes(_revised(_complete()))
        return source

    monkeypatch.setattr(_local_archive, "ingest_file", changed)
    with pytest.raises(kf.DataUnavailableError, match="changed during ingestion"):
        Report.from_file(path)
