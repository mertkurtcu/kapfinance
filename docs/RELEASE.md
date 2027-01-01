# Kapfinance 2.2.0 release checklist

**Local candidate for review.** Built from the working tree on
`feature/v2.2.0-local-archive` based on `6d56f81`. The base commit alone
does not contain the candidate changes. The release commit, remote CI
matrix, tag and publication are pending.

## Scope and compatibility

See the [2.2.0 release notes](../CHANGELOG.md#220), the
[Company guide](COMPANY_API.md) and the [implementation summary](V2_2_0.md).
The candidate supports local archives, selected older KAP layouts,
report discovery, grouped queries, income interval selection, a wide
presentation and indexed SQLite queries.

- Existing callers keep the default long DataFrame and legacy
  `FinancialDataManager` behavior. Python 3.9 or newer is required.
  Runtime dependencies remain pandas >=1.5, NumPy >=1.23 and lxml >=4.9.
- Explicit catalogs and offline caches stay read-only. Writable catalog
  initialization adds indexes while retaining schema version 3.
- Directory reads depend on the original extracted reports. An incomplete
  archive cannot establish a complete filing history. Three-month
  observations require an explicit source column.
- The MIT license covers the software. Keep reports, credentials and
  private caches outside the distributions. See the
  [KAP access conditions](COMPANY_API.md#kap-access-conditions).

## Candidate artifacts

These hashes identify the exact files under `dist/2.2.0/` that were reviewed
locally. A rebuild can change archive timestamps and hashes.

| Artifact | SHA-256 |
| --- | --- |
| `kapfinance-2.2.0-py3-none-any.whl` | `edb84be848f2d52c7f48ac6dba91471fa48ee8d1186d94a7d964f23ea983f386` |
| `kapfinance-2.2.0.tar.gz` | `38980d3d6b937bf33729202a2d85442adad2ae8a90c13ef111010cc840ae1e08` |

## Local verification

Windows 11 x64, CPython 3.14.0, SQLite 3.50.4, pandas 2.3.3,
NumPy 2.3.5 and lxml 6.1.1. The build used setuptools 82.0.1,
wheel 0.45.1, Build 1.6.1 and Twine 6.2.0.

| Check | Result |
| --- | --- |
| Source suite | 1,442 passed in 290.16 s |
| Installed wheel suite outside the checkout | 1,442 passed in 300.07 s |
| Installed sdist suite outside the checkout | 1,442 passed in 286.77 s |
| Dependency consistency | Passed for the source, build and both installation environments |
| Twine strict checks | Passed for both distributions |
| Distribution contents | 45 wheel files and 94 sdist files, including 40 package modules and 42 synthetic test files in the sdist |
| Integrity | Package modules, source inputs and license matched the checkout. All wheel RECORD sizes and digests verified. |

The test environments used local dependency wheels with public package
indexes disabled. Each installation used its own virtual environment.
The wheel was built from the audited source archive in a short temporary
directory on Windows. The clean sdist installation independently built
the package from that same archive.

Python 3.9 grammar checks passed on the package, tests and verification
scripts. Runtime testing in this review used CPython 3.14.0 only.
The audit also rejected temporary wheel copies with an unexpected file,
changed module bytes or an invalid RECORD digest.

## Reproduce the checks

Use a clean checkout of the proposed release commit, a fresh development
environment outside the checkout and an empty output directory. Use short
temporary and virtual environment paths on Windows. Run from the project
root. Build creates the sdist first and builds the wheel from its contents.

```sh
python -m pip install -r requirements-dev.txt
python -m pip install build twine
python -m pip check
python -m pytest -q -p no:cacheprovider
python -m build --no-isolation --outdir dist/2.2.0
python -m twine check --strict dist/2.2.0/kapfinance-2.2.0.tar.gz dist/2.2.0/kapfinance-2.2.0-py3-none-any.whl
python scripts/verify_distributions.py 2.2.0
```

Disable pytest plugin autoloading with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`
before the source tests. The [archive audit](../scripts/verify_distributions.py)
checks member names, exact source bytes, metadata, dependencies, the MIT
license and the wheel RECORD. Inspect the release inputs for private data
and save the two verified digest lines as ASCII `SHA256SUMS` beside the
distributions. Keep generated files outside Git.

Run the following in a fresh external environment for the wheel.

```sh
python -m pip install -r requirements-dev.txt
python -m pip install --no-index --no-deps dist/2.2.0/kapfinance-2.2.0-py3-none-any.whl
python -m pip check
python scripts/verify_installed.py
```

Repeat in another fresh environment for the source distribution.

```sh
python -m pip install -r requirements-dev.txt
python -m pip install --no-index --no-deps --no-build-isolation dist/2.2.0/kapfinance-2.2.0.tar.gz
python -m pip check
python scripts/verify_installed.py
```

The [installed verifier](../scripts/verify_installed.py) checks import
locations, the distribution and module versions, and the public entry
points. It copies the synthetic tests to a temporary directory and runs
them with isolated Python imports and third-party plugin autoloading disabled.

## Pending release steps

1. Review the final commit and confirm the [CI workflow](../.github/workflows/tests.yml)
   passes on Windows and Ubuntu for Python 3.9 through 3.14. Confirm the
   intended Git tag and PyPI version are available.
2. Match both artifacts to the approved inputs. If a packaged input changes,
   rebuild and repeat the audits and installation tests. Record the new
   digests before publication.
3. After separate authorization, tag the approved commit as `v2.2.0`.
   Use the changelog entry for the GitHub release. Attach the verified
   wheel, sdist and checksum file. Upload only the same two distributions
   to PyPI using an authorized publisher.
4. Check the published digests and install `kapfinance==2.2.0` in a fresh
   environment. Confirm that both public entry points import successfully.

## Historical 2.0.0 candidate

These checksums belong to the earlier [2.0.0 verification](PROJECT_STATUS.md#phase-6-release-verification).

| Artifact | SHA-256 |
| --- | --- |
| `kapfinance-2.0.0-py3-none-any.whl` | `8c452d34eb5a25e1d31fb4d582af9aac524afa15813a943db6f264ff29f9d12e` |
| `kapfinance-2.0.0.tar.gz` | `b45a9c806de485f3e5ef932a9405621fcbd4648c1c37b0a04ca8253c8bba0eda` |
