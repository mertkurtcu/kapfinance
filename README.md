# Kapfinance

Kapfinance reads public financial statements from Türkiye's Public Disclosure
Platform (KAP) into pandas DataFrames. Use `Company` to select filings,
`Report` to inspect a single disclosure and `Catalog` to keep a verified
local history. Existing `FinancialDataManager` workflows remain available.

## Install

Use Python 3.9 or newer.

```sh
python -m pip install kapfinance
```

## Read financial statements

```python
import kapfinance as kf

company = kf.Company("THYAO")
balance = company.balance_sheet()
income = company.income_statement(standardized=True)
cash = company.cash_flow()
equity = company.equity_statement()
```

Automatic acquisition reads the latest quarter in KAP's rolling public
results and accepts up to four disclosures for that quarter. The cache
rechecks discovery after 15 minutes. Use `company.refresh()` to recheck
immediately and `offline=True` to read a saved snapshot. Set
`KAPFINANCE_CACHE` or pass `cache_path=` to choose where reports are stored.
Historical queries and publication cutoffs require a directory or catalog covering
the requested history. Incomplete quarter ranges raise `CoverageError` with
the missing periods.

Amounts stay in the reported units. Missing and unresolved amounts stay
missing. Optional account standardization keeps original labels and reports
unmapped, ambiguous and conflicting matches. Set `scope="consolidated"` on
`Company` to reuse that selection, and request `presentation="simple"` for
fewer DataFrame columns with a per-value source locator.

### Read a local archive

Point `data_path` at a trusted directory containing original English KAP
exports named like `THYAO_1472624_2025_2.xls`. Directory queries run
offline and create no database.

```python
import kapfinance as kf

local = kf.Company("THYAO", data_path="FinancialTable", scope="consolidated")
reports = local.reports(period="2025-Q2")
tables = local.statements(period="2025-Q2", standardized=True)
income = tables["income_statement"]
```

[`reports()` and `statements()`](https://github.com/mertkurtcu/kapfinance/blob/main/docs/COMPANY_API.md#report-listings-and-grouped-statements)
also work with explicit catalogs and the automatic KAP cache. The listing
shows visible versions. The grouped query defaults to the latest version
per quarter and reads all four tables together.

Use [income selections](https://github.com/mertkurtcu/kapfinance/blob/main/docs/COMPANY_API.md#income-intervals-and-comprehensive-income)
to read only the cumulative or explicitly reported three-month columns.

```python
cumulative = local.income_statement(period="2025-Q2", duration="cumulative")
quarter = local.income_statement(period="2025-Q2", duration="three_month")
comprehensive = local.comprehensive_income_statement(period="2025-Q2", duration="three_month")
```

Kapfinance keeps all reported intervals by default. A missing
three-month column stays unavailable, including in the first quarter.

For a [wide statement](https://github.com/mertkurtcu/kapfinance/blob/main/docs/COMPANY_API.md#wide-statements), put accounts
on rows and reported intervals on columns. Each cell keeps its exact
amount in the reported units.

```python
wide = local.balance_sheet(period="2025-Q2", comparative=True, presentation="wide")
source = wide.attrs["observations"][wide.index[0], wide.columns[0]]
print(source["report_id"], source["value_span"])
```

Use an explicit quarter to limit reads to that filing period. Historical
layouts outside the supported archive profiles raise `UnsupportedStatementError`.
See [local directory queries](https://github.com/mertkurtcu/kapfinance/blob/main/docs/COMPANY_API.md#local-directory-queries)
for filename filters, observation dates and historical replay limits.

### Select one filing

With an archive covering the requested history, inspect nominal quarters
and choose a filing using its publication date. The cutoff includes the
specified day and excludes filings without a known publication date.

```python
import kapfinance as kf

company = kf.Company("TEST", data_path="FinancialTable")
print(company.available_periods())
print(company.coverage(start="2025-01-01", end="2025-12-31"))
filing = company.report(period="2025-Q4", as_of="2026-03-31")
print(filing.report_id, filing.publication_date)
balance = filing.balance_sheet()
```

To open one supported local file directly, use
`kf.Report.from_file("FinancialTable/TEST_0042_2025_4.xls")`.
The report retains the exact bytes and metadata in memory. Opening a new
report picks up later changes to the file.

### Keep an offline catalog

Use an existing private directory and a fresh database filename. The
importer processes each report in its own transaction. Review issues
before relying on the available history.

```python
import kapfinance as kf

writer = kf.Catalog.create("private/history.sqlite3")
result = writer.import_directory("FinancialTable")
print(result.imported, result.unchanged)
for issue in result.issues:
    print(issue.path, issue.message)

catalog = kf.Catalog.open("private/history.sqlite3")
print(catalog.summary())
print(catalog.company("TEST").reports())
```

Opening a catalog defaults to read-only access. To resume imports, pass
`read_only=False` to `Catalog.open()`. Use `catalog.audit()` to check stored
evidence and `catalog.backup("private/history-copy.sqlite3")` to create a
verified copy at a new path. Keep both files private.

### Legacy API

The legacy `FinancialDataManager` workflow remains available for local files.

```python
from kapfinance import FinancialDataManager

manager = FinancialDataManager("FinancialTables")  # Your local report folder
tickers = manager.list_available_tickers()
balance = manager.get_balance_sheet("THYAO")
```

KAP's public pages are used for low-volume individual lookups. MKK directs
high-volume users to its authorized data service. Keep reports and caches
local unless you have the applicable distribution rights. The MIT license
covers the software.

[Company API and access conditions](https://github.com/mertkurtcu/kapfinance/blob/main/docs/COMPANY_API.md) ·
[Report API](https://github.com/mertkurtcu/kapfinance/blob/main/docs/REPORT_API.md) ·
[Catalog API](https://github.com/mertkurtcu/kapfinance/blob/main/docs/CATALOG_API.md) ·
[Changelog](https://github.com/mertkurtcu/kapfinance/blob/main/CHANGELOG.md) ·
[MIT license](https://github.com/mertkurtcu/kapfinance/blob/main/LICENSE)
