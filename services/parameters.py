"""Adopted CAPM/WACC parameters with provenance, override and approval controls."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import CapmParameter, User, Working
from services.core import ValidationFailed, audit, jsonable, record_approval

PARAMETERS = {
    "risk_free_rate": "Risk-free rate",
    "beta": "Beta (relevered / adopted)",
    "erp": "Equity risk premium",
    "country_risk_premium": "Country risk premium (optional)",
    "size_premium": "Size premium (optional)",
    "company_specific_premium": "Company-specific premium (optional)",
    "pre_tax_cost_of_debt": "Pre-tax cost of debt",
    "tax_rate": "Tax rate for WACC",
}
OPTIONAL = ("country_risk_premium", "size_premium", "company_specific_premium")
REQUIRED = ("risk_free_rate", "beta", "erp", "pre_tax_cost_of_debt", "tax_rate")


def adopt_parameter(session: Session, user: User, assignment_id: int, parameter: str, value: float, *,
                    method: str, source_name: str | None, source_ref: str | None = None,
                    observation_date: date | None = None, publication_date: date | None = None,
                    rationale: str | None = None, is_override: bool = False, override_reason: str | None = None,
                    details: dict | None = None, unit: str = "decimal") -> CapmParameter:
    """Adopt (replace) the current value of a parameter. New values always start as draft."""
    if parameter not in PARAMETERS:
        raise ValidationFailed(f"Unknown parameter {parameter}")
    if is_override and not (override_reason and override_reason.strip()):
        raise ValidationFailed("A manual override requires a reason")
    current = get_parameter(session, assignment_id, parameter)
    p = CapmParameter(assignment_id=assignment_id, parameter=parameter, value=float(value), unit=unit,
                      method=method, source_name=source_name, source_ref=source_ref,
                      observation_date=observation_date, publication_date=publication_date, rationale=rationale,
                      is_override=is_override, override_reason=override_reason, entered_by=user.username,
                      details=jsonable(details) if details else None, status="draft")
    if current is not None:
        current.status = "superseded"
    session.add(p)
    session.flush()
    audit(session, user.username, assignment_id, "capm_parameter", f"{parameter}#{p.id}", "value",
          None if current is None else current.value, value,
          override_reason if is_override else (rationale or method), source_name,
          "override" if is_override else "draft")
    return p


def approve_parameter(session: Session, user: User, assignment_id: int, parameter: str,
                      comment: str | None = None) -> CapmParameter:
    """CAPM-17: cannot be approved without a source; overrides need a reason."""
    p = get_parameter(session, assignment_id, parameter)
    if p is None:
        raise ValidationFailed(f"No adopted value for {parameter}")
    if not (p.source_name and p.source_name.strip()):
        raise ValidationFailed(f"{PARAMETERS[parameter]} has no source – it cannot be verified or approved")
    if p.is_override and not p.override_reason:
        raise ValidationFailed("Override reason missing")
    record_approval(session, user, assignment_id, "capm_parameter", f"{parameter}#{p.id}", "approved", comment)
    p.status = "approved"
    p.approved_by = user.username
    p.approved_at = datetime.now().replace(microsecond=0)
    return p


def get_parameter(session: Session, assignment_id: int, parameter: str) -> CapmParameter | None:
    return session.scalar(select(CapmParameter).where(
        CapmParameter.assignment_id == assignment_id, CapmParameter.parameter == parameter,
        CapmParameter.status != "superseded").order_by(CapmParameter.id.desc()))


def current_parameters(session: Session, assignment_id: int) -> dict[str, CapmParameter]:
    out = {}
    for k in PARAMETERS:
        p = get_parameter(session, assignment_id, k)
        if p is not None:
            out[k] = p
    return out


def parameters_frame(session: Session, assignment_id: int) -> pd.DataFrame:
    params = current_parameters(session, assignment_id)
    rows = []
    for k, label in PARAMETERS.items():
        p = params.get(k)
        rows.append({"parameter": k, "label": label, "value": None if p is None else p.value,
                     "status": "not set" if p is None else p.status,
                     "method": None if p is None else p.method,
                     "source": None if p is None else p.source_name,
                     "observation_date": None if p is None else p.observation_date,
                     "override": False if p is None else p.is_override,
                     "entered_by": None if p is None else p.entered_by,
                     "approved_by": None if p is None else p.approved_by})
    return pd.DataFrame(rows)


def parameter_history(session: Session, assignment_id: int, parameter: str) -> pd.DataFrame:
    rows = session.scalars(select(CapmParameter).where(CapmParameter.assignment_id == assignment_id,
                                                       CapmParameter.parameter == parameter)
                           .order_by(CapmParameter.id.desc())).all()
    return pd.DataFrame([{"id": r.id, "value": r.value, "status": r.status, "method": r.method,
                          "source": r.source_name, "override": r.is_override, "reason": r.override_reason,
                          "entered_by": r.entered_by, "entered_at": r.entered_at, "approved_by": r.approved_by}
                         for r in rows])


def save_working(session: Session, user: User, assignment_id: int, kind: str, payload: dict) -> Working:
    w = Working(assignment_id=assignment_id, kind=kind, payload=jsonable(payload), created_by=user.username)
    session.add(w)
    session.flush()
    return w


def latest_working(session: Session, assignment_id: int, kind: str) -> Working | None:
    return session.scalar(select(Working).where(Working.assignment_id == assignment_id, Working.kind == kind)
                          .order_by(Working.id.desc()))
