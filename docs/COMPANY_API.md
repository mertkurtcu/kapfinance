# Company API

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

Automatic acquisition covers the latest nominal quarter shown in the company's
public results by default. Use `period="2026-Q3"` to select a listed quarter.
`as_of` filters the listings by publication date before choosing the quarter.
Observation dates (`start` and `end`) filter the selected filings. This first
release reads the visible results and accepts up to four financial disclosures
per selected quarter. For broader historical queries, use a catalog covering
the desired history. `report_id=` can reopen a specific report version already
stored locally, including a version superseded by a later export.

```python
company = kf.Company("THYAO", cache_path="~/.cache/kapfinance/kap.sqlite3")
company.refresh(period="2026-Q3")
income = company.income_statement(period="2026-Q3", standardized=True)

offline = kf.Company("THYAO", cache_path="~/.cache/kapfinance/kap.sqlite3", offline=True)
income = offline.income_statement(period="2026-Q3", standardized=True)
```

Set `KAPFINANCE_CACHE` to a SQLite file path, or use `cache_path=` per instance.
The default is `kapfinance/kap.sqlite3` inside `LOCALAPPDATA` on Windows or
`XDG_CACHE_HOME` elsewhere, with `~/.cache` as the fallback. Keep the cache
outside Git. Online queries recheck KAP after 15 minutes. `refresh()` immediately
rechecks discovery and reacquires the latest listed quarter or the supplied
quarter. Network errors and incompatible exports raise a `CompanyError`
subclass. Offline mode reads the saved discovery and available captures without
checking their freshness.

KAP provides free access to public disclosures. The package follows links on
public pages for individual company lookups and spaces requests at least one
second apart per process. MKK directs high-volume access to its REST data
distribution service, which requires a Borsa İstanbul agreement, MKK IP
authorization and an API key. [KAP public access](https://www.kap.org.tr/tr/about/genel-bilgi)
[MKK REST service conditions](https://kap.org.tr/tr/api/about/content-file/8a019492945fbe080194b26d8bed4873)

## Existing local catalogs

Set `KAPFINANCE_CATALOG` to an existing Kapfinance catalog file, pass
`catalog=path`, or pass `catalog=[path1, path2]`. The supplied catalogs
are read-only and queries run offline. An explicit `cache_path=` selects the
automatic cache even when `KAPFINANCE_CATALOG` is set. Local catalog tickers
match the archived filename's report group exactly, ignoring case. Compound
groups require the full name.

For historical queries, set `catalog_paths` to the existing catalog files that
cover the periods you need. The same queries work with a single catalog that
contains those periods.

```python
import kapfinance as kf

company = kf.Company("THYAO", catalog=catalog_paths)

# Use only filings published through 4 August 2026.
point_in_time = company.balance_sheet(scope="consolidated", as_of="2026-08-04")

# Keep all Q2 filings and their comparative observations.
history = company.income_statement(
    period="2026-Q2", filing="all", comparative=True, standardized=True
)
history[["account", "account_id", "period_start", "period_end", "amount",
         "currency", "scale", "report_id"]]
```

All four methods accept the same keyword arguments.

| Argument | Behavior |
| --- | --- |
| `period` | Exact source-backed nominal filing quarter, for example `"2026-Q2"`. |
| `start`, `end` | Inclusive filters on each observation's actual `period_end`. Accept a Python `date` or `"YYYY-MM-DD"`. Within a relevant filing quarter, the range applies after version selection. |
| `scope` | `"consolidated"`, `"unconsolidated"`, or `"unknown"`. Omit when the result has one scope. |
| `filing` | `"latest"` (default) or `"first"` by publication date per nominal quarter and scope. `"all"` keeps distinct physical filings in local catalog mode and the current export of each listed disclosure in automatic mode. |
| `report_id` | Select one physical filing using its `report_id` from a previous result. Other filters still apply. |
| `as_of` | End-of-day cutoff on the source publication calendar using a Python `date` or `"YYYY-MM-DD"`. Filings with unknown or later publication dates are excluded before version selection. Use the source publication date for daily point-in-time queries. Intraday cutoffs are unsupported. |
| `comparative` | Include comparative observations. By default only source headers marked current are returned. |
| `standardized` | Add canonical IDs, labels, mapping statuses, candidate IDs and registry provenance. Original accounts stay in the `account` column. |

Each row represents one physical value cell. Amounts are exact `Decimal`
values in the reported scale. Missing values, including blanks, have
`amount=None`, with `value_status` distinguishing blanks from conflicting or
unsupported value literals. Currency and scale are missing where the reporting
basis is unknown. Cumulative and short intervals, banking qualifiers, and
equity dimension paths retain separate rows. Use the statement role, period,
dimensions, currency, scale and filing identity when comparing observations.
General income statements that carry OCI in the same physical role retain
those rows and their section labels.

`document_sha256`, `capture_id`, `source_location`, `metadata_execution_id`
and the byte spans trace a value to the original catalog source. Repeated
captures of an identical admitted snapshot yield one filing in the query.

`DataUnavailableError` covers KAP access or cache errors and queries with no
matching observations. `AmbiguousDataError` indicates competing scope,
filing, snapshot or value-column candidates. Pass an explicit scope when
multiple scopes match. Use `filing="all"` to inspect same-day versions, then
select a `report_id` if needed.
`as_of` also raises when the same KAP disclosure has multiple cached exports
with an ambiguous publication history. Supply an explicit `report_id` to query
those bytes. `UnsupportedStatementError` covers incompatible exports,
unsupported structures and failed source replay.
