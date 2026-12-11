# Company API

Kapfinance 2.1.0 supports Python 3.9 and newer.

`Company` acquires source-backed statements on the first query. It identifies
the ticker in KAP's BIST directory, finds the company's financial disclosures
and reads the English Excel export linked on each selected filing. All four
statement methods share the local SQLite cache.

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

Use an existing catalog covering the requested history for older quarters,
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

## Existing local catalogs

Set `KAPFINANCE_CATALOG` to an existing Kapfinance catalog file, pass
`catalog=path`, or pass `catalog=[path1, path2]`. The supplied catalogs
are read-only and queries run offline. An explicit `cache_path=` selects the
automatic cache even when `KAPFINANCE_CATALOG` is set. Local catalog tickers
match the archived filename's report group exactly, ignoring case. Compound
groups require the full name.

Statement replay from an explicit catalog requires the recorded parser
profile. If that profile is unavailable, the query raises
`UnsupportedStatementError`.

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

For original KAP archive members with filenames such as
`THYAO_1598897_2026_1.xls`, a maintainer can admit individually selected
local reports with the internal catalog tools. Use a separate private SQLite
file and keep the original filename and bytes. Run the import in the Python
environment used for subsequent reads.

```python
from uuid import uuid4

from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.enumeration import Status, _REMEDIATION_CONFIG, enumerate_source
from kapfinance.metadata import extract_metadata
from kapfinance.source import ingest_file

catalog = SQLiteCatalog("/private/history.sqlite3")
for path in original_archive_members:
    source = ingest_file(path, source_namespace="local-kap-archive")
    enumeration = enumerate_source(source, config=_REMEDIATION_CONFIG)
    if enumeration.interpretation.status is not Status.COMPLETE:
        raise ValueError(f"Unsupported report layout in {path}")
    metadata = extract_metadata(source, enumeration.interpretation)
    if metadata.interpretation is None:
        raise ValueError(f"Unresolved report metadata in {path}")
    catalog.store_source(source)
    catalog.store_enumeration(uuid4(), enumeration)
    catalog.store_metadata(uuid4(), metadata)
```

Then pass `catalog="/private/history.sqlite3"` to `Company`. Generic web
exports without an archive report group require an existing verified cache
entry for lookup by report ID.

All four methods accept the same keyword arguments.

| Argument | Behavior |
| --- | --- |
| `period` | Exact source-backed nominal filing quarter, for example `"2026-Q2"`. |
| `start`, `end` | Inclusive filters on each observation's actual `period_end`. Accept a Python `date` or `"YYYY-MM-DD"`. Within a relevant filing quarter, the range applies after version selection. |
| `scope` | `"consolidated"`, `"unconsolidated"`, or `"unknown"`. A statement-level selection overrides the company default. Without either selection, multiple matching scopes raise `AmbiguousDataError`. |
| `filing` | `"latest"` (default) or `"first"` by publication date per nominal quarter and scope. `"all"` keeps distinct physical filings. Use a local catalog for `"first"` and `"all"`. |
| `report_id` | Select one physical filing using its `report_id` from a previous result. Other filters still apply. |
| `as_of` | End-of-day cutoff on the source publication calendar using a Python `date` or `"YYYY-MM-DD"`. Filings with unknown or later publication dates are excluded before version selection. Supply a local catalog for daily point-in-time queries. |
| `comparative` | Include comparative observations. By default only source headers marked current are returned. |
| `standardized` | Add canonical IDs, labels, mapping statuses, candidate IDs and registry provenance. |
| `presentation` | `"full"` (default) keeps the existing columns and dtypes. `"simple"` keeps one row per observation and puts source locators in the `source` column. |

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
