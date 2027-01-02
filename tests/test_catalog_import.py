"""Writable public catalog contracts with synthetic local inputs."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest

import kapfinance as kf
from kapfinance import _catalog_import, _company_catalog, _local_archive
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.metadata import extract_metadata
from test_company import balance
from test_kap_acquisition import _source
from test_statement_session import _complete
from test_wide import _q3


NAME = "TEST_0042_2025_4.xls"
ADMITTED = ("source_documents", "source_captures", "enumeration_interpretations",
            "enumeration_runs", "metadata_interpretations", "metadata_runs")


def _counts(catalog: kf.Catalog) -> tuple:
    with closing(sqlite3.connect(catalog.path)) as db:
        return tuple(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ADMITTED)


@pytest.fixture
def catalog(tmp_path: Path) -> kf.Catalog:
    return kf.Catalog.create(tmp_path / "history #1.sqlite")


def test_create_and_explicit_reopen(tmp_path: Path, catalog: kf.Catalog) -> None:
    assert {"ImportResult", "ImportItem", "CatalogWriteError"} <= set(kf.__all__)
    assert not catalog.read_only and catalog.tickers() == ()
    before = catalog.path.read_bytes()
    reader = kf.Catalog.open(catalog.path)
    assert reader.read_only
    with pytest.raises(FrozenInstanceError):
        reader.read_only = False
    for method in (reader.import_file, reader.import_directory):
        with patch("sqlite3.connect", side_effect=AssertionError), pytest.raises(kf.CatalogWriteError):
            method(tmp_path)
    assert catalog.path.read_bytes() == before
    writer = kf.Catalog.open(str(catalog.path), read_only=False)
    assert writer == catalog
    source = tmp_path / NAME
    source.write_bytes(balance())
    assert writer.import_file(str(source)).imported == 1
    assert reader.tickers() == ("TEST",)
    with pytest.raises(kf.DataUnavailableError):
        writer.company("TEST").refresh()


@pytest.mark.parametrize("existing", [b"", b"private", balance()])
def test_create_never_replaces_an_existing_file(tmp_path: Path, existing: bytes) -> None:
    target = tmp_path / NAME
    target.write_bytes(existing)
    with pytest.raises(FileExistsError):
        kf.Catalog.create(target)
    assert target.read_bytes() == existing
    with pytest.raises(kf.DataUnavailableError):
        kf.Catalog.open(target, read_only=False)
    assert target.read_bytes() == existing


def test_exclusive_publication_and_failed_creation(tmp_path: Path) -> None:
    target = tmp_path / "private.sqlite"
    with patch.object(_catalog_import, "SQLiteCatalog", side_effect=sqlite3.OperationalError("injected")):
        with pytest.raises(kf.CatalogWriteError):
            kf.Catalog.create(target)
    assert not list(tmp_path.iterdir())

    def create():
        try:
            return kf.Catalog.create(target)
        except FileExistsError:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: create(), range(2)))
    assert sum(item is not None for item in results) == 1
    assert kf.Catalog.open(target).tickers() == ()
    assert list(tmp_path.iterdir()) == [target]


def test_writer_does_not_recreate_or_upgrade(tmp_path: Path, catalog: kf.Catalog) -> None:
    with closing(sqlite3.connect(catalog.path)) as db:
        db.execute("PRAGMA user_version = 2")
    before = catalog.path.read_bytes()
    with pytest.raises(kf.DataUnavailableError):
        kf.Catalog.open(catalog.path, read_only=False)
    with pytest.raises(kf.CatalogWriteError):
        catalog.import_directory(tmp_path)
    assert catalog.path.read_bytes() == before
    catalog.path.unlink()
    with pytest.raises(kf.CatalogWriteError):
        catalog.import_file(tmp_path / NAME)
    assert not catalog.path.exists()


@pytest.mark.parametrize("bad", ["", "file:db?mode=rwc", "//host/archive", "https://host/report", None])
def test_local_paths_only(catalog: kf.Catalog, bad) -> None:
    with patch("sqlite3.connect", side_effect=AssertionError):
        for method in (kf.Catalog.create, catalog.import_file, catalog.import_directory):
            with pytest.raises(ValueError):
                method(bad)


def test_import_historical_report_and_retry_after_reopen(tmp_path: Path, catalog: kf.Catalog) -> None:
    raw = _complete()
    path = tmp_path / NAME
    path.write_bytes(raw)
    original = kf.Report.from_file(path)
    result = catalog.import_file(path)
    assert isinstance(result, kf.ImportResult) and result.discovered == result.imported == 1
    item, = result.items
    assert isinstance(item, kf.ImportItem) and item.path == path and not result.issues
    assert item.report_id == original.report_id
    saved = catalog.report(item.report_id)
    assert saved.metadata == original.metadata
    assert saved.capture_id == item.capture_id and saved.metadata_execution_id == item.metadata_execution_id
    assert saved.source_location.original_locator == str(path)
    before = catalog.path.read_bytes()
    retry = kf.Catalog.open(catalog.path, read_only=False).import_file(path)
    assert retry.unchanged == 1 and retry.imported == 0
    assert retry.items[0].capture_id == item.capture_id
    assert retry.items[0].metadata_execution_id == item.metadata_execution_id
    assert catalog.path.read_bytes() == before and path.read_bytes() == raw
    assert _counts(catalog) == (1,) * 6
    path.unlink()
    tables = catalog.company("TEST").report().statements()
    assert tables["balance_sheet"].amount.iloc[0].as_tuple() == Decimal("1234.5600").as_tuple()
    internal = SQLiteCatalog(catalog.path)
    assert internal.get_source(UUID(item.capture_id)).raw_bytes == raw
    internal.audit()


def test_versions_are_append_only_and_point_in_time(tmp_path: Path, catalog: kf.Catalog) -> None:
    path = tmp_path / NAME
    first = balance()
    path.write_bytes(first)
    old, = catalog.import_file(path).items
    company = kf.Company("test", catalog=catalog)
    revision = balance(cash="99", publication="10.02.2026 10:00:00")
    path.write_bytes(revision)
    latest, = catalog.import_file(path).items
    assert latest.status == "imported" and latest.report_id != old.report_id
    assert company.reports().report_id.tolist() == [old.report_id, latest.report_id]
    assert company.report(as_of="2026-02-06").capture_id == old.capture_id
    assert company.report().capture_id == latest.capture_id
    path.write_bytes(first)
    assert catalog.import_file(path).unchanged == 1
    assert _counts(catalog) == (2,) * 6
    assert path.read_bytes() == first


def test_distinct_locations_share_bytes_and_keep_captures(tmp_path: Path, catalog: kf.Catalog) -> None:
    raw = balance()
    for name in ("a", "b"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / NAME).write_bytes(raw)
    result = catalog.import_directory(tmp_path)
    assert result.imported == result.discovered == 2
    assert len({i.capture_id for i in result.items}) == 2
    assert len({i.report_id for i in result.items}) == 1
    assert _counts(catalog) == (1, 2, 1, 2, 1, 2)
    assert len(catalog.reports("TEST")) == 1
    assert catalog.import_directory(tmp_path).unchanged == 2
    internal = SQLiteCatalog(catalog.path)
    for item in result.items:
        stored = internal.get_source(UUID(item.capture_id))
        assert stored.location.original_locator == str(item.path) and stored.raw_bytes == raw
    internal.audit()


def test_mixed_directory_and_saved_export(tmp_path: Path, catalog: kf.Catalog) -> None:
    assert catalog.import_directory(tmp_path).discovered == 0
    child = tmp_path / "2025"
    child.mkdir()
    (tmp_path / "ignore.csv").write_bytes(balance())
    (tmp_path / "empty.xls").write_bytes(b"")
    (tmp_path / "invalid.xls").write_bytes(b"invalid")
    (tmp_path / "wrong_0055_2025_3.xls").write_bytes(balance())
    (child / NAME).write_bytes(balance())
    (child / "Te_ST-A_0043_2025_3.XLS").write_bytes(_q3(balance()))
    (child / "Bildirimler.xls").write_bytes(_source())
    result = catalog.import_directory(tmp_path)
    assert result.discovered == 6 and result.unsupported == result.imported == 3
    assert result.conflicting == result.failed == result.unchanged == 0
    assert len(result.issues) == 3 and all(item.code and item.message for item in result.issues)
    assert catalog.tickers() == ("TEST", "TE_ST-A")
    report = catalog.company("te_st-a").report()
    assert report.period == "2025-Q3" and report.candidate_disclosure_id == "0043"
    assert report.source_location.original_name == "Te_ST-A_0043_2025_3.XLS"
    assert not report.balance_sheet().empty
    web, = [item for item in result.items if item.path.name == "Bildirimler.xls"]
    assert catalog.report(web.report_id).ticker is None
    assert _counts(catalog) == (3,) * 6


@pytest.mark.parametrize("use_json", [True, False])
def test_legacy_filename_evidence_replays_unchanged(tmp_path: Path, catalog: kf.Catalog,
                                                    use_json: bool, monkeypatch) -> None:
    path = tmp_path / NAME.upper()
    path.write_bytes(balance())
    source, scan, _ = _local_archive.read_local_runs(path)
    legacy = extract_metadata(source, scan.interpretation)
    assert legacy.interpretation.report_metadata.filename_report_group is None
    internal = SQLiteCatalog(catalog.path)
    internal.store_source(source)
    internal.store_enumeration(uuid4(), scan)
    execution = uuid4()
    internal.store_metadata(execution, legacy)
    assert internal.get_metadata_run(execution)[0] == legacy
    before = catalog.path.read_bytes()
    if not use_json:
        monkeypatch.setattr(_company_catalog, "supports_json", lambda db: False)
    assert catalog.import_file(path).unchanged == 1
    assert catalog.tickers() == ("TEST",)
    pinned = catalog.company("TEST").report(period="2025-Q4")
    assert pinned.ticker == catalog.report(pinned.report_id).ticker == "TEST"
    assert pinned.metadata.filename_report_group is None
    with pytest.raises(kf.CoverageError):
        catalog.reports("TEST", period="2025-Q3")
    with pytest.raises(kf.DataUnavailableError):
        catalog.company("OTHER").report(report_id=pinned.report_id)
    assert internal.get_metadata_run(execution)[0] == legacy
    assert catalog.path.read_bytes() == before
    internal.audit()


def test_missing_and_changing_inputs_never_admitted(tmp_path: Path, catalog: kf.Catalog) -> None:
    path = tmp_path / NAME
    assert catalog.import_file(path).failed == catalog.import_directory(path).failed == 1
    path.write_bytes(balance())
    ingest = _local_archive.ingest_file

    def changed(*args, **kwargs):
        source = ingest(*args, **kwargs)
        path.write_bytes(b"changed")
        return source

    with patch.object(_local_archive, "ingest_file", changed):
        assert catalog.import_file(path).failed == 1
    assert _counts(catalog) == (0,) * 6


def test_walk_excludes_linked_directories_and_files(tmp_path: Path, catalog: kf.Catalog) -> None:
    directory = tmp_path / "linked"
    directory.mkdir()
    files = [directory / NAME, tmp_path / NAME]
    for path in files:
        path.write_bytes(balance())
    excluded = {path.lstat().st_ino for path in (directory, files[1])}
    with patch.object(_catalog_import, "_linked", lambda info: info.st_ino in excluded), \
            patch.object(_catalog_import, "read_local_runs", side_effect=AssertionError):
        assert catalog.import_directory(tmp_path).discovered == 0


def test_distinct_filenames_never_hide_competing_interpretations(tmp_path: Path, catalog: kf.Catalog) -> None:
    for name in (NAME, "OTHER_0042_2025_4.xls"):
        (tmp_path / name).write_bytes(balance())
    result = catalog.import_directory(tmp_path)
    assert result.imported == 2 and catalog.tickers() == ("OTHER", "TEST")
    assert result.items[0].report_id == result.items[1].report_id
    with pytest.raises(kf.AmbiguousDataError):
        catalog.report(result.items[0].report_id)
    assert catalog.import_directory(tmp_path).unchanged == 2


def test_concurrent_retries_use_one_execution(tmp_path: Path, catalog: kf.Catalog) -> None:
    path = tmp_path / NAME
    path.write_bytes(balance())
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(catalog.import_file, (path, path)))
    assert sorted(r.items[0].status for r in results) == ["imported", "unchanged"]
    assert len({r.items[0].metadata_execution_id for r in results}) == 1
    assert _counts(catalog) == (1,) * 6


@pytest.mark.parametrize("stage", ["enumeration_runs", "metadata_runs"])
def test_sql_failure_rolls_back_all_stages_then_continues(tmp_path: Path, catalog: kf.Catalog, stage: str) -> None:
    path = tmp_path / NAME
    path.write_bytes(balance())
    (tmp_path / "ZZ_0022_2025_4.xls").write_bytes(balance(cash="99"))
    with closing(sqlite3.connect(catalog.path)) as db:
        db.execute(f"""CREATE TRIGGER injected BEFORE INSERT ON {stage}
                       WHEN instr(NEW.payload, 'TEST_0042') > 0
                       BEGIN SELECT RAISE(ABORT, 'injected'); END""")
    result = catalog.import_directory(tmp_path)
    assert result.failed == result.imported == 1
    assert result.issues[0].path == path and "injected" in result.issues[0].message
    assert catalog.tickers() == ("ZZ",) and _counts(catalog) == (1,) * 6
    with closing(sqlite3.connect(catalog.path)) as db:
        db.execute("DROP TRIGGER injected")
    retry = catalog.import_directory(tmp_path)
    assert retry.unchanged == retry.imported == 1
    assert _counts(catalog) == (2,) * 6


def test_interruption_never_exposes_partial_report(tmp_path: Path, catalog: kf.Catalog) -> None:
    path = tmp_path / NAME
    path.write_bytes(balance())

    def interrupt(*args):
        assert catalog.tickers() == ()
        raise KeyboardInterrupt

    with patch.object(SQLiteCatalog, "_store_metadata", interrupt), pytest.raises(KeyboardInterrupt):
        catalog.import_file(path)
    assert _counts(catalog) == (0,) * 6
    assert catalog.import_file(path).imported == 1


@pytest.mark.parametrize("stage", ["enumeration", "metadata"])
def test_execution_collision_preserves_exact_rejected_evidence(tmp_path: Path, catalog: kf.Catalog,
                                                               stage: str) -> None:
    path = tmp_path / NAME
    path.write_bytes(balance())
    admitted, = catalog.import_file(path).items
    with closing(sqlite3.connect(catalog.path)) as db:
        collision = UUID(db.execute(f"SELECT execution_id FROM {stage}_runs").fetchone()[0])
    raw = balance(cash="77")
    path.write_bytes(raw)
    ids = [collision, uuid4()] if stage == "enumeration" else [uuid4(), collision]
    with patch.object(_catalog_import, "uuid4", side_effect=ids):
        result = catalog.import_file(path)
    assert result.conflicting == 1 and result.issues[0].code == "execution_collision"
    assert _counts(catalog) == (1,) * 6
    assert catalog.company("TEST").report().report_id == admitted.report_id
    internal = SQLiteCatalog(catalog.path)
    rejected, = internal.get_source_conflicts(UUID(result.issues[0].capture_id))
    assert rejected.raw_bytes == raw
    conflict, = internal.get_conflicts(collision)
    assert conflict.stage == stage and conflict.established_json and conflict.incoming_json
    internal.audit()
    assert catalog.import_file(path).imported == 1


def test_damaged_bytes_are_never_unchanged(tmp_path: Path, catalog: kf.Catalog) -> None:
    path = tmp_path / NAME
    path.write_bytes(balance())
    assert catalog.import_file(path).imported == 1
    with closing(sqlite3.connect(catalog.path)) as db, db:
        db.execute("DROP TRIGGER source_documents_no_update")
        db.execute("UPDATE source_documents SET raw_bytes = ?", (b"bad",))
    result = catalog.import_file(path)
    assert result.failed == 1 and result.unchanged == 0
    assert result.issues[0].code == "CatalogIntegrityError"
    assert _counts(catalog) == (1,) * 6
