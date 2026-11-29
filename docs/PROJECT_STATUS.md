# Kapfinance — Project status

**As of 29 November 2026** | Source baseline 1.1.10 | Phase 0 audit completed on uploaded snapshot; Phase 1 review completed; Phase 2A proposal awaiting approval.

| Area | Status | Evidence / next action |
|---|---|---|
| Repository snapshot | Inspected | ZIP comment `d76ad7aaec8bf96c1fc39c374126c9741a26077f`; original lookup 404; now resolved, see current review below. |
| Existing tests | Failing | Default collection error; temporary import-path workaround yields 2 passes / 2 failures. |
| Package build | Demonstrated locally | Wheel produced; installation and import smoke now verified in existing environment; compatibility matrix pending. |
| Archive inventory | Completed for supplied headers | 7,604 files, 761 groups, 11 periods, 520 duplicate group-period pairs. |
| Report structure research | Representative sample completed | 32 files; general, bank, insurer roles, dimensions, mixed-language caption, scale and version differences. Full-corpus cell audit pending. |
| Architecture and API | Proposed | See architecture, data dictionary and API design. Not approved or implemented. |
| Parser / taxonomy development | Not started | Approval gate; source taxonomy IDs and TR-language fixtures not verified. |
| KAP data access/redistribution | Unverified | Review terms and authorized source access before acquisition and redistribution. |
| Release | Not ready | Correctness, compatibility, CI and rights gates outstanding. |

## Documents

- `PROJECT_AUDIT.md`: baseline and findings.
- `ROADMAP.md`: milestones, acceptance criteria, commit sequence.
- `FINANCIAL_REPORT_SPECIFICATION.md`: archive evidence and parser requirements.
- `ARCHITECTURE.md`, `DATA_DICTIONARY.md`, `API_DESIGN.md`: proposed design contract.
- `TAXONOMY_DESIGN.md`: contextual mapping policy and planned regression cases.

## Decisions needing approval

Adopt staged local-file architecture with immutable raw documents, long-form observations and explicit legacy adapters; use Decimal for monetary parsing, unknown metadata rather than assumptions, and provenance-preserving report selection. Initially use standard library plus existing pandas/lxml dependencies; defer databases and optional exports. Do not publish raw report fixtures until permissions are verified.

## Work performed and limitations

Only temporary extraction, read-only inspection, baseline test/build commands and documentation creation. No repository implementation, tests, taxonomy mappings, GitHub commits, dependency changes or release. Sample evidence is not a statistically representative completeness estimate. Source financial notes and official taxonomy schemas were unavailable in this audit; no final determination of IAS 29 policy, currency denomination of every typed measure or public reuse rights. Archive dates reflect supplied data, not independently validated KAP retrieval.

Next: approve Phase 2A test foundation and immutable metadata plan before implementation. Suggested commit for this documentation set: `docs: audit archive and propose lossless financial data architecture`.


## Current architecture review — 29 November 2026

Primary source: https://github.com/mertkurtcu/kapfinance, main at `9d8a0e0a32a0e57cbd9d6cb2439a23fb338c493d`. All eight docs retrieved and reviewed; all ten non-docs Git blobs and eight local document blobs match. MIT and version 1.1.10 verified. Repository public, main unprotected. Connector metadata indicated push permission but actual branch creation and contents write returned 403; no remote changes made.

Reproduced on Linux Python 3.13.5: default pytest exit 2 (import error); temporary PYTHONPATH exit 1 (2 passed, 2 failed). Wheel built, installed to isolated target and imported outside checkout; synthetic corrected heading probes returned 1234 and 5000000. Lowercase ticker defect reproduced. No clean-venv, cross-platform or full-corpus validation. See `IMPLEMENTATION_PLAN.md` and `requirements-baseline.txt`.

Phase 2A proposed, pending approval: tests and immutable internal metadata/source identities only, no parser or public API changes. Later phases address actual metadata extraction and financial observations. Open issues: official KAP IDs/taxonomy, verified timezone, IAS 29 notes and price-level basis, Turkish fixtures, redistribution rights, compatibility policy and supported Python matrix. No new runtime dependencies or source changes. Documentation-only replacement files prepared locally due to write restriction.
