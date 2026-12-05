# Kapfinance — Prioritized roadmap

29 November 2026 | Proposed; scope is financial data infrastructure only.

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
