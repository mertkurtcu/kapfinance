# Company API

Kapfinance supports Python 3.9 and newer. Version 2.3.0 adds
[single-report selection and period discovery](#single-report-selection-and-period-discovery)
and accepts [Catalog objects](CATALOG_API.md) wherever you supply a catalog path.

By default, `Company` identifies the ticker in KAP's BIST directory on
the first query, finds the company's financial disclosures and reads the
English Excel export linked on each selected filing. This mode shares a
local SQLite cache across statement methods. For offline historical data,
use a [directory](#local-directory-queries) or [catalog](#existing-local-catalogs).

```python
import kapfinance as kf

company = kf.Company("THYAO")

balance = company.balance_sheet()
income = company.income_statement()
cash = company.cash_flow()
equity = company.equity_statement()
```

Automatic acquisition covers the latest nominal quarter shown in the
company's rolling public results. Pass `period=` to require an exact filing
quarter, or use the local workflow below for historical queries.
If KAP lists more than four financial disclosures for the latest quarter,
the call raises `DataUnavailableError` before downloading any subset.

Use a catalog or local directory covering the requested history for older quarters,
publication cutoffs (`as_of`), or `filing="first"` and `filing="all"`.
The public results cannot establish that history. Pass `report_id=` to reopen
an exact version already in the cache, including a version superseded by a
later export. On a pinned report, a cutoff only checks the captured report's
publication date.

For an unpinned range, Kapfinance checks coverage of the calendar quarter
ends inside the interval. Only current observations can establish date-range
coverage. A comparative from a later filing does not fill a missing
quarter. With one endpoint omitted, the check extends to the earliest or
latest matching current observation in the selected source. Set both
endpoints to require coverage over a fixed interval. Use `period=` or
`report_id=` to select a filing and then filter just its observations,
including comparatives or non-calendar fiscal dates.

A successful result exposes `frame.attrs["period_coverage"]`. An incomplete
query raises `CoverageError` (a `DataUnavailableError`) with
`error.coverage.requested`, `available`, `missing`, and `unsupported`.
`unsupported` is the subset of missing periods outside the automatic mode's
coverage. If automatic discovery rejects a range before downloading
filings, `available` shows the latest listed quarter. For a completed
statement replay it describes the observations returned after query filters.

```python
company = kf.Company("THYAO", cache_path="~/.cache/kapfinance/kap.sqlite3")
company.refresh()
income = company.income_statement(standardized=True)

offline = kf.Company("THYAO", cache_path="~/.cache/kapfinance/kap.sqlite3", offline=True)
income = offline.income_statement(standardized=True)
```

Set `KAPFINANCE_CACHE` to a SQLite file path, or use `cache_path=` per instance.
The default is `kapfinance/kap.sqlite3` inside `LOCALAPPDATA` on Windows or
`XDG_CACHE_HOME` elsewhere, with `~/.cache` as the fallback. Keep the cache
outside Git. Online queries recheck discovery after 15 minutes. `refresh()`
rechecks the issuer, public listing and all exports in the latest listed
quarter. A stale search window, omitted previously listed filings for the
latest quarter, and failed or incompatible downloads surface as
`CompanyError` subclasses. Online queries never fall back to expired data
after a network error.

`offline=True` opens the cache read-only and reads its last saved listing,
even after the online freshness interval expires. It raises if a listed export
was not verified against that discovery. Exact cached versions remain
available by ID. Automatic DataFrames set `frame.attrs["kap_coverage"]` to
`"latest_public_listing"`, `"offline_snapshot"`, or `"cached_report"`.

After a parser dependency upgrade or downgrade, automatic cache reads can
reprocess the saved source bytes under the current parser profile. Kapfinance
checks that the report identity, physical mappings, and resolved metadata
match the admitted filing before returning observations. The replay is
performed in memory and works offline, preserving the original cache records
and provenance. An incompatible replay raises `UnsupportedStatementError`.
Damaged cached source bytes raise `DataUnavailableError`. Online discovery
and refresh follow their usual freshness rules.

## KAP access conditions

KAP provides free access to public disclosures. Kapfinance follows links on
public pages for individual company lookups and spaces requests at least one
second apart per process. HTTP requests use bounded socket timeouts, a response
byte limit, and at most one retry for transient failures. Rate-limit responses
and server-requested pauses cause subsequent calls to fail fast during the
waiting period. MKK directs high-volume access to its REST data
distribution service, which requires a Borsa İstanbul agreement, MKK IP
authorization and an API key. MKK's notice gives no numerical threshold for
high-volume traffic. The per-process delay is a client safeguard. Keep
financial exports and caches local. Permission to redistribute KAP data
depends on the applicable distribution rights. The MIT license covers the
Kapfinance software. [KAP public access](https://www.kap.org.tr/tr/about/genel-bilgi)
[MKK REST service conditions](https://kap.org.tr/tr/api/about/content-file/8a019492945fbe080194b26d8bed4873)
[Borsa İstanbul distribution products](https://www.borsaistanbul.com/en/data/data-dissemination/market-data-products)

## Single-report selection and period discovery

This example assumes a local archive containing a fourth-quarter 2025 report for TEST
published by 31 March 2026.

```python
import kapfinance as kf

company = kf.Company("TEST", data_path="FinancialTable")
periods = company.available_periods(as_of="2026-03-31")
coverage = company.coverage(
    start="2025-01-01", end="2025-12-31", as_of="2026-03-31"
)
print(coverage.available, coverage.missing)

report = company.report(period="2025-Q4", as_of="2026-03-31")
balance = report.balance_sheet()
print(report.report_id, report.publication_date)
```

### Selecting one filing

`company.report(*, period=None, report_id=None, scope=None, filing="latest", as_of=None)`
returns a verified [Report](REPORT_API.md). It uses the same source as
`company.reports()` and raises an error if it cannot identify a single filing.

1. Apply any physical ID, nominal quarter, report scope and inclusive
   publication-day cutoff. A call-level scope overrides the Company default.
   A cutoff excludes unknown and later publication days.
2. With neither `period` nor `report_id`, choose the newest eligible nominal
   quarter. An unresolved quarter prevents reliable ordering. Use an explicit
   period or ID in that case.
3. Within the selected quarter, `filing="first"` selects the earliest
   publication day and `"latest"` selects the latest. A tie in another
   quarter does not block this selection. A missing publication day cannot
   order multiple versions. Multiple eligible scopes, tied winning days and
   competing interpretations raise `AmbiguousDataError`.

Use `company.reports()` to inspect versions. The single-report method
rejects `filing="all"`. A physical ID still has to satisfy the other filters
and cannot resolve conflicting metadata interpretations. An unavailable
requested quarter raises `CoverageError`. An unmatched physical ID or empty
implicit selection raises `DataUnavailableError`.

The returned object retains the selected bytes and metadata in memory.
Reading it again requires no live directory, database or connection.
Calling `company.report()` again rechecks the provider. Use individual
statement filters when report and table scopes differ.

### Inspecting nominal quarters

- `company.available_periods(*, start=None, end=None, scope=None, as_of=None)`
  returns a sorted tuple of distinct known quarters such as
  `("2025-Q3", "2025-Q4")`. An empty selection produces `()`.
- `company.coverage(*, start, end, scope=None, as_of=None)` requires two
  bounds and returns `PeriodCoverage`. Both methods accept Python dates
  and ISO date strings. They include the quarters containing the bounds,
  even when a bound falls before the quarter end.

For example, a range from 30 September to 1 October 2025 requests Q3 and Q4.
If a local archive has only a Q4 filing, `available` contains Q4 and
`missing` contains Q3. A valid empty range of filings returns all requested
quarters as missing. An unreadable source or conflicting interpretation
still raises an error. Both methods verify filing metadata without parsing
value cells. Multiple revisions count once. Comparative observations do
not fill gaps. Statement availability and complete revision history need
separate checks.

Automatic KAP discovery and offline cache snapshots cover the latest
listed quarter. For a bounded coverage query, older requested quarters
also appear in `unsupported`. Later quarters are missing. A window entirely
outside the latest listing requires no export download. Unpinned `as_of`
or `filing="first"` queries require a directory or explicit catalog.
A cached `report_id` can reopen a prior capture and check its publication
date. The existing `reports()` and statement methods retain their coverage
errors for unsupported ranges.

## Report listings and grouped statements

Use `reports()` and `statements()` with directories, explicit catalogs
and automatic KAP queries.

```python
import kapfinance as kf

company = kf.Company("ACSEL", data_path="FinancialTable")
reports = company.reports(period="2017-Q1", as_of="2017-05-02")
print(reports[["period", "publication_date", "scope", "report_id"]])

tables = company.statements(period="2017-Q1", as_of="2017-05-02", comparative=True)
balance = tables["balance_sheet"]
income = tables["income_statement"]
cash = tables["cash_flow"]
equity = tables["equity_statement"]
```

### Listing reports

`reports()` returns a DataFrame with one row per distinct visible physical
report. Repeated captures with the same interpretation collapse to one row.
Conflicting interpretations raise `AmbiguousDataError`. A listing verifies
source metadata without parsing statement values. The status
`metadata_extracted` does not guarantee that every statement can be read.
An unreadable candidate can still prevent a reliable listing.

| Fields | Meaning |
| --- | --- |
| `ticker`, `period`, `scope` | Requested ticker, nominal filing quarter and report-level scope. Individual tables may have different scopes. |
| `publication_date`, `publication_raw` | Resolved publication day and original text. |
| `candidate_disclosure_id`, `kap_disclosure_id` | Filename digits, including leading zeros, and a separate ID supported by verified authoritative evidence, when available. |
| `currency`, `scale` | Each field is populated only when all statement headers agree on it. Read individual observations for their units. |
| `status`, `issues`, `statement_roles` | Metadata status, report issues and original role sequence. |
| `report_id`, `document_sha256`, `source`, `source_location` | Physical report identity, digest, original locator and structured location. |
| `capture_id`, `metadata_execution_id`, `metadata_fingerprint` | Provenance of the selected capture and metadata interpretation. |

- By default, the listing retains all visible versions and scopes, including
  same-day ties. It respects the Company scope unless overridden. Use
  `filing="latest"` or `"first"` for one version per quarter and scope.
  An unresolved publication order raises `AmbiguousDataError`.
- Use `period`, `scope`, `as_of` and `report_id` to narrow the results.
  A cutoff excludes unknown and later publication days before version selection.
  Pass a chosen row's `report_id` to `statements()` to pin that physical version.
- For listings, `start` and `end` include the nominal quarters containing
  those dates. A bounded local listing can have gaps. Inspect
  `reports.attrs["period_coverage"].missing`. With no matches, a missing
  requested quarter raises `CoverageError`, otherwise the call raises
  `DataUnavailableError`.
- Automatic discovery covers only the latest publicly listed quarter.
  An unpinned request for `filing="all"`, `filing="first"` or `as_of`
  requires a local directory or explicit catalog. Offline automatic mode
  uses the saved discovery snapshot.

### Reading statements together

`statements()` accepts the common statement filters, including
`presentation="simple"` and `standardized=True`. It defaults to
`filing="latest"`. Each dictionary value is a DataFrame with the same
columns and coverage rules as its individual method. Date filters apply
to actual observation end dates. A request for an uncovered quarter fails
even if a comparative observation ends in that quarter.

Each call discovers candidates once and shares a verified source across
the requested parsers for each selected report. The call raises if a required
table fails. It also rejects mixed scopes or different sets of report IDs
across tables. Use individual methods to inspect tables separately.
Separate directory queries create fresh captures, so compare physical
`report_id` and `document_sha256` across calls.

### Income intervals and comprehensive income

Kapfinance supports `duration` on `income_statement()`
and `comprehensive_income_statement()`. The filing quarter and the
duration of a reported value are independent filters.

```python
company = kf.Company("THYAO", data_path="FinancialTable", scope="consolidated")
cumulative = company.income_statement(period="2025-Q2", duration="cumulative")
quarter = company.income_statement(period="2025-Q2", duration="three_month")
comprehensive = company.comprehensive_income_statement(
    period="2025-Q2", duration="three_month", comparative=True, standardized=True
)
```

| Duration | Selected observations |
| --- | --- |
| `"all"` (default) | Every reported interval allowed by the other filters. |
| `"cumulative"` | Ordinary income columns without a short-period label. The source establishes the start and end dates. |
| `"three_month"` | Columns explicitly headed `3 Months` with an inclusive three-month interval. |

Selection uses the original period evidence in each table. With
`comparative=True`, the filter applies separately to current and comparative
columns. For a three-month selection, the short interval must end on the
same day as its corresponding cumulative interval and fall within it when
both are present. Conflicting intervals raise `AmbiguousDataError`.

An ordinary Q1 column stays cumulative even when its dates span three
months. Kapfinance never subtracts two cumulative amounts to obtain a
quarter. Duration and section filters apply after filing selection, so
a missing column or section cannot promote an older revision. A missing
requested quarter raises `CoverageError`. An empty selection without
required quarter coverage raises `DataUnavailableError`. A blank cell in
an existing column retains its original status and missing amount.

`comprehensive_income_statement()` uses the source layout.

- A separate comprehensive income table supplies all its rows, including
  any reported profit or loss row. Its period headers, scope, currency,
  scale and source spans belong to that table.
- In a combined statement, the method returns only rows under the
  recognized `OTHER COMPREHENSIVE INCOME` section heading. An account
  label alone cannot establish a section. `income_statement()` continues
  to include the whole combined table. The two views therefore overlap.
  Avoid summing them together.

To request both views in one read, pass `include_comprehensive_income=True`
to `statements()`. The extra view becomes a required fifth result.
`income_duration` applies only to the income views. A combined physical
table is parsed once and both views retain the same source evidence.

```python
tables = company.statements(
    period="2025-Q2", income_duration="three_month", include_comprehensive_income=True
)
quarter = tables["income_statement"]
comprehensive = tables["comprehensive_income_statement"]
```

### Wide statements

Kapfinance accepts `presentation="wide"` on each
statement method and on `statements()`. The default remains `"full"`.
All filing, scope, cutoff, duration and coverage checks still apply.
The result is a pandas DataFrame with a MultiIndex on both axes.

```python
company = kf.Company("THYAO", data_path="FinancialTable", scope="consolidated")
wide = company.income_statement(
    period="2025-Q2", comparative=True, standardized=True, presentation="wide"
)
print(wide.columns.to_frame(index=False))
print(wide.index.get_level_values("account"))

# Keep the three-month columns for the current and comparative periods.
short = wide.loc[:, wide.columns.get_level_values("duration_label") == "3 Months"]
```

**Columns** are ordered by `period_end` and then `period_start`. The
remaining levels are `period_kind`, `period_relation` and `duration_label`.
A six-month cumulative value and a reported three-month value ending
on the same day occupy separate columns. An instant has no start date.
pandas can display absent index components as `NaN`.

**Rows** follow first appearance in the selected reports. Each row keeps
the `account` caption from the long view, `statement_role`, `source_row`,
`scope`, `currency` and `scale`. Changes of units or source layout can put
an account on a separate row. No amounts are converted, summed or filled.
Row keys describe source structure and do not establish economic
equivalence across periods.

- `source_row` uses the template row token, falling back to the physical
  ordinal. Typed rows identify their parent. Equity uses the offset within
  each period block to align repeated rows.
- Sections and banking qualifiers appear when present. Equity keeps
  `equity_row_kind`, `dimension_index`, the complete caption path in
  `dimension_path` and `is_subtotal`.
- `standardized=True` adds `account_id` and `mapping_status` to the index.
  Unmapped rows remain visible. Equal captions alone never establish that
  observations belong in the same cell.

**Cell evidence** is available in `wide.attrs["observations"]` by row
and column labels. Each entry contains the full observation plus
`source_row`. The matrix stores `Decimal` amounts or `None` in object
columns. A reported blank or unresolved value has an evidence entry.
A row and period combination absent from the source has no entry.

```python
row, column = wide.index[0], wide.columns[0]
fact = wide.attrs["observations"].get((row, column))
if fact is not None:
    print(fact["value_status"], fact["raw_amount"], fact["amount"])
    print(fact["report_id"], fact["document_sha256"], fact["value_span"])
```

The mapping describes the original result. Use labels from the displayed
axes after reordering. Keep the original DataFrame for evidence since
exports and pandas transformations may discard attributes or change
labels. Coverage remains in `attrs["period_coverage"]` and automatic
queries also keep `attrs["kap_coverage"]`.

Multiple versions of the same nominal quarter or competing observations
for a single coordinate raise `AmbiguousDataError`, even for equal or
blank amounts. Repeated comparative columns in different reports can
cause a collision. Select a `report_id`, narrow the period range or use
`presentation="full"` to inspect all observations.

## Local directory queries

Pass `data_path=` to `Company` to query original English KAP HTML exports
in a trusted local directory. Keep the
directory outside the checkout and avoid concurrent edits during a query.

```python
from pathlib import Path
import kapfinance as kf

root = Path("FinancialTable")
company = kf.Company("THYAO", data_path=root, scope="consolidated")
income = company.income_statement(period="2025-Q2", as_of="2025-08-05")
balance = company.balance_sheet(start="2025-01-01", end="2025-06-30")

# Select a candidate disclosure by its exact filename digits.
one = kf.Company("THYAO", data_path=root, disclosure="1472624")
cash = one.cash_flow(period="2025-Q2", presentation="simple")
```

Directory queries run offline even with the default `offline=False`. They
ignore `KAPFINANCE_CATALOG` and `KAPFINANCE_CACHE`. Combining `data_path`
with an explicit `catalog` or `cache_path` raises `ValueError`. Public KAP
`refresh()` is unavailable. No database or index file is written.

### Discovery and selection

Each query builds a fresh in-memory index of filenames under
the root. It skips links, nested junctions and unrecognized names. The
pattern is `GROUP_DISCLOSURE_YYYY_Q.xls`, with a numeric disclosure and a
single quarter digit from 1 through 4. For example, `TEST-A_0042_2025_4.xls`
matches the group `TEST-A` case-insensitively. Use the entire group and
preserve leading zeros in the optional `disclosure` string. These are
filename candidates. They do not authenticate issuer or disclosure identity.

- `period=` limits discovery to that nominal quarter. The report body must
  independently establish the same nominal year and quarter.
- Without a pin, `start` and `end` bound the filename search by the calendar
  quarters containing those dates. With `comparative=True`, later filings
  remain candidates. The usual inclusive observation filters then apply to
  actual statement dates. For non-calendar filings whose nominal quarter
  falls outside the search window, specify `period`, `disclosure` or `report_id`.
- A `report_id` identifies physical bytes and a report ordinal. Locating
  it can require hashing all files for the group. Supply `period` as well
  to narrow the search. A filename disclosure filter alone cannot pin bytes.
- Scope, publication cutoff and filing version are resolved from source
  metadata. All competing candidates in the selected window must be readable.
  Unsupported layouts and missing or conflicting body periods raise
  `UnsupportedStatementError`. A bad candidate cannot silently promote an
  older version. Narrow the selection to inspect a supported filing.

### Source lifetime

Each read has its own capture and metadata execution IDs. The returned
source locator, SHA-256 digest, original labels and byte spans refer to
the bytes read for that query. A later query sees added, replaced and
removed files. Detected changes during a read raise `DataUnavailableError`.
The directory cannot replay a removed version or prove that all historical
filings are present. Preserve the original files and use a private catalog
when durable replay is required.

### Historical general and holding reports

Kapfinance supports selected older reports with the original
`210000` balance sheet and `520000` cash flow roles. The exact sequence
of statement roles determines eligibility. A reporting year alone cannot
identify the layout. See the [supported sequences](ARCHIVE_VALIDATION.md#fourth-archive-adapter).

Historical balance and cash flow rows retain their source roles and return
`mapping_status="unmapped"` when standardization has no rule for them.
For an early equity grid without source column IDs, `column_dimension.source_index`
uses `physical:4` through `physical:51` for the one-based positions following
the three leading slots. Compare the complete header path before comparing
columns between reports. These positions are local to the individual grid.

## Existing local catalogs

Set `KAPFINANCE_CATALOG` to an existing Kapfinance catalog file, pass
`catalog=path`, or pass `catalog=[path1, path2]`. The supplied catalogs
are read-only and queries run offline. An explicit `cache_path=` selects the
automatic cache even when `KAPFINANCE_CATALOG` is set. Local catalog tickers
match the archived filename's report group exactly, ignoring case. Compound
groups require the full name.

Since 2.3.0, `catalog=` also accepts an open
[Catalog](CATALOG_API.md) or a sequence mixing catalog objects and paths.
`catalog.company("TEST")` and `Company("TEST", catalog=catalog)` use the same
offline selection rules. Repeated resolved paths are read once.

Statement replay from an explicit catalog requires the recorded parser
profile. If that profile is unavailable, the query raises
`UnsupportedStatementError`.

Kapfinance uses SQLite indexes for company, nominal quarter, report ID and
execution lookups. Existing schema v3 catalogs remain readable without
optional indexes. Explicit `catalog=` queries and offline cache reads never
install indexes. `Catalog.create()` creates indexes for a new database.
`Catalog.open()` keeps the existing layout in both modes. The company and
quarter index uses SQLite's JSON functions when available.

Use `period=` to narrow discovery to a filing quarter or `report_id=` to
select an exact physical report. Observation dates remain independent
of nominal quarters. A comparative column from a later filing can still
match an earlier date range. The query checks competing interpretations
before choosing a version.

Within one call, the parsers reuse the source bytes and statement layout
checked against the stored metadata execution. A subsequent call checks
the catalog again. This works independently of the public KAP discovery
refresh interval. Directory queries with `data_path=` continue to run
without SQLite.

Use KAP's detailed disclosure search to identify historical filings. Supply
the catalog files that contain the corresponding original reports. Keep every
filing version needed for a publication cutoff or version comparison.
[KAP detailed disclosure search](https://www.kap.org.tr/tr/bildirim-sorgu)

```python
import kapfinance as kf

company = kf.Company("THYAO", catalog=catalog_paths, scope="consolidated")

try:
    balance = company.balance_sheet(start="2025-01-01", end="2026-09-30")
except kf.CoverageError as error:
    print("Missing quarters", error.coverage.missing)

# Use only filings published through 4 August 2026.
point_in_time = company.balance_sheet(as_of="2026-08-04")

# Keep all Q2 filings and their comparative observations.
history = company.income_statement(
    period="2026-Q2", filing="all", comparative=True, standardized=True
)
history[["account", "account_id", "period_start", "period_end", "amount",
         "currency", "scale", "report_id"]]
```

Use the [public Catalog importer](CATALOG_API.md#creating-and-importing) to build a
private history. Keep the original filenames and bytes. Run the import in
the Python environment used for subsequent reads.

```python
import kapfinance as kf

catalog = kf.Catalog.create("private/history.sqlite3")
result = catalog.import_directory("FinancialTable")
for issue in result.issues:
    print(issue.path, issue.message)
company = catalog.company("THYAO")
```

For later reads pass `catalog="private/history.sqlite3"` to `Company`.
To import more reports, use `kf.Catalog.open("private/history.sqlite3",
read_only=False)`. For generic web exports without an archive report group,
lookup through `Company` requires
an existing verified cache entry. Since 2.3.0,
`catalog.report(report_id)` can open an admitted ungrouped filing directly.

The individual statement methods and `statements()` share these keyword
arguments. See [income intervals](#income-intervals-and-comprehensive-income)
for the additional income options.

| Argument | Behavior |
| --- | --- |
| `period` | Exact source-backed nominal filing quarter, for example `"2026-Q2"`. |
| `start`, `end` | Inclusive filters on each observation's actual `period_end`. Accept a Python `date` or `"YYYY-MM-DD"`. Within a relevant filing quarter, the range applies after version selection. |
| `scope` | `"consolidated"`, `"unconsolidated"`, or `"unknown"`. A statement-level selection overrides the company default. Without either selection, multiple matching scopes raise `AmbiguousDataError`. |
| `filing` | `"latest"` (default) or `"first"` by publication date per nominal quarter and scope. `"all"` keeps distinct physical filings. Use a directory or catalog for `"first"` and `"all"`. |
| `report_id` | Select one physical filing using its `report_id` from a previous result. Other filters still apply. |
| `as_of` | End-of-day cutoff on the source publication calendar using a Python `date` or `"YYYY-MM-DD"`. Filings with unknown or later publication dates are excluded before version selection. Supply a directory or catalog covering the required history. |
| `comparative` | Include comparative observations. By default only source headers marked current are returned. |
| `standardized` | Add canonical IDs, labels, mapping statuses, candidate IDs and registry provenance. |
| `presentation` | `"full"` (default) keeps the existing columns and dtypes. `"simple"` keeps one row per observation and puts source locators in the `source` column. [`"wide"`](#wide-statements) puts periods on columns. |

## Values and standardization

The `account` column shows filing labels as single-line text with whitespace
collapsed. `account_span` locates the original label in the source bytes.

Each row represents one physical value cell. Amounts are exact `Decimal`
values in the reported scale. Blank cells and unresolved amounts have
`amount=None`. Check `value_status` and `raw_amount` for blanks, conflicts and
unsupported literals. A reported zero stays zero. Currency and scale stay
missing where the reporting basis is unknown. Cumulative and short
intervals, banking qualifiers, and equity dimensions retain separate rows.
General income statements that include other comprehensive income in the
same physical role retain those rows and their section labels.

Registry 1.2.0 has 94 canonical accounts and 286 rules covering core accounts
in supported general, holding, conventional and participation banking,
insurance, and finance-company templates. Mappings are optional and partial.
Check `mapping_status` before comparing mapped accounts. Rows with
`unmapped`, `ambiguous`, or `conflicting` status retain their filing labels
and values. [Registry design](TAXONOMY_DESIGN.md)

The simple presentation preserves exact amounts, period and unit fields,
banking qualifiers, equity dimensions, and separate source rows even when
their account labels match. Its `source` field identifies the capture, original
document and value and account byte spans. Use the full view for physical
ordinals and complete mapping and context evidence.

```python
company = kf.Company("THYAO", scope="consolidated", offline=True)
cash = company.cash_flow(presentation="simple", standardized=True)
locator = cash.iloc[0]["source"]
print(locator.document_sha256, locator.value_span)
```

`document_sha256`, `capture_id`, `source_location`, `metadata_execution_id`
and the byte spans trace a value to the original catalog source. Repeated
captures of an identical admitted snapshot yield one filing in the query.

`DataUnavailableError` covers KAP access or cache errors and queries with no
matching observations. `AmbiguousDataError` indicates competing scope,
filing, snapshot or value-column candidates. Pass an explicit scope when
multiple scopes match. Use `filing="all"` to inspect same-day versions, then
select a `report_id` if needed.
`UnsupportedStatementError` covers incompatible exports, unsupported
structures and failed source replay.

`FinancialDataManager` remains available for legacy local file workflows. It
retains its existing methods, pivoted return shape and numeric coercion
behavior. Use `Company` for exact reported amounts and explicit missing
values. In particular, the legacy parser can misread numeric-only columns
after pandas converts their values to floats.
