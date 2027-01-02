"""Protect the public 2.2.0 additions while allowing optional API extensions."""

from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from inspect import Parameter, signature
from pathlib import Path

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.metadata import MetadataConfig
from test_company import admit, balance
from test_income_selection import _combined, _with_income


TABLES = ("balance_sheet", "income_statement", "cash_flow", "equity_statement")
OCI = "comprehensive_income_statement"
PERIOD = "2025-Q4"
REPORT_COLUMNS = (
    "period ticker candidate_disclosure_id kap_disclosure_id publication_date publication_raw "
    "scope currency scale report_id source status issues statement_roles document_sha256 "
    "capture_id source_location metadata_execution_id metadata_fingerprint"
).split()


@pytest.mark.parametrize("method", ["Company", "reports", "statements", *TABLES, OCI])
def test_v220_call_signatures(method: str) -> None:
    """Check keyword-only defaults and allow new optional parameters."""
    if method == "Company":
        call = signature(kf.Company)
        call.bind("TEST", data_path="archive", disclosure="0042")
        expected = dict(data_path=None, disclosure=None)
    else:
        call = signature(getattr(kf.Company("TEST", offline=True), method))
        call.bind()
        expected = dict(start=None, end=None, period=None, scope=None, report_id=None, as_of=None)
        if method == "reports":
            expected.update(filing=None)
        else:
            expected.update(filing="latest", comparative=False, standardized=False, presentation="full")
        if method == "statements":
            expected.update(income_duration="all", include_comprehensive_income=False)
        if method in ("income_statement", OCI):
            expected.update(duration="all")
    for name, default in expected.items():
        parameter = call.parameters[name]
        assert parameter.kind is Parameter.KEYWORD_ONLY
        assert type(parameter.default) is type(default)
        assert parameter.default == default


@pytest.mark.parametrize("source", ["directory", "catalog"])
def test_report_listing_contract(tmp_path: Path, source: str) -> None:
    """Keep the metadata frame stable across local providers and repeated captures."""
    raw = balance()
    name = "TEST_0042_2025_4.xls"
    if source == "directory":
        (tmp_path / name).write_bytes(raw)
        company = kf.Company("test", data_path=tmp_path, disclosure="0042")
    else:
        path = tmp_path / "history.sqlite"
        writer = SQLiteCatalog(path)
        admit(writer, raw, name=name)
        admit(writer, raw, name=name)
        company = kf.Company("test", catalog=path)

    frame = company.reports(start="2025-09-30", end="2025-10-01")
    assert isinstance(frame, pd.DataFrame)
    assert frame.columns.tolist() == REPORT_COLUMNS
    assert all(dtype == object for dtype in frame.dtypes)
    pd.testing.assert_index_equal(frame.index, pd.RangeIndex(1))
    assert frame.attrs["period_coverage"] == kf.PeriodCoverage(
        ("2025-Q3", PERIOD), (PERIOD,), ("2025-Q3",), ()
    )
    row = frame.iloc[0]
    digest = sha256(raw).hexdigest()
    assert (row.ticker, row.period, row.status) == ("TEST", PERIOD, "metadata_extracted")
    assert row.candidate_disclosure_id == "0042" and row.kap_disclosure_id is None
    assert row.report_id == f"sha256:{digest}:report:0"
    assert row.document_sha256 == row.source_location.document_sha256 == digest
    assert row.source == row.source_location.original_locator
    assert isinstance(row.issues, tuple) and isinstance(row.statement_roles, tuple)

    fact = company.balance_sheet(report_id=row.report_id).iloc[0]
    assert fact.metadata_fingerprint == row.metadata_fingerprint
    for field in ("capture_id", "metadata_execution_id"):
        # Directory reads are separate captures. Catalog reads reuse a stored execution.
        assert (fact[field] == row[field]) == (source == "catalog")


@pytest.mark.parametrize("presentation", ["full", "simple", "wide"])
@pytest.mark.parametrize("standardized", [False, True])
def test_grouped_income_contract(tmp_path: Path, presentation: str, standardized: bool) -> None:
    """Trace exact amounts, including a blank, through the combined income role."""
    raw = _with_income(_combined())
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(raw)
    frames = kf.Company("TEST", data_path=tmp_path).statements(
        period=PERIOD, presentation=presentation, standardized=standardized,
        income_duration="three_month", include_comprehensive_income=True,
    )
    assert tuple(frames) == TABLES + (OCI,)
    for frame in frames.values():
        assert frame.attrs["period_coverage"] == kf.PeriodCoverage((PERIOD,), (PERIOD,), (), ())
    oci = frames[OCI]
    if presentation == "wide":
        assert oci.columns.names == [
            "period_end", "period_start", "period_kind", "period_relation", "duration_label"
        ]
        assert oci.columns.get_level_values("duration_label").tolist() == ["3 Months"]
        assert ("account_id" in oci.index.names) == standardized
        assert oci.shape == (2, 1)
        amounts = oci.iloc[:, 0].tolist()
        observations = oci.attrs["observations"]
        assert observations[oci.index[0], oci.columns[0]]["value_status"] == "BLANK"
        evidence = observations[oci.index[1], oci.columns[0]]
        digest, span = evidence["document_sha256"], evidence["value_span"]
    else:
        assert oci.duration_label.tolist() == ["3 Months", "3 Months"]
        assert ("account_id" in oci.columns) == standardized
        assert oci.value_status.tolist() == ["BLANK", "PRESENT"]
        amounts = oci.amount.tolist()
        locator = oci.source.iloc[1] if presentation == "simple" else oci.iloc[1]
        digest, span = locator.document_sha256, locator.value_span
    assert amounts[0] is None
    assert amounts[1].as_tuple() == Decimal("-1234.5600").as_tuple()
    assert digest == sha256(raw).hexdigest()
    assert b"-1.234,5600" in raw[span.start_byte:span.end_byte_exclusive]


@pytest.mark.parametrize("reverse", [False, True])
def test_selection_across_catalogs(tmp_path: Path, reverse: bool) -> None:
    """Apply cutoff and version policy to the union, regardless of catalog order."""
    paths = [tmp_path / "original.sqlite", tmp_path / "revision.sqlite"]
    first, _, _ = admit(SQLiteCatalog(paths[0]), balance())
    latest, _, _ = admit(SQLiteCatalog(paths[1]), balance(cash="99", publication="10.02.2026 09:00:00"))
    company = kf.Company("TEST", catalog=paths[::-1] if reverse else paths)
    assert company.reports().report_id.tolist() == [first, latest]
    assert company.balance_sheet().report_id.unique().tolist() == [latest]
    cutoff = company.balance_sheet(period=PERIOD, as_of="2026-02-06")
    assert cutoff.report_id.unique().tolist() == [first]
    assert cutoff.amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    with pytest.raises(kf.DataUnavailableError):
        company.reports(report_id=latest, as_of="2026-02-06")
    with pytest.raises(kf.AmbiguousDataError):
        company.balance_sheet(filing="all", presentation="wide")


@pytest.mark.parametrize("method", ["reports", "balance_sheet", "statements"])
def test_report_id_cannot_hide_competing_interpretations(tmp_path: Path, method: str) -> None:
    """A physical ID cannot choose between different interpretations in separate catalogs."""
    paths = [tmp_path / "one.sqlite", tmp_path / "two.sqlite"]
    raw = balance()
    identity, _, _ = admit(SQLiteCatalog(paths[0]), raw)
    config = MetadataConfig()
    alternative = replace(config, max_contexts=config.max_contexts - 1)
    other, _, _ = admit(SQLiteCatalog(paths[1]), raw, config=alternative)
    assert other == identity
    company = kf.Company("TEST", catalog=paths)
    with pytest.raises(kf.AmbiguousDataError):
        getattr(company, method)(report_id=identity)


@pytest.mark.parametrize("method", ["reports", "balance_sheet", "statements"])
def test_cutoff_failure_preserves_coverage(tmp_path: Path, method: str) -> None:
    """A later filing and its comparatives cannot satisfy an earlier cutoff."""
    (tmp_path / "TEST_42_2025_4.xls").write_bytes(balance())
    query = getattr(kf.Company("TEST", data_path=tmp_path), method)
    with pytest.raises(kf.CoverageError) as error:
        query(period=PERIOD, as_of="2026-02-05")
    assert error.value.coverage == kf.PeriodCoverage((PERIOD,), (), (PERIOD,), ())
