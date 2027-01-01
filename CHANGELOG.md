# Changelog

## 2.3.0

- Select one verified filing with `Company.report()`. Discover available
  nominal quarters with `available_periods()` and inspect gaps with
  `coverage()`. Publication cutoffs apply before version selection.
- Open a local report offline with `Report.from_file()`. A report retains
  its source bytes, identity, metadata and execution evidence for all
  statement reads, even if the original file changes.
- Open existing SQLite catalogs read-only with `Catalog.open()`. List groups
  and filings, select a physical report ID or pass a catalog to `Company`.
- Create private catalogs and import individual files or directories.
  Repeated imports reuse verified captures. Changed bytes retain a separate
  version. Each input has its own transaction and outcome.
- Inspect catalog counts, audit source and metadata bindings and create
  verified backups. Existing files are protected against replacement.

The public APIs share the same query engine. Existing statement defaults,
source provenance, reported precision, missing values and the legacy
`FinancialDataManager` interface are preserved. Schema v3 catalogs remain
readable without migration. Python 3.9+, runtime dependencies and the MIT
license are unchanged. Historical coverage depends on the supplied data.

## 2.2.0

- Read extracted English KAP reports offline with `Company(data_path=...)`.
  Filter by filename disclosure digits or pin exact report bytes by ID.
- Added support for selected historical general and holding layouts with
  balance sheet role `210000` and cash flow role `520000`.
- Added `reports()` to list visible versions and `statements()` to read four
  tables together using the same verified source for each selected filing.
- Added `comprehensive_income_statement()` and optional cumulative and
  explicit three-month income filters. Missing quarters stay unavailable.
- Added `presentation="wide"` with exact amounts, separate period and
  dimension labels, per-cell evidence and explicit conflict errors.
- Indexed SQLite company, period, execution and cache lookups. Existing
  schema v3 catalogs remain readable without installing indexes.

Existing statement calls retain their defaults. The legacy
`FinancialDataManager` API, MIT license and runtime requirements are
unchanged. Directory queries depend on the original files remaining
available. Keep private reports and catalogs outside the repository.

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
