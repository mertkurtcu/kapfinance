"""Regression coverage for source verification and durable interpretation admission."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import sqlite3
from uuid import uuid4

import pytest

from kapfinance import _catalog as source_persistence
from kapfinance import _catalog_interpretations as persistence
from kapfinance._catalog import _create_source_schema
from kapfinance._catalog_interpretations import CatalogConflictError, CatalogDependencyError, SQLiteCatalog
from kapfinance.enumeration import EnumerationConfig, Status, enumerate_source
from kapfinance.metadata import ExtractionStatus, MetadataConfig, extract_metadata

from test_enumeration_compatibility import fabricated
from test_metadata_resolution import fixture
from test_report_enumeration import source


@pytest.fixture
def catalog_case(tmp_path):
    path = tmp_path / "catalog.sqlite"
    catalog = SQLiteCatalog(path)
    captured = source(fixture(), "TEST_0042_2025_4.xls")
    return path, catalog, captured, enumerate_source(captured)


def _counts(path):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("""
            SELECT (SELECT count(*) FROM enumeration_interpretations),
                   (SELECT count(*) FROM enumeration_runs),
                   (SELECT count(*) FROM metadata_interpretations),
                   (SELECT count(*) FROM metadata_runs),
                   (SELECT count(*) FROM interpretation_conflicts)
        """).fetchone()


def _move_statement_witness(run):
    interpretation = run.interpretation
    first, *remaining = interpretation.statements
    changed = replace(first, header_span=replace(first.header_span, span_sha256="f" * 64))
    return replace(run, interpretation=replace(interpretation, statements=(changed, *remaining)))


def test_dependencies_versions_and_executions_survive_reopen(catalog_case):
    path, catalog, captured, first = catalog_case
    extraction = extract_metadata(captured, first.interpretation)
    enum_id, meta_id = uuid4(), uuid4()
    with pytest.raises(CatalogDependencyError, match="Missing source capture"):
        catalog.store_enumeration(enum_id, first)
    catalog.store_source(captured)
    with pytest.raises(CatalogDependencyError, match="Missing accepted enumeration"):
        catalog.store_metadata(meta_id, extraction)
    assert _counts(path) == (0, 0, 0, 0, 0)

    assert catalog.store_enumeration(enum_id, first)
    assert catalog.store_metadata(meta_id, extraction)
    # Record independent executions even if their canonical output is the same.
    assert catalog.store_enumeration(uuid4(), first)
    assert catalog.store_metadata(uuid4(), extraction)
    renamed = source(captured.raw_bytes, "TEST_0043_2025_4.xls")
    catalog.store_source(renamed)
    second = enumerate_source(renamed, config=EnumerationConfig(max_elements=99999))
    assert second.interpretation.interpretation_key != first.interpretation.interpretation_key
    assert second.interpretation.boundaries == first.interpretation.boundaries
    catalog.store_enumeration(uuid4(), second)
    revised = extract_metadata(renamed, second.interpretation)
    assert revised.interpretation.snapshot_key != extraction.interpretation.snapshot_key
    assert revised.interpretation.physical_mapping == extraction.interpretation.physical_mapping
    revised_id = uuid4()
    catalog.store_metadata(revised_id, revised)

    reopened = SQLiteCatalog(path)
    assert reopened.store_enumeration(enum_id, first) is False
    assert reopened.store_metadata(meta_id, extraction) is False
    assert reopened.get_enumeration_run(enum_id) == first
    assert reopened.get_metadata_run(meta_id) == (extraction, extraction.interpretation.config)
    assert reopened.get_metadata_run(revised_id)[0] == revised
    assert _counts(path) == (2, 3, 2, 3, 0)


def test_enumeration_proof_collision_and_mapping_conflicts_are_durable(catalog_case):
    path, catalog, captured, good = catalog_case
    catalog.store_source(captured)
    wrong = replace(good, interpretation=fabricated(good.interpretation))
    evidence_id = uuid4()
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_enumeration(evidence_id, wrong)
    assert error.value.reason == "source_verification_failed"

    accepted_id = uuid4()
    catalog.store_enumeration(accepted_id, good)
    for _ in range(2):
        with pytest.raises(CatalogConflictError) as error:
            catalog.store_enumeration(evidence_id, wrong)
        assert error.value.reason == "interpretation_collision"

    limited = enumerate_source(captured, config=EnumerationConfig(max_source_bytes=1))
    assert limited.interpretation.status is not Status.COMPLETE
    mapping_id = uuid4()
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_enumeration(mapping_id, limited)
    assert error.value.reason == "physical_mapping_conflict"

    reopened = SQLiteCatalog(path)
    proof, collision = reopened.get_conflicts(evidence_id)
    assert proof.incoming_json == collision.incoming_json == wrong.to_json()
    assert collision.established_json == good.interpretation.to_json()
    assert reopened.get_conflicts(mapping_id)[0].established_json == good.interpretation.to_json()
    assert reopened.get_enumeration_run(accepted_id) == good
    assert reopened.get_enumeration_run(evidence_id) is None
    assert _counts(path) == (1, 1, 0, 0, 3)


def test_execution_and_capture_conflicts_do_not_replace_existing_records(catalog_case):
    path, catalog, captured, good = catalog_case
    catalog.store_source(captured)
    execution_id, forged_id = uuid4(), uuid4()
    catalog.store_enumeration(execution_id, good)
    altered = replace(good, runtime_platform="another platform")
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_enumeration(execution_id, altered)
    assert error.value.reason == "execution_collision"
    forged = replace(good, capture=replace(good.capture, provenance="different provenance"))
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_enumeration(forged_id, forged)
    assert error.value.reason == "capture_collision"
    assert catalog.get_enumeration_run(execution_id) == good
    assert catalog.get_conflicts(execution_id)[0].established_json == good.to_json()
    assert catalog.get_conflicts(forged_id)[0].established_json == captured.capture.to_json()
    assert _counts(path) == (1, 1, 0, 0, 2)


def test_metadata_verification_and_snapshot_collision(catalog_case):
    path, catalog, captured, enumeration = catalog_case
    catalog.store_source(captured)
    catalog.store_enumeration(uuid4(), enumeration)
    run = extract_metadata(captured, enumeration.interpretation)
    interpretation = run.interpretation
    altered = _move_statement_witness(run)
    assert altered.interpretation.snapshot_key == interpretation.snapshot_key
    rejected_id = uuid4()

    with pytest.raises(CatalogConflictError) as error:
        catalog.store_metadata(rejected_id, altered)
    assert error.value.reason == "source_verification_failed"
    accepted_id = uuid4()
    catalog.store_metadata(accepted_id, run)
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_metadata(rejected_id, altered)
    assert error.value.reason == "snapshot_collision"

    reopened = SQLiteCatalog(path)
    assert reopened.get_metadata_run(accepted_id)[0] == run
    assert reopened.get_metadata_run(rejected_id) is None
    assert reopened.get_conflicts(rejected_id)[1].established_json == interpretation.to_json()
    assert _counts(path) == (1, 1, 1, 1, 2)


def test_failed_metadata_execution_requires_replay_and_exact_upstream_fingerprint(catalog_case):
    path, catalog, captured, enumeration = catalog_case
    catalog.store_source(captured)
    catalog.store_enumeration(uuid4(), enumeration)
    cap = MetadataConfig(max_observations=1)
    run = extract_metadata(captured, enumeration.interpretation, config=cap)
    assert run.status is ExtractionStatus.RESOURCE_LIMIT
    execution_id, bad_fingerprint_id, bad_config_id = uuid4(), uuid4(), uuid4()
    with pytest.raises(TypeError, match="MetadataConfig"):
        catalog.store_metadata(execution_id, run)
    assert catalog.store_metadata(execution_id, run, config=cap)
    assert catalog.store_metadata(execution_id, run, config=cap) is False
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_metadata(execution_id, run, config=MetadataConfig(max_observations=2))
    assert error.value.reason == "execution_collision"
    assert catalog.get_conflicts(execution_id)[0].established_config_json == cap.to_json()
    altered = replace(run, enumeration_fingerprint="0" * 64)
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_metadata(bad_fingerprint_id, altered, config=cap)
    assert error.value.reason == "enumeration_fingerprint_conflict"
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_metadata(bad_config_id, run, config=MetadataConfig())
    assert error.value.reason == "source_verification_failed"
    assert catalog.get_metadata_run(execution_id) == (run, cap)
    assert _counts(path) == (1, 1, 0, 1, 3)


def test_statement_mapping_guard_checks_all_prior_snapshots(catalog_case, monkeypatch):
    path, catalog, captured, enumeration = catalog_case
    catalog.store_source(captured)
    catalog.store_enumeration(uuid4(), enumeration)
    versions = [extract_metadata(captured, enumeration.interpretation,
                                 config=MetadataConfig(max_observations=cap))
                for cap in (1024, 1023, 1022, 1021)]
    for run in versions[:2]:
        catalog.store_metadata(uuid4(), run)
    compared = []
    guard = persistence.assert_statement_mapping_compatible

    def track_mapping_check(existing, incoming):
        compared.append(existing)
        guard(existing, incoming)

    monkeypatch.setattr(persistence, "assert_statement_mapping_compatible", track_mapping_check)
    assert catalog.store_metadata(uuid4(), versions[2])
    assert compared == sorted((v.interpretation for v in versions[:2]), key=lambda i: i.snapshot_key)
    # Simulate a source verifier that produced a different physical map in a later version.
    monkeypatch.setattr(persistence, "verify_source_metadata", lambda *args: None)
    execution_id = uuid4()
    with pytest.raises(CatalogConflictError) as error:
        catalog.store_metadata(execution_id, _move_statement_witness(versions[3]))
    assert error.value.reason == "statement_mapping_conflict"
    assert catalog.get_conflicts(execution_id)[0].established_json == compared[-1].to_json()
    assert _counts(path) == (1, 1, 3, 3, 1)


@pytest.mark.parametrize("stage", ["enumeration", "metadata"])
def test_run_insert_failure_rolls_back_only_its_stage(catalog_case, stage):
    path, catalog, captured, enumeration = catalog_case
    catalog.store_source(captured)
    execution_id = uuid4()
    if stage == "enumeration":
        store, run = catalog.store_enumeration, enumeration
        prior_counts = (0, 0, 0, 0, 0)
    else:
        catalog.store_enumeration(uuid4(), enumeration)
        store, run = catalog.store_metadata, extract_metadata(captured, enumeration.interpretation)
        prior_counts = (1, 1, 0, 0, 0)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(f"""
            CREATE TRIGGER fail_run BEFORE INSERT ON {stage}_runs
            BEGIN SELECT RAISE(ABORT, 'test run insert failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="test run insert failure"):
        store(execution_id, run)
    assert _counts(path) == prior_counts
    assert catalog.get_source(captured.capture.capture_id) == captured
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DROP TRIGGER fail_run")
    assert store(execution_id, run)


def test_concurrent_enumeration_retry_creates_one_execution(catalog_case):
    path, catalog, captured, enumeration = catalog_case
    catalog.store_source(captured)
    execution_id = uuid4()
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(catalog.store_enumeration, execution_id, enumeration)
                    for _ in range(2)]
    assert sorted(attempt.result() for attempt in attempts) == [False, True]
    assert _counts(path) == (1, 1, 0, 0, 0)


def test_migrates_v1_source_rows_without_rewriting_them(tmp_path):
    path = tmp_path / "catalog.sqlite"
    captured = source(fixture())
    digest = captured.document.sha256
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        _create_source_schema(connection)
        connection.execute("INSERT INTO source_documents VALUES (?, ?)", (digest, captured.raw_bytes))
        connection.execute("INSERT INTO source_captures VALUES (?, ?, ?, ?)",
                           (str(captured.capture.capture_id), digest, captured.document.to_json(),
                            captured.capture.to_json()))
        original = connection.execute("SELECT * FROM source_captures").fetchone()
    catalog = SQLiteCatalog(path)
    assert catalog.get_source(captured.capture.capture_id) == captured
    assert catalog.store_enumeration(uuid4(), enumerate_source(captured))
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (3,)
        assert connection.execute("SELECT * FROM source_captures").fetchone() == original
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_schema_upgrade_failure_rolls_back_ddl(tmp_path, monkeypatch):
    path = tmp_path / "catalog.sqlite"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        _create_source_schema(connection)
    migrate = source_persistence.add_interpretation_schema

    def fail_after_ddl(connection):
        migrate(connection)
        raise sqlite3.OperationalError("test migration failure")

    with monkeypatch.context() as patch:
        patch.setattr(source_persistence, "add_interpretation_schema", fail_after_ddl)
        with pytest.raises(sqlite3.OperationalError, match="test migration failure"):
            SQLiteCatalog(path)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (1,)
        assert connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
                                  ).fetchall() == [("source_captures",), ("source_documents",)]
    SQLiteCatalog(path)
    assert _counts(path) == (0, 0, 0, 0, 0)
