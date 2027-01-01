"""Protect the public 2.1.0 contract while allowing optional API extensions."""

from decimal import Decimal
from inspect import Parameter, signature
from pathlib import Path

import pandas as pd
import pytest

import kapfinance as kf
from kapfinance._catalog_interpretations import SQLiteCatalog
from test_company import admit, balance


STATEMENTS = ("balance_sheet", "income_statement", "cash_flow", "equity_statement")
FULL = (
    "account amount period_start period_end period_kind period_relation duration_label "
    "currency scale qualifier column_dimension equity_row_kind section typed_parent_row_ordinal "
    "footnote value_status raw_amount raw_titles ticker report_id filing_year filing_quarter "
    "publication_date publication_raw scope statement_role statement_ordinal statement_span "
    "document_sha256 capture_id source_location metadata_execution_id metadata_fingerprint "
    "row_ordinal cell_ordinal row_span account_span value_span period_evidence_id dimension_evidence_id"
).split()
SIMPLE = (
    "account amount period_start period_end period_kind period_relation duration_label "
    "currency scale scope section qualifier column_dimension equity_row_kind value_status raw_amount report_id"
).split()
MAPPING = (
    "account_id account_label mapping_status mapping_reason candidate_account_ids "
    "mapping_rule_ids registry_version"
).split()


def test_public_exports_and_errors() -> None:
    """Existing imports and exception handlers must keep working."""
    exports = {
        "Company", "FinancialDataManager", "PeriodCoverage", "CompanyError",
        "DataUnavailableError", "CoverageError", "AmbiguousDataError", "UnsupportedStatementError",
    }
    assert exports <= set(kf.__all__)
    assert all(hasattr(kf, name) for name in exports)
    assert issubclass(kf.CompanyError, RuntimeError)
    assert issubclass(kf.CoverageError, kf.DataUnavailableError)
    for error in (kf.DataUnavailableError, kf.AmbiguousDataError, kf.UnsupportedStatementError):
        assert issubclass(error, kf.CompanyError)


def test_company_call_contract() -> None:
    """Keep positional ticker, keyword filters and their original defaults."""
    constructor = signature(kf.Company)
    constructor.bind("TEST")
    assert constructor.parameters["ticker"].kind is Parameter.POSITIONAL_OR_KEYWORD
    assert constructor.parameters["ticker"].default is Parameter.empty
    company = kf.Company(ticker="TEST", offline=True)
    filters = dict(start=None, end=None, period=None, scope=None, filing="latest",
                   report_id=None, as_of=None, comparative=False, standardized=False,
                   presentation="full")
    calls = [
        (constructor, dict(catalog=None, cache_path=None, offline=False, scope=None)),
        (signature(company.refresh), dict(period=None)),
        *((signature(getattr(company, method)), filters) for method in STATEMENTS),
    ]
    for call, defaults in calls:
        if call is not constructor:
            call.bind()
        for name, default in defaults.items():
            parameter = call.parameters[name]
            assert parameter.kind is Parameter.KEYWORD_ONLY
            assert type(parameter.default) is type(default)
            assert parameter.default == default


@pytest.mark.parametrize("presentation", ["full", "simple"])
@pytest.mark.parametrize("standardized", [False, True])
def test_statement_frame_contract(tmp_path: Path, presentation: str, standardized: bool) -> None:
    """Check ordered columns, dtypes, coverage and exact values on a synthetic filing."""
    path = tmp_path / "history.sqlite"
    report_id, capture, execution = admit(SQLiteCatalog(path), balance())
    company = kf.Company("TEST", catalog=path)
    frame = company.balance_sheet(period="2025-Q4", presentation=presentation, standardized=standardized)

    columns = FULL if presentation == "full" else SIMPLE
    if standardized:
        columns = columns + (MAPPING if presentation == "full" else MAPPING[:3])
    dtypes = dict.fromkeys(columns, "object")
    if presentation == "simple":
        columns = columns + ["source"]
        dtypes["source"] = "object"
        dtypes["scale"] = "Int64"
        for name in ("account", "period_kind", "period_relation", "value_status", "report_id"):
            dtypes[name] = "string"
    assert frame.columns.tolist() == columns
    assert frame.dtypes.astype(str).to_dict() == dtypes
    pd.testing.assert_index_equal(frame.index, pd.RangeIndex(3))
    assert frame.attrs["period_coverage"] == kf.PeriodCoverage(("2025-Q4",), ("2025-Q4",), (), ())
    assert frame.amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    assert frame.amount.iloc[1].is_zero()
    assert frame.amount.iloc[2] is None
    assert frame.value_status.tolist() == ["PRESENT", "PRESENT", "BLANK"]
    assert frame.report_id.tolist() == [report_id] * 3
    for row in frame.itertuples():
        source = row.source if presentation == "simple" else row
        assert source.document_sha256 == capture.document.sha256
        assert source.capture_id == str(capture.capture.capture_id)
        assert source.metadata_execution_id == execution
