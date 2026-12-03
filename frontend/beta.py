from datetime import date

import pandas as pd
import streamlit as st

from frontend import common
from services import market, parameters, valuation
from valuation_engine import capm

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)
cur = parameters.get_parameter(s, a.id, "beta")
if cur:
    st.markdown(f"Adopted beta: **{cur.value:.4f}** {common.status_badge(cur.status)} · {cur.method}")

mode = st.segmented_control("Beta method", ["Bottom-up (unlisted)", "Industry dataset", "Regression (listed)",
                                            "Professional override"],
                            default="Bottom-up (unlisted)", key="beta_mode") or "Bottom-up (unlisted)"
m = valuation.build_model(s, a.id, include_sensitivity=False)
cs = m.get("capital_structure") or {}
default_de = (cs["target_debt_weight"] / (1 - cs["target_debt_weight"])) if cs.get("target_debt_weight") else 0.0
tax_p = parameters.get_parameter(s, a.id, "tax_rate")

if mode == "Bottom-up (unlisted)":
    peers = market.peers_frame(s, a.id)
    if peers.empty:
        st.info("Import a peer set on **MarketData hub → Peer companies** first. Peer data is never invented.")
        st.stop()
    c1, c2, c3 = st.columns(3)
    stat = c1.segmented_control("Statistic", ["median", "mean"], default="median") or "median"
    sde = c2.number_input("Subject D/E for relevering", value=float(default_de), format="%.4f",
                          help="Defaults to the WACC target structure D/(D+E) converted to D/E – keep them consistent.")
    stax = c3.number_input("Subject tax rate", value=float(tax_p.value if tax_p else 0.25), format="%.4f")
    try:
        bu = capm.bottom_up_beta(peers, sde, stax, stat)
    except ValueError as e:
        st.error(str(e))
        st.stop()
    pt = bu["peer_table"][["name", "levered_beta", "debt", "market_cap", "debt_to_equity", "tax_rate",
                           "unlevered_beta", "included", "exclusion_reason", "inclusion_rationale"]]
    st.dataframe(pt, hide_index=True, column_config={k: st.column_config.NumberColumn(format="%.4f")
                                                     for k in ("levered_beta", "debt_to_equity", "unlevered_beta")},
                 alt="Peer betas unlevered with each peer's own D/E and tax rate")
    sts = bu["statistics"]
    with st.container(horizontal=True):
        st.metric("Peers used", sts["count"], border=True)
        st.metric("Mean unlevered", f"{sts['mean']:.4f}", border=True)
        st.metric("Median unlevered", f"{sts['median']:.4f}", border=True)
        st.metric("Relevered beta", f"{bu['relevered_beta']:.4f}", border=True)
    st.caption("Unlevered = BL / [1 + (1 − t) × D/E]; Relevered = Bu × [1 + (1 − t) × D/E]. Change inclusion on "
               "the peer set to apply exclusion/outlier treatment.")
    src = st.text_input("Source of peer data", peers["source"].dropna().iloc[0] if peers["source"].notna().any() else "")
    if st.button("Adopt relevered beta", type="primary", icon=":material/done:"):
        def adopt():
            payload = {**{k: v for k, v in bu.items() if k != "peer_table"},
                       "peer_table": bu["peer_table"].to_dict("records")}
            parameters.save_working(s, u, a.id, "bottom_up_beta", payload)
            return parameters.adopt_parameter(s, u, a.id, "beta", bu["relevered_beta"],
                                              method=f"Bottom-up beta: {stat} unlevered peer beta relevered (Hamada)",
                                              source_name=src, source_ref="workings: bottom_up_beta",
                                              observation_date=a.valuation_date, details=payload)
        common.act(s, adopt, "Beta adopted (draft – approve on CAPM page)")

elif mode == "Industry dataset":
    ib = market.observations_frame(s, "industry_unlevered_beta")
    if ib.empty:
        st.info("Import industry betas on **MarketData hub → Connectors → Damodaran → Industry betas** first.")
        st.stop()
    ib["after_valuation_date"] = market.post_valuation_date_flags(ib, a.valuation_date).values
    eligible = ib[~ib["after_valuation_date"]]
    if eligible.empty:
        st.warning(f"All imported industry-beta vintages were published after the valuation date "
                   f"({a.valuation_date}). Import an earlier vintage or document an override.")
        st.dataframe(ib[["instrument", "market", "value", "publication_date", "source_name"]], hide_index=True,
                     alt="Industry betas published after the valuation date")
        st.stop()
    c1, c2 = st.columns(2)
    vint = c1.selectbox("Dataset vintage", sorted(eligible["source_name"].unique(), reverse=True))
    rows = eligible[eligible["source_name"] == vint]
    ind = c2.selectbox("Industry", rows["instrument"].tolist())
    r = rows[rows["instrument"] == ind].iloc[0]
    c3, c4 = st.columns(2)
    sde = c3.number_input("Subject D/E for relevering", value=float(default_de), format="%.4f", key="ind_de")
    stax = c4.number_input("Subject tax rate", value=float(tax_p.value if tax_p else 0.25), format="%.4f", key="ind_tax")
    rel = capm.relever_beta(float(r["value"]), stax, sde)
    with st.container(horizontal=True):
        st.metric("Industry unlevered beta", f"{r['value']:.4f}", border=True)
        st.metric("Relevered beta", f"{rel:.4f}", border=True)
        st.metric("Published", str(r["publication_date"]), border=True)
    st.caption(f"{r['methodology']}. Source: {r['source_name']} ({r['source_url']}).")
    if st.button("Adopt industry beta", type="primary", icon=":material/done:"):
        common.act(s, lambda: parameters.adopt_parameter(
            s, u, a.id, "beta", rel,
            method=f"Industry unlevered beta ({r['market']} – {ind}) relevered (Hamada)",
            source_name=r["source_name"], source_ref=f"market_observation#{r['id']} {r['source_url']}",
            observation_date=r["observation_date"], publication_date=r["publication_date"],
            details={"industry": ind, "unlevered_beta": float(r["value"]), "subject_de": sde, "subject_tax": stax,
                     "relevered_beta": rel, "statistic": "industry average", "dataset": r["source_name"]}),
            "Beta adopted (draft – approve on CAPM page)")

elif mode == "Regression (listed)":
    stocks, idx = market.datasets(s, "stock_price"), market.datasets(s, "index_price")
    if not stocks or not idx:
        st.info("Import a stock price series and a benchmark index series on the MarketData hub.")
        st.stop()
    c1, c2 = st.columns(2)
    sid = c1.selectbox("Security", [d.id for d in stocks], format_func=lambda i: next(d.name for d in stocks if d.id == i))
    iid = c2.selectbox("Benchmark index", [d.id for d in idx], format_func=lambda i: next(d.name for d in idx if d.id == i))
    c3, c4, c5 = st.columns(3)
    freq = c3.segmented_control("Frequency", ["daily", "weekly", "monthly"], default="weekly") or "weekly"
    years = c4.number_input("Lookback (years)", 1, 10, 2)
    end = c5.date_input("Period end", a.valuation_date, max_value=a.valuation_date,
                        help="Cannot extend beyond the valuation date.")
    start = date(end.year - years, end.month, min(end.day, 28))
    try:
        res, data = capm.regression_beta(market.series(s, sid), market.series(s, iid), freq, start, end)
    except ValueError as e:
        st.error(str(e))
        st.stop()
    with st.container(horizontal=True):
        st.metric("Raw beta", f"{res.raw_beta:.4f}", border=True)
        st.metric("Adjusted (Blume)", f"{res.adjusted_beta:.4f}", border=True)
        st.metric("R-squared", f"{res.r_squared:.4f}", border=True)
        st.metric("Std error", f"{res.std_error:.4f}", border=True)
        st.metric("Observations", res.observations, border=True)
    for w in res.warnings:
        st.warning(w)
    sc = data.reset_index(drop=True)
    st.echarts_chart({"tooltip": {}, "dataset": {"source": sc}, "xAxis": {"name": "Market return", "scale": True},
                      "yAxis": {"name": "Stock return", "scale": True},
                      "series": [{"type": "scatter", "symbolSize": 5,
                                  "encode": {"x": "market_return", "y": "stock_return"}}]},
                     alt=f"Stock versus market returns; slope (beta) {res.raw_beta:.2f}")
    st.caption(f"Period {res.start} to {res.end}; beta = Cov(Ri, Rm) / Var(Rm). Limitations: historical beta reflects "
               "past capital structure and may be affected by liquidity and corporate actions.")
    which = st.segmented_control("Adopt", ["raw", "adjusted"], default="adjusted") or "adjusted"
    if st.button("Adopt regression beta", type="primary"):
        ds = next(d for d in stocks if d.id == sid)
        common.act(s, lambda: parameters.adopt_parameter(
            s, u, a.id, "beta", res.raw_beta if which == "raw" else res.adjusted_beta,
            method=f"Regression beta ({which}), {freq}, {res.start}..{res.end}", source_name=ds.source_name,
            source_ref=f"datasets {sid} vs {iid}", observation_date=end,
            details={**res.to_dict(), "selected": which}), "Beta adopted (draft)")
else:
    with st.form("beta_override"):
        v = st.number_input("Beta", value=1.0, format="%.4f")
        src = st.text_input("Source (required for approval)")
        obs = st.date_input("Source date", a.valuation_date)
        method = st.text_input("Method", "Professional judgement")
        reason = st.text_area("Override reason (required)")
        if st.form_submit_button("Adopt override"):
            common.act(s, lambda: parameters.adopt_parameter(s, u, a.id, "beta", v, method=method, source_name=src,
                                                             observation_date=obs, is_override=True,
                                                             override_reason=reason), "Override recorded")

hist = parameters.parameter_history(s, a.id, "beta")
if not hist.empty:
    with st.expander("Beta history"):
        st.dataframe(hist, hide_index=True, alt="History of adopted beta values")
