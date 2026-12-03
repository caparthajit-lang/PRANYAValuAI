from datetime import date

import streamlit as st
from sqlalchemy import select

from config import settings
from database.models import Company
from frontend import common
from services import assignments as svc
from services import demo

s = common.session()
u = common.user(s)

with st.container(border=True):
    st.markdown("**Synthetic demonstration**")
    st.caption("Creates a fictitious Indian private manufacturing company with 5 years of audited-style statements, "
               "trial balance, forecasts, peers and dated market data. All values are labelled SYNTHETIC.")
    with st.container(horizontal=True):
        if st.button("Load demo – I will review & approve", icon=":material/science:"):
            aid = common.act(s, lambda: demo.create_demo(s, u, auto_approve=False), "Demo assignment created")
            if aid:
                common.switch_assignment(aid)
        if st.button("Load demo – scripted approvals", icon=":material/fast_forward:",
                     help="Runs the full scripted walkthrough, recording every approval in the audit trail."):
            aid = common.act(s, lambda: demo.create_demo(s, u, auto_approve=True), "Demo created and approved")
            if aid:
                common.switch_assignment(aid)

companies = s.scalars(select(Company).order_by(Company.name)).all()
st.subheader("New valuation assignment")
if not companies:
    st.info("Create a company on **Clients & companies** first (or load the demo).")
else:
    with st.form("new_assignment", border=True):
        comp = st.selectbox("Company", [c.id for c in companies],
                            format_func=lambda i: next(c.name for c in companies if c.id == i))
        title = st.text_input("Assignment title")
        c1, c2, c3, c4 = st.columns(4)
        vdate = c1.date_input("Valuation date", value=date.today())
        rdate = c2.date_input("Report date", value=None)
        cur = c3.selectbox("Currency", ["INR", "USD", "EUR", "GBP"])
        unit = c4.selectbox("Model unit", list(settings.UNIT_FACTORS), index=2)
        purpose = st.text_area("Purpose of valuation", height=70)
        c5, c6 = st.columns(2)
        basis = c5.text_input("Basis of value", placeholder="e.g. Fair value")
        premise = c6.text_input("Premise of value", placeholder="e.g. Going concern")
        interest = st.text_input("Subject interest", placeholder="e.g. 100% equity shares (controlling)")
        framework = st.text_input("Applicable framework / standards (to be confirmed by valuer)")
        users_ = st.text_input("Intended users")
        scope = st.text_area("Scope", height=70)
        valuer = st.text_input("Valuer details")
        if st.form_submit_button("Create assignment", icon=":material/add:"):
            a = common.act(s, lambda: svc.create_assignment(
                s, u, comp, title, vdate, report_date=rdate, currency=cur, unit=unit, purpose=purpose,
                basis_of_value=basis, premise_of_value=premise, subject_interest=interest, framework=framework,
                intended_users=users_, scope=scope, valuer_details=valuer), "Assignment created")
            if a:
                common.switch_assignment(a.id)

a, c = common.active_assignment(s)
if a:
    st.subheader(f"Edit active assignment #{a.id} – {c.name}")
    if a.status == "issued":
        st.info("A report has been issued for this assignment. Issued snapshots remain frozen; edits apply to new versions.")
    with st.form("edit_assignment", border=True):
        title = st.text_input("Title", a.title)
        c1, c2, c3, c4 = st.columns(4)
        vdate = c1.date_input("Valuation date", a.valuation_date)
        rdate = c2.date_input("Report date", a.report_date)
        cur = c3.selectbox("Currency", ["INR", "USD", "EUR", "GBP"], index=["INR", "USD", "EUR", "GBP"].index(a.currency))
        unit = c4.selectbox("Model unit", list(settings.UNIT_FACTORS), index=list(settings.UNIT_FACTORS).index(a.unit))
        purpose = st.text_area("Purpose", a.purpose or "", height=70)
        c5, c6 = st.columns(2)
        basis = c5.text_input("Basis of value", a.basis_of_value or "")
        premise = c6.text_input("Premise of value", a.premise_of_value or "")
        interest = st.text_input("Subject interest", a.subject_interest or "")
        framework = st.text_input("Framework / standards", a.framework or "")
        users_ = st.text_input("Intended users", a.intended_users or "")
        scope = st.text_area("Scope", a.scope or "", height=70)
        valuer = st.text_input("Valuer details", a.valuer_details or "")
        reason = st.text_input("Reason for change (audit trail)")
        if st.form_submit_button("Save changes", icon=":material/save:"):
            notes = common.act(s, lambda: svc.update_assignment(
                s, u, a, reason or "edited", title=title, valuation_date=vdate, report_date=rdate, currency=cur,
                unit=unit, purpose=purpose, basis_of_value=basis, premise_of_value=premise, subject_interest=interest,
                framework=framework, intended_users=users_, scope=scope, valuer_details=valuer), "Saved")
            for n in notes or []:
                st.warning(n, icon=":material/event_repeat:")
