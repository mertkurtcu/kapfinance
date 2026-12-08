"""Append-only SQLite schema for source-verified interpretations and executions."""

import sqlite3


def make_immutable(connection: sqlite3.Connection, table: str, key: str) -> None:
    """Protect a table with a single primary key from mutation and replacement."""
    for operation in ("UPDATE", "DELETE"):
        connection.execute(f"""
            CREATE TRIGGER {table}_no_{operation.lower()}
            BEFORE {operation} ON {table}
            BEGIN SELECT RAISE(ABORT, 'Catalog rows are immutable'); END
        """)
    # REPLACE can bypass DELETE triggers when recursive triggers are disabled.
    connection.execute(f"""
        CREATE TRIGGER {table}_no_replace
        BEFORE INSERT ON {table}
        WHEN EXISTS (SELECT 1 FROM {table} WHERE {key} = NEW.{key})
        BEGIN SELECT RAISE(ABORT, 'Catalog rows are immutable'); END
    """)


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
    for table, key in (("enumeration_interpretations", "interpretation_key"),
                       ("enumeration_runs", "execution_id"),
                       ("metadata_interpretations", "snapshot_key"),
                       ("metadata_runs", "execution_id"), ("interpretation_conflicts", "id")):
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
    for table, key in (("source_conflicts", "evidence_id"), ("external_documents", "proof_id"),
                       ("external_identities", "identity"),
                       ("external_conflicts", "evidence_id")):
        make_immutable(connection, table, key)
