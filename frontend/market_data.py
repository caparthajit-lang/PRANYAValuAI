import pandas as pd
import streamlit as st
from sqlalchemy import select

from database.models import MarketSource
from frontend import common
from market_data import importers
from services import market

s = common.session()
u = common.user(s)
a, c = common.active_assignment(s)
market.ensure_source_catalogue(s)
s.commit()

t_conn, t_src, t_obs, t_series, t_peers = st.tabs(["Connectors", "Source catalogue",
                                                   "Observations (rf, ERP, CRP, Kd)", "Time series", "Peer companies"])

with t_conn:
    st.caption("Connectors never scrape sites that prohibit automated collection and never bypass access controls. "
               "Damodaran datasets are fetched from their public download location. FBIL, RBI, Nifty, NSE and BSE "
               "are fetched only from an endpoint you are licensed/authorised to use (configured in .env); "
               "otherwise import their official download files on the Time series / Observations tabs.")
    if st.button("Run connector health checks", icon=":material/monitor_heart:"):
        res = common.act(s, lambda: market.run_health_checks(s))
        for h in res or []:
            {"available": st.success, "error": st.error}.get(h.status, st.info)(
                f"**{h.source_id}**: {h.status} – {h.message}")

    with st.container(border=True):
        st.markdown("**Damodaran Online datasets** (public download, current and archived vintages)")
        kinds = {"country_risk": "Country ERP / CRP (ctryprem)", "historical_returns": "Historical returns (histretSP)",
                 "industry_betas": "Industry betas (beta<Region>)"}
        kind = st.segmented_control("Dataset", list(kinds), format_func=kinds.get, default="country_risk",
                                    key="damo_kind") or "country_risk"
        country = st.text_input("Country (for ERP/CRP)", "India") if kind == "country_risk" else None
        if st.button("List available files", icon=":material/travel_explore:"):
            from market_data.connectors import ConnectorUnavailable, DamodaranConnector
            try:
                st.session_state["damo_files"] = DamodaranConnector().list_files(kind)
                st.session_state["damo_files_kind"] = kind
            except ConnectorUnavailable as e:
                st.error(f"{e}. Use the manual upload below.")
        files = st.session_state.get("damo_files") if st.session_state.get("damo_files_kind") == kind else None
        if files:
            st.caption("Archive file names carry the prior year (e.g. ctryprem24 = January 2025 update). The "
                       "publication date is read from inside each file and checked against the valuation date.")
            pick = st.selectbox("File", [f["url"] for f in files], key=f"damo_file_{kind}",
                                format_func=lambda u: next(f"{f['name']} ({f['page']})" for f in files if f["url"] == u))
            if st.button("Fetch and import", type="primary", icon=":material/cloud_download:"):
                kw = {"country": country} if country else {}
                with st.spinner("Downloading and parsing…"):
                    out = common.act(s, lambda: market.import_damodaran(s, u, kind, url=pick, **kw))
                if out:
                    st.success(f"Imported {out['observations']} observation(s) and {len(out['series'])} series; "
                               f"dataset published {out['publication_date']}.")
                    if a is not None and out["publication_date"] and out["publication_date"] > a.valuation_date:
                        st.warning(f"This vintage was published after the valuation date ({a.valuation_date}). It is "
                                   "stored but flagged and cannot be adopted for this assignment – pick an earlier "
                                   "vintage.")
                    for n in out["notes"]:
                        st.info(n)
        up = st.file_uploader("…or upload a Damodaran file you downloaded", type=["xls", "xlsx"], key="damo_up")
        if up and st.button("Parse uploaded file"):
            kw = {"country": country} if country else {}
            out = common.act(s, lambda: market.import_damodaran(s, u, kind, content=up.getvalue(),
                                                                filename=up.name, **kw))
            if out:
                st.success(f"Imported {out['observations']} observation(s), {len(out['series'])} series "
                           f"(published {out['publication_date']}).")

    with st.container(border=True):
        st.markdown("**Authorised / licensed feeds** (FBIL, RBI DBIE, Nifty Indices, NSE, BSE)")
        from market_data.connectors import FEED_SOURCES, AuthorisedFeedConnector
        feeds = {k: AuthorisedFeedConnector(k) for k in FEED_SOURCES}
        st.dataframe(pd.DataFrame([{**f.describe(), "configured": f.configured} for f in feeds.values()]),
                     hide_index=True, alt="Feed adapter configuration (no credentials shown)")
        ready = [k for k, f in feeds.items() if f.configured and f.licence_confirmed]
        if not ready:
            st.caption("No feed is configured. Set PRANYA_<SOURCE>_ENDPOINT, field mapping and "
                       "PRANYA_<SOURCE>_LICENCE_CONFIRMED=yes in .env (see .env.example), then restart.")
        else:
            with st.form("feed_fetch"):
                src = st.selectbox("Feed", ready)
                c1, c2, c3 = st.columns(3)
                start = c1.date_input("From", value=(a.valuation_date if a else pd.Timestamp.today()) - pd.Timedelta(days=30))
                end = c2.date_input("To", value=a.valuation_date if a else pd.Timestamp.today())
                sym = c3.text_input("Symbol / series (if the endpoint uses {symbol})")
                skind = st.selectbox("Store series as", ["index_price", "stock_price", "yield"],
                                     help="Only used when the feed is configured with KIND=series")
                if st.form_submit_button("Fetch from feed"):
                    out = common.act(s, lambda: market.fetch_feed(s, u, src, start, end, sym, skind))
                    if out:
                        st.success(f"{out['observations']} observation(s), {len(out['series'])} series imported")
                        for n in out["notes"]:
                            st.info(n)

with t_src:
    srcs = s.scalars(select(MarketSource).order_by(MarketSource.id)).all()
    st.dataframe(pd.DataFrame([{"source": x.source_id, "provider": x.provider, "name": x.source_name, "url": x.url,
                                "access": x.access_method, "licence": x.licence_note, "health": x.health_status,
                                "checked": x.last_checked} for x in srcs]), hide_index=True,
                 column_config={"url": st.column_config.LinkColumn()}, alt="Market data source register")

with t_obs:
    with st.expander("Import observations file", expanded=False):
        st.caption("Required columns: " + ", ".join(importers.OBSERVATION_REQUIRED) + ". Optional: "
                   + ", ".join(importers.OBSERVATION_OPTIONAL) + ". Values in 'percent' units are converted "
                   "to decimals when adopted.")
        up = st.file_uploader("Observations CSV/XLSX", type=["csv", "xlsx"], key="obs_up")
        if up and st.button("Import observations", type="primary"):
            res = importers.import_observations(up.getvalue(), up.name)
            for e in res.errors:
                st.error(e)
            for w in res.warnings[:20]:
                st.warning(w)
            if res.records:
                n = common.act(s, lambda: market.save_observations(s, u, res), None)
                st.success(f"{n} new observation(s) imported ({len(res.records) - (n or 0)} duplicates skipped)")
    param = st.selectbox("Parameter", ["risk_free_rate", "erp", "country_risk_premium", "pre_tax_cost_of_debt",
                                       "industry_unlevered_beta", "size_premium", "(all)"])
    obs = market.observations_frame(s, None if param == "(all)" else param)
    if obs.empty:
        st.info("No observations imported.")
    else:
        if a is not None:
            obs.insert(0, "after_valuation_date", market.post_valuation_date_flags(obs, a.valuation_date).values)
        st.dataframe(obs, hide_index=True, column_config={"source_url": st.column_config.LinkColumn()},
                     alt="Imported market observations with full provenance")
        if param == "risk_free_rate":
            cd = obs[["observation_date", "value"]].copy()
            cd["observation_date"] = cd["observation_date"].astype(str)
            st.echarts_chart({"tooltip": {"trigger": "axis"}, "dataset": {"source": cd},
                              "xAxis": {"type": "category"}, "yAxis": {"scale": True, "name": "yield"},
                              "series": [{"type": "line", "showSymbol": False,
                                          "encode": {"x": "observation_date", "y": "value"}}]},
                             alt="Imported risk-free yield history")

with t_series:
    with st.expander("Import a time series (date + value/close, or year + return)"):
        up = st.file_uploader("Series CSV/XLSX", type=["csv", "xlsx"], key="ser_up")
        with st.form("series_meta"):
            c1, c2, c3 = st.columns(3)
            name = c1.text_input("Dataset name")
            kind = c2.selectbox("Kind", ["index_price", "stock_price", "annual_return", "yield"])
            rtype = c3.selectbox("Return type", ["total_return", "price", "yield"])
            c4, c5 = st.columns(2)
            src = c4.text_input("Source name (required)")
            url = c5.text_input("Source URL / file reference")
            access = st.text_input("Access method", "Permitted manual download")
            lic = st.text_input("Licence / permission note")
            cur = st.selectbox("Currency", ["INR", "USD", "EUR", "GBP"])
            synth = st.toggle("Synthetic / illustrative data")
            if st.form_submit_button("Import series") and up:
                ser, res = importers.import_series(up.getvalue(), up.name)
                for e in res.errors:
                    st.error(e)
                for w in res.warnings:
                    st.warning(w)
                if ser is not None:
                    common.act(s, lambda: market.save_series(s, u, ser, {
                        "name": name or up.name, "kind": kind, "return_type": rtype, "source_name": src,
                        "source_url": url, "access_method": access, "licence_note": lic, "currency": cur,
                        "is_synthetic": synth}, res.file_hash), "Series imported")
    ds = market.datasets(s)
    if ds:
        st.dataframe(pd.DataFrame([{"id": d.id, "name": d.name, "kind": d.kind, "return_type": d.return_type,
                                    "currency": d.currency, "source": d.source_name, "synthetic": d.is_synthetic,
                                    "imported_at": d.imported_at, "hash": (d.raw_file_hash or "")[:12]}
                                   for d in ds]), hide_index=True, alt="Imported market time series")
        pick = st.selectbox("Preview series", [d.id for d in ds], format_func=lambda i: next(d.name for d in ds if d.id == i))
        ser = market.series(s, pick)
        sd = pd.DataFrame({"date": ser.index.strftime("%Y-%m-%d"), "value": ser.values})
        st.echarts_chart({"tooltip": {"trigger": "axis"}, "dataset": {"source": sd}, "xAxis": {"type": "category"},
                          "yAxis": {"scale": True}, "dataZoom": [{"type": "slider"}],
                          "series": [{"type": "line", "showSymbol": False, "encode": {"x": "date", "y": "value"}}]},
                         alt="Selected market series over time")

with t_peers:
    if a is None:
        st.info("Select an assignment to manage its peer set.")
    else:
        up = st.file_uploader("Peer CSV/XLSX (name, levered_beta, market_cap, debt, cash, tax_rate, revenue, "
                              "ebitda, pat, source, inclusion_rationale, included …)", type=["csv", "xlsx"], key="peer_up")
        if up and st.button("Import peers (replaces current set)"):
            res = importers.import_peers(up.getvalue(), up.name)
            for e in res.errors:
                st.error(e)
            for w in res.warnings:
                st.warning(w)
            if res.records:
                common.act(s, lambda: market.save_peers(s, u, a.id, res), "Peers imported")
        peers = market.peers_frame(s, a.id)
        if peers.empty:
            st.caption("No peers for this assignment.")
        else:
            edited = st.data_editor(peers, key=f"peers_{a.id}", hide_index=True, disabled=["id", "is_synthetic"],
                                    alt="Peer companies: edit inclusion and rationale")
            if st.button("Save peer changes", icon=":material/save:"):
                def save():
                    for _, r in edited.iterrows():
                        old = peers.loc[peers["id"] == r["id"]].iloc[0]
                        ch = {k: (None if pd.isna(r[k]) else r[k]) for k in importers.PEER_COLUMNS
                              if k in r and not (pd.isna(r[k]) and pd.isna(old[k])) and r[k] != old[k]}
                        if ch:
                            market.update_peer(s, u, int(r["id"]), **ch)
                common.act(s, save, "Peer set updated (audited)")
