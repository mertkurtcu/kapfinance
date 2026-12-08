"""Explicit source-attempt failures and diagnostic validation."""
from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest

from kapfinance.diagnostics import Diagnostic, IssueCode, SourceIngestionError
from kapfinance.models import SourceDocument
from kapfinance.source import ingest_file


def test_missing_source_has_no_successful_capture(tmp_path, monkeypatch):
    path = tmp_path / "missing.xls"
    def forbidden(*args, **kwargs):
        raise AssertionError("Do not fabricate a document on read failure")
    monkeypatch.setattr(SourceDocument, "from_bytes", forbidden)
    attempted = uuid4()
    with pytest.raises(SourceIngestionError) as error:
        ingest_file(path, source_namespace="local", capture_id=attempted)
    issue = error.value.diagnostic
    assert issue.code is IssueCode.SOURCE_NOT_FOUND
    assert issue.original_locator == str(path)
    assert issue.source_namespace == "local" and issue.capture_id == attempted
    assert isinstance(error.value.__cause__, FileNotFoundError)
    assert not hasattr(issue, "document_sha256")


def test_unreadable_source_retains_original_exception(tmp_path, monkeypatch):
    path = tmp_path / "file.xls"
    path.write_bytes(b"abc")
    def denied(*args, **kwargs):
        raise PermissionError("synthetic denial")
    monkeypatch.setattr("builtins.open", denied)
    with pytest.raises(SourceIngestionError) as error:
        ingest_file(path, source_namespace="local")
    assert error.value.diagnostic.code is IssueCode.SOURCE_READ_FAILED
    assert error.value.diagnostic.original_locator == str(path)
    assert error.value.diagnostic.capture_id is None
    assert isinstance(error.value.__cause__, PermissionError)


def test_directory_is_not_a_source(tmp_path):
    with pytest.raises(SourceIngestionError) as error:
        ingest_file(tmp_path, source_namespace="local")
    assert error.value.diagnostic.code is IssueCode.SOURCE_READ_FAILED


@pytest.mark.parametrize("path", [None, 42, b"file.xls", "", "\x00file.xls"])
def test_invalid_paths(path):
    with pytest.raises(SourceIngestionError) as error:
        ingest_file(path, source_namespace="local")
    assert error.value.diagnostic.code is IssueCode.INVALID_ARGUMENT


def test_programming_errors_propagate(tmp_path, monkeypatch):
    path = tmp_path / "file.xls"
    path.touch()
    def bug(*args, **kwargs):
        raise RuntimeError("unexpected implementation bug")
    monkeypatch.setattr("builtins.open", bug)
    with pytest.raises(RuntimeError, match="implementation bug"):
        ingest_file(path, source_namespace="local")


@pytest.mark.parametrize("fields", [{"code": "EMPTY_SOURCE"}, {"message": ""},
                                     {"source_namespace": []}, {"original_locator": {}},
                                     {"capture_id": "uuid"}])
def test_diagnostic_requires_immutable_typed_fields(fields):
    base = dict(code=IssueCode.EMPTY_SOURCE, message="empty")
    base.update(fields)
    with pytest.raises(ValueError):
        Diagnostic(**base)


def test_diagnostic_immutability():
    item = Diagnostic(IssueCode.EMPTY_SOURCE, "empty", "local", "file.xls", uuid4())
    with pytest.raises(FrozenInstanceError):
        item.code = IssueCode.SOURCE_NOT_FOUND


@pytest.mark.parametrize("path", [r"\\server\share\file.xls", "//server/share/file.xls",
                                  "https://example.test/file.xls", r"\\?\C:\file.xls"])
def test_obvious_remote_or_device_path_rejected_before_stat(monkeypatch, path):
    def forbidden(*args, **kwargs):
        raise AssertionError("No filesystem access for remote/device locators")
    # Scope the monkeypatch because pytest itself uses os.stat.
    with monkeypatch.context() as patch:
        patch.setattr("kapfinance.source.os.stat", forbidden)
        with pytest.raises(SourceIngestionError) as error:
            ingest_file(path, source_namespace="local")
    assert error.value.diagnostic.code is IssueCode.INVALID_ARGUMENT
    assert error.value.diagnostic.original_locator == path
