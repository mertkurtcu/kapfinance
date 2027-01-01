# Kapfinance — Project status

## 2.3.0 release preparation

The [Company, Report and Catalog changes](V2_3_0.md) are available for review.
The [release checklist](RELEASE.md) records the local candidate artifacts,
verification results and outstanding publication steps.

The [2.2.0 local archive release](V2_2_0.md) is the compatibility baseline.

## Historical status on 11 December 2026

Phases 2–5 closed. The 2.0.0 candidate was verified for manual PR review.

## Phase 6 release verification

On Windows CPython 3.14.0, all 1,316 source tests and all 1,316 tests
against the installed wheel passed. Python 3.9 grammar validation passed
for the package modules. Both distributions passed strict Twine checks,
package member inspection, and dependency checks after installation.

Both installed distributions reproduced the four README statement calls
by replaying the accepted THYAO export and verified exact source bytes and
offline equality. The clean sdist installation also verified legacy local
file parsing on pandas 3.1.2. The release preserves the MIT license and
runtime dependency declarations. The [release checklist](RELEASE.md)
contains the artifact hashes and procedure for publication after approval.

## Phase 5 closure and Phase 6 start

Phase 5 was formally accepted and merged through PR #10 at main HEAD
`a23b240a6164d6bb5bbd6e1f64fdccd31e013351`. Phase 6 starts from that commit
on `feature/phase-6-release`. The [release checklist](RELEASE.md)
records the version decision, release checks and publication procedure.

## Phase 5 final integration

`Company` acquires the English Excel exports for the latest quarter in
KAP's rolling public results. It checks the reported discovery window and
rejects results that omit previously visible filings for the latest quarter.
The four-disclosure limit raises before report acquisition. Historical
selection and publication cutoffs require adequate local catalog coverage.
Exact cached versions remain addressable by report ID.

The cache preserves source bytes, publication metadata and provenance.
Refresh rechecks issuer identity and the listed exports. Offline queries
identify the saved snapshot and require all of its selected exports to have
been verified against that discovery. Public access is rate-limited and
honors server-requested pauses.

The live VAKFN 2026 Q3 filing returned 225 balance sheet, 172 income,
44 cash flow and 289 equity observations. Offline replay reproduced all four
DataFrames and the cached export matched its source digest. Replaying the
previously captured THYAO 2026 Q3 export through final integration returned
289, 284, 208 and 651 observations respectively. Synthetic acquisition and
offline replay cover general companies, banks, insurers and finance
companies. [VAKFN filing](https://www.kap.org.tr/en/Bildirim/1687608)
[THYAO filing](https://www.kap.org.tr/en/Bildirim/1691983)

On Windows CPython 3.14.0, all 1,316 source tests and all 1,316 tests
against the offline-built, non-editable wheel passed. The installed suite ran
outside the checkout and checked both public entry points.

## Phase 4 closure and Phase 5 start

Phase 4 was formally accepted and merged at main HEAD
`ac8975c76bd8459d20a0219152aa0365e6d1ea2d`. Phase 5 starts from that commit
on `feature/phase-5-kap-acquisition` and adds low-volume public KAP acquisition
and local SQLite caching to the [Company API](COMPANY_API.md).

## Phase 4 final integration

The `feature/phase-4-public-api` branch exposes read-only statements from
existing local catalogs. The release review corrected date-range queries
that could be blocked by filing ties outside the requested range. Within a
relevant quarter, filing selection still precedes the observation-date
filter so a range cannot revive a superseded filing. The installed-wheel
smoke check now verifies both public entry points.

The [Company API](COMPANY_API.md) retains physical report identity,
source spans, original account labels, units and dimensions. Optional
standardization preserves unmapped and conflicting observations alongside
mapped accounts. Publication cutoffs are end-of-day on the source calendar.

The README and API guide examples passed against synthetic catalogs and four
existing private THYAO filings. The four default queries returned 289 balance
sheet, 142 income statement, 208 cash flow and 651 equity observations for
2025 Q4. The 4 August 2026 cutoff selected two eligible filings. The 2026 Q2
income example retained four distinct reporting intervals, with identical
original observations in both account modes.

On Windows CPython 3.14.0, all 1,298 source tests and all 1,298 tests against
the offline-built, non-editable wheel passed. The wheel suite ran outside
the checkout.

## Phase 3 closure and Phase 4 start

Phase 3 was formally accepted and merged through PR #8. The accepted `main`
HEAD is `c0caf1108e5cc237827d4236987f14fce0b38788`. Phase 4 starts from this
commit on `feature/phase-4-public-api` and exposes the existing registry,
parsers and catalog through the public [Company API](COMPANY_API.md).

## Phase 3 final integration

The Phase 3 branch implements the internal standardization registry `1.1.0` with 63 bilingual canonical accounts and 255 contextual rules. The release adds core equity and finance cash-flow accounts and covers the reviewed general, holding and bank variants. Competing source rows for the same canonical account and physical statement context retain their candidates and conflicting status. The source and metadata records retain the original amounts, periods, presentation and filing versions.

The final replay covered the 24 frozen reports and 13 targeted members from existing archive evidence. It mapped 9,566 of 51,833 populated cells and assigned accounts to 2,433 of 34,752 blanks. The Phase 2G cumulative aggregate was used to check statement-role coverage. See [release validation](TAXONOMY_DESIGN.md#release-validation) for the denominators and scope.

Windows CPython 3.14 passed 32 focused tests, all 1,286 source tests, and all 1,286 tests against the offline-built wheel installed outside the checkout.

## Phase 2 closure

Phase 2G and Phase 2 were formally accepted and merged through PR #7 at accepted main HEAD `e58fca2734d20a04f9363611c6304729b1b19d1c`. The closing evidence covers 2,881 verified original archive reports and 12,990 enumerated statements. Extraction was verified for 12,906 statements and for every statement in 2,809 reports. The 19,064 older extracted-only files remain unverified. See the [Phase 2G integration record](#phase-2g-final-integration) for the recorded findings and coverage limits.

Phase 3 starts from the accepted main commit on `feature/phase-3-financial-standardization` with an internal [financial account registry](TAXONOMY_DESIGN.md#first-standardization-release).

## Phase 2F closure

Phase 2F was formally accepted and merged through PR #6 at `74c42f91ded9964098895be3758e0abc088b79a8`. The merged scope covers internal statements of changes in equity for general companies, banks and insurance companies, including source-backed row blocks and column dimensions. Phase 2G starts from this commit on `feature/phase-2g-archive-validation`.

## Phase 2G archive pilot

The pilot selected 100 unique members of the original SHA-256-pinned RAR. Selection used a fixed SHA-256 ordering of member locators within filename-based sector and nominal period strata, with one member per issuer group within each stratum. The 24 frozen references were excluded by locator and digest. All 100 extracted copies matched the original member SHA-256 and byte count and passed the catalog source round trip. The selection manifest is retained outside Git. The table uses source-verified sector and nominal period metadata.

| Enumerated sector | 2025 Q4 | 2026 Q1 | 2026 Q2 | 2026 Q3 | Reports | Statements |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| General companies | 7 | 8 | 10 | 7 | 32 | 128 |
| Banks | 5 | 4 | 5 | 7 | 21 | 126 |
| Insurance companies | 4 | 4 | 4 | 4 | 16 | 64 |
| Total | 16 | 16 | 19 | 18 | 69 | 318 |

Enumeration stopped on 24 role conflicts and seven incomplete statement pairs. All 318 enumerated statements had verified source evidence, context bindings, currency, scale and scope. Extraction completed without value conflicts for 315 statements, including every statement in 66 filings. The 154,392 physical cells included 72,098 numeric values, 32,365 explicit zeros within those numeric values, 82,278 blanks and 16 display/title conflicts. The pilot found no parser defects in its checked layouts. The statement-level monetary scale did not establish a denomination for 596 typed cells. One nominal period differed from the observed coverage-end calendar bucket.

Reconciliation matched 8,582 equations exactly and found zero arithmetic discrepancies. Of 3,015 unavailable checks, 69 were cross-statement checks without evidence of a common measurement basis. Missing, blank, ambiguous or unverified operands prevented the remaining checks. The targeted cash-flow replay included the separate inflation effect shown between opening and closing cash, resolving the first pass's incomplete equation. Of 138 cash bridges, 126 matched exactly and 12 had a blank operand. The 16 display/title discrepancies came from three reports and remain as filed.

The pilot establishes coverage for these four reporting periods and the configured rules on admitted layouts. It leaves the 31 unenumerated layouts, typed denomination, and cross-statement measurement basis open. The 11 focused tests passed. The [archive validator guide](ARCHIVE_VALIDATION.md) describes the input contract and how to triage findings.

### Phase 2G coverage follow-up

| Original diagnostic | Source finding | Reports |
| --- | --- | ---: |
| Role conflict | General-company income and OCI in two separately paired statements | 17 |
| Role conflict | Participation-bank role sequence | 2 |
| Role conflict | Alternate banking role sequence | 1 |
| Role conflict | Finance-company role sequence | 4 |
| Incomplete statement pair | Empty physical equity-header row covered by rowspans, including three split general-company layouts | 7 |

The archive profile requires an exact reviewed role sequence and original statement anchors. Equity header continuation requires proof of slot coverage through the empty row. The row keeps its original ordinal and source span. The original profile and its replay contract remain available, including for the original rejected interpretations.

The targeted rerun recovered 27 of the 31 report enumerations and metadata snapshots, bringing the recorded pilot coverage to 96 of 100. The recovered reports added 136 physical statements. Existing parsers read 78 of those statements and verified source evidence and bindings for 54,074 cells. Extraction succeeded for 77 statements. Four title-only cells with empty display text in one balance sheet remained unresolved. The other 58 statements have source-backed enumeration and metadata with no admitted cell parser for their raw roles. Four structurally complete finance-company reports remain unsupported. The rerun recorded zero ambiguous sources and zero parser or catalog defects among the 31 cases.

The three originally flagged reports contained nine conflicts in general-company income, five in insurance income and two in general-company equity. All 16 had numeric display and title values with the same sign and different magnitudes. The values did not match the tested powers-of-1,000 scaling or direct rounding and truncation comparisons at the visible precision. The source bytes establish both literals. The reported amount stays missing for each conflict.

### Phase 2G statement parser follow-up

| Sector or layout | Roles admitted | Statements covered |
| --- | --- | ---: |
| General companies with split statements | Profit or loss and other comprehensive income | 40 (20 per role) |
| Participation banks | Balance sheet, off-balance sheet, profit or loss, other comprehensive income, cash flow and changes in equity | 12 (2 per role) |
| Alternate banking | Balance sheet, off-balance sheet, profit or loss, other comprehensive income, cash flow and changes in equity | 6 (1 per role) |
| Finance companies | Balance sheet, off-balance sheet, profit or loss, other comprehensive income, cash flow and changes in equity | 24 (4 per role) |

The targeted rerun covered 27 affected reports. All 27 passed source identity, enumeration and metadata verification, and 26 completed extraction for every statement. Existing period-column, TC/FC/Total grid, and equity row-block checks were applied to the original role tokens. All 142 statements had an admitted parser. The independent reader matched source evidence and bindings for 64,460 cells with zero parser mismatches. Extraction verified 141 statements.

The one unresolved balance sheet contains four whitespace-only displays, each with a zero-valued title on an empty nested element. The parser preserves the display whitespace and title evidence separately and leaves each amount missing. These cells do not count as explicit financial zeros.

Together with earlier targeted results, the pilot covers enumeration and metadata for 100 of 100 reports and parsing for 478 of 478 statements. Extraction verified every statement in 96 reports, with 474 statements verified in total. All pilot layouts have admitted parsers. The remaining four statements contain the previously recorded 16 display/title conflicts or four title-only cells. The new archive adapter version preserves the historical replay rules and original report and statement mappings. The 88 focused tests passed. The scope remains the selected pilot and its verified layouts.

### Phase 2G full-archive coverage remediation

The original validation inventoried 2,881 unique original RAR members. The targeted rerun processed 95 distinct members and reused 2,786 prior results. Its third archive adapter retained original report references and statement byte mappings. Checks for the 27 already-enumerated reports confirmed that existing mappings, non-target statement results and source cell counts survived the update. The original validation results and catalog versions remain available.

| Original finding | Source cause | Recovered |
| --- | --- | ---: |
| Unrecognized role sequence | General-company alternate cash flow (24), alternate separate OCI (8), or alternate combined income (4) | 36 reports |
| Statement-role conflict | Three exact holding-company role sequences, occurring in 24, four and four reports | 32 reports |
| Unsupported balance-sheet grid | Explicit `Pre-Previous Period` instant in 22 general-company, three banking and two finance-company statements | 27 statement layouts |

The rerun matched source evidence and context bindings for all 258,519 cells across 445 statements, with zero parser mismatches or catalog failures. Every affected report passed enumeration and metadata verification. All affected layouts were supported, and 443 statements passed extraction verification. The remaining two had display/title conflicts.

Cumulative coverage is 2,881 reports with verified enumeration and metadata, 2,809 reports with every statement extraction verified, 12,990 supported statements, and 12,906 statements that passed extraction verification. All 7,281,665 source cells have verified evidence and context bindings. The retained findings include 327 display/title conflicts, 172 title-only cells, 37,966 cells with unresolved denominations, and 29 nominal-versus-coverage calendar differences. Unresolved amounts remain missing wherever their source representations conflict or lack a displayed amount. Reconciliation records 89,654 exact equations, 121 source-level differences, and 166,506 unavailable checks. The targeted changes passed 141 distinct focused tests.

### Phase 2G final integration

The archive scope comprises 2,881 verified original RAR members from 2025 Q4 through 2026 Q3. Two byte-identical copies were excluded. The 19,064 older files in 35 extracted-only historical folders have no verified original archive in this run and remain unverified. All 2,881 source identities, catalog integrity checks, enumerations and metadata records passed. All 12,990 statements have supported layouts and all 7,281,665 source cells have verified evidence and bindings.

| Value finding | Statements without complete extraction | Reports without complete extraction |
| --- | ---: | ---: |
| Display/title conflicts only | 49 | 41 |
| Title-only cells only | 21 | 17 |
| Both findings | 14 | 14 |
| Total | 84 | 72 |

This leaves 12,906 verified extractions and 2,809 fully extracted reports. The 327 display/title conflicts and 172 title-only cells retain both source witnesses and missing amounts. Denominations remain unresolved for 37,966 typed cells, and 29 nominal-period versus coverage-end calendar differences remain recorded. Reconciliation had 89,775 evaluable checks, with 89,654 exact results and 121 equity ownership differences in reported units. Another 166,506 checks were unavailable. These findings remain in the validation record.

The integration review covered the CLI, versioned adapters and shared statement parsers. The independent verifier previously classified an unrecognized period label as a parser mismatch when its physical column was proven. It now verifies the column evidence, retains the unresolved period status and still rejects a shifted binding. A synthetic regression reproduced the error and verifies the correction. The archive results contain no statement with this unresolved-period finding. The integration also restored the legacy diagnostic for a qualifier on an unapproved role.

The compatibility audit checked the manifest, captures, enumeration and metadata links, role sequences, statement geometry and applicability of the new profile against all 2,786 reused result records. There were 1,686 original-profile and 1,100 archive-v2 records. All 95 archive-v3 replacement records were also checked. Source-backed enumeration and metadata replay passed in 11 stored cases across these three profiles. The earlier comparison established identical report and statement mappings for the 27 remediated balance-sheet grids. Historical adapter compatibility is covered by the synthetic catalog replay tests. These checks used the existing results and scoped replays.

On Windows with CPython 3.14.0, lxml 6.1.1 and libxml2 2.11.9, the full source and non-editable installed-wheel suites each ran once. Each recorded 1,272 passes and one failure for the same legacy qualifier error message. With the message restored, that regression passed against the final source and a freshly built wheel installed outside the checkout. Installed identity and dependency checks passed. The final wheel SHA-256 was `25550c3b4418d367236587529edf2908e3d3fc90e49f3cdf92f743713f6c6609`.

## Phase 2E closure

Phase 2E was formally accepted and merged through PR #5 at `dc9e8813f38e305e01b57cd575c58855a1bcdc8b`. The merged scope covers the three internal insurance statement parsers. Phase 2F starts from this commit on `feature/phase-2f-equity-dimensions`.

## Phase 2F equity statement validation

All 24 frozen reports matched their original RAR members byte for byte and matched the frozen member SHA-256 records. The independent standard-library HTML reader traced the source header parent tokens, matched every physical value marker and compared labels, notes, byte spans and hashes, exact amounts and blanks, period blocks, header paths, presentation currency, scale and scope. All 48 period blocks matched. There were zero parser mismatches and zero layout issues in the sample.

| Sector | Reports | Matched cells / source cells | Numeric | Blank | Explicit zero |
| --- | ---: | ---: | ---: | ---: | ---: |
| General companies | 10 | 19,468 / 19,468 | 14,004 | 5,464 | 12,389 |
| Banks | 10 | 5,848 / 5,848 | 4,329 | 1,519 | 3,170 |
| Insurance companies | 4 | 1,664 / 1,664 | 1,536 | 128 | 1,187 |

Reconciliation compared exact reported units within each row block. The checks used opening adjustments, restated opening balances, movement subtotals where the layout supplies them, closing balances, and reported equity attributable to owners plus non-controlling interests. An equation was unavailable when any required operand was blank. Rollforwards used reported restated openings and counted each movement subtotal once.

| Sector | Rollforward exact / differences / unavailable | All equations exact / differences / unavailable |
| --- | ---: | ---: |
| General companies | 400 / 0 / 228 | 2,078 / 4 / 1,050 |
| Banks | 235 / 1 / 108 | 1,193 / 6 / 517 |
| Insurance companies | 96 / 0 / 8 | 352 / 0 / 88 |

Four general-company ownership splits had offsetting profit and OCI differences within their respective blocks. One comparative bank block had five ownership-split differences with explicit zero attribution operands and a separate total-equity rollforward residual of three reported units. All ten differences were present in the source values. The checks cover the frozen layouts and establish arithmetic within individual blocks. Cross-block, cross-statement and cross-filing measurement-basis comparability, including IAS 29, remains unverified. The 124 focused tests passed.

### Phase 2F final integration

The review covered shared source replay, Decimal and blank handling, header parentage, source column markers, row-block spans and evidence bindings. It found a layout defect where an unexpected `rowspan` could shift later physical rows while leaving their bindings intact. Overlapped rows now retain their source values and evidence with unresolved cell bindings. A period anchor under an earlier span cannot establish a new block. Synthetic regressions cover a spanning data cell and invalid period spans.

The targeted source review reproduced all ten differences from two byte-verified original archive members. It matched the exact Decimal operands and source titles to the parser's cell byte spans, period blocks and component paths. Residuals below use the displayed units and the convention reported total less the sum of its operands.

| Classification | Count | Original-source finding |
| --- | ---: | --- |
| General-company ownership attribution | 4 | In one consolidated report, total equity less parent-attributable equity and non-controlling interests yielded +78 for profit and −78 for OCI in the comparative block, and +98 and −98 in the current block. The differences offset within each block. The report uses millions of TRY. |
| Bank ownership attribution | 5 | The comparative block of one unconsolidated report explicitly presents zero in both attribution columns while reporting nonzero totals for opening, adjusted opening, comprehensive income, other equity changes and closing. The report uses thousands of TRY. |
| Bank total-equity rollforward | 1 | The comparative total-equity closing balance was three reported units lower than adjusted opening plus the reported top-level movements. The equation includes the profit-distribution subtotal once and uses thousands of TRY. |

The discrepancies remain as filed. The source establishes the arithmetic and leaves the causes unresolved. The reconciliation applies within individual period blocks. Archived layouts outside the frozen sample and measurement-basis comparability across periods or statements remain unverified.

The full source suite passed 1,225 tests on Windows with Python 3.14. The freshly built wheel passed the same 1,225 tests in a separate environment outside the checkout. Installed package identity and dependency consistency also passed.

## Phase 2D closure

Phase 2D was formally accepted and merged through PR #4. The accepted `main` HEAD is `996b34a48c00ada83701944bde48252ebe630f74`. The merged scope covers the five internal banking statement parsers. See the [Phase 2D final integration record](#phase-2d-final-integration) for the validation results. Phase 2E starts from that commit on `feature/phase-2e-insurance-parser`.

## Phase 2E insurance statement validation

The internal insurance parsers reuse the shared source replay, cell evidence and statement presentation records. The balance sheet binds two instant columns. The income statement preserves the technical and nontechnical headings and binds two cumulative columns with two additional columns where the source explicitly labels three-month periods. The cash flow statement binds two duration columns and preserves the operating, investing and financing headings and the separate exchange-rate effect. Equity statements are scheduled for Phase 2F.

All four frozen reports matched their original archive members byte for byte. The independent standard-library HTML reader verified original labels, section captions, footnotes, value text and titles, row and cell byte spans and hashes, exact amounts and blanks, reporting contexts, and statement currency, scale and scope. The 12 statements had zero cell mismatches and zero layout issues. All used TRY units. For each role, two statements were consolidated and two were unconsolidated.

| Statement | Cells matched | Numeric | Blank | Reporting contexts |
| --- | ---: | ---: | ---: | --- |
| Balance sheet | 2,136 of 2,136 | 2,131 | 5 | 2,136 instant cells |
| Income statement | 1,608 of 1,608 | 1,606 | 2 | 1,072 cumulative and 536 three-month cells |
| Cash flow statement | 256 of 256 | 256 | 0 | 256 cumulative cells |

| Within-column reconciliation in reported units | Exact | Unavailable | Failed |
| --- | ---: | ---: | ---: |
| Balance-sheet identity and subtotal checks | 24 | 0 | 0 |
| Technical balances and carry-forwards, pretax result, tax bridge and profit attribution | 118 | 2 | 0 |
| Cash flow subtotals, net change including exchange effects and opening-to-closing cash bridge | 48 | 0 | 0 |

The two unavailable profit-attribution checks had blank operands. Among 16 opening and closing cash candidates across the balance sheet and cash flow statement, six lacked a matching balance-sheet date. The other ten lacked affirmative evidence of a common measurement basis. No cross-statement amount comparisons were executed. Results cover the frozen 2025 Q4 and 2026 Q3 insurance layouts. Other insurance templates and cross-statement measurement-basis comparability remain unverified. All 44 focused insurance, general-company and banking statement tests passed.

## Phase 2E final integration

The review covered all three insurance entry points and the shared source replay, header and row alignment, reporting context links, amount and title parsing, missing values, section boundaries, and statement currency, scale and scope. It found no material correctness defects requiring code changes. The four-report validation and its reconciliation limits are recorded above. The integration review used synthetic regression fixtures. Equity statements remain scheduled for Phase 2F.

Windows CPython 3.14.0 with lxml 6.1.1, libxml2 2.11.9 and SQLite 3.50.4 passed **1,214 source tests** and **1,214 tests against the non-editable wheel** outside the checkout. Each suite ran once. Both dependency checks passed. The wheel built offline from the code at `07383bba0bae5f0e902295654af37ff3a6df2ff8` with SHA-256 `a3ab31c11d022d8203ba5429e035b425a5cf926e312accafd14bfb5e71f62e45`. Verification was local to that Windows environment.

## Phase 2C closure and Phase 2D banking balance sheet

Phase 2C was formally accepted and merged through PR #3 at accepted `main` HEAD `9427e32bb9c65c4d87e1597d23bb4ff9acd62dbf`. The merged scope covers the internal general-company balance sheet, income and other comprehensive income statement, and indirect cash flow statement. The [Phase 2C final integration record](#phase-2c-final-integration) documents the earlier validation.

Phase 2D starts from that commit on `feature/phase-2d-banking-parser`. Its internal parser reads the banking balance-sheet role and preserves the separate assets and liabilities/equity section headings. Each bound cell carries evidence for its reporting instant and its TC, FC or Total dimension. Presentation currency and scale belong to the statement. See the [banking balance-sheet specification](FINANCIAL_REPORT_SPECIFICATION.md#phase-2d-banking-balance-sheet).

All 10 frozen banking reports matched their original archive members byte for byte. An independent standard-library HTML reader matched **5,700 of 5,700** balance-sheet value cells across 950 rows, with zero mismatches and zero layout issues. The comparison covered original labels, headings, footnotes, value text and titles, source byte ranges and hashes, exact amounts, dates, dimensions, scopes and presentation units. It covered 1,900 cells per dimension and 2,850 per period relation, with 5,061 numeric cells (150 negatives and 1,650 explicit zeros) and 639 blanks. Five reports used thousands of TRY and five used millions. Six were consolidated and four were unconsolidated.

| Reconciliation in reported units | Exact | Unavailable | Failed |
| --- | ---: | ---: | ---: |
| TC plus FC equals reported Total within each row and date | 1,551 | 349 with a blank operand | 0 |
| Total assets equal total liabilities and equity at each date | 20 | 0 | 0 |

The balance-sheet identity was tested on Total. In all 40 informational comparisons of TC or FC alone, assets differed from liabilities and equity. These results cover the sampled six-column banking balance sheet.

## Phase 2D banking off-balance-sheet and income validation

All 10 frozen reports matched the original archive bytes. An independent standard-library HTML reader checked amounts and signs, blanks, original labels, notes and titles, byte evidence, dates, applicable dimensions, and presentation currency, scale and scope. All 20 statements had zero layout issues and zero mismatches. For each role, five statements used thousands of TRY and five used millions.

| Statement | Cells matched | Numeric | Blank |
| --- | ---: | ---: | ---: |
| Off-balance-sheet items | 5,160 of 5,160 | 4,529 | 631 |
| Profit or loss | 1,980 of 1,980 | 1,804 | 176 |

Off-balance-sheet coverage included 1,720 cells per dimension. Profit or loss coverage included 1,320 cumulative cells and 660 expressly headed three-month cells, including 30 typed per-share cells across the two kinds of period.

| Within-statement reconciliation | Exact | Unavailable due to blank operands | Failed |
| --- | ---: | ---: | ---: |
| Off-balance-sheet TC plus FC equals Total | 1,402 | 318 | 0 |
| Off-balance-sheet commitments, custody and pledges, and statement total rollups | 174 | 6 | 0 |
| Profit or loss across 13 equations per reported column | 353 | 37 | 0 |

The profit or loss equations cover net interest, net fees, net trading, gross and net operating income, continuing and discontinued operations before and after tax, tax provisions, net profit, and attribution. Equations used the reported signs, units and column contexts. Validation covers the sampled banking layouts. Per-share denomination and scale and comparisons across filings or periods require separate validation.

## Phase 2D banking OCI and cash flow validation

All 10 frozen banking reports matched their original archive bytes. An independent standard-library HTML reader checked original row and section labels, notes, value text and titles, source byte ranges and hashes, exact amounts and blanks, dates, scope and presentation units. All 20 statements had zero mismatches and zero layout issues. Each role had five statements in thousands of TRY and five in millions.

| Statement | Cells matched | Numeric | Blank | Reporting periods |
| --- | ---: | ---: | ---: | --- |
| Other comprehensive income | 480 of 480 | 295 | 185 | 320 cumulative and 160 explicitly labeled three-month cells |
| Cash flow | 860 of 860 | 794 | 66 | 860 cumulative cells |

| Within-column reconciliation | Exact | Unavailable due to blank operands | Failed |
| --- | ---: | ---: | ---: |
| OCI from reclassification groups | 20 | 10 | 0 |
| Non-reclassifiable OCI detail | 13 | 17 | 0 |
| Reclassifiable OCI detail | 13 | 17 | 0 |
| Profit plus OCI equals total comprehensive income | 20 | 10 | 0 |
| Banking operations before asset and liability changes, and banking operating cash subtotal | 40 | 0 | 0 |
| Operating asset and liability changes, investing and financing detail | 36 | 24 | 0 |
| Banking, investing and financing cash flows plus the reported exchange-rate effect equal net cash change | 20 | 0 | 0 |
| Opening cash plus net cash change equals closing cash | 20 | 0 | 0 |

The cash flow statements reported 20 exchange-rate effects and supplied no separate inflation-effect row. Synthetic tests cover separately reported inflation effects, including signed precision and explicit zero versus blank. The sampled OCI and cash flow layouts have period columns without TC/FC/Total dimensions. These reconciliations used individual source columns.

## Phase 2D final integration

The review covered all five banking entry points and the shared source replay, header and row alignment, qualifier and period links, title and amount handling, typed per-share rows, and section boundaries. It found no material defects requiring code changes. The general-company balance sheet, income and other comprehensive income, and indirect cash flow tests are included in both regression runs. The earlier banking cell coverage remains recorded above.

Cross-statement screening used the 10 byte-verified frozen banking reports. The OCI and profit-or-loss columns were matched by exact duration, relation, and any explicit three-month label. Closing cash candidates used the balance-sheet Total at the cash flow period end. Opening cash candidates used the Total at the instant immediately before the cash flow period start. Within each filing, all date-compatible candidates had matching statement scope, presentation currency and scale. The source metadata provided caption evidence only for IAS 29 and restatement status, so it supplied no positive evidence of a common measurement basis.

| Candidate | Common basis unestablished | Blank operand | No matching reporting context |
| --- | ---: | ---: | ---: |
| OCI profit versus reported net profit | 20 | 10 | 0 |
| Closing cash versus balance-sheet cash and cash equivalents | 14 | 0 | 6 |
| Opening cash versus balance-sheet cash and cash equivalents | 10 | 0 | 10 |
| Total | 44 | 10 | 16 |

All 70 candidates were unavailable. Zero amount comparisons were executed and zero reconciliation failures were observed. The within-statement reconciliation results remain recorded above. Coverage is limited to the frozen banking layouts and the supported general-company regressions. Measurement-basis comparability, per-share denomination and scale, and archive-wide layout coverage remain unverified.

Windows CPython 3.14.0 with lxml 6.1.1, libxml2 2.11.9 and SQLite 3.50.4 passed all **1,210 source tests** and all **1,210 tests against the non-editable wheel** outside the checkout. Each suite ran once. Both dependency checks passed. The wheel was built offline and installed in a separate environment. Its SHA-256 is `878875a83ebc836f60ca001c23e0d720ab6d6b62885f258dae0d94b5070d08c3`.

## Phase 2B closure and Phase 2C start

Phase 2B was formally accepted and merged through PR #2. The accepted `main` HEAD is `ba69d37bba76f215f0ba0ac689fb1a2514142b9f`. The merged scope includes exact-byte source ingestion, report enumeration, evidence-backed metadata extraction, and the internal SQLite catalog with versioned interpretations, portable import and verified backup. Phase 2B.5 validation covered 24 private reports. That acceptance was scoped to source, enumeration and metadata verification.

Phase 2C starts from this commit on `feature/phase-2c-financial-statement-parser`. Its first internal parser reads the general-company balance-sheet layout and returns source-ordered rows and value cells after replaying the enumeration and metadata proofs. The [financial report specification](FINANCIAL_REPORT_SPECIFICATION.md#phase-2c-initial-balance-sheet-parser) records its scope and evidence contract.

The Phase 2C balance-sheet check matched all 10 frozen general-company archive members byte for byte and verified 5,780 of 5,780 financial cells (578 per report). An independent standard-library HTML reader compared source positions, labels, notes, amounts and signs, blanks, current and comparative dates, and presentation currency and scale. The 1,916 numeric cells included 59 negatives and 106 zeros. The other 3,864 cells were blank. All numeric titles agreed with the displayed values. Two statements used TRY units, four used thousands of TRY, and four used millions of TRY. There were zero mismatches and zero unsupported layouts in the sample.

For each of the 20 reporting contexts, four equations balanced exactly in reported units: assets equaled reported liabilities and equity, liabilities plus equity equaled assets, and the current and non-current subtotals summed to the reported totals for both assets and liabilities. This validation covers the frozen sample and its two-column general-company balance-sheet layout.

## Phase 2C income statement validation

All 10 original archive members matched the frozen bytes. An independent standard-library HTML reader verified 4,290 of 4,290 income and other comprehensive income cells, including 4,260 regular cells and 30 typed per-share cells. Coverage included 2,860 cumulative and 1,430 explicitly labeled three-month cells, with 2,145 current and 2,145 comparative cells. There were 1,396 numeric values, including 489 negatives and 232 zeros, and 2,894 blanks. The comparison covered original labels and byte ranges, typed captions, amounts and signs, reporting dates, presentation currency and scale. It found zero mismatches and zero unsupported layouts in the sample.

Across the 30 reporting contexts, 210 applicable equations balanced exactly in reported units. Checks covered commercial gross profit, continuing-operations profit after tax, current plus deferred tax, profit attribution, the two OCI components, total comprehensive income, and comprehensive income attribution. The 30 continuing-plus-discontinued profit checks were unavailable because the discontinued-operations cells were blank. The checks compared values within each source column. Typed per-share denomination and scale, cross-period IAS 29 comparability, and other layouts remain unverified.

## Phase 2C cash flow validation

All 10 original archive members matched the frozen bytes. An independent standard-library HTML reader verified 4,160 of 4,160 indirect cash flow cells (416 per report), with zero mismatches and zero unsupported layouts. The comparison covered exact amounts and signs, labels and evidence spans, notes, cumulative dates, current and comparative contexts, and presentation currency and scale. The sample contained 1,269 numeric values, including 561 negatives and 96 zeros, and 2,891 blanks. It contained 2,080 current and 2,080 comparative cells. Two statements used TRY units, four used thousands of TRY, and four used millions of TRY.

| Within-column reconciliation | Exact | Unavailable |
| --- | ---: | --- |
| Operating, investing and financing cash flows plus separate inflation effect equal the pre-FX change | 0 | 20 with blank separate inflation effect |
| Pre-FX change plus exchange-rate effect equals reported net change | 16 | 4 with blank exchange-rate effect |
| Opening cash plus reported net change plus cash inflation effect equals closing cash | 4 | 16 with blank cash inflation effect |

All 20 complete checks balanced exactly in reported units. Blank operands remained missing. The results cover the frozen two-column indirect layout and within-column arithmetic. Cross-period IAS 29 comparability remains unverified.

## Phase 2C final integration

The parser review reproduced a period-binding defect when explicit column-order markers were swapped or duplicated. The shared parser now records the grid conflict, keeps the source values and leaves the period associations unresolved. The final sample check found compatible explicit markers on all 14,200 previously verified ordinary financial cells. The 30 typed per-share cells retained their supported layout. The 30 parsed statements had zero layout issues.

Cross-statement screening used the 10 byte-verified frozen general-company reports. Each row below accounts for 20 candidates across current and comparative columns. Measurement-basis decisions carried caption evidence only, so the screened matches supplied no basis for cross-statement amount comparisons.

| Cross-statement candidate | Common basis unestablished | Blank operand | No matching reporting context |
| --- | ---: | ---: | ---: |
| Total profit | 20 | 0 | 0 |
| Continuing-operations profit | 12 | 8 | 0 |
| Discontinued-operations profit | 0 | 20 | 0 |
| Closing cash and cash equivalents | 13 | 0 | 7 |
| Opening cash and cash equivalents | 10 | 0 | 10 |
| Total | 55 | 28 | 17 |

All 100 candidates were unavailable. Zero comparisons were executed and zero failures were observed. Context-compatible candidates had matching statement scope, currency and monetary scale. These are cross-statement screening results. Earlier within-statement reconciliation results remain recorded above.

Windows CPython 3.14.0 with lxml 6.1.1, libxml2 2.11.9 and SQLite 3.50.4 passed all 1,193 source tests and all 1,193 tests against the non-editable wheel outside the checkout. The wheel was built offline and installed in a separate environment using the locally available pinned dependencies. Both dependency checks passed. Wheel SHA-256 is `9d6dee5ccd5d8139bbc648a80f77e79be53766e61ba391818a23b1cff0f0a481`.

## Phase 2B.3B closure and Phase 2B.4 status

Management formally accepted Phase 2B.3B on 7 December 2026 at `2dcd8011608257538843588342806e27037b0035`, with 1,138 source tests, 1,138 installed-wheel tests, and 24/24 CI jobs passing. This closes the earlier candidate verification and approval gates.

The accelerated plan authorizes Phase 2B.4 and selects SQLite with internal BLOB storage as the conditional production backend. Extended comparative research has ended. The first increment adds schema v1 and internal source persistence. It stores exact bytes once per SHA-256, preserves independent immutable capture records, commits each source and capture atomically, and rejects conflicting retries. Reads revalidate record identities and stored bytes.

The second increment upgrades existing catalogs to schema v2 in one transaction. Enumeration and metadata each have a separate write transaction. They replay the exact stored source, validate upstream dependencies, preserve versioned mappings and stage-scoped execution IDs, and retain rejected payloads separately from accepted records. Repeated identical rejections reuse the existing evidence. Failed metadata runs can be retained when their configuration and failure outcome replay.

The 04C integration extends the same catalog to schema v3. It imports complete portable v1 documents against independently supplied manifest digests and retains the exact manifest, member, source bytes, and original operational identities. Native admission requires matching-profile replay. Trusted portable admissions preserve their recorded historical profile and report `PROFILE_UNAVAILABLE` when local replay cannot reproduce it. Source, interpretation, and portable group conflicts retain evidence separately from accepted records.

The internal catalog can create a verified SQLite backup at a new path. Restore by opening the completed backup with the applicable manifest digests. Local schema v1 and v2 databases upgrade transactionally. The alternate 04C database layout is unsupported for direct migration, with portable v1 as the import path. The public API and archive-wide validation remain separate work.

### Phase 2B.4 integration verification

The combined implementation at `fa19096235e815a1b27853f9a7ae88951893932d` was reviewed. Backup previously initialized the staged copy of a truncated live database and published it as an empty catalog. Backup now checks the copied application ID and schema version before opening the staged file for audit. A regression test verifies refusal and confirms that no backup is published.

Final local verification on Windows used CPython 3.14.0, SQLite 3.50.4, lxml 6.1.1, and libxml2 2.11.9. The complete source suite passed 1,170 tests. The offline, non-editable wheel installed and resolved from a separate environment, passed `pip check`, and passed all 1,170 tests outside the checkout. Wheel SHA-256 is `107572e811f5bbcf3c85a773518594df338db6fa7a5c4bf627be60a4842989df`. Both suites covered byte-for-byte canonical reconstruction, portable provenance retention and tampering, and backup/reopen with synthetic inputs, including a simulated historical profile.

Phase 2B.4 was formally accepted on 8 December 2026 at `bc64c3324e531a1adbaa72947f357941d91d0b55`. Local source and installed-wheel suites passed 1,170 tests each. Remote push and PR CI passed 24/24 jobs. The genuine Windows portable export and trusted manifest matched their supplied hashes. Verification under lxml 6.0.2, distinct from the export's lxml 6.1.1, confirmed exact reconstruction of 24 sources, 48 original captures, and 144 historical runs after reopening the catalog. Forty-eight new executions preserved the mappings for 24 physical reports and 116 statements. [Push CI](https://github.com/mertkurtcu/kapfinance/actions/runs/48106372046) · [PR CI](https://github.com/mertkurtcu/kapfinance/actions/runs/48106390366)

### Phase 2B.5 representative archive validation

The validation uses the frozen 24-document sample from the private KAP archive. The checks compare each selected original archive member byte-for-byte with its frozen source, compare report and statement witnesses and canonical metadata with the independent oracle, and verify SQLite admission, exact retries, audit, and reconstruction after reopening. Results are scoped to the sampled report families and periods. Archive-wide compatibility, amount accuracy, and financial reconciliation are outside this validation.

Phase 2B.5 bounded validation was formally accepted. The 8 December 2026 run matched all 24 source members to the frozen bytes. Enumeration and metadata matched the independent oracle for 24 reports, 116 statement witnesses, and 1,848 metadata observations. The sample covered 10 general-company reports and 10 bank reports across 2025 Q4 and 2026 Q1–Q3, and four insurance reports across 2025 Q4 and 2026 Q3. The 320 metadata diagnostics were all informational and matched the oracle. All 24 captures and 48 executions reconstructed after reopening. SQLite audit and exact retry checks passed with zero conflicts. No material defects were found. Archive-wide compatibility and financial reconciliation remain unverified.

## Historical status

| Area | Status | Evidence / next action |
|---|---|---|
| Repository snapshot | Inspected | ZIP comment `d76ad7aaec8bf96c1fc39c374126c9741a26077f`; original lookup 404; now resolved, see current review below. |
| Existing tests | Verified | Phase 2A.4 Linux Python 3.13.5: 47 original and 154 full source + 154 installed tests; maintainer-reported Windows Python 3.14.0: 47 original, 154 source + 154 installed. All 24 Phase 2A.3 jobs passed both suites. |
| Package build | Demonstrated locally | Wheel 1.1.10 built and tested outside checkout; Windows clean pinned environment, dependency check and installed wheel successful (maintainer-reported). |
| Archive inventory | Completed for supplied headers | 7,604 files, 761 groups, 11 periods, 520 duplicate group-period pairs. |
| Report structure research | Representative sample completed | 32 files; general, bank, insurer roles, dimensions, mixed-language caption, scale and version differences. Full-corpus cell audit pending. |
| Architecture and API | Reviewed | R1–R3 and JSON v2 accepted; Phase 2A.4 found no additional blocking defect within scope. Public API unchanged. |
| Parser / taxonomy development | Not started | Phase 2B remains gated; source taxonomy IDs and TR-language fixtures not verified. |
| KAP data access/redistribution | Unverified | Review terms and authorized source access before acquisition and redistribution. |
| CI | Phase 2A.2 and 2A.3 accepted | Each revision: 24/24. Phase 2A.3 runs 47544891864 and 47544898220 at `6a26cb3`; final documentation revision requires its own CI. |
| Release | Not authorized | Phase 2A merge approval pending; broader financial correctness, KAP rights and later release gates outstanding. No PyPI publication, release, tag or version change. |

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


## Phase 2A.3 hardening update — 5 December 2026

This section supersedes earlier pending-CI and R1–R3 status statements, which remain as historical records.

**Approved baseline:** `4444c1a80d47e83664daabd6e592b9c5b026918d` on `feature/phase-2a-foundation`; open unmerged PR #1; seven commits. Both GitHub run records independently confirm that exact HEAD, completed/success; all 12 jobs in each run are successful, for 24/24 overall. [Push run 47541501634](https://github.com/mertkurtcu/kapfinance/actions/runs/47541501634), [PR run 47541508322](https://github.com/mertkurtcu/kapfinance/actions/runs/47541508322). Matrix: Ubuntu 24.04 and Windows, Python 3.9–3.14. The maintainer's clean Windows Python 3.14, pip check, wheel build/install and 47+47 tests refer to this baseline. Phase 2A.2 is formally accepted.

**Candidate:** 19 relevant baseline blobs (including every changed existing file, protected package files, tests and CI) matched GitHub's tree at the approved HEAD. Direct Git clone unavailable; local reconstructed repository is not the complete remote Git commit object. Original 47 tests passed and the previous R1–R3 review probes reproduced the defects before changes. R1–R3 implemented as separate local commits with tests; full replay passed at each step (65, 127, 154 tests respectively). All 47 existing test cases still pass, with two metadata fixtures enriched for the stricter contracts. The original four tests and all seven original assertions in `test_basic.py` remain byte-identical, as do legacy characterization tests and CI.

| Check | Executed result |
|---|---|
| Linux x86_64 Python 3.13.5, full source suite in separate venv | 154 passed, no skip/xfail |
| Original three test modules only | 47 passed |
| Offline wheel build/install | `kapfinance-1.1.10-py3-none-any.whl`, successful |
| Dependency checks before/after wheel install | No broken requirements found |
| Full installed suite outside checkout | 154 passed, no skip/xfail |
| Wheel content audit | Parser, initializer, models and license byte-identical to source; version 1.1.10, Python >=3.9 and runtime dependency declarations unchanged |
| Python 3.9 grammar | Passed for package, tests and verification script; not a runtime test |
| New remote matrix and clean Windows installation | Not executed for candidate; required after push |

Local venv populated from copies of existing installed Linux distributions (not a clean pinned index installation). The standalone pinned wheel distribution is unavailable locally; setuptools 82.0.1 built the wheel successfully offline. Only Python 3.13.5 is available for candidate runtime verification here. PowerShell unavailable. GitHub Git blob creation denied HTTP 403; no remote changes or merge. Full modified files, combined patch, ordered commit patches, Windows application/verification script and logs delivered locally.

**Review outcome:** R1 preserves the five-part key and adds a versioned complete interpretation fingerprint; `assert_snapshot_compatible` rejects different-key misuse and raises `SnapshotCollisionError` for a same-key conflict (compares digest and canonical payload). R2 requires exact authoritative/verified evidence linkage for resolved official IDs and URLs, rejects blank/invalid resolved values, retains conflicting/raw evidence and unknowns; no KAP authentication. R3 requires an explicit immutable local-time resolution, verifies exact UTC against a unique candidate, rejects gaps/overlaps for normalization, and never implicitly loads timezone rules. A caller-loaded `ZoneInfo` helper evaluates both folds by round trip; direct named-zone resolutions are caller attestations, not independent verification. See `IMPLEMENTATION_PLAN.md` and `DATA_DICTIONARY.md` for exact contract. `ReportMetadata` and `SourceLocation` JSON envelopes are now v2; unsafe v1 payloads are rejected (no migration, unreleased internal models). Physical IDs and evidence revision algorithm unchanged. These decisions need maintainer review before acceptance. R4 remains deferred: catalog must use independent capture-event identity and must not deduplicate by location key. R5 malformed nested JSON exception consistency remains nonblocking technical debt. R6 Python socket blocking is not an operating-system network sandbox. F-001/F-002 parser defects remain characterized, unchanged. No acquisition, catalog, storage subsystem or real KAP report added.

**Next gate:** apply and review the local candidate at the approved feature HEAD, execute clean Windows Python 3.14 source and wheel suites, push the feature branch and require 12/12 push plus 12/12 PR jobs on the new final commit; then record results and obtain explicit maintainer acceptance. No merge, release or Phase 2B authorization.

## Phase 2A.4 final pre-merge review — 5 December 2026

**Verdict: READY FOR MAINTAINER MERGE APPROVAL.** Applies to the reviewed source at `6a26cb3f6e0c4d3dd7404cd12133a3eeae903aad`, not to any subsequent commit. The project management review accepted Phase 2A.3 and the internal v2 serialization amendment. PR #1 is open, unmerged, mergeable, not draft, with main unchanged at `9f446965eef995d84e41e470937a39c30057ded4`; 11 commits ahead, zero behind; 16 changed files (+1495/-18). All changed files are expected code, tests, CI, development pins and documentation; no raw KAP reports or unexpected tracked artifacts. Final documentation is a proposed additional commit; maintainer approval and merge remain pending.

| Reviewed revision | Push | Pull request | Result |
|---|---|---|---|
| `4444c1a80d47e83664daabd6e592b9c5b026918d` | [47541501634](https://github.com/mertkurtcu/kapfinance/actions/runs/47541501634) | [47541508322](https://github.com/mertkurtcu/kapfinance/actions/runs/47541508322) | 24/24, accepted 2A.2 |
| `6a26cb3f6e0c4d3dd7404cd12133a3eeae903aad` | [47544891864](https://github.com/mertkurtcu/kapfinance/actions/runs/47544891864) | [47544898220](https://github.com/mertkurtcu/kapfinance/actions/runs/47544898220) | 24/24, accepted 2A.3 |

All 24 latest job records and raw logs checked: every Python 3.9–3.14 Ubuntu 24.04/Windows combination ran environment setup, dependency installation, pip check, 154 source tests, wheel build/install, external installed import and 154 installed tests successfully. No failed/skipped jobs or skipped/xfail counts in the test outputs. CI checks dependencies before installation; post-install pip check additionally executed locally and reported by maintainer. No continue-on-error or matrix exclusion. These are runtime results at the named revision, not proof for later commits.

**Maintainer-reported Windows Python 3.14.0:** clean isolated pinned environment, original 47 tests (3.68 s), 154 source (1.32 s), 154 installed (1.29 s), pre/post-install pip checks, wheel build/install, external import and whitespace check passed; clean branch. Wheel `kapfinance-1.1.10-py3-none-any.whl`, 12195 bytes, SHA-256 `136242b0ba85cb7b45fd28a4fbb955f7db2034c26116f517aa46197f00085b46` (reported, not independently hashed without the Windows artifact).

**Independent final local execution:** 22 relevant source/test/CI/docs/packaging blobs matched GitHub at `6a26cb3`; executed in a reconstructed checkout using an external Linux Python 3.13.5 venv populated previously from copied existing distributions. 47 original tests (0.75 s), 154 source tests (1.07 s), 154 installed tests (1.09 s); dependency checks before/after wheel installation passed, offline build/install passed. Local wheel 12087 bytes, SHA-256 `82cb97f484628fd6840872b5182085cf6685d350e40e440009601d9a365d147b`. Wheel contents include byte-identical models, legacy parser, initializer and MIT license; distribution version 1.1.10, Python >=3.9, dependencies pandas>=1.5, numpy>=1.23, lxml>=4.9 unchanged. Archive bytes need not match the Windows wheel (build timestamps/tooling); byte-for-byte reproducibility not established. Standalone pinned wheel distribution absent in local venv; setuptools builds offline. Not a new clean network installation; only local 3.13.5 runtime available. Python 3.9 grammar validation passed for 11 files, syntax only. Additional read-only probes passed: exact bytes and report IDs, snapshot collision and tamper detection, evidence/URL linkage and retrieval normalization, Lord Howe half-hour gap/overlap, Apia skipped day, Kathmandu quarter-hour offset, date-range overflow. No source correction identified or made.

Original main test fixture blob matched; AST review: all 4 original test functions and 7/7 assertions retained; baseline legacy 19/19 assertions identical, metadata 35/36 identical and one strengthened to compare full expanded evidence. All 47 baseline and 107 additional cases remain present (18 R1, 62 R2, 27 R3). Protected `kapfinance/__init__.py`, `financial_data_manager.py`, `pyproject.toml`, `requirements.txt`, `LICENSE`, `README.md` match original main Git blobs. CI/pins and all tests unchanged relative to `6a26cb3` during this review. No original KAP reports. No new code changes.

### Implementation history (verified linear ancestry)

- `c66793f` test: repair baseline imports and statement fixtures
- `a07c35f` test: characterize legacy API and pin development tooling
- `ea9e5c0` feat: add immutable source and report metadata models
- `8c68fc3` ci: verify offline tests and installed package smoke checks
- `7235e42` docs: record phase 2A validation and next gate
- `a4bf326` ci: pin compatible Ubuntu runner and isolate development environment
- `4444c1a` docs: record phase 2A CI remediation and pre-merge review
- `b560018` fix: enforce metadata snapshot collision safeguards
- `3f0a913` fix: validate verified metadata and evidence linkage
- `ef0d858` fix: reject inconsistent publication timestamps
- `6a26cb3` docs: document hardened metadata contracts and verification results

### Acceptance and limitations

Implementation complete on feature branch; verification complete for reviewed HEAD; Phase 2A.3 acceptance granted by project management; Phase 2A.4 maintainer merge authorization pending; merge not executed. R1–R3 contracts and v2 envelope amendment reviewed and accepted within the agreed scope. R4 capture-event identity remains a Phase 2B design gate; R5 inconsistent exception types for malformed nested JSON remain nonblocking; R6 socket monkeypatch is not an OS sandbox. F-001 lowercase ticker defect and F-002 numeric distortion remain unchanged. Model validation does not authenticate KAP, caller-supplied named zone rules are attestations, fingerprints are not proof of authenticity; atomic collision retention, catalog, enumeration, extraction, observation parsing, IAS 29 and full reconciliation not implemented. No deployed v1 metadata migration. Broader package release readiness remains unproven (including legacy financial accuracy, source rights and old repository URLs in protected packaging metadata).

GitHub write capability check returned HTTP 403. Proposed documentation-only patch based on the exact reviewed blob subset; actual Git commit and clean Windows/remote re-verification are maintainer actions. Suggested `docs: record final phase 2A acceptance and handoff`. Verify exact HEAD, review documentation diff, run source and installed tests, push feature branch, require both matrices green on new HEAD; obtain separate merge authorization. Use a merge commit to preserve all incremental history, verify resulting main contains reviewed feature commit and identical tree if main remained unchanged, confirm main CI and PR merged, then consider branch cleanup only with maintainer approval. No Phase 2B work until verified merge and separately approved plan. See ROADMAP.md for handoff. No release/tag/version change or PyPI publication.

## Phase 2A formal closure and Phase 2B.0 approval — 5 December 2026

Phase 2A was formally accepted and merged by PR #1; accepted main HEAD is `9f51b0d9689fb1fc2ffae93f56ae128b8342b1e4`. Final main Actions run 47548029608 completed all 12 Linux/Windows Python 3.9–3.14 jobs successfully. The accepted baseline is 154 source and 154 installed tests; package version 1.1.10, MIT license and public API unchanged. Earlier pending-merge and Phase 2B-blocked statements above are historical.

Project management approved Phase 2B.0 with amendments and authorized only Phase 2B.1 on `feature/phase-2b-source-catalog`. Preserve Phase 2A models, local/offline ingestion, independent UUID4 capture identity, canonical replay comparison, future deterministic enumeration and restricted lxml, evidence-first resolution, separate source and interpretation transactions, fail-closed collision quarantine, catalog-boundary validation, internal interfaces and authorized representative validation. The scoped metadata companion contract (ADR-2B-08), catalog backend selection (ADR-2B-09) and byte persistence strategy (ADR-2B-10) remain conditional; no SQLite/BLOB decision or later implementation is authorized.

R4 model-level identity and replay safeguards are the 2B.1 objective; persistent enforcement belongs to 2B.4. R5/R6 and F-001/F-002 remain documented limitations. Original archive bytes are unavailable for this milestone; synthetic sources do not establish actual KAP format compatibility. No public package release.

## Phase 2B.1 local implementation candidate — 5 December 2026

Actual local verification on Linux Python 3.13.5: original 154 tests passed; updated 289 source and 289 non-editable installed-wheel tests passed; dependency consistency checks and offline wheel build passed. The external virtual environment was populated from existing locally available dependency distributions (standalone wheel distribution unavailable); this is not a fresh fully pinned installation. No Windows or other Python runtime executions for this candidate. The earlier Phase 2A main CI is not evidence of Phase 2B.1 remote CI.

New internal modules capture.py, source.py and diagnostics.py preserve exact bytes and model-level independent capture identity, strict replay compatibility, immutable provenance and typed source-attempt failures. R4 is addressed at the model level only; no persistent capture storage, registry, deduplication or conflict retention has been implemented. R5, R6, F-001 and F-002 remain. No source-format or KAP metadata compatibility claim.

GitHub main matched the approved SHA; branch creation returned HTTP 403 and direct clone/ls-remote failed DNS resolution. The tested checkout reconstructs the 18 package, test, CI and packaging blobs matching GitHub; full documentation changes are supplied as context patches derived from the exact retrieved document content, with expected Git blob hashes for maintainer verification. Review and apply on the exact clean maintainer checkout; run the full pinned source and installed-wheel suites, push the feature branch and require all 12 push and all 12 PR jobs successful at the same reviewed HEAD. Do not merge or start 2B.2 without explicit approval. Phase 2B.1 remains a local candidate pending maintainer acceptance.

## Phase 2B.2A formal acceptance and Phase 2B.2B authorization — 5 December 2026

Phase 2B.1 and 2B.1R were accepted at feature HEAD 588150c4f82d8000259f2de9a6e7d010f9285a02: 289 tests, Linux and Windows source and installed-package verification, and 24/24 push/PR CI jobs. The five commits remain intact; PR #2 remains draft. Phase 2B.2A was formally accepted on 2026-12-05 following independent review of 24 private exact-byte sources across three structural families and management reproduction of the research probe. The earlier archive-access blocker is superseded for this representative sample only. D1–D6 and management amendments authorize narrow single-occurrence enumeration, strict record and source-backed verification, compatibility safeguards and resource budgets. No genuine multi-report support, financial metadata extraction, persistence, new public API or release. Full corpus content validation remains a separate gate before archive-wide claims and 2B.5. R4 durable enforcement, R5/R6 and F-001/F-002 remain unchanged. Phase 2B.2B is not formally accepted until maintainer verification and management review.

## Phase 2B.2R local candidate verification — 5 December 2026

Initial Phase 2B.2B review was accepted but Windows maintainer verification stopped at 457 passed and one CRLF failure on CPython 3.14.0, lxml 6.1.1 and libxml2 2.11.9; the accepted feature checkout remained clean. Native Linux libxml2 2.9.14 independently reproduces the original lexical/DOM literal-newline asymmetry; the exact Windows profile remains unexecuted locally. The corrected enumeration-v2 candidate uses source-derived comparison alternatives without mutating bytes or decoding away carriage-return references. Linux CPython 3.13.5/lxml 6.1.1/libxml2 2.14.6: 470 source and 470 non-editable installed-package cases passed (all 458 original candidate cases plus 12); dependency consistency and offline wheel checks passed. Both private source and installed verification reproduce 24 complete documents, 48 imports, 24 source-backed replays and 896 coordinate comparisons with unchanged physical mapping digest. No archive-wide or Windows compatibility claim. Exact documentation patches and expected blob hashes supplied for full-checkout replay; Windows private and installed verification, full maintainer replay, separate commit approval, 24/24 new remote CI and final management acceptance remain pending. No private originals, merge, release or Phase 2B.3 authorization.

## Phase 2B.2 closure and Phase 2B.3 authorization — 6 December 2026

Phase 2B.2B/R formally accepted at feature HEAD c8962b58f1ca979438a5d442c8450adf791688db (ten commits, 42 blobs, 470 cases; latest 24/24 CI). Main remains 9f51b0d9689fb1fc2ffae93f56ae128b8342b1e4, PR #2 open/draft/unmerged. Phase 2B.3A final A–F, ADR-2B-08 and private comparison-v2 formally approved; Phase 2B.3B implementation authorized. Prior historical pending statements above are superseded only for these accepted stages. No maintainer application, merge, release or Phase 2B.4 authorization.

## Phase 2B.3B final candidate integration — 7 December 2026

CP01–CP06 development checkpoints accepted at their stated scope. CP06 supplementary Linux verification: 470 accepted baseline, 1138 source, 1138 non-editable installed and 107 external cases passed; complete source/installed private comparison-v2 reproduced both physical mapping digests and every scoped decision. CP07 verified full blob-exact baseline and original candidate tree, preserved runtime/tests, and integrates the five approved implementation stages. See PHASE_2B_3B.md and external delivery verification report for actual current execution. Fresh pinned environment, actual Windows, maintainer end-to-end verification, separate application/commit authorization and new 24/24 CI remain acceptance gates. R4 and persistence remain deferred; R5/R6 and F-001/F-002 unchanged. No formal 2B.3B acceptance, merge, release or Phase 2B.4 authorization.
