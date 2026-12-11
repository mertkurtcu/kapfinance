# Changelog

## 2.1.0

- Added explicit quarter coverage and `CoverageError` for incomplete date
  ranges and unavailable filing periods. Existing local catalogs support
  historical queries across multiple files.
- Added verified parser-profile replay for the automatic cache. Replay uses
  the original cached bytes and retains admitted identities and provenance.
- Added an optional default consolidation scope and a simple DataFrame
  presentation. The default DataFrame schema and exact amounts are unchanged.
- Added 31 evidence-backed general balance-sheet and cash-flow mappings in
  registry 1.2.0. Unmapped and conflicting source observations stay visible.
- Preserved the legacy `FinancialDataManager` interface and MIT license.

## 2.0.1

- Display account labels on a single line in all four `Company` statement
  DataFrames. The original label remains traceable through `account_span`.

## 2.0.0

- Added `Company` methods for balance sheets, income statements, cash flow
  and changes in equity, with source-backed observations in pandas DataFrames.
- Added low-volume public KAP acquisition of the latest listed reporting
  quarter, with up to four disclosures, a local SQLite cache, explicit
  refresh and offline snapshot replay.
- Added read-only querying of existing catalogs for historical periods and
  publication cutoffs, and exact cached filing lookup by report ID.
- Added optional standardization for covered accounts across general
  companies, holdings, banks, insurers and finance companies. Original labels,
  unresolved amounts, mapping outcomes and source provenance remain visible.
- Preserved the local `FinancialDataManager` API, including parsing tables
  with blank cells under pandas 3. The MIT license and runtime dependency
  declarations are unchanged. Python 3.9 and newer remain supported.

Public acquisition covers the rolling listing, with historical completeness
dependent on the user's local catalogs. KAP exports and caches are kept local.
See the [Company API guide](https://github.com/mertkurtcu/kapfinance/blob/main/docs/COMPANY_API.md).

## 1.1.10 — 2 December 2025

Published the local KAP Excel parser and `FinancialDataManager` workflow.
[PyPI release history](https://pypi.org/project/kapfinance/#history)
