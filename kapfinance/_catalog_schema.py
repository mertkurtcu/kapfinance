"""Append-only SQLite schema for source-verified interpretations and executions."""

import sqlite3
from typing import Iterator


SOURCE_KEYS = {"source_documents": "sha256", "source_captures": "capture_id"}
INTERPRETATION_KEYS = {
    "enumeration_interpretations": "interpretation_key", "enumeration_runs": "execution_id",
    "metadata_interpretations": "snapshot_key", "metadata_runs": "execution_id",
    "interpretation_conflicts": "id",
}
PROVENANCE_KEYS = {
    "source_conflicts": "evidence_id", "external_documents": "proof_id",
    "external_identities": "identity", "external_conflicts": "evidence_id",
}


# SQLite matches expression indexes by expression, so discovery and DDL
# must use the same paths into the canonical metadata serialization.
_REPORT = "$.data.report_metadata.data"
_GROUP = f"json_extract(payload, '{_REPORT}.filename_report_group') COLLATE NOCASE"
_YEAR = f"json_extract(payload, '{_REPORT}.nominal_fiscal_year')"
_QUARTER = f"json_extract(payload, '{_REPORT}.nominal_fiscal_quarter')"


def supports_json(connection: sqlite3.Connection) -> bool:
    """Allow older SQLite builds without the optional JSON functions."""
    try:
        connection.execute("SELECT json_extract('{}', '$')")
    except sqlite3.OperationalError as exc:
        if "no such function" not in str(exc):
            raise
        return False
    return True


def add_query_indexes(connection: sqlite3.Connection) -> None:
    """Add derived lookup indexes on writable initialization without changing v3 rows."""
    connection.execute("""
        CREATE INDEX IF NOT EXISTS enumeration_runs_by_capture
        ON enumeration_runs(capture_id, interpretation_key)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS metadata_runs_by_snapshot
        ON metadata_runs(snapshot_key, execution_id)
    """)
    if supports_json(connection):
        connection.execute(f"""
            CREATE INDEX IF NOT EXISTS metadata_by_company_period
            ON metadata_interpretations({_GROUP}, {_YEAR}, {_QUARTER}, report_id)
        """)


def make_immutable(connection: sqlite3.Connection, table: str, key: str) -> None:
    """Protect a table with a single primary key from mutation and replacement."""
    for statement in _guard_statements(table, key):
        connection.execute(statement)


def _guard_statements(table: str, key: str) -> Iterator[str]:
    """Share the required trigger definitions between creation and inspection."""
    for operation in ("UPDATE", "DELETE"):
        yield f"""
            CREATE TRIGGER {table}_no_{operation.lower()}
            BEFORE {operation} ON {table}
            BEGIN SELECT RAISE(ABORT, 'Catalog rows are immutable'); END
        """
    # REPLACE can bypass DELETE triggers when recursive triggers are disabled.
    yield f"""
        CREATE TRIGGER {table}_no_replace
        BEFORE INSERT ON {table}
        WHEN EXISTS (SELECT 1 FROM {table} WHERE {key} = NEW.{key})
        BEGIN SELECT RAISE(ABORT, 'Catalog rows are immutable'); END
    """


def missing_guard(connection: sqlite3.Connection) -> bool:
    """Check the append-only protections without executing a test mutation."""
    actual = {" ".join(sql.split()) for (sql,) in connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'trigger' AND sql IS NOT NULL"
    )}
    return any(" ".join(statement.split()) not in actual
               for keys in (SOURCE_KEYS, INTERPRETATION_KEYS, PROVENANCE_KEYS)
               for table, key in keys.items() for statement in _guard_statements(table, key))


def add_interpretation_schema(connection: sqlite3.Connection) -> None:
    """Add v2 tables within the caller's schema transaction."""
    connection.execute("""
        CREATE TABLE enumeration_interpretations (
            interpretation_key TEXT NOT NULL PRIMARY KEY,
            document_sha256 TEXT NOT NULL REFERENCES source_documents(sha256),
            payload TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX enumeration_by_document ON enumeration_interpretations(document_sha256)
    """)
    connection.execute("""
        CREATE TABLE enumeration_runs (
            execution_id TEXT NOT NULL PRIMARY KEY,
            capture_id TEXT NOT NULL REFERENCES source_captures(capture_id),
            interpretation_key TEXT NOT NULL REFERENCES enumeration_interpretations(interpretation_key),
            payload TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE metadata_interpretations (
            snapshot_key TEXT NOT NULL PRIMARY KEY,
            report_id TEXT NOT NULL,
            enumeration_key TEXT NOT NULL REFERENCES enumeration_interpretations(interpretation_key),
            payload TEXT NOT NULL
        )
    """)
    connection.execute("CREATE INDEX metadata_by_report ON metadata_interpretations(report_id)")
    connection.execute("""
        CREATE TABLE metadata_runs (
            execution_id TEXT NOT NULL PRIMARY KEY,
            capture_id TEXT NOT NULL REFERENCES source_captures(capture_id),
            enumeration_key TEXT NOT NULL REFERENCES enumeration_interpretations(interpretation_key),
            snapshot_key TEXT REFERENCES metadata_interpretations(snapshot_key),
            config_json TEXT NOT NULL,
            payload TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE interpretation_conflicts (
            id INTEGER PRIMARY KEY,
            stage TEXT NOT NULL CHECK (stage IN ('enumeration', 'metadata')),
            execution_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            message TEXT NOT NULL,
            incoming_json TEXT NOT NULL,
            config_json TEXT,
            established_json TEXT,
            established_config_json TEXT
        )
    """)
    connection.execute("""
        CREATE INDEX conflicts_by_execution ON interpretation_conflicts(execution_id, stage)
    """)
    for table, key in INTERPRETATION_KEYS.items():
        make_immutable(connection, table, key)


def add_provenance_schema(connection: sqlite3.Connection) -> None:
    """Preserve portable proof bytes and complete rejected groups in schema v3."""
    connection.execute("""
        CREATE TABLE source_conflicts (
            evidence_id TEXT NOT NULL PRIMARY KEY,
            capture_id TEXT NOT NULL,
            document_json TEXT NOT NULL,
            capture_json TEXT NOT NULL,
            raw_bytes BLOB NOT NULL,
            reason TEXT NOT NULL
        )
    """)
    connection.execute("CREATE INDEX source_conflicts_by_capture ON source_conflicts(capture_id)")
    connection.execute("""
        CREATE TABLE external_documents (
            proof_id TEXT NOT NULL PRIMARY KEY,
            document_sha256 TEXT NOT NULL REFERENCES source_documents(sha256),
            member_path TEXT NOT NULL,
            manifest BLOB NOT NULL,
            content BLOB NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE external_identities (
            identity TEXT NOT NULL PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('operation', 'capture', 'enumeration', 'metadata')),
            proof_id TEXT NOT NULL REFERENCES external_documents(proof_id)
        )
    """)
    connection.execute("CREATE INDEX external_identities_by_proof ON external_identities(proof_id)")
    connection.execute("""
        CREATE TABLE external_conflicts (
            evidence_id TEXT NOT NULL PRIMARY KEY,
            member_path TEXT NOT NULL,
            manifest BLOB NOT NULL,
            content BLOB NOT NULL,
            raw_bytes BLOB NOT NULL,
            reason TEXT NOT NULL,
            established_json TEXT,
            established_config_json TEXT
        )
    """)
    for table, key in PROVENANCE_KEYS.items():
        make_immutable(connection, table, key)
