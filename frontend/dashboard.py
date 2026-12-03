import pandas as pd
import streamlit as st
from sqlalchemy import func, select

from database.models import CapmParameter, ForecastAssumption, NormalisationAdjustment, ReportVersion
from frontend import common
from services import valuation
from services.assignments import list_assignments

s = common.session()
st.caption("Professional decision-support for company valuation, CAPM/WACC and automated reporting.")
rows = list_assignments(s)
if not rows:
    st.info("No assignments yet. Go to **Assignments** to create one or load the synthetic demo.",
            icon=":material/rocket_launch:")
    st.page_link("frontend/assignments.py", label="Open Assignments", icon=":material/assignment:")
    common.disclaimer()
    st.stop()

pending_params = s.scalar(select(func.count()).select_from(CapmParameter)
                          .where(CapmParameter.status.in_(["draft", "review_required"]))) or 0
pending_drivers = s.scalar(select(func.count()).select_from(ForecastAssumption)
                           .where(ForecastAssumption.status == "draft")) or 0
pending_norm = s.scalar(select(func.count()).select_from(NormalisationAdjustment)
                        .where(NormalisationAdjustment.status == "draft")) or 0
issued = s.scalar(select(func.count()).select_from(ReportVersion).where(ReportVersion.status == "issued")) or 0

with st.container(horizontal=True):
    st.metric("Assignments", len(rows), border=True)
    st.metric("Pending parameter reviews", pending_params, border=True)
    st.metric("Pending driver/normalisation approvals", pending_drivers + pending_norm, border=True)
    st.metric("Issued reports", issued, border=True)

st.subheader("Assignments")
st.dataframe(pd.DataFrame([{"ID": a.id, "Company": c.name, "Title": a.title, "Valuation date": a.valuation_date,
                            "Status": a.status, "Synthetic": a.is_synthetic} for a, c in rows]),
             hide_index=True, alt="List of valuation assignments with status")

a, c = common.active_assignment(s)
if a:
    st.subheader(f"Active: {c.name}")
    m = valuation.build_model(s, a.id, include_sensitivity=False)
    summ = valuation.model_summary(m)
    with st.container(horizontal=True):
        st.metric("Cost of equity", common.pct(summ.get("ke")), border=True)
        st.metric("WACC", common.pct(summ.get("wacc")), border=True)
        st.metric(f"Concluded equity ({common.unit_label(a)})", common.num(summ.get("equity_value")), border=True)
        st.metric(f"Value per share ({a.currency})", common.num(summ.get("per_share_value")), border=True)
    with st.container(border=True):
        st.markdown("**Readiness checklist**")
        for item in valuation.approval_checklist(s, a.id, m):
            icon = ":material/check_circle:" if item["complete"] else ":material/radio_button_unchecked:"
            st.markdown(f"{icon} {item['item']}" + ("" if item["complete"] or not item["detail"]
                                                     else f" – _{item['detail']}_"))
    high = [e for e in m["exceptions"] if e["severity"] in ("high", "medium")]
    if high:
        with st.expander(f"Open exceptions ({len(high)})"):
            common.show_exceptions(high)
    recent = s.scalars(select(ReportVersion).order_by(ReportVersion.id.desc()).limit(5)).all()
    if recent:
        st.markdown("**Recent reports**")
        st.dataframe(pd.DataFrame([{"Assignment": r.assignment_id, "Version": r.version, "Status": r.status,
                                    "Created": r.created_at, "Issued by": r.issued_by} for r in recent]),
                     hide_index=True, alt="Most recent report versions")
common.disclaimer()
