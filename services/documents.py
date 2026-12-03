"""Document upload, extraction persistence, review/approval into historical financials."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from config import settings
from database.models import (Document, DocumentChunk, ExtractedFinancial, FinancialMapping, HistoricalFinancial,
                             User)
from document_engine import parsers
from financial_engine.taxonomy import CANONICAL_ITEMS
from services.core import ValidationFailed, audit, require_approver


def user_mappings(session: Session) -> dict[str, str]:
    return {m.original_label: m.mapped_item for m in session.scalars(select(FinancialMapping)).all()}


def upload_document(session: Session, user: User, assignment_id: int, filename: str, content: bytes) -> Document:
    ext = parsers.validate_upload(filename, content)
    digest = parsers.sha256(content)
    existing = session.scalar(select(Document).where(Document.assignment_id == assignment_id,
                                                     Document.sha256 == digest))
    if existing:
        raise ValidationFailed(f"This file was already uploaded as '{existing.filename}' (document #{existing.id})")
    folder = settings.UPLOAD_DIR / str(assignment_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{digest[:12]}_{parsers.safe_filename(filename)}"
    path.write_bytes(content)
    doc = Document(assignment_id=assignment_id, filename=parsers.safe_filename(filename), stored_path=str(path),
                   file_type=ext.lstrip("."), sha256=digest, size_bytes=len(content), uploaded_by=user.username)
    session.add(doc)
    session.flush()
    audit(session, user.username, assignment_id, "document", doc.id, "uploaded", None, doc.filename,
          source=f"sha256:{digest}")
    extract_document(session, user, doc, content)
    return doc


def extract_document(session: Session, user: User, doc: Document, content: bytes | None = None) -> int:
    content = content if content is not None else open(doc.stored_path, "rb").read()
    session.execute(delete(ExtractedFinancial).where(ExtractedFinancial.document_id == doc.id,
                                                     ExtractedFinancial.status == "extracted"))
    session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    res = parsers.parse_document(doc.filename, content, user_mappings(session))
    for r in res.rows:
        session.add(ExtractedFinancial(
            assignment_id=doc.assignment_id, document_id=doc.id, original_label=r.original_label[:300],
            mapped_item=r.mapped_item, period=r.period, value=r.value, raw_text=r.raw_text[:80],
            unit=res.unit, source_ref=r.source_ref[:120], confidence=r.confidence,
            review_required=r.review_required))
    for page_ref, text in res.chunks:
        for i in range(0, len(text), 1500):
            session.add(DocumentChunk(document_id=doc.id, assignment_id=doc.assignment_id,
                                      page_ref=page_ref, text=text[i:i + 1500]))
    doc.doc_class, doc.audited_status = res.doc_class, res.audited_status
    doc.unit_detected = res.unit
    doc.periods_detected = ", ".join(res.periods)
    doc.extraction_notes = "\n".join(res.notes) or None
    doc.status = "extracted" if res.rows else "stored"
    audit(session, user.username, doc.assignment_id, "document", doc.id, "extraction", None,
          f"{len(res.rows)} values extracted", source=doc.filename)
    session.flush()
    return len(res.rows)


def extracted_frame(session: Session, assignment_id: int, status: str | None = None) -> pd.DataFrame:
    q = select(ExtractedFinancial, Document.filename).join(Document, Document.id == ExtractedFinancial.document_id)\
        .where(ExtractedFinancial.assignment_id == assignment_id)
    if status:
        q = q.where(ExtractedFinancial.status == status)
    rows = session.execute(q.order_by(ExtractedFinancial.id)).all()
    return pd.DataFrame([{
        "id": e.id, "document": fn, "original_label": e.original_label, "mapped_item": e.mapped_item,
        "period": e.period, "value": e.value, "unit": e.unit, "source_ref": e.source_ref,
        "confidence": e.confidence, "review_required": e.review_required, "status": e.status}
        for e, fn in rows])


def save_mapping(session: Session, user: User, extracted_id: int, mapped_item: str | None) -> None:
    e = session.get(ExtractedFinancial, extracted_id)
    if e is None or e.mapped_item == mapped_item:
        return
    if mapped_item is not None and mapped_item not in CANONICAL_ITEMS:
        raise ValidationFailed(f"Unknown canonical item {mapped_item}")
    audit(session, user.username, e.assignment_id, "extracted_financial", e.id, "mapped_item", e.mapped_item,
          mapped_item, "user mapping")
    e.mapped_item = mapped_item
    if mapped_item:
        m = session.scalar(select(FinancialMapping).where(FinancialMapping.original_label == e.original_label))
        if m:
            m.mapped_item = mapped_item
        else:
            session.add(FinancialMapping(original_label=e.original_label, mapped_item=mapped_item,
                                         created_by=user.username))


def approve_extracted(session: Session, user: User, assignment_id: int, ids: list[int],
                      unit_factor_to_model: float = 1.0) -> dict:
    """Move mapped extracted values into approved historical financials (with source references).

    unit_factor_to_model converts the document unit into the assignment's model unit.
    """
    require_approver(user)
    added, skipped = 0, []
    for eid in ids:
        e = session.get(ExtractedFinancial, eid)
        if e is None or e.assignment_id != assignment_id:
            continue
        if not e.mapped_item or e.value is None:
            skipped.append(f"{e.original_label} {e.period}: unmapped or blank value")
            continue
        if e.period == "TB" or not e.period.startswith("FY"):
            skipped.append(f"{e.original_label}: no period")
            continue
        doc = session.get(Document, e.document_id)
        value = e.value * unit_factor_to_model
        upsert_historical(session, user, assignment_id, e.period, e.mapped_item, value, "extracted",
                          f"{doc.filename if doc else ''} | {e.source_ref} | '{e.original_label}'")
        e.status = "approved"
        added += 1
    return {"approved": added, "skipped": skipped}


def upsert_historical(session: Session, user: User, assignment_id: int, period: str, item: str, value: float,
                      origin: str, source_ref: str | None, reason: str = "approved into model") -> None:
    if item not in CANONICAL_ITEMS:
        raise ValidationFailed(f"Unknown line item {item}")
    if origin == "manual" and not source_ref:
        raise ValidationFailed("Manual entries require a source / evidence reference")
    row = session.scalar(select(HistoricalFinancial).where(
        HistoricalFinancial.assignment_id == assignment_id, HistoricalFinancial.period == period,
        HistoricalFinancial.line_item == item))
    now = datetime.now().replace(microsecond=0)
    if row is None:
        session.add(HistoricalFinancial(assignment_id=assignment_id, period=period, line_item=item, value=value,
                                        origin=origin, source_ref=source_ref, approved_by=user.username,
                                        approved_at=now))
        audit(session, user.username, assignment_id, "historical_financial", f"{item}@{period}", "value", None,
              value, reason, source_ref, "approved")
    elif row.value != value or row.origin != origin:
        audit(session, user.username, assignment_id, "historical_financial", f"{item}@{period}", "value",
              row.value, value, reason, source_ref, "approved")
        row.value, row.origin, row.source_ref = value, origin, source_ref
        row.approved_by, row.approved_at = user.username, now
    session.flush()


def historical_frame(session: Session, assignment_id: int) -> pd.DataFrame:
    rows = session.scalars(select(HistoricalFinancial).where(HistoricalFinancial.assignment_id == assignment_id)).all()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([{"period": r.period, "item": r.line_item, "value": r.value} for r in rows])
    wide = df.pivot_table(index="item", columns="period", values="value", aggfunc="last")
    return wide[sorted(wide.columns)]


def historical_provenance(session: Session, assignment_id: int) -> pd.DataFrame:
    rows = session.scalars(select(HistoricalFinancial).where(HistoricalFinancial.assignment_id == assignment_id)
                           .order_by(HistoricalFinancial.line_item, HistoricalFinancial.period)).all()
    return pd.DataFrame([{"line_item": r.line_item, "period": r.period, "value": r.value, "origin": r.origin,
                          "source_ref": r.source_ref, "approved_by": r.approved_by, "approved_at": r.approved_at}
                         for r in rows])
