# Kapfinance — Project status

**As of 29 November 2026** | Source baseline 1.1.10 | Phase 0 audit completed on uploaded snapshot; Phase 1 proposal awaiting approval.

| Area | Status | Evidence / next action |
|---|---|---|
| Repository snapshot | Inspected | ZIP comment `d76ad7aaec8bf96c1fc39c374126c9741a26077f`; live GitHub lookup 404, no parity verification. |
| Existing tests | Failing | Default collection error; temporary import-path workaround yields 2 passes / 2 failures. |
| Package build | Demonstrated locally | Wheel produced; installation and compatibility matrix not verified. |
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

Next: review and approve design, restore access to authoritative GitHub HEAD, then implement first incremental test/manifest changes. Suggested commit for this documentation set: `docs: audit archive and propose lossless financial data architecture`.
