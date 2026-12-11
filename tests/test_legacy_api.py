"""Characterize the 1.1.10 API, including known legacy defects."""
import inspect

import pandas as pd
import pytest

import kapfinance
from kapfinance import FinancialDataManager

ROLES = [
    ("balance_sheet", "balance_sheet_data", "Finansal Durum Tablosu (Bilanço)"),
    ("income_statement", "income_statement_data", "Kar veya Zarar Tablosu"),
    ("comprehensive_income_statement", "comprehensive_income_statement_data", "Diğer Kapsamlı Gelir Tablosu"),
    ("cash_flow", "cash_flow_data", "Nakit Akış Tablosu (Dolaylı Yöntem)"),
]


def test_public_exports_and_signatures(tmp_path):
    assert "FinancialDataManager" in kapfinance.__all__
    assert kapfinance.__version__ == "2.0.1"
    assert str(inspect.signature(FinancialDataManager)) == "(folder_path: str)"
    manager = FinancialDataManager(str(tmp_path))
    assert str(inspect.signature(manager.list_available_tickers)) == "() -> list"
    for role, cache, _ in ROLES:
        assert str(inspect.signature(getattr(manager, "get_" + role))) == "(ticker, start=None, end=None)"
        assert str(inspect.signature(getattr(manager, "load_" + cache))) == "(ticker)"
        assert getattr(manager, cache) == {}


@pytest.mark.parametrize("role,cache,heading", ROLES)
def test_legacy_roles_and_cache(tmp_path, monkeypatch, role, cache, heading):
    for name in ("A1CAP-ACP_2023_12.xls", "A1CAP-ACP_2023_03.xls"):
        (tmp_path / name).touch()
    calls = []

    def read_html(path, **kwargs):
        calls.append(path)
        return [pd.DataFrame([["Sunum Para Birimi 1.000 TL"]]),
                pd.DataFrame([[heading, None, None, None],
                              ["X", "Synthetic account", "X", "1.234"],
                              ["X", "Explicit zero", "X", "0"],
                              ["X", "Missing account", "X", None]])]

    monkeypatch.setattr(pd, "read_html", read_html)
    manager = FinancialDataManager(str(tmp_path))
    assert manager.list_available_tickers() == ["A1CAP-ACP"]
    getter = getattr(manager, "get_" + role)
    loader = getattr(manager, "load_" + cache)
    assert loader("a1cap-acp") is None
    assert len(calls) == 2
    assert "A1CAP-ACP" in getattr(manager, cache)
    result = getter("A1CAP-ACP")
    expected = pd.DataFrame({"Explicit zero": [0.0, 0.0],
                             "Synthetic account": [1234000.0, 1234000.0]},
                            index=pd.Index(["2023_03", "2023_12"], name="Period"))
    expected.columns.name = "Description"
    pd.testing.assert_frame_equal(result, expected)
    pd.testing.assert_frame_equal(getter("A1CAP-ACP", "2023_12", "2023_12"), expected.iloc[1:])
    assert getter("A1CAP-ACP", "2024_01") is None
    assert getter("a1cap-acp") is None  # Known case-sensitive cache lookup defect.
    assert getter("UNKNOWN") is None
    assert len(calls) == 2


def test_missing_and_empty_directory(tmp_path):
    for path in (tmp_path, tmp_path / "absent"):
        manager = FinancialDataManager(str(path))
        assert manager.list_available_tickers() == []
        for role, _, _ in ROLES:
            assert getattr(manager, "get_" + role)("UNKNOWN") is None


def test_synthetic_html_integration(tmp_path):
    # Original authored fixture, not a KAP report. Exercise actual lxml parsing.
    (tmp_path / "TEST_2024_01.xls").write_text(
        '<html><table><tr><td>Sunum Para Birimi 1.000 TL</td><td></td></tr></table>'
        '<table><tr><td>Finansal Durum Tablosu (Bilanço)</td><td></td><td></td><td>DEĞER</td></tr>'
        '<tr><td>X</td><td>Synthetic account</td><td>X</td><td>1234</td></tr>'
        '</table></html>', encoding="utf-8")
    result = FinancialDataManager(str(tmp_path)).get_balance_sheet("TEST")
    assert result.loc["2024_01", "Synthetic account"] == 1234000.0


def test_legacy_numeric_only_column_defect(tmp_path):
    """Characterize pandas float coercion + legacy dot removal, not correct finance."""
    (tmp_path / "TEST_2024_01.xls").write_text(
        '<html><table><tr><td>Sunum Para Birimi 1.000 TL</td></tr></table>'
        '<table><tr><td>Finansal Durum Tablosu (Bilanço)</td><td></td><td></td><td></td></tr>'
        '<tr><td>X</td><td>Synthetic account</td><td>X</td><td>1234</td></tr>'
        '</table></html>', encoding="utf-8")
    result = FinancialDataManager(str(tmp_path)).get_balance_sheet("TEST")
    assert result.loc["2024_01", "Synthetic account"] == 12340000.0
