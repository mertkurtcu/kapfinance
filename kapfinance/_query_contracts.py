"""Shared coverage and public query failures, independent of providers and pandas."""

from dataclasses import dataclass
from typing import Sequence, Tuple


class CompanyError(RuntimeError):
    """A Company query could not produce a reliable result."""


class DataUnavailableError(CompanyError):
    """No admitted data satisfies the query, or the catalog is unavailable."""


@dataclass(frozen=True)
class PeriodCoverage:
    """Quarter coverage for the query within the selected source."""

    requested: Tuple[str, ...]
    available: Tuple[str, ...]
    missing: Tuple[str, ...]
    unsupported: Tuple[str, ...]


class CoverageError(DataUnavailableError):
    """At least one requested period cannot be returned reliably."""

    def __init__(self, coverage: PeriodCoverage, *, guidance: str = "") -> None:
        self.coverage = coverage
        summary = "; ".join(
            f"{field}={', '.join(getattr(coverage, field)) or 'none'}"
            for field in ("requested", "available", "missing", "unsupported")
        )
        super().__init__(f"Incomplete period coverage ({summary}). {guidance}".rstrip())


def _coverage(requested: Sequence[str], available: Sequence[str], *,
              unsupported: Sequence[str] = ()) -> PeriodCoverage:
    covered = set(available)
    return PeriodCoverage(tuple(requested), tuple(sorted(covered)),
                          tuple(period for period in requested if period not in covered),
                          tuple(unsupported))


class AmbiguousDataError(CompanyError):
    """The query has competing filing, scope or observation candidates."""


class UnsupportedStatementError(CompanyError):
    """The selected statement cannot be reliably bound to its source contexts."""
