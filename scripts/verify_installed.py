"""Run the complete tests against an installed distribution outside the checkout."""
from importlib import metadata
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile


def verify_exports() -> None:
    """Check the release API against the distribution selected in isolated mode."""
    import kapfinance as kf
    from kapfinance import catalog, company, models, report

    checkout = Path(__file__).resolve().parents[1]
    dist = metadata.distribution("kapfinance")
    package = Path(dist.locate_file("kapfinance")).resolve()
    assert checkout not in package.parents
    for module in (kf, company, report, catalog, models):
        assert Path(module.__file__).resolve().parent == package, module.__name__
    assert kf.__version__ == dist.version == "2.3.0"
    assert {"Company", "Report", "Catalog", "FinancialDataManager", "PeriodCoverage", "CatalogSummary",
            "ImportItem", "ImportResult", "CatalogIntegrityError", "CatalogWriteError"} <= set(kf.__all__)
    assert (kf.Company, kf.Report, kf.Catalog) == (company.Company, report.Report, catalog.Catalog)
    for api, methods in (
        (kf.Company, ("reports", "report", "available_periods", "coverage", "statements")),
        (kf.Report, ("from_file", "balance_sheet", "income_statement", "comprehensive_income_statement",
                     "cash_flow", "equity_statement", "statements")),
        (kf.Catalog, ("create", "open", "import_file", "import_directory", "tickers", "company",
                      "report", "reports", "summary", "audit", "backup")),
    ):
        for method in methods:
            assert callable(getattr(api, method)), (api, method)
    print("Installed package", dist.version, package, flush=True)


def main() -> None:
    """Use a fresh subprocess for both the public API check and the offline suite."""
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="kapfinance-installed-") as temp:
        target = Path(temp)
        shutil.copytree(root / "tests", target / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--check-exports"],
                       cwd=target, env=env, check=True)
        subprocess.run([sys.executable, "-I", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(target / "tests")],
                       cwd=target, env=env, check=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-exports"]:
        verify_exports()
    else:
        main()
