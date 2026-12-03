import pandas as pd
import streamlit as st

from financial_engine.analysis import RATIO_FORMULAS, derived_lines, normalised_ebitda, ratio_analysis
from financial_engine.taxonomy import CANONICAL_ITEMS
from frontend import common
from services import documents, financials

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)
hist = documents.historical_frame(s, a.id)
if hist.empty:
    st.info("Approve historical financials on **Financial mapping** first.")
    st.stop()

d = derived_lines(hist)
ratios = ratio_analysis(hist)
last = hist.columns[-1]
with st.container(horizontal=True):
    st.metric(f"Revenue {last}", common.num(hist.at["revenue", last]),
              delta=common.pct(ratios.at["revenue_growth", last]), border=True)
    st.metric(f"EBITDA margin {last}", common.pct(ratios.at["ebitda_margin", last]), border=True)
    st.metric("Net debt", common.num(d.at["net_debt", last]), border=True)
    st.metric("Cash conversion (CFO/EBITDA)", common.pct(ratios.at["cash_conversion", last]), border=True)

chart_df = pd.DataFrame({"period": hist.columns, "Revenue": hist.loc["revenue"].values,
                         "EBITDA": d.loc["ebitda"].values, "PAT": hist.loc["pat"].values})
st.echarts_chart({
    "legend": {}, "tooltip": {"trigger": "axis", "valueFormatter": "%,.0f"},
    "dataset": {"source": chart_df}, "xAxis": {"type": "category"}, "yAxis": {"name": common.unit_label(a)},
    "series": [{"type": "bar", "encode": {"x": "period", "y": "Revenue"}, "name": "Revenue"},
               {"type": "line", "encode": {"x": "period", "y": "EBITDA"}, "name": "EBITDA"},
               {"type": "line", "encode": {"x": "period", "y": "PAT"}, "name": "PAT"}]},
    alt="Revenue, EBITDA and PAT trend across historical periods")

t1, t2, t3 = st.tabs(["Ratios", "Derived lines", "Normalisation"])
with t1:
    rt = ratios.copy()
    rt.insert(0, "formula", [RATIO_FORMULAS.get(k, "") for k in rt.index])
    st.dataframe(rt, column_config={p: st.column_config.NumberColumn(format="%.4f") for p in hist.columns},
                 alt="Historical ratio analysis with formulas")
    st.caption("Ratios are deterministic calculations on approved data; blanks mean an input is missing (not filled).")
with t2:
    st.dataframe(d, alt="EBITDA, EBIT, debt, net debt and working capital by period")
with t3:
    adjs = financials.normalisations(s, a.id)
    approved = [{"period": x.period, "amount": x.amount} for x in adjs if x.status == "approved"]
    st.dataframe(normalised_ebitda(hist, approved), alt="Reported versus normalised EBITDA")
    if adjs:
        st.dataframe(pd.DataFrame([{"id": x.id, "period": x.period, "line_item": x.line_item, "amount": x.amount,
                                    "reason": x.reason, "evidence": x.evidence, "status": x.status,
                                    "approved_by": x.approved_by} for x in adjs]), hide_index=True,
                     alt="Normalisation adjustment schedule")
        with st.container(horizontal=True, vertical_alignment="bottom"):
            pick = st.selectbox("Adjustment", [x.id for x in adjs])
            if st.button("Approve", icon=":material/verified:"):
                common.act(s, lambda: financials.approve_normalisation(s, u, pick), "Approved")
                st.rerun()
            if st.button("Delete", icon=":material/delete:"):
                common.act(s, lambda: financials.delete_normalisation(s, u, pick), "Deleted")
                st.rerun()
    with st.form("norm", clear_on_submit=True):
        st.markdown("**Add normalisation adjustment** (positive amount increases normalised EBITDA)")
        c1, c2, c3 = st.columns(3)
        per = c1.selectbox("Period", list(hist.columns))
        item = c2.selectbox("Line item", ["other_expenses", "employee_expenses", "cost_of_materials", "revenue"],
                            format_func=lambda k: CANONICAL_ITEMS[k][0])
        amt = c3.number_input("Amount", format="%.2f")
        reason = st.text_input("Reason (non-recurring nature)")
        ev = st.text_input("Evidence reference")
        if st.form_submit_button("Add adjustment"):
            common.act(s, lambda: financials.add_normalisation(s, u, a.id, per, item, amt, reason, ev), "Added as draft")
            st.rerun()
