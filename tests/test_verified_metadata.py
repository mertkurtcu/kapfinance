"""R2: verified identifiers and URLs are explicit, not inferred or authenticated."""
from dataclasses import FrozenInstanceError, replace
import json

import pytest

from kapfinance.models import (
    Evidence, EvidenceKind, ReportMetadata, ResolutionStatus, SourceLocation, SourceReportRef,
)


def evidence(field, literal, kind=EvidenceKind.AUTHORITATIVE, status=ResolutionStatus.VERIFIED):
    return Evidence(field, kind, literal, 'synthetic authority locator', status)


def metadata(**kwargs):
    return ReportMetadata(SourceReportRef('a' * 64, 0), '1', 'extractor', 'b' * 64, **kwargs)


def location(**kwargs):
    return SourceLocation('a' * 64, 'archive', 'file', 'a.xls', 'a.xls', **kwargs)


@pytest.mark.parametrize('field', ['verified_kap_id', 'verified_issuer_id'])
@pytest.mark.parametrize('literal', ['', ' ', '\t', '1 2', '\x001', 42])
def test_invalid_verified_ids(field, literal):
    with pytest.raises(ValueError):
        metadata(**{field: literal})


@pytest.mark.parametrize('field', ['verified_kap_id', 'verified_issuer_id'])
@pytest.mark.parametrize('case', ['missing', 'wrong_field', 'wrong_value', 'filename', 'observed', 'assumption', 'contradictory'])
def test_require_explicit_matching_authoritative_evidence(field, case):
    verified = evidence(field, '0042')
    examples = {'missing': (), 'wrong_field': (replace(verified, field='candidate_filename_disclosure_id'),),
                'wrong_value': (replace(verified, original_literal='42'),),
                'filename': (replace(verified, kind=EvidenceKind.FILENAME),),
                'observed': (replace(verified, resolution_status=ResolutionStatus.OBSERVED),),
                'assumption': (replace(verified, kind=EvidenceKind.EXPLICIT_ASSUMPTION),),
                'contradictory': (verified, replace(verified, original_literal='0043'))}
    with pytest.raises(ValueError, match='verification evidence'):
        metadata(**{field: '0042', 'evidence': examples[case]})
    unknown = metadata(evidence=examples[case])
    assert getattr(unknown, field) is None
    assert unknown.evidence == examples[case]


def test_preserve_raw_and_conflicting_evidence():
    items = (evidence('verified_kap_id', '0042'), evidence('verified_issuer_id', '0007'),
             evidence('verified_kap_id', '', EvidenceKind.BODY, ResolutionStatus.CONFLICT),
             evidence('verified_kap_id', '999', EvidenceKind.AUTHORITATIVE, ResolutionStatus.CONFLICT),
             evidence('candidate_filename_disclosure_id', '0043', EvidenceKind.FILENAME, ResolutionStatus.OBSERVED))
    item = metadata(verified_kap_id='0042', verified_issuer_id='0007', candidate_filename_disclosure_id='0043', evidence=items)
    assert ReportMetadata.from_json(item.to_json()) == item
    assert item.evidence == items
    assert (item.verified_kap_id, item.verified_issuer_id, item.candidate_filename_disclosure_id) == ('0042', '0007', '0043')
    obj = json.loads(item.to_json())
    obj['data']['verified_kap_id'] = '0043'
    with pytest.raises(ValueError, match='verification evidence'):
        ReportMetadata.from_json(json.dumps(obj))


@pytest.mark.parametrize('url', ['https://example.test/a%20b?q=1#section', 'http://EXAMPLE.test:8080/',
                                 'https://192.0.2.1/', 'https://[2001:db8::1]:65535/',
                                 'https://xn--rnek-4qa.test/', 'https://example.test./'])
def test_valid_urls_and_linkage(url):
    verified = evidence('verified_url', url)
    conflict = evidence('verified_url', '', EvidenceKind.BODY, ResolutionStatus.CONFLICT)
    loc = location(verified_url=url, evidence=(verified, conflict))
    assert SourceLocation.from_json(loc.to_json()) == loc
    assert loc.verified_url == url and loc.evidence == (verified, conflict)
    assert loc.location_key == location().location_key
    with pytest.raises(FrozenInstanceError):
        loc.evidence = ()
    with pytest.raises(ValueError):
        replace(loc, evidence=())


@pytest.mark.parametrize('url', ['', ' ', 'not-a-url', '//example.test/a', 'ftp://example.test',
                                 'file:///tmp/a', 'https://', 'https:///a', 'https://user@example.test',
                                 'https://example.test:0', 'https://example.test:65536', 'https://example.test:',
                                 'https://example.test:abc', 'https://example.test/a b', 'https://example.test/a\\b',
                                 'https://example.test/%xx', 'https://example.test/\n', 'https://bad..test',
                                 'https://-bad.test', 'https://bad_.test', 'https://999.1.1.1/',
                                 'https://[2001:db8::1]junk', 'https://[::1', 'https://%65xample.test',
                                 'https://example.test/ş', 'https://[fe80::1%25eth0]/',
                                 'https://example.test/[x]', 'https://example.test/#a#b'])
def test_invalid_urls_even_with_verified_evidence(url):
    with pytest.raises(ValueError):
        location(verified_url=url, evidence=(evidence('verified_url', url),))


def test_url_requires_evidence_and_unknown_preserves_conflict():
    url = 'https://example.test/a'
    verified = evidence('verified_url', url)
    for items in ((), (replace(verified, field='other'),), (replace(verified, kind=EvidenceKind.BODY),),
                  (replace(verified, resolution_status=ResolutionStatus.OBSERVED),),
                  (verified, replace(verified, original_literal='https://example.test/b'))):
        with pytest.raises(ValueError, match='verification evidence'):
            location(verified_url=url, evidence=items)
        assert location(evidence=items).verified_url is None
        assert location(evidence=items).evidence == items
    with pytest.raises(ValueError):
        location(evidence=[verified])
    obj = json.loads(location().to_json())
    obj['version'] = 1
    with pytest.raises(ValueError, match='envelope'):
        SourceLocation.from_json(json.dumps(obj))
