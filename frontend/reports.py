from pathlib import Path

import pandas as pd
import streamlit as st

from config import settings
from frontend import common
from report_engine.content import NARRATIVE_SECTIONS, SECTIONS, TEMPLATES
from services import reporting, valuation

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)

t_narr, t_gen, t_ver = st.tabs(["Narrative sections", "Generate", "Versions & issue"])
with t_narr:
    st.caption("Narratives are written or reviewed by the professional. Text containing [REVIEW REQUIRED] cannot be "
               "approved. AI drafts are saved here as drafts only.")
    narr = reporting.get_narratives(s, a.id)
    sec = st.selectbox("Section", list(NARRATIVE_SECTIONS) + ["executive_commentary"],
                       format_func=lambda k: NARRATIVE_SECTIONS.get(k, "Executive commentary"))
    row = narr.get(sec)
    if row:
        st.markdown(f"{common.status_badge(row.status)} · origin: {row.origin} · by {row.updated_by}")
    txt = st.text_area("Text", row.text if row else "", height=180, key=f"narr_{a.id}_{sec}")
    with st.container(horizontal=True):
        if st.button("Save narrative"):
            common.act(s, lambda: reporting.save_narrative(s, u, a.id, sec, txt), "Saved")
            st.rerun()
        if st.button("Approve narrative", icon=":material/verified:"):
            common.act(s, lambda: reporting.approve_narrative(s, u, a.id, sec), "Approved")
            st.rerun()

with t_gen:
    m = valuation.build_model(s, a.id)
    chk = valuation.approval_checklist(s, a.id, m)
    done = sum(x["complete"] for x in chk)
    st.progress(done / len(chk), text=f"Approval checklist {done}/{len(chk)} – drafts can be generated anytime; "
                                     "issue requires all items")
    tpl = st.selectbox("Template", list(TEMPLATES), format_func=lambda k: TEMPLATES[k])
    secs = st.pills("Sections", [k for k, _ in SECTIONS], selection_mode="multi", default=[k for k, _ in SECTIONS],
                    format_func=lambda k: dict(SECTIONS)[k]) if tpl == "full" else None
    gaps = reporting.readiness_gaps(m, tpl)
    allow_incomplete = False
    if gaps:
        st.warning("The report cannot be completed yet. Complete these inputs first:\n\n"
                   + "\n".join(f"- {g}" for g in gaps))
        allow_incomplete = st.checkbox("Generate an incomplete working draft anyway (gaps marked [REVIEW REQUIRED])")
    else:
        st.success("All inputs needed for a complete report are available.")
    if st.button("Generate draft DOCX + PDF + XLSX", type="primary", icon=":material/description:",
                 disabled=bool(gaps) and not allow_incomplete):
        with st.spinner("Generating report and working papers…"):
            rv = common.act(s, lambda: reporting.generate_version(s, u, a.id, tpl, secs, allow_incomplete),
                            "Draft generated")
        if rv:
            st.session_state["last_rv"] = rv.id
            st.rerun()

with t_ver:
    vers = reporting.versions(s, a.id)
    if not vers:
        st.info("No report versions yet.")
        st.stop()
    st.dataframe(pd.DataFrame([{"version": v.version, "status": v.status, "template": v.template,
                                "created_by": v.created_by, "created_at": v.created_at, "issued_by": v.issued_by,
                                "issued_at": v.issued_at, "snapshot_hash": v.snapshot_hash[:16] + "…",
                                "qc": "pass" if all(x["result"] == "pass" for x in (v.qc_result or {}).get("checks", []))
                                else "FAIL"} for v in vers]), hide_index=True, alt="Report versions")
    pick = st.selectbox("Version", [v.id for v in vers], format_func=lambda i: f"v{next(v.version for v in vers if v.id == i)}")
    rv = next(v for v in vers if v.id == pick)
    with st.container(horizontal=True):
        for label, p, mime in (("DOCX", rv.docx_path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                               ("PDF", rv.pdf_path, "application/pdf"),
                               ("XLSX", rv.xlsx_path, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")):
            if p and Path(p).exists():
                st.download_button(f"Download {label}", Path(p).read_bytes(), file_name=Path(p).name, mime=mime,
                                   icon=":material/download:", key=f"dl_{label}_{rv.id}")
    st.markdown("**Quality-control checklist (Prompt J – deterministic)**")
    st.dataframe(pd.DataFrame((rv.qc_result or {}).get("checks", [])), hide_index=True,
                 alt="Report versus engine and Excel reconciliation checks")
    if rv.status == "draft":
        cm = st.text_input("Reviewer sign-off comment")
        if st.button("Issue this version", type="primary", icon=":material/approval:"):
            common.act(s, lambda: reporting.issue_version(s, u, rv.id, cm), "Report issued – snapshot frozen")
            st.rerun()
    else:
        st.success(f"Issued by {rv.issued_by} on {rv.issued_at}. Snapshot hash {rv.snapshot_hash}")
        if st.button("Reproduce from frozen snapshot", icon=":material/replay:"):
            out = settings.OUTPUT_DIR / str(a.id) / f"v{rv.version}" / "reproduced"
            paths = common.act(s, lambda: reporting.reproduce_version(rv, out), "Reproduced from snapshot")
            if paths:
                snap_concl = (rv.snapshot["model"].get("conclusion") or {})
                st.info(f"Reproduced without recalculation. Snapshot equity value: "
                        f"{common.num(snap_concl.get('equity_value'))}; files in {out}")
