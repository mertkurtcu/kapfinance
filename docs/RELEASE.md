# Kapfinance 2.0.0 release checklist

## Version and scope

On 11 December 2026, PyPI listed 1.1.10 as the only kapfinance release.
The local and origin Git tag lists were empty. The 2.0.0 version marks the
addition of the source-backed Company interface and local acquisition cache.
`FinancialDataManager` remains compatible. [PyPI release history](https://pypi.org/project/kapfinance/#history)

The distribution is software under the MIT license. KAP data and private
caches stay with the user. MKK publishes access conditions for public
disclosures and directs high-volume users to its authorized service.
The release uses individual public lookups, an on-disk cache, and request
pacing that honors rate limits and server pauses. MKK gives no numerical
traffic threshold in the public notice. Any high-volume use or redistribution
requires the applicable authorization. [KAP public access](https://www.kap.org.tr/tr/about/genel-bilgi)
[MKK REST service conditions](https://kap.org.tr/tr/api/about/content-file/8a019492945fbe080194b26d8bed4873)
[Borsa İstanbul distribution products](https://www.borsaistanbul.com/en/data/data-dissemination/market-data-products)

## Build and validate

Use a clean checkout of the approved release commit and an external Python
environment with the development requirements, PyPA Build and Twine
installed. The commands below produce a source distribution, then build the
wheel from that source distribution.

```sh
python -m pip check
python -m pytest -q -p no:cacheprovider
python -m build --no-isolation --outdir dist/2.0.0
python -m twine check --strict dist/2.0.0/kapfinance-2.0.0.tar.gz dist/2.0.0/kapfinance-2.0.0-py3-none-any.whl
```

Inspect both member lists. They should contain the relevant tracked
package files and the MIT license, with setuptools metadata in both
distributions and synthetic Python tests in the sdist. Verify the 2.0.0
version, Python >=3.9, and the pandas, NumPy and lxml requirements.
Keep financial exports, catalogs, credentials, and research artifacts out of
both files. Install the wheel and sdist in clean environments and run
`python -m pip check` on each. Run the wheel suite with
`python scripts/verify_installed.py` from the environment where the candidate
wheel is installed. The script runs tests outside the source checkout.
Record both SHA-256 digests for the exact files reviewed.

## Candidate artifacts

The 2.0.0 wheel and sdist passed Twine's strict metadata and description
checks. The member audit matched package source and the MIT license to the
release inputs and checked wheel RECORD digests. The audit found project code,
synthetic tests in the sdist, and packaging metadata.

| Artifact | SHA-256 |
| --- | --- |
| `kapfinance-2.0.0-py3-none-any.whl` | `8c452d34eb5a25e1d31fb4d582af9aac524afa15813a943db6f264ff29f9d12e` |
| `kapfinance-2.0.0.tar.gz` | `b45a9c806de485f3e5ef932a9405621fcbd4648c1c37b0a04ca8253c8bba0eda` |

## Publish after final management approval

1. Verify the approved commit on `main`, the GitHub test matrix, and
   availability of both `v2.0.0` and PyPI version `2.0.0`. Reuse the audited
   artifact bytes when the approved source matches the candidate. If packaged
   files changed, build, inspect and test the final artifacts and record their
   new digests before uploading.
2. An authorized repository maintainer creates and pushes the annotated
   `v2.0.0` tag at the approved commit. Use the
   [2.0.0 changelog entry](../CHANGELOG.md#200) as the GitHub release notes,
   with the approved wheel, source distribution and SHA-256 sums attached.
   [GitHub Releases documentation](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)
3. A PyPI project maintainer uploads the same two artifacts using an approved
   project-scoped PyPI API token via Twine's credential prompt. An existing
   PyPI Trusted Publisher for the exact repository and workflow can publish
   instead. Verify the publisher configuration before choosing that route.
   [PyPI API token documentation](https://docs.pypi.org/publishing/publishing-to-pypi/#using-an-api-token)
   [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)

   ```sh
   python -m twine upload --repository pypi --username __token__ dist/2.0.0/kapfinance-2.0.0.tar.gz dist/2.0.0/kapfinance-2.0.0-py3-none-any.whl
   ```

4. Check the published version and both SHA-256 digests on PyPI and GitHub.
   Install `kapfinance==2.0.0` from PyPI in a fresh environment and confirm
   that `Company` and `FinancialDataManager` import successfully.
