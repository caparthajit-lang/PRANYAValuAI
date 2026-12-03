import pandas as pd
import streamlit as st

from financial_engine import forecast as fc
from frontend import common
from services import valuation
from services.core import approve_config, get_config, set_config

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)
cfg, row = get_config(s, a.id, "dcf")
m = valuation.build_model(s, a.id, include_sensitivity=False)
bd = m["dcf_config"]["bridge_defaults"]

t_cfg, t_dcf, t_mult, t_nav = st.tabs(["DCF configuration", "DCF results", "Market multiples", "Asset / NAV"])
with t_cfg:
    st.markdown(f"Status: {common.status_badge(row.status if row else 'not set')}")
    with st.form("dcf_cfg"):
        c1, c2, c3 = st.columns(3)
        scen = c1.selectbox("Scenario", fc.SCENARIOS, index=fc.SCENARIOS.index(cfg.get("scenario") or "base"))
        conv = c2.selectbox("Discounting convention", ["year_end", "mid_year"],
                            index=["year_end", "mid_year"].index(cfg.get("convention") or "year_end"))
        tm = c3.selectbox("Terminal value method", ["gordon", "exit_multiple"],
                          index=["gordon", "exit_multiple"].index(cfg.get("terminal_method") or "gordon"))
        c4, c5, c6 = st.columns(3)
        g = c4.number_input("Terminal growth (decimal)", value=float(cfg["terminal_growth"])
                            if cfg.get("terminal_growth") is not None else 0.0, format="%.4f")
        em = c5.number_input("Exit EV/EBITDA multiple", value=float(cfg.get("exit_multiple") or 0.0))
        ff = c6.number_input("First-period fraction (stub)", 0.01, 1.0, float(cfg.get("first_fraction") or 1.0))
        st.markdown(f"**Equity bridge** ({common.unit_label(a)}) – leave blank to use latest approved balance sheet")
        c7, c8, c9 = st.columns(3)
        cash = c7.number_input(f"Cash (default {common.num(bd['cash'])})", value=cfg.get("cash"), format="%.2f")
        nonop = c8.number_input(f"Non-operating assets (default {common.num(bd['non_operating_assets'])})",
                                value=cfg.get("non_operating_assets"), format="%.2f")
        debt = c9.number_input(f"Borrowings (default {common.num(bd['debt'])})", value=cfg.get("debt"), format="%.2f")
        c10, c11, c12 = st.columns(3)
        dli = c10.number_input("Debt-like items (leases, unfunded liabilities…)", value=float(cfg.get("debt_like_items") or 0))
        nci = c11.number_input("Non-controlling interests", value=float(cfg.get("nci") or 0))
        sh = c12.number_input("Diluted shares (blank = company master)", value=cfg.get("shares"), format="%.0f")
        why = st.text_area("Rationale", cfg.get("rationale", ""))
        if st.form_submit_button("Save DCF configuration"):
            common.act(s, lambda: set_config(s, u, a.id, "dcf", {
                "scenario": scen, "convention": conv, "terminal_method": tm, "terminal_growth": g,
                "exit_multiple": em or None, "first_fraction": ff, "cash": cash, "non_operating_assets": nonop,
                "debt": debt, "debt_like_items": dli, "nci": nci, "shares": sh, "rationale": why}), "Saved (draft)")
            st.rerun()
    if st.button("Approve DCF configuration", icon=":material/verified:"):
        common.act(s, lambda: approve_config(s, u, a.id, "dcf"), "Approved")
        st.rerun()

with t_dcf:
    common.show_exceptions(m["exceptions"], ["DCF", "Forecast"])
    for key, title in (("dcf_fcff", "FCFF discounted at WACC"), ("dcf_fcfe", "FCFE discounted at cost of equity")):
        r = m[key]
        if not r:
            st.info(f"{title}: not available – complete forecast, CAPM/WACC and terminal assumptions.")
            continue
        st.subheader(title)
        with st.container(horizontal=True):
            st.metric("Discount rate", common.pct(r["discount_rate"]), border=True)
            st.metric("PV of cash flows", common.num(r["sum_pv_cash_flows"]), border=True)
            st.metric("PV of terminal value", common.num(r["pv_terminal_value"]), border=True)
            st.metric("TV share", common.pct(r["tv_share"], 1), border=True)
            st.metric("Equity value", common.num(r["equity_value"]), border=True)
            st.metric(f"Per share ({a.currency})", common.num(r["per_share_value"]), border=True)
        st.dataframe(pd.DataFrame(r["schedule"]).rename(columns={"index": "period_label"}), hide_index=True,
                     column_config={"discount_factor": st.column_config.NumberColumn(format="%.4f"),
                                    "cash_flow": st.column_config.NumberColumn(format="%.2f"),
                                    "present_value": st.column_config.NumberColumn(format="%.2f")},
                     alt=f"{title}: discount schedule")
        st.table({k: common.num(v) for k, v in r["bridge"]} | {"Equity value": common.num(r["equity_value"])},
                 border="horizontal", width="content", alt=f"{title}: bridge from operating value to equity value")

with t_mult:
    mm = m["multiples"]
    if not mm:
        st.info("Import a peer set with market data to use the market approach.")
    else:
        mcfg, mrow = get_config(s, a.id, "multiples")
        st.dataframe(mm["peers"][["name", "included", "market_cap", "ev", "ev_ebitda", "ev_revenue", "pe", "source"]],
                     hide_index=True, column_config={k: st.column_config.NumberColumn(format="%.2f")
                                                     for k in ("ev", "ev_ebitda", "ev_revenue", "pe")},
                     alt="Peer valuation multiples")
        st.dataframe(mm["statistics"], alt="Mean, median and range of peer multiples")
        st.caption(f"Subject metrics (latest FY, EBITDA normalised): {', '.join(f'{k}: {common.num(v)}' for k, v in mm['subject_metrics'].items())}")
        rows = [{"multiple": v.get("multiple"), "basis": v.get("basis"), "selected": v.get("selected_multiple"),
                 "subject_metric": v.get("subject_metric"), "equity_value": v.get("equity_value"),
                 "note": v.get("error")} for v in mm["applied"].values()]
        st.dataframe(pd.DataFrame(rows), hide_index=True, alt="Multiples applied to the subject company")
        with st.form("mult"):
            new = {}
            for key, label in (("ev_ebitda", "EV/EBITDA"), ("ev_revenue", "EV/Revenue"), ("pe", "P/E")):
                c1, c2 = st.columns(2)
                stv = c1.selectbox(f"{label} statistic", ["median", "mean"],
                                   index=["median", "mean"].index(mcfg[key].get("statistic", "median")))
                ov = c2.number_input(f"{label} override (blank = statistic)", value=mcfg[key].get("override"))
                new[key] = {"statistic": stv, "override": ov}
            new["rationale"] = st.text_area("Peer selection & multiple rationale", mcfg.get("rationale", ""))
            if st.form_submit_button("Save multiples selection"):
                common.act(s, lambda: set_config(s, u, a.id, "multiples", new), "Saved")
                st.rerun()

with t_nav:
    nv = m["nav"]
    if not nv:
        st.info("Approved balance sheet required.")
    else:
        ncfg, _ = get_config(s, a.id, "nav")
        with st.container(horizontal=True):
            st.metric("Book NAV", common.num(nv["book_nav"]), border=True)
            st.metric("Net fair value adjustments", common.num(nv["net_adjustments"]), border=True)
            st.metric("Adjusted NAV", common.num(nv["adjusted_nav"]), border=True)
        st.caption("Specialist (e.g. land/building) valuations are entered as fair value adjustments with their "
                   "source; they are kept distinct from automated calculations.")
        fva = pd.DataFrame(ncfg.get("fair_value_adjustments") or [],
                           columns=["item", "adjustment", "tax_effect", "source"])
        ed = st.data_editor(fva, num_rows="dynamic", key=f"fva_{a.id}", alt="Fair value adjustments")
        cl = st.number_input("Contingent liabilities provided for", value=float(ncfg.get("contingent_liabilities") or 0))
        if st.button("Save NAV adjustments"):
            common.act(s, lambda: set_config(s, u, a.id, "nav", {
                "fair_value_adjustments": ed.dropna(how="all").to_dict("records"), "contingent_liabilities": cl,
                "rationale": ncfg.get("rationale", "")}), "Saved")
            st.rerun()
