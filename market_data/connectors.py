"""Provider-neutral market data connector framework.

Rules enforced here (spec §8):
* No scraping of sites whose terms prohibit automated collection and no bypassing of access controls.
* Damodaran datasets are published for public download, so the connector fetches the published
  files directly (current and dated archive vintages) and parses them with market_data.damodaran.
* FBIL, RBI DBIE, Nifty Indices and NSE/BSE are reached ONLY through an endpoint the user is
  authorised or licensed to use (vendor/licensed feed, internal data service, official API). The
  endpoint, response format and field mapping are configured in .env, and every fetch requires
  an explicit licence confirmation. Their official manual-download files are parsed by the import
  workflow (market_data.importers) as the fallback.
* Every fetch has a timeout, retries with backoff, rate-limit handling and a response cache.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd

from config import settings
from market_data import damodaran


class ConnectorUnavailable(RuntimeError):
    pass


@dataclass
class HealthStatus:
    source_id: str
    status: str  # available | not_configured | licence_unconfirmed | error
    message: str
    checked_at: datetime


@dataclass
class FetchResult:
    source_id: str
    url: str
    retrieved_at: datetime
    sha256: str
    last_modified: str | None
    records: list[dict] = field(default_factory=list)  # observation records (importer format)
    series: dict[str, pd.Series] = field(default_factory=dict)
    publication_date: date | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class SourceInfo:
    source_id: str
    provider: str
    source_name: str
    url: str
    access_method: str
    licence_note: str
    data_items: str


SOURCE_CATALOGUE: list[SourceInfo] = [
    SourceInfo("FBIL", "Financial Benchmarks India Pvt Ltd", "FBIL G-Sec / benchmark rates",
               "https://www.fbil.org.in/", "Authorised feed adapter (configured endpoint) or official file import",
               "Verify FBIL terms; redistribution may be restricted.", "Government security yields"),
    SourceInfo("RBI_DBIE", "Reserve Bank of India", "RBI Database on Indian Economy",
               "https://data.rbi.org.in/", "Authorised feed adapter or official file import",
               "Official statistics; cite source and retrieval date.", "Yields, macro, FX"),
    SourceInfo("NIFTY", "NSE Indices Ltd", "Nifty Indices historical data",
               "https://www.niftyindices.com/reports/historical-data",
               "Licensed data subscription via feed adapter, or manual download + file import",
               "Site terms prohibit automated collection without written consent.", "Index price / TRI history"),
    SourceInfo("NSE", "National Stock Exchange of India", "NSE market data", "https://www.nseindia.com/",
               "Licensed data feed via feed adapter, or manual download + file import",
               "Exchange data licensing required for automated access.", "Security prices, disclosures"),
    SourceInfo("BSE", "BSE Ltd", "BSE market data", "https://www.bseindia.com/",
               "Licensed data feed via feed adapter, or manual download + file import",
               "Exchange data licensing required.", "Security prices, disclosures"),
    SourceInfo("DAMODARAN", "Prof. A. Damodaran (NYU Stern)", "Damodaran Online datasets",
               "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html",
               "Connector: direct download of published dataset files (current and archived vintages)",
               damodaran.LICENCE_NOTE, "Country ERP/CRP, historical returns, industry betas"),
    SourceInfo("MANUAL", "User provided", "Manual / file import", "", "CSV/XLSX upload with provenance",
               "User confirms they are authorised to use the data.", "Any parameter"),
    SourceInfo("SYNTHETIC", "PRANYAValuAI demo", "Synthetic demonstration data (NOT LIVE)", "",
               "Bundled sample file", "Illustrative only – never use for a real engagement.", "All demo inputs"),
]


# --------------------------------------------------------------------------- HTTP base
class BaseConnector:
    source_id = "BASE"
    user_agent = "PRANYAValuAI/2.0 (valuation research tool)"
    min_interval_seconds = 1.0
    _last_call: dict[str, float] = {}

    def _cache_path(self, url: str):
        return settings.CACHE_DIR / f"{self.source_id}_{hashlib.sha1(url.encode()).hexdigest()}.json"

    def _throttle(self) -> None:
        last = BaseConnector._last_call.get(self.source_id, 0.0)
        wait = self.min_interval_seconds - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
        BaseConnector._last_call[self.source_id] = time.monotonic()

    def _request(self, url: str, *, headers: dict | None = None, method: str = "GET", use_cache: bool = True,
                 retries: int = 2) -> tuple[bytes, dict]:
        cp = self._cache_path(url)
        if use_cache and method == "GET" and cp.exists():
            meta = json.loads(cp.read_text())
            if datetime.fromisoformat(meta["ts"]) > datetime.now() - timedelta(hours=settings.CONNECTOR_CACHE_HOURS):
                return bytes.fromhex(meta["body"]), meta.get("headers", {})
        hdrs = {"User-Agent": self.user_agent, **(headers or {})}
        last_err: Exception | None = None
        for attempt in range(retries + 1):
            self._throttle()
            try:
                req = urllib.request.Request(url, headers=hdrs, method=method)
                with urllib.request.urlopen(req, timeout=settings.CONNECTOR_TIMEOUT_SECONDS) as resp:
                    body = resp.read()
                    rh = {k: v for k, v in resp.headers.items()}
                if use_cache and method == "GET":
                    cp.write_text(json.dumps({"ts": datetime.now().isoformat(), "body": body.hex(), "headers": rh}))
                return body, rh
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    last_err = ConnectorUnavailable("Rate limited by provider (HTTP 429)")
                    time.sleep(min(2 ** (attempt + 1), 8))
                    continue
                if e.code in (401, 403):
                    raise ConnectorUnavailable(f"{self.source_id}: access denied (HTTP {e.code}) – check credentials/licence") from e
                if e.code == 404:
                    raise ConnectorUnavailable(f"{self.source_id}: not found (HTTP 404) {url}") from e
                last_err = e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_err = e
            time.sleep(min(2 ** attempt, 4))
        raise ConnectorUnavailable(f"{self.source_id} unavailable: {last_err}")

    def health_check(self) -> HealthStatus:  # pragma: no cover - overridden
        raise NotImplementedError


# --------------------------------------------------------------------------- Damodaran (public datasets)
class DamodaranConnector(BaseConnector):
    source_id = "DAMODARAN"
    min_interval_seconds = 1.5  # be polite to the academic host

    def __init__(self) -> None:
        self.current_page = os.getenv("PRANYA_DAMODARAN_CURRENT_PAGE",
                                      "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html")
        self.archive_page = os.getenv("PRANYA_DAMODARAN_ARCHIVE_PAGE",
                                      "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/dataarchived.html")

    def health_check(self) -> HealthStatus:
        now = datetime.now().replace(microsecond=0)
        try:
            self._request(self.current_page, use_cache=False, retries=0)
            return HealthStatus(self.source_id, "available", "Dataset index reachable (public download)", now)
        except ConnectorUnavailable as e:
            return HealthStatus(self.source_id, "error", str(e), now)

    def list_files(self, kind: str) -> list[dict]:
        """Discover published files of a kind on the current and archive index pages."""
        pattern = re.compile(damodaran.FILE_PATTERNS[kind], re.I)
        files: dict[str, dict] = {}
        for label, page in (("current", self.current_page), ("archive", self.archive_page)):
            try:
                html, _ = self._request(page)
            except ConnectorUnavailable as e:
                if label == "current":
                    raise
                files["__archive_error__"] = {"name": "archive unavailable", "url": "", "page": str(e)}
                continue
            for href in re.findall(r'href="([^"]+\.xlsx?)"', html.decode("latin-1"), re.I):
                url = urllib.parse.urljoin(page, href)
                name = url.rsplit("/", 1)[-1]
                if pattern.search(name) and url not in files:
                    files[url] = {"name": name, "url": url, "page": label}
        return [f for k, f in files.items() if not k.startswith("__")]

    def fetch(self, kind: str, url: str, **parse_kw) -> FetchResult:
        if not url.lower().startswith(("https://pages.stern.nyu.edu/", "https://www.stern.nyu.edu/")) \
                and not os.getenv("PRANYA_DAMODARAN_ALLOW_OTHER_HOSTS"):
            raise ConnectorUnavailable("Damodaran connector only downloads from the published NYU Stern dataset host")
        body, headers = self._request(url)
        parsed = damodaran.PARSERS[kind](body, **parse_kw)
        return FetchResult(self.source_id, url, datetime.now().replace(microsecond=0),
                           hashlib.sha256(body).hexdigest(), headers.get("Last-Modified"), parsed.records,
                           parsed.series, parsed.publication_date, parsed.notes)


# --------------------------------------------------------------------------- authorised / licensed feeds
FEED_SOURCES = {"FBIL": "FBIL", "RBI_DBIE": "RBI", "NIFTY": "NIFTY", "NSE": "NSE", "BSE": "BSE"}


class AuthorisedFeedConnector(BaseConnector):
    """Generic adapter for an endpoint the user is entitled to use (licensed vendor, exchange or
    official API, or an internal data service).

    .env keys (prefix PRANYA_<P>_ where <P> is FBIL, RBI, NIFTY, NSE or BSE):
      ENDPOINT        URL; may contain {start}, {end} (YYYY-MM-DD) and {symbol} placeholders
      FORMAT          csv | json                      (default csv)
      RECORDS_PATH    dotted path to the record list in JSON (e.g. data.rows)
      DATE_FIELD      date column/key                 (default date)
      VALUE_FIELD     value column/key                (default value)
      DATE_FORMAT     strptime format; blank = auto (day-first)
      KIND            observation | series            (default observation)
      PARAMETER       e.g. risk_free_rate (observations)
      UNIT            percent | decimal | bps | level (default percent)
      INSTRUMENT, TENOR, CURRENCY, MARKET             metadata recorded with each value
      AUTH_HEADER     e.g. "Authorization: Bearer <token>" or "x-api-key: <key>"
      LICENCE_CONFIRMED  must be "yes" – confirms you are licensed/authorised for automated access
    """

    def __init__(self, source_id: str) -> None:
        if source_id not in FEED_SOURCES:
            raise ValueError(f"Unknown feed source {source_id}")
        self.source_id = source_id
        p = f"PRANYA_{FEED_SOURCES[source_id]}_"
        g = lambda k, d="": os.getenv(p + k, d).strip()  # noqa: E731
        self.endpoint = g("ENDPOINT")
        self.fmt = g("FORMAT", "csv").lower()
        self.records_path = g("RECORDS_PATH")
        self.date_field = g("DATE_FIELD", "date")
        self.value_field = g("VALUE_FIELD", "value")
        self.date_format = g("DATE_FORMAT")
        self.kind = g("KIND", "observation").lower()
        self.parameter = g("PARAMETER", "risk_free_rate")
        self.unit = g("UNIT", "percent")
        self.instrument, self.tenor = g("INSTRUMENT"), g("TENOR")
        self.currency, self.market = g("CURRENCY", "INR"), g("MARKET", "India")
        self.auth_header = g("AUTH_HEADER")
        self.licence_confirmed = g("LICENCE_CONFIRMED").lower() == "yes"

    @property
    def configured(self) -> bool:
        return bool(self.endpoint)

    def describe(self) -> dict:
        """Configuration summary safe to display (never includes credentials)."""
        host = urllib.parse.urlparse(self.endpoint).netloc if self.endpoint else ""
        return {"source": self.source_id, "endpoint_host": host, "format": self.fmt, "kind": self.kind,
                "parameter": self.parameter if self.kind == "observation" else None, "unit": self.unit,
                "auth": "configured" if self.auth_header else "none", "licence_confirmed": self.licence_confirmed}

    def _headers(self) -> dict:
        if not self.auth_header or ":" not in self.auth_header:
            return {}
        k, v = self.auth_header.split(":", 1)
        return {k.strip(): v.strip()}

    def health_check(self) -> HealthStatus:
        now = datetime.now().replace(microsecond=0)
        if not self.configured:
            return HealthStatus(self.source_id, "not_configured",
                                f"No authorised endpoint (PRANYA_{FEED_SOURCES[self.source_id]}_ENDPOINT). "
                                "Use official file import.", now)
        if not self.licence_confirmed:
            return HealthStatus(self.source_id, "licence_unconfirmed",
                                f"Set PRANYA_{FEED_SOURCES[self.source_id]}_LICENCE_CONFIRMED=yes once you have "
                                "confirmed you are authorised for automated access.", now)
        try:
            url = self._url(date.today() - timedelta(days=7), date.today(), "")
            self._request(url, headers=self._headers(), use_cache=False, retries=0)
            return HealthStatus(self.source_id, "available", "Endpoint reachable", now)
        except ConnectorUnavailable as e:
            return HealthStatus(self.source_id, "error", str(e), now)

    def _url(self, start: date, end: date, symbol: str) -> str:
        return (self.endpoint.replace("{start}", start.isoformat()).replace("{end}", end.isoformat())
                .replace("{symbol}", urllib.parse.quote(symbol)))

    def _rows(self, body: bytes) -> list[dict]:
        if self.fmt == "json":
            data = json.loads(body.decode("utf-8-sig"))
            for part in [p for p in self.records_path.split(".") if p]:
                data = data[part] if isinstance(data, dict) else data[int(part)]
            if not isinstance(data, list):
                raise ConnectorUnavailable("JSON records path does not point to a list")
            return data
        text = body.decode("utf-8-sig")
        return [{(k or "").strip(): v for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]

    def fetch(self, start: date, end: date, symbol: str = "") -> FetchResult:
        if not self.configured:
            raise ConnectorUnavailable(f"{self.source_id} feed is not configured – use official file import")
        if not self.licence_confirmed:
            raise ConnectorUnavailable(f"{self.source_id}: automated access not confirmed as licensed/authorised")
        url = self._url(start, end, symbol)
        body, headers = self._request(url, headers=self._headers())
        rows = self._rows(body)
        dates, values, bad = [], [], 0
        for r in rows:
            d, v = r.get(self.date_field), r.get(self.value_field)
            try:
                ds = str(d).strip()
                if self.date_format:
                    dd = datetime.strptime(ds, self.date_format).date()
                elif re.match(r"^\d{4}-\d{2}-\d{2}", ds):
                    dd = date.fromisoformat(ds[:10])
                else:
                    dd = pd.to_datetime(ds, dayfirst=True).date()
                vv = float(str(v).replace(",", "").strip())
            except (TypeError, ValueError):
                bad += 1
                continue
            if start <= dd <= end:
                dates.append(dd)
                values.append(vv)
        res = FetchResult(self.source_id, url, datetime.now().replace(microsecond=0),
                          hashlib.sha256(body).hexdigest(), headers.get("Last-Modified"))
        if bad:
            res.notes.append(f"{bad} record(s) with unparseable date/value skipped (not filled)")
        if not dates:
            res.notes.append("No records in the requested date range")
        if self.kind == "series":
            res.series[symbol or self.instrument or self.source_id] = pd.Series(values, index=pd.to_datetime(dates)).sort_index()
        else:
            res.records = [{"parameter": self.parameter, "value": v, "unit": self.unit, "currency": self.currency,
                            "instrument": self.instrument or None, "tenor": self.tenor or None, "market": self.market,
                            "observation_date": d, "publication_date": d,
                            "methodology": f"Fetched from authorised {self.source_id} feed"}
                           for d, v in zip(dates, values)]
        return res


CONNECTORS = {"DAMODARAN": DamodaranConnector, **{k: (lambda k=k: AuthorisedFeedConnector(k)) for k in FEED_SOURCES}}


def get_connector(source_id: str):
    return CONNECTORS[source_id]()


def health_check_all() -> list[HealthStatus]:
    return [get_connector(k).health_check() for k in CONNECTORS]
