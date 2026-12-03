import pandas as pd
import streamlit as st

from frontend import common
from services import valuation
from services.core import approve_config, get_config, set_config
from valuation_engine.adjustments import ASSESSMENT_QUESTIONS, apply_discounts

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)
m = valuation.build_model(s, a.id, include_sensitivity=False)

st.subheader("Method reconciliation")
rcfg, rrow = get_config(s, a.id, "reconciliation")
st.markdown(f"Status: {common.status_badge(rrow.status if rrow else 'not set')}")
mat = pd.DataFrame(m["reconciliation"]["matrix"])
mat["weight"] = mat["weight"].astype(float)
ed = st.data_editor(mat, key=f"rec_{a.id}", hide_index=True, disabled=["method", "equity_value"],
                    column_config={"weight": st.column_config.NumberColumn(min_value=0.0, max_value=1.0, format="%.2f"),
                                   "equity_value": st.column_config.NumberColumn(format="%.2f")},
                    alt="Method comparison matrix with editable weights")
total = float(ed["weight"].sum())
(st.success if abs(total - 1) < 1e-9 else st.error)(f"Weights total {total:.0%}")
why = st.text_area("Reconciliation rationale (why each method is selected, weighted or rejected)",
                   rcfg.get("rationale", ""))
with st.container(horizontal=True):
    if st.button("Save weights"):
        common.act(s, lambda: set_config(s, u, a.id, "reconciliation", {
            "weights": {r["method"]: float(r["weight"]) for _, r in ed.iterrows() if r["weight"] > 0},
            "rationale": why}), "Saved (draft)")
        st.rerun()
    if st.button("Approve reconciliation & conclusion", type="primary", icon=":material/verified:"):
        common.act(s, lambda: approve_config(s, u, a.id, "reconciliation"), "Approved")
        st.rerun()
rec = m["reconciliation"]
if rec.get("range_low") is not None:
    st.caption(f"Range across valued methods: {common.num(rec['range_low'])} – {common.num(rec['range_high'])} "
               f"{common.unit_label(a)}. The system does not select the final value; reviewer approval is required.")

st.subheader("DLOC / DLOM assessment")
dcfg, drow = get_config(s, a.id, "discounts")
st.markdown(f"Status: {common.status_badge(drow.status if drow else 'not set')} · No default discount is ever applied.")
with st.form("disc"):
    answers = {k: st.toggle(q, value=bool((dcfg.get("answers") or {}).get(k))) for k, q in ASSESSMENT_QUESTIONS.items()}
    c1, c2, c3 = st.columns(3)
    dloc = c1.number_input("DLOC (decimal)", 0.0, 0.99, float(dcfg.get("dloc") or 0), format="%.4f")
    dlom = c2.number_input("DLOM (decimal)", 0.0, 0.99, float(dcfg.get("dlom") or 0), format="%.4f")
    meth = c3.selectbox("Method", ["sequential", "additive"], index=["sequential", "additive"].index(dcfg.get("method", "sequential")))
    rat = st.text_area("Rationale and evidence (studies, transactions, shareholder agreement terms)", dcfg.get("rationale", ""))
    if st.form_submit_button("Save assessment"):
        common.act(s, lambda: set_config(s, u, a.id, "discounts", {"answers": answers, "dloc": dloc, "dlom": dlom,
                                                                    "method": meth, "rationale": rat}), "Saved (draft)")
        st.rerun()
if st.button("Approve DLOC/DLOM assessment", icon=":material/verified:"):
    common.act(s, lambda: approve_config(s, u, a.id, "discounts"), "Approved")
    st.rerun()
st.caption("Illustration only: two sequential 20% discounts on 100 give "
           f"{apply_discounts(100, 0.2, 0.2)['final_value']:.0f}; additive gives "
           f"{apply_discounts(100, 0.2, 0.2, 'additive')['final_value']:.0f}.")
d = m["discounts"]
if d:
    st.table({k: common.num(v) for k, v in d["steps"]}, border="horizontal", width="content",
             alt="Step-by-step application of DLOC and DLOM to the weighted value")
    for f in d["flags"]:
        st.warning(f)
if m["conclusion"]:
    cc = m["conclusion"]
    st.subheader("Conclusion")
    with st.container(horizontal=True):
        st.metric(f"Equity value ({common.unit_label(a)})", common.num(cc["equity_value"]), border=True)
        st.metric(f"Per share ({a.currency})", common.num(cc["per_share_value"]), border=True)
        st.metric("Approved", "Yes" if cc["approved"] else "No", border=True)
common.show_exceptions(m["exceptions"], ["Reconciliation", "DLOC/DLOM"])
