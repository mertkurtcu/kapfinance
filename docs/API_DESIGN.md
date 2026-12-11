# Kapfinance — Public API design

The [Company API reference](COMPANY_API.md) documents the implemented
interface, including Phase 5 acquisition and offline use. The proposals below
record earlier planning.

29 November 2026 | Proposal only; code examples are illustrative, not executable against v1.1.10. Preserve existing entry point while introducing a lossless canonical API.

## 1. Primary workflow

```python
from kapfinance import Archive, parse_report, FinancialDataManager

archive = Archive.from_directory("./FinancialTables")
reports = archive.list_reports(symbol="ASELS")
report = parse_report("./FinancialTables/ASELS_1688432_2026_3.xls")
observations = report.observations
frame = report.to_dataframe()  # long-form, not a lossy wide pivot
```

Proposed `Archive.from_directory(path: str | Path, *, cache_dir: Path | None = None) -> Archive`: recursively catalog files, no implicit network. `list_reports(*, symbol=None, issuer_id=None, start=None, end=None, scope=None) -> list[ReportSummary]`: metadata manifest, filters nominal report period only when documented; unresolved symbols raise ambiguity. `parse_report(source: str | Path | SourceDocument, *, strict=True) -> ParsedReport`: bytes/metadata/observations/issues. Use existing type-compatible Python 3.9 syntax (`Union` or postponed annotations) in implementation as needed. `ParsedReport.to_dataframe(*, include_raw=True) -> DataFrame`: all facts and provenance, Decimal/object values by default; optional explicit conversion for analysis, no automatic float conversion. DataFrame columns described in `DATA_DICTIONARY.md`.

## 2. Query and selection

```python
facts = archive.observations(
    symbol="ASELS",
    statement="balance_sheet",
    period_end="2025-12-31",
    scope="consolidated",
    column_role="any",
    versions="all",
)
```

`Archive.observations(...) -> ObservationResult` contains facts and issues. Filters: `symbol` or `issuer_id` (mutually exclusive), statement, start/end of observation period, `period_end`, context kind, duration classification, column role (current/comparative/any), scope (consolidated/separate/unknown/any), dimensions, unit, `as_of`, `versions` (all/latest_eligible), taxonomy version (optional). Defaults `versions="all"`, column_role and scope any. Stable deterministic ordering by source publication (known), report ID, statement/row/cell; unknown dates not treated as earliest. No selection by filename period alone. Return empty typed result if a valid filter has no observations; raise on ambiguous alias or invalid selector. Expose `issues`, `coverage` and `to_dataframe()`.

Point-in-time query (proposed):

```python
from datetime import datetime, timezone
facts = archive.observations(
    symbol="ASELS", statement="balance_sheet",
    period_end="2025-12-31", scope="consolidated",
    as_of=datetime(2026, 3, 1, tzinfo=timezone.utc),
    versions="all",
)
```

As-of only includes publication timestamps resolved with verified timezone or documented caller policy. Exclude unknown publication dates with explicit issue (strict mode raises if relevant eligibility cannot be determined). Never use ingestion date as publication proxy. ASELS annual filing published February 2026 is eligible in principle; October 2026 comparative is not, subject to resolved timezone. `latest_eligible` groups only comparable logical contexts with verified account identity; tied, conflicting or uncertain contexts require explicit disambiguation. `latest` does not imply correction. Choosing original current vs later comparative is explicit. No default preference for consolidated or latest values in canonical queries.

## 3. Explicit views

```python
wide = facts.to_wide(
    index="period_end", columns="standard_account_id",
    value="normalized_value", on_conflict="raise",
)
```

Wide view requires one comparable observation per output cell; incompatible currency, scale basis, scope, unit, duration, dimensions or versions cause explicit error. Unmapped IDs require raw-identity column selection or explicit exclusion with counts; no aggregation by display label. Do not drop all-null facts from canonical long table. User may intentionally narrow query. Directly reported quarter values use exact source date bounds; derived quarters are not part of first release. No implicit scale or inflation adjustment.

## 4. Compatibility strategy

Existing supported import and call signatures retained:

```python
from kapfinance import FinancialDataManager
manager = FinancialDataManager("./FinancialTables")
manager.list_available_tickers()
manager.get_balance_sheet("ASELS", start="2024_01", end="2026_03")
manager.get_income_statement("ASELS")
manager.get_comprehensive_income_statement("ASELS")
manager.get_cash_flow("ASELS")
```

Four `load_*_data` methods remain available initially. Preserve familiar DataFrame shape and `None` on genuine no-data for legacy getters where safe. Normalize ticker casing and period token conventions without silently mapping old month-like labels to quarter semantics; document accepted input and raise on ambiguity. Legacy `list_available_tickers` historically returns report-group strings; preserve those by default until a versioned policy defines alias behavior. New catalog distinguishes groups and security symbols. Public cache attributes are observable in v1.1.10; inventory user dependencies before deprecating them.

Legacy shape is incompatible with multiple versions/scope/duplicate labels. Proposed approach: use safe unique current-period values only when exactly one comparable context per output cell, otherwise raise `AmbiguousObservationError` with guidance to canonical query. Do not preserve `aggfunc='first'` as a correctness guarantee. Changing ambiguity behavior may be breaking; document migration, test against real fixtures and release under appropriate SemVer after approval. Any optional legacy unsafe behavior requires explicit approval and prominent warnings, not default.

## 5. Errors and diagnostics

| Proposed exception | Trigger |
|---|---|
| `SourceNotFoundError` | Missing/unreadable path |
| `UnsupportedReportError` | Unsupported media/role |
| `ReportParseError` | Structural failure or inconsistent metadata in strict mode |
| `AmbiguousSymbolError` | Multiple candidate securities/issuer groups |
| `InvalidPeriodError` | Invalid or ambiguous period format |
| `AmbiguousObservationError` | Nonunique pivot/version selection |
| `UnresolvedUnitError` | Request requires normalized amount but unit unknown |
| `ValidationError` | Material validation failure under strict policy |

Result statuses distinguish no data, partial, unsupported and invalid; `strict=False` returns explicit partial diagnostics where feasible. No root logger configuration. Use English docstrings and type hints. Provide structured issue codes, locator and remediation; no hidden exception suppression.

## 6. Earlier acquisition proposal

A future `Client` could discover disclosures and fetch original report bytes into `Archive`, subject to KAP authorization, terms, rate limits and reliable endpoints. Separate acquisition from parser; offline parse remains independent. No new database or runtime dependency proposed now. API naming, return types and strict defaults are subject to approval and characterization testing before implementation.

Phase 5 uses `Company` for low-volume public acquisition and stores the
downloaded exports in an internal SQLite cache. The public catalog design
remains a proposal.
