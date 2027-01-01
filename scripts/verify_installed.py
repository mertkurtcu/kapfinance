"""Run the complete tests against an installed distribution outside the checkout."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="kapfinance-installed-") as temp:
        target = Path(temp)
        shutil.copytree(root / "tests", target / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        smoke = (
            "import kapfinance, kapfinance.company, kapfinance.models; "
            "from pathlib import Path; from importlib import metadata; "
            f"root=Path({str(root)!r}); "
            "assert root not in Path(kapfinance.__file__).resolve().parents; "
            "assert root not in Path(kapfinance.company.__file__).resolve().parents; "
            "assert root not in Path(kapfinance.models.__file__).resolve().parents; "
            "assert kapfinance.__version__ == metadata.version('kapfinance') == '2.2.0'; "
            "assert {'Company', 'FinancialDataManager'} <= set(kapfinance.__all__); "
            "assert all(callable(getattr(kapfinance.Company, method)) for method in "
            "('reports', 'statements', 'comprehensive_income_statement')); "
            "print('Installed package:', kapfinance.__file__)"
        )
        subprocess.run([sys.executable, "-I", "-c", smoke], cwd=target, env=env, check=True)
        subprocess.run([sys.executable, "-I", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", str(target / "tests")],
                       cwd=target, env=env, check=True)


if __name__ == "__main__":
    main()
