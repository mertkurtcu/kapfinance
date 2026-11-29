# Phase 2A — Test foundation and immutable source metadata

29 November 2026 | Proposed; approval required. Reviewed GitHub revision `9d8a0e0a32a0e57cbd9d6cb2439a23fb338c493d`. All eight docs and all ten non-docs blobs match local audit artifacts. GitHub reads succeeded; branch creation and contents update both returned HTTP 403. No remote changes made.

## Review decisions

- Physical document identity is SHA-256 of exact bytes; report reference is document digest plus zero-based source report ordinal. Do not infer official KAP disclosure ID from filename. Different byte versions sharing candidate ID remain separate. Do not assign ordinal zero to an unconfirmed multi-report document.
- Locations are independent of content identity: source namespace, locator kind, original locator, member occurrence, document hash. Repeated captures are separate evidence events. Detect exact content duplicates without deleting locations.
- Metadata snapshots are immutable interpretations keyed by report reference, schema/extractor/configuration version and evidence revision. Distinguish physical identity from semantic comparison keys. Unknown values remain null or explicit unknown status; no monetary defaults.
- Preserve report group distinct from issuer and security; observed alias coverage is not proof of legal or temporal validity. Official taxonomy namespace/QName requires verified evidence; role/row tokens remain provisional.
- Separate nominal fiscal period, observation dates, publication, retrieval and inflation measurement basis. Q1 can satisfy both quarter and YTD classifications without duplicating a cell. Annual is not Q4. Unknown dimension set differs from known empty set. No implicit quarter derivation.
- Scope, currency, scale and unit are statement/observation scoped; report summary only if consistent. Later comparative does not prove restatement or correction; unknown IAS 29 basis blocks cross-basis arithmetic. Never scale EPS as ordinary currency.
- Publication local time remains naive; UTC only with explicit verified or assumed timezone provenance. Date-only as-of cutoff policy and tied/conflicting versions require later explicit design. Unknown publication eligibility cannot silently enter a point-in-time result.
- Freeze legacy exports, signatures, caches and observable behavior in 2A. Correcting unsafe pivots or lowercase ticker defect later requires compatibility review. No new runtime dependencies, database, acquisition, cache persistence or parser replacement. MIT unchanged.

## Internal model contract (proposal)

Use Python 3.9-compatible frozen dataclasses with deeply immutable tuple fields, enums, hashlib, datetime, json; no slots=True or required Python 3.10 syntax. Constructors perform validation, no implicit I/O.

| Record | Fields and invariants |
|---|---|
| SourceDocument | sha256 (64 lowercase hex), size_bytes (nonnegative), detected_media_type (unknown allowed); exact raw bytes hashed before decoding. |
| SourceLocation | document_sha256, source_namespace, locator_kind, original_locator, original_name, optional member_occurrence, verified URL, optional actual aware retrieved_at; location key excludes capture time, capture events separate. |
| SourceReportRef | document_sha256, source_report_ordinal (nonnegative); ID `sha256:<digest>:report:<ordinal>`. |
| ReportMetadata | report_ref, schema_version, extractor_version, config_hash, evidence_revision, filename_report_group, candidate filename disclosure ID (string), verified KAP ID, raw issuer name and optional verified issuer ID, nominal fiscal year/quarter, fiscal start/end, publication_raw/local/timezone/UTC, scope/raw scope, language, disclosure_type_raw, optional verified correction relationship, evidence and issues tuples. Nullable unless required for identity; quarter 1–4 if known; dates ordered. |
| Evidence | field, kind (filename/body/authoritative/explicit assumption), original literal, locator, resolution status. Preserve conflicts instead of overwriting. |

Serialize versioned JSON with explicit nulls, stable enum strings and ISO dates/times; deterministic ordering and round-trip tests. Evidence revision must change when evidence changes; digest never computed from serialized metadata. Defer actual HTML extraction and manifest storage to 2B. No invented official identities or timezone.

## Reproducible baseline

Executed against ZIP files whose Git blob hashes match pinned GitHub source. Linux x86_64, Python 3.13.5; existing environment, not clean venv. No tracked files edited.

```sh
git clone https://github.com/mertkurtcu/kapfinance.git
cd kapfinance
git checkout 9d8a0e0a32a0e57cbd9d6cb2439a23fb338c493d
python -m venv .venv
# activate venv for your platform
python -m pip install -r requirements-baseline.txt
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q -p no:cacheprovider
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=kapfinance python -m pytest -q -p no:cacheprovider
python -m pip wheel --no-deps --no-build-isolation --no-index -w dist .
```

PowerShell: set `$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'` and temporarily `$env:PYTHONPATH='kapfinance'` for second test only; remove afterward. Baseline requirements companion is a proposed reconstruction of observed installed versions, not an executed clean environment lock. For wheel smoke, install using `python -m pip install --no-deps --no-index --target <temporary-directory> <wheel>` and import from that target outside checkout. Use existing dependencies on sys.path for smoke.

| Executed check | Result |
|---|---|
| Normal pytest | Exit 2: import error in tests/test_basic.py |
| Temporary PYTHONPATH | Exit 1: 2 passed (list_tickers/read_error), 2 failed (balance_sheet_loading/scale_detection) |
| Wheel build | Exit 0; kapfinance-1.1.10-py3-none-any.whl |
| Install to temporary target and import outside checkout | Passed; version 1.1.10, __all__ = FinancialDataManager; empty directory returns [] and None |
| Synthetic corrected heading probes | 1234.0 and 5000000.0, expected; lowercase getter returned None, known defect |

No actual full-archive parse, clean virtual environment, Python 3.9/3.14 or Windows test performed. Synthetic probes do not establish financial correctness. Existing fixture omissions explain failure to reach intended assertions; keep original assertions.

## Proposed changes after approval

| File | Change |
|---|---|
| tests/test_basic.py | Public import; correct statement headings and explicit scale fixtures, retain original four cases. |
| tests/test_legacy_api.py | Characterize signatures, four getters/loaders, four cache attributes, period labels, groups, no-data, uppercase and known lowercase defect. |
| requirements-dev.txt | Development-only reproducibility pins, platform/version conditional tooling as necessary. |
| kapfinance/models.py | Internal immutable types and validation, deterministic digest/report identity. |
| tests/test_source_metadata.py | Synthetic byte and metadata regression suite. |
| .github/workflows/tests.yml | Offline tests and wheel smoke on Linux/Windows, initially verified Python 3.13; expand matrix to declared minimum and current versions with compatible dev pins. |
| docs/PROJECT_STATUS.md | Record actual implementation/test results and next gate. |

Do not edit financial_data_manager.py, __init__.py, LICENSE, requirements.txt or runtime dependency metadata in 2A. Existing pyproject URLs use obsolete hyphenated repo path; fix separately as packaging maintenance after approval. No raw KAP fixtures until redistribution rights established.

## Regression tests and acceptance

- Exact SHA-256 vectors empty bytes and abc; newline/BOM changes digest; same bytes different locations preserve both; same filename different bytes and same candidate disclosure ID different bytes remain distinct; duplicate member occurrences distinct.
- Reject malformed digest, negative size/ordinal, invalid quarter/date bounds; deep immutability including evidence; leading-zero IDs preserved; absent metadata stays null; candidate and verified IDs distinct; conflicting evidence retained; unknown scope remains unknown.
- Publication without timezone has no UTC; resolved/assumed provenance distinguishable; retrieval not publication; deterministic serialization round trip; evidence revision changes snapshot, not report identity. Unsupported/multi-report structures must not get misleading identities (actual detection deferred to 2B).
- Normal pytest passes without workaround; original four test intentions retained; legacy signatures/exports/attributes unchanged; no parser/source implementation changes except new internal models; MIT and runtime requirements unchanged; new tests pass; wheel build/install/import outside source tree; record CI and environment; no raw report redistribution. Do not use skip/xfail solely to hide failures.
- Later 2B/2C validate actual ASELS, AKBNK, AGESA files against independent source values, metadata, scale, scope, and publication provenance. No claim these tests were executed in 2A.

## Proposed commits (not made)

1. `test: repair baseline imports and statement fixtures`
2. `test: characterize legacy API and pin development tooling`
3. `feat: add immutable source and report metadata models`
4. `ci: verify offline tests and installed package smoke checks`
5. `docs: record phase 2A validation and next gate`

Approval gate: approve this plan and metadata contracts before modifying tests, source or CI. Phase 2B metadata extraction, 2C general statements, 2D banking, 2E insurance, 2F equity dimensions, 2G full archive validation. Later taxonomy and API policy remain separately gated.
