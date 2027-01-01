# Report API

Kapfinance 2.3.0 introduces `Report` for access to one verified filing.
Use [Company.report()](COMPANY_API.md#selecting-one-filing) to select
a filing from a directory, catalog or automatic KAP source. Use
[Catalog.report(report_id)](CATALOG_API.md#selection-and-verification)
to open an exact filing across all groups in an existing local catalog.

Use `Report.from_file(path)` to examine a single local KAP report offline.
Pass a string or a `pathlib.Path` pointing to a trusted regular file. The
example assumes a supported archive member with the indicated filename.

```python
from pathlib import Path
from kapfinance import Report

path = Path("FinancialTable") / "TEST_0042_2025_4.xls"
report = Report.from_file(path)
print(report.ticker, report.period, report.publication_date)
print(report.report_id, report.metadata_fingerprint)

balance = report.balance_sheet()
income = report.income_statement(duration="cumulative")
cash = report.cash_flow(presentation="wide")
equity = report.equity_statement(standardized=True)
tables = report.statements()
```

Opening a file verifies its structure and metadata. Values are parsed on
demand. A report can open successfully even if a particular table or
interval is unavailable. The reader accepts supported KAP archive layouts
and saved KAP Excel exports. It performs no directory search, SQLite write
or network request. Use a local filesystem. A mapped drive may access
remote storage without showing a network path.

## Identity and provenance

The object holds the original bytes, enumeration and metadata in memory.
Replacing, renaming or removing the file leaves this object unchanged.
Open the file again or repeat the Company query to read a new version.
A Report opened through Company also survives a cache refresh or removal
of the original catalog. Keep the original file or a private catalog for
later replay after the object is released.

| Attribute | Meaning |
| --- | --- |
| `report_id`, `document_sha256` | Physical report identity and digest of the exact input bytes. The ID also includes the physical report ordinal. |
| `capture_id`, `metadata_execution_id` | Identifiers of the selected read and metadata execution. File reads issue fresh identifiers. Catalogs and caches reuse the stored identifiers. |
| `metadata_fingerprint`, `parser_profile` | Fingerprint of the admitted interpretation and the parser environment used for this view. Compatible automatic cache replay preserves the original fingerprint and execution. |
| `metadata`, `issues` | Immutable `ReportMetadata` and report-level issue codes. The metadata record has its own report-level fingerprint. |
| `source`, `source_location` | Original locator and structured location including the original filename. A KAP cache capture can point to the verified export URL. |
| `ticker`, `candidate_disclosure_id` | Company ticker or uppercase archive group and unverified filename digits, including leading zeros. Direct file reads leave both missing for an unrecognized name. |
| `kap_disclosure_id` | Requires unique authoritative evidence. A filename or a local copy of a web export cannot establish this ID. |
| `period`, `publication_date`, `publication_raw` | Body-supported nominal quarter, resolved publication day if known, and original publication text. |
| `scope`, `statement_roles` | Report-level scope and ordered source roles. Individual statements can have different scopes. |
| `currency`, `scale` | Report-wide values only when the corresponding headers agree. Check each observation for its actual units. |

## Reading statements

All five table methods accept keyword-only `start`, `end`, `scope`,
`comparative`, `standardized` and `presentation` options. Date bounds
filter the actual observation end dates. Presentations are `"full"`
(default), `"simple"` and `"wide"`. The [Company reference](COMPANY_API.md)
describes the same units, source locators, mappings and wide cell evidence.
Results preserve exact `Decimal` values, explicit zeros and missing values.

`income_statement()` and `comprehensive_income_statement()` accept
`duration="all"`, `"cumulative"` or `"three_month"`. Three-month values
require an explicitly reported interval. Comprehensive income may be
reported in a separate table or a section of the income statement.

```python
quarter = report.income_statement(duration="three_month", comparative=True)
other = report.comprehensive_income_statement()
bundle = report.statements(
    include_comprehensive_income=True,
    income_duration="cumulative",
    presentation="simple",
)
```

`statements()` returns a dictionary with `balance_sheet`, `income_statement`,
`cash_flow` and `equity_statement` in that order. Enabling comprehensive
income adds `comprehensive_income_statement`. A bundle requires consistent
scope and data for every requested table. Each call builds fresh frames.

The physical filing is fixed. Use Company for selection by `period`,
`report_id`, `filing` or publication cutoff (`as_of`). An open Report
cannot establish which other revisions were available on a given day.

## Failure modes

- Invalid options or malformed paths raise `ValueError`.
- A missing, unreadable or changing file raises `DataUnavailableError`.
  The same error covers a valid query with no matching observations.
- An unsupported layout, missing body period or conflict with a recognized
  filename period raises `UnsupportedStatementError`.
- Conflicting observations or mixed scopes in a bundle raise
  `AmbiguousDataError`. Inspect individual tables and source evidence.
