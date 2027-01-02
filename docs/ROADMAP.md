# Kapfinance — Prioritized roadmap

The [2.3.0 Company, Report and Catalog changes](V2_3_0.md) are ready for release review.
See the [candidate verification and release checklist](RELEASE.md).
The milestones below record the work leading to 2.0.0.

Historical milestones recorded on 11 December 2026.

## Historical 2.0.0 milestone

Phase 2B is complete and merged through PR #2 at accepted main HEAD `ba69d37bba76f215f0ba0ac689fb1a2514142b9f`. See [project status](PROJECT_STATUS.md#phase-2b-closure-and-phase-2c-start) for the closure record.

Phase 2C is complete and merged through PR #3 at accepted `main` HEAD `9427e32bb9c65c4d87e1597d23bb4ff9acd62dbf`. The general-company balance sheet, combined income and other comprehensive income statement, and indirect cash flow statement passed cell-by-cell validation on the 10 frozen general-company reports. See the [integration record](PROJECT_STATUS.md#phase-2c-final-integration) for the results and limits.

Phase 2D is complete and merged through PR #4 at accepted `main` HEAD `996b34a48c00ada83701944bde48252ebe630f74`. See the [Phase 2D closure record](PROJECT_STATUS.md#phase-2d-closure).

Phase 2E is complete and merged through PR #5 at accepted `main` HEAD `dc9e8813f38e305e01b57cd575c58855a1bcdc8b`. See the [Phase 2E closure record](PROJECT_STATUS.md#phase-2e-closure).

Phase 2F is complete and merged through PR #6 at accepted `main` HEAD `74c42f91ded9964098895be3758e0abc088b79a8`.

Phase 2G and Phase 2 are closed after the merge of PR #7 at `e58fca2734d20a04f9363611c6304729b1b19d1c`. See the [Phase 2 closure record](PROJECT_STATUS.md#phase-2-closure).

Phase 3 is closed after the merge of PR #8 at `c0caf1108e5cc237827d4236987f14fce0b38788`. See the [Phase 3 closure record](PROJECT_STATUS.md#phase-3-closure-and-phase-4-start).

Phase 4 is closed at accepted main HEAD `ac8975c76bd8459d20a0219152aa0365e6d1ea2d`.
Phase 5 was accepted and merged through PR #10 at
`a23b240a6164d6bb5bbd6e1f64fdccd31e013351`. Phase 6 prepares the 2.0.0
software release from that base. It covers package contents, clean wheel
and sdist installation, final regression tests, and publication
instructions. Tagging and publication require final management approval.
[Phase 5 closure](PROJECT_STATUS.md#phase-5-closure-and-phase-6-start)
[Company API](COMPANY_API.md) · [Release checklist](RELEASE.md)

## Historical accelerated Phase 2B plan

Phase 2B.3B was formally accepted on 7 December 2026 at `2dcd8011608257538843588342806e27037b0035`. Management recorded 1,138 passing source tests, 1,138 passing installed-wheel tests, and 24/24 passing CI jobs.

Phase 2B.4 used standard-library SQLite with internal BLOB storage. Extended comparative backend research has ended. Develop in small production increments and verify each with focused tests.

1. Persist exact original bytes and independent captures with a versioned schema, atomic writes, idempotent replay, and explicit conflicts.
2. Persist source-verified enumeration and metadata interpretations in a separate transaction. Enforce mapping and snapshot compatibility against stored records and retain conflicting interpretations for review.

Phase 2B.4 was formally accepted on 8 December 2026. Both local suites passed 1,170 tests each, remote CI passed 24/24 jobs, and genuine historical-profile verification passed. Phase 2B.5 is authorized for bounded representative archive validation across general companies, banks, insurance companies, and multiple reporting periods. Verify exact source identity, enumeration, metadata, and catalog integrity using the frozen sample. Keep private data outside Git. Final Phase 2B review and merge authorization remain separate.

The public `Report` and `Catalog` interfaces remain future milestones.

## Historical roadmap

P0 = correctness/provenance or prerequisite; P1 = essential product quality; P2 = later optimization. Phases are gates, not calendar promises. A phase is complete only when its acceptance criteria are demonstrated.

| Phase | Priority | Work | Exit gate |
|---|---|---|---|
| 0 Audit | P0 | Snapshot, archive inventory, test baseline, risk register | Evidence recorded; source remains untouched. Live GitHub parity verified at the review revision. |
| 1 Research & design | P0 | Report structure, schema, API, taxonomy strategy | Approve specification/architecture; obtain TR fixture examples and authoritative taxonomy or explicitly restrict scope. |
| 2 Baseline and lossless parser | P0 | Fix test import/fixtures; add raw archive manifest, typed metadata, period/header extraction, Decimal numeric handling, provenance and diagnostics; general → banks → insurers → equity/typed rows | Every supported source cell accounted for; unsupported content explicitly flagged; regression tests and original-cell reconciliation pass. |
| 3 Taxonomy | P0 | Stable source identities where verified; contextual mappings, versioned rules, unmapped/ambiguous statuses | No source observations deleted; no label-only merges; documented sector/version regression cases. |
| 4 Query & compatibility | P1 | Issuer/security resolution, as-of, current/comparative filters, lossless long table, compatibility manager | No future-published facts leak; no mixed units or scopes; legacy calls tested. |
| 5 Archive persistence and acquisition | P1 | Content-hash cache, local manifest, atomic writes, optional columnar export only if justified; investigate permitted KAP retrieval | Reproducible offline replay, cache invalidation, rate limits and access/redistribution terms reviewed. |
| 6 Release engineering | P1 | CI matrix, wheel/sdist, docs, changelog, license, versioned migration and release checklist | Clean install, supported platform tests, auditable quality gates; no public raw data redistribution absent permission. |
| 7 Scale and extensions | P2 | Measure throughput, memory, incremental index, broader sectors/languages | Benchmarks justify changes and regression checks remain green. |

## Phase 2 increment order (refined by Phase 2A gate below)

1. Correct test imports and fixtures; preserve existing failures as characterization cases. Build tiny synthetic DOM fixtures with actual class/header structures and expected values. Do not ship raw report fixtures until redistribution rights verified.
2. Add manifest and report metadata parsing; compare body metadata with filename, distinguish scope and publication timestamps; retain hash and all archive locators.
3. General role parser: balance sheet, income/OCI, cash flow. Verify ASELS, THYAO, A1CAP-ACP across four sampled periods. Handle all current/comparative columns, blank/zero distinction, title/display agreement, typed rows explicitly.
4. Bank adapter: assets and liabilities separately, TC/FC/Total, profit/OCI, banking cash flow. Verify paired consolidated/unconsolidated AKBNK and ADB-ADBNK.
5. Insurer adapter: technical/nontechnical sections, distinct premium accounts and direct cash-flow structure; verify AGESA pairs.
6. Equity grid and nested dimensions, multi-row headers, prior/current row blocks, typed captions. Unknown forms must be observable, never omitted silently.
7. Run full archive inventory/parse coverage in a controlled environment; stratify failures by role, period, company and language. Quantify cell coverage and reconciliations; publish report of exceptions, not raw data.

## Acceptance tests

- All original files recoverable by SHA-256; duplicate bytes may share storage but all original locations retained.
- For every supported section, source cell count = parsed cells + explicit quarantined/unsupported cells; no unreported drops. Abstract rows separately counted.
- Validate selected independently read values, date contexts, scale, sign, unit, scope and source paths; do not equate successful parse with accounting correctness.
- Check assets = liabilities + equity and bank TC + FC = Total only when rows/basis align; tolerance derived from display rounding. Cash flow checks include FX, inflation and reconciliation differences; report failures, never overwrite source.
- Zero, blank, invalid, explicit dash, repeated label, report version, alias ambiguity, mixed scale, EPS, unknown role, changed HTML, as-of cutoff and corrupt file test cases.
- Establish performance baseline before optimizing; memory bounded on representative archive workload. No fixed throughput target until benchmark.

## Suggested incremental commits

`test: repair baseline imports and statement fixtures` → `feat: index immutable report sources and metadata` → `feat: parse general statement observations with provenance` → `feat: support bank and insurance statement layouts` → `feat: preserve equity and typed dimensions` → `feat: add versioned contextual taxonomy mapping` → `feat: add point-in-time query and compatibility views` → `ci: validate supported Python versions and package builds`.

Version strategy (proposal): patch for backward-compatible corrections, minor for additive APIs, major for intentional breaking semantics; never silently change a legacy pivot's financial meaning. Decide version numbers after reviewing GitHub tags/PyPI and compatibility tests. No changes or releases have been made.


## Architecture review update — 29 November 2026

GitHub revision `9d8a0e0a32a0e57cbd9d6cb2439a23fb338c493d` reviewed; all eight documents and ten non-docs blobs match prior audit artifacts. Phase 1 review complete; Phase 2A subsequently approved (see implementation update below). The following sequence supersedes the earlier broad Phase 2 increment order.

| Gate | Work | Exit |
|---|---|---|
| 2A | Test foundation and immutable source metadata models | PR #1 open. Phase 2A.2 accepted (24/24 at `4444c1a`); Phase 2A.3 R1–R3 candidate passes 154 source and installed tests locally; maintainer review and new remote CI pending. |
| 2B | Source catalog and metadata extraction | Real report metadata corroborated with filename; unknown/conflict evidence retained; all locators preserved. |
| 2C | General statement parser | Current/comparative contexts, units and source cells accounted for. |
| 2D | Banking | TC/FC/Total and separate scope retained. |
| 2E | Insurance | Technical/nontechnical contexts preserved. |
| 2F | Equity and typed dimensions | Expanded headers and typed units preserved or explicitly quarantined. |
| 2G | Full archive validation | Coverage and reconciliation report, no silent drops. |

See `IMPLEMENTATION_PLAN.md` for proposed contracts, file changes, reproducible baseline, regression matrix and commits. `requirements-baseline.txt` records observed development environment versions (clean reproduction pending). The prior documentation-only proposal was followed by explicit Phase 2A approval. See implementation update below.

## Phase 2A implementation update — 29 November 2026

Status: **implemented locally; acceptance pending**. Latest connector-reported main reference: `9f446965eef995d84e41e470937a39c30057ded4`. GitHub branch creation was denied (HTTP 403), so a patch and complete changed files were prepared against verified original Git blobs. No remote changes made.

- Local Linux Python 3.13.5: 47 source tests passed, and 47 installed-wheel tests passed outside the repository. The wheel was built and installed offline using existing dependencies; a clean pin installation was not demonstrated.
- CI definition covers Python 3.9, 3.10, 3.11, 3.12, 3.13 and 3.14 on Linux and Windows. These 12 remote jobs have not run. Do not equate the configured matrix with verified compatibility.
- Existing API, legacy parser, runtime dependencies, MIT license and version 1.1.10 retained. No original KAP reports committed. No metadata extractor or archive catalog implementation added.
- Known lowercase lookup and numeric-only-column inflation defects remain characterized. Financial correctness must be addressed in later approved parser work.

Remaining Phase 2A gate: apply to `feature/phase-2a-foundation`, reproduce clean development pins, pass the full CI matrix (including installed-wheel tests), review model contracts and implementation, and record verified results. See `PROJECT_STATUS.md` for limitations. Phase 2B remains blocked pending completion and review of Phase 2A; no automatic advancement.


## Phase 2A pre-merge gate update — 5 December 2026

Feature HEAD `7235e4237726a5cb7906f5ac6b971895b83ae4a1` reviewed in open PR #1. Maintainer reports clean Windows Python 3.14.0 pinned dependencies, pip check, wheel build/install, and 47 source plus 47 installed tests passed. Independently repeated Linux Python 3.13.5 source and installed suites (47 each), offline wheel build and isolated pip check using copied existing distributions. Both push and pull request workflows completed at 10/12 successful jobs: Ubuntu 26.04/Python 3.9 unavailable and Windows/Python 3.12 runner pipx packaging conflict. Remediation pins Linux to Ubuntu 24.04 and runs all commands using a dedicated external venv. All 12 combinations, pins and checks retained. GitHub write denied (403); incremental patch not yet pushed or run on CI.

Source review: original assertions unchanged; byte identity, frozen records and evidence serialization pass baseline checks. Review findings R1 (snapshot collision policy), R2 (verified value/evidence semantics) and R3 (publication UTC consistency) require resolution before acceptance. R4 capture event identity remains explicitly deferred to the catalog design; R5 JSON validation hardening is recommended. See `PROJECT_STATUS.md` for reproducible findings and scope.

Next gate: apply CI patch; agree and implement model fixes and regression tests; pass every push and PR matrix job for the final commit; complete maintainer review and update verified status. Phase 2B stays locked. No release or merge authorized by this review.


## Phase 2A.3 gate update — 5 December 2026

Supersedes the earlier pre-merge status above. Phase 2A.2 accepted: at `4444c1a80d47e83664daabd6e592b9c5b026918d`, [push CI 47541501634](https://github.com/mertkurtcu/kapfinance/actions/runs/47541501634) and [PR CI 47541508322](https://github.com/mertkurtcu/kapfinance/actions/runs/47541508322) each completed 12/12; all Python 3.9–3.14 Linux/Windows jobs passed (24/24). Clean Windows 47+47 tests, pip check and wheel build/install are maintainer-reported baseline evidence. The CI configuration remains unchanged.

| Subgate | Work | Status |
|---|---|---|
| 2A.1 | Test foundation, immutable source metadata | Implemented on branch |
| 2A.2 | CI remediation | Accepted, 24/24 baseline jobs |
| 2A.3 | R1 snapshot fingerprints/collision guard; R2 verified evidence linkage and URL structure; R3 explicit timezone resolution and UTC consistency | Local candidate: 154/154 source and installed suites, all 47 existing cases retained; Linux Python 3.13.5 only for new runtime checks |
| 2A final | Apply candidate, review changed contracts, clean Windows verification, 12/12 push + 12/12 PR CI on final HEAD, documented maintainer acceptance | Pending; do not merge |
| 2B | Source catalog and metadata extraction | Blocked; R4 independent capture-event identity required before catalog persistence |

No new runtime dependencies, parser changes, raw reports, storage/catalog or acquisition. R5 nested JSON exception consistency and R6 OS-level isolation are documented limitations; F-001/F-002 remain outside 2A.3. See `IMPLEMENTATION_PLAN.md` and `PROJECT_STATUS.md` for evidence, contract amendments and verification limitations. Local patch delivery required (GitHub HTTP 403); no remote changes made by this implementation session.

## Phase 2A.4 final acceptance gate — 5 December 2026

Supersedes earlier pending-CI status. Phase 2A.2 accepted (24/24 at `4444c1a`); Phase 2A.3 accepted (24/24 at `6a26cb3`, 154 source and installed tests each in all jobs; maintainer Windows 47/154/154). Final independent review at `6a26cb3f6e0c4d3dd7404cd12133a3eeae903aad`: 47 original and 154 source + 154 installed tests on Linux Python 3.13.5, wheel and dependency checks passed, protected files unchanged. No additional blocking source defect found within scope. See PROJECT_STATUS.md for verified evidence and limitations.

**READY FOR MAINTAINER MERGE APPROVAL**: code implementation and verification complete at reviewed HEAD; formal merge authorization, final documentation commit and its new CI, actual merge and post-merge main CI pending. Do not mark Phase 2A closed until merge verified. Preserve incremental history with a merge commit; no squash/rebase unless explicitly approved. Do not create a release/tag or publish to PyPI.

### Handoff for 04B — Source Catalog & Metadata Extraction (planning only)

Prerequisite: verify Phase 2A merge and main CI, identify exact main baseline, inspect current repository and approve a scoped Phase 2B plan before creating a branch or modifying source.

- Keep exact original bytes and SHA-256 independent of interpretation. Preserve all locations, original archive names and duplicate member occurrences. Hash before decoding; check identity before reuse. No raw report redistribution without authorization.
- Establish explicit deterministic report enumeration per document before constructing SourceReportRef; never default unknown or unconfirmed multi-report structures to ordinal zero. Quarantine unsupported/ambiguous structures with diagnostics and retained source.
- R4: independent capture-event IDs and append-only capture records, even when byte digest, location key and retrieval time match or are unknown. Physical storage may deduplicate bytes but must not erase locations or capture events.
- Preserve the five-part snapshot key, independent ordered evidence revision and full interpretation fingerprint. Before reusing a key, invoke assert_snapshot_compatible; reject or quarantine conflicts, never overwrite, retain both payloads/evidence and diagnostics. Define atomic/concurrent insertion and conflict retention before catalog persistence. Distinct keys/byte versions coexist.
- Extract candidate filename metadata separately from body and verified authority; do not promote a candidate to official ID by inference. Preserve empty literals, leading zeros, unknowns and contradictions. Apply exact evidence-link rules; actual KAP authority and correction relationships require external corroboration.
- Preserve local/raw publication, timezone provenance and rule source separately from retrieval and fiscal periods. Explicit fixed-offset or caller-loaded timezone resolution; unresolved, nonexistent or ambiguous publication remains UTC None; assumed provenance is not verified. No point-in-time eligibility invented.
- Plan source discovery and metadata validation only (not full statement observation parsing). Synthetic tests and rights-cleared, local opt-in real fixtures: stratify representative general, bank, insurer and TR/EN examples; independent source comparisons; log unsupported structures and disagreements. Validate source bytes, distinct captures, duplicate reports, identity stability, same-key conflicts, deterministic replay, unknowns, correction evidence and publication boundaries. Require complete traceability, no silent loss, offline tests, protected public API/parser and all 12 CI combinations, installed-wheel tests, documentation and maintainer review. Agree measurable acceptance criteria before implementation.

R5/R6 and F-001/F-002 remain documented debt; legacy numeric fix requires a later approved parser phase. No Phase 2B implementation or branch created by this review.

## Approved Phase 2B sequence — 5 December 2026

Phase 2A is closed at main `9f51b0d9689fb1fc2ffae93f56ae128b8342b1e4`; main CI 12/12 successful (run 47548029608). Phase 2B.0 is accepted with architectural amendments. Only 2B.1 is authorized.

| Gate | Scope | State |
|---|---|---|
| 2B.0 | Research and architecture planning | Accepted with amendments |
| 2B.1 | Exact-byte local ingestion and independent capture identity/replay validation | Authorized; final acceptance pending review and CI |
| 2B.2 | Format detection and physical report enumeration | Not authorized; actual-source review required |
| 2B.3 | Evidence-first metadata extraction | Not authorized; companion record contract requires separate approval |
| 2B.4 | Persistent source catalog and transactions | Not authorized; backend/byte storage decisions conditional on measured requirements |
| 2B.5 | Representative archive metadata validation | Not authorized; authorized source material required |
| 2B.6 | Final Phase 2B review and merge preparation | Not authorized |

2B.1 gates: exact bytes and digest, separate independent captures with nullable retrieval times, canonical same-ID compatibility, typed failures with no fabricated source, deterministic versioned serialization, unchanged 154 baseline cases and protected contracts, source/installed wheel checks, all 12 push and 12 PR jobs at reviewed HEAD, maintainer acceptance. Persistent R4 deduplication and conflict retention are explicitly deferred. R5/R6, F-001/F-002 remain; full financial reconciliation and release remain outside 2B.

## Phase 2B.2A acceptance and 2B.2B gate

Phase 2B.2A accepted 2026-12-05; Phase 2B.2B authorized solely for internal physical enumeration of the three reviewed Excel-compatible UTF-8 HTML single-occurrence profiles. Preserve 289 baseline cases and all accepted contracts. Require 24/24 private original-source outcomes on Linux and Windows, complete source and installed-wheel regression, exact protected blobs and 12/12 push plus 12/12 PR CI jobs at the reviewed HEAD. No archive-wide claim: the 2,881-member archive header inventory is not a content survey; complete survey required before 2B.5 acceptance. No subsequent milestone, merge, readiness change or release authorized.

## Phase 2B.3 authorized gate — 6 December 2026

Supersedes the earlier 2B.2 pending and 2B.3 not-authorized rows: 2B.2B/R and 2B.3A accepted; 2B.3B implementation authorized, final acceptance pending. Require complete source/installed tests, private comparison-v2, exact full-tree and staged replay, fresh pinned environments, actual Windows and Linux and new 24/24 CI. 2B.4 persistence, 2B.5 archive validation and 2B.6 remain separately gated. The 2,881 regular archive members are not a complete content survey; 24 representative originals cannot establish archive-wide support.

## CP07 candidate delivery boundary

M01–M07 implemented and accepted at checkpoint scope; M08 supplementary package evidence and M09 component verification delivered. Full baseline recovery resolved. Final candidate review and remaining environment/maintainer/CI verification precede any separate Phase 2B.4 authorization. No archive-wide compatibility or release claim.
