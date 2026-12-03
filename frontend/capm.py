import pandas as pd
import streamlit as st

from frontend import common
from services import market, parameters, valuation
from valuation_engine import capm

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)
vd = a.valuation_date
st.caption(f"Valuation date **{vd}** · currency **{a.currency}**. Inputs are selected as at the valuation date; "
           "later data is never substituted silently.")

t_rf, t_erp, t_prem, t_ke = st.tabs(["Risk-free rate", "Equity risk premium", "Additional premiums",
                                     "Cost of equity & approvals"])

with t_rf:
    rf = market.risk_free_candidates(s)
    if rf.empty:
        st.warning("No risk-free observations imported. Import an authorised dataset on the MarketData hub, or "
                   "enter a value manually with its source below. No value is fabricated.")
    else:
        c1, c2, c3 = st.columns(3)
        inst = c1.selectbox("Instrument", sorted(rf["instrument"].dropna().unique()))
        tenor = c2.selectbox("Tenor", sorted(rf[rf["instrument"] == inst]["tenor"].dropna().unique()))
        gap = c3.number_input("Max gap to valuation date (days)", 0, 60, 7)
        cand = rf.copy()
        cand["value"] = cand["value_decimal"]
        sel = capm.select_risk_free(cand, vd, inst, tenor, gap)
        for msg in sel["messages"]:
            (st.warning if sel["status"] != "ok" else st.info)(msg)
        if sel["observation"]:
            o = sel["observation"]
            with st.container(horizontal=True):
                st.metric("Selected yield", common.pct(o["value"], 4), border=True)
                st.metric("Observation date", str(o["observation_date"]), border=True)
                st.metric("Gap (days)", sel["gap_days"], border=True)
            st.caption(f"Source: {o['source_name']} · convention: {o.get('methodology') or '–'} · "
                       f"currency {o.get('currency')}")
            if st.button("Adopt risk-free rate", type="primary"):
                common.act(s, lambda: parameters.adopt_parameter(
                    s, u, a.id, "risk_free_rate", o["value"], method=f"{inst} {tenor} yield on/before valuation date",
                    source_name=o["source_name"], source_ref=f"market_observation#{o['id']}",
                    observation_date=o["observation_date"], publication_date=o.get("publication_date"),
                    details={"currency": o.get("currency"), "instrument": inst, "tenor": tenor,
                             "gap_days": sel["gap_days"], "messages": sel["messages"]}), "Risk-free rate adopted")
    with st.expander("Manual entry / override"):
        with st.form("rf_manual"):
            v = st.number_input("Risk-free rate (decimal)", value=0.0, format="%.6f")
            src = st.text_input("Source")
            od = st.date_input("Observation date", vd, max_value=vd)
            cur = st.selectbox("Currency", ["INR", "USD", "EUR", "GBP"])
            reason = st.text_input("Reason for manual entry")
            if st.form_submit_button("Adopt manual value"):
                common.act(s, lambda: parameters.adopt_parameter(
                    s, u, a.id, "risk_free_rate", v, method="Manual entry", source_name=src, observation_date=od,
                    is_override=True, override_reason=reason, details={"currency": cur}), "Recorded")

with t_erp:
    approach = st.segmented_control("Approach", ["Published", "Historical", "Implied"], default="Published") or "Published"
    if approach == "Published":
        erp = market.observations_frame(s, "erp")
        if erp.empty:
            st.info("No published ERP observations imported.")
        else:
            erp["after_valuation_date"] = market.post_valuation_date_flags(erp, vd).values
            st.dataframe(erp[["id", "value", "unit", "currency", "market", "observation_date", "publication_date",
                              "includes_country_risk", "source_name", "methodology", "after_valuation_date"]],
                         hide_index=True, alt="Published ERP observations; later publications flagged")
            eligible = erp[~erp["after_valuation_date"]]
            if eligible.empty:
                st.warning("No ERP observation published on/before the valuation date.")
            else:
                pick = st.selectbox("Observation to adopt", eligible["id"].tolist(),
                                    format_func=lambda i: f"#{i} {eligible.set_index('id').at[i, 'market']} "
                                                          f"{eligible.set_index('id').at[i, 'value']} "
                                                          f"{eligible.set_index('id').at[i, 'unit']}")
                row = eligible.set_index("id").loc[pick]
                if st.button("Adopt published ERP", type="primary"):
                    common.act(s, lambda: parameters.adopt_parameter(
                        s, u, a.id, "erp", market.as_decimal(row["value"], row["unit"]),
                        method=f"Published ERP – {row['methodology']}", source_name=row["source_name"],
                        source_ref=f"market_observation#{pick}", observation_date=row["observation_date"],
                        publication_date=row["publication_date"],
                        details={"approach": "published", "includes_country_risk": bool(row["includes_country_risk"]),
                                 "currency": row["currency"], "market": row["market"]}), "ERP adopted")
    elif approach == "Historical":
        ann = market.datasets(s, "annual_return")
        if len(ann) < 2:
            st.info("Import annual market total returns and annual risk-free returns as 'annual_return' series.")
        else:
            c1, c2 = st.columns(2)
            mid = c1.selectbox("Market returns", [d.id for d in ann], format_func=lambda i: next(d.name for d in ann if d.id == i))
            rid = c2.selectbox("Risk-free returns", [d.id for d in ann], index=1,
                               format_func=lambda i: next(d.name for d in ann if d.id == i))
            ms, rs = market.annual_series(s, mid), market.annual_series(s, rid)
            c3, c4, c5 = st.columns(3)
            y0 = c3.number_input("Start year", int(min(ms.index)), int(max(ms.index)), int(min(ms.index)))
            y1 = c4.number_input("End year", int(min(ms.index)), min(int(max(ms.index)), vd.year), min(int(max(ms.index)), vd.year))
            meth = c5.segmented_control("Average", ["arithmetic", "geometric"], default="arithmetic") or "arithmetic"
            mds = next(d for d in ann if d.id == mid)
            if mds.return_type != "total_return":
                st.warning("Market series is not marked as total return – price returns understate ERP.")
            try:
                h = capm.historical_erp(ms, rs, meth, y0, y1)
                with st.container(horizontal=True):
                    st.metric("Historical ERP", common.pct(h["erp"]), border=True)
                    st.metric("Market return", common.pct(h["market_return"]), border=True)
                    st.metric("Risk-free return", common.pct(h["rf_return"]), border=True)
                    st.metric("Aligned years", h["observations"], border=True)
                for w in h["warnings"]:
                    st.warning(w)
                incl = st.toggle("Selected ERP already reflects country risk (local market data)", value=True)
                if st.button("Adopt historical ERP", type="primary"):
                    common.act(s, lambda: parameters.adopt_parameter(
                        s, u, a.id, "erp", h["erp"], method=f"Historical ERP ({meth}) {h['start_year']}–{h['end_year']}",
                        source_name=f"{mds.source_name} / {next(d for d in ann if d.id == rid).source_name}",
                        source_ref=f"datasets {mid},{rid}", observation_date=vd,
                        details={**h, "approach": "historical", "includes_country_risk": incl,
                                 "currency": mds.currency}), "ERP adopted")
            except ValueError as e:
                st.error(str(e))
    else:
        with st.form("implied"):
            c1, c2, c3 = st.columns(3)
            lvl = c1.number_input("Index level at valuation date", value=0.0)
            cy = c2.number_input("Current cash/dividend yield (decimal)", value=0.0, format="%.4f")
            g = c3.number_input("Long-term growth (decimal)", value=0.0, format="%.4f")
            rfv = parameters.get_parameter(s, a.id, "risk_free_rate")
            src = st.text_input("Source of index level and yield")
            incl = st.toggle("Includes country risk", value=True)
            if st.form_submit_button("Compute & adopt implied ERP"):
                def go():
                    if rfv is None:
                        raise ValueError("Adopt a risk-free rate first")
                    r = capm.implied_erp_gordon(lvl, cy, g, rfv.value)
                    return parameters.adopt_parameter(
                        s, u, a.id, "erp", r["erp"], method="Implied ERP (single-stage Gordon)", source_name=src,
                        observation_date=vd, details={**r, "approach": "implied", "includes_country_risk": incl,
                                                      "currency": a.currency})
                common.act(s, go, "Implied ERP adopted")

with t_prem:
    st.caption("Optional premiums are excluded from Ke until approved, and require evidence. The default is "
               "conventional CAPM.")
    erp_p = parameters.get_parameter(s, a.id, "erp")
    if erp_p and (erp_p.details or {}).get("includes_country_risk"):
        st.warning("The adopted ERP already includes country risk – adding a CRP would double count.",
                   icon=":material/warning:")
    with st.form("prem"):
        k = st.selectbox("Premium", list(parameters.OPTIONAL), format_func=lambda x: parameters.PARAMETERS[x])
        v = st.number_input("Value (decimal)", value=0.0, format="%.4f")
        src = st.text_input("Source / evidence")
        why = st.text_area("Justification (why not already in ERP, beta or forecasts)")
        if st.form_submit_button("Adopt premium"):
            common.act(s, lambda: parameters.adopt_parameter(s, u, a.id, k, v, method="Additional premium",
                                                             source_name=src, rationale=why,
                                                             observation_date=vd), "Premium recorded (draft)")
    crp = market.observations_frame(s, "country_risk_premium")
    if not crp.empty:
        st.dataframe(crp[["id", "value", "unit", "market", "observation_date", "source_name", "methodology"]],
                     hide_index=True, alt="Imported country risk premium observations")

with t_ke:
    m = valuation.build_model(s, a.id, include_sensitivity=False)
    if m["capm"]:
        k = m["capm"]
        with st.container(horizontal=True):
            st.metric("Risk-free", common.pct(k["rf"]), border=True)
            st.metric("Beta", f"{k['beta']:.4f}", border=True)
            st.metric("ERP", common.pct(k["erp"]), border=True)
            st.metric("Conventional Ke", common.pct(k["conventional_ke"]), border=True)
            st.metric(f"Ke ({k['model']})", common.pct(k["ke"]), border=True)
        st.latex(r"K_e = R_f + \beta \times ERP" + (r" + \text{approved premiums}" if k["premiums_included"] else ""))
        for f in k["flags"]:
            st.warning(f)
    else:
        st.info("Adopt risk-free rate, beta and ERP to compute the cost of equity.")
    st.subheader("Parameter register")
    pf = parameters.parameters_frame(s, a.id)
    st.dataframe(pf, hide_index=True, column_config={"value": st.column_config.NumberColumn(format="%.6f")},
                 alt="Adopted CAPM and WACC parameters with source, status and approver")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        k = st.selectbox("Parameter to approve", [p for p in pf["parameter"] if pf.set_index("parameter").at[p, "status"]
                                                  in ("draft", "review_required")] or ["–"])
        cm = st.text_input("Reviewer comment")
        if st.button("Approve parameter", icon=":material/verified:", disabled=k == "–"):
            common.act(s, lambda: parameters.approve_parameter(s, u, a.id, k, cm), "Approved")
            st.rerun()
    common.show_exceptions(m["exceptions"], ["CAPM", "Valuation date", "Consistency"])
