"""Integration / acceptance tests over the service layer (spec §16–17)."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import select

from config import settings
from database.models import AuditEvent, CapmParameter, User
from document_engine import parsers
from market_data import connectors, importers
from services import demo, documents, parameters, reporting, valuation
from services.assignments import update_assignment
from services.core import PermissionDenied, ValidationFailed, current_user

REF = pd.read_csv(settings.SAMPLE_DATA_DIR / "_reference_financials_canonical.csv", index_col=0)


@pytest.fixture()
def demo_full(fresh_db):
    u = current_user(fresh_db)
    aid = demo.create_demo(fresh_db, u, auto_approve=True)
    fresh_db.commit()
    return fresh_db, u, aid


# ---------------------------------------------------------------- documents
@pytest.mark.parametrize("fname", ["demo_financial_statements.xlsx", "demo_financial_statements.pdf"])
def test_extraction_matches_reference_with_source_refs(fname):
    res = parsers.parse_document(fname, (settings.SAMPLE_DATA_DIR / fname).read_bytes())
    assert res.unit == "lakhs" and res.audited_status == "audited"
    assert len(res.rows) == 160
    for r in res.rows:
        assert r.source_ref.startswith(fname)
        assert r.value == pytest.approx(REF.at[r.mapped_item, r.period], abs=0.005)


def test_upload_validation_rejects_bad_files():
    with pytest.raises(parsers.UploadValidationError):
        parsers.validate_upload("evil.exe", b"MZ")
    with pytest.raises(parsers.UploadValidationError):
        parsers.validate_upload("fake.pdf", b"not a pdf")
    with pytest.raises(parsers.UploadValidationError):
        parsers.validate_upload("../x.csv", b"a,b")


def test_extracted_values_require_approval(fresh_db):
    u = current_user(fresh_db)
    aid = demo.create_demo(fresh_db, u, auto_approve=False)
    assert documents.historical_frame(fresh_db, aid).empty  # nothing enters the model without approval
    ext = documents.extracted_frame(fresh_db, aid)
    assert (ext["status"] == "extracted").all() and ext["source_ref"].notna().all()
    analyst = fresh_db.scalar(select(User).where(User.username == "analyst"))
    with pytest.raises(PermissionDenied):
        documents.approve_extracted(fresh_db, analyst, aid, ext["id"].tolist()[:3])


# ---------------------------------------------------------------- end to end
def test_end_to_end_demo_valuation(demo_full):
    s, u, aid = demo_full
    m = valuation.build_model(s, aid)
    assert all(c["complete"] for c in valuation.approval_checklist(s, aid, m))
    assert m["wacc"]["weights_total"] == pytest.approx(1.0)
    k = m["capm"]
    assert k["ke"] == pytest.approx(k["rf"] + k["beta"] * k["erp"])
    rec = m["reconciliation"]
    assert rec["weighted_value"] == pytest.approx(0.7 * m["dcf_fcff"]["equity_value"]
                                                  + 0.3 * m["multiples"]["applied"]["ev_ebitda"]["equity_value"])
    assert m["conclusion"]["equity_value"] == pytest.approx(rec["weighted_value"] * 0.9)
    assert m["sensitivity"]["wacc_vs_growth"]["values"][2][2] == pytest.approx(m["dcf_fcff"]["per_share_value"])


def test_rf_selected_as_at_valuation_date(demo_full):
    s, u, aid = demo_full
    p = parameters.get_parameter(s, aid, "risk_free_rate")
    assert p.observation_date == date(2025, 3, 28)  # 31-Mar missing in dataset -> previous business day
    assert p.observation_date <= date(2025, 3, 31) and p.source_name


def test_capm13_valuation_date_change_flags_parameters(demo_full):
    s, u, aid = demo_full
    from database.models import Assignment
    a = s.get(Assignment, aid)
    notes = update_assignment(s, u, a, "test", valuation_date=date(2024, 12, 31))
    assert notes
    p = parameters.get_parameter(s, aid, "risk_free_rate")
    assert p.status == "review_required"
    m = valuation.build_model(s, aid, include_sensitivity=False)
    assert not m["parameters_status_ok"]


def test_capm15_16_beta_change_recalculates(demo_full):
    s, u, aid = demo_full
    m0 = valuation.build_model(s, aid)
    parameters.adopt_parameter(s, u, aid, "beta", 1.3, method="test", source_name="test source")
    m1 = valuation.build_model(s, aid)
    assert m1["capm"]["ke"] > m0["capm"]["ke"]
    assert m1["wacc"]["wacc"] > m0["wacc"]["wacc"]
    assert m1["dcf_fcff"]["equity_value"] < m0["dcf_fcff"]["equity_value"]
    assert m1["sensitivity"]["wacc_vs_growth"]["rows"][2] == pytest.approx(m1["wacc"]["wacc"])


def test_capm17_no_source_cannot_be_approved(demo_full):
    s, u, aid = demo_full
    parameters.adopt_parameter(s, u, aid, "size_premium", 0.02, method="test", source_name=None)
    with pytest.raises(ValidationFailed):
        parameters.approve_parameter(s, u, aid, "size_premium")


def test_capm18_override_records_user_time_reason(demo_full):
    s, u, aid = demo_full
    with pytest.raises(ValidationFailed):
        parameters.adopt_parameter(s, u, aid, "beta", 1.0, method="x", source_name="y", is_override=True)
    p = parameters.adopt_parameter(s, u, aid, "beta", 1.0, method="judgement", source_name="memo",
                                   is_override=True, override_reason="peer set too small")
    ev = s.scalars(select(AuditEvent).where(AuditEvent.object_id == f"beta#{p.id}")).all()
    assert ev and ev[0].actor == u.username and ev[0].reason == "peer set too small" and ev[0].ts


def test_capm09_unapproved_premium_excluded(demo_full):
    s, u, aid = demo_full
    k0 = valuation.build_model(s, aid, include_sensitivity=False)["capm"]["ke"]
    parameters.adopt_parameter(s, u, aid, "company_specific_premium", 0.02, method="t", source_name="memo")
    m = valuation.build_model(s, aid, include_sensitivity=False)
    assert m["capm"]["ke"] == pytest.approx(k0)
    parameters.approve_parameter(s, u, aid, "company_specific_premium")
    assert valuation.build_model(s, aid, include_sensitivity=False)["capm"]["ke"] == pytest.approx(k0 + 0.02)


def test_capm10_country_risk_duplication_flagged(demo_full):
    s, u, aid = demo_full
    parameters.adopt_parameter(s, u, aid, "country_risk_premium", 0.027, method="t", source_name="crp dataset")
    m = valuation.build_model(s, aid, include_sensitivity=False)
    assert any("double counting" in e["message"] for e in m["exceptions"])


def test_capm14_provider_unavailable_graceful():
    import os
    os.environ.pop("PRANYA_FBIL_ENDPOINT", None)
    h = connectors.AuthorisedFeedConnector("FBIL").health_check()
    assert h.status == "not_configured"
    with pytest.raises(connectors.ConnectorUnavailable):
        connectors.AuthorisedFeedConnector("FBIL").fetch(date(2025, 3, 1), date(2025, 3, 31))
    res = importers.import_observations(b"parameter,value\nrisk_free_rate,7", "x.csv")
    assert res.errors  # manual fallback validates columns instead of crashing


def test_capm19_20_report_matches_engine_and_snapshot_preserved(demo_full, tmp_path):
    s, u, aid = demo_full
    rv = reporting.generate_version(s, u, aid)
    s.commit()
    assert all(c["result"] == "pass" for c in rv.qc_result["checks"])
    for p in (rv.docx_path, rv.pdf_path, rv.xlsx_path):
        assert Path(p).exists()
    rv = reporting.issue_version(s, u, rv.id, "test issue")
    s.commit()
    frozen = rv.snapshot["model"]["conclusion"]["equity_value"]
    parameters.adopt_parameter(s, u, aid, "beta", 1.5, method="later change", source_name="x")
    s.commit()
    live = valuation.build_model(s, aid)["conclusion"]["equity_value"]
    assert live != pytest.approx(frozen)
    s.refresh(rv)
    assert rv.snapshot["model"]["conclusion"]["equity_value"] == frozen
    out = reporting.reproduce_version(rv, tmp_path)
    from report_engine.docx_renderer import docx_text
    from report_engine.fmt import num
    assert num(frozen) in docx_text(out["docx"])


def test_issue_blocked_when_approvals_missing(fresh_db):
    u = current_user(fresh_db)
    aid = demo.create_demo(fresh_db, u, auto_approve=False)
    with pytest.raises(ValidationFailed, match="incomplete"):
        reporting.generate_version(fresh_db, u, aid)  # full report blocked until inputs are complete
    rv = reporting.generate_version(fresh_db, u, aid, allow_incomplete=True)
    with pytest.raises(ValidationFailed):
        reporting.issue_version(fresh_db, u, rv.id)


def test_complete_report_has_no_review_markers(demo_full):
    s, u, aid = demo_full
    assert reporting.readiness_gaps(valuation.build_model(s, aid)) == []
    rv = reporting.generate_version(s, u, aid)
    from report_engine.docx_renderer import docx_text
    assert "REVIEW REQUIRED" not in docx_text(Path(rv.docx_path))


def test_report_issue_requires_reviewer(demo_full):
    s, u, aid = demo_full
    rv = reporting.generate_version(s, u, aid)
    analyst = s.scalar(select(User).where(User.username == "analyst"))
    with pytest.raises(PermissionDenied):
        reporting.issue_version(s, analyst, rv.id)


def test_every_adopted_input_has_source_date_approval(demo_full):
    s, u, aid = demo_full
    for p in s.scalars(select(CapmParameter).where(CapmParameter.assignment_id == aid,
                                                   CapmParameter.status == "approved")).all():
        assert p.source_name and p.approved_by and p.approved_at and p.entered_by
