"""Shared UI helpers: DB session per run, current user, active assignment, actions, formatting."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from config import settings
from database.db import session_factory
from database.models import Assignment, Company, User
from services.core import PermissionDenied, ValidationFailed, current_user


def session() -> Session:
    """One SQLAlchemy session per script run (previous one is closed)."""
    old = st.session_state.get("_db")
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    s = session_factory()()
    st.session_state["_db"] = s
    return s


def user(s: Session) -> User:
    return current_user(s)


def active_assignment(s: Session) -> tuple[Assignment, Company] | tuple[None, None]:
    aid = st.session_state.get("aid")
    if aid is None:
        return None, None
    a = s.get(Assignment, aid)
    if a is None:
        return None, None
    return a, s.get(Company, a.company_id)


def switch_assignment(aid: int) -> None:
    """Make an assignment active on the next run (the sidebar widget owns the 'aid' key)."""
    st.session_state["pending_aid"] = aid
    st.rerun()


def require_assignment(s: Session) -> tuple[Assignment, Company]:
    a, c = active_assignment(s)
    if a is None:
        st.info("Select or create a valuation assignment first (Assignments page or the sidebar selector).",
                icon=":material/info:")
        st.stop()
    return a, c


def act(s: Session, fn: Callable[[], Any], success: str | None = None) -> Any:
    """Run a write action: commit on success, rollback and show the reason on failure."""
    try:
        out = fn()
        s.commit()
        if success:
            st.toast(success, icon=":material/check_circle:")
        return out
    except (ValidationFailed, PermissionDenied, ValueError) as e:
        s.rollback()
        st.error(str(e), icon=":material/error:")
    except Exception as e:  # unexpected – keep app alive, never leak secrets
        s.rollback()
        st.error(f"Unexpected error: {type(e).__name__}: {e}", icon=":material/error:")
    return None


def pct(v, d: int = 2) -> str:
    return "–" if v is None or pd.isna(v) else f"{v * 100:.{d}f}%"


def num(v, d: int = 2) -> str:
    from report_engine.fmt import num as _n
    return _n(v, d)


def status_badge(status: str | None) -> str:
    color = {"approved": "green", "draft": "orange", "review_required": "red", "issued": "blue",
             "not set": "gray"}.get(status or "", "gray")
    return f":{color}-badge[{status or 'n/a'}]"


def show_exceptions(exceptions: list[dict], areas: list[str] | None = None) -> None:
    ex = [e for e in exceptions if areas is None or e["area"] in areas]
    if not ex:
        return
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    for e in sorted(ex, key=lambda x: order.get(x["severity"], 9)):
        fn = {"high": st.error, "medium": st.warning}.get(e["severity"], st.info)
        fn(f"**{e['area']}** – {e['message']}", icon=":material/report:" if e["severity"] == "high" else None)


def unit_label(a: Assignment) -> str:
    return f"{a.currency} {a.unit}"


def disclaimer() -> None:
    st.caption(settings.DISCLAIMER)
