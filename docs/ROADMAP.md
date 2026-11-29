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

GitHub revision `9d8a0e0a32a0e57cbd9d6cb2439a23fb338c493d` reviewed; all eight documents and ten non-docs blobs match prior audit artifacts. Phase 1 review complete, approval pending. The following sequence supersedes the earlier broad Phase 2 increment order.

| Gate | Work | Exit |
|---|---|---|
| 2A | Test foundation and immutable source metadata models | Normal pytest green; original cases retained; source identity and immutable metadata tests green; wheel install/import; legacy API, parser, MIT and runtime dependencies unchanged. |
| 2B | Source catalog and metadata extraction | Real report metadata corroborated with filename; unknown/conflict evidence retained; all locators preserved. |
| 2C | General statement parser | Current/comparative contexts, units and source cells accounted for. |
| 2D | Banking | TC/FC/Total and separate scope retained. |
| 2E | Insurance | Technical/nontechnical contexts preserved. |
| 2F | Equity and typed dimensions | Expanded headers and typed units preserved or explicitly quarantined. |
| 2G | Full archive validation | Coverage and reconciliation report, no silent drops. |

See `IMPLEMENTATION_PLAN.md` for proposed contracts, file changes, reproducible baseline, regression matrix and commits. `requirements-baseline.txt` records observed development environment versions (clean reproduction pending). No code or test changes until approval. GitHub documentation writes were denied HTTP 403; this is a proposed replacement file, not a committed update.
