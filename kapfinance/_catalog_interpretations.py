"""Transactional admission and retrieval of source-backed catalog records."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from time import monotonic
from typing import Iterable, Iterator, Optional, Tuple, Type, TypeVar, Union
from uuid import UUID

from ._catalog import (CatalogError, CatalogIntegrityError, CatalogSchemaError, DocumentCollisionError,
                       SQLiteSourceCatalog, _APPLICATION_ID, _SCHEMA_VERSION, _load_source,
                       _read_source_conflict, _store_source)
from ._catalog_provenance import _check_spans, sha, validate_portable, wire
from ._catalog_schema import missing_guard
from .capture import CaptureCollisionError, CaptureEvent, _validate_capture_id, assert_capture_compatible
from .enumeration import (
    EnumerationInterpretation, EnumerationInterpretationCollisionError,
    EnumerationMappingConflictError, EnumerationRun, EnumerationSourceVerificationError,
    ParserProfile, Status, assert_enumeration_compatible, assert_physical_mapping_compatible,
    verify_source_interpretation,
)
from .metadata import (
    MetadataCollisionError, MetadataConfig, MetadataInterpretation, MetadataRun,
    MetadataSourceVerificationError, StatementMappingConflictError, assert_metadata_compatible,
    assert_statement_mapping_compatible, extract_metadata, verify_source_metadata,
)
from .source import IngestedSource


class CatalogDependencyError(CatalogError):
    """A required source capture or upstream interpretation has not been stored."""


class CatalogConflictError(CatalogError):
    """A rejected admission whose evidence is retained in the catalog."""

    def __init__(self, reason: str, message: str, established_json: Optional[str] = None,
                 *, established_config_json: Optional[str] = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.established_json = established_json
        self.established_config_json = established_config_json


@dataclass(frozen=True)
class CatalogConflict:
    """Rejected run evidence, separate from admitted runs and interpretations."""

    stage: str
    execution_id: UUID
    reason: str
    message: str
    incoming_json: str
    config_json: Optional[str]
    established_json: Optional[str]
    established_config_json: Optional[str]


@dataclass(frozen=True)
class ExternalEvidence:
    """Exact trusted portable evidence retained under an external identity."""

    kind: str
    path: str
    manifest: bytes
    content: bytes


@dataclass(frozen=True)
class ExternalConflict:
    """An atomic portable admission rejected with its exact input retained."""

    path: str
    manifest: bytes
    content: bytes
    raw_bytes: bytes
    reason: str
    established_json: Optional[str]
    established_config_json: Optional[str]


_Record = TypeVar("_Record", EnumerationInterpretation, EnumerationRun, MetadataConfig,
                  MetadataInterpretation, MetadataRun)


def _decode(record_type: Type[_Record], payload: str) -> _Record:
    try:
        record = record_type.from_json(payload)
        if record.to_json() != payload:
            raise ValueError("Expected canonical serialization")
        return record
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise CatalogIntegrityError(f"Invalid stored {record_type.__name__}") from exc


def _key(parts: Tuple[object, ...]) -> str:
    return json.dumps(parts, ensure_ascii=True, separators=(",", ":"))


def _validate_run(record_type: Type[_Record], payload: str) -> None:
    try:
        _decode(record_type, payload)
    except CatalogIntegrityError as exc:
        raise CatalogConflictError("invalid_run", "Execution failed canonical validation") from exc


def _require_source(connection: sqlite3.Connection, capture: CaptureEvent) -> IngestedSource:
    source = _load_source(connection, capture.capture_id)
    if source is None:
        raise CatalogDependencyError(f"Missing source capture {capture.capture_id}")
    try:
        assert_capture_compatible(source.capture, capture)
    except CaptureCollisionError as exc:
        raise CatalogConflictError("capture_collision", str(exc), source.capture.to_json()) from exc
    return source


def _record_conflict(connection: sqlite3.Connection, conflict: CatalogConflict) -> None:
    values = (conflict.stage, str(conflict.execution_id), conflict.reason, conflict.message,
              conflict.incoming_json, conflict.config_json, conflict.established_json,
              conflict.established_config_json)
    connection.execute("""
        INSERT INTO interpretation_conflicts
            (stage, execution_id, reason, message, incoming_json, config_json, established_json,
             established_config_json)
        SELECT ?, ?, ?, ?, ?, ?, ?, ?
        WHERE NOT EXISTS (
            SELECT 1 FROM interpretation_conflicts
            WHERE stage = ? AND execution_id = ? AND reason = ? AND message = ?
                AND incoming_json = ? AND config_json IS ? AND established_json IS ?
                AND established_config_json IS ?
        )
    """, values + values)


class SQLiteCatalog(SQLiteSourceCatalog):
    """Internal source catalog with separate enumeration and metadata admissions.

    The caller supplies a UUID4 for each execution and reuses it for retries.
    Execution identities are scoped to their stage. Native diagnostics and
    platform notes are retained as reported by the execution that supplied them.
    """

    def __init__(self, path: Union[str, Path], *, trusted_manifests: Iterable[str] = (),
                 initialize: bool = True, read_only: bool = False) -> None:
        self._trusted_manifests = frozenset(trusted_manifests)
        if any(type(item) is not str or not re.fullmatch(r"[0-9a-f]{64}", item)
               for item in self._trusted_manifests):
            raise ValueError("Expected trusted lowercase SHA-256 manifest digests")
        super().__init__(path, initialize=initialize, read_only=read_only)

    def import_document(self, manifest: bytes, path: str, content: bytes, raw: bytes) -> bool:
        """Admit one trusted portable group or retain its complete conflicting input."""
        proof = validate_portable(manifest, path, content, raw, self._trusted_manifests)
        proof_id = f"{proof.manifest_digest}:{path}"
        digest = proof.sources[0].document.sha256
        rejection = None
        with self._transaction(write=True) as connection:
            previous = connection.execute("""
                SELECT document_sha256, member_path, manifest, content FROM external_documents
                WHERE proof_id = ?
            """, (proof_id,)).fetchone()
            if previous is not None:
                if previous != (digest, path, manifest, content):
                    raise CatalogIntegrityError("Stored portable proof differs at the same key")
                self._check_external(connection, proof_id)
                return False

            connection.execute("SAVEPOINT portable_import")
            try:
                for value, _ in proof.identities:
                    existing = connection.execute("""
                        SELECT proof_id FROM external_identities WHERE identity = ?
                    """, (value,)).fetchone()
                    if existing is not None:
                        raise CatalogConflictError("external_identity_collision",
                                                   "External identity belongs to another proof",
                                                   json.dumps(existing[0]))
                for source in proof.sources:
                    try:
                        _store_source(connection, source)
                    except CaptureCollisionError as exc:
                        established = _load_source(connection, source.capture.capture_id)
                        raise CatalogConflictError("source_collision", str(exc),
                                                   established.capture.to_json()) from exc
                replay = proof.profile == ParserProfile.current()
                for execution_id, run, config in proof.runs:
                    if type(run) is EnumerationRun:
                        self._store_enumeration(connection, execution_id, run, replay=replay)
                    else:
                        self._store_metadata(connection, execution_id, run, config, replay=replay)
                connection.execute("INSERT INTO external_documents VALUES (?, ?, ?, ?, ?)",
                                   (proof_id, digest, path, manifest, content))
                connection.executemany("INSERT INTO external_identities VALUES (?, ?, ?)",
                                       ((value, kind, proof_id) for value, kind in proof.identities))
            except (CatalogConflictError, DocumentCollisionError) as exc:
                connection.execute("ROLLBACK TO portable_import")
                rejection = exc if isinstance(exc, CatalogConflictError) else CatalogConflictError(
                    "source_collision", str(exc))
                fields = (proof_id, sha(raw), rejection.reason, rejection.established_json,
                          rejection.established_config_json, sha(content))
                evidence_id = sha(wire(fields))
                values = (path, manifest, content, raw, rejection.reason,
                          rejection.established_json, rejection.established_config_json)
                old = connection.execute("""
                    SELECT member_path, manifest, content, raw_bytes, reason, established_json,
                           established_config_json FROM external_conflicts WHERE evidence_id = ?
                """, (evidence_id,)).fetchone()
                if old is None:
                    connection.execute("INSERT INTO external_conflicts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                       (evidence_id, *values))
                elif old != values:
                    raise CatalogIntegrityError("External conflict evidence identity collision") from exc
            connection.execute("RELEASE portable_import")
        if rejection is not None:
            raise rejection
        return True

    def get_external_conflicts(self) -> Tuple[ExternalConflict, ...]:
        """Retrieve rejected portable group evidence independently of accepted proofs."""
        with self._transaction() as connection:
            return tuple(ExternalConflict(*row) for row in connection.execute("""
                SELECT member_path, manifest, content, raw_bytes, reason, established_json,
                       established_config_json FROM external_conflicts ORDER BY evidence_id
            """))

    def get_external_evidence(self, identity: UUID) -> Optional[ExternalEvidence]:
        """Retrieve exact proof by an imported operation, capture or execution ID."""
        _validate_capture_id(identity)
        with self._transaction() as connection:
            row = connection.execute("SELECT kind, proof_id FROM external_identities WHERE identity = ?",
                                     (str(identity),)).fetchone()
            if row is None:
                return None
            kind, proof_id = row
            path, manifest, content = self._check_external(connection, proof_id)
            return ExternalEvidence(kind, path, manifest, content)

    def _check_external(self, connection: sqlite3.Connection, proof_id: str) -> Tuple[str, bytes, bytes]:
        row = connection.execute("""
            SELECT member_path, manifest, content, raw_bytes FROM external_documents
            JOIN source_documents ON sha256 = document_sha256 WHERE proof_id = ?
        """, (proof_id,)).fetchone()
        if row is None:
            raise CatalogIntegrityError("External proof or its source bytes are missing")
        path, manifest, content, raw = row
        try:
            proof = validate_portable(manifest, path, content, raw, self._trusted_manifests)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
            raise CatalogIntegrityError("Invalid stored portable proof") from exc
        if proof_id != f"{proof.manifest_digest}:{path}" or dict(proof.identities) != dict(
                connection.execute("SELECT identity, kind FROM external_identities WHERE proof_id = ?",
                                   (proof_id,))):
            raise CatalogIntegrityError("Stored portable proof identity binding disagrees")
        for source in proof.sources:
            if _load_source(connection, source.capture.capture_id) != source:
                raise CatalogIntegrityError("Stored portable capture differs from proof")
        for execution_id, run, config in proof.runs:
            if type(run) is EnumerationRun:
                stored = _read_enumeration_run(connection, execution_id)
                expected = run
            else:
                stored = _read_metadata_run(connection, execution_id)
                expected = (run, config)
            if stored != expected:
                raise CatalogIntegrityError("Stored portable execution differs from proof")
        return path, manifest, content

    @contextmanager
    def _admission(self, stage: str, execution_id: UUID, payload: str,
                   config_json: Optional[str] = None) -> Iterator[sqlite3.Connection]:
        rejection = None
        with self._transaction(write=True) as connection:
            connection.execute("SAVEPOINT admission")
            try:
                yield connection
            except CatalogConflictError as exc:
                connection.execute("ROLLBACK TO admission")
                _record_conflict(connection, CatalogConflict(
                    stage, execution_id, exc.reason, str(exc), payload,
                    config_json, exc.established_json, exc.established_config_json,
                ))
                rejection = exc
            connection.execute("RELEASE admission")
        if rejection is not None:
            raise rejection

    def store_enumeration(self, execution_id: UUID, run: EnumerationRun) -> bool:
        """Replay a run against stored bytes and atomically admit it or record a conflict."""
        _validate_capture_id(execution_id)
        if type(run) is not EnumerationRun:
            raise TypeError("Expected an EnumerationRun")
        payload = run.to_json()
        with self._admission("enumeration", execution_id, payload) as connection:
            return self._store_enumeration(connection, execution_id, run)

    def _store_enumeration(self, connection: sqlite3.Connection, execution_id: UUID,
                           run: EnumerationRun, *, replay: bool = True) -> bool:
        payload = run.to_json()
        candidate = run.interpretation
        key = _key(candidate.interpretation_key)
        previous = connection.execute(
            "SELECT payload FROM enumeration_runs WHERE execution_id = ?", (str(execution_id),)
        ).fetchone()
        if previous is not None:
            if previous[0] == payload:
                return False
            raise CatalogConflictError("execution_collision", "Enumeration execution ID reused",
                                       previous[0])

        source = _require_source(connection, run.capture)
        existing = connection.execute(
            "SELECT payload FROM enumeration_interpretations WHERE interpretation_key = ?", (key,)
        ).fetchone()
        try:
            if existing is not None:
                assert_enumeration_compatible(_decode(EnumerationInterpretation, existing[0]),
                                              candidate)
            if replay:
                verify_source_interpretation(source, candidate)
        except EnumerationInterpretationCollisionError as exc:
            raise CatalogConflictError("interpretation_collision", str(exc), existing[0]) from exc
        except EnumerationSourceVerificationError as exc:
            raise CatalogConflictError("source_verification_failed", str(exc)) from exc

        _validate_run(EnumerationRun, payload)
        if existing is None:
            established = connection.execute("""
                SELECT payload FROM enumeration_interpretations
                WHERE document_sha256 = ? ORDER BY interpretation_key
            """, (candidate.document_sha256,))
            for (old_json,) in established:
                old = _decode(EnumerationInterpretation, old_json)
                if old.status is Status.COMPLETE:
                    try:
                        assert_physical_mapping_compatible(old, candidate)
                    except EnumerationMappingConflictError as exc:
                        raise CatalogConflictError("physical_mapping_conflict", str(exc),
                                                   old_json) from exc
            connection.execute("""
                INSERT INTO enumeration_interpretations VALUES (?, ?, ?)
            """, (key, candidate.document_sha256, candidate.to_json()))
        connection.execute("INSERT INTO enumeration_runs VALUES (?, ?, ?, ?)",
                           (str(execution_id), str(run.capture.capture_id), key, payload))
        return True

    def store_metadata(self, execution_id: UUID, run: MetadataRun, *,
                       config: Optional[MetadataConfig] = None) -> bool:
        """Admit an extraction against its accepted enumeration and exact source bytes.

        Supply the execution's config for a failed run, which has no snapshot.
        Failed runs are retained only when their outcome and issues replay.
        """
        _validate_capture_id(execution_id)
        if type(run) is not MetadataRun:
            raise TypeError("Expected a MetadataRun")
        candidate = run.interpretation
        if config is None and candidate is not None:
            config = candidate.config
        if type(config) is not MetadataConfig:
            raise TypeError("Expected a MetadataConfig for the execution")
        if candidate is not None and config != candidate.config:
            raise ValueError("Run and interpretation configurations disagree")
        payload, config_json = run.to_json(), config.to_json()
        with self._admission("metadata", execution_id, payload, config_json) as connection:
            return self._store_metadata(connection, execution_id, run, config)

    def _store_metadata(self, connection: sqlite3.Connection, execution_id: UUID,
                        run: MetadataRun, config: MetadataConfig, *, replay: bool = True) -> bool:
        candidate = run.interpretation
        payload, config_json = run.to_json(), config.to_json()
        enumeration_key = _key(run.enumeration_key)
        previous = connection.execute("""
            SELECT payload, config_json FROM metadata_runs WHERE execution_id = ?
        """, (str(execution_id),)).fetchone()
        if previous is not None:
            if previous == (payload, config_json):
                return False
            raise CatalogConflictError("execution_collision", "Metadata execution ID reused",
                                       previous[0], established_config_json=previous[1])

        source = _require_source(connection, run.capture)
        row = connection.execute("""
            SELECT payload FROM enumeration_interpretations WHERE interpretation_key = ?
        """, (enumeration_key,)).fetchone()
        if row is None:
            raise CatalogDependencyError("Missing accepted enumeration interpretation")
        enumeration = _decode(EnumerationInterpretation, row[0])
        if enumeration.interpretation_key != run.enumeration_key:
            raise CatalogIntegrityError("Stored enumeration does not match its key")
        if enumeration.interpretation_fingerprint != run.enumeration_fingerprint:
            raise CatalogConflictError("enumeration_fingerprint_conflict",
                                       "Run references a different enumeration fingerprint",
                                       row[0])

        snapshot_key = None
        if candidate is None:
            if not replay:
                raise ValueError("External imports require a successful metadata interpretation")
            try:
                replay = extract_metadata(source, enumeration, config=config)
            except MetadataSourceVerificationError as exc:
                raise CatalogConflictError("source_verification_failed", str(exc), row[0]) from exc
            if (replay.interpretation is not None or run.status != replay.status
                    or run.attempt_issues != replay.attempt_issues):
                raise CatalogConflictError("source_verification_failed",
                                           "Metadata attempt replay disagrees", replay.to_json())
        else:
            snapshot_key = _admit_snapshot(connection, source, enumeration, candidate, replay=replay)
        _validate_run(MetadataRun, payload)
        _validate_run(MetadataConfig, config_json)
        connection.execute("INSERT INTO metadata_runs VALUES (?, ?, ?, ?, ?, ?)",
                           (str(execution_id), str(run.capture.capture_id), enumeration_key,
                            snapshot_key, config_json, payload))
        return True

    def get_enumeration_run(self, execution_id: UUID) -> Optional[EnumerationRun]:
        """Load a stored enumeration execution by its stage-scoped ID."""
        _validate_capture_id(execution_id)
        with self._transaction() as connection:
            self._check_external_execution(connection, "enumeration", execution_id)
            return _read_enumeration_run(connection, execution_id)

    def get_metadata_run(self, execution_id: UUID) -> Optional[Tuple[MetadataRun, MetadataConfig]]:
        """Load a stored extraction and its effective input config, including failed runs."""
        _validate_capture_id(execution_id)
        with self._transaction() as connection:
            self._check_external_execution(connection, "metadata", execution_id)
            return _read_metadata_run(connection, execution_id)

    def _check_external_execution(self, connection: sqlite3.Connection, stage: str,
                                  execution_id: UUID) -> None:
        row = connection.execute("""
            SELECT proof_id FROM external_identities WHERE kind = ? AND identity = ?
        """, (stage, str(execution_id))).fetchone()
        if row is not None:
            self._check_external(connection, row[0])

    def replay_execution(self, stage: str, execution_id: UUID) -> str:
        """Replay under the recorded parser profile when the current runtime matches it."""
        _validate_capture_id(execution_id)
        with self._transaction() as connection:
            self._check_external_execution(connection, stage, execution_id)
            if stage == "enumeration":
                stored = _read_enumeration_binding(connection, execution_id)
                if stored is None:
                    raise CatalogDependencyError("Missing enumeration execution")
                run, source = stored
                enumeration = run.interpretation
            elif stage == "metadata":
                binding = _read_metadata_binding(connection, execution_id)
                if binding is None:
                    raise CatalogDependencyError("Missing metadata execution")
                run, config = binding.run, binding.config
                source, enumeration = binding.source, binding.enumeration
            else:
                raise ValueError("Unknown catalog execution stage")
            if enumeration.parser_profile != ParserProfile.current():
                return "PROFILE_UNAVAILABLE"
            if type(run) is EnumerationRun:
                verify_source_interpretation(source, enumeration)
            elif run.interpretation is not None:
                verify_source_metadata(source, enumeration, run.interpretation)
            else:
                actual = extract_metadata(source, enumeration, config=config)
                if (actual.status, actual.attempt_issues) != (run.status, run.attempt_issues):
                    raise CatalogIntegrityError("Stored extraction failure disagrees with replay")
            return "VERIFIED"

    def audit(self) -> None:
        """Check a consistent snapshot's SQLite storage, records, foreign keys and proofs."""
        with self._audited_snapshot():
            pass

    @contextmanager
    def _audited_snapshot(self) -> Iterator[sqlite3.Connection]:
        """Keep the validated snapshot open for consistent inspection by the caller."""
        with self._transaction() as connection:
            if (connection.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",)
                    or connection.execute("PRAGMA foreign_key_check").fetchone() is not None):
                raise CatalogIntegrityError("SQLite catalog integrity check failed")
            for digest, raw in connection.execute("SELECT sha256, raw_bytes FROM source_documents"):
                if type(raw) is not bytes or sha(raw) != digest:
                    raise CatalogIntegrityError("Stored source digest mismatch")
            for (literal,) in connection.execute("SELECT capture_id FROM source_captures"):
                _load_source(connection, _read_uuid(literal))
            for row in connection.execute("SELECT * FROM source_conflicts"):
                _read_source_conflict(row)
            for key, size in connection.execute("""
                    SELECT e.interpretation_key, length(d.raw_bytes) FROM enumeration_interpretations e
                    JOIN source_documents d ON d.sha256 = e.document_sha256
            """):
                if _read_enumeration(connection, key).size_bytes != size:
                    raise CatalogIntegrityError("Stored enumeration size differs from source")
            previous_id, previous_mapping = None, None
            for key, payload, report_id, enum_key in connection.execute("""
                    SELECT snapshot_key, payload, report_id, enumeration_key FROM metadata_interpretations
                    ORDER BY report_id
            """):
                snapshot = _decode(MetadataInterpretation, payload)
                upstream = _read_enumeration(connection, enum_key)
                if (key != _key(snapshot.snapshot_key) or report_id != snapshot.report_metadata.report_ref.report_id
                        or enum_key != _key(snapshot.enumeration_key)
                        or upstream.interpretation_fingerprint != snapshot.enumeration_fingerprint
                        or upstream.size_bytes != snapshot.document_size_bytes
                        or upstream.status is not Status.COMPLETE):
                    raise CatalogIntegrityError("Stored metadata snapshot binding mismatch")
                if previous_id == report_id and previous_mapping != snapshot.physical_mapping:
                    raise CatalogIntegrityError("Stored physical statement mappings disagree")
                previous_id, previous_mapping = report_id, snapshot.physical_mapping
            for (literal,) in connection.execute("SELECT execution_id FROM enumeration_runs"):
                _read_enumeration_run(connection, _read_uuid(literal))
            for (literal,) in connection.execute("SELECT execution_id FROM metadata_runs"):
                binding = _read_metadata_binding(connection, _read_uuid(literal))
                if binding is None:
                    raise CatalogIntegrityError("Missing metadata execution")
                if binding.run.interpretation is not None:
                    try:
                        _check_spans(binding.run.interpretation, binding.source.raw_bytes)
                    except ValueError as exc:
                        raise CatalogIntegrityError("Stored metadata source span mismatch") from exc
            _check_witnesses(connection)
            _check_conflicts(connection)
            for (proof_id,) in connection.execute("SELECT proof_id FROM external_documents"):
                self._check_external(connection, proof_id)
            for row in connection.execute("SELECT * FROM external_conflicts"):
                evidence_id, path, manifest, content, raw, reason, established, config = row
                if any(type(value) is not bytes for value in (manifest, content, raw)):
                    raise CatalogIntegrityError("Invalid external conflict payload")
                proof_id = f"{sha(manifest)}:{path}"
                if evidence_id != sha(wire((proof_id, sha(raw), reason, established, config, sha(content)))):
                    raise CatalogIntegrityError("Stored external conflict evidence mismatch")
            if missing_guard(connection):
                raise CatalogIntegrityError("Missing or altered catalog immutability trigger")
            yield connection

    def backup(self, destination: Union[str, Path]) -> None:
        """Verify a consistent SQLite backup before publishing it at a fresh path."""
        target = Path(destination).absolute()
        _check_backup_target(target)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".kapfinance-") as temporary:
            staged = Path(temporary) / "snapshot.sqlite"
            # The published file keeps these permissions after it leaves the private directory.
            staged.touch(mode=0o600, exist_ok=False)
            deadline = monotonic() + 5

            busy_codes = (getattr(sqlite3, "SQLITE_BUSY", 5), getattr(sqlite3, "SQLITE_LOCKED", 6))

            def progress(status: int, remaining: int, total: int) -> None:
                if status in busy_codes and monotonic() >= deadline:
                    raise sqlite3.OperationalError("Catalog backup busy timeout")

            with closing(sqlite3.connect(f"{self._uri}?mode=ro", uri=True)) as live, closing(
                    sqlite3.connect(staged)) as copy:
                live.backup(copy, pages=256, progress=progress, sleep=0.05)
                application_id, = copy.execute("PRAGMA application_id").fetchone()
                version, = copy.execute("PRAGMA user_version").fetchone()
                if (application_id, version) != (_APPLICATION_ID, _SCHEMA_VERSION):
                    raise CatalogSchemaError("Backup snapshot does not have the current catalog schema")
                # Publish a standalone file even when the live catalog uses a WAL.
                if copy.execute("PRAGMA journal_mode = DELETE").fetchone() != ("delete",):
                    raise CatalogError("Cannot prepare a standalone catalog backup")
            SQLiteCatalog(staged, trusted_manifests=self._trusted_manifests,
                          read_only=True, initialize=False).audit()
            _check_backup_target(target)
            # Windows rename is exclusive; POSIX rename would overwrite the destination.
            if os.name == "nt":
                staged.rename(target)
            else:
                os.link(staged, target)

    def get_conflicts(self, execution_id: UUID) -> Tuple[CatalogConflict, ...]:
        """Load durable rejection evidence for this execution ID in both stages."""
        _validate_capture_id(execution_id)
        with self._transaction() as connection:
            rows = connection.execute("""
                SELECT stage, reason, message, incoming_json, config_json, established_json,
                       established_config_json
                FROM interpretation_conflicts WHERE execution_id = ? ORDER BY id
            """, (str(execution_id),))
            return tuple(CatalogConflict(stage, execution_id, *evidence) for stage, *evidence in rows)


def _check_backup_target(target: Path) -> None:
    """A new database must neither inherit nor replace a SQLite journal or WAL."""
    for suffix in ("", "-journal", "-wal", "-shm"):
        candidate = Path(str(target) + suffix)
        if candidate.exists() or candidate.is_symlink():
            raise FileExistsError(candidate)
        if suffix and target.name.lower().endswith(suffix) and Path(str(target)[:-len(suffix)]).is_file():
            raise FileExistsError(f"Reserved SQLite sidecar path: {target}")


def _check_witnesses(connection: sqlite3.Connection) -> None:
    """Foreign keys alone do not catch removal of the last capture or execution."""
    for table, key, witnesses, reference in (
        ("source_documents", "sha256", "source_captures", "document_sha256"),
        ("enumeration_interpretations", "interpretation_key", "enumeration_runs", "interpretation_key"),
        ("metadata_interpretations", "snapshot_key", "metadata_runs", "snapshot_key"),
    ):
        missing = connection.execute(f"""
            SELECT {key} FROM {table}
            EXCEPT SELECT {reference} FROM {witnesses} LIMIT 1
        """).fetchone()
        if missing is not None:
            raise CatalogIntegrityError(f"Orphan record in {table} without a matching entry in {witnesses}")


def _check_conflicts(connection: sqlite3.Connection) -> None:
    """Check the structure of rejected evidence without admitting it as a valid run."""
    for stage, identity, reason, message, incoming, config, established, old_config in connection.execute("""
        SELECT stage, execution_id, reason, message, incoming_json, config_json,
               established_json, established_config_json FROM interpretation_conflicts
    """):
        _read_uuid(identity)
        if not reason or not message or (stage == "metadata") != (config is not None):
            raise CatalogIntegrityError("Invalid interpretation conflict details")
        if reason != "invalid_run":
            if stage == "metadata":
                run = _decode(MetadataRun, incoming)
                settings = _decode(MetadataConfig, config)
                if run.interpretation is not None and run.interpretation.config != settings:
                    raise CatalogIntegrityError("Conflicting metadata configuration mismatch")
            else:
                _decode(EnumerationRun, incoming)
        if reason == "execution_collision":
            table = "metadata_runs" if stage == "metadata" else "enumeration_runs"
            fields = "payload, config_json" if stage == "metadata" else "payload, NULL"
            row = connection.execute(f"SELECT {fields} FROM {table} WHERE execution_id = ?",
                                     (identity,)).fetchone()
            if row != (established, old_config):
                raise CatalogIntegrityError("Stored execution conflict evidence mismatch")


def _admit_snapshot(connection: sqlite3.Connection, source: IngestedSource,
                    enumeration: EnumerationInterpretation, candidate: MetadataInterpretation,
                    *, replay: bool) -> str:
    key = _key(candidate.snapshot_key)
    existing = connection.execute("SELECT payload FROM metadata_interpretations WHERE snapshot_key = ?",
                                  (key,)).fetchone()
    try:
        if existing is not None:
            assert_metadata_compatible(_decode(MetadataInterpretation, existing[0]), candidate)
        if replay:
            verify_source_metadata(source, enumeration, candidate)
    except MetadataCollisionError as exc:
        raise CatalogConflictError("snapshot_collision", str(exc), existing[0]) from exc
    except MetadataSourceVerificationError as exc:
        raise CatalogConflictError("source_verification_failed", str(exc)) from exc

    if existing is None:
        report_id = candidate.report_metadata.report_ref.report_id
        established = connection.execute("""
            SELECT payload FROM metadata_interpretations WHERE report_id = ? ORDER BY snapshot_key
        """, (report_id,))
        for (old_json,) in established:
            try:
                assert_statement_mapping_compatible(_decode(MetadataInterpretation, old_json), candidate)
            except (StatementMappingConflictError, MetadataCollisionError) as exc:
                raise CatalogConflictError("statement_mapping_conflict", str(exc), old_json) from exc
        connection.execute("INSERT INTO metadata_interpretations VALUES (?, ?, ?, ?)",
                           (key, report_id, _key(candidate.enumeration_key), candidate.to_json()))
    return key


def _read_uuid(literal: str) -> UUID:
    try:
        result = UUID(literal)
        _validate_capture_id(result)
        if str(result) != literal:
            raise ValueError("Noncanonical UUID")
        return result
    except (TypeError, ValueError, AttributeError) as exc:
        raise CatalogIntegrityError("Invalid stored execution or capture ID") from exc


def _read_enumeration(connection: sqlite3.Connection, key: str) -> EnumerationInterpretation:
    row = connection.execute("""
        SELECT payload, document_sha256 FROM enumeration_interpretations WHERE interpretation_key = ?
    """, (key,)).fetchone()
    if row is None:
        raise CatalogIntegrityError("Stored execution has no enumeration dependency")
    result = _decode(EnumerationInterpretation, row[0])
    if _key(result.interpretation_key) != key or result.document_sha256 != row[1]:
        raise CatalogIntegrityError("Stored enumeration binding mismatch")
    return result


def _read_enumeration_run(connection: sqlite3.Connection, execution_id: UUID) -> Optional[EnumerationRun]:
    stored = _read_enumeration_binding(connection, execution_id)
    return None if stored is None else stored[0]


def _read_enumeration_binding(
    connection: sqlite3.Connection, execution_id: UUID,
) -> Optional[Tuple[EnumerationRun, IngestedSource]]:
    """Return the execution together with the source checked against its capture."""
    row = connection.execute("""
        SELECT payload, capture_id, interpretation_key FROM enumeration_runs WHERE execution_id = ?
    """, (str(execution_id),)).fetchone()
    if row is None:
        return None
    run = _decode(EnumerationRun, row[0])
    source = _load_source(connection, run.capture.capture_id)
    if (row[1] != str(run.capture.capture_id) or source is None or source.capture != run.capture
            or _read_enumeration(connection, row[2]) != run.interpretation):
        raise CatalogIntegrityError("Stored enumeration execution binding mismatch")
    return run, source


@dataclass(frozen=True)
class _MetadataBinding:
    """One execution and its checked dependencies from the same SQLite read."""

    execution_id: UUID
    run: MetadataRun
    config: MetadataConfig
    source: IngestedSource
    enumeration: EnumerationInterpretation


def _read_metadata_run(connection: sqlite3.Connection, execution_id: UUID
                       ) -> Optional[Tuple[MetadataRun, MetadataConfig]]:
    binding = _read_metadata_binding(connection, execution_id)
    return None if binding is None else (binding.run, binding.config)


def _read_metadata_binding(
    connection: sqlite3.Connection, execution_id: UUID,
) -> Optional[_MetadataBinding]:
    """Keep the source and enumeration already read for binding validation."""
    row = connection.execute("""
        SELECT r.payload, r.config_json, r.capture_id, r.enumeration_key, r.snapshot_key,
               i.payload, i.report_id, i.enumeration_key
        FROM metadata_runs AS r LEFT JOIN metadata_interpretations AS i ON i.snapshot_key = r.snapshot_key
        WHERE r.execution_id = ?
    """, (str(execution_id),)).fetchone()
    if row is None:
        return None
    run = _decode(MetadataRun, row[0])
    config = _decode(MetadataConfig, row[1])
    source = _load_source(connection, run.capture.capture_id)
    upstream = _read_enumeration(connection, row[3])
    candidate = run.interpretation
    if (row[2] != str(run.capture.capture_id) or source is None or source.capture != run.capture
            or upstream.interpretation_key != run.enumeration_key
            or upstream.interpretation_fingerprint != run.enumeration_fingerprint
            or (candidate is None and row[4] is not None)
            or (candidate is not None and (config != candidate.config
                                           or row[4] != _key(candidate.snapshot_key)
                                           or row[5] != candidate.to_json()
                                           or row[6] != candidate.report_metadata.report_ref.report_id
                                           or row[7] != row[3]))):
        raise CatalogIntegrityError("Stored metadata execution binding mismatch")
    return _MetadataBinding(execution_id, run, config, source, upstream)
