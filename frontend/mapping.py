import pandas as pd
import streamlit as st

from config import settings
from financial_engine.analysis import reconciliation_checks
from financial_engine.taxonomy import CANONICAL_ITEMS
from frontend import common
from services import documents as svc

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)

pending = svc.extracted_frame(s, a.id, "extracted")
tab_review, tab_manual, tab_model = st.tabs(["Review extracted values", "Manual entry", "Approved model data"])

with tab_review:
    if pending.empty:
        st.info("No extracted values awaiting review.")
    else:
        docs = sorted(pending["document"].unique())
        doc = st.selectbox("Document", docs)
        view = pending[pending["document"] == doc].copy()
        units = [u_ for u_ in view["unit"].dropna().unique()]
        doc_unit = units[0] if units else None
        c1, c2 = st.columns(2)
        src_unit = c1.selectbox("Document unit", list(settings.UNIT_FACTORS),
                                index=list(settings.UNIT_FACTORS).index(doc_unit) if doc_unit in settings.UNIT_FACTORS
                                else list(settings.UNIT_FACTORS).index(a.unit),
                                help="Detected from the document where possible – confirm before approval.")
        factor = settings.UNIT_FACTORS[src_unit] / settings.UNIT_FACTORS[a.unit]
        c2.metric("Conversion to model unit", f"× {factor:g}", help=f"{src_unit} → {a.unit}")
        only_review = st.toggle("Show only items needing review", value=False)
        if only_review:
            view = view[view["review_required"]]
        view.insert(0, "approve", ~view["review_required"])
        edited = st.data_editor(
            view, key=f"map_editor_{a.id}_{doc}", hide_index=True,
            disabled=["id", "document", "original_label", "period", "value", "unit", "source_ref", "confidence",
                      "review_required", "status"],
            column_config={
                "approve": st.column_config.CheckboxColumn("Approve"),
                "mapped_item": st.column_config.SelectboxColumn("Mapped to", options=list(CANONICAL_ITEMS)),
                "confidence": st.column_config.ProgressColumn(min_value=0, max_value=1),
                "id": None, "document": None, "status": None},
            alt="Extracted values: map to the standard taxonomy and tick to approve")
        if st.button("Save mappings and approve ticked rows", type="primary", icon=":material/verified:"):
            def go():
                for _, r in edited.iterrows():
                    orig = view.loc[view["id"] == r["id"], "mapped_item"].iloc[0]
                    if r["mapped_item"] != orig:
                        svc.save_mapping(s, u, int(r["id"]), r["mapped_item"])
                ids = edited.loc[edited["approve"], "id"].astype(int).tolist()
                return svc.approve_extracted(s, u, a.id, ids, factor)
            res = common.act(s, go)
            if res:
                st.success(f"{res['approved']} value(s) approved into the model.")
                for sk in res["skipped"]:
                    st.warning(sk)

with tab_manual:
    st.caption("Manual values are marked 'manual' and must cite evidence. Nothing is filled automatically.")
    with st.form("manual_entry", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        item = c1.selectbox("Line item", list(CANONICAL_ITEMS), format_func=lambda k: CANONICAL_ITEMS[k][0])
        period = c2.text_input("Period", placeholder="FY2025")
        value = c3.number_input(f"Value ({common.unit_label(a)})", format="%.2f")
        origin = st.segmented_control("Origin", ["manual", "reclassified", "inferred"], default="manual")
        src = st.text_input("Source / evidence reference")
        if st.form_submit_button("Save value", icon=":material/save:"):
            if not period.upper().startswith("FY"):
                st.error("Period must look like FY2025")
            else:
                common.act(s, lambda: svc.upsert_historical(s, u, a.id, period.upper(), item, value, origin or "manual",
                                                            src, "manual entry"), "Saved")

with tab_model:
    hist = svc.historical_frame(s, a.id)
    if hist.empty:
        st.info("No approved financial data yet.")
    else:
        disp = hist.copy()
        disp.index = [CANONICAL_ITEMS.get(k, (k,))[0] for k in disp.index]
        st.dataframe(disp, alt="Approved historical financial data in model units")
        st.markdown("**Reconciliation checks**")
        chk = pd.DataFrame([x.__dict__ for x in reconciliation_checks(hist)])
        st.dataframe(chk, hide_index=True, column_config={"status": st.column_config.TextColumn()},
                     alt="Balance sheet, P&L and cash-flow reconciliation results")
        with st.expander("Provenance of every approved value"):
            st.dataframe(svc.historical_provenance(s, a.id), hide_index=True,
                         alt="Source reference and approver for each approved value")
