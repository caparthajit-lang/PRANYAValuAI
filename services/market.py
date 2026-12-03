"""Market data persistence: observations, time series, peers, source register."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database.models import MarketDataset, MarketObservation, MarketSeriesPoint, MarketSource, PeerCompany, User
from market_data import connectors, importers
from services.core import ValidationFailed, audit


def as_decimal(value: float, unit: str | None) -> float:
    u = (unit or "").lower()
    if u in ("percent", "%", "pct"):
        return value / 100.0
    if u in ("bps", "basis points"):
        return value / 10000.0
    return value


def ensure_source_catalogue(session: Session) -> None:
    for s in connectors.SOURCE_CATALOGUE:
        row = session.scalar(select(MarketSource).where(MarketSource.source_id == s.source_id))
        if row is None:
            session.add(MarketSource(source_id=s.source_id, provider=s.provider, source_name=s.source_name,
                                     url=s.url, access_method=s.access_method, licence_note=s.licence_note))
        else:  # keep the register in step with the connector catalogue
            row.provider, row.source_name, row.url = s.provider, s.source_name, s.url
            row.access_method, row.licence_note = s.access_method, s.licence_note
    session.flush()


def run_health_checks(session: Session) -> list[connectors.HealthStatus]:
    ensure_source_catalogue(session)
    results = connectors.health_check_all()
    for h in results:
        src = session.scalar(select(MarketSource).where(MarketSource.source_id == h.source_id))
        if src:
            src.health_status, src.last_checked = h.status, h.checked_at
    return results


def save_observations(session: Session, user: User, result: importers.ImportResult) -> int:
    n = 0
    for rec in result.records:
        dup = session.scalar(select(MarketObservation).where(
            MarketObservation.parameter == rec["parameter"],
            MarketObservation.observation_date == rec["observation_date"],
            MarketObservation.source_name == rec.get("source_name"),
            MarketObservation.instrument == rec.get("instrument"),
            MarketObservation.market == rec.get("market")))
        if dup:
            continue
        session.add(MarketObservation(**{k: v for k, v in rec.items() if hasattr(MarketObservation, k)},
                                      entered_by=user.username))
        n += 1
    audit(session, user.username, None, "market_observation", result.file_hash[:12], "import", None,
          f"{n} observations imported", source=f"sha256:{result.file_hash}")
    session.flush()
    return n


def observations_frame(session: Session, parameter: str | None = None) -> pd.DataFrame:
    q = select(MarketObservation)
    if parameter:
        q = q.where(MarketObservation.parameter == parameter)
    rows = session.scalars(q.order_by(MarketObservation.observation_date)).all()
    cols = ["id", "parameter", "value", "unit", "currency", "instrument", "tenor", "market", "observation_date",
            "publication_date", "source_name", "source_url", "access_method", "licence_note", "methodology",
            "includes_country_risk", "validation_status", "is_synthetic", "retrieval_timestamp", "raw_file_hash"]
    return pd.DataFrame([{c: getattr(r, c) for c in cols} for r in rows], columns=cols)


def save_series(session: Session, user: User, series: pd.Series, meta: dict, file_hash: str) -> MarketDataset:
    if series is None or series.empty:
        raise ValidationFailed("Series is empty")
    if not meta.get("source_name"):
        raise ValidationFailed("Source name is required for every imported dataset")
    ds = MarketDataset(name=meta["name"], kind=meta["kind"], series_key=meta.get("series_key") or meta["name"],
                       currency=meta.get("currency"), return_type=meta.get("return_type"),
                       provider=meta.get("provider"), source_name=meta["source_name"],
                       source_url=meta.get("source_url"), access_method=meta.get("access_method"),
                       licence_note=meta.get("licence_note"), raw_file_hash=file_hash,
                       is_synthetic=bool(meta.get("is_synthetic")), imported_by=user.username)
    session.add(ds)
    session.flush()
    session.bulk_save_objects([MarketSeriesPoint(dataset_id=ds.id, obs_date=d.date(), value=float(v))
                               for d, v in series.items()])
    audit(session, user.username, None, "market_dataset", ds.id, "import", None,
          f"{meta['name']}: {len(series)} points {series.index.min().date()}..{series.index.max().date()}",
          source=f"{meta['source_name']} sha256:{file_hash}")
    session.flush()
    return ds


def datasets(session: Session, kind: str | None = None) -> list[MarketDataset]:
    q = select(MarketDataset)
    if kind:
        q = q.where(MarketDataset.kind == kind)
    return list(session.scalars(q.order_by(MarketDataset.id)).all())


def series(session: Session, dataset_id: int) -> pd.Series:
    pts = session.execute(select(MarketSeriesPoint.obs_date, MarketSeriesPoint.value)
                          .where(MarketSeriesPoint.dataset_id == dataset_id)
                          .order_by(MarketSeriesPoint.obs_date)).all()
    return pd.Series([p[1] for p in pts], index=pd.to_datetime([p[0] for p in pts]), dtype=float)


def annual_series(session: Session, dataset_id: int) -> pd.Series:
    s = series(session, dataset_id)
    return pd.Series(s.to_numpy(), index=s.index.year)


def save_peers(session: Session, user: User, assignment_id: int, result: importers.ImportResult,
               replace: bool = True) -> int:
    if replace:
        session.execute(delete(PeerCompany).where(PeerCompany.assignment_id == assignment_id))
    for rec in result.records:
        session.add(PeerCompany(assignment_id=assignment_id, **{k: v for k, v in rec.items()
                                                                if hasattr(PeerCompany, k)}))
    audit(session, user.username, assignment_id, "peer_set", assignment_id, "import", None,
          f"{len(result.records)} peers", source=f"sha256:{result.file_hash}")
    session.flush()
    return len(result.records)


def peers_frame(session: Session, assignment_id: int) -> pd.DataFrame:
    rows = session.scalars(select(PeerCompany).where(PeerCompany.assignment_id == assignment_id)
                           .order_by(PeerCompany.id)).all()
    cols = ["id"] + importers.PEER_COLUMNS
    return pd.DataFrame([{c: getattr(r, c) for c in cols} for r in rows], columns=cols)


def update_peer(session: Session, user: User, peer_id: int, **changes) -> None:
    p = session.get(PeerCompany, peer_id)
    for k, v in changes.items():
        if hasattr(p, k) and getattr(p, k) != v:
            audit(session, user.username, p.assignment_id, "peer", f"{p.id}:{p.name}", k, getattr(p, k), v,
                  changes.get("inclusion_rationale") or "peer edited")
            setattr(p, k, v)


def risk_free_candidates(session: Session) -> pd.DataFrame:
    df = observations_frame(session, "risk_free_rate")
    if not df.empty:
        df["value_decimal"] = [as_decimal(v, u) for v, u in zip(df["value"], df["unit"])]
    return df


def post_valuation_date_flags(df: pd.DataFrame, valuation_date: date) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=bool)
    pub = pd.to_datetime(df["publication_date"].fillna(df["observation_date"])).dt.date
    obs = pd.to_datetime(df["observation_date"]).dt.date
    return (obs > valuation_date) | (pub > valuation_date)


# --------------------------------------------------------------------------- connector imports
def _source_meta(source_id: str) -> connectors.SourceInfo:
    return next(s for s in connectors.SOURCE_CATALOGUE if s.source_id == source_id)


def save_fetch_result(session: Session, user: User, res: connectors.FetchResult, source_name: str,
                      series_meta: dict | None = None) -> dict:
    """Persist a connector FetchResult (observations and/or series) with full provenance."""
    src = _source_meta(res.source_id)
    prov = {"source_id": res.source_id, "provider": src.provider, "source_name": source_name,
            "source_url": res.url, "access_method": src.access_method, "licence_note": src.licence_note,
            "raw_file_hash": res.sha256, "is_synthetic": False}
    out = {"observations": 0, "series": []}
    if res.records:
        recs = []
        for r in res.records:
            rec = {**r, **prov}
            rec["validation_status"] = "source_recorded" if rec.get("observation_date") else "date_missing"
            recs.append(rec)
        out["observations"] = save_observations(session, user, importers.ImportResult(records=recs,
                                                                                      file_hash=res.sha256))
    for key, s in res.series.items():
        if s.empty:
            continue
        meta = {**(series_meta or {}).get(key, {}), **prov, "source_name": source_name}
        meta.setdefault("name", f"{source_name} – {key}")
        meta.setdefault("kind", "annual_return")
        if meta["kind"] == "annual_return":
            s = pd.Series(s.to_numpy(), index=pd.to_datetime([f"{int(y)}-12-31" for y in s.index]))
        ds = save_series(session, user, s, meta, res.sha256)
        out["series"].append(ds.id)
    audit(session, user.username, None, "connector_fetch", res.source_id, "fetch", None,
          f"{out['observations']} observations, {len(out['series'])} series; published {res.publication_date}",
          source=f"{res.url} sha256:{res.sha256} retrieved {res.retrieved_at}")
    return out


HISTRET_SERIES = {
    "sp500_total_return": {"kind": "annual_return", "return_type": "total_return", "currency": "USD",
                           "name": "Damodaran – S&P 500 annual total return (USD)"},
    "tbond_10y_return": {"kind": "annual_return", "return_type": "total_return", "currency": "USD",
                         "name": "Damodaran – US 10Y T-bond annual return (USD)"},
    "tbill_3m_return": {"kind": "annual_return", "return_type": "yield", "currency": "USD",
                        "name": "Damodaran – US 3M T-bill annual return (USD)"},
}


def import_damodaran(session: Session, user: User, kind: str, url: str | None = None,
                     content: bytes | None = None, filename: str | None = None, **parse_kw) -> dict:
    """Fetch a published Damodaran dataset (url) or parse a manually downloaded copy (content)."""
    if (url is None) == (content is None):
        raise ValidationFailed("Provide either a dataset URL or an uploaded file")
    if kind == "industry_betas" and "region" not in parse_kw:
        from market_data.damodaran import region_from_filename
        parse_kw["region"] = region_from_filename((url or filename or "").rsplit("/", 1)[-1])
    if url is not None:
        res = connectors.DamodaranConnector().fetch(kind, url, **parse_kw)
        name = url.rsplit("/", 1)[-1]
    else:
        from market_data import damodaran
        try:
            parsed = damodaran.PARSERS[kind](content, **parse_kw)
        except damodaran.DamodaranParseError as e:
            raise ValidationFailed(str(e)) from e
        import hashlib
        res = connectors.FetchResult("DAMODARAN", f"uploaded file: {filename}", datetime.now().replace(microsecond=0),
                                     hashlib.sha256(content).hexdigest(), None, parsed.records, parsed.series,
                                     parsed.publication_date, parsed.notes)
        name = filename or "uploaded file"
    pub = res.publication_date.isoformat() if res.publication_date else "date unknown"
    out = save_fetch_result(session, user, res, f"Damodaran {name} (published {pub})", HISTRET_SERIES)
    out["publication_date"] = res.publication_date
    out["notes"] = res.notes
    return out


def fetch_feed(session: Session, user: User, source_id: str, start: date, end: date, symbol: str = "",
               series_kind: str = "index_price", series_name: str | None = None) -> dict:
    conn = connectors.AuthorisedFeedConnector(source_id)
    res = conn.fetch(start, end, symbol)
    meta = {k: {"kind": series_kind, "return_type": "price", "currency": conn.currency,
                "name": series_name or f"{source_id} {k} ({start}..{end})"} for k in res.series}
    out = save_fetch_result(session, user, res, f"{source_id} authorised feed", meta)
    out["notes"] = res.notes
    return out


def now() -> datetime:
    return datetime.now().replace(microsecond=0)
