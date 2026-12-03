import pandas as pd
import streamlit as st
from sqlalchemy import select

from config import settings
from database.models import Document
from frontend import common
from services import documents as svc

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)

st.caption(f"Accepted: {', '.join(sorted(settings.ALLOWED_EXTENSIONS))} · max {settings.MAX_UPLOAD_MB} MB. "
           "Files are validated (extension, signature, size, name), hashed and stored locally. "
           "Nothing is sent to external AI services from this page.")
files = st.file_uploader("Upload source documents", type=[e.lstrip(".") for e in settings.ALLOWED_EXTENSIONS],
                         accept_multiple_files=True, key=f"uploader_{a.id}")
if files and st.button("Ingest uploaded files", icon=":material/upload:", type="primary"):
    for f in files:
        doc = common.act(s, lambda f=f: svc.upload_document(s, u, a.id, f.name, f.getvalue()))
        if doc:
            st.success(f"{doc.filename}: {doc.doc_class}, unit {doc.unit_detected or 'not detected'}, "
                       f"periods {doc.periods_detected or '–'}", icon=":material/task:")

docs = s.scalars(select(Document).where(Document.assignment_id == a.id).order_by(Document.id)).all()
if not docs:
    st.info("No documents uploaded for this assignment yet.")
    st.stop()
st.subheader("Documents")
st.dataframe(pd.DataFrame([{"id": d.id, "file": d.filename, "type": d.file_type, "class": d.doc_class,
                            "audited": d.audited_status, "unit": d.unit_detected, "periods": d.periods_detected,
                            "status": d.status, "uploaded_by": d.uploaded_by, "uploaded_at": d.uploaded_at,
                            "sha256": d.sha256[:16] + "…", "notes": d.extraction_notes} for d in docs]),
             hide_index=True, alt="Uploaded documents with classification and extraction status")

sel = st.selectbox("Preview document", [d.id for d in docs],
                   format_func=lambda i: next(d.filename for d in docs if d.id == i))
doc = s.get(Document, sel)
with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.markdown(f"**{doc.filename}** · {doc.size_bytes:,} bytes")
        if st.button("Re-run extraction", icon=":material/refresh:"):
            n = common.act(s, lambda: svc.extract_document(s, u, doc), "Extraction re-run")
            if n is not None:
                st.rerun()
    if doc.extraction_notes:
        st.warning(doc.extraction_notes)
    ext = svc.extracted_frame(s, a.id)
    ext = ext[ext["document"] == doc.filename] if not ext.empty else ext
    if ext.empty:
        st.caption("No values extracted from this document.")
    else:
        st.dataframe(ext.drop(columns=["document"]), hide_index=True,
                     column_config={"confidence": st.column_config.ProgressColumn(min_value=0, max_value=1),
                                    "value": st.column_config.NumberColumn(format="%.2f")},
                     alt="Extracted values with source references and confidence")
        st.caption("Values become part of the model only after mapping and approval on **Financial mapping**.")
