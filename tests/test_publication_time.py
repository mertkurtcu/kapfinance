"""R3: structural UTC consistency with explicit, offline timezone rules."""
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
import json
from zoneinfo import ZoneInfo

import pytest

from kapfinance.models import (
    PublicationTimeResolution, ReportMetadata, SourceReportRef, TimezoneProvenance,
)

LOCAL = datetime(2024, 5, 1, 12)


def metadata(**kwargs):
    return ReportMetadata(SourceReportRef('a' * 64, 0), '1', 'extractor', 'b' * 64, **kwargs)


def with_resolution(resolution, **kwargs):
    return metadata(publication_local=resolution.local, publication_timezone=resolution.timezone_name,
                    publication_timezone_provenance=TimezoneProvenance.VERIFIED,
                    publication_time_resolution=resolution, **kwargs)


@pytest.mark.parametrize('label,seconds', [('UTC', 0), ('UTC+03:00', 10800), ('UTC-05:30', -19800),
                                           ('UTC+23:59', 86340), ('UTC-23:59', -86340)])
def test_fixed_offset_conversion(label, seconds):
    resolution = PublicationTimeResolution.from_fixed_offset(LOCAL, label)
    utc = (LOCAL - timedelta(seconds=seconds)).replace(tzinfo=timezone.utc)
    item = with_resolution(resolution, publication_utc=utc)
    assert resolution.possible_offsets_seconds == (seconds,)
    assert resolution.unique_utc == utc
    assert ReportMetadata.from_json(item.to_json()) == item
    assert PublicationTimeResolution.from_json(resolution.to_json()) == resolution
    assert replace(item, publication_timezone_provenance=TimezoneProvenance.ASSUMED).interpretation_fingerprint != item.interpretation_fingerprint
    with pytest.raises(FrozenInstanceError):
        resolution.possible_offsets_seconds = ()
    with pytest.raises(ValueError, match='contradicts'):
        replace(item, publication_utc=utc + timedelta(seconds=1))


@pytest.mark.parametrize('label', ['UTC+24:00', 'UTC+03:60', 'UTC-00:00', 'UTC+3:00', '', '/Europe/Istanbul', '../zone', 'Europe//Istanbul'])
def test_invalid_zone_labels(label):
    with pytest.raises(ValueError):
        metadata(publication_timezone=label, publication_timezone_provenance=TimezoneProvenance.ASSUMED)


@pytest.mark.parametrize('offsets', [(86400,), (-86400,), (True,), (1.5,), [0], (0, 0), (1, 0), (0, 1, 2)])
def test_invalid_offsets(offsets):
    with pytest.raises(ValueError):
        PublicationTimeResolution(LOCAL, 'Test/Zone', offsets, 'explicit rules')


def test_contradictions_and_missing_provenance():
    resolution = PublicationTimeResolution.from_zoneinfo(LOCAL, ZoneInfo('Europe/Istanbul'), rules_source='test tzdb')
    utc = datetime(2024, 5, 1, 9, tzinfo=timezone.utc)
    item = with_resolution(resolution, publication_utc=utc)
    assert item.publication_utc == utc
    for changes in ({'publication_utc': datetime(2025, 5, 1, 9, tzinfo=timezone.utc)},
                    {'publication_utc': utc + timedelta(hours=1)}, {'publication_utc': utc.replace(tzinfo=None)},
                    {'publication_utc': utc.astimezone(timezone(timedelta(hours=1)))},
                    {'publication_timezone_provenance': None}, {'publication_time_resolution': None},
                    {'publication_timezone': 'Europe/London'}, {'publication_local': LOCAL + timedelta(days=1)},
                    {'publication_local': None}, {'publication_timezone': None},
                    {'publication_local': LOCAL.replace(fold=1)}):
        with pytest.raises(ValueError):
            replace(item, **changes)
    with pytest.raises(ValueError, match='contradict'):
        PublicationTimeResolution(LOCAL, 'UTC+03:00', (7200,), 'fixed')
    with pytest.raises(ValueError, match='resolution'):
        metadata(publication_local=LOCAL, publication_timezone='Europe/Istanbul',
                 publication_timezone_provenance=TimezoneProvenance.VERIFIED, publication_utc=utc)


@pytest.mark.parametrize('local,offsets', [(datetime(2024, 11, 3, 1, 30), (-18000, -14400)),
                                           (datetime(2024, 3, 10, 2, 30), ()),
                                           (datetime(2024, 3, 10, 3, 30), (-14400,))])
def test_dst_ambiguity_and_nonexistence(local, offsets):
    resolution = PublicationTimeResolution.from_zoneinfo(local, ZoneInfo('America/New_York'), rules_source='test tzdb')
    assert resolution.possible_offsets_seconds == offsets
    item = with_resolution(resolution, publication_raw=local.isoformat())
    assert ReportMetadata.from_json(item.to_json()) == item
    assert item.publication_utc is None
    if len(offsets) != 1:
        assert resolution.unique_utc is None
        for offset in offsets or (-18000, -14400):
            with pytest.raises(ValueError, match='Ambiguous or nonexistent'):
                replace(item, publication_utc=(local - timedelta(seconds=offset)).replace(tzinfo=timezone.utc))
    else:
        assert replace(item, publication_utc=resolution.unique_utc).publication_utc == resolution.unique_utc


def test_unknown_and_explicit_unavailable_rules():
    unknown = metadata(publication_raw='', publication_local=LOCAL)
    assert unknown.publication_timezone is unknown.publication_utc is unknown.publication_time_resolution is None
    unresolved = replace(unknown, publication_timezone='Unknown/Unloaded', publication_timezone_provenance=TimezoneProvenance.ASSUMED)
    assert unresolved.publication_utc is None
    # A supplied resolution is a caller attestation, not a lookup of a zone key.
    external = PublicationTimeResolution(LOCAL, 'Unknown/Unloaded', (10800,), 'caller supplied rule snapshot')
    assert with_resolution(external, publication_utc=external.unique_utc).publication_utc == external.unique_utc
    with pytest.raises(ValueError):
        PublicationTimeResolution.from_fixed_offset(LOCAL, 'Unknown/Unloaded')
    with pytest.raises(ValueError):
        PublicationTimeResolution.from_zoneinfo(LOCAL, timezone.utc, rules_source='not ZoneInfo')
    with pytest.raises(ValueError):
        PublicationTimeResolution(LOCAL, 'Test/Zone', (0,), '')
    with pytest.raises(ValueError):
        PublicationTimeResolution.from_fixed_offset(datetime.min, 'UTC+01:00')


def test_nested_resolution_tamper():
    resolution = PublicationTimeResolution.from_fixed_offset(LOCAL, 'UTC+03:00')
    item = with_resolution(resolution, publication_utc=resolution.unique_utc)
    obj = json.loads(item.to_json())
    obj['data']['publication_time_resolution']['rules_source'] = 'changed'
    with pytest.raises(ValueError, match='Interpretation fingerprint'):
        ReportMetadata.from_json(json.dumps(obj))
    obj = json.loads(item.to_json())
    obj['data']['publication_utc'] = '2025-05-01T09:00:00+00:00'
    with pytest.raises(ValueError, match='contradicts'):
        ReportMetadata.from_json(json.dumps(obj))
