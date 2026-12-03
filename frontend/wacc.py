import streamlit as st

from frontend import common
from services import market, parameters, valuation
from services.core import approve_config, get_config, set_config

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)

c1, c2 = st.columns(2)
with c1, st.container(border=True):
    st.markdown("**Pre-tax cost of debt**")
    kd_obs = market.observations_frame(s, "pre_tax_cost_of_debt")
    cur = parameters.get_parameter(s, a.id, "pre_tax_cost_of_debt")
    if cur:
        st.markdown(f"Adopted: **{common.pct(cur.value)}** {common.status_badge(cur.status)} · {cur.source_name}")
    if not kd_obs.empty:
        pick = st.selectbox("Borrowing-rate evidence", kd_obs["id"].tolist(),
                            format_func=lambda i: f"#{i} {kd_obs.set_index('id').at[i, 'instrument']} "
                                                  f"{kd_obs.set_index('id').at[i, 'value']} "
                                                  f"({kd_obs.set_index('id').at[i, 'observation_date']})")
        r = kd_obs.set_index("id").loc[pick]
        if st.button("Adopt observed cost of debt"):
            common.act(s, lambda: parameters.adopt_parameter(
                s, u, a.id, "pre_tax_cost_of_debt", market.as_decimal(r["value"], r["unit"]),
                method=f"Observed borrowing cost – {r['methodology']}", source_name=r["source_name"],
                source_ref=f"market_observation#{pick}", observation_date=r["observation_date"],
                publication_date=r["publication_date"], details={"currency": r["currency"]}), "Adopted")
    with st.form("kd_manual"):
        v = st.number_input("Pre-tax cost of debt (decimal)", value=0.0, format="%.4f")
        src = st.text_input("Evidence (loan agreement, rating spread, etc.)")
        if st.form_submit_button("Adopt manual Kd"):
            common.act(s, lambda: parameters.adopt_parameter(s, u, a.id, "pre_tax_cost_of_debt", v,
                                                             method="Company borrowing evidence", source_name=src,
                                                             observation_date=a.valuation_date), "Adopted")
with c2, st.container(border=True):
    st.markdown("**Tax rate**")
    tp = parameters.get_parameter(s, a.id, "tax_rate")
    if tp:
        st.markdown(f"Adopted: **{common.pct(tp.value)}** {common.status_badge(tp.status)} · {tp.source_name}")
    with st.form("tax"):
        v = st.number_input("Tax rate (decimal)", value=float(tp.value) if tp else 0.25, format="%.4f")
        src = st.text_input("Basis / source", tp.source_name if tp else "")
        if st.form_submit_button("Adopt tax rate"):
            common.act(s, lambda: parameters.adopt_parameter(s, u, a.id, "tax_rate", v, method="Applicable tax rate",
                                                             source_name=src, observation_date=a.valuation_date),
                       "Adopted")

cfg, row = get_config(s, a.id, "capital_structure")
st.subheader("Capital structure weights")
st.markdown(f"Status: {common.status_badge(row.status if row else 'not set')}")
with st.form("cs"):
    basis = st.segmented_control("Weights basis", ["target", "market"], default=cfg.get("basis") or "target") or "target"
    c1, c2, c3 = st.columns(3)
    wd = c1.number_input("Target D/(D+E)", value=float(cfg.get("target_debt_weight") or 0.0), format="%.4f")
    ev = c2.number_input("Market value of equity", value=float(cfg.get("equity_value") or 0.0))
    dv = c3.number_input("Market value of debt (incl. leases/debt-like items if applicable)",
                         value=float(cfg.get("debt_value") or 0.0))
    why = st.text_area("Rationale (peer leverage, target structure, debt-like items included)", cfg.get("rationale", ""))
    if st.form_submit_button("Save capital structure"):
        common.act(s, lambda: set_config(s, u, a.id, "capital_structure",
                                         {"basis": basis, "target_debt_weight": wd if basis == "target" else None,
                                          "equity_value": ev if basis == "market" else None,
                                          "debt_value": dv if basis == "market" else None, "rationale": why}),
                   "Saved (draft)")
        st.rerun()
if st.button("Approve capital structure", icon=":material/verified:"):
    common.act(s, lambda: approve_config(s, u, a.id, "capital_structure"), "Approved")
    st.rerun()

m = valuation.build_model(s, a.id, include_sensitivity=False)
if m["wacc"]:
    w = m["wacc"]
    with st.container(horizontal=True):
        st.metric("Cost of equity", common.pct(w["ke"]), border=True)
        st.metric("Post-tax Kd", common.pct(w["after_tax_kd"]), border=True)
        st.metric("E / D weights", f"{common.pct(w['equity_weight'], 1)} / {common.pct(w['debt_weight'], 1)}", border=True)
        st.metric("WACC", common.pct(w["wacc"]), border=True)
    st.latex(r"WACC = \frac{E}{D+E}K_e + \frac{D}{D+E}K_d(1-T)")
    st.caption(f"Weights total {common.pct(w['weights_total'])}; implied D/E {w['implied_de']:.4f}. FCFF is "
               "discounted at WACC and FCFE at the cost of equity.")
else:
    st.info("Complete Ke, cost of debt, tax rate and capital structure to compute WACC.")
common.show_exceptions(m["exceptions"], ["WACC", "Consistency"])
