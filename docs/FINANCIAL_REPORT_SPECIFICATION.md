# Kapfinance — Financial report specification

**29 November 2026 | Observed archive format, version 0.1 (proposed)**

This is a specification of observed supplied KAP exports, not an official KAP schema or assurance that all KAP templates are covered. V = observed; P = parser requirement; U = unresolved. All examples use original filename identifiers and reported amounts, not market data. Amounts are unscaled unless stated.

## 1. Corpus and sampling

The two combined RARs contain 7,604 `.xls` members across 11 nominal quarters. Period counts: 2024 Q1 616, Q2 705, Q3 633, Q4 728; 2025 Q1 648, Q2 738, Q3 655, Q4 764; 2026 Q1 672, Q2 782, Q3 663. Separate quarterly RARs duplicate newer archive inventory by name/size/CRC. The archive has 761 report groups and 7,084 group-period pairs; 520 pairs have two filings. Unique numeric filename identifiers: 7,604. No claim of completeness against KAP itself.

32 purposively selected reports were extracted and inspected: ASELS (4), THYAO (4), A1CAP-ACP (4), AKBNK (8), AGESA (8), ADB-ADBNK (4). Main comparison periods 2024 Q1, 2025 Q3, 2025 Q4, 2026 Q3; ADB samples only latter two. These span industrial/defense, aviation, investment services, banking and insurance. All sampled documents have English main headings. The corpus's Turkish-language coverage, other sectors, non-calendar fiscal years and older export formats remain unverified. The samples are purposeful, not statistical.

## 2. Physical format and report metadata (V)

Despite `.xls` suffix, sampled files are HTML documents with Excel-compatible namespaces, `ProgId=Excel.Sheet`, `Generator=Microsoft Excel 11`, UTF-8 metadata, heading with issuer name, `Financial Report`, and body-level fields `Publish Date`, `Disclosure Type`, `Year`, `Period`. They are not binary Excel workbooks. Use byte/content detection, not extension alone. No script execution or network resource fetching; preserve bytes even if parsing fails.

Filename convention `<report_group>_<numeric_id>_<year>_<quarter>.xls`. E.g. `ASELS_1688432_2026_3.xls`: group ASELS, candidate disclosure ID 1688432, body year 2026 and period 3, published 27.10.2026 18:34:03, type FR, issuer heading ASELSAN ELEKTRONİK SANAYİ VE TİCARET A.Ş. Publication timezone is not embedded in this value: store literal and local timestamp, mark zone unresolved until policy/source verified. Filename ID is not proof of an authenticated KAP disclosure ID. Do not derive publication from file mtime or observation end date. Report-level dates and filename are cross-checked, not interchangeable.

`financial-header-table` precedes each statement, with `Presentation Currency` and `Nature of Financial Statements`. Metadata is section-scoped first; report-level summary only if consistent. Examples: `TL`, `1.000 TL`, `1.000.000 TL`; `Consolidated`, `Unconsolidated`. Preserve raw text; map confirmed TL to TRY, factors 1, 1000, 1000000. If unknown or conflicting, do not scale or guess. Other currencies not observed in this sample; explicit support requires real fixtures. Reporting currency does not equal functional currency automatically.

## 3. HTML structure and sections

Use outer tables (`//table[not(ancestor::table)]`) and direct rows, not every nested table. ASELS 1688432 has 8 outer tables (four metadata/data pairs) but 731 tables in total, mainly nested row label panels. Typical data row has `taxonomy-nondimensional-context-cell`, `taxonomy-field-title` (nested label), `taxonomy-footnote-cell`, then `taxonomy-context-value col-order-class-*` cells. Abstract/header rows differ, and typed rows use separate captions and additional cells. Read direct DOM cells; reconstruct row/column spans and explicit context relationships. Do not infer facts from nested tables themselves.

| Family | Observed role tokens | Layout / required handling |
|---|---|---|
| General | `general_role_210015`, `310003`, `520003`, `610000` | Balance sheet; combined profit/loss + OCI (split by headings while retaining role); indirect cash flow; equity movement matrix |
| Banks (AKBNK) | `banks_role_210011`, `210500`, `310017`, `420005`, `510007`, `610003` | Balance sheet with assets and liabilities/equity sections; separate off-balance-sheet items; TC/FC/Total per date on both roles; separate profit/loss and OCI; banking cash flow; equity |
| Insurer (AGESA) | `insurance_role_210004`, `310010`, `510004`, `610004` | Balance Sheet; Income Statement including technical/nontechnical sections; insurance cash flow; equity |
| Other financial (A1CAP-ACP) | general roles | Uses general template in these examples; sector must not be inferred from role alone. |

Role tokens are observed presentation layout IDs, not guaranteed stable official taxonomy concepts. Match role plus header/structure, and flag conflicts. General title examples: `Statement of Financial Position (Balance Sheet)`, `Statement of Profit or Loss and Other Comprehensive Income`, `Statement of cash flows (Indirect Method)`. Banking titles can include `(TFRS 9 Impairment Model Applied)`. Insurers have shorter `Balance Sheet`, `Income Statement`, `Cash Flow Statement`. The legacy four Turkish selectors do not match these English templates.

Equity tables have several header rows, `rowspan`/`colspan`, member hierarchies, `parent` and `column-id` attributes, and separate prior/current row blocks. Preserve every axis, row block and leaf header path. Example ASELS `Equity` → `Equity attributable to owners of parent [member]` → `Issued Capital`; NCI is a separate member. A rectangular flattened DataFrame without context is not sufficient.

## 4. Periods and columns (V)

ASELS 1688432 illustrates:

| Section | Current | Comparative | Extra columns |
|---|---|---|---|
| Balance sheet | 30.09.2026 | 31.12.2025 | None (instants) |
| Income/OCI | 01.01.2026–30.09.2026 | 01.01.2025–30.09.2025 | 01.07.2026–30.09.2026 and 01.07.2025–30.09.2025 |
| Cash flow | 01.01.2026–30.09.2026 | 01.01.2025–30.09.2025 | None |

ASELS 1561039 annual income has two full-year columns, not a Q4 standalone observation. Q1 duration can equal fiscal YTD and standalone quarter; record actual dates and source heading, not fabricated extra rows. Banks add `TC FC Total` under each instant; amounts reported in presentation TL units, not separate foreign currency-denominated amounts. Store TC/FC/Total as a reported dimension, don't sum all three; validate meaning against official template. For bank 1688323 total assets current TC 2,644,107 + FC 1,553,795 = Total 4,197,902 (million TL). Prior TC 2,302,894 + FC 1,256,056 = Total 3,558,950.

**P:** each cell has instant/duration with actual start/end, current/comparative role, column path and dimensional members. A report's nominal quarter is independent of its observations. Prefer reported quarter columns; derived quarters are opt-in, separate lineage, and only when same compatible accounting basis, currency, scope and taxonomy are verified. Never subtract two different IAS 29 measurement bases silently.

## 5. Accounts, numeric values and missingness

ASELS cash row class `general_role_210015-row-4`, label `Cash and cash equivalents`, note 3; current display `31.845.162`, nested `title="31845162"`; prior `36.159.144` / `36159144`. Scale 1,000 TL means current 31,845,162,000 TRY. `Total assets` current 618,870,910 in thousand TL. Preserve original text, title, raw parsed Decimal, scale, normalized Decimal, footnote, label class, role, row ordinal, and source path. Numeric title is useful evidence, not unconditionally trusted; compare with locale-aware displayed number. Punctuation is Turkish-style even in English headings. Negative values exist (`-7.946.636`); blank and literal `0` are distinct. Unknown punctuation, dashes and ambiguous values require explicit status; avoid float conversion or guessing meaning from label signs.

Repeated populated labels in ASELS balance sheet include `Trade Receivables`, related-party receivables and `Other Receivables` in current/non-current branches. Banks have repeated `Other`, `Loans` and `Public Debt Securities`; insurer technical life/nonlife headings contain repeated written/earned premium labels. Preserve contextual hierarchy and occurrence ordinal. Row role/ordinal and label classes are not a verified stable concept ID. No official account QName was observed in the inspected ASELS row markup; only role/row locators and presentation labels. Investigate authoritative taxonomy artifacts before assigning any official IDs. Do not derive parents from row number alone; retain explicit DOM cues, confidence and unresolved hierarchy.

ASELS 1688432 typed EPS: parent `general_role_310003-row-66` has blank cells; following `new-type-row` has Turkish caption `Sürdürülen Faaliyetlerden Pay Başına Kazanç (Zarar)` and display `580,50000000`, `331,46000000`, `246,21000000`, `135,57000000`, without numeric title in those cells. These are not ordinary monetary totals; don't multiply by the report's thousand factor. Capture typed caption and parent; mark exact unit/denomination unknown until authoritative evidence. This is actual mixed-language structure, not evidence of full Turkish export compatibility.

Counts of direct context-value cells on rows with `taxonomy-field-title` (excludes typed-caption rows and nonfact headers; counts are structural diagnostics, not full observation totals):

| Example / section | Cells | Blank | Literal zero |
|---|---:|---:|---:|
| ASELS 1688432 balance | 578 | 402 | 11 |
| ASELS 1688432 income/OCI | 568 | 400 | 36 |
| AKBNK 1688323 bank balance sheet | 570 | 0 | 189 |
| AGESA 1687702 balance | 534 | 2 | 313 |
| AGESA 1687702 income | 536 | 0 | 190 |

A blank indicates a blank source cell, not necessarily zero, non-applicable or not disclosed. Preserve status; interpretation needs context. `presentation-disabled` is a source marker, not a deletion instruction. Abstract rows are structural, not invented observations. Unknown row types and extraction mismatches must be counted and quarantined.

### Phase 2C initial balance-sheet parser

The internal `parse_balance_sheet` entry point takes an ingested source and its enumeration and metadata interpretations. The existing SQLite catalog can supply all three inputs after reopening. The parser replays the proofs and selects the general-company balance-sheet role `general_role_210015`. It emits immutable rows in original order, with physical row and cell ordinals, exact decoded label, footnote and value literals, title attributes, and hashed byte ranges into the captured source. Duplicate labels and separate filings retain their separate occurrences.

The supported grid has one header row with a three-column stub and two unit-width column-context cells. Account rows have a nondimensional stub, label, footnote and two unit-width value cells. A physical value gets a context only when the row aligns with that grid. Context links retain the original header and metadata decisions, including unresolved dates. Unsupported layouts and missing physical cells produce issues. A physical blank receives its own value status.

The shared parser checks any explicit value-cell column-order marker against its physical slot. A conflict records a grid mismatch and preserves the row's values and source evidence with the period associations unresolved.

The parser constructs exact `Decimal` amounts from the export's dot grouping and decimal commas. It preserves title evidence and withholds amounts for display/title disagreement or unsupported spellings. Amounts stay in reported units. Currency, scale and scope come from the verified statement presentation and can be unresolved. Synthetic tests cover catalog replay and historical captures. The [Phase 2C validation results](PROJECT_STATUS.md#phase-2b-closure-and-phase-2c-start) cover the 10 frozen general-company reports. Persistent value snapshots, complex grids and taxonomy mapping remain future work.

### Phase 2C income statement and other comprehensive income

The internal `parse_income_statement` entry point reads `general_role_310003` using the same source replay, cell evidence, numeric parsing and grid checks as the balance-sheet parser. It preserves the combined role and links rows to their observed profit or loss or other comprehensive income heading. It accepts the two- and four-column grids. Each value retains the explicit start and end dates, current or previous relation, and any source `3 Months` heading. The unqualified current and comparative columns retain their reported cumulative dates, including in Q1. Quarterly derivation and IAS 29 measurement-basis comparisons are outside this increment.

The supported typed per-share rows retain the original nested caption, exact decimal display, and evidenced link to the preceding typed account row. Their denomination and scale remain unresolved. Ordinary monetary rows use the statement's observed presentation currency and scale. See [income statement validation](PROJECT_STATUS.md#phase-2c-income-statement-validation) for coverage and within-column reconciliation.

### Phase 2C indirect cash flow statement

The internal `parse_cash_flow_statement` entry point reads `general_role_520003` using the shared proof replay, two-column grid and decimal parsing. It preserves the reported cumulative start and end dates for both periods, signed amounts in the statement's presentation units, and the original labels and evidence for exchange-rate and inflation effects. Blank effect cells remain missing. Quarterly derivation and cross-period measurement-basis comparisons are outside this increment.

Cash flow reconciliation uses exact reported operands from the same column and skips an equation when an operand is blank. The [cash flow validation record](PROJECT_STATUS.md#phase-2c-cash-flow-validation) states which effects were reported and which equations could be evaluated.

### Phase 2C cross-statement reconciliation

Candidate pairs use values from the same captured filing and require matching statement scope, currency, monetary scale, and compatible dates and periods. Income and cash flow profit comparisons require identical duration boundaries and current or comparative relation. Cash flow closing balances require a balance-sheet instant at the period end. Opening balances require a balance-sheet instant immediately before the duration start. A comparison also requires source evidence that both measurements use a common basis. Caption cues, shared filing identity and matching monetary units alone leave that basis unresolved.

Missing or incompatible contexts, blank operands and unestablished measurement bases make a check unavailable. A reconciliation failure requires a mismatch between comparable reported values. The [integration record](PROJECT_STATUS.md#phase-2c-final-integration) reports the candidate screening outcomes separately from the earlier within-statement checks.

### Phase 2D banking balance sheet

The internal `parse_banking_balance_sheet` entry point reads `banks_role_210011` through the shared proof replay, value parser and byte-backed evidence. It preserves original asset and liability/equity section headings, row labels and notes. The two-row header binds each TC, FC and Total cell to a verified current or comparative instant. A value exposes its period in `context` and its qualifier and qualifier evidence in `dimension_context`. Both associations require a proven header and matching physical row, including agreement with any explicit column-order markers.

Amounts stay in the statement's reported presentation currency and units. Scope comes from the same statement's presentation. The parser preserves each component as reported, including blanks and literal zeros. A broken grid leaves the value's period and dimension unresolved and records a layout issue. See the [Phase 2D validation record](PROJECT_STATUS.md#phase-2c-closure-and-phase-2d-banking-balance-sheet) for exact reconciliation results and sample limits.

### Phase 2D banking off-balance-sheet items and profit or loss

The internal `parse_banking_off_balance_sheet` entry point reads `banks_role_210500` with the same instant and TC/FC/Total bindings as the banking balance sheet. Each reported value retains its dimension, date and statement units, and a missing component stays missing.

The internal `parse_banking_income_statement` entry point reads `banks_role_310017` using the shared two- and four-column duration layouts. The source establishes the cumulative and explicitly labeled three-month periods. Typed per-share rows retain their caption, parent and exact reported amounts. The per-share denomination and scale remain unresolved. The report presents OCI in a separate role. See the [banking validation record](PROJECT_STATUS.md#phase-2d-banking-off-balance-sheet-and-income-validation) for coverage and reconciliation results.

### Phase 2D banking OCI and cash flow

The internal `parse_banking_oci_statement` entry point reads `banks_role_420005`. It preserves the profit row, the reclassifiable and non-reclassifiable OCI rows, and total comprehensive income in each reported cumulative or explicitly labeled three-month period.

The internal `parse_banking_cash_flow_statement` entry point reads `banks_role_510007` with the sampled two-column duration grid. It preserves the original banking, investing and financing headings and the distinct reported exchange-rate and inflation-effect rows when present. It keeps the net movement and opening and closing cash rows in their reported column contexts. The [banking OCI and cash flow validation record](PROJECT_STATUS.md#phase-2d-banking-oci-and-cash-flow-validation) documents the within-column checks and sample limits.

### Phase 2F statement of changes in equity

The internal `parse_equity_statement` entry point reads the enumerated general-company, bank or insurance equity role. The source period cell's `rowspan` establishes its row block. Each aligned value exposes that period context and an ordered column dimension path, including blank subtotal headers and collapsed group subtotals. Header cells, account and movement labels, notes and amounts retain exact decoded text and byte-span evidence. Raw header attributes and the reported value-column markers provide the column bindings.

Each filing retains its own capture, statement scope, reporting currency and scale. The opening, adjustment, restated opening and closing rows remain distinct. Movement descriptions use the original account labels. Unproven row or column layouts, including rows shifted by an unexpected `rowspan`, leave the affected value bindings unresolved and retain the physical cells. Within-block reconciliation uses the reported units and requires every operand. Source discrepancies remain as filed, with exact signed residuals recorded separately in the [final integration record](PROJECT_STATUS.md#phase-2f-final-integration). Cross-period and cross-filing IAS 29 measurement-basis comparability remains unverified.

## 6. Filing versions, scope, inflation and restatements

Examples: AKBNK 1688323 consolidated and 1688326 unconsolidated; AGESA 1687702 unconsolidated and 1687704 consolidated; ADB-ADBNK 1700868 unconsolidated and 1700870 consolidated. All respective pairs are 2026 Q3. Do not label either as duplicate or choose first. A1CAP-ACP 1298196 was unconsolidated in 2024 Q1; 1690050 is consolidated in 2026 Q3. Historical scope is not a company-level constant.

Scale changes: AKBNK 1551575 (2025 Q4) has 1,000 TL, 1688323 (2026 Q3) has 1,000,000 TL; ADB-ADBNK similarly changes. THYAO samples use 1,000,000 TL, ASELS 1,000 TL, AGESA and A1CAP-ACP TL. Preserve original values and scoped scale even after normalization.

ASELS 1561039 (published 24.02.2026 18:27:36) reported 31.12.2025 total assets 431,587,329 thousand TL. Later 1688432 (published 27.10.2026 18:34:03) reports the same date as comparative: 536,532,103 thousand TL. Cash similarly differs: 29,086,476 vs 36,159,144 thousand TL. This verifies changing observations for the same economic date; it does not by itself prove the reason or an amendment relationship. Net monetary position line in 1688432: -7,946,636 thousand TL current YTD; A1CAP-ACP 1690050 cash flow has `INFLATION EFFECT ON CASH AND CASH EQUIVALENTS` -410,358,872 TL. Equity includes `Other Restatements`, `Adjustments Related to Errors`, policy changes, and insurer `Restated Balance`. These are evidence of accounting presentation/reconciliation fields, not enough to establish full IAS 29 policy, price index or restatement basis. Notes and authoritative guidance needed; retain unknown basis and raw markers.

**P:** append-only versions, separate report publication from measurement date, preserve comparative snapshots. No overwrite, latest-only database or point-in-time leakage. Distinguish duplicate bytes from same logical account/date/context and conflicting reported values. Store both conflicting facts; label a filing a correction/supersession only with evidence, not just later publication.

## 7. Validation and unsupported formats

| Case | Required outcome |
|---|---|
| Valid general / bank / insurance role | Every applicable leaf context cell parsed or explicitly quarantined with locator |
| Nested label/footnote tables | Not parsed as standalone financial sections |
| Missing or conflicting header/currency/scale | Issue with original evidence; normalized values withheld |
| Duplicate labels / scope / report versions | Multiple immutable observations; no first/last aggregation |
| Multilingual label, typed EPS, equity dimension | Preserve raw language/caption/path; unsupported normalization flagged |
| Malformed HTML / binary XLS / unknown role | Retain raw document; typed diagnostic; never misclassify as empty valid report |
| Valid rounding reconciliation | Check only comparable contexts and report tolerance; discrepancies not auto-corrected |

Regression fixtures should cover all six groups and four selected periods, plus actual Turkish export and additional sectors when obtained. For raw data redistribution, secure rights first; synthetic structurally faithful fixtures may be committed after review. Full corpus validation: count source rows and expected leaf cells per role, distinguish null/zero/invalid, compare sampled values independently, record per-report parse statuses. No new parser implemented as part of this specification.

## Phase 2B.2A independently reviewed physical export profiles (accepted 2026-12-05)

Twenty-four privately reviewed original UTF-8 HTML byte streams from four nominal filename quarters established complete single physical occurrences: 10 general layouts (4 header/statement pairs), 10 bank layouts (6), 4 insurance layouts (4). The approved internal adapter requires explicit HTML/head/body, Excel-compatible head markers and inert Office comment, issuer/title and four ordered report-level labels, complete direct paired financial-header-table and financial-table containers, recognized role order and explicit closure. Nested taxonomy-title-panel tables belong to statement regions; fixed nested table/row counts or uniform scope/currency literals are not boundary proof. Role-1 abstract headings are not universal. These are structural observations, not verified taxonomy IDs, issuer authenticity or financial completeness. No original sources or private locators published. Alternate encoding/BOM, binary workbook, Turkish export and genuine multi-report structures unsupported by the initial adapter. Only sample bytes were reviewed, not all 2,881 declared archive members or the broader 7,604-member historical corpus.
