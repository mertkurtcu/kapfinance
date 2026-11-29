# Kapfinance — Project audit

**29 November 2026 | Phase 0 | Evidence-based baseline**

## Executive decision

Preserve the existing package and local-archive workflow, but do not treat v1.1.10 output as financially reliable. The archive is a substantial asset; its metadata, comparative periods, dimensions and publication history are not represented by the current API. Prioritize characterization tests and a lossless observation model over acquisition, convenience pivots or new releases.

Status terms: **V** = verified from the source or archive; **R** = reproduced by execution; **U** = unverified; **P** = proposal. Severity is a proposed triage, not a measurement of realized financial loss.

## 1. Evidence and scope

- Source: `kapfinance-main.zip`, 30,176 bytes, ZIP comment `d76ad7aaec8bf96c1fc39c374126c9741a26077f`, SHA-256 `57f383a2dc2cc197ccfc0d9b70854f181ab69d6771699a8b7207c42d83153d28`. Version 1.1.10 in metadata and package. ZIP comment is a candidate commit identifier, not independently authenticated.
- Local report inputs: `FinancialTable.rar`, `FinancialTable(1).rar`, four standalone 2025 Q4–2026 Q3 RARs, `Symbol_Mapping.csv`. Inventory all archive headers; inspect 32 purposively selected extracted HTML documents across six report groups. No exhaustive cell reconciliation or full-corpus parser run.
- The repository URL in `pyproject.toml` is `https://github.com/mertkurtcu/kap-finance`. Connected repository search returned no match; direct repository lookup returned 404. The live GitHub state, tags, history, CI and PyPI publication are not verified. The uploaded ZIP is the audit baseline, not necessarily current HEAD.
- No implementation or original archive was modified; extraction and tests occurred on a temporary copy. The documents are local deliverables only.

## 2. Repository and public surface (V)

```text
kapfinance-main/
  kapfinance/
    __init__.py
    financial_data_manager.py
  tests/test_basic.py
  pyproject.toml
  requirements.txt
  README.md
  LICENSE
  .gitignore
  doc                     # one-byte file
  kapfinance-gh-logo-light
```

`FinancialDataManager` is the single exported class. Constructor takes a local folder, recursively indexes `.xls`, and creates four in-memory caches. Public methods: `list_available_tickers`, `get_balance_sheet`, `get_income_statement`, `get_comprehensive_income_statement`, `get_cash_flow`, and four corresponding `load_*_data` methods. Getters accept `ticker`, `start`, `end` and return period-indexed pandas DataFrames or `None`. There is no acquisition client, report catalog, metadata API, taxonomy, persistent store, provenance model or dedicated parser module in this snapshot.

Pipeline: filesystem walk → group and period inferred from basename → `pandas.read_html` → first Turkish keyword-matching table → columns 1 and 3 → scale detection from first table → numeric conversion → label-based pivot (`aggfunc='first'`). Separate statement caches repeat parsing and retain only tuples.

Dependencies: Python >=3.9; pandas >=1.5, NumPy >=1.23, lxml >=4.9; setuptools/wheel build backend. The requirements file agrees with runtime metadata. No need for a database or new runtime dependency for the first parser milestone. MIT software license exists; it does not establish redistribution rights for KAP data.

## 3. Preserve

- Existing import `from kapfinance import FinancialDataManager` and four familiar getters; preserve call signatures with deliberate compatibility policy.
- Recursive local archive discovery, period filtering intent and lazy reads; retain good separation between initialization and retrieval at public API level.
- Standard setuptools package metadata, version declaration, MIT license, README examples and initial pytest suite.
- Original HTML exports and symbol mapping; keep source filenames, bytes and metadata rather than regenerating originals from flattened outputs.

## 4. Tests and build

Environment: Linux, Python 3.13.5, pandas 2.2.3, NumPy 2.3.5, lxml 6.1.1, pytest 9.0.2.

| Command | Observed result |
|---|---|
| `python -m pytest -q --disable-warnings` | Collection error: `ModuleNotFoundError: financial_data_manager` |
| `PYTHONPATH=kapfinance python -m pytest -q --disable-warnings` | 2 passed, 2 failed |
| Local wheel build | `kapfinance-1.1.10-py3-none-any.whl` produced in temporary directory |

Pass: `test_list_tickers`, `test_read_error`. Fail: `test_balance_sheet_loading` (`None`), `test_scale_detection` (`None.iloc`). Both mocked tables omit the balance-sheet section heading required by `_extract_table`; they cannot reach the intended numeric/scale assertions. Fix fixture and test imports before drawing conclusions from these two failures. A wheel build is not an installation or financial correctness certification. No cross-version or cross-platform tests run.

## 5. Findings and risk register

All source references below are to `kapfinance/financial_data_manager.py` unless noted. Line numbers refer to original ZIP.

| ID | Severity | Evidence / consequence | Resolution |
|---|---|---|---|
| A01 | P0 | V: lines 147–157 use four exact Turkish section selectors; 32 sampled English exports have none. General income and OCI share a top-level table, banks/insurers use different roles. Reports can yield no result. | Role/structure-aware parser; language-independent fixtures. |
| A02 | P0 | V: 104–117 select first matching table and columns 1 and 3. Nested HTML and bank headers invalidate fixed positions; comparative, quarter and dimension cells are omitted. | Direct DOM rows and expanded header grid, all source cells. |
| A03 | P0 | V: 28–52 look for `sunum para birimi` in first table, default to 1 on failure; sampled exports use `Presentation Currency` and TL/thousand/million. Scaling can be understated by 1,000 or 1,000,000. | Explicit scoped currency/unit detection, unknown status, no default. |
| A04 | P0 | V: 181–188 pivot first by period/description. 520 group-periods have two source files, including consolidated and separate; repeated labels in a statement are also observed. Values can be silently conflated. | Physical fact identity and explicit selection policy; reject ambiguous pivots. |
| A05 | P0 | V: 137–142 retain only label, value, scale, filename period; publication date, report identifier, consolidation, comparative context, source cell, dimensional member and inflation basis are dropped. | Versioned report/observation model; as-of filtering. |
| A06 | P0 | V: 115 drops missing cells; 172–188 converts failures to NaN, pivot may drop all-null accounts. `float` and blanket punctuation replacement cannot distinguish malformed numbers and unit types. | Preserve blank, zero, invalid and unsupported separately; Decimal; validate title/display. |
| A07 | P1 | V: 75 stores multi-symbol group as ticker; `A1CAP-ACP` will not automatically resolve `A1CAP` or `ACP`. 197–210 use original caller ticker to retrieve an uppercased cache key. | Normalize keys; temporal alias resolution; distinguish issuer from security. |
| A08 | P1 | V: 78–84 infer period from filename, pad to 2 digits; 166–169 compare strings. No validated fiscal calendar or period-input format. | Parse header dates; filename as corroboration; compatibility normalization. |
| A09 | P1 | V: 96–102 and 110–111 suppress errors into no result; 127–135 caches failed/empty lookups. No structured diagnostics or retry/invalidation. | Typed errors, parse coverage and revision-aware cache. |
| A10 | P1 | V: 7 configures root logging on import; 217 hardcodes Windows example path. Tests import internal module incorrectly. | Library logger, portable paths and package import. |
| A11 | P2 | V: repeated full HTML reads for each getter, unbounded per-ticker caches; no benchmark. | Parse once per content hash; bounded cache; benchmark. |
| A12 | P1 | V: ZIP lacks GitHub Actions, changelog, contributing guide, explicit test extras, supported-version matrix and regression fixtures. README mostly Turkish and describes existing convenience API. | English docs, CI, release checklist, preserve license. |
| A13 | P0 | U: KAP access and redistribution permissions; archive completeness versus KAP universe; original taxonomy definitions; precise IAS 29 bases. | Verify official terms and acquire authenticated metadata before public data distribution or completeness claims. |

## 6. Archive profile (V)

| Combined archive | Periods | Files | Distinct report groups |
|---|---|---:|---:|
| FinancialTable.rar | 2024 Q1–2025 Q3 | 4,723 | 706 |
| FinancialTable(1).rar | 2025 Q4–2026 Q3 | 2,881 | 748 |
| Combined, nonoverlapping periods | 11 quarters | 7,604 | 761 |

7,084 distinct group-period pairs; 520 contain exactly two filings; no repeated numeric filename identifiers across combined archives. All 7,604 filenames fit `<group>_<digits>_<year>_<quarter>.xls`. Four standalone archives match the newer combined archive by filename, uncompressed size and CRC; do not import both as independent reports. CRC equality is not cryptographic proof. `Symbol_Mapping.csv` contains 797 unique symbols, 748 groups and 2,689 unique group-period pairs, matching the newer archive inventory (0 missing in either direction). These counts are coverage of supplied inputs, not a completeness assertion about KAP.

## 7. Open-source readiness and quality gates

Keep current license. Verify provenance and KAP terms independently. Add deterministic unit and fixture regression tests, clean wheel install/smoke test, supported Python versions and Linux/Windows CI (macOS if declared supported), lint/type checks appropriate to project size, English README/API docs, changelog, release artifacts and reproducible environment. Pin CI tooling; maintain compatible runtime bounds justified by tests. No claimed CVE audit or performance baseline. No premature PyPI release until financial correctness gates pass.

## 8. Decision and next step

Audit complete for the supplied snapshot, not for current GitHub HEAD or the full cell corpus. See `FINANCIAL_REPORT_SPECIFICATION.md` for observed structure; `ROADMAP.md` for ordered milestones. Obtain repository access and approve the proposed design before implementation. Suggested documentation-only commit: `docs: establish project audit and development roadmap`.
