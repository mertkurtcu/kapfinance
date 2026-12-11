"""Deterministic tests for public KAP acquisition and catalog-backed queries."""

from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from urllib.error import HTTPError, URLError
from uuid import UUID

import pytest

import kapfinance as kf
from kapfinance import _kap_cache, _kap_public as public
from kapfinance._catalog import SQLiteSourceCatalog
from kapfinance.enumeration import Family

from test_company import balance, cash_report, cash_row, equity_report, income_report, income_row, _cumulative
from test_metadata_resolution import duration


PROFILE = public.BASE + "/tr/sirket-bilgileri/ozet/42-synthetic"
MEMBER = "f" * 32
SEARCH = public.BASE + f"/tr/bildirim-sorgu-sonuc?member={MEMBER}&disclosureClass=FR"


def _filing(identifier):
    return public.BASE + f"/en/Bildirim/{identifier}"


def _export(identifier):
    return public.BASE + f"/en/api/notification/export/excel/{identifier}"


def _source(amount="1.234,5600", publication="06.02.2026 10:20:30"):
    reports = (
        balance(cash=amount, publication=publication),
        income_report(income_row(15, "Revenue", ("1", "2")), headers=_cumulative("31.12.2025", "31.12.2024")),
        cash_report(cash_row(2, "Cash", "1", "2"),
                    dates=[duration("01.01.2025", "31.12.2025"),
                           duration("01.01.2024", "31.12.2024", previous=True)]),
        equity_report(Family.GENERAL),
    )
    role_prefixes = (b"210015", b"310003", b"520003", b"610000")
    template = reports[0]
    header_offset = template.index(b'<table class="financial-header-table">')
    header = template[:header_offset].replace(b"</head>", b"<style> body { text-align: left; } </style></head>")
    parts = [header]
    for raw, role in zip(reports, role_prefixes):
        marker = raw.index(b'<table class="financial-table tbl_general_role_' + role)
        start = raw.rindex(b'<table class="financial-header-table">', 0, marker)
        next_header = raw.find(b'<table class="financial-header-table">', marker)
        end = raw.index(b"</body>") if next_header < 0 else next_header
        parts.extend((b"<div>", raw[start:end], b"</div><br><br>",
                      b'<div style="margin: 10px 0; text-align: center; font-weight: bold;">---</div><br><br>'))
    return b"".join(parts) + b"</body></html>"


def _listing(issuer, items):
    rows = []
    for identifier, day, subject in items:
        fields = [f'<input name="notification-checkbox" id="{identifier}">', "",
                  f"<div>{day}.02.2026</div><div>10:20</div>", "TEST", issuer + f"<span>{subject}</span>",
                  "FR", subject, "", "", "2025", "Yıllık", ""]
        rows.append('<tr id="notification1">' + "".join(f"<td>{field}</td>" for field in fields) + "</tr>")
    return ("<table>" + "".join(rows) + "</table>").encode()


@pytest.fixture
def kap(monkeypatch):
    from lxml import html
    raw = _source()
    issuer = " ".join(html.fromstring(raw.decode()).xpath("//h1")[0].text_content().split())
    responses = {
        public.DIRECTORY: public.Response(
            b'<table><tr><td><a href="/tr/sirket-bilgileri/ozet/42-synthetic">TEST</a></td></tr></table>'),
        PROFILE: public.Response(f'<a href="{public.BASE}/tr/api/batch-news/file-by-year/{MEMBER}/2025">2025</a>'.encode()),
        SEARCH: public.Response(_listing(issuer, [("42", "06", "Finansal Rapor"),
                                                 ("43", "06", "Faaliyet Raporu")])),
        _filing("42"): public.Response(f'<a href="{_export("42")}">Excel</a>'.encode()),
        _export("42"): public.Response(raw, "Bildirimler.xls"),
    }
    calls = []

    def fetch(url):
        calls.append(url)
        return responses[url]

    monkeypatch.setattr(public, "get", fetch)
    monkeypatch.delenv("KAPFINANCE_CATALOG", raising=False)
    return responses, calls, issuer


def test_company_acquires_only_one_source_and_replays_all_four_statements(tmp_path, monkeypatch, kap):
    responses, calls, _ = kap
    path = tmp_path / "cache.sqlite3"
    monkeypatch.setenv("KAPFINANCE_CACHE", str(path))
    company = kf.Company("test")
    assert not path.exists()
    methods = ("balance_sheet", "income_statement", "cash_flow", "equity_statement")
    frames = [getattr(company, method)(standardized=True) for method in methods]
    assert calls == [public.DIRECTORY, PROFILE, SEARCH, _filing("42"), _export("42")]
    assert all(not frame.empty for frame in frames)
    assert frames[0].amount.tolist() == [Decimal("1234.5600"), Decimal(0), None]
    row = frames[0].iloc[0]
    assert row.publication_date == date(2026, 2, 6)
    assert (row.filing_year, row.filing_quarter) == (2025, 4)
    source = SQLiteSourceCatalog(path, read_only=True).get_source(UUID(row.capture_id))
    assert source.raw_bytes == responses[_export("42")].body
    assert row.document_sha256 == sha256(source.raw_bytes).hexdigest()
    assert source.location.original_name == "Bildirimler.xls"
    assert source.location.verified_url == _export("42")
    offline = kf.Company("TEST", offline=True)
    for method, frame in zip(methods, frames):
        assert frame.equals(getattr(offline, method)(standardized=True))
    assert frames[0].equals(kf.Company("TEST").balance_sheet(standardized=True))
    assert len(calls) == 5


def test_refresh_preserves_versions_and_never_falls_back_on_a_bad_current_export(tmp_path, kap):
    responses, calls, issuer = kap
    company = kf.Company("TEST", cache_path=tmp_path / "cache.sqlite3")
    first = company.balance_sheet().iloc[0]
    responses[SEARCH] = public.Response(_listing(issuer, [("44", "10", "Finansal Rapor"),
                                                         ("42", "06", "Finansal Rapor")]))
    responses[_filing("44")] = public.Response(f'<a href="{_export("44")}">Excel</a>'.encode())
    responses[_export("44")] = public.Response(b"<html>bad export</html>", "Bildirimler.xls")
    with pytest.raises(kf.UnsupportedStatementError, match="44"):
        company.refresh()
    with pytest.raises(kf.UnsupportedStatementError, match="44"):
        company.balance_sheet()
    responses[_export("44")] = public.Response(_source("99", "10.02.2026 10:20:30"), "Bildirimler.xls")
    assert company.balance_sheet().amount.iloc[0] == Decimal(99)
    assert company.balance_sheet(filing="all").report_id.nunique() == 2
    assert company.balance_sheet(as_of="2026-02-06").report_id.iloc[0] == first.report_id
    version = company.balance_sheet().report_id.iloc[0]
    responses[_export("44")] = public.Response(_source("80", "10.02.2026 10:20:30"), "Bildirimler.xls")
    company.refresh()
    assert company.balance_sheet().amount.iloc[0] == Decimal(80)
    assert company.balance_sheet(report_id=version).amount.iloc[0] == Decimal(99)
    with pytest.raises(kf.AmbiguousDataError, match="ambiguous publication history"):
        company.balance_sheet(as_of="2026-02-10")
    assert calls.count(public.DIRECTORY) == 1


def test_expired_discovery_network_error_is_visible_and_local_mode_never_fetches(tmp_path, monkeypatch, kap):
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite3"
    clock = [100_000.0]
    monkeypatch.setattr(_kap_cache, "time", lambda: clock[0])
    company = kf.Company("TEST", cache_path=path)
    company.balance_sheet()
    clock[0] += _kap_cache._FRESH_SECONDS + 1

    def unavailable(url):
        raise kf.DataUnavailableError(f"Unavailable: {url}")

    monkeypatch.setattr(public, "get", unavailable)
    with pytest.raises(kf.DataUnavailableError, match="Unavailable"):
        company.balance_sheet()
    assert not kf.Company("TEST", cache_path=path, offline=True).balance_sheet().empty
    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(kf.DataUnavailableError):
        kf.Company("TEST", cache_path=missing, offline=True).balance_sheet()
    assert not missing.exists()
    assert len(calls) == 5


@pytest.mark.parametrize(("failure", "attempts", "message"), [
    (URLError("timeout"), 2, "Cannot retrieve"),
    (HTTPError(public.DIRECTORY, 503, "Unavailable", {}, BytesIO()), 2, "HTTP 503"),
    (HTTPError(public.DIRECTORY, 429, "Limited", {"Retry-After": "30"}, BytesIO()), 1, "HTTP 429"),
    (HTTPError(public.DIRECTORY, 403, "Forbidden", {}, BytesIO()), 1, "HTTP 403"),
])
def test_bounded_network_failures(monkeypatch, failure, attempts, message):
    calls = []

    class Opener:
        def open(self, request, *, timeout):
            calls.append((request.full_url, timeout))
            raise failure

    monkeypatch.setattr(public, "build_opener", lambda _: Opener())
    monkeypatch.setattr(public, "sleep", lambda _: None)
    monkeypatch.setattr(public, "_NEXT_REQUEST", 0)
    with pytest.raises(kf.DataUnavailableError, match=message):
        public.get(public.DIRECTORY)
    assert calls == [(public.DIRECTORY, public._TIMEOUT)] * attempts
