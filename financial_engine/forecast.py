"""Driver-based forecast with PPE, NWC and debt roll-forwards producing FCFF and FCFE."""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

DRIVERS: dict[str, str] = {
    "revenue_growth": "Revenue growth (decimal)",
    "ebitda_margin": "EBITDA margin (decimal of revenue)",
    "depreciation_pct_revenue": "Depreciation (decimal of revenue)",
    "capex_pct_revenue": "Capex (decimal of revenue)",
    "nwc_pct_revenue": "Closing operating NWC (decimal of revenue)",
    "tax_rate": "Tax rate (decimal)",
    "interest_rate": "Interest rate on average debt (decimal)",
    "net_borrowing": "Net borrowing / (repayment) (model units)",
}
SCENARIOS = ["base", "upside", "downside"]


@dataclass
class OpeningBalances:
    revenue: float
    ppe: float
    nwc: float
    debt: float
    period_label: str = "FY0"


@dataclass
class ForecastResult:
    table: pd.DataFrame  # index = line, columns = forecast periods
    checks: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def build_forecast(opening: OpeningBalances, drivers: pd.DataFrame, period_labels: list[str]) -> ForecastResult:
    """drivers: index = driver keys (DRIVERS), columns = year index 1..n (floats)."""
    missing = [d for d in DRIVERS if d not in drivers.index]
    if missing:
        raise ValueError(f"Missing forecast drivers: {', '.join(missing)}")
    n = drivers.shape[1]
    if len(period_labels) != n:
        raise ValueError("period_labels length must equal number of driver columns")
    if drivers.isna().any().any():
        raise ValueError("Forecast drivers contain blank values – complete or approve all drivers first")

    rows: dict[str, list[float]] = {k: [] for k in [
        "revenue", "ebitda", "depreciation", "ebit", "tax_on_ebit", "nopat", "capex", "opening_nwc",
        "closing_nwc", "change_in_nwc", "fcff", "opening_ppe", "closing_ppe", "opening_debt", "net_borrowing",
        "closing_debt", "interest", "pbt", "tax", "pat", "fcfe"]}
    warnings: list[str] = []
    rev, ppe, nwc, debt = opening.revenue, opening.ppe, opening.nwc, opening.debt
    for i, col in enumerate(drivers.columns):
        d = drivers[col].astype(float)
        if d["revenue_growth"] <= -1:
            raise ValueError(f"{period_labels[i]}: revenue growth must exceed -100%")
        for k in ("ebitda_margin", "tax_rate", "interest_rate"):
            if not (-1 < d[k] < 1):
                warnings.append(f"{period_labels[i]}: {k} = {d[k]:.4f} outside (-100%, 100%)")
        new_rev = rev * (1 + d["revenue_growth"])
        ebitda = new_rev * d["ebitda_margin"]
        dep = new_rev * d["depreciation_pct_revenue"]
        ebit = ebitda - dep
        tax_on_ebit = max(ebit, 0.0) * d["tax_rate"]
        capex = new_rev * d["capex_pct_revenue"]
        closing_nwc = new_rev * d["nwc_pct_revenue"]
        d_nwc = closing_nwc - nwc
        fcff = ebit - tax_on_ebit + dep - capex - d_nwc
        closing_ppe = ppe + capex - dep
        closing_debt = debt + d["net_borrowing"]
        if closing_debt < -1e-9:
            warnings.append(f"{period_labels[i]}: repayment exceeds opening debt (closing debt negative)")
        if closing_ppe < 0:
            warnings.append(f"{period_labels[i]}: closing PPE negative – depreciation exceeds asset base")
        interest = (debt + closing_debt) / 2 * d["interest_rate"]
        pbt = ebit - interest
        tax = max(pbt, 0.0) * d["tax_rate"]
        pat = pbt - tax
        fcfe = fcff - interest * (1 - d["tax_rate"]) + d["net_borrowing"]
        for k, v in [("revenue", new_rev), ("ebitda", ebitda), ("depreciation", dep), ("ebit", ebit),
                     ("tax_on_ebit", tax_on_ebit), ("nopat", ebit - tax_on_ebit), ("capex", capex),
                     ("opening_nwc", nwc), ("closing_nwc", closing_nwc), ("change_in_nwc", d_nwc),
                     ("fcff", fcff), ("opening_ppe", ppe), ("closing_ppe", closing_ppe),
                     ("opening_debt", debt), ("net_borrowing", d["net_borrowing"]),
                     ("closing_debt", closing_debt), ("interest", interest), ("pbt", pbt), ("tax", tax),
                     ("pat", pat), ("fcfe", fcfe)]:
            rows[k].append(v)
        rev, ppe, nwc, debt = new_rev, closing_ppe, closing_nwc, closing_debt

    table = pd.DataFrame(rows, index=period_labels).T
    checks = []
    for p in period_labels:
        c = table[p]
        checks.append({"period": p, "check": "PPE roll-forward",
                       "difference": round(c["opening_ppe"] + c["capex"] - c["depreciation"] - c["closing_ppe"], 6)})
        checks.append({"period": p, "check": "Debt roll-forward",
                       "difference": round(c["opening_debt"] + c["net_borrowing"] - c["closing_debt"], 6)})
        checks.append({"period": p, "check": "FCFF = NOPAT + D&A - Capex - dNWC",
                       "difference": round(c["nopat"] + c["depreciation"] - c["capex"] - c["change_in_nwc"] - c["fcff"], 6)})
    for ch in checks:
        ch["status"] = "pass" if abs(ch["difference"]) < 1e-6 else "fail"
    return ForecastResult(table=table, checks=checks, warnings=warnings)


def apply_shocks(drivers: pd.DataFrame, growth_shift: float = 0.0, margin_shift: float = 0.0) -> pd.DataFrame:
    """Return a copy of drivers with additive shifts – used for operational sensitivities."""
    out = drivers.copy().astype(float)
    out.loc["revenue_growth"] += growth_shift
    out.loc["ebitda_margin"] += margin_shift
    return out
