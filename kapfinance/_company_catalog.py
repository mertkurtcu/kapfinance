"""Read admitted filings for Company without changing the backing catalogs."""

from dataclasses import dataclass, field, replace
import json
from pathlib import Path
import re
import sqlite3
from typing import Iterator, Optional, Tuple
from uuid import UUID

from ._catalog import CatalogError, CatalogIntegrityError, SQLiteSourceCatalog
from ._catalog_interpretations import _MetadataBinding, _decode, _key, _read_metadata_binding, _read_uuid
from ._catalog_schema import _GROUP, _QUARTER, _YEAR, supports_json
from ._local_archive import archive_name
from .enumeration import EnumerationInterpretation, ParserProfile, enumerate_source
from .metadata import MetadataInterpretation, assert_metadata_compatible, extract_metadata
from .source import IngestedSource


@dataclass(frozen=True)
class CatalogFiling:
    """A catalog location, admitted snapshot, and one execution witnessing it."""

    catalog: SQLiteSourceCatalog
    execution_id: UUID
    metadata: MetadataInterpretation
    # Automatic discovery already checked the execution. Explicit catalogs
    # defer loading bytes until a filing has passed version and scope filters.
    binding: Optional[_MetadataBinding] = field(default=None, repr=False, compare=False)

    def load(self) -> Tuple[IngestedSource, EnumerationInterpretation]:
        """Retrieve the bound source and enumeration for parser replay."""
        binding = self.binding
        if binding is None:
            with self.catalog._transaction() as connection:
                binding = _read_metadata_binding(connection, self.execution_id)
        if (binding is None or binding.execution_id != self.execution_id
                or binding.run.interpretation != self.metadata):
            raise CatalogIntegrityError("Filing metadata execution has changed")
        return binding.source, binding.enumeration

    def statement_inputs(
        self, *, allow_profile_replay: bool,
    ) -> Tuple[IngestedSource, EnumerationInterpretation, MetadataInterpretation]:
        """Load verified catalog bindings and prepare compatible inputs for statement replay."""
        source, established = self.load()
        if established.parser_profile == ParserProfile.current():
            return source, established, self.metadata
        if not allow_profile_replay:
            raise CatalogError("The recorded parser profile is unavailable in this runtime")

        enumeration = enumerate_source(source, config=established.config,
                                       established=established).interpretation
        run = extract_metadata(source, enumeration, config=self.metadata.config,
                               established_metadata=self.metadata)
        candidate = run.interpretation
        if candidate is None:
            raise CatalogError("The current parser profile did not extract filing metadata")

        # Compare with the original metadata after aligning only its profile-derived bindings.
        report = replace(self.metadata.report_metadata, config_hash=candidate.report_metadata.config_hash)
        statements = tuple(replace(statement, report_snapshot_key=report.snapshot_key,
                                   report_snapshot_fingerprint=report.interpretation_fingerprint)
                           for statement in self.metadata.statements)
        expected = replace(self.metadata, enumeration_key=candidate.enumeration_key,
                           enumeration_fingerprint=candidate.enumeration_fingerprint,
                           report_metadata=report, statements=statements)
        assert_metadata_compatible(expected, candidate)
        return source, enumeration, candidate


def _filing_query(
    connection: sqlite3.Connection, ticker: Optional[str], period: Optional[str], report_id: Optional[str],
) -> Tuple[str, tuple, bool]:
    """Build a parameterized lookup, retaining every interpretation of each matching report."""
    indexed_runs = any(row[1] == "metadata_runs_by_snapshot"
                       for row in connection.execute("PRAGMA index_list(metadata_runs)"))
    if indexed_runs:
        execution = "(SELECT min(r.execution_id) FROM metadata_runs r WHERE r.snapshot_key = i.snapshot_key)"
        join = ""
    else:
        # Older read-only catalogs have no snapshot index. Group once instead
        # of running a full execution scan for every candidate.
        execution = "w.execution_id"
        join = """LEFT JOIN (
            SELECT snapshot_key, min(execution_id) AS execution_id
            FROM metadata_runs GROUP BY snapshot_key
        ) w ON w.snapshot_key = i.snapshot_key"""

    sql = f"""SELECT i.snapshot_key, i.report_id, i.enumeration_key, i.payload, {execution}
              FROM metadata_interpretations i {join}"""
    if report_id is not None:
        return sql + " WHERE i.report_id = ?", (report_id,), False
    if ticker is None:
        raise ValueError("A catalog lookup requires a ticker or report_id")
    if not supports_json(connection):
        return sql, (), False
    # Filename report groups are ASCII by construction. NOCASE uses the
    # same comparison as casefold for the supported filename alphabet.
    group = ticker.casefold()
    # Older metadata records mixed-case extensions as original-name evidence
    # without a group token. Only consult that evidence for ungrouped entries.
    connection.create_function("archive_group", 1, _filename_group)
    fallback = f"({_GROUP} IS NULL AND archive_group(i.payload) = ? COLLATE NOCASE)"
    if period is None:
        return sql + f" WHERE {_GROUP} = ? OR {fallback}", (group, group), True
    year, quarter = period.split("-Q")
    # A filter on the outer snapshot alone could hide a second, conflicting
    # interpretation of the same bytes. Select physical IDs first.
    return sql + f""" WHERE ({_GROUP} = ? AND i.report_id IN (
        SELECT report_id FROM metadata_interpretations
        WHERE {_GROUP} = ? AND {_YEAR} = ? AND {_QUARTER} = ?
    )) OR {fallback}""", (group, group, int(year), int(quarter), group), True


def _archive_group(name: str) -> Optional[str]:
    """Apply the same archive filename grammar as Report.from_file."""
    match = archive_name(name)
    return match[1] if match else None


def filing_group(metadata: MetadataInterpretation) -> Optional[str]:
    """Use only the admitted group or the observed original filename."""
    if metadata.report_metadata.filename_report_group is not None:
        return metadata.report_metadata.filename_report_group
    for observation in reversed(metadata.observations):
        if observation.evidence.field == "original_name":
            return _archive_group(observation.evidence.original_literal)
    return None


def _filename_group(payload: str) -> Optional[str]:
    """Read the group and optional filename evidence without decoding statement metadata."""
    return _index_fields(payload)[0]


def _index_fields(payload: str) -> Tuple[Optional[str], Optional[int], Optional[int]]:
    """Extract the same discovery fields on SQLite builds without JSON functions."""
    try:
        data = json.loads(payload)["data"]
        report = data["report_metadata"]["data"]
        group = report["filename_report_group"]
        if group is None:
            for observation in reversed(data["observations"]):
                evidence = observation["data"]["evidence"]["data"]
                if evidence["field"] == "original_name":
                    group = _archive_group(evidence["original_literal"])
                    break
        if group is not None and not isinstance(group, str):
            raise ValueError("Expected a report group string")
        return group, report["nominal_fiscal_year"], report["nominal_fiscal_quarter"]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise CatalogIntegrityError("Invalid filing index metadata") from exc


def catalog_tickers(path: Path) -> Tuple[str, ...]:
    """List archive groups from the metadata index without loading document bytes."""
    catalog = SQLiteSourceCatalog(path, read_only=True)
    with catalog._transaction() as connection:
        return catalog_dimensions(connection)[0]


def catalog_dimensions(connection: sqlite3.Connection) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Collect only distinct archive groups and resolved nominal quarters in memory."""
    if supports_json(connection):
        connection.create_function("archive_group", 1, _filename_group)
        fields = connection.execute(f"""
            SELECT DISTINCT coalesce({_GROUP}, archive_group(payload)) COLLATE NOCASE, {_YEAR}, {_QUARTER}
            FROM metadata_interpretations
        """)
    else:
        rows = connection.execute("SELECT payload FROM metadata_interpretations")
        fields = (_index_fields(row[0]) for row in rows)
    tickers, periods = set(), set()
    for group, year, quarter in fields:
        if group is not None:
            if not isinstance(group, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", group):
                raise CatalogIntegrityError("Invalid archive report group")
            tickers.add(group.upper())
        if year is not None and quarter is not None:
            if type(year) is not int or type(quarter) is not int or not 1 <= quarter <= 4:
                raise CatalogIntegrityError("Invalid nominal reporting period")
            periods.add(f"{year:04d}-Q{quarter}")
    return tuple(sorted(tickers)), tuple(sorted(periods))


def catalog_filings(
    path: Path, ticker: Optional[str], *, period: Optional[str] = None, report_id: Optional[str] = None,
) -> Iterator[CatalogFiling]:
    """Find matching snapshots without modifying an existing catalog."""
    catalog = SQLiteSourceCatalog(path, read_only=True)
    with catalog._transaction() as connection:
        sql, params, filtered = _filing_query(connection, ticker, period, report_id)
        for key, identity, enum_key, payload, execution in connection.execute(sql, params):
            if ticker is not None and not filtered:
                group = _filename_group(payload)
                if group is None or group.casefold() != ticker.casefold():
                    continue
            metadata = _decode(MetadataInterpretation, payload)
            report = metadata.report_metadata
            if (_key(metadata.snapshot_key) != key or report.report_ref.report_id != identity
                    or _key(metadata.enumeration_key) != enum_key):
                raise CatalogIntegrityError("Filing snapshot binding mismatch")
            if ticker is not None and (filing_group(metadata) or "").casefold() != ticker.casefold():
                raise CatalogIntegrityError("Filing snapshot binding mismatch")
            yield CatalogFiling(catalog, _read_uuid(execution), metadata)
