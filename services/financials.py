"""Normalisation adjustments and forecast assumptions (drivers) with approval."""
from __future__ import annotations

import io

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import ForecastAssumption, ForecastOutput, NormalisationAdjustment, User
from financial_engine import forecast as fc
from financial_engine.analysis import derived_lines
from services.core import ValidationFailed, audit, jsonable, require_approver


# --------------------------------------------------------------------------- normalisation
def add_normalisation(session: Session, user: User, assignment_id: int, period: str, line_item: str,
                      amount: float, reason: str, evidence: str | None) -> NormalisationAdjustment:
    if not reason.strip():
        raise ValidationFailed("A reason is required for every normalisation adjustment")
    n = NormalisationAdjustment(assignment_id=assignment_id, period=period, line_item=line_item, amount=amount,
                                reason=reason, evidence=evidence)
    session.add(n)
    session.flush()
    audit(session, user.username, assignment_id, "normalisation", n.id, "created", None,
          f"{period} {line_item} {amount}", reason, evidence, "draft")
    return n


def approve_normalisation(session: Session, user: User, adj_id: int) -> None:
    require_approver(user)
    n = session.get(NormalisationAdjustment, adj_id)
    if not n.evidence:
        raise ValidationFailed("Evidence reference required before approval")
    n.status, n.approved_by = "approved", user.username
    audit(session, user.username, n.assignment_id, "normalisation", n.id, "status", "draft", "approved",
          approval_status="approved")


def delete_normalisation(session: Session, user: User, adj_id: int) -> None:
    n = session.get(NormalisationAdjustment, adj_id)
    if n:
        audit(session, user.username, n.assignment_id, "normalisation", n.id, "deleted",
              f"{n.period} {n.line_item} {n.amount}", None)
        session.delete(n)


def normalisations(session: Session, assignment_id: int) -> list[NormalisationAdjustment]:
    return list(session.scalars(select(NormalisationAdjustment)
                                .where(NormalisationAdjustment.assignment_id == assignment_id)).all())


# --------------------------------------------------------------------------- forecast drivers
def import_drivers_csv(session: Session, user: User, assignment_id: int, content: bytes, source: str) -> int:
    df = pd.read_csv(io.BytesIO(content))
    need = {"scenario", "driver", "year_index", "value"}
    if not need <= set(df.columns):
        raise ValidationFailed(f"Driver file needs columns {sorted(need)}")
    unknown = set(df["driver"]) - set(fc.DRIVERS)
    if unknown:
        raise ValidationFailed(f"Unknown drivers: {sorted(unknown)}")
    n = 0
    for _, r in df.iterrows():
        set_driver(session, user, assignment_id, str(r["scenario"]), str(r["driver"]), int(r["year_index"]),
                   float(r["value"]), str(r.get("rationale") or ""), source)
        n += 1
    return n


def set_driver(session: Session, user: User, assignment_id: int, scenario: str, driver: str, year_index: int,
               value: float, rationale: str = "", source: str | None = None) -> None:
    if scenario not in fc.SCENARIOS:
        raise ValidationFailed(f"Scenario must be one of {fc.SCENARIOS}")
    row = session.scalar(select(ForecastAssumption).where(
        ForecastAssumption.assignment_id == assignment_id, ForecastAssumption.scenario == scenario,
        ForecastAssumption.driver == driver, ForecastAssumption.year_index == year_index))
    if row is None:
        session.add(ForecastAssumption(assignment_id=assignment_id, scenario=scenario, driver=driver,
                                       year_index=year_index, value=value, rationale=rationale, source=source))
        audit(session, user.username, assignment_id, "forecast_driver", f"{scenario}/{driver}/Y{year_index}",
              "value", None, value, rationale or "imported", source, "draft")
    elif abs(row.value - value) > 1e-12:
        audit(session, user.username, assignment_id, "forecast_driver", f"{scenario}/{driver}/Y{year_index}",
              "value", row.value, value, rationale or "edited", source, "draft")
        row.value = value
        row.status, row.approved_by = "draft", None
        if rationale:
            row.rationale = rationale
    session.flush()


def drivers_frame(session: Session, assignment_id: int, scenario: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (values wide: driver x year, status wide)."""
    rows = session.scalars(select(ForecastAssumption).where(ForecastAssumption.assignment_id == assignment_id,
                                                            ForecastAssumption.scenario == scenario)).all()
    if not rows:
        return pd.DataFrame(), pd.DataFrame()
    df = pd.DataFrame([{"driver": r.driver, "year": r.year_index, "value": r.value, "status": r.status} for r in rows])
    vals = df.pivot(index="driver", columns="year", values="value").reindex(list(fc.DRIVERS))
    stat = df.pivot(index="driver", columns="year", values="status").reindex(list(fc.DRIVERS))
    return vals, stat


def approve_scenario(session: Session, user: User, assignment_id: int, scenario: str) -> int:
    require_approver(user)
    rows = session.scalars(select(ForecastAssumption).where(ForecastAssumption.assignment_id == assignment_id,
                                                            ForecastAssumption.scenario == scenario,
                                                            ForecastAssumption.status != "approved")).all()
    for r in rows:
        r.status, r.approved_by = "approved", user.username
    audit(session, user.username, assignment_id, "forecast_scenario", scenario, "status", "draft", "approved",
          f"{len(rows)} drivers approved", approval_status="approved")
    return len(rows)


def opening_balances(hist: pd.DataFrame) -> fc.OpeningBalances:
    last = hist.columns[-1]
    d = derived_lines(hist)
    need = {"revenue": hist.at["revenue", last] if "revenue" in hist.index else None,
            "ppe": hist.at["ppe", last] if "ppe" in hist.index else None,
            "nwc": d.at["operating_nwc", last], "debt": d.at["total_debt", last]}
    missing = [k for k, v in need.items() if v is None or pd.isna(v)]
    if missing:
        raise ValidationFailed(f"Opening balances missing from approved historicals ({last}): {missing}")
    ppe = float(need["ppe"]) + float(hist.at["cwip", last] if "cwip" in hist.index else 0) \
        + float(hist.at["intangible_assets", last] if "intangible_assets" in hist.index else 0)
    return fc.OpeningBalances(float(need["revenue"]), ppe, float(need["nwc"]), float(need["debt"]), last)


def forecast_period_labels(last_period: str, n: int) -> list[str]:
    y = int(last_period.replace("FY", ""))
    return [f"FY{y + i}E" for i in range(1, n + 1)]


def run_forecast(session: Session, assignment_id: int, hist: pd.DataFrame, scenario: str,
                 drivers: pd.DataFrame | None = None, save: bool = False) -> fc.ForecastResult:
    if drivers is None:
        drivers, _ = drivers_frame(session, assignment_id, scenario)
    if drivers.empty:
        raise ValidationFailed(f"No forecast drivers for scenario '{scenario}'")
    ob = opening_balances(hist)
    res = fc.build_forecast(ob, drivers, forecast_period_labels(ob.period_label, drivers.shape[1]))
    if save:
        session.add(ForecastOutput(assignment_id=assignment_id, scenario=scenario,
                                   payload=jsonable({"table": res.table, "checks": res.checks})))
    return res
