"""Read admitted filings for Company without changing the backing catalogs."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Iterator, Tuple
from uuid import UUID

from ._catalog import CatalogIntegrityError, SQLiteSourceCatalog, _load_source
from ._catalog_interpretations import _decode, _key, _read_enumeration, _read_metadata_run, _read_uuid
from .enumeration import EnumerationInterpretation
from .metadata import MetadataInterpretation
from .source import IngestedSource


@dataclass(frozen=True)
class CatalogFiling:
    """A catalog location, admitted snapshot, and one execution witnessing it."""

    catalog: SQLiteSourceCatalog
    execution_id: UUID
    metadata: MetadataInterpretation

    def load(self) -> Tuple[IngestedSource, EnumerationInterpretation]:
        """Retrieve the bound source and enumeration for parser replay."""
        with self.catalog._transaction() as connection:
            stored = _read_metadata_run(connection, self.execution_id)
            if stored is None or stored[0].interpretation != self.metadata:
                raise CatalogIntegrityError("Filing metadata execution has changed")
            run, _ = stored
            source = _load_source(connection, run.capture.capture_id)
            if source is None:
                raise CatalogIntegrityError("Filing source capture is missing")
            enumeration = _read_enumeration(connection, _key(run.enumeration_key))
            return source, enumeration


def catalog_filings(path: Path, ticker: str) -> Iterator[CatalogFiling]:
    """Find admitted snapshots by exact filename report group, ignoring case."""
    catalog = SQLiteSourceCatalog(path, read_only=True)
    with catalog._transaction() as connection:
        rows = connection.execute("""
            SELECT i.snapshot_key, i.report_id, i.payload,
                   (SELECT min(r.execution_id) FROM metadata_runs AS r
                    WHERE r.snapshot_key = i.snapshot_key)
            FROM metadata_interpretations AS i
        """)
        for key, report_id, payload, execution in rows:
            try:
                group = json.loads(payload)["data"]["report_metadata"]["data"]["filename_report_group"]
                if group is not None and not isinstance(group, str):
                    raise ValueError("Expected a report group string")
            except (ValueError, KeyError, TypeError) as exc:
                raise CatalogIntegrityError("Invalid filing index metadata") from exc
            if group is None or group.casefold() != ticker.casefold():
                continue
            metadata = _decode(MetadataInterpretation, payload)
            if _key(metadata.snapshot_key) != key or metadata.report_metadata.report_ref.report_id != report_id:
                raise CatalogIntegrityError("Filing snapshot binding mismatch")
            yield CatalogFiling(catalog, _read_uuid(execution), metadata)
