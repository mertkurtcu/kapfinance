# Kapfinance — Project status

**As of 29 November 2026** | Source baseline 1.1.10 | Phase 0 audit completed on uploaded snapshot; Phase 1 review completed; Phase 2A approved and implemented in a local delivery candidate; acceptance and maintainer review pending.

| Area | Status | Evidence / next action |
|---|---|---|
| Repository snapshot | Inspected | ZIP comment `d76ad7aaec8bf96c1fc39c374126c9741a26077f`; original lookup 404; now resolved, see current review below. |
| Existing tests | Locally passing | 47/47 source tests, including all four original cases; 47/47 installed-wheel tests on Linux Python 3.13.5. |
| Package build | Demonstrated locally | Wheel 1.1.10 built offline and installed into a separate venv with existing dependencies exposed by a .pth file; cross-version and clean dependency resolution pending. |
| Archive inventory | Completed for supplied headers | 7,604 files, 761 groups, 11 periods, 520 duplicate group-period pairs. |
| Report structure research | Representative sample completed | 32 files; general, bank, insurer roles, dimensions, mixed-language caption, scale and version differences. Full-corpus cell audit pending. |
| Architecture and API | Partially implemented | Phase 2A internal models approved and implemented locally; public API unchanged; later architecture and query API remain proposed. |
| Parser / taxonomy development | Not started | Phase 2B remains gated; source taxonomy IDs and TR-language fixtures not verified. |
| KAP data access/redistribution | Unverified | Review terms and authorized source access before acquisition and redistribution. |
| Release | Not ready | Correctness, compatibility, CI and rights gates outstanding. |

## Documents

- `PROJECT_AUDIT.md`: baseline and findings.
- `ROADMAP.md`: milestones, acceptance criteria, commit sequence.
- `FINANCIAL_REPORT_SPECIFICATION.md`: archive evidence and parser requirements.
- `ARCHITECTURE.md`, `DATA_DICTIONARY.md`, `API_DESIGN.md`: proposed design contract.
- `TAXONOMY_DESIGN.md`: contextual mapping policy and planned regression cases.

## Historical design proposal (before Phase 2A approval)

Adopt staged local-file architecture with immutable raw documents, long-form observations and explicit legacy adapters; use Decimal for monetary parsing, unknown metadata rather than assumptions, and provenance-preserving report selection. Initially use standard library plus existing pandas/lxml dependencies; defer databases and optional exports. Do not publish raw report fixtures until permissions are verified.

## Historical audit work and limitations

Only temporary extraction, read-only inspection, baseline test/build commands and documentation creation. No repository implementation, tests, taxonomy mappings, GitHub commits, dependency changes or release. Sample evidence is not a statistically representative completeness estimate. Source financial notes and official taxonomy schemas were unavailable in this audit; no final determination of IAS 29 policy, currency denomination of every typed measure or public reuse rights. Archive dates reflect supplied data, not independently validated KAP retrieval.

Next: approve Phase 2A test foundation and immutable metadata plan before implementation. Suggested commit for this documentation set: `docs: audit archive and propose lossless financial data architecture`.


## Historical architecture review — 29 November 2026

Primary source: https://github.com/mertkurtcu/kapfinance, main at `9d8a0e0a32a0e57cbd9d6cb2439a23fb338c493d`. All eight docs retrieved and reviewed; all ten non-docs Git blobs and eight local document blobs match. MIT and version 1.1.10 verified. Repository public, main unprotected. Connector metadata indicated push permission but actual branch creation and contents write returned 403; no remote changes made.

Reproduced on Linux Python 3.13.5: default pytest exit 2 (import error); temporary PYTHONPATH exit 1 (2 passed, 2 failed). Wheel built, installed to isolated target and imported outside checkout; synthetic corrected heading probes returned 1234 and 5000000. Lowercase ticker defect reproduced. No clean-venv, cross-platform or full-corpus validation. See `IMPLEMENTATION_PLAN.md` and `requirements-baseline.txt`.

Phase 2A proposed, pending approval: tests and immutable internal metadata/source identities only, no parser or public API changes. Later phases address actual metadata extraction and financial observations. Open issues: official KAP IDs/taxonomy, verified timezone, IAS 29 notes and price-level basis, Turkish fixtures, redistribution rights, compatibility policy and supported Python matrix. No new runtime dependencies or source changes. Documentation-only replacement files prepared locally due to write restriction.

## Phase 2A implementation candidate — 29 November 2026

The maintainer approved Phase 2A. Read access was verified for the latest `main` reference reported by the connector (`9f446965eef995d84e41e470937a39c30057ded4`). Actual creation of `feature/phase-2a-foundation` failed with HTTP 403 (resource not accessible by integration). Direct clone also failed because the execution environment could not resolve github.com. The relevant original source, test, package, license and status/roadmap files were reconstructed from connector content and checked against their Git blob hashes. No remote commit or branch was created. The patch and replacement files are a local candidate, not merged work.

| Check | Actual result |
|---|---|
| Original default pytest | Exit 2: import error |
| Original with temporary PYTHONPATH | Exit 1: 2 passed, 2 failed |
| Patched source tests | Exit 0: 47 passed, no skips or xfails |
| Offline wheel build | Exit 0: `kapfinance-1.1.10-py3-none-any.whl` |
| Wheel installation | Exit 0: no dependency downloads |
| Full suite outside checkout against installed wheel | Exit 0: 47 passed, no skips or xfails |
| Clean dependency installation | Not verified; package index unavailable |
| CI matrix | Configured for Linux/Windows, Python 3.9–3.14; not executed remotely |
| Maintainer review | Pending |

Environment: Linux, Python 3.13.5, pandas 2.2.3, numpy 2.3.5, lxml 6.1.1, pytest 9.0.2, setuptools 82.0.1. Wheel installed into a separate venv with existing dependency site-packages explicitly exposed; this is not a clean dependency reproduction. Development pins are proposed for the other supported versions. No raw KAP reports were used or added.

Implemented: corrected imports and headings without changing original assertions; legacy signatures, loaders, getters, cache, period filtering and synthetic HTML regression tests; frozen source document/location/reference and metadata/evidence records; exact byte SHA-256; explicit report ordinal; deterministic versioned JSON and evidence digest; offline socket guard; CI and installed-wheel verification script. Parser, initializer, public exports, MIT license, runtime requirements and version unchanged.

Known legacy defects retained intentionally: lowercase ticker getters return None despite uppercase cache population; in a synthetic numeric-only value column pandas converts 1234 to 1234.0, then legacy dot stripping produces a tenfold error (12,340,000 rather than 1,234,000 at scale 1,000). This is characterized, not endorsed as financially correct. Existing unsafe first-value pivots also remain unresolved. Do not treat test success as real-report financial validation.

Model decisions: evidence revision is SHA-256 of canonical ordered evidence JSON and is serialized and revalidated; scope defaults to explicit unknown; other absent metadata remains null. Retrieval times are normalized to UTC, separate from publication. Timezone provenance is mandatory for publication UTC, but the constructor does not independently authenticate timezone labels, UTC conversions or official IDs. The caller must establish the report ordinal and evidence; actual report enumeration, persistent capture-event IDs (including otherwise identical captures), and evidence authority checks are deferred to Phase 2B. Snapshot keys assume the same extractor/config/evidence revision produces a deterministic interpretation; conflicting snapshots must be detected by the later catalog.

**Gate: Phase 2A is not complete.** Apply the patch on the named feature branch, reproduce a clean pinned environment, obtain green results on every supported CI combination, and obtain maintainer review. No Phase 2B implementation, version bump or release until the gate is satisfied.
