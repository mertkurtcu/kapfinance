# Company API

`Company` reads previously admitted reports from a local Kapfinance SQLite
catalog. Set `KAPFINANCE_CATALOG` to the catalog file, pass `catalog=path`, or
pass `catalog=[path1, path2]` for a collection of catalog files. Opening a
catalog is read-only. The ticker is a case-insensitive exact match on the
archived filename's report group. Compound groups require the full name.

```python
import kapfinance as kf

company = kf.Company("thyao")  # uses KAPFINANCE_CATALOG

balance = company.balance_sheet()
income = company.income_statement()
cash = company.cash_flow()
equity = company.equity_statement()
```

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
| `filing` | `"latest"` (default) or `"first"` by publication date per nominal quarter and scope. `"all"` keeps all distinct physical filings. |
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

`DataUnavailableError` indicates an unavailable catalog or a query with no
matching observations. `AmbiguousDataError` indicates competing scope,
filing, snapshot or value-column candidates. Pass an explicit scope when
multiple scopes match. Use `filing="all"` to inspect same-day versions, then
select a `report_id` if needed.
`UnsupportedStatementError` indicates an unsupported structure or failed
source replay. The API reads catalogs admitted under the current local schema
and supported parser profiles. Issuer alias resolution, catalog creation and
acquisition are outside this increment.
