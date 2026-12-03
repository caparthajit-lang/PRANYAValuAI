"""Client, company and valuation assignment management."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import Assignment, CapmParameter, Client, Company, User
from services.core import ValidationFailed, audit

ASSIGNMENT_FIELDS = ["title", "purpose", "basis_of_value", "premise_of_value", "valuation_date", "report_date",
                     "subject_interest", "framework", "intended_users", "scope", "currency", "unit",
                     "valuer_details", "status"]
MARKET_PARAMETERS = ("risk_free_rate", "beta", "erp", "country_risk_premium", "size_premium",
                     "pre_tax_cost_of_debt")


def create_client(session: Session, user: User, name: str, **kw) -> Client:
    if not name.strip():
        raise ValidationFailed("Client name is required")
    c = Client(name=name.strip(), **kw)
    session.add(c)
    session.flush()
    audit(session, user.username, None, "client", c.id, "created", None, name)
    return c


def create_company(session: Session, user: User, name: str, **kw) -> Company:
    if not name.strip():
        raise ValidationFailed("Company name is required")
    c = Company(name=name.strip(), **kw)
    session.add(c)
    session.flush()
    audit(session, user.username, None, "company", c.id, "created", None, name)
    return c


def update_company(session: Session, user: User, company: Company, **changes) -> None:
    for k, v in changes.items():
        old = getattr(company, k)
        if old != v:
            setattr(company, k, v)
            audit(session, user.username, None, "company", company.id, k, old, v, "company master updated")


def create_assignment(session: Session, user: User, company_id: int, title: str, valuation_date: date,
                      **kw) -> Assignment:
    if not title.strip():
        raise ValidationFailed("Assignment title is required")
    a = Assignment(company_id=company_id, title=title.strip(), valuation_date=valuation_date, **kw)
    session.add(a)
    session.flush()
    audit(session, user.username, a.id, "assignment", a.id, "created", None, title)
    return a


def update_assignment(session: Session, user: User, a: Assignment, reason: str = "updated", **changes) -> list[str]:
    """Update fields with audit. Changing the valuation date flags market parameters (CAPM-13)."""
    notes = []
    for k, v in changes.items():
        if k not in ASSIGNMENT_FIELDS:
            continue
        old = getattr(a, k)
        if old == v:
            continue
        setattr(a, k, v)
        audit(session, user.username, a.id, "assignment", a.id, k, old, v, reason)
        if k == "valuation_date":
            params = session.scalars(select(CapmParameter).where(
                CapmParameter.assignment_id == a.id, CapmParameter.parameter.in_(MARKET_PARAMETERS))).all()
            for p in params:
                if p.status != "review_required":
                    audit(session, user.username, a.id, "capm_parameter", p.id, "status", p.status,
                          "review_required", f"valuation date changed {old} -> {v}; re-query historical inputs")
                    p.status = "review_required"
                    p.approved_by = None
                    p.approved_at = None
            if params:
                notes.append(f"{len(params)} market parameter(s) flagged 'review_required' – re-select inputs "
                             f"as at {v}")
    return notes


def list_assignments(session: Session) -> list[tuple[Assignment, Company]]:
    rows = session.execute(select(Assignment, Company).join(Company, Company.id == Assignment.company_id)
                           .order_by(Assignment.id.desc())).all()
    return [(a, c) for a, c in rows]
