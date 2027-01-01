"""Synthetic checks for report discovery and source-bound, grouped statement reads."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import _local_archive as archive, _statement_session as session
from kapfinance._catalog_interpretations import SQLiteCatalog
from test_company import admit, balance
from test_historical_layouts import _historical
from test_kap_acquisition import _export, kap


METHODS = ("balance_sheet", "income_statement", "cash_flow", "equity_statement")


def _complete() -> bytes:
    """Give all four synthetic historical tables the same consolidation scope."""
    return _historical().replace(b"Unconsolidated", b"Consolidated")


def _revised(raw: bytes) -> bytes:
    return raw.replace(b"06.02.2026", b"10.02.2026").replace(b"1.234,5600", b"99")


def test_report_metadata_and_nominal_coverage(tmp_path: Path) -> None:
    raw = _complete()
    path = tmp_path / "TEST_0042_2025_4.xls"
    path.write_bytes(raw)
    company = kf.Company("test", data_path=tmp_path)
    with patch.object(session, "parse_statement", side_effect=AssertionError), \
            patch.object(session, "parse_equity_statement", side_effect=AssertionError):
        reports = company.reports(start="2025-09-30", end="2025-10-01")
    assert reports.attrs["period_coverage"] == kf.PeriodCoverage(
        ("2025-Q3", "2025-Q4"), ("2025-Q4",), ("2025-Q3",), ())
    assert len(reports) == 1
    row = reports.iloc[0]
    assert (row.ticker, row.period, row.scope) == ("TEST", "2025-Q4", "consolidated")
    assert row.candidate_disclosure_id == "0042" and row.kap_disclosure_id is None
    assert row.publication_date == date(2026, 2, 6)
    assert row.publication_raw == "06.02.2026 10:20:30"
    assert row.currency == "TRY" and row.scale is None
    assert row.status == "metadata_extracted"
    assert row.statement_roles == tuple(f"general_role_{code}" for code in ("210000", "310003", "520000", "610000"))
    assert row.source == row.source_location.original_locator == str(path)
    assert row.document_sha256 == sha256(raw).hexdigest()
    assert row.report_id == f"sha256:{row.document_sha256}:report:0"
    assert path.read_bytes() == raw
    with pytest.raises(kf.CoverageError):
        company.reports(period="2025-Q3")
    with pytest.raises(kf.DataUnavailableError):
        company.reports(report_id="missing")


def test_grouped_local_read_reuses_exact_capture_only_within_call(tmp_path: Path) -> None:
    path = tmp_path / "TEST_42_2025_4.xls"
    raw = _complete()
    path.write_bytes(raw)
    company = kf.Company("TEST", data_path=tmp_path)
    with patch.object(archive, "_index", wraps=archive._index) as index, \
            patch.object(archive, "ingest_file", wraps=archive.ingest_file) as ingest, \
            patch.object(session, "_VerifiedStatementSource", wraps=session._VerifiedStatementSource) as verify, \
            patch.object(session, "parse_statement", wraps=session.parse_statement) as general, \
            patch.object(session, "parse_equity_statement", wraps=session.parse_equity_statement) as equity:
        frames = company.statements(period="2025-Q4", comparative=True, standardized=True)
    assert index.call_count == ingest.call_count == verify.call_count == 1
    assert general.call_count == 3 and equity.call_count == 1
    assert tuple(frames) == METHODS
    for column in ("report_id", "capture_id", "metadata_execution_id", "metadata_fingerprint"):
        assert len({value for frame in frames.values() for value in frame[column]}) == 1
    for frame in frames.values():
        assert set(frame.document_sha256) == {sha256(raw).hexdigest()}
        assert "account_id" in frame
        assert frame.attrs["period_coverage"].available == ("2025-Q4",)
    assert frames["balance_sheet"].amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    path.write_bytes(_revised(raw))
    assert company.statements()["balance_sheet"].amount.iloc[0] == Decimal(99)
    with pytest.raises(kf.DataUnavailableError):
        company.statements(report_id=frames["balance_sheet"].report_id.iloc[0])


@pytest.mark.parametrize("presentation", ["full", "simple", "wide"])
def test_catalog_group_matches_individual_frames(tmp_path: Path, presentation: str) -> None:
    path = tmp_path / "catalog.sqlite"
    raw = _complete().replace(b"role_210000", b"role_210015").replace(b"role_520000", b"role_520003")
    identity, capture, execution = admit(SQLiteCatalog(path), raw)
    before = path.read_bytes()
    company = kf.Company("TEST", catalog=path)
    row = company.reports().iloc[0]
    assert (row.report_id, row.capture_id, row.metadata_execution_id) == (
        identity, str(capture.capture.capture_id), execution)
    filters = dict(report_id=identity, comparative=True, standardized=True, presentation=presentation)
    frames = company.statements(**filters)
    for name in METHODS:
        expected = getattr(company, name)(**filters)
        pd.testing.assert_frame_equal(frames[name], expected)
        assert frames[name].attrs == expected.attrs
    assert path.read_bytes() == before


def test_shared_version_selection_and_cutoff(tmp_path: Path) -> None:
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(_complete())
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(_revised(_complete()))
    company = kf.Company("TEST", data_path=tmp_path)
    first, latest = company.reports().report_id
    assert first != latest
    for filters, expected in [
        (dict(filing="first"), [first]), (dict(filing="latest"), [latest]),
        (dict(as_of="2026-02-06"), [first]), (dict(report_id=first), [first]),
        (dict(filing="all"), [first, latest]),
    ]:
        assert company.reports(**filters).report_id.tolist() == expected
        frames = company.statements(**filters)
        for frame in frames.values():
            assert frame.report_id.unique().tolist() == expected
    assert company.statements()["balance_sheet"].amount.iloc[0] == Decimal(99)
    with pytest.raises(kf.DataUnavailableError):
        company.reports(report_id=latest, as_of="2026-02-06")


@pytest.mark.parametrize("publication", ["unknown", "06.02.2026 22:00:00"])
def test_listing_keeps_unordered_versions_visible(tmp_path: Path, publication: str) -> None:
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(balance())
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(balance(publication=publication))
    company = kf.Company("TEST", data_path=tmp_path)
    assert len(company.reports()) == 2
    assert len(company.reports(as_of="2026-02-06")) == (1 if publication == "unknown" else 2)
    for query in (company.reports, company.statements, company.balance_sheet):
        with pytest.raises(kf.AmbiguousDataError):
            query(filing="latest")


def test_listing_exposes_both_scopes_but_bundle_requires_one(tmp_path: Path) -> None:
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(_complete())
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(_complete().replace(b"Consolidated", b"Unconsolidated"))
    company = kf.Company("TEST", data_path=tmp_path)
    assert set(company.reports(filing="latest").scope) == {"consolidated", "unconsolidated"}
    with pytest.raises(kf.AmbiguousDataError, match="scope"):
        company.statements()
    identity = company.reports(scope="consolidated").iloc[0].report_id
    for frame in company.statements(scope="consolidated").values():
        assert set(frame.report_id) == {identity}


def test_no_silent_splicing_when_a_revision_changes_one_scope(tmp_path: Path) -> None:
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(_complete())
    (tmp_path / "TEST_43_2025_4.xls").write_bytes(_revised(_historical()))
    company = kf.Company("TEST", data_path=tmp_path, scope="consolidated")
    assert company.balance_sheet().report_id.iloc[0] != company.equity_statement().report_id.iloc[0]
    with pytest.raises(kf.AmbiguousDataError, match="different reports"):
        company.statements()


def test_automatic_listing_and_offline_bundle(tmp_path: Path, kap) -> None:
    responses, calls, _ = kap
    response = responses[_export("42")]
    responses[_export("42")] = replace(response, body=response.body.replace(b"Unconsolidated", b"Consolidated"))
    path = tmp_path / "cache.sqlite"
    company = kf.Company("TEST", cache_path=path)
    with pytest.raises(kf.DataUnavailableError):
        company.reports(filing="all")
    with pytest.raises(kf.DataUnavailableError):
        company.statements(as_of="2026-02-06")
    assert not calls
    listing = company.reports()
    assert listing.attrs["kap_coverage"] == "latest_public_listing"
    assert listing.iloc[0].kap_disclosure_id == "42"
    assert calls.count(_export("42")) == 1
    calls.clear()
    offline = kf.Company("TEST", cache_path=path, offline=True)
    frames = offline.statements()
    for frame in frames.values():
        assert frame.attrs["kap_coverage"] == "offline_snapshot"
        assert set(frame.report_id) == set(listing.report_id)
    pinned = offline.reports(report_id=listing.iloc[0].report_id, as_of="2026-02-06")
    assert pinned.attrs["kap_coverage"] == "cached_report"
    assert not calls


@pytest.mark.parametrize("method,filters", [
    ("reports", {"start": "2026-01-01", "end": "2025-12-31"}),
    ("reports", {"period": "2025-Q5"}), ("reports", {"scope": "any"}),
    ("reports", {"filing": "last"}), ("reports", {"report_id": ""}),
    ("statements", {"filing": None}), ("statements", {"as_of": "unknown"}),
    ("statements", {"comparative": 1}), ("statements", {"standardized": None}),
    ("statements", {"presentation": "unknown"}),
])
def test_filters_validated_before_source_access(tmp_path: Path, method: str, filters: dict) -> None:
    company = kf.Company("TEST", data_path=tmp_path)
    with patch.object(archive, "_index", side_effect=AssertionError), pytest.raises(ValueError):
        getattr(company, method)(**filters)
