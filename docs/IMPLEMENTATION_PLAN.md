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


## Phase 2A.3 approved hardening contract — 5 December 2026

The original plan above is historical. Phase 2A.2 is accepted at `4444c1a80d47e83664daabd6e592b9c5b026918d`: both push and PR workflows completed with 12/12 jobs each (24/24), Python 3.9–3.14 on Ubuntu 24.04 and Windows. Phase 2A.3 is approved for R1–R3 only; the implementation candidate below awaits final maintainer review and remote CI. The approved five-part key, physical digest, original tests, parser, public API, CI, dependency declarations, version 1.1.10 and MIT license are retained. No catalog or storage in this phase.

### R1: separate physical identity, key, evidence and interpretation

- Exact-byte SHA-256 identifies a physical document; `SourceReportRef.report_id` stays `sha256:<digest>:report:<ordinal>`. Neither changes with extraction or interpretation. `SourceLocation.location_key` retains original source namespace, kind, locator, occurrence and document digest; retrieval and evidence are not identity fields.
- `ReportMetadata.snapshot_key` remains `(report_id, schema_version, extractor_version, config_hash, evidence_revision)`; it identifies a logical extraction version, not necessarily a unique interpretation. `evidence_revision` remains SHA-256 of the ordered evidence tuple converted to canonical JSON; changes in evidence affect it, changes only in interpreted fields do not.
- `canonical_interpretation()` is UTF-8 JSON of an explicit domain envelope `{type: ReportMetadataInterpretation, version: 1, data: ...}` containing every dataclass field including report reference, version fields, evidence, evidence revision, issues, explicit nulls and normalized publication resolution, excluding only `interpretation_fingerprint`. Sort object keys, compact separators, unescaped Unicode, ISO date/time strings, enum values, ordered arrays, no NaN. `interpretation_fingerprint` is derived SHA-256 of that text, never supplied by constructor. It is validated on deserialization along with the independent evidence digest. These are integrity fingerprints, not signatures or proof of origin; an adversary can recalculate them.
- `assert_snapshot_compatible(existing, incoming)` is a pure guard for reuse of an existing key. Requires two exact ReportMetadata records sharing a key, raises ValueError on mismatched keys and SnapshotCollisionError (ValueError subclass) on same-key differing digests OR canonical payloads; identical payloads/digests are idempotent. No storage or implicit selection. The future catalog must call this guard before reusing an existing key, refuse overwrite, record the conflict and retain both inputs as diagnostic evidence. No last-write-wins; transaction/concurrency policy belongs to 2B.

### R2: verified field and URL evidence

`verified_kap_id`, `verified_issuer_id` and `SourceLocation.verified_url` are nullable. Non-null resolved values require printable, nonblank exact strings without whitespace. Leading zeros retained; no numeric conversion, trimming or normalization of the original evidence. Raw and candidate values remain separate and may be blank. For each non-null verified field, the record's evidence tuple must contain at least one Evidence with field equal to that attribute name, kind AUTHORITATIVE, status VERIFIED and original_literal exactly equal to the value; the set of all such authoritative/verified literals for the field must be exactly that value. Multiple agreeing items allowed. Conflicting/observed/assumed evidence may coexist without being discarded or automatically promoted. If authoritative verified claims disagree, a non-null selection is rejected; retain all evidence with resolved value None until an explicit reviewed resolution. Evidence is scoped to its owning record. A caller must attach the original locator and establish actual authority; structural checks do not authenticate KAP or any URL. `verified_correction_of` retains the earlier structural self-reference/type rule; authoritative correction relationship semantics remain an extraction responsibility.

URL policy: absolute HTTP or HTTPS URI only, no userinfo, ASCII URI syntax (internationalized names via punycode; non-ASCII path text percent-encoded), valid percent escapes, DNS hostname labels or IPv4/bracketed IPv6 literals, port absent or 1–65535. Reject relative paths, missing hosts, invalid numeric IPs/ports, zone-scoped IPv6, raw whitespace/control/backslashes, malformed authority and invalid path/query/fragment characters. Query and fragment permitted and retained verbatim. No normalization, reachability, DNS resolution, domain allowlist, certificate checks or network access. URL verification evidence follows the same exact field/value authority rule. SourceLocation evidence is an immutable tuple independent of location identity.

### R3: explicit publication-time resolution

`publication_raw` remains literal; `publication_local` is a naive datetime with fold=0; reporting dates and retrieval timestamps remain separate. `publication_timezone` is null or a syntactically valid named-zone label or canonical fixed offset `UTC` / `UTC+HH:MM` / `UTC-HH:MM` (hours 00–23, minutes 00–59, nonzero except UTC); requires explicit VERIFIED or ASSUMED provenance. No default from report origin. `PublicationTimeResolution` is a frozen record containing exact local time, timezone label, unique sorted integer offset seconds (0, 1 or 2 candidates, absolute offset <24 hours) and nonblank rules-source description. The resolution must match the metadata local time and timezone; fixed offsets must match their label. No implicit database lookup in constructor, JSON loading or canonical serialization.

`PublicationTimeResolution.from_fixed_offset` validates a fixed label without I/O. `from_zoneinfo(local, zone, rules_source=...)` uses a caller-loaded keyed `zoneinfo.ZoneInfo`: both folds are mapped to UTC and back, valid wall-time candidates deduplicated by offset. No valid candidate = nonexistent (gap); two = ambiguous (overlap); one = unique. No automatic fold selection: gaps/overlaps preserve local time, zone, provenance, candidates and raw evidence but cannot have normalized UTC. Caller may supply an already resolved record using explicit rule evidence; such named-zone offsets are attestations, not independently authenticated by the model. Extraction must establish trustworthy rules and record the version/source; unavailable rules must leave resolution/UTC unknown rather than invent offsets. Fixed offset attestations must obey their label. When `publication_utc` is supplied it must be aware zero-offset, exactly equal to local minus the unique offset, within representable datetime bounds; model normalizes to timezone.utc. No normalized UTC without resolution and explicit provenance. Unknown remains None. Assumed provenance is not verified authority, and later point-in-time query policy must explicitly distinguish them.

### Serialization, tests and boundaries

ReportMetadata and SourceLocation record envelope versions advance to 2 (new required integrity/linkage fields, not a change to package version or caller's schema_version). Old v1 envelopes for those two unreleased internal records fail closed; no implicit upgrade or invented verification. Other records retain v1; new PublicationTimeResolution uses v1. Canonical interpretation domain version is separately versioned. Existing physical and evidence digests are unchanged. Original metadata round-trip fixtures gain authority evidence and a caller-loaded timezone resolution to satisfy the stronger contract; full ordered-evidence assertion expands accordingly. Original `test_basic.py` and legacy characterization assertions remain byte-identical. Added 107 regression cases: 18 R1, 62 R2, 27 R3. All 154 source and installed-wheel cases passed in Linux Python 3.13.5; original 47 separately passed. Python 3.9 grammar check passed; candidate runtime matrix pending. See `PROJECT_STATUS.md` for environment and package results. R4 independent capture events deferred: never deduplicate capture events on location key alone. R5 inconsistent malformed nested JSON exception classes remains nonblocking debt. R6 socket monkeypatch is not a full OS network sandbox. F-001/F-002 unchanged. Final review, clean Windows reproduction and final 24/24 CI are required before acceptance; no Phase 2B or merge.

## Phase 2A.4 contract acceptance record — 5 December 2026

The approved R1–R3 amendment and internal v2 JSON contract were accepted by project management after Phase 2A.3: Windows clean Python 3.14.0 47/154/154 source/installed checks and 24/24 remote jobs at `6a26cb3f6e0c4d3dd7404cd12133a3eeae903aad`. Final review independently verified all job steps/logs, source contracts, original assertions, 22 relevant Git blobs, protected package files and local 47/154/154 tests. Additional collision, evidence, URL, timezone transition and range probes passed. No new model changes authorized or needed within reviewed scope. Prior candidate/pending language is historical. See PROJECT_STATUS.md for precise results, limitations and complete history.

The acceptance verdict is READY FOR MAINTAINER MERGE APPROVAL for this source revision. Final docs-only commit requires its own verification and CI; maintainer merge approval and actual merge remain pending. Preserve R4–R6, F-001/F-002 and source/authentication boundaries. The future catalog must own atomic same-key collision retention and independent capture-event IDs. Phase 2B handoff in ROADMAP.md is planning only; approve its design and acceptance gates after verified merge, before implementation.

## Approved Phase 2B.1 implementation — 5 December 2026

The earlier Phase 2A plan is historical; PR #1 merged at `9f51b0d9689fb1fc2ffae93f56ae128b8342b1e4`, final main CI 12/12. Phase 2B.0 accepted with amendments. Only 2B.1 is authorized on `feature/phase-2b-source-catalog`.

Add internal capture, diagnostics and source modules plus synthetic regression tests; preserve all existing 154 regression cases and protected model/parser/package files. CaptureEvent uses independently generated RFC 4122 variant UUID4, or explicit UUID4 for replay, complete SourceLocation, method, optional provenance reference and ordered capture evidence. Capture JSON v1 embeds SourceLocation v2 and Evidence v1 envelopes. Compare complete canonical sorted-key ASCII JSON, not a digest alone; different IDs are not replays. No import/first catalog acceptance timestamp is assigned. SourceLocation retains nullable actual retrieval time normalized to UTC under its existing contract. Persistent capture enforcement is deferred.

ingest_file reads trusted local regular files as bytes; ingest_bytes accepts exact immutable bytes with explicit SourceDescriptor, including opaque archive members. Preserve source evidence, namespace, name, locator and member occurrence; no report/format/metadata inference. IngestedSource holds raw bytes, SourceDocument and CaptureEvent (location is a property); validate hash, length and cross-record identity. Byte limits default to 64 MiB, configurable nonnegative integer below sys.maxsize; over-limit input fails without a document/capture or truncated hash. Missing/unreadable sources raise typed errors with available attempt context and original cause; empty bytes succeed with EMPTY_SOURCE diagnostic. No durable retention is claimed.

Acceptance requires independent baseline and full regression execution, identity/serialization probes, protected-file and dependency checks, offline wheel build/non-editable installation/installed tests outside checkout, Python runtime versus grammar distinction, patch replay and whitespace validation, review and remote 12+12 matrix jobs. No physical enumeration, HTML/metadata extraction, scoped companion, persistence, archive decompression, live acquisition, financial parsing, API expansion or release. Final maintainer acceptance and 2B.2 authorization are separate.

## Phase 2B.2B approved implementation gate (2026-12-05)

Continue from accepted feature HEAD 588150c4f82d8000259f2de9a6e7d010f9285a02 on the existing draft PR. Add formats.py, enumeration.py and a private bounded lexical helper; authored synthetic tests only in repository. Implement complete single-occurrence proof and both compatibility safeguards together. Strict v1 serialization is structural validity only; verify_source_interpretation must replay exact source under the actual profile. Use 8 MiB enumeration source cap, 100000 elements, depth 64, 32 outer tables, 256 evidence and diagnostic records each, 65536-byte tokens and 1000000 tokens; 64 MiB ingestion unchanged. No fallback or external loading. Verify 289 baseline plus all additions, 24 private samples and at least 48 independent import runs with equal within-document maps, actual Linux/Windows profiles, exact byte spans, dependency consistency, offline wheel, installed tests, node-ID audit, protected blobs, incremental replay and remote 24/24 CI. Private fixtures and evidence stay external. Stop at Phase 2B.2B candidate, pending separate management approval; no metadata, persistence, merge or release.

## Phase 2B.3B approved implementation gate — 6 December 2026

Preserve all 42 accepted blobs except approved documentation amendments; 470 accepted tests, package version 1.1.10, MIT, public API, pins and CI unchanged. Add only metadata.py, _metadata_evidence.py and four approved test modules. Five ordered stages: closure/contract docs; immutable records and structural tests; extractor together with source replay and guards; extended uncertainty/adversarial tests; actual verification and limitations. M01–M09 cover field-specific invariants, evidence ownership, diagnostics, strict JSON, resource limits, temporal/financial rules, independent comparison-v2, package verification and maintainer integration. No private fixtures in repository. Final artifact admission does not waive pinned environment, Windows, CI or separate commit approval.
