# Kapfinance — Project status

**As of 5 December 2026** | Source baseline 1.1.10 | Phase 2A pushed to PR #1; CI remediation candidate prepared; source review requires changes; acceptance pending. Phase 2B remains blocked.

| Area | Status | Evidence / next action |
|---|---|---|
| Repository snapshot | Inspected | ZIP comment `d76ad7aaec8bf96c1fc39c374126c9741a26077f`; original lookup 404; now resolved, see current review below. |
| Existing tests | Locally passing | 47/47 source and installed-wheel tests on Linux Python 3.13.5; maintainer reports 47/47 on Windows Python 3.14.0 for both suites. |
| Package build | Demonstrated locally | Wheel 1.1.10 built and tested outside checkout; Windows clean pinned environment, dependency check and installed wheel successful (maintainer-reported). |
| Archive inventory | Completed for supplied headers | 7,604 files, 761 groups, 11 periods, 520 duplicate group-period pairs. |
| Report structure research | Representative sample completed | 32 files; general, bank, insurer roles, dimensions, mixed-language caption, scale and version differences. Full-corpus cell audit pending. |
| Architecture and API | Review changes required | Phase 2A internal models pushed; public API unchanged. Evidence/identity validation issues below must be resolved or explicitly dispositioned before acceptance. |
| Parser / taxonomy development | Not started | Phase 2B remains gated; source taxonomy IDs and TR-language fixtures not verified. |
| KAP data access/redistribution | Unverified | Review terms and authorized source access before acquisition and redistribution. |
| CI | Failed; remediation prepared | Push run 47539137930 and PR run 47539351017 each 10/12; corrected workflow not yet run remotely. |
| Release | Not ready | Phase 2A acceptance, correctness, compatibility, CI and rights gates outstanding. |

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


## Phase 2A CI remediation and independent pre-merge review — 5 December 2026

Reviewed exact feature HEAD `7235e4237726a5cb7906f5ac6b971895b83ae4a1`, [PR #1](https://github.com/mertkurtcu/kapfinance/pull/1), open and not merged, five commits ahead of main `9f446965eef995d84e41e470937a39c30057ded4`. Ten changed paths; protected parser, initializer, runtime requirements, pyproject, license and README unchanged. No raw reports. All ten delivered files match the current feature Git blob hashes; relevant original source and packaging files reconstructed and checked against the remote blob hashes. Direct git clone unavailable (DNS); connector reads succeeded. The workflow update on the feature branch returned HTTP 403; the remediation is local, not pushed.

| Validation | Evidence and result |
|---|---|
| Original test assertions | All seven assert ASTs identical to the main version; four original tests retained. |
| Maintainer Windows Python 3.14.0 | Reported 47 source and 47 installed tests passed, clean pinned venv, wheel build/install and pip check successful. This is maintainer evidence, not a second independent Windows execution. |
| [Push CI](https://github.com/mertkurtcu/kapfinance/actions/runs/47539137930) | 10 successes, 2 failures, completed. |
| [PR CI](https://github.com/mertkurtcu/kapfinance/actions/runs/47539351017) | 10 successes, 2 failures, completed. |
| Independent Linux Python 3.13.5 review | 47 source and 47 installed tests passed; isolated pip check passed before and after installation; wheel built offline. Used copies of locally installed distributions, not a new pinned package-index installation (wheel distribution absent, setuptools supplied wheel build support). |
| Workflow candidate | YAML structure and 12 distinct combinations checked; no PowerShell executable or remote runner available for execution here. |

Both CI runs failed at setup-python for Ubuntu 26.04 x64/Python 3.9 (no matching build), and at pip check for Windows/Python 3.12 (installing packaging 25.0 into the runner interpreter conflicts with preinstalled pipx 1.19.2 requiring packaging >=26.3). All four failed-job logs retrieved. The [upstream manifest](https://github.com/actions/python-versions/blob/main/versions-manifest.json) lists Python 3.9.25 x64 builds for Ubuntu 24.04 and 22.04. Pin Linux to ubuntu-24.04, keep all six Python versions and Windows, and use an external RUNNER_TEMP virtual environment with its explicit interpreter for every dependency/test/build/install command. External location is necessary for the existing installed-wheel path check. Keep dependency pins, pip check, offline tests and wheel verification unchanged. Full corrected push and PR matrices still require execution.

### Source review findings

**Verdict: changes required; do not merge.** Ordinary frozen-field immutability, explicit ordinal, exact-byte digest, location keys, report identity across extractor versions, ordered evidence tuple, strict top-level versioned JSON, duplicate-key rejection, evidence digest validation, unknown defaults and original assertions satisfy their intended contracts. Existing lowercase and numeric-only legacy defects remain intentionally characterized. No new parser behavior.

- **R1 — Blocking: snapshot collision / integrity.** Distinct interpretations (e.g. unknown vs consolidated scope or different verified IDs) can have identical `snapshot_key` when extractor/config/evidence are unchanged; deserialization accepts a changed interpretation with the same evidence digest. The latter is not itself an evidence-digest bug: the digest was designed to cover evidence only. Preserve the five-part key contract or explicitly revise it; before acceptance define an enforceable fail-closed collision policy (e.g. full canonical snapshot fingerprint plus comparison of payloads) and regression tests. Actual catalog persistence remains Phase 2B.
- **R2 — Blocking: verified-value semantics.** Blank verified IDs, arbitrary verified IDs without evidence, and a non-URL string in `verified_url` are accepted. Raw literals may remain blank but resolved identifiers and verified locations need structural validation; specify explicit evidence linkage and authority rules, with no automatic verification. Distinguish observed candidates and unknowns. Do not silently infer official IDs.
- **R3 — Blocking: publication time consistency.** A May 2024 local timestamp with a May 2025 UTC timestamp is accepted with a timezone provenance label. Reject structurally impossible offsets and require conversion consistency from explicit evidence or a verified timezone resolver; no implicit timezone, I/O or new runtime dependencies. Test contradictory conversions, missing provenance and ambiguous local times. Actual timezone verification belongs to the extractor/caller; labels alone do not prove authority.
- **R4 — Deferred with explicit gate: capture identity.** Two otherwise identical captures, including unknown retrieval time, compare equal. Existing location key is correct; plan calls for independent capture events, previously deferred to catalog. Specify independent capture identifier/append-only semantics before catalog implementation; do not deduplicate capture events by location key.
- **R5 — Nonblocking hardening: JSON validation and coverage.** Malformed nested payloads can raise inconsistent exception types; versioned envelope and evidence digest are otherwise sound. Add nested schema validation and canonical JSON roundtrip cases for time, conflicting evidence and unknowns; clarify evidence digest is not an authentication mechanism. Offline socket guard is regression-level protection, not an OS network sandbox.

R1–R3 reproduced using synthetic probes; original 47 tests still pass, so they are coverage gaps. The review did not silently change model contracts or modify tests to accommodate them. Decide and implement the fixes with targeted regression tests as a separate Phase 2A change. R4 was an existing documented deferral and is not a requirement to implement a catalog now.

**Acceptance gate:** apply the CI remediation to the existing feature branch; resolve R1–R3, re-run the full 12-job push and PR matrices on the final reviewed HEAD, retain all original assertions and protected files, obtain maintainer review and record final results. No merge, release, or Phase 2B yet.
