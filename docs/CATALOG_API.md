# Catalog API

Kapfinance 2.3.0 introduces `Catalog` for importing, querying, auditing
and backing up local KAP filings. Use a trusted local filesystem.
Keep original reports and private catalogs outside Git.
All operations are offline. Queries always use read-only connections.

## From a catalog to one filing

This example assumes a catalog containing the TEST group with a consolidated
2025 Q4 filing published by 31 March 2026.

```python
import kapfinance as kf

catalog = kf.Catalog.open("private/history.sqlite3")
print(catalog.tickers())
company = catalog.company("TEST", scope="consolidated")
print(company.available_periods())
history = catalog.reports(ticker="TEST", period="2025-Q4", scope="consolidated")
report = company.report(period="2025-Q4", as_of="2026-03-31")
pinned = catalog.report(report.report_id)
assert pinned.metadata_fingerprint == report.metadata_fingerprint
balance = pinned.balance_sheet()
```

## Creating and importing

Use an existing private parent directory. The example assumes a new
database name and a supported local report in the archive.

```python
import kapfinance as kf

catalog = kf.Catalog.create("private/local.sqlite3")
one = catalog.import_file("FinancialTable/TEST_0042_2025_4.xls")
if one.imported or one.unchanged:
    report = catalog.report(one.items[0].report_id)
    print(report.period, report.capture_id)

writer = kf.Catalog.open("private/local.sqlite3", read_only=False)
batch = writer.import_directory("FinancialTable")
print(batch.discovered, batch.imported, batch.unchanged)
for issue in batch.issues:
    print(issue.path, issue.status, issue.code, issue.message)
```

`Catalog.create(path)` initializes a new schema v3 catalog in the target
directory and publishes it exclusively. An existing destination raises
`FileExistsError`, including an empty file. The returned object permits
imports. To resume, explicitly open the existing catalog with
`read_only=False`. Neither opening nor importing creates a missing database.
Imports through a read-only handle and failures to initialize a writer
raise `CatalogWriteError`.

`import_file(path)` reads a single regular local file, including a saved
KAP web export. `import_directory(path)` recursively visits regular
`.xls` files in stable order, ignoring extension case. It skips links,
Windows junctions and unrelated files. Use trusted paths without concurrent
edits. The importer checks for file changes around the binary read.
The original filename and bytes are preserved. When the case-sensitive
metadata has no group token, discovery applies the local archive filename
grammar to the recorded original name. This supports mixed-case extensions
without rewriting a snapshot. In that case `report.ticker` can be known
while `report.metadata.filename_report_group` remains missing. Older
readers can still load that metadata but may omit the group from discovery.

Both calls return an immutable `ImportResult`. Its `items` tuple contains
one `ImportItem` per input. `discovered` counts these outcomes, including
directory access failures. The five status counts sum to `discovered`.

| Count | Meaning |
| --- | --- |
| `imported` | New verified capture and executions committed. |
| `unchanged` | Same location, exact bytes and matching verified interpretations. The previous execution is reused. |
| `unsupported` | Empty, over the size limit, unsupported layout or missing or contradictory filing period. |
| `conflicting` | A source or interpretation collision was rejected. The catalog retains the rejected evidence separately. |
| `failed` | The input could not be read, verified or stored. Inspect the issue before retrying. |

Each item includes `path`, `status` and, when available, `report_id`,
`capture_id` and `metadata_execution_id`. The `issues` tuple contains the
last three categories with a diagnostic `code` and `message`. An issue
can identify a rejected capture. Only successful items have an admitted
metadata execution ID.

The importer processes one source payload at a time. Each file has a
separate transaction for the source, enumeration and metadata. A failed
file leaves no partial admission. Earlier successes survive an interruption
and can be reused by rerunning the import. Ordinary file errors are
reported per input and the walk continues. A change at the same path
creates another version. Identical bytes at different paths retain their
own captures and share the stored document. Different filenames can yield
competing interpretations of one physical ID. Inspect the relevant company
group before choosing a filing.

## Inspection and backups

Both read-only and writable handles support these operations. The example
assumes an existing catalog and a fresh backup filename in a private
directory. The backup contains the original financial reports.

```python
import kapfinance as kf

catalog = kf.Catalog.open("private/history.sqlite3")
overview = catalog.summary()
print(overview.documents, overview.captures, overview.reports)
print(overview.tickers, overview.periods)

checked = catalog.audit()
print(checked.ambiguous_reports, checked.conflicts)
backup = catalog.backup("private/history-backup.sqlite3")
print(backup.path, backup.read_only)
```

### Collection statistics

`summary()` returns an immutable `CatalogSummary` from one read transaction.
It uses aggregate queries and metadata discovery. It does not transfer
source blobs into Python, verify their contents or parse statement values.
Use `audit()` when you need verified counts.

| Field | Meaning |
| --- | --- |
| `schema_version` | SQLite catalog schema version. |
| `documents`, `source_bytes` | Unique admitted source documents and their total byte length, excluding rejection evidence. |
| `captures` | Admitted capture events. Several locations can share a document. |
| `reports` | Distinct physical report IDs with stored metadata. Revisions with different bytes count separately. |
| `ambiguous_reports` | Physical IDs with multiple stored metadata interpretations across all groups. |
| `tickers`, `periods` | Sorted tuples of distinct archive groups and known nominal quarters. Missing fields are omitted independently. Use `company.coverage()` for company-specific gaps. |
| `enumeration_interpretations`, `metadata_interpretations` | Stored interpretations for each stage. |
| `enumeration_runs`, `metadata_runs` | Execution counts, including retained failed attempts where applicable. |
| `external_documents` | Admitted portable proofs. |
| `source_conflicts`, `interpretation_conflicts`, `external_conflicts` | Rejection evidence counts by table. `conflicts` sums the three counts. One rejected input can leave multiple evidence rows. |

### Integrity checks

`audit()` returns a `CatalogSummary` from the same snapshot that passed
validation. It checks SQLite integrity and foreign keys, source hashes and
captures, interpretation and execution bindings, original byte spans,
physical statement mappings, rejection records, portable proofs and
append-only triggers. It also checks for documents without captures and
interpretations without executions. A valid historical revision, retained
conflict or ambiguous report can coexist with a successful audit.

An integrity failure raises `CatalogIntegrityError`, a subclass of
`DataUnavailableError`. The audit stops at the first failed check and
never repairs data. It reads the complete stored collection. It does not
rerun statement parsers, certify financial correctness or establish
whether a source archive contains every publication.

### Verified backups

`backup(destination)` uses the SQLite backup API to capture committed
data, including committed changes in a write-ahead log. It audits a
standalone copy in a temporary directory beside the target and publishes
only a successful copy. It returns a read-only `Catalog` for the new file.
The source remains independent of the copy. Concurrent imports may make
a later source summary differ from the backup.

Use an existing directory and a new local filename. An occupied target,
symbolic link or conflicting SQLite sidecar raises `FileExistsError`.
A destination write failure raises `CatalogWriteError`. Opening and
verifying an unindexed schema v3 backup leaves its optional indexes absent.

Catalogs containing externally admitted portable proofs require independently
trusted manifest digests. Pass `trusted_manifests=[digest]` to each
`audit()` or `backup(...)` call that needs them. Use lowercase SHA-256
hex digests from a trusted source. The reader never grants trust to a
manifest based on its presence in the database. Missing trust raises
`DataUnavailableError`. Catalogs built from local XLS imports require no
manifest argument.

## Access and discovery

- `Catalog.open(path, read_only=True)` accepts a string or `pathlib.Path`.
  It checks the application ID, schema version and required tables. Both
  indexed and unindexed schema v3 catalogs are supported. Opening a catalog
  performs no migration, index installation or full integrity audit.
- `catalog.path` is the resolved local path and `catalog.read_only` defaults
  to true on open. Queries use short-lived SQLite connections.
  There is no connection to close. Later queries can see later admissions.
- `catalog.tickers()` returns a sorted tuple of distinct uppercase archive
  filename groups. Compound groups stay intact. This metadata lookup skips
  entries without a group and does not load or verify the original bytes.
  A listed group alone establishes neither issuer identity nor coverage.
- `catalog.company(ticker, scope=None)` is equivalent to
  `kf.Company(ticker, catalog=catalog, scope=scope)`. Scope is keyword-only.
  The company uses this catalog exclusively. To combine sources pass
  `catalog=[catalog, other_path]` to `Company`. Duplicate resolved paths
  are read once. Explicit catalogs cannot be combined with `data_path` or
  `cache_path` and do not support `refresh()`.

## Selection and verification

`catalog.reports(ticker, ...)` delegates to
[Company.reports](COMPANY_API.md). The keyword filters are `start`, `end`,
`period`, `scope`, `filing`, `report_id` and `as_of`. The default lists
all eligible versions. The result retains the same provenance columns and
period coverage as a path-based query. For a historical selection, apply
`as_of` when choosing the filing. It excludes later and undated publications.

`catalog.report(report_id)` takes an exact physical ID. It looks across
the entire catalog without applying a company, period or date filter.
It checks the admitted interpretation and its source bindings before returning
a detached [Report](REPORT_API.md). A unique ungrouped filing can be opened
by ID with `ticker=None`. The API never guesses a ticker from an issuer name.
The report retains its verified bytes, capture and metadata execution after
the catalog changes or becomes unavailable. Statement values are parsed
on demand with the recorded parser profile.

Invalid arguments raise `ValueError`. An unavailable or
incompatible catalog, unknown ID or failed source integrity check raises
`DataUnavailableError`. An uncovered requested quarter raises `CoverageError`.
Competing interpretations of one ID raise `AmbiguousDataError`, including
across filename groups. An unavailable parser profile raises
`UnsupportedStatementError`. Explicit catalog reads never switch to
automatic KAP discovery or replay under a different profile.
