"""Connector tests: Damodaran parsers (offline fixtures mirroring the published layouts), the
authorised-feed adapter against a local HTTP server, official-export parsing and licence gating.

Live network tests against the real Damodaran host run only with PRANYA_NETWORK_TESTS=1.
"""
import http.server
import io
import json
import os
import threading
from datetime import date, datetime

import pandas as pd
import pytest
from openpyxl import Workbook

from market_data import connectors, damodaran, importers


# --------------------------------------------------------------------------- fixtures
def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


CTRY = _xlsx({"Explanation and FAQ": [["Country Risk Premiums"]], "ERPs by country": [
    ["Country and Equity Risk Premiums"], ["Date of update:", datetime(2025, 1, 1)],
    ["Enter the current risk premium", None, None, None, 0.0433], [], [], [], [],
    ["Country", "Region", "Moody's rating", "Rating-based Default Spread", "Total Equity Risk Premium",
     "Country Risk Premium", "Sovereign CDS"],
    ["Germany", "W. Europe", "Aaa", 0.0, 0.0433, 0.0, None],
    ["India", "Asia", "Baa3", 0.0193, 0.0726, 0.0293, 0.0068]]})
HIST = _xlsx({"Returns by year": [
    ["Customized"], [], ["nan", "Annual Returns on Investment"],
    ["Year", "S&P 500 (includes dividends)", "US Small cap", "3-month T.Bill", "US T. Bond (10-year)"],
    [2022, -0.1804, -0.2, 0.0202, -0.1783], [2023, 0.2606, 0.18, 0.0507, 0.0388], [2024, 0.2488, 0.1, 0.0497, -0.0164],
    ["* note"]]})
BETA = _xlsx({"Industry Averages": [
    ["Date updated:", datetime(2025, 1, 6)], ["Created by:", "x"], [],
    ["Industry Name", "Number of firms", "Beta ", "D/E Ratio", "Effective Tax rate", "Unlevered beta",
     "Cash/Firm value", "Unlevered beta corrected for cash"],
    ["Auto Parts", 120, 0.95, 0.12, 0.24, 0.88, 0.02, 0.90], ["Total Market", 3000, 1.0, 0.2, 0.2, 0.86, 0.05, 0.9]]})


# --------------------------------------------------------------------------- Damodaran parsers
def test_parse_country_risk():
    p = damodaran.parse_country_risk(CTRY, "India")
    assert p.publication_date == date(2025, 1, 1)
    erp = {(r["parameter"], r["market"]): r for r in p.records}
    assert erp[("erp", "India")]["value"] == 0.0726 and erp[("erp", "India")]["includes_country_risk"] is True
    assert erp[("country_risk_premium", "India")]["value"] == 0.0293
    assert erp[("erp", "Mature market")]["value"] == pytest.approx(0.0433)
    assert erp[("erp", "Mature market")]["includes_country_risk"] is False
    assert all(r["currency"] == "USD" for r in p.records)
    with pytest.raises(damodaran.DamodaranParseError):
        damodaran.parse_country_risk(CTRY, "Atlantis")


def test_parse_historical_returns():
    p = damodaran.parse_historical_returns(HIST)
    assert list(p.series["sp500_total_return"].index) == [2022, 2023, 2024]
    assert p.series["tbond_10y_return"][2023] == 0.0388
    assert p.series["tbill_3m_return"][2024] == 0.0497
    assert p.publication_date == date(2025, 1, 1)


def test_parse_industry_betas():
    p = damodaran.parse_industry_betas(BETA, "India")
    assert p.publication_date == date(2025, 1, 6)
    ap = next(r for r in p.records if r["instrument"] == "Auto Parts")
    assert ap["value"] == 0.88 and "levered beta 0.9500" in ap["methodology"]


def test_parser_rejects_wrong_file():
    with pytest.raises(damodaran.DamodaranParseError):
        damodaran.parse_country_risk(BETA)


def test_file_patterns_exclude_total_beta():
    import re
    pat = re.compile(damodaran.FILE_PATTERNS["industry_betas"], re.I)
    assert pat.search("betaIndia.xls") and pat.search("betas.xls")
    assert not pat.search("totalbetaIndia.xls")
    assert damodaran.region_from_filename("betaIndia.xls") == "India"


def test_damodaran_connector_refuses_other_hosts():
    with pytest.raises(connectors.ConnectorUnavailable):
        connectors.DamodaranConnector().fetch("country_risk", "https://example.com/ctryprem.xlsx")


def test_damodaran_import_service_and_valuation_date_flag(fresh_db):
    from services import market
    from services.core import current_user
    u = current_user(fresh_db)
    out = market.import_damodaran(fresh_db, u, "country_risk", content=CTRY, filename="ctryprem24.xlsx")
    assert out["observations"] == 3
    erp = market.observations_frame(fresh_db, "erp")
    assert set(erp["source_id"].tolist() if "source_id" in erp else []) <= {"DAMODARAN"}
    flags = market.post_valuation_date_flags(erp, date(2024, 12, 31))
    assert flags.all()  # Jan-2025 vintage is after a Dec-2024 valuation date -> flagged
    assert not market.post_valuation_date_flags(erp, date(2025, 3, 31)).any()
    hist = market.import_damodaran(fresh_db, u, "historical_returns", content=HIST, filename="histretSP.xls")
    assert len(hist["series"]) == 3
    ds = market.datasets(fresh_db, "annual_return")
    assert any("S&P 500" in d.name and d.return_type == "total_return" and d.currency == "USD" for d in ds)
    s = market.annual_series(fresh_db, ds[0].id)
    assert list(s.index) == [2022, 2023, 2024]


# --------------------------------------------------------------------------- authorised feed adapter
class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        if self.headers.get("x-api-key") != "secret":
            self.send_response(403)
            self.end_headers()
            return
        if self.path.startswith("/csv"):
            body = ("Date ,Yield\n27-03-2025,6.62\n28-03-2025,6.61\nbad,row\n02-04-2025,6.55\n").encode()
            ctype = "text/csv"
        else:
            body = json.dumps({"data": {"rows": [{"d": "2025-03-27", "v": "22,500.5"},
                                                 {"d": "2025-03-28", "v": "22,610.0"}]}}).encode()
            ctype = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def feed_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _env(monkeypatch, prefix, **kv):
    for k, v in kv.items():
        monkeypatch.setenv(f"PRANYA_{prefix}_{k}", v)


def test_feed_not_configured_and_licence_gate(monkeypatch, feed_server):
    for k in ("ENDPOINT", "LICENCE_CONFIRMED"):
        monkeypatch.delenv(f"PRANYA_FBIL_{k}", raising=False)
    assert connectors.AuthorisedFeedConnector("FBIL").health_check().status == "not_configured"
    _env(monkeypatch, "FBIL", ENDPOINT=f"{feed_server}/csv?from={{start}}")
    c = connectors.AuthorisedFeedConnector("FBIL")
    assert c.health_check().status == "licence_unconfirmed"
    with pytest.raises(connectors.ConnectorUnavailable):
        c.fetch(date(2025, 3, 1), date(2025, 3, 31))


def test_feed_csv_observations(monkeypatch, feed_server, tmp_path):
    monkeypatch.setattr("config.settings.CACHE_DIR", tmp_path)
    _env(monkeypatch, "FBIL", ENDPOINT=f"{feed_server}/csv?from={{start}}&to={{end}}", FORMAT="csv",
         DATE_FIELD="Date", VALUE_FIELD="Yield", PARAMETER="risk_free_rate", UNIT="percent",
         INSTRUMENT="GS10", TENOR="10Y", AUTH_HEADER="x-api-key: secret", LICENCE_CONFIRMED="yes")
    c = connectors.AuthorisedFeedConnector("FBIL")
    assert c.health_check().status == "available"
    assert "secret" not in json.dumps(c.describe())
    res = c.fetch(date(2025, 3, 1), date(2025, 3, 31))
    assert [(r["observation_date"], r["value"]) for r in res.records] == [(date(2025, 3, 27), 6.62),
                                                                       (date(2025, 3, 28), 6.61)]
    assert res.notes and "skipped" in res.notes[0]  # bad row reported, not filled; April row out of range
    assert res.sha256 and res.url.startswith(feed_server)


def test_feed_json_series_and_bad_credentials(monkeypatch, feed_server, tmp_path):
    monkeypatch.setattr("config.settings.CACHE_DIR", tmp_path)
    _env(monkeypatch, "NIFTY", ENDPOINT=f"{feed_server}/json/{{symbol}}", FORMAT="json", RECORDS_PATH="data.rows",
         DATE_FIELD="d", VALUE_FIELD="v", KIND="series", AUTH_HEADER="x-api-key: secret", LICENCE_CONFIRMED="yes")
    res = connectors.AuthorisedFeedConnector("NIFTY").fetch(date(2025, 3, 1), date(2025, 3, 31), "NIFTY 50 TRI")
    s = res.series["NIFTY 50 TRI"]
    assert list(s.values) == [22500.5, 22610.0]
    _env(monkeypatch, "NIFTY", AUTH_HEADER="x-api-key: wrong")
    monkeypatch.setattr("config.settings.CACHE_DIR", tmp_path / "other")
    (tmp_path / "other").mkdir()
    with pytest.raises(connectors.ConnectorUnavailable, match="access denied"):
        connectors.AuthorisedFeedConnector("NIFTY").fetch(date(2025, 3, 1), date(2025, 3, 31), "X")


def test_feed_fetch_service_saves_provenance(monkeypatch, feed_server, tmp_path, fresh_db):
    from services import market
    from services.core import current_user
    monkeypatch.setattr("config.settings.CACHE_DIR", tmp_path)
    _env(monkeypatch, "RBI", ENDPOINT=f"{feed_server}/csv", DATE_FIELD="Date", VALUE_FIELD="Yield",
         INSTRUMENT="GS10", TENOR="10Y", AUTH_HEADER="x-api-key: secret", LICENCE_CONFIRMED="yes")
    out = market.fetch_feed(fresh_db, current_user(fresh_db), "RBI_DBIE", date(2025, 3, 1), date(2025, 4, 30))
    assert out["observations"] == 3
    obs = market.risk_free_candidates(fresh_db)
    assert obs["value_decimal"].round(6).tolist() == [0.0662, 0.0661, 0.0655]
    assert (obs["raw_file_hash"].str.len() == 64).all()
    from valuation_engine import capm
    o = obs.copy()
    o["value"] = o["value_decimal"]
    sel = capm.select_risk_free(o, date(2025, 3, 31), "GS10", "10Y")
    assert sel["observation"]["value"] == pytest.approx(0.0661)  # April value never used


def test_all_health_checks_never_raise():
    for h in connectors.health_check_all() if os.getenv("PRANYA_NETWORK_TESTS") else []:
        assert h.status in ("available", "not_configured", "licence_unconfirmed", "error")


# --------------------------------------------------------------------------- official export files
def test_official_nifty_style_export():
    csv = ("Date ,Open ,High ,Low ,Close \n"
           "28 Mar 2025,\"23,600.40\",\"23,649.20\",\"23,451.70\",\"23,519.35\"\n"
           "27 Mar 2025,\"23,433.05\",\"23,646.45\",\"23,412.20\",\"23,591.95\"\n").encode()
    s, res = importers.import_series(csv, "NIFTY 50_Historical.csv")
    assert not res.errors
    assert s.index[0] == pd.Timestamp("2025-03-27") and s.iloc[-1] == 23519.35


def test_official_tri_preferred_and_iso_dates():
    csv = "Date,Close,Total Returns Index\n2025-03-03,100,150\n2025-04-01,101,152\n".encode()
    s, res = importers.import_series(csv, "tri.csv")
    assert list(s.values) == [150, 152]
    assert s.index[1] == pd.Timestamp("2025-04-01")  # ISO date not misread day-first


def test_nse_equity_export_ignores_prev_close():
    csv = ("Date ,series ,OPEN ,HIGH ,LOW ,PREV. CLOSE ,ltp ,close \n"
           "28-Mar-2025,EQ,100,105,99,98,104,104.5\n").encode()
    s, _ = importers.import_series(csv, "Quote-Equity.csv")
    assert s.iloc[0] == 104.5


@pytest.mark.skipif(not os.getenv("PRANYA_NETWORK_TESTS"), reason="set PRANYA_NETWORK_TESTS=1 for live tests")
def test_live_damodaran_country_risk():
    c = connectors.DamodaranConnector()
    assert c.health_check().status == "available"
    files = c.list_files("country_risk")
    f = next(x for x in files if x["name"] == "ctryprem24.xlsx")
    res = c.fetch("country_risk", f["url"], country="India")
    assert res.publication_date == date(2025, 1, 1)
    assert 0.03 < next(r["value"] for r in res.records if r["parameter"] == "erp" and r["market"] == "India") < 0.15
