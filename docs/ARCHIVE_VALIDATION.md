# Archive validation

Run the internal validator against an ordered manifest of extracted archive members. The default limit is 100 manifest records. To make a repeatable pilot, pin the original archive, exclude previously validated locators and digests, and select a fixed order across the available sectors and periods. Sector and period coverage in the results comes from independently checked enumeration and source-backed report metadata.

```console
python -m kapfinance._archive_validation --root /private/extracted --manifest /private/pilot.jsonl --namespace original-archive-v1 --limit 100
```

Each UTF-8 JSON Lines record has these fields. The example uses a synthetic locator and digest.

```json
{"path":"sector/sample.xls","locator":"original/folder/sample.xls","occurrence":0,"sha256":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef","size":1234}
```

- Set `sha256` and `size` from the original member bytes. A digest generated from the same extracted copy under review cannot independently establish original archive identity.
- Set `path` relative to `--root` and `locator` to the exact archive member locator. If two members share a locator, give each a distinct extracted path and preserve its zero-based occurrence. Use a stable `--namespace` for the original archive.
- Keep the manifest and extracted files private. The CLI uses an automatically removed local SQLite catalog. Its disk usage grows with the number of examined members. It reads one manifest record and one member at a time, with a 16 KiB line cap and the enumeration profile's 8 MiB member cap.

The JSON output contains aggregate report counts, statement roles, verified cells, nominal periods, and fixed diagnostic codes. Findings can overlap. Statement evidence and extraction counts are measured separately from unresolved presentation metadata and reconciliation. A value can be verified as an explicit zero only when the source has a numeric zero. A blank has no reported amount.

The catalog verifies replay against the stored source bytes. A separate standard-library HTML reader checks statement and cell spans, value literals and titles, amounts, missing values, context evidence, and physical bindings. Presentation currency, scale, scope, and reporting dates use the existing source-backed metadata rules. Typed per-share denominations remain unresolved when the statement's monetary units do not apply.

A verified physical column binding can retain an unclassified period label. An unresolved-period finding still prevents complete extraction verification and reconciliation for that statement. The validator checks the original marked header cell and its column position even when the period has no typed interpretation.

Reports accepted by the original enumeration profile keep that profile and its evidence. When the original profile rejects a statement role or pair, the CLI tries the versioned archive profile. It recognizes exact reviewed sequences for general-company split income and OCI, participation banks, alternate banking, and finance companies. Each interpretation retains the original role tokens and order. A physically empty equity-header row is accepted only when the declared spans fill it and the next physical row is the period anchor. Unproven rows and unknown or mixed role sequences remain ambiguous.

The second archive adapter version admits finance-company enumeration and binds TC/FC/Total for reviewed participation-bank, alternate banking and finance-company roles. The same two-row parent-grid and source column marker rules apply. Historical adapter versions retain their original decisions and replay keys. An empty display with a numeric title is counted separately as `title_without_display`, retains both witnesses and carries no reported amount.

The third archive adapter version admits four reviewed general-company sequences and three holding-company sequences. The CLI retains rejected interpretations when the extended profile cannot prove a complete report. For general-company, banking and finance-company balance sheets with a third instant header, the adapter requires an explicit `Pre-Previous Period` date and three distinct, descending instants. A dimensional balance sheet must also prove all nine TC/FC/Total slots and their original period parents. Missing dates, ambiguous parent links and incompatible column markers leave the affected bindings unresolved.

Reconciliation runs the configured equations within a verified source context on exact reported operands. It records missing or ambiguous captions, blank operands, unverified values, and unresolved presentation separately. A difference is an arithmetic discrepancy in the reported values. Cross-statement reconciliation is unavailable when the evidence does not establish a common measurement basis. Coverage applies to the configured equations and evidenced layouts.

The Phase 2G result covers the 2,881 original members verified against the pinned RAR. The 19,064 older extracted-only files remain unverified. In the verified archive, all incomplete extractions are linked to display/title conflicts or title-only cells. Denomination, nominal calendar, and reconciliation findings are recorded independently. See the [final integration record](PROJECT_STATUS.md#phase-2g-final-integration).

Exit status is `0` for a nonempty run without hard findings, `1` for an empty run or a source identity failure, catalog failure, parser defect, or source discrepancy, and `2` for an invocation or input setup error. Inspect the aggregate coverage for unsupported layouts and unresolved metadata, which can occur in a run with exit status `0`.

| Finding | Triage |
| --- | --- |
| `source_identity_failure` | Check the original archive member, manifest digest and extracted copy before interpreting the report. |
| `catalog_failure` | Inspect the failed source round trip or interpretation replay. |
| `unsupported_layout` | Review the indicated enumeration blocker, statement grid, row format or value syntax against the original source. |
| `ambiguous_source` | Investigate an unproven report boundary, role or pair. Wait for sufficient source evidence before assigning a report identity. |
| `unresolved_metadata` | Inspect the cited presentation or period cues. Preserve unresolved fields and typed denominations as missing. |
| `parser_defect` | Reproduce the role or evidence category on an authorized private copy and add a minimal synthetic regression. |
| `source_discrepancy` | Check the original displayed and title values or the reported operands. Preserve the filing as submitted. |
| `reconciliation_unavailable` | Review the named rule and missing evidence or operand before comparing amounts. |

## Fourth archive adapter

Kapfinance 2.2.0 adds `kap-excel-html-single-archive-v4` for
the following historical sequences. Every token in a row must carry the
indicated family prefix and occur in source order.

| Prefix | Role suffixes in order |
| --- | --- |
| `general_role_` | `210000 310003 520000 610000` |
| `general_role_` | `210000 310000 420000 520000 610000` |
| `holding_role_` | `210000 310004 420000 520000 610000` |
| `holding_role_` | `210000 310004 410000 520000 610000` |

Directory queries retain v3 for existing accepted reports. The new adapter
can recover a previously rejected sequence or a historical information block.
It accepts one optional heading reading `General Information About Financial Statements`
and a single nonempty plain paragraph directly after the report fields.
The paragraph supplies no authoritative period, currency, scale or scope.
The public web adapter and previous archive profiles keep their existing decisions.

The new balance and cash flow roles require the supported two-column
instant and duration layouts respectively. Reconciliation checks reported
balance totals, liabilities plus equity, and opening cash plus change where
the operands are unambiguous. Account mappings stay specific to source roles.

Early equity statements can contain a 48-column matrix with five levels
of dimension headers and no explicit column or parent IDs. The parser checks
the reviewed span pattern, subtotal positions, row blocks and full value
width. Each physical position keeps the complete path of original header
cells. The independent reader reconstructs that path from byte offsets and
spans. Partial marker sets, broken spans and missing slots prevent binding.
Reports with explicit source markers continue to use the indexed parser.
