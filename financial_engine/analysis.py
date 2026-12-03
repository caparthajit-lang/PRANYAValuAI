"""Historical financial analysis: derived lines, ratios, working capital, checks, normalisation.

All inputs are a DataFrame indexed by canonical line item with one column per period
(chronological order). Missing values stay NaN – nothing is silently filled.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from financial_engine.taxonomy import ASSET_ITEMS, EQUITY_LIABILITY_ITEMS

TOLERANCE = 0.5  # absolute tolerance (in model units) for reconciliation checks


def _row(df: pd.DataFrame, key: str) -> pd.Series:
    if key in df.index:
        return df.loc[key].astype(float)
    return pd.Series(np.nan, index=df.columns, dtype=float)


def _safe_div(a: pd.Series, b: pd.Series) -> pd.Series:
    b = b.replace(0, np.nan)
    return a / b


def derived_lines(df: pd.DataFrame) -> pd.DataFrame:
    """EBITDA, EBIT, total debt, net debt, operating NWC, total equity, capital employed."""
    rev = _row(df, "revenue")
    ebitda = rev - _row(df, "cost_of_materials") - _row(df, "employee_expenses") - _row(df, "other_expenses")
    ebit = ebitda - _row(df, "depreciation")
    debt = _row(df, "long_term_borrowings").fillna(0) + _row(df, "short_term_borrowings").fillna(0)
    cash = _row(df, "cash_equivalents")
    nwc = (_row(df, "inventories") + _row(df, "trade_receivables") + _row(df, "other_current_assets")
           - _row(df, "trade_payables") - _row(df, "other_current_liabilities"))
    equity = _row(df, "share_capital") + _row(df, "other_equity")
    out = pd.DataFrame({
        "ebitda": ebitda, "ebit": ebit, "total_debt": debt, "net_debt": debt - cash,
        "operating_nwc": nwc, "total_equity": equity, "capital_employed": equity + debt,
    }).T
    return out


def ratio_analysis(df: pd.DataFrame, days_in_year: int = 365) -> pd.DataFrame:
    """Key ratios. Each row is documented with its formula in RATIO_FORMULAS."""
    d = derived_lines(df)
    rev = _row(df, "revenue")
    cogs = _row(df, "cost_of_materials")
    r = {
        "revenue_growth": rev.pct_change(fill_method=None),
        "gross_margin": _safe_div(rev - cogs, rev),
        "ebitda_margin": _safe_div(d.loc["ebitda"], rev),
        "ebit_margin": _safe_div(d.loc["ebit"], rev),
        "pat_margin": _safe_div(_row(df, "pat"), rev),
        "receivable_days": _safe_div(_row(df, "trade_receivables"), rev) * days_in_year,
        "inventory_days": _safe_div(_row(df, "inventories"), cogs) * days_in_year,
        "payable_days": _safe_div(_row(df, "trade_payables"), cogs) * days_in_year,
        "nwc_pct_revenue": _safe_div(d.loc["operating_nwc"], rev),
        "debt_equity": _safe_div(d.loc["total_debt"], d.loc["total_equity"]),
        "net_debt_ebitda": _safe_div(d.loc["net_debt"], d.loc["ebitda"]),
        "interest_cover": _safe_div(d.loc["ebit"], _row(df, "finance_costs")),
        "cash_conversion": _safe_div(_row(df, "cfo"), d.loc["ebitda"]),
        "roce": _safe_div(d.loc["ebit"], d.loc["capital_employed"]),
        "effective_tax_rate": _safe_div(_row(df, "tax_expense"), _row(df, "pbt")),
        "capex_pct_revenue": _safe_div(_row(df, "capex").abs(), rev),
        "depreciation_pct_revenue": _safe_div(_row(df, "depreciation"), rev),
    }
    r["ccc_days"] = r["receivable_days"] + r["inventory_days"] - r["payable_days"]
    return pd.DataFrame(r).T


RATIO_FORMULAS = {
    "revenue_growth": "Revenue(t) / Revenue(t-1) - 1",
    "gross_margin": "(Revenue - Cost of materials) / Revenue",
    "ebitda_margin": "EBITDA / Revenue; EBITDA = Revenue - materials - employee - other expenses",
    "ebit_margin": "(EBITDA - Depreciation) / Revenue",
    "pat_margin": "PAT / Revenue",
    "receivable_days": "Trade receivables / Revenue x 365",
    "inventory_days": "Inventories / Cost of materials x 365",
    "payable_days": "Trade payables / Cost of materials x 365",
    "ccc_days": "Receivable days + Inventory days - Payable days",
    "nwc_pct_revenue": "(Inventories + Receivables + Other CA - Payables - Other CL) / Revenue",
    "debt_equity": "(LT + ST borrowings) / (Share capital + Other equity)",
    "net_debt_ebitda": "(Borrowings - Cash) / EBITDA",
    "interest_cover": "EBIT / Finance costs",
    "cash_conversion": "Cash from operations / EBITDA",
    "roce": "EBIT / (Equity + Borrowings)",
    "effective_tax_rate": "Tax expense / PBT",
    "capex_pct_revenue": "|Capex| / Revenue",
    "depreciation_pct_revenue": "Depreciation / Revenue",
}


@dataclass
class CheckResult:
    check: str
    period: str
    expected: float | None
    actual: float | None
    difference: float | None
    status: str  # pass | fail | not_available
    note: str = ""


def reconciliation_checks(df: pd.DataFrame, tol: float = TOLERANCE) -> list[CheckResult]:
    results: list[CheckResult] = []
    periods = list(df.columns)
    for p in periods:
        col = df[p]

        def val(k: str) -> float | None:
            v = col.get(k, np.nan)
            return None if pd.isna(v) else float(v)

        def add(name: str, expected: float | None, actual: float | None, note: str = "") -> None:
            if expected is None or actual is None:
                results.append(CheckResult(name, p, expected, actual, None, "not_available", note or "input missing"))
            else:
                diff = actual - expected
                results.append(CheckResult(name, p, expected, actual, round(diff, 4),
                                           "pass" if abs(diff) <= tol else "fail", note))

        assets = [val(k) for k in ASSET_ITEMS]
        liabs = [val(k) for k in EQUITY_LIABILITY_ITEMS]
        sum_a = sum(v for v in assets if v is not None) if any(v is not None for v in assets) else None
        sum_l = sum(v for v in liabs if v is not None) if any(v is not None for v in liabs) else None
        add("Total assets = sum of asset lines", sum_a, val("total_assets"))
        add("Total equity & liabilities = sum of lines", sum_l, val("total_equity_liabilities"))
        add("Assets = Equity + Liabilities", val("total_equity_liabilities"), val("total_assets"))
        parts = [val(k) for k in ("revenue", "other_income", "cost_of_materials", "employee_expenses",
                                  "other_expenses", "depreciation", "finance_costs")]
        if all(v is not None for v in parts):
            exc = val("exceptional_items") or 0.0
            exp_pbt = parts[0] + parts[1] - sum(parts[2:]) + exc
        else:
            exp_pbt = None
        add("PBT recomputed from P&L lines", exp_pbt, val("pbt"))
        pbt, tax = val("pbt"), val("tax_expense")
        add("PAT = PBT - Tax", None if pbt is None or tax is None else pbt - tax, val("pat"))
    for i in range(1, len(periods)):
        p0, p1 = periods[i - 1], periods[i]
        c0 = df[p0].get("cash_equivalents", np.nan)
        c1 = df[p1].get("cash_equivalents", np.nan)
        flows = [df[p1].get(k, np.nan) for k in ("cfo", "cfi", "cff")]
        if pd.isna(c0) or pd.isna(c1) or any(pd.isna(f) for f in flows):
            results.append(CheckResult("Cash flow movement = change in cash", p1, None, None, None,
                                       "not_available", "input missing"))
        else:
            exp = float(c1 - c0)
            act = float(sum(flows))
            results.append(CheckResult("Cash flow movement = change in cash", p1, exp, act,
                                       round(act - exp, 4), "pass" if abs(act - exp) <= tol else "fail"))
    return results


def normalised_ebitda(df: pd.DataFrame, adjustments: list[dict]) -> pd.DataFrame:
    """Reported EBITDA plus approved normalisation adjustments (amount +ve increases EBITDA)."""
    rep = derived_lines(df).loc["ebitda"]
    adj = pd.Series(0.0, index=df.columns)
    for a in adjustments:
        if a.get("period") in adj.index:
            adj[a["period"]] += float(a["amount"])
    return pd.DataFrame({"reported_ebitda": rep, "adjustments": adj, "normalised_ebitda": rep + adj}).T


def missing_items(df: pd.DataFrame, required: list[str]) -> list[tuple[str, str]]:
    out = []
    for k in required:
        for p in df.columns:
            if k not in df.index or pd.isna(df.at[k, p]):
                out.append((k, p))
    return out
