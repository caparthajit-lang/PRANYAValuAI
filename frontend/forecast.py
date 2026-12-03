import pandas as pd
import streamlit as st

from financial_engine import forecast as fc
from frontend import common
from services import documents, financials
from services.core import ValidationFailed

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)
hist = documents.historical_frame(s, a.id)
if hist.empty:
    st.info("Approve historical financials first – opening balances come from the latest approved year.")
    st.stop()

with st.expander("Import drivers from CSV (scenario, driver, year_index, value, rationale)"):
    up = st.file_uploader("Driver file", type=["csv"], key="drv_up")
    src = st.text_input("Source description", "Management projections")
    if up and st.button("Import drivers"):
        n = common.act(s, lambda: financials.import_drivers_csv(s, u, a.id, up.getvalue(), src), "Drivers imported")
        if n:
            st.rerun()

scenario = st.segmented_control("Scenario", fc.SCENARIOS, default="base", key="fc_scen") or "base"
vals, stat = financials.drivers_frame(s, a.id, scenario)
if vals.empty:
    n_years = st.number_input("Explicit forecast years", 3, 10, 5)
    if st.button("Create blank driver table"):
        def init():
            for d in fc.DRIVERS:
                for y in range(1, n_years + 1):
                    financials.set_driver(s, u, a.id, scenario, d, y, 0.0, "initialised blank")
        common.act(s, init, "Driver table created – enter values")
        st.rerun()
    st.stop()

labels = financials.forecast_period_labels(hist.columns[-1], vals.shape[1])
n_draft = int((stat != "approved").sum().sum())
st.markdown(f"Driver status: {common.status_badge('approved' if n_draft == 0 else 'draft')} "
            f"({n_draft} draft cell(s)) · edits reset approval for the changed cell")
edit_df = vals.copy()
edit_df.columns = labels
edit_df.insert(0, "description", [fc.DRIVERS[k] for k in edit_df.index])
edited = st.data_editor(edit_df, key=f"drv_{a.id}_{scenario}", disabled=["description"],
                        column_config={lab: st.column_config.NumberColumn(format="%.4f") for lab in labels},
                        alt="Forecast drivers by year (decimals; net borrowing in model units)")
reason = st.text_input("Reason for changes (audit trail)", key="drv_reason")
with st.container(horizontal=True):
    if st.button("Save driver changes", icon=":material/save:"):
        def save():
            for k in fc.DRIVERS:
                for j, lab in enumerate(labels, start=1):
                    v = float(edited.at[k, lab])
                    if abs(v - float(vals.at[k, j])) > 1e-12:
                        financials.set_driver(s, u, a.id, scenario, k, j, v, reason or "edited in UI")
        common.act(s, save, "Drivers saved (draft)")
        st.rerun()
    if st.button(f"Approve {scenario} scenario", icon=":material/verified:", type="primary"):
        common.act(s, lambda: financials.approve_scenario(s, u, a.id, scenario), "Scenario approved")
        st.rerun()

try:
    res = financials.run_forecast(s, a.id, hist, scenario)
except (ValidationFailed, ValueError) as e:
    st.error(str(e))
    st.stop()
for w in res.warnings:
    st.warning(w)
st.subheader("Forecast outputs")
st.dataframe(res.table, column_config={p: st.column_config.NumberColumn(format="%.2f") for p in res.table.columns},
             alt="Forecast statements and free cash flows")
fails = [ch for ch in res.checks if ch["status"] != "pass"]
st.markdown(("All forecast integrity checks pass (PPE roll-forward, debt roll-forward, FCFF build)."
             if not fails else f"{len(fails)} forecast check failure(s)."))

cmp = []
for sc in fc.SCENARIOS:
    try:
        r = financials.run_forecast(s, a.id, hist, sc)
        cmp.append({"scenario": sc, **{p: r.table.at["fcff", p] for p in r.table.columns}})
    except (ValidationFailed, ValueError):
        pass
if cmp:
    cdf = pd.DataFrame(cmp).set_index("scenario").T.reset_index().rename(columns={"index": "period"})
    st.echarts_chart({"legend": {}, "tooltip": {"trigger": "axis", "valueFormatter": "%,.0f"},
                      "dataset": {"source": cdf}, "xAxis": {"type": "category"}, "yAxis": {"name": "FCFF"},
                      "series": [{"type": "line", "name": sc, "encode": {"x": "period", "y": sc}}
                                 for sc in cdf.columns[1:]]},
                     alt="Free cash flow to firm by scenario")
