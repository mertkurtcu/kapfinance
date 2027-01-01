"""Read admitted filings for Company without changing the backing catalogs."""

from dataclasses import dataclass, field, replace
import json
from pathlib import Path
import sqlite3
from typing import Iterator, Optional, Tuple
from uuid import UUID

from ._catalog import CatalogError, CatalogIntegrityError, SQLiteSourceCatalog
from ._catalog_interpretations import _MetadataBinding, _decode, _key, _read_metadata_binding, _read_uuid
from ._catalog_schema import _GROUP, _QUARTER, _YEAR, supports_json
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
    connection: sqlite3.Connection, ticker: str, period: Optional[str], report_id: Optional[str],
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
    if not supports_json(connection):
        return sql, (), False
    # Filename report groups are ASCII by construction. NOCASE uses the
    # same comparison as casefold for the supported filename alphabet.
    group = ticker.casefold()
    if period is None:
        return sql + f" WHERE {_GROUP} = ?", (group,), True
    year, quarter = period.split("-Q")
    # A filter on the outer snapshot alone could hide a second, conflicting
    # interpretation of the same bytes. Select physical IDs first.
    return sql + f""" WHERE {_GROUP} = ? AND i.report_id IN (
        SELECT report_id FROM metadata_interpretations
        WHERE {_GROUP} = ? AND {_YEAR} = ? AND {_QUARTER} = ?
    )""", (group, group, int(year), int(quarter)), True


def _filename_group(payload: str) -> Optional[str]:
    """Read only the group when SQLite cannot filter the payload directly."""
    try:
        group = json.loads(payload)["data"]["report_metadata"]["data"]["filename_report_group"]
        if group is not None and not isinstance(group, str):
            raise ValueError("Expected a report group string")
        return group
    except (ValueError, KeyError, TypeError) as exc:
        raise CatalogIntegrityError("Invalid filing index metadata") from exc


def catalog_filings(
    path: Path, ticker: str, *, period: Optional[str] = None, report_id: Optional[str] = None,
) -> Iterator[CatalogFiling]:
    """Find matching snapshots without modifying an existing catalog."""
    catalog = SQLiteSourceCatalog(path, read_only=True)
    with catalog._transaction() as connection:
        sql, params, filtered = _filing_query(connection, ticker, period, report_id)
        for key, identity, enum_key, payload, execution in connection.execute(sql, params):
            if not filtered:
                group = _filename_group(payload)
                if group is None or group.casefold() != ticker.casefold():
                    continue
            metadata = _decode(MetadataInterpretation, payload)
            report = metadata.report_metadata
            if (_key(metadata.snapshot_key) != key or report.report_ref.report_id != identity
                    or _key(metadata.enumeration_key) != enum_key or report.filename_report_group is None
                    or report.filename_report_group.casefold() != ticker.casefold()):
                raise CatalogIntegrityError("Filing snapshot binding mismatch")
            yield CatalogFiling(catalog, _read_uuid(execution), metadata)
