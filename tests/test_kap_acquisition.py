"""Deterministic tests for public KAP acquisition and catalog-backed queries."""

from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from email.message import Message
from hashlib import sha256
from io import BytesIO
import sqlite3
from urllib.error import HTTPError, URLError
from uuid import UUID

import pytest

import kapfinance as kf
from kapfinance import _kap_cache, _kap_public as public, metadata
from kapfinance._catalog import CatalogIntegrityError, SQLiteSourceCatalog
from kapfinance._catalog_interpretations import SQLiteCatalog
from kapfinance.enumeration import FAMILIES, Family, ParserProfile, _FINANCE_ROLES

from test_banking_balance_sheet import _report as bank_report, _row as bank_row
from test_banking_income_and_off_balance_sheet import _duration_report
from test_company import admit, balance, cash_report, cash_row, equity_report, income_report, income_row, _cumulative
from test_insurance_statement import _report as insurance_report
from test_metadata_resolution import duration, instant


PROFILE = public.BASE + "/tr/sirket-bilgileri/ozet/42-synthetic"
MEMBER = "f" * 32
SEARCH = public.BASE + f"/tr/bildirim-sorgu-sonuc?member={MEMBER}&disclosureClass=FR"
NOW = datetime(2026, 2, 12, tzinfo=timezone.utc)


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
    return _web_export(reports, FAMILIES[Family.GENERAL])


def _web_export(reports, roles):
    template = reports[0]
    header_offset = template.index(b'<table class="financial-header-table">')
    header = template[:header_offset].replace(b"</head>", b"<style> body { text-align: left; } </style></head>")
    parts = [header]
    for raw, role in zip(reports, roles):
        marker = raw.index(f'<table class="financial-table tbl_{role}">'.encode())
        start = raw.rindex(b'<table class="financial-header-table">', 0, marker)
        next_header = raw.find(b'<table class="financial-header-table">', marker)
        end = raw.index(b"</body>") if next_header < 0 else next_header
        parts.extend((b"<div>", raw[start:end], b"</div><br><br>",
                      b'<div style="margin: 10px 0; text-align: center; font-weight: bold;">---</div><br><br>'))
    return b"".join(parts) + b"</body></html>"


def _listing(issuer, items, *, end="12-02-2026"):
    rows = []
    for identifier, day, subject in items:
        fields = [f'<input name="notification-checkbox" id="{identifier}">', "",
                  f"<div>{day}.02.2026</div><div>10:20</div>", "TEST", issuer + f"<span>{subject}</span>",
                  "FR", subject, "", "", "2025", "Yıllık", ""]
        rows.append('<tr id="notification1">' + "".join(f"<td>{field}</td>" for field in fields) + "</tr>")
    return (f"<span><strong>Başlangıç Tarihi:</strong> 12-02-2025 </span>"
            f"<span><strong>Bitiş Tarihi:</strong> {end} </span>"
            "<table>" + "".join(rows) + "</table>").encode()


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
    clock = [NOW.timestamp()]

    def fetch(url):
        calls.append(url)
        clock[0] += 0.25
        return responses[url]

    monkeypatch.setattr(public, "get", fetch)
    monkeypatch.setattr(_kap_cache, "time", lambda: clock[0])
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
        saved = getattr(offline, method)(standardized=True)
        assert frame.equals(saved)
        assert frame.attrs["kap_coverage"] == "latest_public_listing"
        assert saved.attrs["kap_coverage"] == "offline_snapshot"
    assert frames[0].equals(kf.Company("TEST").balance_sheet(standardized=True))
    assert len(calls) == 5


def _switch_profile(monkeypatch, version):
    """Change the profile identity while retaining native parsing in routine tests."""
    profile = replace(ParserProfile.current(), lxml_version=version)
    monkeypatch.setattr(ParserProfile, "current", lambda: profile)


@pytest.mark.parametrize(("before", "after", "offline"), [
    ((6, 0, 2, 0), (6, 2, 1, 0), False),
    ((6, 2, 1, 0), (6, 0, 2, 0), True),
], ids=["upgrade-fresh-cache", "downgrade-offline"])
def test_cache_replays_compatible_parser_profiles(tmp_path, monkeypatch, kap, before, after, offline):
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite3"
    _switch_profile(monkeypatch, before)
    company = kf.Company("TEST", cache_path=path)
    methods = ("balance_sheet", "income_statement", "cash_flow", "equity_statement")
    original = [getattr(company, method)(standardized=True) for method in methods]
    report = original[0].report_id.iloc[0]
    execution = UUID(original[0].metadata_execution_id.iloc[0])
    catalog = SQLiteCatalog(path)
    assert catalog.replay_execution("metadata", execution) == "VERIFIED"
    saved_bytes = path.read_bytes()

    _switch_profile(monkeypatch, after)
    assert catalog.replay_execution("metadata", execution) == "PROFILE_UNAVAILABLE"
    replay = kf.Company("TEST", cache_path=path, offline=offline)
    for method, expected in zip(methods, original):
        read = getattr(replay, method)
        assert read(standardized=True).equals(expected)
        assert read(report_id=report, standardized=True).equals(expected)
    assert path.read_bytes() == saved_bytes
    assert len(calls) == 5


def test_cache_rejects_changed_statement_mapping_on_profile_replay(tmp_path, monkeypatch, kap):
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite3"
    company = kf.Company("TEST", cache_path=path)
    company.balance_sheet()
    saved_bytes = path.read_bytes()
    _switch_profile(monkeypatch, (0, 0, 0, 0))
    resolve = metadata._Resolution.report

    def changed_mapping(resolution, *args):
        result = resolve(resolution, *args)
        statement = result.statements[0]
        span = replace(statement.header_span, span_sha256="a" * 64)
        return replace(result, statements=(replace(statement, header_span=span), *result.statements[1:]))

    monkeypatch.setattr(metadata._Resolution, "report", changed_mapping)
    with pytest.raises(kf.UnsupportedStatementError, match="Physical statement mapping changed"):
        company.balance_sheet()
    assert path.read_bytes() == saved_bytes
    assert len(calls) == 5


def test_cache_reports_corrupt_bytes_even_when_profile_is_unavailable(tmp_path, monkeypatch, kap):
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite3"
    prior = kf.Company("TEST", cache_path=path).balance_sheet()
    report = prior.report_id.iloc[0]
    _switch_profile(monkeypatch, (0, 0, 0, 0))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER source_documents_no_update")
        raw, = db.execute("SELECT raw_bytes FROM source_documents").fetchone()
        db.execute("UPDATE source_documents SET raw_bytes = ?", (b"!" + raw[1:],))

    with pytest.raises(kf.DataUnavailableError, match="Invalid stored source") as error:
        kf.Company("TEST", cache_path=path, offline=True).balance_sheet(report_id=report)
    assert isinstance(error.value.__cause__, CatalogIntegrityError)
    assert len(calls) == 5


def test_explicit_catalog_requires_recorded_profile(tmp_path, monkeypatch, kap):
    _, calls, _ = kap
    path = tmp_path / "catalog.sqlite3"
    admit(SQLiteCatalog(path), balance())
    saved_bytes = path.read_bytes()
    _switch_profile(monkeypatch, (0, 0, 0, 0))
    with pytest.raises(kf.UnsupportedStatementError, match="recorded parser profile is unavailable"):
        kf.Company("TEST", catalog=path).balance_sheet()
    assert path.read_bytes() == saved_bytes
    assert not calls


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
    assert company.balance_sheet(report_id=first.report_id, as_of="2026-02-06").report_id.iloc[0] == first.report_id
    version = company.balance_sheet().report_id.iloc[0]
    responses[_export("44")] = public.Response(b"<html>bad replacement</html>", "Bildirimler.xls")
    with pytest.raises(kf.UnsupportedStatementError, match="44"):
        company.refresh()
    offline = kf.Company("TEST", cache_path=tmp_path / "cache.sqlite3", offline=True)
    with pytest.raises(kf.DataUnavailableError, match="verified against the saved discovery"):
        offline.balance_sheet()
    assert offline.balance_sheet(report_id=version).amount.iloc[0] == Decimal(99)
    responses[_export("44")] = public.Response(_source("80", "10.02.2026 10:20:30"), "Bildirimler.xls")
    company.refresh()
    assert company.balance_sheet().amount.iloc[0] == Decimal(80)
    assert company.balance_sheet(report_id=version).amount.iloc[0] == Decimal(99)
    assert calls.count(public.DIRECTORY) == 4


@pytest.mark.parametrize("filters", [{"as_of": "2026-02-10"}, {"filing": "first"}, {"filing": "all"}])
def test_public_listing_cannot_claim_history(tmp_path, kap, filters):
    _, calls, _ = kap
    with pytest.raises(kf.DataUnavailableError, match="cannot establish complete filing history"):
        kf.Company("TEST", cache_path=tmp_path / "cache.sqlite3").balance_sheet(**filters)
    assert not calls


@pytest.mark.parametrize("method", ("balance_sheet", "income_statement", "cash_flow", "equity_statement"))
def test_date_range_cannot_return_only_latest_listed_quarter(tmp_path, kap, method):
    _, calls, _ = kap
    read = getattr(kf.Company("TEST", cache_path=tmp_path / "cache.sqlite3"), method)
    with pytest.raises(kf.CoverageError) as error:
        read(start="2025-01-01", end="2025-12-31")
    assert error.value.coverage == kf.PeriodCoverage(
        ("2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4"),
        ("2025-Q4",), ("2025-Q1", "2025-Q2", "2025-Q3"), ("2025-Q1", "2025-Q2", "2025-Q3"),
    )
    with pytest.raises(kf.CoverageError) as old_quarter:
        read(period="2025-Q3")
    assert old_quarter.value.coverage.unsupported == ("2025-Q3",)
    assert calls == [public.DIRECTORY, PROFILE, SEARCH]


def test_quarter_limit_fails_without_downloading_a_subset(tmp_path, kap):
    responses, calls, issuer = kap
    responses[SEARCH] = public.Response(_listing(issuer, [(str(n), "06", "Finansal Rapor") for n in range(5)]))
    with pytest.raises(kf.DataUnavailableError, match="5 financial disclosures.*limited to 4"):
        kf.Company("TEST", cache_path=tmp_path / "cache.sqlite3").balance_sheet()
    assert calls == [public.DIRECTORY, PROFILE, SEARCH]


@pytest.mark.parametrize("changed", ["stale", "omitted"])
def test_refresh_does_not_replace_valid_discovery_with_incomplete_results(tmp_path, kap, changed):
    responses, _, issuer = kap
    path = tmp_path / "cache.sqlite3"
    company = kf.Company("TEST", cache_path=path)
    prior = company.balance_sheet()
    new_id, end, message = ("42", "01-02-2026", "stale") if changed == "stale" else ("44", "12-02-2026", "omit")
    responses[SEARCH] = public.Response(_listing(issuer, [(new_id, "06", "Finansal Rapor")], end=end))
    with pytest.raises(kf.DataUnavailableError, match=message):
        company.refresh()
    with pytest.raises(kf.DataUnavailableError, match=message):
        company.balance_sheet()
    assert prior.equals(kf.Company("TEST", cache_path=path, offline=True).balance_sheet())


def test_expired_discovery_network_error_is_visible_and_local_mode_never_fetches(tmp_path, monkeypatch, kap):
    _, calls, _ = kap
    path = tmp_path / "cache.sqlite3"
    company = kf.Company("TEST", cache_path=path)
    company.balance_sheet()
    monkeypatch.setattr(_kap_cache, "time", lambda: NOW.timestamp() + _kap_cache._FRESH_SECONDS + 10)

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
    monkeypatch.setattr(public, "_BACKOFF_UNTIL", 0)
    with pytest.raises(kf.DataUnavailableError, match=message):
        public.get(public.DIRECTORY)
    assert calls == [(public.DIRECTORY, public._TIMEOUT)] * attempts
    if getattr(failure, "code", None) == 429:
        with pytest.raises(kf.DataUnavailableError, match="requested a pause"):
            public.get(SEARCH)
        assert len(calls) == 1


@pytest.mark.parametrize(("length", "payload", "message"), [
    ("4", b"abc", "truncated"),
    ("8388609", b"", "byte limit"),
])
def test_transport_rejects_incomplete_or_oversized_source(monkeypatch, length, payload, message):
    class Stream(BytesIO):
        status = 200
        headers = Message()

    Stream.headers["Content-Length"] = length

    class Opener:
        def open(self, request, *, timeout):
            return Stream(payload)

    monkeypatch.setattr(public, "build_opener", lambda _: Opener())
    monkeypatch.setattr(public, "sleep", lambda _: None)
    monkeypatch.setattr(public, "_NEXT_REQUEST", 0)
    monkeypatch.setattr(public, "_BACKOFF_UNTIL", 0)
    with pytest.raises(kf.DataUnavailableError, match=message):
        public.get(_export("42"))


@pytest.mark.parametrize("family", [Family.BANKS, Family.INSURANCE, Family.FINANCE])
def test_sector_company_roundtrip(tmp_path, kap, family):
    headers = _cumulative("31.12.2025", "31.12.2024")
    if family is Family.INSURANCE:
        roles = FAMILIES[family]
        reports = [insurance_report(role, income_row(3, "Account", ("1", ""), role=role), headers=columns)
                   for role, columns in zip(roles, ([instant(), instant("31.12.2024", previous=True)], headers, headers))]
        reports.append(equity_report(family))
    else:
        roles = FAMILIES[Family.BANKS]
        balance_role, off_balance, *income_roles, _ = roles
        reports = [bank_report(bank_row("1", "", "3", "4", "5", "6", role=role), role=role)
                   for role in (balance_role, off_balance)]
        reports += [_duration_report(income_row(3, "Account", ("1", ""), role=role), headers=headers, role=role)
                    for role in income_roles]
        reports.append(equity_report(Family.BANKS))
    raw = _web_export(reports, roles)
    if family is Family.FINANCE:
        for bank, finance in zip(roles, _FINANCE_ROLES):
            raw = raw.replace(bank.encode(), finance.encode())
    responses, calls, _ = kap
    responses[_export("42")] = public.Response(raw, "Bildirimler.xls")
    path = tmp_path / "sector.sqlite3"
    company = kf.Company("TEST", cache_path=path)
    offline = kf.Company("TEST", cache_path=path, offline=True)
    for method in ("balance_sheet", "income_statement", "cash_flow", "equity_statement"):
        frame = getattr(company, method)(standardized=True)
        assert not frame.empty
        assert set(frame.publication_date) == {date(2026, 2, 6)}
        assert "mapping_status" in frame
        assert getattr(offline, method)(standardized=True).equals(frame)
    assert len(calls) == 5
