# Kapfinance — Financial data dictionary

29 November 2026 | Proposed schema v0.1 | Not implemented. `?` means nullable/unknown, never a made-up default. Internal stable identifiers are not asserted official KAP identifiers. Decimal serialized as base-10 strings. Dates ISO 8601; publication preserves literal and local timezone resolution separately. Enums support `unknown` where source evidence insufficient.

## Entities and relations

| Entity | Primary identity | Relationships |
|---|---|---|
| SourceDocument | `sha256` | Many source locations; one or more parsed reports |
| SourceLocation | `location_id` | Document hash, original file/archive member |
| Issuer | `issuer_id` | Reports; securities; identifiers |
| Security | `security_id` | Issuer; symbol alias intervals |
| SymbolAlias | `alias_id` | Security or unresolved group; evidence and interval |
| Report | `report_id` | Document + report occurrence; issuer; statements |
| Statement | `statement_id` | Report + source table occurrence/subsection |
| Observation | `observation_id` | Statement + physical source row and cell occurrence |
| MappingResult | observation + taxonomy version | Optional standardized concept and decision provenance |
| ParseIssue | `issue_id` | Source, report, statement or observation locator |

No unique constraint on issuer + period + account alone. The same concept and period can have independent values in different reports and dimensions.

## Source and identity fields

| Field | Type | Meaning / invariant |
|---|---|---|
| sha256 | str | 64 hex characters of exact raw bytes |
| size_bytes | int | Original byte length |
| media_type_detected | enum | html_excel, binary_xls, xlsx, unknown |
| original_name | str | Original basename unchanged |
| source_locator | str | File path or archive + member; optional verified URL separately |
| retrieved_at | datetime? | Actual acquisition time only, not publication date |
| filename_report_group | str? | Raw archive group, e.g. A1CAP-ACP |
| filename_disclosure_id | str? | Numeric filename token, stored as text |
| filename_year, filename_quarter | int? | Corroborating hints, validated against body |
| issuer_id | str? | Local or verified source-based identity |
| kap_issuer_id | str? | Verified source identifier only |
| issuer_name_raw | str? | Literal report heading |
| security_id, isin | str? | Instrument identity; ISIN only with evidence |
| alias_symbol | str? | Exact alias plus normalized search variant |
| alias_report_group | str? | Mapping source group |
| effective_from, effective_to | date? | Actual known alias validity; unknown is not infinite |
| evidence | str/structured | Source reference, evidence class and scope |

## Report and statement metadata

| Field | Type | Meaning / allowed values |
|---|---|---|
| report_id | str | Source document hash + report ordinal (version-preserving) |
| kap_disclosure_id | str? | Authenticated external disclosure ID, not guessed |
| report_type_raw | str? | E.g. FR |
| fiscal_year, fiscal_quarter | int? | Body metadata; quarter 1–4 if validated |
| fiscal_period_start/end | date? | Actual fiscal bounds if known |
| publication_raw | str? | E.g. `27.10.2026 18:34:03` |
| publication_local | datetime? | Naive local time parsed from document |
| publication_tz | str? | Verified IANA timezone or explicit caller assumption with evidence |
| publication_utc | datetime? | Only when timezone resolution documented |
| scope | enum | consolidated, separate, unknown |
| scope_raw | str? | Original header string |
| language | enum | tr, en, mixed, unknown (document/label separately) |
| correction_of_report_id | str? | Verified relationship only |
| parser_version, schema_version | str | Reproducibility |
| statement_id | str | Report + table/section occurrence |
| statement_type | enum | balance_sheet, income, oci, cash_flow, equity, unknown |
| source_role | str? | E.g. `general_role_210015`; presentation role, not official concept ID |
| statement_title_raw | str? | Original title; preserve combined income/OCI grouping |
| section_path | tuple[str,...] | Ordered labels and/or source identifiers |
| currency_raw, scale_raw | str? | Raw header evidence (can be same literal) |
| currency | str? | ISO 4217 when verified, e.g. TRY |
| monetary_scale | int? | Confirmed positive multiplier (e.g. 1000); unknown null |
| accounting_basis | enum | inflation_adjusted, nominal, other, unknown; evidence required |
| measurement_basis_date | date? | Price-level measurement date if known |
| restatement_status | enum | explicitly_restated, explicitly_not_restated, unknown |
| basis_evidence | str? | Source note/header reference; markers alone may be insufficient |

## Observation fields

| Field | Type | Definition |
|---|---|---|
| observation_id | str | Deterministic physical locator, independent of mapped label |
| statement_id | str | Owning source statement |
| row_index, cell_index | int | Document-relative direct row and cell ordinal (define zero-based convention) |
| source_xpath | str | Reproducible DOM locator; preserve span-grid coordinates separately |
| grid_column | int? | Logical expanded header-grid index |
| raw_row_class | str? | Original row class, e.g. role-row token |
| original_account_id | str? | Verified official source concept ID/QName if actually present |
| source_account_locator | str | Nonofficial role/row/caption/occurrence reference |
| original_label | str? | Original text, including mixed-language typed caption |
| label_language | enum | tr/en/mixed/unknown |
| hierarchy_path | tuple[str,...] | Source path; unresolved hierarchy flagged, not inferred as certainty |
| footnote_raw | str? | Original note cell text |
| context_kind | enum | instant, duration, unknown |
| period_start | date? | Required for known duration; null for instant |
| period_end | date? | Instant date or duration end |
| column_role | enum | current, comparative, other, unknown |
| duration_kind | enum | ytd, quarter, annual, other, unknown; Q1 may satisfy multiple query classifications without duplicating fact |
| header_path_raw | tuple[str,...] | Ordered date and dimensional header text |
| dimensions | tuple[DimensionMember,...] | Canonical ordered axis/member records, e.g. bank currency composition or equity member |
| raw_value | str? | Exact visible text; blank string distinct from absent cell |
| raw_title | str? | Numeric HTML title if present |
| parsed_value | Decimal? | Displayed/source amount before monetary scale |
| value_status | enum | present, blank, absent, invalid, ambiguous, unsupported |
| unit_kind | enum | monetary, per_share, shares, percent, ratio, other, unknown |
| unit_raw | str? | Original unit evidence |
| currency | str? | Confirmed applicable presentation currency |
| monetary_scale | int? | Confirmed multiplier for monetary values only |
| normalized_value | Decimal? | parsed_value × scale for confirmed monetary value; nonmonetary canonical normalization only under explicit unit policy |
| normalization_status | enum | normalized, not_applicable, unresolved, invalid |
| scope | enum | Report/statement scope with evidence |
| basis_status, measurement_basis_date | enum/date? | Accounting basis inherited only from proven applicable evidence |
| validation_status | enum | unchecked, valid, warning, error |

`DimensionMember` contains axis ID or provisional locator, member ID or provisional locator, original caption, ordinal and evidence. Null unknown is different from an empty (known nondimensional) tuple. Parent abstract rows can be recorded separately as structural rows; not fabricated numeric facts. Physical missing cells must be explicitly represented or counted with an issue, distinct from observed blank.

## Taxonomy and diagnostics

| Field | Type | Meaning |
|---|---|---|
| taxonomy_version | str | Immutable mapping release identifier |
| standard_account_id | str? | Kapfinance-defined stable concept ID (not claimed official) |
| mapping_status | enum | mapped, unmapped, ambiguous, not_applicable |
| mapping_rule_id | str? | Reviewed rule identity |
| mapping_candidates | tuple[str,...] | Candidate IDs, never automatic ambiguous selection |
| mapping_evidence | str? | Official schema/reference and reviewed contextual rationale |
| standard_parent_id | str? | Parent in standardized taxonomy, not arbitrary label hierarchy |
| effective_from/to | date? | Validity only when known; taxonomy version independent of time |
| issue_code | str | Stable diagnostic e.g. UNKNOWN_SCALE, HEADER_MISMATCH, VALUE_CONFLICT |
| severity | enum | info, warning, error |
| issue_locator | str | Report/table/row/cell path |
| issue_message | str | Human-readable reason and evidence |

## Worked examples (archive-derived)

ASELS 1688432, balance sheet, cash row `general_role_210015-row-4`, current instant 2026-09-30, consolidated, raw `31.845.162`, title `31845162`, parsed Decimal `31845162`, currency TRY, scale 1000, normalized `31845162000`, note 3, official concept ID unknown. Comparative cell 2025-12-31 is distinct, normalized `36159144000`. Do not replace its value with annual report's `29086476000` (ASELS 1561039). Both retained with report-specific provenance and publication times.

AKBNK 1688323 assets current total 4,197,902 million TL; TC 2,644,107 and FC 1,553,795 in separate dimension members. Total normalized `4197902000000` TRY. Never aggregate TC + FC + Total. AGESA 1687702 blank or literal zero preserved with different status, and scope separate.

ASELS typed EPS raw `580,50000000`, parsed Decimal `580.50000000` if locale confirmed; unit per_share, denomination/scale unresolved, normalized null. Do not scale with monetary header. Original Turkish caption remains even with English parent label.
