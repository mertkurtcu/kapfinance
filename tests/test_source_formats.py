"""Synthetic byte signatures; no original report data."""
from dataclasses import FrozenInstanceError, replace
import hashlib
import json

import pytest

from kapfinance.formats import (BOM, EnumerationRecordError, FormatObservation,
                                FormatStatus, Signature, observe_format)


@pytest.mark.parametrize("raw,signature,bom", [
    (b"", Signature.EMPTY, BOM.NONE),
    (b"<HTML>", Signature.HTML_PREFIX, BOM.NONE),
    (b" \n<html>", Signature.HTML_PREFIX, BOM.NONE),
    (b"<!DOCTYPE html>", Signature.HTML_PREFIX, BOM.NONE),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", Signature.OLE_MAGIC, BOM.NONE),
    (b"PK\x03\x04", Signature.ZIP_MAGIC, BOM.NONE),
    (b"PK\x05\x06", Signature.ZIP_MAGIC, BOM.NONE),
    (b"<?xml version='1.0'?>", Signature.XML_PREFIX, BOM.NONE),
    (b"text", Signature.OTHER_TEXT, BOM.NONE),
    (b"\xff\x80\x00", Signature.UNKNOWN, BOM.NONE),
    (b"\xef\xbb\xbf<html>", Signature.HTML_PREFIX, BOM.UTF8),
    (b"\xff\xfe\x00\x00x", Signature.OTHER_TEXT, BOM.UTF32_LE),
    (b"\x00\x00\xfe\xffx", Signature.OTHER_TEXT, BOM.UTF32_BE),
    (b"\xff\xfex", Signature.OTHER_TEXT, BOM.UTF16_LE),
    (b"\xfe\xffx", Signature.OTHER_TEXT, BOM.UTF16_BE),
    (b"+/v8", Signature.OTHER_TEXT, BOM.OTHER),
], ids=["empty", "html", "whitespace", "doctype", "ole", "zip", "empty-zip",
        "xml", "text", "unknown", "utf8-bom", "utf32le", "utf32be", "utf16le",
        "utf16be", "other-bom"])
def test_signatures(raw, signature, bom):
    observed = observe_format(raw)
    assert observed.signature is signature
    assert observed.bom is bom
    assert observed.size_bytes == len(raw)
    assert observed.document_sha256 == hashlib.sha256(raw).hexdigest()
    assert observed.format_status is not FormatStatus.CONFIRMED_HTML
    assert observed.selected_encoding is None
    assert FormatObservation.from_json(observed.to_json()) == observed


@pytest.mark.parametrize("raw", [bytearray(b"x"), memoryview(b"x"), "x", None],
                         ids=["bytearray", "view", "str", "none"])
def test_requires_bytes(raw):
    with pytest.raises(EnumerationRecordError):
        observe_format(raw)


def test_signature_observation_frozen():
    record = observe_format(b"<html>")
    with pytest.raises(FrozenInstanceError):
        record.size_bytes = 1
    with pytest.raises(EnumerationRecordError):
        replace(record, size_bytes=True)
    with pytest.raises(EnumerationRecordError):
        replace(record, document_sha256="A" * 64)
    with pytest.raises(EnumerationRecordError):
        replace(record, format_status=FormatStatus.CONFIRMED_HTML)
    with pytest.raises(EnumerationRecordError):
        replace(record, encoding_declarations=["utf-8"])


@pytest.mark.parametrize("field,value", [("version", True), ("version", 2),
                                       ("type", "Other"), ("unexpected", 1)],
                         ids=["bool-version", "future-version", "wrong-type", "extra"])
def test_strict_format_envelope(field, value):
    payload = json.loads(observe_format(b"<html>").to_json())
    payload[field] = value
    with pytest.raises(EnumerationRecordError):
        FormatObservation.from_json(json.dumps(payload))


def test_duplicate_and_nonfinite_json():
    record = observe_format(b"text")
    for bad in (record.to_json().replace('"version":1', '"version":1,"version":1'),
                record.to_json().replace('"size_bytes":4', '"size_bytes":NaN'),
                record.to_json().replace('"size_bytes":4', '"size_bytes":4.0')):
        with pytest.raises(EnumerationRecordError):
            FormatObservation.from_json(bad)


def test_conflicting_bom_container_signature():
    result = observe_format(b'\xef\xbb\xbfPK\x03\x04')
    assert result.signature is Signature.CONFLICT
    assert result.format_status is FormatStatus.AMBIGUOUS
    assert result.selected_encoding is None
