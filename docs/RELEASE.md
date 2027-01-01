# Kapfinance 2.3.0 release checklist

**Local candidate for review.** Prepared from the working tree on
`feature/v2.3.0-company-report-catalog` based on `ec388cc`. The release
commit and remote CI results are pending. The files listed below have
no tag or publication associated with this review.

## Scope and compatibility

See the [2.3.0 release notes](../CHANGELOG.md#230), the
[implementation and compatibility baseline](V2_3_0.md) and the
[README examples](../README.md).

- [Company](COMPANY_API.md) adds single-report selection, nominal periods,
  coverage and catalog objects. Existing statement calls retain their defaults.
- [Report](REPORT_API.md) holds one verified filing, including its original
  bytes and provenance. Use a publication cutoff when selecting historical
  filings. An exact ID alone does not establish availability on an earlier day.
- [Catalog](CATALOG_API.md) adds local imports, integrity checks and backups.
  Opening a catalog defaults to read-only. Schema v3 remains readable without
  migration or index installation. Old readers may omit archive groups with
  mixed-case XLS extensions. Explicit catalogs require the recorded parser
  profile for statement replay.
- Python 3.9+, pandas >=1.5, NumPy >=1.23, lxml >=4.9 and the legacy
  `FinancialDataManager` interface remain supported. The MIT license covers
  the software. Keep original filings, databases, private exports and
  credentials outside Git and published artifacts. See the
  [KAP access conditions](COMPANY_API.md#kap-access-conditions).

## Candidate artifacts

The wheel was built from the source distribution. These digests identify
the exact files in `dist/2.3.0/` and its ASCII `SHA256SUMS` manifest.
Rebuilds can produce different archive timestamps and hashes.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `kapfinance-2.3.0-py3-none-any.whl` | 179,852 | `61331074023a7ac2a5c93a89185dcd90307b0a45d6da73b059f230f1cdf46003` |
| `kapfinance-2.3.0.tar.gz` | 285,878 | `4c97fecea5eb76466ab92cc008a312159c9b5e89ba9e8bc347bcfa3e61354a2c` |

## Local verification

Windows 11 x64, CPython 3.14.0, SQLite 3.50.4, pandas 2.3.3,
NumPy 2.3.5, lxml 6.1.1 and pytest 9.0.2. The build used setuptools
82.0.1, wheel 0.45.1 and Build 1.6.1. Twine 6.2.0 ran separately.

| Check | Result |
| --- | --- |
| Source suite | 1,691 passed in 603.28 s |
| Installed wheel suite outside the checkout | 1,691 passed in 718.99 s |
| Installed sdist suite outside the checkout | 1,691 passed in 680.33 s |
| Dependency consistency | Source, build and both fresh installation environments passed |
| Twine strict checks | Passed for both distributions |
| Distribution contents | 52 wheel files and 108 sdist files. Both carry 47 modules. The sdist includes 49 synthetic test and support files. |
| Integrity | Exact source inputs, license, metadata, README, dependency declarations and all wheel RECORD hashes and sizes verified. |

Local installation checks used separate virtual environments, cached
dependency wheels and disabled package indexes. The source distribution
was installed directly from the verified tarball in a fresh environment.
The installed-package verifier checks the module locations and version
against the distribution metadata and exercises the public entry points.
Tests use synthetic data and block network access.

The 2.3.0 wheel imported a synthetic filing and created a verified backup.
The 2.2.0 wheel opened that backup. All 31 compared DataFrames matched,
including their attributes and exact reported amounts. Both catalogs
remained byte-identical to their respective pre-query copies.

Nine examples from the README and API guides ran against synthetic data.
All 77 relative links across the release checklist, API guides and version
notes resolved locally.

Python 3.9 grammar checks passed for the package, tests and verification
scripts. Only CPython 3.14.0 ran locally. The archive verifier rejected
six temporary negative cases covering unexpected members, changed or
missing modules, a damaged RECORD hash and an unsafe source archive path.

## Reproduce the checks

Use a clean checkout of the proposed commit and an empty output directory.
On Windows, use short paths without braces for build and installation
environments and temporary files. Set `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`
for source tests. Use a fresh development environment and separate build
and Twine environments. Run from the project root.

```sh
python -m pip install -r requirements-dev.txt
python -m pip check
python -B -m pytest -q -p no:cacheprovider
```

Build the sdist first and the wheel from its contents. These tool versions
reproduce the local Python 3.14 build configuration.

```sh
python -m pip install setuptools==82.0.1 wheel==0.45.1 build==1.6.1
python -m pip check
python -m build --no-isolation --outdir dist/2.3.0
python scripts/verify_distributions.py 2.3.0
```

In the Twine environment, check both files.

```sh
python -m pip install twine==6.2.0
python -m twine check --strict dist/2.3.0/kapfinance-2.3.0.tar.gz dist/2.3.0/kapfinance-2.3.0-py3-none-any.whl
```

The [distribution verifier](../scripts/verify_distributions.py) checks the
member lists and exact inputs. Review those inputs for private information.
After a successful check save the two digest lines as ASCII `SHA256SUMS`
beside the distributions. Keep generated artifacts outside Git.

Run the following in a fresh external environment for the wheel.

```sh
python -m pip install -r requirements-dev.txt
python -m pip install --no-index --no-deps dist/2.3.0/kapfinance-2.3.0-py3-none-any.whl
python -m pip check
python scripts/verify_installed.py
```

Repeat in another fresh environment for the source distribution.

```sh
python -m pip install -r requirements-dev.txt
python -m pip install --no-index --no-deps --no-build-isolation dist/2.3.0/kapfinance-2.3.0.tar.gz
python -m pip check
python scripts/verify_installed.py
```

The [installed verifier](../scripts/verify_installed.py) checks import
locations, the distribution and module versions, and the public entry
points. It copies the synthetic tests to a temporary directory and runs
them with isolated Python imports and third-party plugin autoloading disabled.

## Pending release steps

1. Review the candidate changes, including new modules and tests. After
   authorization, commit and push the feature branch for PR review.
   Confirm the [CI workflow](../.github/workflows/tests.yml) passes on
   Windows and Ubuntu for Python 3.9 through 3.14.
2. After an approved merge, check the main branch build and match both
   artifacts against the approved inputs. If a packaged input changes,
   rebuild and repeat the audits and installation tests. Check the
   intended tag and PyPI version are available.
3. After separate authorization, tag the approved commit as `v2.3.0`.
   Use the changelog entry for the GitHub release and attach the verified
   wheel, sdist and checksum file.
4. With PyPI approval, upload only the same two distributions. Compare
   published digests and install `kapfinance==2.3.0` in a fresh environment.
   Verify the package version and all four public entry points.

## Previous candidates

The [2.2.0 release checklist](https://github.com/mertkurtcu/kapfinance/blob/ec388cc706b34906b90134d31148d7eaf3d81866/docs/RELEASE.md)
preserves the local archive release hashes and verification results.

## Historical 2.0.0 candidate

These checksums belong to the earlier [2.0.0 verification](PROJECT_STATUS.md#phase-6-release-verification).

| Artifact | SHA-256 |
| --- | --- |
| `kapfinance-2.0.0-py3-none-any.whl` | `8c452d34eb5a25e1d31fb4d582af9aac524afa15813a943db6f264ff29f9d12e` |
| `kapfinance-2.0.0.tar.gz` | `b45a9c806de485f3e5ef932a9405621fcbd4648c1c37b0a04ca8253c8bba0eda` |
