"""Report versions: generation, deterministic QC (Prompt J), issue gating and immutable snapshots."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from config import settings
from database.models import Assignment, ReportDisclosure, ReportVersion, User
from report_engine import content, docx_renderer, pdf_renderer, xlsx_workbook
from report_engine.fmt import dt, num, pct
from services import valuation
from services.core import ValidationFailed, audit, record_approval, require_approver


# --------------------------------------------------------------------------- narratives
def get_narratives(session: Session, assignment_id: int) -> dict[str, ReportDisclosure]:
    rows = session.scalars(select(ReportDisclosure).where(ReportDisclosure.assignment_id == assignment_id)
                           .order_by(ReportDisclosure.id)).all()
    return {r.section: r for r in rows}


def save_narrative(session: Session, user: User, assignment_id: int, section: str, text: str,
                   origin: str = "user") -> None:
    row = get_narratives(session, assignment_id).get(section)
    if row is None:
        session.add(ReportDisclosure(assignment_id=assignment_id, section=section, text=text, origin=origin,
                                     updated_by=user.username))
        audit(session, user.username, assignment_id, "narrative", section, "text", None, text[:200], origin)
    elif row.text != text:
        audit(session, user.username, assignment_id, "narrative", section, "text", row.text[:200], text[:200], origin)
        row.text, row.origin, row.status = text, origin, "draft"
        row.updated_by, row.updated_at = user.username, datetime.now().replace(microsecond=0)
    session.flush()


def approve_narrative(session: Session, user: User, assignment_id: int, section: str) -> None:
    row = get_narratives(session, assignment_id).get(section)
    if row is None:
        raise ValidationFailed("Narrative not saved")
    if "[REVIEW REQUIRED]" in row.text:
        raise ValidationFailed("Narrative still contains [REVIEW REQUIRED] markers")
    record_approval(session, user, assignment_id, "narrative", section)
    row.status = "approved"


# --------------------------------------------------------------------------- generation
def _hash(snap: dict) -> str:
    return hashlib.sha256(json.dumps(snap, sort_keys=True, default=str).encode()).hexdigest()


def _render(snap_bundle: dict, out_dir: Path, status: str, report_id: str) -> dict[str, Path]:
    snap = snap_bundle["model"]
    out_dir.mkdir(parents=True, exist_ok=True)
    blocks = content.build_report(snap, snap_bundle["narratives"], snap_bundle["template"], status, report_id,
                                  snap_bundle.get("sections"), out_dir)
    header = f"{snap['company']['name']} – Valuation as at {dt(snap['assignment']['valuation_date'])}"
    tag = "ISSUED" if status == "ISSUED" else "DRAFT"
    docx_p = docx_renderer.render_docx(blocks, out_dir / f"{report_id}_{tag}.docx", header, status)
    pdf_p = pdf_renderer.render_pdf(blocks, out_dir / f"{report_id}_{tag}.pdf", header, status)
    xlsx_p = xlsx_workbook.build_workbook(snap, out_dir / f"{report_id}_workpapers.xlsx",
                                          (snap.get("historical") or {}).get("provenance"))
    return {"docx": docx_p, "pdf": pdf_p, "xlsx": xlsx_p}


def readiness_gaps(model: dict, template: str = "full") -> list[str]:
    """Inputs that must be completed before a complete report can be generated (empty list = ready)."""
    if template == "capm_annexure":
        return [] if model.get("capm") else ["Cost of equity not computed – adopt risk-free rate, beta and ERP"]
    gaps = [f"{e['area']}: {e['message']}" for e in model.get("exceptions", []) if e["severity"] == "high"]
    if not model.get("wacc"):
        gaps.append("WACC not computed – adopt cost of debt and tax rate, and set the capital structure")
    if not model.get("dcf_fcff"):
        gaps.append("DCF (FCFF) not computed – set terminal growth on the DCF page")
    if not model.get("conclusion"):
        gaps.append("Valuation conclusion not computed – set method weights (total 100%) and the DLOC/DLOM assessment")
    return list(dict.fromkeys(gaps))


def generate_version(session: Session, user: User, assignment_id: int, template: str = "full",
                     sections: list[str] | None = None, allow_incomplete: bool = False) -> ReportVersion:
    model = valuation.build_model(session, assignment_id)
    gaps = readiness_gaps(model, template)
    if gaps and not allow_incomplete:
        raise ValidationFailed("Report inputs incomplete – complete these first: " + "; ".join(gaps))
    snap = valuation.snapshot(model)
    narratives = {k: r.text for k, r in get_narratives(session, assignment_id).items()}
    bundle = {"model": snap, "narratives": narratives, "template": template, "sections": sections}
    version = (session.scalar(select(func.max(ReportVersion.version))
                              .where(ReportVersion.assignment_id == assignment_id)) or 0) + 1
    report_id = f"PVA-{assignment_id:04d}-v{version}"
    paths = _render(bundle, settings.OUTPUT_DIR / str(assignment_id) / f"v{version}", "DRAFT", report_id)
    qc = quality_check(snap, paths["docx"], paths["xlsx"])
    rv = ReportVersion(assignment_id=assignment_id, version=version, status="draft", template=template,
                       snapshot=bundle, snapshot_hash=_hash(bundle), docx_path=str(paths["docx"]),
                       pdf_path=str(paths["pdf"]), xlsx_path=str(paths["xlsx"]), qc_result={"checks": qc},
                       created_by=user.username)
    session.add(rv)
    session.flush()
    audit(session, user.username, assignment_id, "report_version", report_id, "generated", None,
          f"draft v{version}; QC {'pass' if all(c['result'] == 'pass' for c in qc) else 'FAIL'}",
          source=rv.snapshot_hash)
    return rv


def issue_version(session: Session, user: User, version_id: int, comment: str = "") -> ReportVersion:
    """Issue requires: approver role, full checklist, QC pass and no model change since generation."""
    require_approver(user)
    rv = session.get(ReportVersion, version_id)
    if rv is None or rv.status != "draft":
        raise ValidationFailed("Only a draft version can be issued")
    model = valuation.build_model(session, rv.assignment_id)
    current = {"model": valuation.snapshot(model), "narratives": rv.snapshot["narratives"],
               "template": rv.template, "sections": rv.snapshot.get("sections")}
    narr_now = {k: r.text for k, r in get_narratives(session, rv.assignment_id).items()}
    if _hash(current) != rv.snapshot_hash or narr_now != rv.snapshot["narratives"]:
        raise ValidationFailed("Inputs changed since this draft was generated – generate a new version first")
    missing = [c["item"] for c in valuation.approval_checklist(session, rv.assignment_id, model) if not c["complete"]]
    if missing:
        raise ValidationFailed("Approvals incomplete: " + "; ".join(missing))
    if not all(c["result"] == "pass" for c in (rv.qc_result or {}).get("checks", [])):
        raise ValidationFailed("Quality-control checks have failures")
    report_id = f"PVA-{rv.assignment_id:04d}-v{rv.version}"
    paths = _render(rv.snapshot, Path(rv.docx_path).parent, "ISSUED", report_id)
    rv.docx_path, rv.pdf_path, rv.xlsx_path = str(paths["docx"]), str(paths["pdf"]), str(paths["xlsx"])
    rv.status, rv.issued_by, rv.issued_at = "issued", user.username, datetime.now().replace(microsecond=0)
    record_approval(session, user, rv.assignment_id, "report_version", report_id, "approved", comment or "issued")
    a = session.get(Assignment, rv.assignment_id)
    a.status = "issued"
    return rv


def reproduce_version(rv: ReportVersion, out_dir: Path) -> dict[str, Path]:
    """Re-render an issued version from its frozen snapshot (no recalculation with new data)."""
    return _render(rv.snapshot, out_dir, "ISSUED" if rv.status == "issued" else "DRAFT",
                   f"PVA-{rv.assignment_id:04d}-v{rv.version}-reproduced")


def versions(session: Session, assignment_id: int) -> list[ReportVersion]:
    return list(session.scalars(select(ReportVersion).where(ReportVersion.assignment_id == assignment_id)
                                .order_by(ReportVersion.version.desc())).all())


# --------------------------------------------------------------------------- QC (Prompt J, deterministic)
def quality_check(snap: dict, docx_path: Path, xlsx_path: Path) -> list[dict]:
    """Compare report text and Excel workings against the model snapshot."""
    text = docx_renderer.docx_text(docx_path)
    out = []

    def chk(name, ok, location, detail=""):
        out.append({"check": name, "result": "pass" if ok else "fail", "location": location, "detail": detail})

    chk("Company name in report", snap["company"]["name"] in text, "DOCX cover")
    vd = dt(snap["assignment"]["valuation_date"])
    chk("Valuation date in report", vd in text, "DOCX cover / summary", vd)
    if snap.get("capm"):
        chk("Cost of equity matches engine", pct(snap["capm"]["ke"]) in text, "DOCX CAPM section", pct(snap["capm"]["ke"]))
    if snap.get("wacc"):
        chk("WACC matches engine", pct(snap["wacc"]["wacc"]) in text, "DOCX WACC table", pct(snap["wacc"]["wacc"]))
    if snap.get("dcf_fcff"):
        chk("DCF equity value matches engine", num(snap["dcf_fcff"]["equity_value"]) in text, "DOCX DCF bridge")
    concl = snap.get("conclusion")
    if concl:
        chk("Concluded value matches engine", num(concl["equity_value"]) in text, "DOCX conclusion")
        if concl.get("per_share_value") is not None:
            chk("Per-share value matches engine", num(concl["per_share_value"]) in text, "DOCX conclusion")
    wb = load_workbook(xlsx_path, data_only=False)
    if snap.get("capm") and "CAPM" in wb.sheetnames:
        ws = wb["CAPM"]
        ke_x = ws["B5"].value + ws["B6"].value * ws["B7"].value + ws["B8"].value
        chk("Excel CAPM formula reproduces engine Ke", abs(ke_x - snap["capm"]["ke"]) < 1e-12 and ws["B9"].value ==
            "=B5+B6*B7+B8", "XLSX CAPM!B9", f"{ke_x:.10f}")
    if snap.get("wacc") and "WACC" in wb.sheetnames:
        w = snap["wacc"]
        ew = wb["WACC"]["B7"].value
        kd = wb["Cost of debt"]["B4"].value * (1 - wb["Cost of debt"]["B5"].value)
        w_x = ew * snap["capm"]["ke"] + (1 - ew) * kd
        chk("Excel WACC reproduces engine WACC", abs(w_x - w["wacc"]) < 1e-12, "XLSX WACC!B10", f"{w_x:.10f}")
    if snap.get("dcf_fcff") and "DCF" in wb.sheetnames:
        ws = wb["DCF"]
        r = snap["wacc"]["wacc"]
        n = len(snap["dcf_fcff"]["schedule"])
        pv = sum(ws.cell(row=5, column=j).value / (1 + r) ** ws.cell(row=6, column=j).value for j in range(2, n + 2))
        chk("Excel DCF inputs reproduce PV of FCFF", abs(pv - snap["dcf_fcff"]["sum_pv_cash_flows"]) < 1e-6,
            "XLSX DCF row 8", f"{pv:.6f}")
    return out
