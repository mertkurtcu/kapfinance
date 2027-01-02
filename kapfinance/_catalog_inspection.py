"""Collection statistics for a single SQLite read transaction."""

from dataclasses import dataclass
import sqlite3
from typing import Tuple

from ._company_catalog import catalog_dimensions


@dataclass(frozen=True)
class CatalogSummary:
    """Physical documents, logical reports, executions and separate rejection evidence."""

    schema_version: int
    documents: int
    source_bytes: int
    captures: int
    reports: int
    ambiguous_reports: int
    tickers: Tuple[str, ...]
    periods: Tuple[str, ...]
    enumeration_interpretations: int
    enumeration_runs: int
    metadata_interpretations: int
    metadata_runs: int
    external_documents: int
    source_conflicts: int
    interpretation_conflicts: int
    external_conflicts: int

    @property
    def conflicts(self) -> int:
        """Number of evidence rows. One rejection can leave more than one row."""
        return self.source_conflicts + self.interpretation_conflicts + self.external_conflicts


def summarize(connection: sqlite3.Connection) -> CatalogSummary:
    """Aggregate metadata without loading raw documents or reconstructing statement cells."""
    tickers, periods = catalog_dimensions(connection)
    documents, size = connection.execute("""
        SELECT count(*), coalesce(sum(length(raw_bytes)), 0) FROM source_documents
    """).fetchone()
    reports, ambiguous = connection.execute("""
        SELECT count(*), count(CASE WHEN versions > 1 THEN 1 END)
        FROM (SELECT count(*) AS versions FROM metadata_interpretations GROUP BY report_id)
    """).fetchone()

    def count(table: str) -> int:
        return connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    return CatalogSummary(
        schema_version=connection.execute("PRAGMA user_version").fetchone()[0],
        documents=documents, source_bytes=size, captures=count("source_captures"),
        reports=reports, ambiguous_reports=ambiguous, tickers=tickers, periods=periods,
        enumeration_interpretations=count("enumeration_interpretations"),
        enumeration_runs=count("enumeration_runs"),
        metadata_interpretations=count("metadata_interpretations"), metadata_runs=count("metadata_runs"),
        external_documents=count("external_documents"), source_conflicts=count("source_conflicts"),
        interpretation_conflicts=count("interpretation_conflicts"), external_conflicts=count("external_conflicts"),
    )
