"""Shared, source-independent selection for report listings and statement queries."""

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
import re
from typing import Iterable, List, Optional, Sequence, Tuple, Union

from ._company_catalog import CatalogFiling
from ._local_archive import LocalFiling
from ._statement_layouts import _COMPANY_ROLES, _COMPREHENSIVE_INCOME, _OCI_ROLES
from .metadata import ContextKind, PeriodRelation, StatementPresentation
from .models import Scope


Filing = Union[CatalogFiling, LocalFiling]
DateArg = Optional[Union[date, str]]


class SelectionConflict(ValueError):
    """The requested selection would require guessing between competing records."""


def _date(value: DateArg, name: str) -> Optional[date]:
    if value is None or type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return date.fromisoformat(value)
    raise ValueError(f"{name} must be a date or YYYY-MM-DD")


def validate_period(period: Optional[str]) -> None:
    """Accept only nominal filing quarters."""
    if period is not None and (not isinstance(period, str)
                               or re.fullmatch(r"[0-9]{4}-Q[1-4]", period) is None
                               or period.startswith("0000")):
        raise ValueError("period must be YYYY-Q1 through YYYY-Q4")


def nominal_period(record: Filing) -> Optional[str]:
    """Keep a missing source year or quarter unresolved."""
    report = record.metadata.report_metadata
    year, quarter = report.nominal_fiscal_year, report.nominal_fiscal_quarter
    return None if year is None or quarter is None else f"{year:04d}-Q{quarter}"


def quarter(day: date) -> str:
    """Return the calendar quarter containing a date."""
    return f"{day.year:04d}-Q{(day.month + 2) // 3}"


def requested_quarters(start: Optional[date], end: Optional[date]) -> Tuple[str, ...]:
    """Return calendar quarter ends inside an explicitly bounded date range."""
    if start is None or end is None:
        return ()
    return tuple(quarter(day) for year in range(start.year, end.year + 1)
                 for month, last in ((3, 31), (6, 30), (9, 30), (12, 31))
                 if start <= (day := date(year, month, last)) <= end)


@dataclass(frozen=True)
class FilingQuery:
    """Validated filters. A missing version policy lists all visible filings."""

    start: Optional[date]
    end: Optional[date]
    period: Optional[str]
    scope: Optional[Scope]
    filing: Optional[str]
    report_id: Optional[str]
    as_of: Optional[date]
    comparative: bool
    listing: bool
    periods_only: bool = False

    @classmethod
    def create(cls, *, start: DateArg, end: DateArg, period: Optional[str], scope: Optional[Scope],
               filing: Optional[str], report_id: Optional[str], as_of: DateArg,
               comparative: bool = False, listing: bool = False, periods_only: bool = False) -> "FilingQuery":
        """Reject invalid filters before accessing a directory, database or public KAP."""
        first, last, cutoff = _date(start, "start"), _date(end, "end"), _date(as_of, "as_of")
        if first is not None and last is not None and first > last:
            raise ValueError("start must be on or before end")
        validate_period(period)
        if filing not in ("latest", "first", "all") and not (listing and filing is None):
            raise ValueError("filing must be 'latest', 'first', or 'all'")
        if report_id is not None and (not isinstance(report_id, str) or not report_id.strip()):
            raise ValueError("report_id must be a nonempty string")
        if type(comparative) is not bool:
            raise ValueError("comparative must be a boolean")
        return cls(first, last, period, scope, filing, report_id, cutoff, comparative, listing, periods_only)

    @property
    def requested(self) -> Tuple[str, ...]:
        if self.report_id is not None:
            return ()
        if self.period is not None:
            return (self.period,)
        if self.listing and self.start and self.end:
            return tuple(f"{year:04d}-Q{number}" for year in range(self.start.year, self.end.year + 1)
                         for number in range(1, 5)
                         if quarter(self.start) <= f"{year:04d}-Q{number}" <= quarter(self.end))
        return requested_quarters(self.start, self.end)

    def matches_dates(self, record: Filing, statement: Optional[StatementPresentation]) -> bool:
        """Listings use nominal quarters. Statements use actual observation end dates."""
        if self.start is None and self.end is None:
            return True
        if statement is None:
            period = nominal_period(record)
            return (period is not None and (self.start is None or quarter(self.start) <= period)
                    and (self.end is None or period <= quarter(self.end)))
        periods = [c for c in statement.contexts if c.kind is not ContextKind.QUALIFIER]
        return not periods or any(
            c.end is None or (
                (self.comparative or c.relation is PeriodRelation.CURRENT)
                and (self.start is None or self.start <= c.end)
                and (self.end is None or c.end <= self.end)
            ) for c in periods
        )


@dataclass(frozen=True)
class Candidate:
    """One eligible interpretation, retaining evidence of competing interpretations."""

    record: Filing
    competing: bool


def candidates(records: Iterable[Filing], query: FilingQuery) -> List[Candidate]:
    """Collapse repeated captures, then apply the cutoff before choosing any version."""
    versions = defaultdict(dict)
    for record in records:
        metadata = record.metadata
        identity = metadata.report_metadata.report_ref.report_id
        if query.report_id is None or identity == query.report_id:
            versions[identity].setdefault(metadata.interpretation_fingerprint, record)
    result = []
    for snapshots in versions.values():
        for record in snapshots.values():
            if query.period is not None and nominal_period(record) != query.period:
                continue
            published = record.metadata.publication_date
            if query.as_of is not None and (published is None or published > query.as_of):
                continue
            result.append(Candidate(record, len(snapshots) > 1))
    return sorted(result, key=lambda item: (
        item.record.metadata.report_metadata.nominal_fiscal_year or 0,
        item.record.metadata.report_metadata.nominal_fiscal_quarter or 0,
        item.record.metadata.publication_date or date.min,
        item.record.metadata.report_metadata.report_ref.report_id,
    ))


Selection = Tuple[Filing, Optional[StatementPresentation]]


def newest_quarter(pool: Sequence[Candidate], scope: Optional[Scope]) -> List[Candidate]:
    """Choose the newest eligible nominal quarter before comparing filing dates."""
    latest = ""
    selected = []
    for candidate in pool:
        if scope is not None and candidate.record.metadata.report_metadata.scope is not scope:
            continue
        period = nominal_period(candidate.record)
        if period is None:
            raise SelectionConflict("Cannot order an unresolved nominal quarter. Select a period or report_id.")
        if period > latest:
            latest = period
            selected.clear()
        if period == latest:
            selected.append(candidate)
    return selected


def _presentation(record: Filing, kind: str) -> StatementPresentation:
    """Prefer a separate OCI role, otherwise look for a section in the primary income role."""
    statements = record.metadata.statements
    if kind == _COMPREHENSIVE_INCOME:
        # Retain even a filing without OCI through version selection. Absence of
        # a section in a revision must never promote a superseded filing.
        roles = (_OCI_ROLES if any(s.role_raw in _OCI_ROLES for s in statements)
                 else _COMPANY_ROLES["income statement"])
    else:
        roles = _COMPANY_ROLES[kind]
    matches = [s for s in statements if s.role_raw in roles]
    if len(matches) != 1:
        identity = record.metadata.report_metadata.report_ref.report_id
        raise ValueError(f"Expected one supported {kind} role in {identity}")
    return matches[0]


def _three_month_interval(start: date, end: date) -> bool:
    """Check the inclusive source dates, including off-calendar fiscal quarters."""
    months = (end.year - start.year) * 12 + end.month - start.month
    if start.day == 1:
        return months == 2 and end.day == monthrange(end.year, end.month)[1]
    return months == 3 and end.day + 1 == start.day


def income_periods(statement: StatementPresentation, duration: str, comparative: bool) -> Tuple[str, ...]:
    """Select physical period evidence IDs without deriving intervals from a fiscal quarter."""
    label = "3 Months" if duration == "three_month" else None
    columns = {}
    for context in statement.contexts:
        if context.kind is not ContextKind.PERIOD:
            continue
        if not comparative and context.relation is not PeriodRelation.CURRENT:
            continue
        if context.start is None or context.end is None:
            raise ValueError(f"Unresolved income interval in {statement.role_raw}.")
        key = (context.relation, context.duration_label)
        if key in columns:
            raise SelectionConflict(f"Competing income periods in {statement.role_raw} for {duration}.")
        columns[key] = context

    selected = []
    for (relation, heading), context in columns.items():
        if heading != label:
            continue
        if heading == "3 Months":
            cumulative = columns.get((relation, None))
            if not _three_month_interval(context.start, context.end) or (
                cumulative is not None and (cumulative.end != context.end or cumulative.start > context.start)
            ):
                raise SelectionConflict(f"Contradictory three-month interval in {statement.role_raw}.")
        selected.append(context.evidence_id)
    return tuple(selected)


def select_filings(pool: Sequence[Candidate], query: FilingQuery, kind: Optional[str]) -> List[Selection]:
    """Select by report or statement scope, preserving the original candidate order."""
    groups = defaultdict(list)
    selected = []
    for candidate in pool:
        record = candidate.record
        report = record.metadata.report_metadata
        statement = _presentation(record, kind) if kind is not None else None
        scope = report.scope if statement is None else statement.scope
        if query.scope is not None and scope is not query.scope:
            continue
        if candidate.competing:
            raise SelectionConflict(f"Competing catalog interpretations for {report.report_ref.report_id}.")
        item = (record, statement)
        if query.filing in (None, "all"):
            selected.append(item)
        else:
            groups[scope, nominal_period(record)].append(item)

    choose = max if query.filing == "latest" else min
    for (scope, period), group in groups.items():
        # Skip irrelevant groups as a whole. A date filter must never promote an older filing.
        if not any(query.matches_dates(*item) for item in group):
            continue
        if period is None and (len(group) > 1 or any(other is scope and key is not None for other, key in groups)):
            raise SelectionConflict("Unresolved nominal filing period. Select filing='all' or a report_id.")
        if len(group) == 1:
            selected.extend(group)
            continue
        days = [record.metadata.publication_date for record, _ in group]
        if None in days:
            raise SelectionConflict(f"Missing publication date in filing period {period}. "
                                    "Select filing='all' or a report_id.")
        chosen = choose(days)
        if days.count(chosen) != 1:
            raise SelectionConflict(f"Multiple filings share publication date {chosen} in period {period}. "
                                    "Select filing='all' or a report_id.")
        selected.append(group[days.index(chosen)])
    return [item for item in selected if query.matches_dates(*item)]
