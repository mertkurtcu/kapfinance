# Kapfinance — Financial taxonomy and standardization proposal

## First standardization release

Registry `1.0.0` pairs stable Kapfinance account IDs with English and Turkish labels. It covers selected accounts from general-company, bank, insurance and finance-company statements. The ID describes the account's meaning and remains stable across registry releases. Keep published releases addressable by their original versions and allocate new IDs when account definitions change.

Pass an existing parser result to the internal `kapfinance._standardization.standardize_statement` function. The result retains the original statement and every parsed row. Its `observations()` iterator yields each physical cell in source order, with its account decision, as-filed amount, currency and scale. The original rows and cells provide labels, spans, periods, dimensions, value status and typed-row evidence. The original statement provides capture, filing snapshot, presentation scope and metadata provenance. A mapping neither rescales amounts nor establishes a common IAS 29 measurement basis between filings.

The first release uses the verified statement role sequence, source row class token, exact caption and relevant section, period and monetary context. Insurance premium rules additionally require the corresponding technical income row. Row tokens identify presentation positions in these exports. Official taxonomy concept QNames and taxonomy release metadata have not been established for the inputs. Turkish canonical display labels are available for all accounts, with explicit Turkish source aliases for selected general balance-sheet rows, exercised synthetically. The frozen source validation uses English statement captions.

Each decision records the registry version, source row token, reason and applicable rule IDs. An unknown locator or insufficient context stays unmapped. A known locator with contradictory context or a duplicate source locator stays conflicting. Multiple compatible account IDs stay ambiguous. A mapping can coexist with a blank or a conflicting display/title amount. Both are retained with the original value status and a missing amount.

### Release validation

The frozen reports were verified against their existing member SHA-256 records. Four additional finance-company reports were checked against the existing archive manifest. All 53 accounts and 92 rules were exercised across these inputs. The check retained every original parsed row and physical value cell, including blank and zero cells.

| Validation set | Reports | Mapped rows / parsed rows | Mapped cells / physical value cells |
| --- | ---: | ---: | ---: |
| Frozen general companies | 10 | 350 / 7,020 | 820 / 33,698 |
| Frozen banks | 10 | 230 / 3,400 | 880 / 20,028 |
| Frozen insurance companies | 4 | 64 / 1,860 | 152 / 5,664 |
| Targeted finance companies | 4 | 72 / 1,123 | 272 / 5,614 |

The remaining rows and cells in these samples were unmapped. Synthetic tests exercise ambiguous and conflicting mappings. Counts include physical placeholders and all dimensional cells. They measure assignment to an account, regardless of whether the original cell supplies a reported amount.

The [Phase 2G cumulative aggregate](PROJECT_STATUS.md#phase-2g-final-integration) lists 44 raw statement roles. The 13 roles with release rules account for 7,812 of its 12,990 enumerated statements. This comparison uses existing aggregate evidence at the role level. Cell-level mapping coverage was measured only on the frozen and targeted samples. Equity, off-balance-sheet, typed per-share, alternate banking, holding and split general-company roles have no rules in this release.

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
