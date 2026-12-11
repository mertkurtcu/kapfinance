# Kapfinance — Financial taxonomy and standardization proposal

## First standardization release

Registry `1.2.0` is the default in Kapfinance 2.1.0. It pairs 94 stable Kapfinance account IDs with English and Turkish labels and supplies 286 rules for core balance sheet, income, cash flow and equity accounts. The additional general balance-sheet and cash-flow rules use the role, row token, literal English caption, section and period kind from the original THYAO 2026 Q3 Excel export. Keep separate account IDs for different maturities and cash-flow categories. Covered templates include general companies, holdings, conventional and participation banks, insurers and finance companies. Internal callers can select a previous rule set with `REGISTRIES["1.0.0"]` or `REGISTRIES["1.1.0"]`. [THYAO 2026 Q3 disclosure](https://www.kap.org.tr/en/Bildirim/1691983)

Pass an existing parser result to the internal `kapfinance._standardization.standardize_statement` function. The result retains the original statement and every parsed row. Its `observations()` iterator yields each physical cell in source order, with its account decision, as-filed amount, currency and scale. The original rows and cells provide labels, spans, periods, dimensions, value status and typed-row evidence. The original statement provides capture, filing snapshot, presentation scope and metadata provenance. A mapping neither rescales amounts nor establishes a common IAS 29 measurement basis between filings.

Rules use the verified statement role sequence, source row class token, exact caption and relevant section, period and monetary context. Insurance premium rules require the corresponding life or non-life technical income row. Participation funds and profit share have their own IDs. Equity rules require a bound prior or current row block and retain every original ownership and component column. Opening, restated opening, closing and movement accounts have distinct IDs. Row tokens identify presentation positions in these exports. Official taxonomy concept QNames and taxonomy release metadata have not been established for the inputs. Turkish canonical display labels are available for all accounts, and synthetic tests exercise explicit Turkish source aliases for selected general balance-sheet rows.

Each decision records the registry version, source row token, reason and applicable rule IDs. An unknown locator or insufficient context stays unmapped. Contradictory evidence at a registered locator, a duplicate locator, or distinct mapped rows competing for the same account and physical period and dimension in a statement are flagged as conflicting. Multiple compatible account IDs stay ambiguous. The original rows and candidate IDs are retained for review. An account can be identified independently of whether its value cell is populated, blank or has a display/title conflict.

### Release validation

The replay checked all 24 frozen reports against the existing frozen member digests, plus four finance-company reports and nine variant reports against the existing archive manifest. The sampled variants covered split and alternate general-company, holding-company, alternate banking and participation banking templates. All 255 rules were exercised. The replay checked source cells with the Phase 2 evidence reader and verified that standardization returned every parsed row and cell in source order. Each sampled report had mapped populated observations in balance sheet, income, cash flow and equity.

| Validation set | Reports | Mapped / populated cells | Assigned / blank cells |
| --- | ---: | ---: | ---: |
| Frozen general companies | 10 | 4,114 / 18,585 | 474 / 15,113 |
| Frozen banks | 10 | 2,499 / 16,812 | 445 / 3,216 |
| Frozen insurance companies | 4 | 728 / 5,529 | 48 / 135 |
| Targeted finance companies | 4 | 892 / 4,466 | 148 / 1,148 |
| Targeted variants | 9 | 1,333 / 6,441 | 1,318 / 15,140 |
| Total | 37 | 9,566 / 51,833 | 2,433 / 34,752 |

Populated cells have a successfully parsed amount, including explicit zero. Each physical dimensional cell counts separately. The replay also retained one display/title conflict with an assigned account and a missing amount. The samples yielded no ambiguous or conflicting account assignments. Synthetic tests exercise both outcomes.

The existing Phase 2G cumulative aggregate lists 44 raw roles. The 40 roles with at least one release rule account for 12,671 of 12,990 enumerated statements. Cell-level coverage was measured only on the frozen and targeted samples. Off-balance-sheet, typed per-share and detailed account coverage remain outside the core rule set. See the [Phase 2G integration record](PROJECT_STATUS.md#phase-2g-final-integration).

## Historical design proposal

29 November 2026 | The following design preceded the implementation and records the longer-term taxonomy goals.

## Evidence and boundaries

Observed general, bank and insurance roles and repeated labels in 32 supplied reports. General exports are used by industrial, airline and investment-service issuers; bank and insurer templates vary structurally. Role/row classes such as `general_role_210015-row-4` are source presentation locators, not proven taxonomy concept IDs. Inspected ASELS markup lacks a verified official QName in that row. Do not invent an identifier or assert that row numbers remain stable. Obtain authoritative KAP/TFRS taxonomy artifacts, version metadata and reuse terms before certifying official mappings. Main headings in sampled documents English; typed EPS caption Turkish. Turkish equivalent labels not systematically verified, so no automatic translation-to-concept mapping.

## Mapping model

Keep original observations immutable; standardization creates separate `MappingResult` keyed by physical observation ID and taxonomy release version. Standardized account IDs are stable Kapfinance-defined identifiers with definitions, not claimed KAP IDs. Concept catalog stores statement applicability, unit, period type, semantic definition, parent relationship, sector/template constraints, reviewed TR/EN labels, source references and validity. Source concept table records exact official QName/ID and namespace/version when verified; fallback locator remains explicitly provisional. Rule table contains source namespace/version, role, subsection, original verified ID, exact labels/context/hierarchy/dimension constraints, output ID, evidence, reviewer, rule version and effective validity. Mapping is deterministic and versioned.

Hierarchy may be presentation or calculation; distinguish relationship type, order, evidence and applicability. Preserve source parent links and paths independent of standard taxonomy. Do not infer arithmetic from indentation or from parenthood. Standardized concept IDs cannot remove dimensions or source contexts. No account merge based solely on similar descriptions, translations, punctuation, fuzzy matches or row ordinal.

## Resolution algorithm (proposed)

1. Read original ID, language, role, hierarchy and dimension metadata from parsed observation; preserve all raw evidence.
2. Match verified official concept ID + source taxonomy version/namespace + valid sector/context/unit constraints against reviewed rules. If no official ID, use only explicitly reviewed contextual rule with role, exact label, hierarchy and dimension constraints plus source evidence; no generic label-only fallback.
3. Resolve to one standard concept if exactly one compatible reviewed mapping. If more than one, status `ambiguous`, list candidate IDs; if none, `unmapped`. If abstract or unsupported fact, appropriate `not_applicable`/diagnostic. Never drop observation.
4. Validate mapping unit, instant/duration, source section, dimension preservation and parent consistency. Record rule ID and taxonomy version. Reject incompatible or conflicting mapping.
5. Version changes create new mapping results; older mapping release stays queryable. Do not rewrite parsed source data. Retired IDs are retained with migration relationships; split/merge requires explicit rationale and compatibility review.

## Observed non-merge regression cases

| Source example | Risk | Required mapping outcome |
|---|---|---|
| ASELS 1688432 `Trade Receivables` in current vs non-current branches | Same label, different maturity | Distinct contextual concepts or explicit preserved maturity dimension; never one merged fact |
| ASELS `Owners of Parent` and `Non-controlling Interests` repeated in income/OCI | Profit vs OCI contexts | Distinct context and section; no label-only map |
| AKBNK 1688323 `Other` multiple bank cash-flow rows | Different activity/parent | Preserve row paths, unmapped if insufficient evidence |
| AKBNK assets TC, FC, Total | Composition mistaken for separate currencies or duplicate values | Same concept only if validated; dimensions remain distinct; no summation of total plus components |
| AGESA 1687702 repeated `Written Premiums (Net of Reinsurer Share)` | Life vs nonlife technical categories | Retain sector-specific branch; no broad revenue merge |
| A1CAP-ACP 1690050 general role | Sector inferred from template | Issuer sector and source template stored separately |
| ASELS typed EPS Turkish caption | Translation or monetary-scale mistake | Preserve typed caption, unit uncertainty; no guessed mapping or scale |
| ASELS 1561039 vs 1688432 2025 assets | Different filing / accounting basis | Mapping does not merge observation versions; publication retained |

Examples of internal ID naming *candidates only*: `general.assets.current.trade_receivables`, `general.assets.noncurrent.trade_receivables`, `bank.assets.total`, `insurance.life.written_premiums_net`. These are illustrative names, not verified concept assignments; no production mapping file exists yet. A common top-level concept can relate through reviewed crosswalks while original sector-specific distinctions remain queryable.

## Storage and change control

Start with reviewed UTF-8 JSON or CSV package resources, parsed by stdlib; JSON can represent nested constraints. Validate schema and uniqueness on load; deterministic results, no network dependency. Add mapping review checklist and source citations in code/docs. Taxonomy release has its own semantic version; schema changes and mapping changes distinguished. Every new or modified rule should have positive and negative fixture tests and documented rationale; no autogenerated fuzzy mapping in production. Provisional match suggestions may be generated offline for reviewer only, never automatically applied.

## Tests to implement after approval

- Exact verified identifier and version/context match; wrong version/sector/unit rejected.
- Repeated same label in current/noncurrent, life/nonlife, income/OCI and bank activity branches remains distinct.
- TR/EN labels map only under verified evidence; Unicode normalization used for search, not identity. Turkish dotted/dotless I handled deliberately.
- Unknown original ID, missing hierarchy, competing rules, changed row ordinal and taxonomy migration yield explicit statuses; all source observations preserved.
- All-zero and all-blank observations survive mapping and roundtrip; source trace unchanged.
- Mapping version reproducibility and backwards-compatible concept deprecation; no silently changed historical queries.
- Compare mapped/unmapped/ambiguous counts by role and period; review high-value unmapped accounts manually. Coverage is not correctness, and 100% mapping is not a target that justifies guesses.

Implementation prerequisites: approved architecture, official taxonomy evidence or explicitly bounded provisional scope, real Turkish fixtures, rights review. Suggested future commit: `feat: add versioned contextual taxonomy mapping and regression tests`. No tests executed for new mapping system because none has been implemented.
