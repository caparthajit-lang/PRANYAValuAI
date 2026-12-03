"""Cross-cutting services: users, audit trail, approvals, configuration blocks, JSON helpers."""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import Approval, AppSetting, AssignmentConfig, AuditEvent, User

APPROVER_ROLES = ("reviewer", "admin")


class PermissionDenied(PermissionError):
    pass


class ValidationFailed(ValueError):
    pass


# --------------------------------------------------------------------------- JSON helpers
def jsonable(obj: Any) -> Any:
    """Convert nested structures (DataFrames, numpy, dates, NaN) into JSON-safe values."""
    if isinstance(obj, pd.DataFrame):
        return {str(k): jsonable(v) for k, v in obj.to_dict(orient="index").items()}
    if isinstance(obj, pd.Series):
        return {str(k): jsonable(v) for k, v in obj.to_dict().items()}
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (datetime, date, pd.Timestamp)):
        return obj.isoformat()[:10] if isinstance(obj, date) and not isinstance(obj, datetime) else str(obj)
    return obj


def _s(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        return json.dumps(jsonable(v), default=str)[:4000]
    return str(v)[:4000]


# --------------------------------------------------------------------------- users
def ensure_default_user(session: Session) -> User:
    user = session.scalar(select(User).where(User.username == "valuer"))
    if user is None:
        user = User(username="valuer", display_name="Demo Valuer", role="admin")
        session.add(user)
        session.add(User(username="analyst", display_name="Valuation Analyst", role="preparer"))
        session.add(User(username="reviewer", display_name="Engagement Reviewer", role="reviewer"))
        session.flush()
    return user


def get_setting(session: Session, key: str, default: str | None = None) -> str | None:
    row = session.get(AppSetting, key)
    return row.value if row else default


def set_setting(session: Session, key: str, value: str, actor: str) -> None:
    row = session.get(AppSetting, key)
    old = row.value if row else None
    if row:
        row.value = value
    else:
        session.add(AppSetting(key=key, value=value))
    audit(session, actor, None, "setting", key, "value", old, value, "settings updated")


def current_user(session: Session) -> User:
    ensure_default_user(session)
    username = get_setting(session, "current_user", "valuer")
    user = session.scalar(select(User).where(User.username == username))
    return user or ensure_default_user(session)


def require_approver(user: User) -> None:
    if user.role not in APPROVER_ROLES:
        raise PermissionDenied(f"User '{user.username}' (role {user.role}) cannot approve – reviewer or admin role required")


# --------------------------------------------------------------------------- audit & approvals
def audit(session: Session, actor: str, assignment_id: int | None, object_type: str, object_id: Any,
          field: str | None, old: Any, new: Any, reason: str | None = None, source: str | None = None,
          approval_status: str | None = None) -> None:
    session.add(AuditEvent(actor=actor, assignment_id=assignment_id, object_type=object_type,
                           object_id=_s(object_id), field=field, old_value=_s(old), new_value=_s(new),
                           reason=reason, source=source, approval_status=approval_status))


def record_approval(session: Session, user: User, assignment_id: int, object_type: str, object_ref: str,
                    decision: str = "approved", comment: str | None = None) -> None:
    require_approver(user)
    session.add(Approval(assignment_id=assignment_id, object_type=object_type, object_ref=object_ref,
                         decision=decision, comment=comment, actor=user.username))
    audit(session, user.username, assignment_id, object_type, object_ref, "approval", None, decision, comment,
          approval_status=decision)


# --------------------------------------------------------------------------- configuration blocks
CONFIG_DEFAULTS: dict[str, dict] = {
    "capital_structure": {"basis": "target", "target_debt_weight": None, "equity_value": None,
                          "debt_value": None, "rationale": ""},
    "dcf": {"scenario": "base", "convention": "year_end", "terminal_method": "gordon", "terminal_growth": None,
            "exit_multiple": None, "first_fraction": 1.0, "cash": None, "non_operating_assets": None,
            "debt": None, "debt_like_items": 0.0, "nci": 0.0, "shares": None, "rationale": ""},
    "multiples": {"ev_ebitda": {"statistic": "median", "override": None},
                  "ev_revenue": {"statistic": "median", "override": None},
                  "pe": {"statistic": "median", "override": None}, "rationale": ""},
    "nav": {"fair_value_adjustments": [], "contingent_liabilities": 0.0, "rationale": ""},
    "discounts": {"answers": {}, "dloc": 0.0, "dlom": 0.0, "method": "sequential", "rationale": ""},
    "reconciliation": {"weights": {"DCF – FCFF": 1.0}, "rationale": ""},
}


def get_config(session: Session, assignment_id: int, key: str) -> tuple[dict, AssignmentConfig | None]:
    row = session.scalar(select(AssignmentConfig).where(AssignmentConfig.assignment_id == assignment_id,
                                                        AssignmentConfig.key == key))
    base = json.loads(json.dumps(CONFIG_DEFAULTS.get(key, {})))
    if row:
        base.update(row.value or {})
    return base, row


def set_config(session: Session, user: User, assignment_id: int, key: str, value: dict,
               reason: str = "updated") -> AssignmentConfig:
    _, row = get_config(session, assignment_id, key)
    value = jsonable(value)
    if row is None:
        row = AssignmentConfig(assignment_id=assignment_id, key=key, value=value, updated_by=user.username)
        session.add(row)
        audit(session, user.username, assignment_id, "config", key, key, None, value, reason, approval_status="draft")
    else:
        if row.value == value:
            return row
        old = row.value
        row.value = value
        row.updated_by = user.username
        row.updated_at = datetime.now().replace(microsecond=0)
        if row.status == "approved":
            row.status = "draft"
            row.approved_by = None
            row.approved_at = None
        audit(session, user.username, assignment_id, "config", key, key, old, value, reason, approval_status="draft")
    session.flush()
    return row


def approve_config(session: Session, user: User, assignment_id: int, key: str, comment: str | None = None) -> None:
    _, row = get_config(session, assignment_id, key)
    if row is None:
        raise ValidationFailed(f"Configuration '{key}' has not been saved yet")
    record_approval(session, user, assignment_id, "config", key, "approved", comment)
    row.status = "approved"
    row.approved_by = user.username
    row.approved_at = datetime.now().replace(microsecond=0)
