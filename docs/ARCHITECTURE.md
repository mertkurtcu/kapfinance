# Kapfinance — Proposed software architecture

29 November 2026 | Broader design proposal; Phase 2A accepted and merged, Phase 2B.0 approved with amendments and only 2B.1 authorized (see latest addendum). Basis: `PROJECT_AUDIT.md` and `FINANCIAL_REPORT_SPECIFICATION.md`.

## 1. Design principles and boundaries

Start from the v1.1.10 package, not a rewrite. Keep `FinancialDataManager` as a compatibility façade. Local files remain the first-class input; acquisition later. Separate immutable source, lossless parsed observations, and optional standardized views. No valuation, market prices, ratios, macro data or portfolio features. No database required for the initial release. Prefer explicit uncertainty over guessed values. No network on import, no implicit downloading during local queries.

## 2. Proposed package organization

```text
kapfinance/
  __init__.py                 # curated stable exports
  financial_data_manager.py   # existing public compatibility façade
  catalog.py                  # manifest, discovery, issuer/security resolution
  models.py                   # immutable dataclasses, enums, periods and facts
  parser/
    __init__.py               # parse_report entry point and dispatch
    html.py                   # safe DOM, source cell extraction, header grid
    metadata.py               # publication, filename and section metadata
    numbers.py                # locale, unit, Decimal and status
    sections.py               # role/title resolution and context
    general.py                # general statement-specific rules
    banking.py                # banking context rules
    insurance.py              # insurance context rules
    equity.py                 # dimensional grid; shared as appropriate
  taxonomy.py                 # contextual versioned mappings
  query.py                    # report selection, observation filters, projection
  storage.py                  # local cache and manifest protocol
  validation.py               # structural and accounting diagnostics
  errors.py                   # typed failures and issues
  client.py                   # future permitted KAP acquisition; not phase 2
  resources/                  # reviewed versioned taxonomy data (not KAP reports)
tests/
  unit/
  regression/
  fixtures/                   # synthetic or rights-cleared files
```

Create modules only when their responsibilities warrant separation; start with shared DOM and general parser. Reuse `lxml` and pandas already in project; `decimal`, `dataclasses`, `enum`, `hashlib`, `pathlib`, `json` from stdlib. Avoid abstract plugin frameworks and unnecessary NumPy use in new core. Keep dependencies unchanged until compatibility and dependency audit. Python 3.9 remains claimed minimum until tested or changed explicitly.

## 3. Data flow and interfaces

```mermaid
flowchart LR
    A[Local files or permitted KAP retrieval] --> B[Raw bytes and manifest]
    B --> C[HTML parser and metadata]
    C --> D[Parsed observations and issues]
    D --> E[Structural and accounting validation]
    D --> F[Versioned taxonomy mapping]
    E --> G[Query and selection]
    F --> G
    G --> H[Long-form DataFrame / typed results]
    G --> I[Legacy manager pivot with explicit policy]
```

`catalog` depends on models and raw storage, not parser internals; parser receives bytes and source reference, emits `ParsedReport` plus issues; validation and taxonomy consume parsed immutable records without editing them; query consumes the catalog/results; compatibility manager delegates. Avoid circular imports and implicit global state. Acquisition later produces same raw input object. Public API only exports intended stable entry points.

## 4. Identity and financial model

Use `SourceDocument` identity = SHA-256 exact bytes. Manifest stores every original path/archive member and filename metadata. `Report` identity = local immutable source document + report ordinal (initially one document/one report); separate candidate external disclosure ID and verified external ID. Identical source bytes may be deduplicated physically, but retain every source locator. Distinct source versions for same disclosure ID are retained and conflicting metadata flagged.

`Issuer` is a legal entity, not a ticker; use authenticated KAP issuer ID when available, otherwise a provisional stable local ID with evidence, no cross-group merging. `Security` represents an instrument, with optional authoritative ISIN or security ID; `SymbolAlias` has effective interval and source. Report group is an archive label, not an issuer/security ID. `A1CAP-ACP` resolves through supplied mapping only in its verified coverage; a group split is not proof of shared legal issuer. Historical aliases require effective dates; ambiguity is an error rather than fuzzy merge.

`Report` contains nominal fiscal year/quarter, issuer, scope, publication raw/local time and timezone status, source reference, language indicators, parser version and issues. `Statement` has source role, semantic type/subsection, scoped currency/scale, and original header tree. `Observation` stores source row/cell key, original label/identifier/footnote, instant or duration, current/comparative role, dimensions, unit and scale, raw display/title, parsed Decimal/status, standardized ID only in separate mapping relation, provenance and accounting-basis status. See data dictionary.

Physical identity (source hash, statement occurrence, row/cell locator) never collapses repeated labels. Logical comparison key (issuer, concept identity if verified, period, scope, dimensions, unit, basis) is useful for query, not uniqueness; multiple versions coexist. If source ID or dimensions unavailable, logical matching is uncertain. Keep typed and dimensional axes explicit, including TC/FC/Total and equity leaf member paths.

## 5. Report selection, currency and accounting policy

Use dates in headers, not filename alone. Store reported YTD/quarter independently. No automatic annual-minus-nine-month calculation, particularly where price-level bases differ. Currency/scale scoped per statement or cell, normalized only for confirmed monetary unit. Use Decimal from text/title; never route through float for exact storage. Nonmonetary per-share values, counts and percentages have their own units. Unknown scales/currencies block normalized amount but retain parsed source.

Consolidated, separate and unknown scope distinct. No implicit consolidation preference in canonical queries. Publication timezone unknown prevents an exact timezone-aware as-of assertion until resolved; explicit documented assumption may be selected by caller, not default. Maintain every report and comparative observation. `as_of` filters by known publication time, not economic date. `latest` means selection from eligible source observations using documented version policy, not a destructive overwrite. A later comparative is not automatically an amended filing. IAS 29 measurement base requires affirmative evidence; store accounting standard/price-level date/restatement markers and evidence, null otherwise. Never synthesize inflation adjustments in parser.

## 6. Storage and caching alternatives

| Alternative | Advantages | Drawbacks | Decision |
|---|---|---|---|
| In-memory only (current) | Minimal setup | Reparse across sessions; no reproducible metadata or cache invalidation | Keep bounded hot cache, insufficient alone |
| Local content-addressed files + JSON manifest / JSONL parsed cache | Stdlib, offline, inspectable, reproducible; Decimal as strings | Scans cost time; concurrency requires care | Initial default, optional disk cache |
| SQLite (stdlib) | Indexed local joins, transactional catalog | Schema migration, additional complexity, locking; decimal representation care | Defer until measured query/index needs |
| Parquet/Arrow | Efficient bulk research datasets | Optional external dependency; schema, decimal and null portability | Later optional export if benchmarks justify |
| External database / ORM | Multiuser querying and concurrency | Ops, dependencies, complexity disproportionate to current library | Out of scope initially |

Raw storage can reference existing immutable files rather than copying by default; verify hash before reuse. Optional managed cache with atomic temporary-file rename and manifest version. Cache key `(source_sha256, parser_version, schema_version, parser_config_hash)`; standardized cache additionally taxonomy version. No silent cache hit after source changes; failed parse recorded, retry explicit. Avoid caching DataFrames as canonical data. RAR extraction is an audit tool concern for now; users may extract locally. Do not add archive libraries without justification. Benchmark 7,604-file scan and parsed workload before adding indexing or parallelization.

## 7. Errors and validation

Typed errors for unavailable source, unsupported format, corrupted HTML, ambiguous symbol/selection, invalid period, unresolved unit, and validation failure. `ParseIssue` includes code, severity, file hash, statement/row/cell locator, original evidence and message. Strict mode raises on material structural/metadata failures, preserves diagnostic result; lenient mode returns partial report with explicit issues and completeness counters. No broad catch returning `None` in canonical APIs. Library logger uses `logging.getLogger(__name__)`; no root setup. Legacy missing-result behavior documented separately.

Validation: report/body versus filename metadata; header grid shape; cells accounted for; numeric/title agreement; duplicate logical keys and inconsistent scope; reconciliation with explicit rounding tolerance and compatible contexts only. Never repair facts to make equations balance. Versioned validation policy and machine-readable issues. CI uses synthetic fixtures, local offline tests; integration against authorized archive opt-in; no unapproved network scraping.

## 8. Architecture decision records (proposed)

- ADR-01: retain existing public façade, new canonical long-form model. Wide pivot is convenience only.
- ADR-02: parse direct DOM via existing lxml instead of `pandas.read_html`; preserve attributes, hierarchy and header spans. Pandas remains presentation/export layer.
- ADR-03: immutable content-hashed documents; append-only facts; explicit report versions and mapping versions.
- ADR-04: local file storage first; no database nor new external dependencies absent benchmark.
- ADR-05: typed dataclasses and Decimal instead of unstructured dicts/float or heavy validation framework.
- ADR-06: contextual taxonomy mapping; provisional locators distinct from verified official IDs; no label-only merge.
- ADR-07: strict canonical API, compatibility policy explicitly designed and tested. Financial correctness outweighs reproducing silent misaggregation.

## 9. Approval conditions and implementation boundary

Approve schema, legacy behavior, cache defaults, publication timezone policy and taxonomy authority plan. Source GitHub parity, true Turkish fixtures, typed-unit evidence and KAP terms remain unresolved. Implement incrementally after approval, with real regression tests and commit-specific reports. This document makes no claim of implemented functionality.


## 10. Phase 2A.3 hardening decisions (5 December 2026; candidate)

The approved implementation is limited to internal models and regression tests. Phase 2A.2 CI was 24/24 at `4444c1a80d47e83664daabd6e592b9c5b026918d`; hardened candidate locally passes 154 source and installed-wheel tests on Linux Python 3.13.5. This does not close Phase 2A until new remote CI and maintainer review. See `IMPLEMENTATION_PLAN.md` for exact invariants and `PROJECT_STATUS.md` for evidence.

- ADR-08 (R1): preserve physical identity and five-part snapshot key, add independent complete interpretation fingerprint. Evidence revision is still the digest of ordered evidence only. The pure `assert_snapshot_compatible` guard is mandatory for future catalog key reuse: compare canonical payload and fingerprint, raise on collision, never overwrite. Distinct logical extraction keys coexist. Future catalog owns atomicity/conflict retention, not this model layer. Fingerprints are not source authentication.
- ADR-09 (R2): verified official IDs and source URL require explicit matching authoritative/verified evidence in their owning immutable record, never inferred from filenames or URL syntax. Contradictory authoritative claims cannot select a non-null resolved value. Other conflicting evidence remains intact. HTTP(S) structural validation is offline, no dereferencing. Raw and candidate values remain independent; actual authority is caller/extractor responsibility.
- ADR-10 (R3): timezone normalization is an explicit caller decision. Frozen `PublicationTimeResolution` captures local time, zone label, candidate offset seconds and rules provenance. Caller-loaded keyed ZoneInfo helper validates both folds by UTC round trip; fixed offset helper does not require a database. Model constructor/JSON loading performs no implicit rule loading. Only a unique candidate with explicit provenance permits normalized UTC; ambiguous/nonexistent times remain unnormalized. Caller attestations for named zones must be based on trustworthy rules; structural validation cannot authenticate those rules. No Türkiye default, no substitution of retrieval/fiscal dates for publication. Future as-of policy must handle assumed/unresolved provenance explicitly.
- ADR-11: versioned internal JSON envelopes for hardened ReportMetadata and SourceLocation advance to v2; old v1 payloads fail closed rather than infer missing verification. No deployed catalog or migration, no change to public package version. Preserve stable physical digest, evidence digest and existing top-level public API.

R4: independent capture-event identity/append-only retention is a Phase 2B prerequisite; location keys are not capture event identifiers, even when times are unknown or identical. R5: malformed nested JSON exception consistency is nonblocking debt. R6: Python-level socket monkeypatching is regression protection, not a complete OS network sandbox. No storage/database, real extraction, source catalog or parser changes are authorized by this addendum. Legacy F-001 and F-002 remain unchanged. Phase 2B locked.

## Phase 2A.4 review and handoff — 5 December 2026

ADR-08 through ADR-11 are accepted Phase 2A internal architecture (project management accepted the R1–R3 and JSON v2 amendments). Final review of `6a26cb3` found no additional acceptance-blocking source issue within the agreed scope; all 24 matrix jobs passed 154 source and 154 installed cases each. No source change in this review. Earlier candidate language is historical; later catalog/observation/query architecture remains proposed, not implemented. See PROJECT_STATUS.md for evidence and ROADMAP.md for the 04B handoff.

At the catalog boundary, exact-byte document identity, explicit physical report ordinal, five-part logical snapshot key, ordered evidence digest and complete interpretation fingerprint remain separate. Same-key reuse must fail closed using assert_snapshot_compatible and compare payload as well as digest; persistence, atomicity and retention of conflicting records remain Phase 2B work. Capture-event identity must be independent of the location key. Evidence authority, correction relationships and named-zone rule authenticity are caller/extractor responsibilities. Unresolved/ambiguous/gap times cannot be normalized. No new dependencies, storage, acquisition or parser changes. Merge approval and verified merge remain pending; Phase 2B not authorized.

## Phase 2B.0 approved architecture and 2B.1 boundary — 5 December 2026

The accepted Phase 2A baseline remains unchanged. Separate local byte ingestion from acquisition, physical enumeration, evidence-first metadata extraction and persistent catalog operations. CaptureEvent (UUID4) supplies model-level R4 identity independently of the existing location key and exact-byte document hash. New events and replay requests are separate; a pure same-ID compatibility guard compares the complete canonical event payload. An ingestion-result guard additionally compares SourceDocument and exact bytes. No registry or deduplication is implemented yet.

Ingestion is local/offline only, with no format classification, parser or report references. Trust only caller-controlled local regular files; symlinks are followed according to OS semantics, obvious remote/device locators rejected, and network mounts/concurrent source mutation are caller responsibilities (not a race-proof sandbox). Buffer input with an explicit byte limit, no truncation or invented hash; caller supplies already-extracted archive member bytes without filesystem extraction. No clock or filesystem mtime supplies retrieval time; no catalog acceptance time exists until actual persistence.

For future milestones, deterministic fail-closed enumeration, restricted lxml, evidence-first extraction, separate source/interpretation transactions and fail-closed collision quarantine are approved design principles, not implemented here. Scoped companion fields/keys/guard need 2B.3 approval; backend and BLOB decisions are provisional pending workload measurements. R5 nested legacy JSON exceptions remain; new capture JSON normalizes expected malformed nested input at its boundary. R6 socket guard is not OS isolation. No new runtime dependencies, public exports or legacy parser changes.

## ADR-2B-17 — Source-proven physical report enumeration (approved 2026-12-05)

Preserve SourceDocument, SourceReportRef, CaptureEvent and IngestedSource. FormatObservation is a versioned interpretation, not a change to detected_media_type. Use internal kap-excel-html-single-v1 with complete explicit UTF-8 HTML envelope, Excel head profile, direct report header, ordered header/statement pairs, recognized role sequence and accounted substantive regions. Bounded byte-coordinate lexical validation corroborates restricted DOM structure; no recovery or extension-based identity. Whole-document witness [0,size) is valid only after positive proof. Noncomplete outcomes expose no proposed refs, not a verified zero report count. No genuine multi-report, Turkish profile, workbook expansion or metadata inference.

Separate canonical EnumerationInterpretation from capture-specific EnumerationRun. Same-key guard compares fingerprint and complete canonical payload; cross-version guard compares complete ordered physical witness mapping. Apply both when appropriate; conflicts retain the incoming candidate and preserve established map. Serialized structural validity is not source-backed verification: verify_source_interpretation replays exact bytes under actual profile. Guards are pure comparisons, not authentication. Caller supplies previously verified established mappings; absence of one is not proof of no mapping. Durable all-mapping checks, collision retention and race-safe acceptance are 2B.4 responsibilities. Explicit lexical caps before DOM, post-parse checks, rejecting resolver, no network or active resource loading; no OS sandbox guarantee.

Phase 2B.2R corrects comparison-only newline handling: lexical text and attribute tokens containing literal CRLF yield exact normalized-before-entity-decoding and literal-preserving representations; inert comments use corresponding non-decoded variants. Compare parser fields against these source-derived alternatives, not by normalizing parsed strings. Unwitnessed carriage returns, decoded character-reference changes and other discrepancies fail closed. Original bytes, coordinates, parser settings, adapter and physical identity remain unchanged. The corrected algorithm uses enumeration-v2, not the unaccepted enumeration-v1 candidate identifier.

## ADR-2B-08 — Scoped evidence-first metadata (approved 2026-12-06)

Phase 2B.2B/R was formally accepted at c8962b58f1ca979438a5d442c8450adf791688db (470 regressions, 24/24 push/PR CI jobs); Phase 2B.3A final adjudications A–F and private-metadata-comparison-v2 are approved. This supersedes the earlier deferred companion decision, not the accepted physical enumeration contracts. The normative final architecture package SHA-256 is `55339f2efcabe855e37b68b83bf96475136e26f0916335af95eaf43fd13b5db0`.

Preserve the existing five-part ReportMetadata snapshot key and Unicode hashing. Internal scoped companion records bind enumeration key/fingerprint and effective config/profile. Physical statement identity uses report ID, ordinal, exact header and data intervals and their SHA-256s. Same-key full-payload collision checks and cross-version physical mapping checks are independent; caller supplies source-verified established records. Replay exact bytes under the actual parser profile before accepting an interpretation. Structural validity is not source proof or official authentication. Capture provenance is outside canonical identity. Source/interpretation transactions, all-mapping durability and R4 remain deferred to 2B.4; ADR-2B-09/10 remain provisional.

A–F require scoped evidence ownership, exact decoded literals, independent context endpoints, explicit filename policy, closed decision/reason and diagnostic inventories, strict bounded serialization and complete source-backed replay. Only reviewed single-report UTF-8 Excel HTML families are supported. No report-level monetary fields, official identifiers, timezone or fiscal calendar inference. No amount parsing, IAS 29 normalization, persistence, new public API or release.
