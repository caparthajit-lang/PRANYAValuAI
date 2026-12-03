import pandas as pd
import streamlit as st
from sqlalchemy import select

from database.models import Client, Company
from frontend import common
from services import assignments as svc

s = common.session()
u = common.user(s)

clients = s.scalars(select(Client).order_by(Client.name)).all()
companies = s.scalars(select(Company).order_by(Company.name)).all()

left, right = st.columns(2)
with left, st.form("new_client", clear_on_submit=True, border=True):
    st.markdown("**New client**")
    name = st.text_input("Client name")
    contact = st.text_input("Contact person")
    email = st.text_input("Contact email")
    notes = st.text_area("Notes", height=70)
    if st.form_submit_button("Add client", icon=":material/add:"):
        common.act(s, lambda: svc.create_client(s, u, name, contact_person=contact, contact_email=email, notes=notes),
                   "Client added")
        st.rerun()

with right, st.form("new_company", clear_on_submit=True, border=True):
    st.markdown("**New company**")
    cname = st.text_input("Company name")
    client_id = st.selectbox("Client", [None] + [c.id for c in clients],
                             format_func=lambda i: "—" if i is None else next(c.name for c in clients if c.id == i))
    cin = st.text_input("CIN / registration number (where applicable)")
    sector = st.text_input("Sector")
    currency = st.selectbox("Currency", ["INR", "USD", "EUR", "GBP"])
    listed = st.toggle("Listed company")
    c1, c2, c3 = st.columns(3)
    shares = c1.number_input("Shares outstanding", min_value=0.0, step=1.0, format="%.0f")
    diluted = c2.number_input("Diluted shares", min_value=0.0, step=1.0, format="%.0f")
    fv = c3.number_input("Face value", min_value=0.0, step=1.0)
    perms = st.text_input("Data permissions / confidentiality notes")
    if st.form_submit_button("Add company", icon=":material/add:"):
        common.act(s, lambda: svc.create_company(
            s, u, cname, client_id=client_id, registration_no=cin, sector=sector, currency=currency, listed=listed,
            shares_outstanding=shares or None, diluted_shares=diluted or None, face_value=fv or None,
            data_permissions=perms), "Company added")
        st.rerun()

st.subheader("Companies")
if companies:
    df = pd.DataFrame([{"id": c.id, "name": c.name, "registration_no": c.registration_no, "sector": c.sector,
                        "currency": c.currency, "listed": c.listed, "shares_outstanding": c.shares_outstanding,
                        "diluted_shares": c.diluted_shares, "face_value": c.face_value,
                        "synthetic": c.is_synthetic} for c in companies])
    edited = st.data_editor(df, key="company_editor", hide_index=True, disabled=["id", "synthetic"],
                            column_config={"shares_outstanding": st.column_config.NumberColumn(format="%d"),
                                           "diluted_shares": st.column_config.NumberColumn(format="%d")})
    if st.button("Save company changes", icon=":material/save:"):
        def save():
            for _, r in edited.iterrows():
                comp = s.get(Company, int(r["id"]))
                svc.update_company(s, u, comp, **{k: (None if pd.isna(r[k]) else r[k]) for k in
                                                  ["name", "registration_no", "sector", "currency", "listed",
                                                   "shares_outstanding", "diluted_shares", "face_value"]})
        common.act(s, save, "Company master updated (audited)")
        st.rerun()
else:
    st.caption("No companies yet.")
if clients:
    st.subheader("Clients")
    st.dataframe(pd.DataFrame([{"id": c.id, "name": c.name, "contact": c.contact_person, "created": c.created_at}
                               for c in clients]), hide_index=True, alt="Client master list")
