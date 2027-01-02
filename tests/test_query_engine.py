"""Check shared queries with synthetic providers independent of Company discovery."""

from decimal import Decimal
from pathlib import Path
import pickle
import sqlite3
from typing import Iterator, Tuple
from unittest.mock import Mock, patch

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance import company
from kapfinance._catalog import CatalogError, CatalogIntegrityError
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance._company_catalog import catalog_filings
from kapfinance._filing_selection import FilingQuery
from kapfinance._local_archive import LocalFiling, local_filings
from kapfinance._query_engine import QueryEngine, SourceKind
from kapfinance.models import Scope
from test_company import admit, balance
from test_income_selection import _combined, _with_income
from test_statement_session import _complete, _revised


BALANCE = ("balance sheet",)
PERIOD = "2025-Q4"


def _records(directory: Path) -> Tuple[LocalFiling, ...]:
    """Read one immutable set of local inputs for a test provider."""
    return tuple(local_filings(directory, "TEST", disclosure=None, report_id=None, first=None, last=None))


def test_bound_inputs_need_no_company_or_live_files(tmp_path: Path) -> None:
    """A caller can supply a single capture even after the directory changes."""
    path = tmp_path / "TEST_42_2025_4.xls"
    raw = _with_income(_combined())
    path.write_bytes(raw)
    records = _records(tmp_path)
    path.write_bytes(_revised(raw))
    provider = Mock(return_value=records)
    engine = QueryEngine("TEST", provider, SourceKind.DIRECTORY)
    listing = engine.reports().iloc[0]
    kinds = ("balance sheet", "income statement", "comprehensive income statement")
    frames = engine.statements(kinds, report_id=listing.report_id, income_duration="three_month")
    assert provider.call_count == 2
    assert provider.call_args_list[0].args[0].listing
    assert provider.call_args_list[1].args[0].report_id == listing.report_id
    assert tuple(frames) == kinds
    for frame in frames.values():
        for name in ("report_id", "capture_id", "metadata_execution_id", "metadata_fingerprint"):
            assert set(frame[name]) == {listing[name]}
        assert "kap_coverage" not in frame.attrs
    assert frames["balance sheet"].amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    assert frames["comprehensive income statement"].amount.tolist() == [None, Decimal("-1234.5600")]
    assert kf.Company("TEST", data_path=tmp_path).balance_sheet().amount.iloc[0] == Decimal(99)


def test_each_query_uses_one_fresh_provider_result(tmp_path: Path) -> None:
    """Neither a one-shot iterable nor a previous selection can leak into the next call."""
    path = tmp_path / "TEST_42_2025_4.xls"
    raw = _complete()
    path.write_bytes(raw)
    original = _records(tmp_path)
    path.write_bytes(_revised(raw))
    updated = _records(tmp_path)
    provider = Mock(side_effect=[iter(original), iter(updated), iter(())])
    engine = QueryEngine("TEST", provider, SourceKind.DIRECTORY)
    kinds = ("balance sheet", "income statement", "cash flow", "equity statement")
    for expected in (Decimal("1234.5600"), Decimal(99)):
        frames = engine.statements(kinds, period=PERIOD)
        assert tuple(frames) == kinds
        assert frames["balance sheet"].amount.iloc[0] == expected
    with pytest.raises(kf.CoverageError) as error:
        engine.statements(kinds, period=PERIOD)
    assert error.value.coverage.missing == (PERIOD,)
    assert provider.call_count == 3


@pytest.mark.parametrize("presentation", ["full", "simple", "wide"])
@pytest.mark.parametrize("standardized", [False, True])
def test_catalog_provider_matches_pinned_public_query(
    tmp_path: Path, presentation: str, standardized: bool,
) -> None:
    """Independent providers preserve result types, evidence, cutoffs and default scope."""
    path = tmp_path / "history.sqlite"
    writer = SQLiteCatalog(path)
    identity, _, _ = admit(writer, balance())
    admit(writer, balance(cash="99", publication="10.02.2026 09:00:00"))
    admit(writer, balance(cash="77").replace(b"Consolidated", b"Unconsolidated"))
    before = path.read_bytes()
    engine = QueryEngine("TEST", lambda query: catalog_filings(path, "TEST"),
                         SourceKind.CATALOG, Scope.CONSOLIDATED)
    filters = dict(presentation=presentation, standardized=standardized, comparative=True)
    actual = engine.statements(BALANCE, as_of="2026-02-06", **filters)["balance sheet"]
    expected = kf.Company("TEST", catalog=path).balance_sheet(report_id=identity, **filters)
    pd.testing.assert_frame_equal(actual, expected)
    assert actual.attrs == expected.attrs
    assert engine.reports(scope="unconsolidated").scope.tolist() == ["unconsolidated"]
    assert path.read_bytes() == before


@pytest.mark.parametrize("filters", [
    {"start": "2026-02-30"}, {"period": "2025-Q0"}, {"scope": "invalid"},
    {"filing": None}, {"comparative": 0}, {"standardized": 1},
    {"presentation": "pivot"}, {"income_duration": "derived"},
])
def test_invalid_options_precede_discovery(filters: dict) -> None:
    """Reject malformed selections before invoking a provider with possible side effects."""
    provider = Mock(side_effect=AssertionError)
    engine = QueryEngine("TEST", provider, SourceKind.PUBLIC)
    with pytest.raises(ValueError):
        engine.statements(BALANCE, **filters)
    provider.assert_not_called()


@pytest.mark.parametrize("listing", [False, True])
@pytest.mark.parametrize("failure", [CatalogError, OSError, sqlite3.OperationalError])
def test_discovery_error_chain(tmp_path: Path, listing: bool, failure: type) -> None:
    """Reject partial results when the next provider fails during discovery."""
    cause = failure("source unavailable")
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(balance())

    def broken_provider(query: FilingQuery) -> Iterator[LocalFiling]:
        yield from _records(tmp_path)
        raise cause

    engine = QueryEngine("TEST", broken_provider, SourceKind.DIRECTORY)
    with pytest.raises(kf.DataUnavailableError) as error:
        if listing:
            engine.reports()
        else:
            engine.statements(BALANCE)
    assert error.value.__cause__ is cause


@pytest.mark.parametrize("listing", [False, True])
@pytest.mark.parametrize("failure, expected", [
    (CatalogIntegrityError, kf.DataUnavailableError),
    (CatalogError, kf.UnsupportedStatementError),
    (ValueError, kf.UnsupportedStatementError),
])
def test_replay_error_chain(tmp_path: Path, listing: bool, failure: type, expected: type) -> None:
    """Corruption and unsupported replay must stay distinguishable for callers."""
    path = tmp_path / "history.sqlite"
    admit(SQLiteCatalog(path), balance())
    record, = catalog_filings(path, "TEST")
    engine = QueryEngine("TEST", lambda query: [record], SourceKind.CATALOG)
    cause = failure("invalid source")
    with patch.object(type(record), "statement_inputs", side_effect=cause), pytest.raises(expected) as error:
        if listing:
            engine.reports()
        else:
            engine.statements(BALANCE)
    assert error.value.__cause__ is cause


def test_legacy_company_names_still_resolve(tmp_path: Path) -> None:
    """Check both public imports and the old pickle path for simple-frame locators."""
    for name in ("CompanyError", "AmbiguousDataError", "CoverageError", "DataUnavailableError",
                 "UnsupportedStatementError", "PeriodCoverage"):
        assert getattr(company, name) is getattr(kf, name)
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(balance())
    frame = kf.Company("TEST", data_path=tmp_path).balance_sheet(presentation="simple")
    locator = frame.source.iloc[0]
    assert isinstance(locator, company._ValueSource)
    # Protocol 0 encodes the original module and class names as newline-separated text.
    for value in (locator, frame.attrs["period_coverage"]):
        payload = pickle.dumps(value, protocol=0)
        legacy = payload.replace(type(value).__module__.encode() + b"\n", b"kapfinance.company\n")
        assert pickle.loads(legacy) == value
