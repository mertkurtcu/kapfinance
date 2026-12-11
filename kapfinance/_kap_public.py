"""Low-volume access to KAP's public disclosure pages and linked Excel export."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from http.client import HTTPException
import re
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from lxml import html
from lxml.etree import ParserError

from .company import DataUnavailableError


BASE = "https://www.kap.org.tr"
DIRECTORY = BASE + "/tr/bist-sirketler"
_TIMEOUT = 25
_MAX_BYTES = 8_388_608
_PACE = Lock()
_NEXT_REQUEST = 0.0
_PERIODS = {"3 Aylık": 1, "6 Aylık": 2, "9 Aylık": 3, "Yıllık": 4, "12 Aylık": 4}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class Response:
    body: bytes
    filename: str | None = None


def get(url: str) -> Response:
    """Read an unencoded KAP response within byte and time budgets."""
    global _NEXT_REQUEST
    if urlsplit(url).netloc != urlsplit(BASE).netloc or not url.startswith(BASE + "/"):
        raise DataUnavailableError("Expected a public HTTPS KAP URL")
    request = Request(url, headers={"User-Agent": "kapfinance (single-company financial reports)",
                                    "Accept-Encoding": "identity"})
    opener = build_opener(_NoRedirect())
    for attempt in range(2):
        with _PACE:
            sleep(max(0.0, _NEXT_REQUEST - monotonic()))
            _NEXT_REQUEST = monotonic() + 1.0
        try:
            deadline = monotonic() + _TIMEOUT
            with opener.open(request, timeout=_TIMEOUT) as response:
                if response.status != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
                    raise DataUnavailableError(f"KAP returned an unexpected response for {url}")
                chunks = bytearray()
                while monotonic() < deadline:
                    block = response.read1(65536)
                    if not block:
                        break
                    chunks.extend(block)
                    if len(chunks) > _MAX_BYTES:
                        raise DataUnavailableError(f"KAP response exceeds the byte limit for {url}")
                if monotonic() >= deadline:
                    raise TimeoutError("KAP response exceeded the read deadline")
                length = response.headers.get("Content-Length")
                if not chunks or (length is not None and length != str(len(chunks))):
                    raise HTTPException("empty or truncated response")
                return Response(bytes(chunks), response.headers.get_filename())
        except HTTPError as exc:
            exc.close()
            if attempt or exc.code not in (408, 500, 502, 503, 504) or exc.headers.get("Retry-After"):
                raise DataUnavailableError(f"KAP returned HTTP {exc.code} for {url}") from exc
        except (URLError, OSError, HTTPException) as exc:
            if attempt:
                raise DataUnavailableError(f"Cannot retrieve KAP data from {url}: {exc}") from exc
        sleep(1)
    raise AssertionError("HTTP attempts exhausted")


def _document(raw: bytes):
    try:
        return html.fromstring(raw.decode("utf-8"), parser=html.HTMLParser(no_network=True))
    except (UnicodeError, ValueError, ParserError) as exc:
        raise DataUnavailableError("KAP returned invalid public HTML") from exc


def _text(element) -> str:
    return " ".join(" ".join(element.itertext()).split())


def issuer_page(raw: bytes, ticker: str) -> str:
    """Identify one BIST member by an exact ticker token in the public directory."""
    matches = {a.get("href") for a in _document(raw).xpath("//tr/td[1]//a[@href]")
               if re.fullmatch(r"/tr/sirket-bilgileri/ozet/[0-9]+-[\w-]+", a.get("href"))
               and ticker in _text(a).split()}
    if len(matches) != 1:
        raise DataUnavailableError(f"Expected one public KAP directory match for {ticker}")
    return urljoin(BASE, matches.pop())


def financial_search(raw: bytes) -> str:
    """Read the member ID from links published on the member's profile."""
    matches = set()
    for href in _document(raw).xpath("//a/@href"):
        path = re.fullmatch(re.escape(BASE) + r"/tr/api/batch-news/file-by-year/([0-9a-f]{32})/[0-9]{4}", href)
        if path:
            matches.add(path[1])
    if len(matches) != 1:
        raise DataUnavailableError("KAP company page did not identify one member for financial discovery")
    return BASE + "/tr/bildirim-sorgu-sonuc?" + urlencode(
        {"member": matches.pop(), "disclosureClass": "FR"})


@dataclass(frozen=True)
class Disclosure:
    identifier: str
    issuer: str
    year: int
    quarter: int
    published: datetime

    def __post_init__(self) -> None:
        if (not isinstance(self.identifier, str) or not re.fullmatch(r"[0-9]+", self.identifier)
                or not isinstance(self.issuer, str) or not self.issuer.strip()
                or type(self.year) is not int or not 1 <= self.year <= 9999
                or type(self.quarter) is not int or not 1 <= self.quarter <= 4
                or type(self.published) is not datetime or self.published.tzinfo is not None):
            raise ValueError("Invalid KAP disclosure metadata")

    @property
    def period(self) -> str:
        return f"{self.year:04d}-Q{self.quarter}"

    @property
    def url(self) -> str:
        return f"{BASE}/en/Bildirim/{self.identifier}"


def disclosures(raw: bytes, ticker: str) -> list[Disclosure]:
    """Read financial-report IDs and publication minutes from visible results."""
    found = {}
    for row in _document(raw).xpath('//tr[starts-with(@id, "notification")]'):
        if len(row) != 12 or any(cell.tag != "td" for cell in row):
            raise DataUnavailableError("KAP financial query returned an unfamiliar row layout")
        if (_text(row[5]) != "FR" or not re.fullmatch(r"Finansal Rapor(?: \([^()]+\))?", _text(row[6]))
                or ticker not in _text(row[3]).split()):
            continue
        ids = row[0].xpath('.//input[@name="notification-checkbox"]/@id')
        names = " ".join((row[4].text or "").split())
        year, period = _text(row[9]), _text(row[10])
        try:
            published = datetime.strptime(_text(row[2]), "%d.%m.%Y %H:%M")
            if len(ids) != 1 or not re.fullmatch(r"[0-9]{4}", year):
                raise ValueError
            record = Disclosure(str(ids[0]), names, int(year), _PERIODS[period], published)
            if found.setdefault(record.identifier, record) != record:
                raise ValueError
        except (ValueError, KeyError) as exc:
            raise DataUnavailableError("KAP returned incomplete or competing financial disclosure metadata") from exc
    if not found:
        raise DataUnavailableError(f"No financial reports for {ticker} in the public KAP results")
    return list(found.values())


def excel_export(raw: bytes, disclosure: Disclosure) -> str:
    """Find the English Excel link on the exact disclosure page."""
    expected = f"{BASE}/en/api/notification/export/excel/{disclosure.identifier}"
    if expected not in {urljoin(BASE, href) for href in _document(raw).xpath("//a/@href")}:
        raise DataUnavailableError(f"KAP disclosure {disclosure.identifier} has no verified Excel link")
    return expected
