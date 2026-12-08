# Kapfinance — Financial data dictionary

29 November 2026 | Proposed broader schema v0.1 | Phase 2A internal contract accepted; 2B.1 additions below. Broader financial schema not implemented. `?` means nullable/unknown, never a made-up default. Internal stable identifiers are not asserted official KAP identifiers. Decimal serialized as base-10 strings. Dates ISO 8601; publication preserves literal and local timezone resolution separately. Enums support `unknown` where source evidence insufficient.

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


## Phase 2A.3 internal source/metadata contract (accepted)

The following describes the locally implemented `kapfinance.models` types; it supersedes corresponding proposed field names above, not the broader observation schema. Package remains 1.1.10; internal metadata JSON format is independently versioned. Phase 2A.3 accepted after final Windows and remote CI verification at `6a26cb3`; Phase 2A.4 maintainer merge approval and verified merge remain pending.

| Field / method | Type | Invariant |
|---|---|---|
| SourceDocument.sha256 | str | Lowercase 64-hex SHA-256 of exact undecoded bytes; never a metadata hash |
| SourceReportRef.report_id | str | `sha256:<digest>:report:<ordinal>`; explicit nonnegative source ordinal |
| SourceLocation.location_key | tuple | namespace, locator kind, original locator, optional member occurrence, document SHA-256; not an event ID |
| SourceLocation.evidence | tuple[Evidence, ...] | Ordered original literals, includes URL authority evidence; retained independent of location key |
| ReportMetadata.snapshot_key | tuple[str, str, str, str, str] | report_id, schema_version, extractor_version, config_hash, evidence_revision |
| evidence_revision | str | SHA-256 of ordered canonical evidence array; independent from interpretation |
| interpretation_fingerprint | str | SHA-256 of complete canonical interpretation envelope, excluding itself; derived, verified on JSON load |
| canonical_interpretation() | str | Deterministic domain-versioned JSON including every interpretation field, evidence and issues, explicit nulls |
| candidate_filename_disclosure_id | str? | Original filename token; never an official ID by inference |
| verified_kap_id, verified_issuer_id | str? | Exact nonblank, printable no-whitespace identifier, leading zeros retained; owning record's matching authoritative/verified evidence required |
| SourceLocation.verified_url | str? | Absolute HTTP(S) ASCII URI, valid hostname/IP, port and escapes, no credentials; exact matching authoritative/verified evidence required |
| Evidence.field | str | Exact owning model attribute for a verification link |
| Evidence.kind | enum | filename, body, authoritative, explicit_assumption |
| Evidence.original_literal | str | Verbatim source value; empty/whitespace literals retained |
| Evidence.locator | str | Nonblank source reference, not independently authenticated |
| Evidence.resolution_status | enum | unknown, observed, verified, assumed, conflict |
| publication_raw | str? | Literal, including empty string |
| publication_local | datetime? | Naive local wall time, fold=0 |
| publication_timezone | str? | Named label or canonical fixed UTC offset; no implied default |
| publication_timezone_provenance | enum? | verified / assumed; required for non-null timezone |
| publication_time_resolution | PublicationTimeResolution? | Explicit time/zone candidate resolution; null if unresolved |
| PublicationTimeResolution.local | datetime | Exact same naive local wall time |
| PublicationTimeResolution.timezone_name | str | Exact same zone label |
| PublicationTimeResolution.possible_offsets_seconds | tuple[int, ...] | Unique sorted candidate offsets within ±24h (exclusive); 0 = nonexistent, 1 = unique, 2 = ambiguous |
| PublicationTimeResolution.rules_source | str | Nonblank caller-supplied source/version description; fixed-offset helper uses explicit fixed offset |
| publication_utc | datetime? | Aware UTC only if exact unique explicit resolution and provenance; no normalization for gaps/overlaps |
| retrieved_at | datetime? | Actual capture time, UTC-normalized; never publication evidence |

For non-null verified identifiers/URL, all AUTHORITATIVE + VERIFIED literals for the exact field must agree with the selected value. Other evidence (including explicit CONFLICT) remains untouched; contradictory authoritative verified claims require unresolved None until externally resolved. Caller verifies actual KAP authority; model checks structure, not authentication. Named-zone candidate offsets from caller-supplied rules are attestations; model never loads a timezone DB implicitly. Use a caller-loaded keyed ZoneInfo helper for transition-aware resolution. No UTC if rules unavailable or ambiguity/gap unresolved. See `IMPLEMENTATION_PLAN.md` for canonical encoding, URL syntax and exact guard contract.

ReportMetadata and SourceLocation JSON envelope version 2 rejects old v1 payloads; no automatic migration for unreleased internal models. Other existing records and new PublicationTimeResolution use v1. Key reuse must use `assert_snapshot_compatible`: same key plus identical canonical payload/digest only; conflicts raise and must not overwrite. Independent capture event IDs are deferred to 2B and must not collapse otherwise identical captures via location_key. No persistence or catalog implemented in 2A.3.

## Phase 2A.4 contract confirmation — 5 December 2026

The implemented internal source/metadata fields and v2 envelopes above are accepted; final independent review identified no additional blocking model defect. This does not implement or accept the proposed broader issuer/statement/observation schema. Unknown nulls and explicit unknown enums, blank raw literals, ordered contradictory evidence, and independent report/capture/extraction identities must remain distinct in Phase 2B. R4 capture-event ID design and atomic conflict retention are not yet implemented. `verified_correction_of` remains a structurally validated caller assertion requiring external authority during extraction; verified IDs/URLs require linked evidence, not merely syntax. Fingerprints detect changed payloads when the original digest is retained, not deliberate rehashing or authenticity. SourceLocation v2 has evidence linkage and structural validation, not a metadata interpretation digest; only ReportMetadata v2 carries that fingerprint. Future storage verification must preserve source bytes and capture evidence. See PROJECT_STATUS.md and ROADMAP.md for acceptance status and handoff.

## Phase 2B.1 internal ingestion records — 5 December 2026

| Record / field | Type and semantics |
|---|---|
| CaptureEvent.capture_id | UUID, RFC 4122 variant/version 4; independently generated unless supplied for replay |
| CaptureEvent.location | Complete immutable SourceLocation; unchanged five-part location key |
| CaptureEvent.capture_method | Nonblank caller/import method text; not authenticated acquisition |
| CaptureEvent.provenance | Optional nonblank caller-supplied manifest/batch reference |
| CaptureEvent.evidence | Ordered immutable tuple of Evidence |
| SourceDescriptor | Namespace, locator kind, original locator/name, optional member occurrence/verified URL and evidence; no document identity until bytes read |
| IngestedSource.document | SourceDocument with exact-byte SHA-256 and size |
| IngestedSource.capture | CaptureEvent; location property delegates to capture.location |
| IngestedSource.raw_bytes | Exact immutable bytes, including empty |
| IngestedSource.diagnostics | Computed immutable tuple; EMPTY_SOURCE for zero-length input |
| Diagnostic | IssueCode, nonblank message, optional source namespace, original locator, attempted capture UUID; in-memory only |

CaptureEvent JSON envelope v1 contains canonical lowercase hyphenated UUID, method, provenance (null if absent), full SourceLocation v2 envelope and ordered Evidence v1 envelopes. JSON keys are sorted, ASCII-escaped and compact; nested location representation must be canonical (retrieval normalized UTC or null). Whitespace and object-key order in input are immaterial; unknown fields/versions, duplicate keys, malformed nested records and non-UUID4 identities fail closed. Complete canonical event payload is replay comparison domain; actual document and bytes are also compared for ingestion-result replay. Neither import nor catalog acceptance timestamp is stored here; retrieval is not filesystem mtime. No report ordinal, official disclosure ID or media type is inferred.

Stable codes: SOURCE_NOT_FOUND, SOURCE_READ_FAILED, EMPTY_SOURCE, INVALID_ARGUMENT, INVALID_CAPTURE_ID, INVALID_CAPTURE_RECORD, CAPTURE_ID_MISMATCH, CAPTURE_PAYLOAD_COLLISION, INCONSISTENT_SOURCE, RESOURCE_LIMIT_EXCEEDED. Failed reads/limits return no successful IngestedSource or fabricated digest. SourceIngestionError carries the diagnostic; expected underlying failures retain their cause. No persistent diagnostics or capture registry is implemented. Existing Phase 2A JSON contracts remain unchanged.

## Phase 2B.2B internal record contracts (v1)

Frozen internal records use exact type/version/data envelopes, explicit nulls, immutable tuples serialized as arrays, strict nested types, canonical sorted compact ASCII JSON (UTF-8 bytes), no nonfinite values or duplicate/unknown keys. Existing CaptureEvent nested envelope unchanged. No separate EnumeratedReport entity.

- FormatObservation: document_sha256, size_bytes, detector_version, signature, bom, encoding_declarations, selected_encoding, format_status. Signatures EMPTY/HTML_PREFIX/OLE_MAGIC/ZIP_MAGIC/XML_PREFIX/OTHER_TEXT/UNKNOWN/CONFLICT; BOM NONE/UTF8/UTF16_LE/UTF16_BE/UTF32_LE/UTF32_BE/OTHER; format status EMPTY/CANDIDATE/CONFIRMED_HTML/AMBIGUOUS/UNKNOWN. No filename or capture.
- EnumerationConfig: adapter_id, detector_version, parser_policy, max_source_bytes, max_elements, max_depth, max_outer_tables, max_evidence, max_token_bytes, max_lexical_tokens. Fixed policies; positive caps at or below 8 MiB, 100000, 64, 32, 256 (anchors and diagnostics separately), 65536, 1000000.
- ParserProfile: python_implementation, python_version, lxml_version, libxml_runtime, libxml_compiled, parser_policy. Actual runtime tuples; distinct profile keys.
- BoundaryEvidence: kind, start_byte, end_byte_exclusive, literal, dom_path, source_line. Both coordinates or neither; within exact source, end-exclusive. DOM locators auxiliary. Kinds ENVELOPE/HEAD_PROFILE/ISSUER_ANCHOR/REPORT_TITLE/REPORT_FIELD_LABEL/STATEMENT_HEADER/STATEMENT_ROLE/CLOSURE/UNASSIGNED_REGION/COMPETING_ANCHOR.
- ReportBoundary: scheme, start_byte, end_byte_exclusive, span_sha256. WHOLE_DOCUMENT_V1, 0, exact size, exact document digest; only one complete boundary in v1.
- EnumerationIssue: code, stage, severity, paired coordinates, dom_path, detail_code; stable tags, stage order FORMAT/LEXICAL/PARSE/STRUCTURE/BOUNDARY/COMPATIBILITY, severity INFO/WARNING/ERROR.
- EnumerationInterpretation: document_sha256, size_bytes, enumerator_version, config, parser_profile, format, status, family, boundaries, evidence, diagnostics, config_hash, parser_profile_hash, interpretation_fingerprint. Status COMPLETE/EMPTY/UNSUPPORTED/AMBIGUOUS/MALFORMED/RESOURCE_LIMIT; family GENERAL/BANKS/INSURANCE only COMPLETE. Noncomplete records have zero proposed refs, null family and error diagnostic. Ordered evidence by byte interval/kind/literal/path/line, null last; diagnostics by stage/interval/code/path/detail/severity.
- EnumerationRun: capture, interpretation, runtime_platform, native_diagnostics, native_log_truncated. Run-only provenance and bounded native logs (32 entries, 512 chars each).

config_hash and parser_profile_hash are SHA-256 of respective complete canonical v1 envelopes. Interpretation key (document_sha256,1,enumerator_version,config_hash,parser_profile_hash). Fingerprint SHA-256 of type EnumerationInterpretationPayload/version 1/data including every interpretation field and derived config/profile hashes except interpretation_fingerprint. Capture, paths, timestamps and native diagnostics excluded from canonical interpretation. Compare complete payload and ordered physical mapping separately. Proposed refs derive from mapping tuple order; structural record validity is not source proof, replay required. Existing models and public exports unchanged.

Phase 2B.2R changes enumerator_version to enumeration-v2 to distinguish corrected comparison semantics from the unaccepted enumeration-v1 candidate. Serialization schema v1, format detector, parser policy, adapter and physical boundary scheme are unchanged. Canonical source replay requires the actual matching algorithm and parser profile; mapping compatibility remains a separate pure guard.

## Phase 2B.3A approved metadata contract

Nine immutable internal v1 records: SourceSpan, MetadataObservation, FieldDecision, StatementContext, StatementPresentation, MetadataConfig, MetadataIssue, MetadataInterpretation and MetadataRun. See final A–F adjudication (SHA-256 in ADR-2B-08) for exact fields and owner matrices. Observations preserve original decoded literal, source-relative end-exclusive span/hash, scope, statement ordinal and selector; filename-only observations have no source span. Equal spans with different selectors remain distinct; duplicate logical observations are prohibited. Raw evidence is OBSERVED; resolution belongs to field decisions. Contexts preserve axis, physical row/cell ordinal, raw attributes and typed period or qualifier. TC/FC/Total are dimensional qualifiers, not currencies.

Statement-local currency/scale only: TL -> TRY/1, 1.000 TL -> TRY/1000, 1.000.000 TL -> TRY/1000000. Scope derives at report level only from complete consistent statement evidence. Current coverage endpoints are independently supported by required role contexts; comparative and supplementary three-month contexts do not replace cumulative periods. No fiscal boundaries inferred. Publication date and naive local clock are separate; date-only does not imply midnight, no inferred zone/UTC. Filename identifiers are candidates only. Captions do not prove IAS 29, restatement or corrections.

New records use exact version-1 ASCII-escaped canonical JSON envelopes, fixed derived fingerprint domains, explicit nulls, strict nested validation. Accepted ReportMetadata v2 Unicode canonical hashing and evidence projection remain unchanged. Default limits: 1024 observations, 256 contexts, 4096 UTF-8 bytes per literal, 256 issues, 4194304 canonical and record wire bytes, 8388608 run transport bytes, depth 64, 32 native notes of 512 UTF-8 bytes each. Physical acquisition order, literal-before-observation-before-context precedence, independently bounded fatal diagnostics, exact projected contributions and final full envelope accounting. No partial accepted interpretation or OS resource guarantee.
