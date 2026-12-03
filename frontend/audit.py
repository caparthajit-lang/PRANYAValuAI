import pandas as pd
import streamlit as st
from sqlalchemy import select

from database.models import Approval, AuditEvent
from frontend import common

s = common.session()
a, c = common.active_assignment(s)
scope = st.segmented_control("Scope", ["Active assignment", "All events"],
                             default="Active assignment" if a else "All events") or "All events"
q = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(2000)
if scope == "Active assignment" and a:
    q = q.where(AuditEvent.assignment_id == a.id)
ev = s.scalars(q).all()
df = pd.DataFrame([{"ts": e.ts, "actor": e.actor, "assignment": e.assignment_id, "object": e.object_type,
                    "object_id": e.object_id, "field": e.field, "old": e.old_value, "new": e.new_value,
                    "reason": e.reason, "source": e.source, "approval": e.approval_status} for e in ev])
if df.empty:
    st.info("No audit events yet.")
    st.stop()
objs = st.multiselect("Object types", sorted(df["object"].unique()))
if objs:
    df = df[df["object"].isin(objs)]
st.dataframe(df, hide_index=True, alt="Audit trail of changes, overrides and approvals")
st.download_button("Export audit trail (CSV)", df.to_csv(index=False).encode(), "audit_trail.csv", "text/csv",
                   icon=":material/download:")
if a:
    ap = s.scalars(select(Approval).where(Approval.assignment_id == a.id).order_by(Approval.id.desc())).all()
    st.subheader("Approvals")
    st.dataframe(pd.DataFrame([{"ts": x.ts, "actor": x.actor, "object": x.object_type, "ref": x.object_ref,
                                "decision": x.decision, "comment": x.comment} for x in ap]), hide_index=True,
                 alt="Approval decisions for the active assignment")
