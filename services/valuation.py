"""Valuation pipeline: assembles approved inputs into one reproducible model dictionary.

The model dictionary is the single source of truth for UI pages, reports, workbooks and issued
snapshots. It is always recomputed from stored inputs (CAPM-15/16) except for issued snapshots,
which are frozen copies (CAPM-20).
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from database.models import Assignment, Company, ForecastAssumption, NormalisationAdjustment
from financial_engine import analysis
from financial_engine import forecast as fc
from services import documents, financials, market, parameters
from services.core import ValidationFailed, get_config, jsonable
from valuation_engine import adjustments as adj
from valuation_engine import capm, dcf, market_approach

METHOD_NAMES = ["DCF – FCFF", "DCF – FCFE", "Market – EV/EBITDA", "Market – EV/Revenue", "Market – P/E",
                "Asset – adjusted NAV"]


def _exc(model: dict, severity: str, area: str, message: str) -> None:
    model["exceptions"].append({"severity": severity, "area": area, "message": message})


def _latest(hist: pd.DataFrame, key: str) -> float | None:
    if hist.empty or key not in hist.index:
        return None
    v = hist.at[key, hist.columns[-1]]
    return None if pd.isna(v) else float(v)


def build_model(session: Session, assignment_id: int, scenario: str | None = None,
                include_sensitivity: bool = True) -> dict:
    a = session.get(Assignment, assignment_id)
    if a is None:
        raise ValidationFailed("Assignment not found")
    c = session.get(Company, a.company_id)
    unit_factor = settings.UNIT_FACTORS.get(a.unit, 1.0)
    model: dict = {"exceptions": [], "unit": a.unit, "currency": a.currency, "unit_factor": unit_factor}
    model["assignment"] = {k: getattr(a, k) for k in ("id", "title", "purpose", "basis_of_value", "premise_of_value",
                                                      "valuation_date", "report_date", "subject_interest", "framework",
                                                      "intended_users", "scope", "currency", "unit",
                                                      "valuer_details", "status", "is_synthetic")}
    model["company"] = {k: getattr(c, k) for k in ("id", "name", "registration_no", "sector", "country", "currency",
                                                   "listed", "shares_outstanding", "diluted_shares", "face_value",
                                                   "is_synthetic", "capital_structure_notes")}
    if a.is_synthetic or c.is_synthetic:
        _exc(model, "info", "Data", "Synthetic demonstration data in use – not suitable for a real engagement")

    # ---------------------------------------------------------------- historical
    hist = documents.historical_frame(session, assignment_id)
    norm_rows = session.scalars(select(NormalisationAdjustment)
                                .where(NormalisationAdjustment.assignment_id == assignment_id)).all()
    approved_norm = [{"period": n.period, "line_item": n.line_item, "amount": n.amount, "reason": n.reason,
                      "evidence": n.evidence} for n in norm_rows if n.status == "approved"]
    if any(n.status != "approved" for n in norm_rows):
        _exc(model, "medium", "Normalisation", "Draft normalisation adjustments excluded until approved")
    if hist.empty:
        _exc(model, "high", "Financials", "No approved historical financials – extract and approve source data")
        model["historical"] = None
    else:
        checks = analysis.reconciliation_checks(hist)
        for ch in checks:
            if ch.status == "fail":
                _exc(model, "high", "Financials", f"{ch.check} fails for {ch.period} (difference {ch.difference})")
        req = ["revenue", "cost_of_materials", "employee_expenses", "other_expenses", "depreciation", "pbt",
               "tax_expense", "pat", "ppe", "inventories", "trade_receivables", "trade_payables",
               "cash_equivalents", "total_assets"]
        miss = analysis.missing_items(hist, req)
        if miss:
            _exc(model, "medium", "Financials", f"{len(miss)} required historical values missing (not filled): "
                 + ", ".join(f"{k}@{p}" for k, p in miss[:8]))
        model["historical"] = {
            "periods": list(hist.columns), "table": hist, "derived": analysis.derived_lines(hist),
            "ratios": analysis.ratio_analysis(hist), "checks": [ch.__dict__ for ch in checks],
            "normalisation": analysis.normalised_ebitda(hist, approved_norm), "adjustments": approved_norm,
            "provenance": documents.historical_provenance(session, assignment_id).to_dict("records")}

    # ---------------------------------------------------------------- parameters
    params = parameters.current_parameters(session, assignment_id)
    pv = {k: p.value for k, p in params.items()}
    model["parameters"] = {k: {"value": p.value, "status": p.status, "method": p.method, "source": p.source_name,
                               "source_ref": p.source_ref, "observation_date": p.observation_date,
                               "publication_date": p.publication_date, "is_override": p.is_override,
                               "override_reason": p.override_reason, "rationale": p.rationale,
                               "approved_by": p.approved_by, "details": p.details or {}}
                           for k, p in params.items()}
    for k in parameters.REQUIRED:
        if k not in params:
            _exc(model, "high", "CAPM/WACC", f"{parameters.PARAMETERS[k]} not adopted")
        elif params[k].status != "approved":
            _exc(model, "medium", "CAPM/WACC", f"{parameters.PARAMETERS[k]} is '{params[k].status}' – approval required")
    vd = a.valuation_date
    for k, p in params.items():
        for label, d in (("observation", p.observation_date), ("publication", p.publication_date)):
            if d and d > vd:
                _exc(model, "high", "Valuation date", f"{parameters.PARAMETERS[k]} {label} date {d} is after the "
                     f"valuation date {vd}")

    # ---------------------------------------------------------------- forecast
    dcf_cfg, _ = get_config(session, assignment_id, "dcf")
    scenario = scenario or dcf_cfg.get("scenario") or "base"
    model["forecast"] = None
    drivers = pd.DataFrame()
    if not hist.empty:
        drivers, status = financials.drivers_frame(session, assignment_id, scenario)
        if drivers.empty:
            _exc(model, "high", "Forecast", f"No forecast drivers for scenario '{scenario}'")
        else:
            if (status != "approved").any().any():
                _exc(model, "medium", "Forecast", f"Scenario '{scenario}' has unapproved drivers")
            try:
                fres = financials.run_forecast(session, assignment_id, hist, scenario, drivers)
                model["forecast"] = {"scenario": scenario, "periods": list(fres.table.columns), "table": fres.table,
                                     "drivers": drivers, "checks": fres.checks, "warnings": fres.warnings}
                for w in fres.warnings:
                    _exc(model, "medium", "Forecast", w)
                for ch in fres.checks:
                    if ch["status"] != "pass":
                        _exc(model, "high", "Forecast", f"{ch['check']} fails in {ch['period']}")
                hist_tax = hist.loc["tax_expense"].sum() / hist.loc["pbt"].sum() if "pbt" in hist.index else None
                if "tax_rate" in pv and abs(float(drivers.loc["tax_rate"].mean()) - pv["tax_rate"]) > 0.005:
                    _exc(model, "medium", "Consistency", "WACC tax rate differs from forecast tax rate driver")
                model["forecast"]["historical_effective_tax"] = hist_tax
            except (ValidationFailed, ValueError) as e:
                _exc(model, "high", "Forecast", str(e))

    # ---------------------------------------------------------------- CAPM
    model["capm"] = None
    if all(k in pv for k in ("risk_free_rate", "beta", "erp")):
        erp_details = model["parameters"]["erp"]["details"]
        includes_crp = bool(erp_details.get("includes_country_risk"))
        prem = [capm.Premium(k, pv[k], params[k].status == "approved", params[k].rationale or "")
                for k in parameters.OPTIONAL if k in params]
        model["capm"] = capm.cost_of_equity(pv["risk_free_rate"], pv["beta"], pv["erp"], prem, includes_crp)
        model["capm"]["erp_includes_country_risk"] = includes_crp
        for f in model["capm"]["flags"]:
            _exc(model, "high" if "double counting" in f else "medium", "CAPM", f)
        rf_cur = model["parameters"]["risk_free_rate"]["details"].get("currency")
        erp_cur = erp_details.get("currency")
        if rf_cur and rf_cur != a.currency:
            _exc(model, "high", "Consistency", f"Risk-free rate currency {rf_cur} differs from valuation currency {a.currency}")
        if erp_cur and erp_cur != a.currency:
            _exc(model, "medium", "Consistency", f"ERP currency {erp_cur} differs from valuation currency {a.currency} "
                 "– confirm inflation/country-risk treatment")
        bdet = model["parameters"]["beta"]["details"]
        if bdet.get("end") and str(bdet["end"]) > str(vd):
            _exc(model, "high", "Valuation date", "Beta regression period ends after the valuation date")

    # ---------------------------------------------------------------- WACC
    model["wacc"] = None
    cs, _ = get_config(session, assignment_id, "capital_structure")
    model["capital_structure"] = cs
    if model["capm"] and "pre_tax_cost_of_debt" in pv and "tax_rate" in pv:
        try:
            if cs.get("basis") == "target" and cs.get("target_debt_weight") is not None:
                model["wacc"] = capm.wacc(model["capm"]["ke"], pv["pre_tax_cost_of_debt"], pv["tax_rate"],
                                          target_debt_weight=float(cs["target_debt_weight"]))
            elif cs.get("basis") == "market" and cs.get("equity_value") and cs.get("debt_value") is not None:
                model["wacc"] = capm.wacc(model["capm"]["ke"], pv["pre_tax_cost_of_debt"], pv["tax_rate"],
                                          equity_value=float(cs["equity_value"]), debt_value=float(cs["debt_value"]))
            else:
                _exc(model, "high", "WACC", "Capital structure weights not set")
        except ValueError as e:
            _exc(model, "high", "WACC", str(e))
        if model["wacc"]:
            sde = model["parameters"]["beta"]["details"].get("subject_de")
            if sde is not None and abs(float(sde) - model["wacc"]["implied_de"]) > 0.05:
                _exc(model, "medium", "Consistency", f"D/E used to relever beta ({float(sde):.3f}) differs from "
                     f"WACC capital structure D/E ({model['wacc']['implied_de']:.3f})")

    # ---------------------------------------------------------------- DCF
    bridge_defaults = {"cash": _latest(hist, "cash_equivalents"),
                       "non_operating_assets": _latest(hist, "non_current_investments"),
                       "debt": (_latest(hist, "long_term_borrowings") or 0) + (_latest(hist, "short_term_borrowings") or 0)}
    bridge = dcf.BridgeItems(
        cash=float(dcf_cfg["cash"] if dcf_cfg.get("cash") is not None else bridge_defaults["cash"] or 0),
        non_operating_assets=float(dcf_cfg["non_operating_assets"] if dcf_cfg.get("non_operating_assets") is not None
                                   else bridge_defaults["non_operating_assets"] or 0),
        debt=float(dcf_cfg["debt"] if dcf_cfg.get("debt") is not None else bridge_defaults["debt"]),
        debt_like_items=float(dcf_cfg.get("debt_like_items") or 0),
        non_controlling_interest=float(dcf_cfg.get("nci") or 0))
    shares = dcf_cfg.get("shares") or c.diluted_shares or c.shares_outstanding
    model["dcf_config"] = {**dcf_cfg, "scenario": scenario, "bridge": bridge.__dict__, "shares": shares,
                           "bridge_defaults": bridge_defaults}
    model["dcf_fcff"] = model["dcf_fcfe"] = None
    g = dcf_cfg.get("terminal_growth")
    if g is None and dcf_cfg.get("terminal_method") == "gordon":
        _exc(model, "high", "DCF", "Terminal growth rate not set")

    def run(kind: str, rate: float, ftable: pd.DataFrame, growth: float | None = g) -> dcf.DCFResult:
        line = "fcff" if kind == "FCFF" else "fcfe"
        return dcf.run_dcf(list(ftable.loc[line]), list(ftable.columns), rate, basis=kind,
                           terminal_method=dcf_cfg.get("terminal_method", "gordon"), terminal_growth=growth,
                           exit_multiple=dcf_cfg.get("exit_multiple"), terminal_metric=float(ftable.loc["ebitda"].iloc[-1]),
                           convention=dcf_cfg.get("convention", "year_end"),
                           first_fraction=float(dcf_cfg.get("first_fraction") or 1.0), bridge=bridge, shares=shares,
                           unit_factor=unit_factor)

    can_dcf = model["forecast"] is not None and (g is not None or dcf_cfg.get("terminal_method") == "exit_multiple")
    ftable = model["forecast"]["table"] if model["forecast"] else None
    if can_dcf and model["wacc"]:
        r = run("FCFF", model["wacc"]["wacc"], ftable)
        model["dcf_fcff"] = r.to_dict()
        for e in r.errors:
            _exc(model, "high", "DCF", e)
        for w in r.warnings:
            _exc(model, "medium", "DCF", f"FCFF: {w}")
    if can_dcf and model["capm"]:
        r = run("FCFE", model["capm"]["ke"], ftable)
        model["dcf_fcfe"] = r.to_dict()
        for e in r.errors:
            _exc(model, "high", "DCF", f"FCFE: {e}")
    if model["dcf_fcff"] and model["dcf_fcfe"] and model["dcf_fcff"]["equity_value"]:
        gap = model["dcf_fcfe"]["equity_value"] / model["dcf_fcff"]["equity_value"] - 1
        if abs(gap) > 0.15:
            _exc(model, "low", "Consistency", f"FCFE value differs from FCFF value by {gap:.1%} – review capital "
                 "structure and debt assumptions consistency")

    # ---------------------------------------------------------------- market approach
    model["multiples"] = None
    peers = market.peers_frame(session, assignment_id)
    if not peers.empty and not hist.empty:
        mcfg, _ = get_config(session, assignment_id, "multiples")
        pm = market_approach.peer_multiples(peers)
        stats = market_approach.multiple_statistics(pm)
        norm_ebitda = None
        if model["historical"]:
            norm_ebitda = float(model["historical"]["normalisation"].loc["normalised_ebitda"].iloc[-1])
        tax_last = (pv.get("tax_rate") if "tax_rate" in pv else 0.25)
        pat_norm = _latest(hist, "pat")
        if pat_norm is not None:
            pat_norm -= (_latest(hist, "exceptional_items") or 0) * (1 - tax_last)
        metrics = {"ev_ebitda": norm_ebitda, "ev_revenue": _latest(hist, "revenue"), "pe": pat_norm}
        net_debt = bridge.debt + bridge.debt_like_items - bridge.cash
        applied = {}
        for key, (label, _, _) in market_approach.MULTIPLES.items():
            sel = mcfg.get(key, {})
            mult = sel.get("override") if sel.get("override") not in (None, "") else stats.at[label, sel.get("statistic", "median")]
            if mult is None or pd.isna(mult):
                continue
            applied[key] = market_approach.apply_multiple(key, float(mult), metrics[key], net_debt,
                                                          bridge.non_operating_assets)
            applied[key]["basis"] = "override" if sel.get("override") not in (None, "") else sel.get("statistic", "median")
        model["multiples"] = {"peers": pm, "statistics": stats, "subject_metrics": metrics, "applied": applied,
                              "rationale": mcfg.get("rationale", "")}

    # ---------------------------------------------------------------- asset approach
    model["nav"] = None
    if not hist.empty:
        ncfg, _ = get_config(session, assignment_id, "nav")
        assets = {k: _latest(hist, k) or 0.0 for k in ("ppe", "cwip", "intangible_assets", "non_current_investments",
                                                       "inventories", "trade_receivables", "cash_equivalents",
                                                       "other_current_assets")}
        liabs = {k: _latest(hist, k) or 0.0 for k in ("long_term_borrowings", "short_term_borrowings",
                                                      "trade_payables", "other_current_liabilities", "provisions")}
        model["nav"] = adj.adjusted_nav(assets, liabs, ncfg.get("fair_value_adjustments") or [],
                                        float(ncfg.get("contingent_liabilities") or 0))
        model["nav"]["as_at"] = hist.columns[-1]
        model["nav"]["rationale"] = ncfg.get("rationale", "")

    # ---------------------------------------------------------------- reconciliation & discounts
    values = {
        "DCF – FCFF": model["dcf_fcff"]["equity_value"] if model["dcf_fcff"] and not model["dcf_fcff"]["errors"] else None,
        "DCF – FCFE": model["dcf_fcfe"]["equity_value"] if model["dcf_fcfe"] and not model["dcf_fcfe"]["errors"] else None,
        "Market – EV/EBITDA": (model["multiples"] or {}).get("applied", {}).get("ev_ebitda", {}).get("equity_value"),
        "Market – EV/Revenue": (model["multiples"] or {}).get("applied", {}).get("ev_revenue", {}).get("equity_value"),
        "Market – P/E": (model["multiples"] or {}).get("applied", {}).get("pe", {}).get("equity_value"),
        "Asset – adjusted NAV": model["nav"]["adjusted_nav"] if model["nav"] else None,
    }
    rcfg, rrow = get_config(session, assignment_id, "reconciliation")
    weights = rcfg.get("weights", {})
    methods = [{"method": m, "equity_value": values[m], "weight": float(weights.get(m, 0) or 0)} for m in METHOD_NAMES]
    rec = adj.reconcile([m for m in methods if m["weight"] > 0 or m["equity_value"] is not None])
    rec["matrix"] = methods
    rec["rationale"] = rcfg.get("rationale", "")
    rec["approved"] = bool(rrow and rrow.status == "approved")
    used_without_value = [m["method"] for m in methods if m["weight"] > 0 and m["equity_value"] is None]
    if used_without_value:
        _exc(model, "high", "Reconciliation", f"Weighted methods without a value: {used_without_value}")
    if rec["status"] != "ok":
        _exc(model, "high", "Reconciliation", f"Method weights total {rec['weights_total']:.0%}, not 100%")
    model["reconciliation"] = rec

    dcfg, drow = get_config(session, assignment_id, "discounts")
    model["discounts"] = None
    if rec.get("weighted_value") is not None:
        try:
            dres = adj.apply_discounts(rec["weighted_value"], float(dcfg.get("dloc") or 0),
                                       float(dcfg.get("dlom") or 0), dcfg.get("method", "sequential"))
            answers = {**(dcfg.get("answers") or {}), "rationale": dcfg.get("rationale")}
            dres["flags"] = adj.assessment_flags(answers, dres["dloc"], dres["dlom"])
            dres["answers"] = dcfg.get("answers") or {}
            dres["rationale"] = dcfg.get("rationale", "")
            dres["approved"] = bool(drow and drow.status == "approved")
            for f in dres["flags"]:
                _exc(model, "medium", "DLOC/DLOM", f)
            model["discounts"] = dres
        except ValueError as e:
            _exc(model, "high", "DLOC/DLOM", str(e))

    model["conclusion"] = None
    if model["discounts"]:
        final = model["discounts"]["final_value"]
        model["conclusion"] = {
            "equity_value": final, "per_share_value": final * unit_factor / shares if shares else None,
            "shares": shares, "range_low": rec["range_low"], "range_high": rec["range_high"],
            "approved": rec["approved"] and model["discounts"]["approved"],
            "basis": "Weighted method values after DLOC/DLOM (reviewer approval required)"}

    # ---------------------------------------------------------------- sensitivity
    model["sensitivity"] = None
    if include_sensitivity and model["dcf_fcff"] and model["wacc"] and g is not None and not model["dcf_fcff"]["errors"]:
        model["sensitivity"] = sensitivities(model, ftable, drivers, hist, run, pv, session, assignment_id)
    model["parameters_status_ok"] = all(k in params and params[k].status == "approved" for k in parameters.REQUIRED)
    return model


def sensitivities(model: dict, ftable: pd.DataFrame, drivers: pd.DataFrame, hist: pd.DataFrame, run, pv: dict,
                  session: Session, assignment_id: int) -> dict:
    w0 = model["wacc"]["wacc"]
    g0 = model["dcf_fcff"]["terminal_growth"]
    shares = model["dcf_config"]["shares"]

    def per_share(eq: float) -> float:
        return eq * model["unit_factor"] / shares if shares else eq

    # exact (unrounded) grid points so the centre cell reconciles to the base DCF
    w_vals = [w0 + d for d in (-0.01, -0.005, 0, 0.005, 0.01)]
    g_vals = [g0 + d for d in (-0.01, -0.005, 0, 0.005, 0.01)]

    def f_wg(w, gg):
        if gg >= w:
            return np.nan
        return per_share(run("FCFF", w, ftable, gg).equity_value)

    grid_wg = dcf.sensitivity_grid(f_wg, w_vals, g_vals)
    b0, e0 = pv["beta"], pv["erp"]
    b_vals = [b0 + d for d in (-0.2, -0.1, 0, 0.1, 0.2)]
    e_vals = [e0 + d for d in (-0.01, -0.005, 0, 0.005, 0.01)]
    prem_total = model["capm"]["ke"] - model["capm"]["conventional_ke"]
    wc = model["wacc"]

    def f_be(b, e):
        ke = pv["risk_free_rate"] + b * e + prem_total
        w = wc["equity_weight"] * ke + wc["debt_weight"] * wc["after_tax_kd"]
        return f_wg(w, g0)

    grid_be = dcf.sensitivity_grid(f_be, b_vals, e_vals)
    gs = [-0.02, -0.01, 0, 0.01, 0.02]
    ms = [-0.02, -0.01, 0, 0.01, 0.02]
    ob = financials.opening_balances(hist)

    def f_gm(gsh, msh):
        res = fc.build_forecast(ob, fc.apply_shocks(drivers, gsh, msh), list(ftable.columns))
        return per_share(run("FCFF", w0, res.table, g0).equity_value)

    grid_gm = dcf.sensitivity_grid(f_gm, gs, ms)
    return {"wacc_vs_growth": {"rows": w_vals, "cols": g_vals, "values": grid_wg.values.tolist(),
                               "row_label": "WACC", "col_label": "Terminal growth"},
            "beta_vs_erp": {"rows": b_vals, "cols": e_vals, "values": grid_be.values.tolist(),
                            "row_label": "Beta", "col_label": "ERP"},
            "growth_vs_margin": {"rows": gs, "cols": ms, "values": grid_gm.values.tolist(),
                                 "row_label": "Revenue growth shift", "col_label": "EBITDA margin shift"},
            "measure": "DCF (FCFF) equity value per share before DLOC/DLOM"}


def approval_checklist(session: Session, assignment_id: int, model: dict) -> list[dict]:
    a = session.get(Assignment, assignment_id)
    items = []

    def add(item: str, ok: bool, detail: str = "") -> None:
        items.append({"item": item, "complete": bool(ok), "detail": detail})

    add("Mandatory assignment fields (purpose, basis, valuation/report date, valuer)",
        all([a.purpose, a.basis_of_value, a.valuation_date, a.report_date, a.valuer_details]),
        "Complete on the Assignments page")
    add("Approved historical financials", model.get("historical") is not None)
    norm = session.scalars(select(NormalisationAdjustment).where(
        NormalisationAdjustment.assignment_id == assignment_id, NormalisationAdjustment.status != "approved")).all()
    add("No draft normalisation adjustments", not norm, f"{len(norm)} draft")
    scen = model.get("dcf_config", {}).get("scenario", "base")
    pend = session.scalars(select(ForecastAssumption).where(ForecastAssumption.assignment_id == assignment_id,
                                                            ForecastAssumption.scenario == scen,
                                                            ForecastAssumption.status != "approved")).all()
    has_drivers = model.get("forecast") is not None
    add(f"Forecast drivers approved ({scen})", has_drivers and not pend, f"{len(pend)} pending")
    add("Required CAPM/WACC parameters approved with sources", model.get("parameters_status_ok", False))
    for key, label in (("capital_structure", "Capital structure"), ("dcf", "DCF configuration"),
                       ("discounts", "DLOC/DLOM assessment"), ("reconciliation", "Reconciliation & conclusion")):
        _, row = get_config(session, assignment_id, key)
        add(f"{label} approved", bool(row and row.status == "approved"))
    high = [e for e in model.get("exceptions", []) if e["severity"] == "high"]
    add("No high-severity exceptions open", not high, f"{len(high)} open")
    add("Valuation conclusion computed", model.get("conclusion") is not None)
    return items


def model_summary(model: dict) -> dict:
    """Small dict of headline numbers used by dashboard, QC and report cross-checks."""
    out = {"valuation_date": str(model["assignment"]["valuation_date"]), "company": model["company"]["name"],
           "currency": model["currency"], "unit": model["unit"]}
    if model.get("capm"):
        out["ke"] = model["capm"]["ke"]
    if model.get("wacc"):
        out["wacc"] = model["wacc"]["wacc"]
    if model.get("dcf_fcff"):
        out["dcf_fcff_equity"] = model["dcf_fcff"]["equity_value"]
        out["enterprise_value"] = model["dcf_fcff"]["operating_value"]
    if model.get("conclusion"):
        out["equity_value"] = model["conclusion"]["equity_value"]
        out["per_share_value"] = model["conclusion"]["per_share_value"]
        out["shares"] = model["conclusion"]["shares"]
    return out


def snapshot(model: dict) -> dict:
    return jsonable(model)


def valuation_date_of(model: dict) -> date:
    return model["assignment"]["valuation_date"]
