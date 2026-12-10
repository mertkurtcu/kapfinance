"""Internal CLI for validating a stream of manifest-pinned archive members."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
import hashlib
from itertools import islice
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from typing import BinaryIO, Dict, Iterator, Optional
from uuid import uuid4

from ._archive_evidence import StatementWitness, has_third_balance_header, statement_rows, verify_cells
from ._archive_reconciliation import reconcile
from ._balance_sheet import _LAYOUT as _GENERAL_BALANCE
from ._banking_balance_sheet import _LAYOUT as _BANK_BALANCE
from ._banking_cash_flow_statement import _LAYOUT as _BANK_CASH
from ._banking_income_statement import _LAYOUT as _BANK_INCOME
from ._banking_oci_statement import _LAYOUT as _BANK_OCI
from ._banking_off_balance_sheet import _LAYOUT as _BANK_OFF_BALANCE
from ._cash_flow_statement import _LAYOUT as _GENERAL_CASH
from ._catalog import CatalogError
from ._catalog_interpretations import SQLiteCatalog
from ._equity_statement import parse_equity_statement
from ._general_statement import GeneralStatement, LayoutIssue, _VerifiedStatementSource, parse_statement
from ._income_statement import _LAYOUT as _GENERAL_INCOME
from ._insurance_statement import (
    _BALANCE_SHEET as _INSURANCE_BALANCE, _CASH_FLOW_STATEMENT as _INSURANCE_CASH,
    _INCOME_STATEMENT as _INSURANCE_INCOME,
)
from .enumeration import (
    EnumerationConfig, EnumerationInterpretation, EvidenceKind, IssueCode, Status, _ALTERNATE_BANK_ROLES,
    _ARCHIVE_EQUITY_ROLES, _CELL_ARCHIVE_CONFIG, _FINANCE_ROLES, _PARTICIPATION_ROLES,
    _HOLDING_VARIANTS, _REMEDIATION_CONFIG, _SPLIT_GENERAL_ROLES, enumerate_source,
)
from .metadata import MetadataConfig, PeriodKind, extract_metadata
from .models import Scope
from .source import SourceDescriptor, ingest_bytes


_MAX_LINE = 16384
_MAX_MEMBER = EnumerationConfig().max_source_bytes
_SHA256 = re.compile(r"[0-9a-f]{64}")
_LAYOUTS = {layout.role: layout for layout in (
    _GENERAL_BALANCE, _GENERAL_INCOME, _GENERAL_CASH, _BANK_BALANCE, _BANK_OFF_BALANCE,
    _BANK_INCOME, _BANK_OCI, _BANK_CASH, _INSURANCE_BALANCE, _INSURANCE_INCOME, _INSURANCE_CASH,
)}
_BANK_LAYOUTS = (_BANK_BALANCE, _BANK_OFF_BALANCE, _BANK_INCOME, _BANK_OCI, _BANK_CASH)
for _roles, _family_name in ((_PARTICIPATION_ROLES, "participation banking"),
                             (_ALTERNATE_BANK_ROLES, "banking"), (_FINANCE_ROLES, "finance company")):
    _LAYOUTS.update({role: replace(layout, role=role, family_name=_family_name)
                     for role, layout in zip(_roles[:-1], _BANK_LAYOUTS)})
_LAYOUTS[_SPLIT_GENERAL_ROLES[1]] = replace(_GENERAL_INCOME, role=_SPLIT_GENERAL_ROLES[1],
                                           section_labels=("PROFIT (LOSS)",))
_LAYOUTS[_SPLIT_GENERAL_ROLES[2]] = replace(_BANK_OCI, role=_SPLIT_GENERAL_ROLES[2],
                                           family_name="general-company")
_LAYOUTS["general_role_310002"] = replace(_GENERAL_INCOME, role="general_role_310002")
_LAYOUTS["general_role_410000"] = replace(_LAYOUTS[_SPLIT_GENERAL_ROLES[2]], role="general_role_410000")
_LAYOUTS["general_role_510011"] = replace(_GENERAL_CASH, role="general_role_510011")
for _holding in _HOLDING_VARIANTS:
    _LAYOUTS.update({role: replace(layout, role=role, family_name="holding company")
                     for role, layout in zip(_holding, (_GENERAL_BALANCE, _GENERAL_INCOME,
                                            _LAYOUTS[_SPLIT_GENERAL_ROLES[2]], _GENERAL_CASH))})


def _recoverable_roles(interpretation: EnumerationInterpretation) -> bool:
    return any(issue.code in (IssueCode.ROLE_CONFLICT, IssueCode.INCOMPLETE_STATEMENT_PAIR)
               for issue in interpretation.diagnostics)


@dataclass(frozen=True)
class _Member:
    path: str
    locator: str
    occurrence: int
    sha256: str
    size: int

    @classmethod
    def from_line(cls, line: bytes) -> "_Member":
        data = json.loads(line, object_pairs_hook=_unique_fields)
        if not isinstance(data, dict) or data.keys() != {"path", "locator", "occurrence", "sha256", "size"}:
            raise ValueError("Manifest member fields differ from schema")
        for key in ("path", "locator", "sha256"):
            if type(data[key]) is not str or not data[key].strip() or "\0" in data[key]:
                raise ValueError("Invalid manifest text")
        for key in ("occurrence", "size"):
            if type(data[key]) is not int or data[key] < 0:
                raise ValueError("Invalid manifest integer")
        if _SHA256.fullmatch(data["sha256"]) is None:
            raise ValueError("Invalid manifest digest")
        return cls(**data)


def _unique_fields(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate manifest field")
    return result


def _members(stream: BinaryIO) -> Iterator[Optional[_Member]]:
    """Yield one entry at a time, draining oversized records without retaining them."""
    while line := stream.readline(_MAX_LINE + 1):
        if len(line) > _MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = stream.readline(_MAX_LINE + 1)
            yield None
            continue
        try:
            yield _Member.from_line(line)
        except (ValueError, RecursionError):
            yield None


@dataclass
class _Summary:
    reports: Counter = field(default_factory=Counter)
    coverage: Dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    findings: Dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    report_findings: Counter = field(default_factory=Counter)

    def result(self) -> dict:
        return {"reports": self.reports, "coverage": self.coverage,
                "findings": self.findings, "reports_with_findings": self.report_findings}


@dataclass
class _Report:
    summary: _Summary
    categories: set = field(default_factory=set)
    statements: int = 0
    expected: int = 0

    def note(self, category: str, code: str) -> None:
        self.summary.findings[category][code] += 1
        self.categories.add(category)

    def finish(self) -> None:
        self.summary.report_findings.update(self.categories)
        if self.statements:
            self.summary.reports["with_extracted_statements"] += 1
            if self.statements == self.expected:
                self.summary.reports["all_statements_extracted"] += 1


def _read_member(root: Path, member: _Member) -> bytes:
    relative = Path(member.path)
    if relative.anchor or ".." in relative.parts:
        raise ValueError("Manifest path must be relative")
    path = (root / relative).resolve(strict=True)
    if root not in path.parents or not path.is_file():
        raise ValueError("Manifest path must resolve to a regular file inside root")
    with path.open("rb") as stream:
        return stream.read(_MAX_MEMBER + 1)


def _validate_statement(report: _Report, raw: bytes, result: GeneralStatement,
                        table: StatementWitness) -> None:
    summary = report.summary
    role = result.presentation.role_raw
    cells = summary.coverage["cells"]
    defects_before = sum(summary.findings["parser_defect"].values())
    statements = summary.coverage["statement_stages"]
    statements["parsed"] += 1
    summary.coverage["parsed_roles"][role] += 1
    unresolved = False
    presentation = result.presentation
    for name, value in (("currency", presentation.currency), ("scale", presentation.monetary_scale),
                        ("scope", presentation.scope if presentation.scope is not Scope.UNKNOWN else None)):
        if value is None:
            report.note("unresolved_metadata", "statement_" + name)
            unresolved = True
        else:
            summary.coverage["presentation"][name + "_resolved"] += 1
    issues = set(result.issues)
    issues.update(row.issue for row in result.rows if row.issue is not None)
    for issue in issues:
        category = "unresolved_metadata" if issue is LayoutIssue.UNRESOLVED_PERIOD else "unsupported_layout"
        report.note(category, "statement_" + issue.value.lower())
    if not issues:
        statements["layout_supported"] += 1
    for context in presentation.contexts:
        if context.period_kind is PeriodKind.INSTANT and context.end is not None:
            summary.coverage["contexts"]["instant_resolved"] += 1
        elif context.period_kind is PeriodKind.DURATION and context.start is not None and context.end is not None:
            label = "three_month_resolved" if context.duration_label else "duration_resolved"
            summary.coverage["contexts"][label] += 1
        elif context.qualifier is not None and context.parent_period_evidence_id is not None:
            summary.coverage["contexts"]["qualifier_resolved"] += 1
    typed_cells = sum(len(row.values) for row in result.rows if row.issue is None and not row.uses_presentation_units)
    if typed_cells:
        cells["denomination_unresolved"] += typed_cells
        report.note("unresolved_metadata", "typed_denomination")

    amount_issues = False
    for category, code in verify_cells(raw, result, table):
        if category == "cells":
            cells[code] += 1
        else:
            report.note(category, code)
            amount_issues = True
    witnesses_agree = sum(summary.findings["parser_defect"].values()) == defects_before
    if witnesses_agree:
        statements["source_evidence_agrees"] += 1
    if not issues and not amount_issues:
        statements["extraction_verified"] += 1
        summary.coverage["verified_roles"][role] += 1
        report.statements += 1
        if not unresolved and not typed_cells:
            statements["fully_resolved"] += 1
    for outcome, code in reconcile(result, witnesses_agree):
        summary.coverage["reconciliation"][outcome] += 1
        if outcome != "exact":
            report.note("source_discrepancy" if outcome == "source_discrepancy"
                        else "reconciliation_unavailable", code)
        else:
            summary.coverage["reconciliation_exact"][code] += 1


def _validate_member(report: _Report, root: Path, member: _Member,
                     catalog: SQLiteCatalog, namespace: str) -> None:
    summary = report.summary
    if member.size > _MAX_MEMBER:
        report.note("unsupported_layout", "member_size_limit")
        return
    try:
        raw = _read_member(root, member)
    except (OSError, ValueError):
        report.note("source_identity_failure", "member_unreadable_or_outside_root")
        return
    if len(raw) != member.size or hashlib.sha256(raw).hexdigest() != member.sha256:
        report.note("source_identity_failure", "member_digest_or_size_mismatch")
        return
    source = ingest_bytes(raw, source=SourceDescriptor(
        namespace, "archive-member", member.locator,
        member.locator.replace("\\", "/").rsplit("/", 1)[-1] or member.locator, member.occurrence))
    summary.reports["identity_verified"] += 1
    catalog.store_source(source)
    if catalog.get_source(source.capture.capture_id) != source:
        report.note("catalog_failure", "source_roundtrip")
        return
    summary.reports["catalog_source_verified"] += 1

    stage = "enumeration"
    try:
        enumeration = enumerate_source(source)
        if _recoverable_roles(enumeration.interpretation):
            enumeration = enumerate_source(source, config=_CELL_ARCHIVE_CONFIG)
        if _recoverable_roles(enumeration.interpretation):
            review = enumerate_source(source, config=_REMEDIATION_CONFIG)
            if review.interpretation.status is Status.COMPLETE:
                enumeration = review
        tables = None
        current = enumeration.interpretation
        if (current.status is Status.COMPLETE and current.config != _REMEDIATION_CONFIG
                and b"Pre-Previous" in raw):
            stage = "enumeration_evidence"
            tables = statement_rows(raw, current)
            if has_third_balance_header(raw, tables):
                review = enumerate_source(source, config=_REMEDIATION_CONFIG, established=current)
                if review.interpretation.evidence != current.evidence:
                    raise ValueError("Archive profile changed the accepted physical evidence")
                enumeration = review
        stage = "enumeration"
        catalog.store_enumeration(uuid4(), enumeration)
        interpretation = enumeration.interpretation
        summary.coverage["enumeration_status"][interpretation.status.value] += 1
        if interpretation.status is not Status.COMPLETE:
            for diagnostic in interpretation.diagnostics:
                category = "ambiguous_source" if interpretation.status is Status.AMBIGUOUS else "unsupported_layout"
                detail = diagnostic.detail_code or diagnostic.code.value
                report.note(category, "enumeration_" + detail.lower())
            return
        stage = "enumeration_evidence"
        if tables is None:
            tables = statement_rows(raw, interpretation)
        family = interpretation.family
        summary.reports["enumerated"] += len(interpretation.boundaries)
        summary.coverage["sector"][family.value] += 1
        roles = tuple(evidence.literal for evidence in interpretation.evidence
                      if evidence.kind is EvidenceKind.STATEMENT_ROLE)
        report.expected = len(roles)
        summary.coverage["expected_roles"].update(roles)
        summary.coverage["statement_stages"]["enumerated"] += len(roles)
        stage = "metadata"
        metadata = extract_metadata(source, interpretation)
        catalog.store_metadata(uuid4(), metadata, config=MetadataConfig())
        snapshot = metadata.interpretation
        if snapshot is None:
            report.note("unresolved_metadata", "extraction_" + metadata.status.value.lower())
            return
        summary.reports["metadata_extracted"] += 1
        if tuple(item.role_raw for item in snapshot.statements) != roles:
            report.note("parser_defect", "metadata_statement_coverage")
            return
        stage = "statement_input_replay"
        verified_source = _VerifiedStatementSource(source, interpretation, snapshot)
    except CatalogError:
        report.note("catalog_failure", stage + "_admission")
        return
    except (OSError, ValueError, TypeError, KeyError, IndexError, StopIteration, RuntimeError):
        report.note("parser_defect", stage + "_exception_or_evidence")
        return

    year = snapshot.report_metadata.nominal_fiscal_year
    quarter = snapshot.report_metadata.nominal_fiscal_quarter
    if year is None or quarter is None:
        report.note("unresolved_metadata", "nominal_reporting_period")
    else:
        summary.coverage["nominal_period"][f"{year}-Q{quarter}"] += 1
        summary.coverage["sector_period"][f"{family.value}.{year}-Q{quarter}"] += 1
    for issue in snapshot.issues:
        if issue.code.value in ("FILENAME_BODY_MISMATCH", "NOMINAL_CALENDAR_BUCKET_DIFFERENCE"):
            report.note("unresolved_metadata", issue.code.value.lower())
    summary.coverage["reconciliation"]["unavailable"] += 1
    report.note("reconciliation_unavailable", "cross_statement.measurement_basis_unestablished")
    for role in roles:
        try:
            if role in _ARCHIVE_EQUITY_ROLES:
                result = parse_equity_statement(source, interpretation, snapshot, verified_source=verified_source)
            elif role in _LAYOUTS:
                result = parse_statement(source, interpretation, snapshot, _LAYOUTS[role],
                                         verified_source=verified_source)
            else:
                report.note("unsupported_layout", role + "_statement_parser_unavailable")
                continue
            if result.presentation.role_raw != role or result.metadata != snapshot or result.capture != source.capture:
                report.note("parser_defect", role + "_statement_identity")
                continue
            _validate_statement(report, raw, result, tables[role])
        except (OSError, ValueError, TypeError, KeyError, IndexError, StopIteration, RuntimeError):
            report.note("parser_defect", role + "_exception")


def _run(stream: BinaryIO, root: Path, catalog: SQLiteCatalog, limit: int, namespace: str) -> _Summary:
    summary = _Summary()
    for member in islice(_members(stream), limit):
        summary.reports["attempted"] += 1
        report = _Report(summary)
        if member is None:
            report.note("source_identity_failure", "invalid_manifest_entry")
        else:
            try:
                _validate_member(report, root, member, catalog, namespace)
            except CatalogError:
                report.note("catalog_failure", "source_admission")
        report.finish()
    return summary


def main() -> int:
    """Print privacy-safe JSON. Exit 1 for hard findings and 2 for invocation errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Root of exact extracted members")
    parser.add_argument("--manifest", required=True, type=Path, help="Private JSON Lines identity manifest")
    parser.add_argument("--namespace", default="archive-validation", help="Source archive namespace")
    parser.add_argument("--limit", type=int, default=100, help="Maximum manifest records to attempt (default 100)")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    if not args.namespace.strip() or "\0" in args.namespace:
        parser.error("--namespace must be nonempty")
    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            parser.error("Member root must be a directory")
        with args.manifest.open("rb") as stream, TemporaryDirectory(prefix="kapfinance-validation-") as scratch:
            summary = _run(stream, root, SQLiteCatalog(Path(scratch) / "validation.sqlite"),
                           args.limit, args.namespace)
    except (OSError, ValueError, OverflowError, sqlite3.Error, CatalogError):
        parser.error("Unable to read validation inputs or initialize the local scratch catalog")
    print(json.dumps(summary.result(), sort_keys=True, indent=2))
    hard = {"parser_defect", "source_discrepancy", "source_identity_failure", "catalog_failure"}
    return int(not summary.reports["attempted"] or bool(hard.intersection(summary.report_findings)))


if __name__ == "__main__":
    raise SystemExit(main())
