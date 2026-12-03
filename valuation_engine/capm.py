"""Beta, ERP, risk-free selection, CAPM, cost of debt and WACC.

Every function is deterministic and works in decimals (0.0675 = 6.75%). Rounding is applied
only at presentation time.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

import numpy as np
import pandas as pd

MIN_OBSERVATIONS = {"daily": 120, "weekly": 52, "monthly": 36}
_RESAMPLE = {"weekly": "W-FRI", "monthly": "ME"}


# --------------------------------------------------------------------------- returns & regression
def to_returns(prices: pd.Series, frequency: str) -> pd.Series:
    """Simple returns from a date-indexed price/level series at the chosen frequency."""
    s = prices.dropna().sort_index()
    s.index = pd.to_datetime(s.index)
    if frequency != "daily":
        s = s.resample(_RESAMPLE[frequency]).last().dropna()
    return s.pct_change().dropna()


@dataclass
class RegressionBeta:
    raw_beta: float
    adjusted_beta: float
    alpha: float
    r_squared: float
    std_error: float
    t_stat: float
    observations: int
    start: str
    end: str
    frequency: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def regression_beta(stock_prices: pd.Series, index_prices: pd.Series, frequency: str = "weekly",
                    start: date | None = None, end: date | None = None,
                    blume_weight: float = 2 / 3) -> tuple[RegressionBeta, pd.DataFrame]:
    """OLS beta = Cov(Ri, Rm) / Var(Rm) on aligned returns. Adjusted beta uses Blume (w*raw + (1-w)*1)."""
    if frequency not in MIN_OBSERVATIONS:
        raise ValueError("frequency must be daily, weekly or monthly")
    sp, ip = stock_prices.copy(), index_prices.copy()
    sp.index, ip.index = pd.to_datetime(sp.index), pd.to_datetime(ip.index)
    if start is not None:
        sp, ip = sp[sp.index >= pd.Timestamp(start)], ip[ip.index >= pd.Timestamp(start)]
    if end is not None:
        sp, ip = sp[sp.index <= pd.Timestamp(end)], ip[ip.index <= pd.Timestamp(end)]
    # align price dates first so both returns are measured over identical intervals
    aligned_prices = pd.concat([sp.rename("stock"), ip.rename("market")], axis=1, join="inner").dropna()
    dropped = max(len(sp), len(ip)) - len(aligned_prices)
    rs = to_returns(aligned_prices["stock"], frequency)
    rm = to_returns(aligned_prices["market"], frequency)
    data = pd.concat([rs.rename("stock_return"), rm.rename("market_return")], axis=1, join="inner").dropna()
    n = len(data)
    if n < 3:
        raise ValueError("Insufficient aligned observations for regression (need at least 3)")
    x, y = data["market_return"].to_numpy(), data["stock_return"].to_numpy()
    xm, ym = x.mean(), y.mean()
    sxx = float(((x - xm) ** 2).sum())
    if sxx == 0:
        raise ValueError("Market returns have zero variance")
    beta = float(((x - xm) * (y - ym)).sum() / sxx)
    alpha = float(ym - beta * xm)
    resid = y - (alpha + beta * x)
    ssr = float((resid ** 2).sum())
    sst = float(((y - ym) ** 2).sum())
    r2 = 1 - ssr / sst if sst > 0 else float("nan")
    se = float(np.sqrt(ssr / (n - 2) / sxx)) if n > 2 else float("nan")
    warnings: list[str] = []
    if n < MIN_OBSERVATIONS[frequency]:
        warnings.append(f"Only {n} {frequency} observations; at least {MIN_OBSERVATIONS[frequency]} recommended")
    if dropped > 0:
        warnings.append(f"{dropped} non-matching price dates excluded during alignment")
    if r2 < 0.10:
        warnings.append(f"Low R-squared ({r2:.3f}); beta is statistically weak – consider bottom-up beta")
    z = np.abs((x - xm) / x.std(ddof=1)) if n > 2 else np.zeros(n)
    outliers = int((z > 4).sum())
    if outliers:
        warnings.append(f"{outliers} market-return outlier(s) beyond 4 standard deviations – review corporate actions")
    res = RegressionBeta(
        raw_beta=beta, adjusted_beta=blume_weight * beta + (1 - blume_weight) * 1.0, alpha=alpha,
        r_squared=r2, std_error=se, t_stat=beta / se if se else float("nan"), observations=n,
        start=str(data.index.min().date()), end=str(data.index.max().date()), frequency=frequency,
        warnings=warnings)
    return res, data


# --------------------------------------------------------------------------- Hamada / bottom-up beta
def unlever_beta(levered_beta: float, tax_rate: float, debt_to_equity: float) -> float:
    """Hamada: Bu = BL / [1 + (1 - t) x D/E]."""
    return levered_beta / (1 + (1 - tax_rate) * debt_to_equity)


def relever_beta(unlevered_beta: float, tax_rate: float, debt_to_equity: float) -> float:
    """Hamada: BL = Bu x [1 + (1 - t) x D/E]."""
    return unlevered_beta * (1 + (1 - tax_rate) * debt_to_equity)


def bottom_up_beta(peers: pd.DataFrame, subject_de: float, subject_tax: float,
                   statistic: str = "median") -> dict:
    """peers columns: name, levered_beta, debt, market_cap, tax_rate, included (bool).

    Each peer's beta is unlevered with its own D/E and tax rate, aggregated with the selected
    statistic and relevered at the subject's D/E and tax rate.
    """
    required = ["name", "levered_beta", "debt", "market_cap", "tax_rate"]
    for c in required:
        if c not in peers.columns:
            raise ValueError(f"Peer data missing column '{c}'")
    df = peers.copy()
    if "included" not in df.columns:
        df["included"] = True
    df["exclusion_reason"] = ""
    for c in ["levered_beta", "debt", "market_cap", "tax_rate"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    bad = df[required[1:]].isna().any(axis=1) | (df["market_cap"] <= 0)
    df.loc[bad, "exclusion_reason"] = "incomplete or invalid data"
    df.loc[~df["included"].astype(bool) & ~bad, "exclusion_reason"] = "excluded by user"
    df["debt_to_equity"] = df["debt"] / df["market_cap"]
    df["unlevered_beta"] = [
        unlever_beta(b, t, de) if not pd.isna(b) and not pd.isna(de) else np.nan
        for b, t, de in zip(df["levered_beta"], df["tax_rate"], df["debt_to_equity"])]
    used = df[df["included"].astype(bool) & ~bad]
    if used.empty:
        raise ValueError("No peers with complete data are included – bottom-up beta cannot be computed")
    stats = {"mean": float(used["unlevered_beta"].mean()), "median": float(used["unlevered_beta"].median()),
             "min": float(used["unlevered_beta"].min()), "max": float(used["unlevered_beta"].max()),
             "count": int(len(used))}
    if statistic not in ("mean", "median"):
        raise ValueError("statistic must be mean or median")
    selected_bu = stats[statistic]
    relevered = relever_beta(selected_bu, subject_tax, subject_de)
    return {"peer_table": df, "statistics": stats, "statistic": statistic,
            "selected_unlevered_beta": selected_bu, "subject_de": subject_de, "subject_tax": subject_tax,
            "relevered_beta": relevered}


# --------------------------------------------------------------------------- ERP
def historical_erp(market_returns: pd.Series, rf_returns: pd.Series, method: str = "arithmetic",
                   start_year: int | None = None, end_year: int | None = None) -> dict:
    """Series indexed by year. Uses only years present in BOTH series (periods aligned)."""
    m = market_returns.dropna().astype(float)
    r = rf_returns.dropna().astype(float)
    if start_year is not None:
        m, r = m[m.index >= start_year], r[r.index >= start_year]
    if end_year is not None:
        m, r = m[m.index <= end_year], r[r.index <= end_year]
    common = sorted(set(m.index) & set(r.index))
    only_m = sorted(set(m.index) - set(r.index))
    only_r = sorted(set(r.index) - set(m.index))
    if len(common) < 2:
        raise ValueError("Fewer than two aligned years between market and risk-free series")
    m, r = m.loc[common], r.loc[common]
    if method == "arithmetic":
        erp = float((m - r).mean())
        mkt, rfr = float(m.mean()), float(r.mean())
    elif method == "geometric":
        n = len(common)
        mkt = float(np.prod(1 + m) ** (1 / n) - 1)
        rfr = float(np.prod(1 + r) ** (1 / n) - 1)
        erp = mkt - rfr
    else:
        raise ValueError("method must be arithmetic or geometric")
    warnings = []
    if only_m or only_r:
        warnings.append(f"Years excluded for misalignment – market only: {only_m}, risk-free only: {only_r}")
    return {"erp": erp, "market_return": mkt, "rf_return": rfr, "method": method,
            "years": [int(y) for y in common], "start_year": int(common[0]), "end_year": int(common[-1]),
            "observations": len(common), "warnings": warnings}


def implied_erp_gordon(index_level: float, current_cash_yield: float, growth: float, rf: float) -> dict:
    """Single-stage implied ERP: E(Rm) = D0(1+g)/P0 + g ; ERP = E(Rm) - rf."""
    if index_level <= 0:
        raise ValueError("Index level must be positive")
    d0 = index_level * current_cash_yield
    expected_return = d0 * (1 + growth) / index_level + growth
    return {"index_level": index_level, "cash_yield": current_cash_yield, "growth": growth, "rf": rf,
            "expected_market_return": expected_return, "erp": expected_return - rf,
            "limitations": "Single-stage model; sensitive to cash-yield and perpetual growth assumptions; "
                           "assumes stable payout and growth."}


# --------------------------------------------------------------------------- risk-free selection
def select_risk_free(observations: pd.DataFrame, valuation_date: date, instrument: str | None = None,
                     tenor: str | None = None, max_gap_days: int = 7) -> dict:
    """Pick the latest observation on/before the valuation date. Never substitutes later data.

    observations columns: id, value, observation_date, publication_date (optional), instrument, tenor.
    Returns dict(status=ok|warning|missing, observation=row-dict|None, messages=[...]).
    """
    msgs: list[str] = []
    df = observations.copy()
    if df.empty:
        return {"status": "missing", "observation": None,
                "messages": ["No risk-free observations imported – import an authorised dataset or enter manually"]}
    df["observation_date"] = pd.to_datetime(df["observation_date"]).dt.date
    if instrument:
        df = df[df["instrument"] == instrument]
    if tenor:
        df = df[df["tenor"] == tenor]
    after = df[df["observation_date"] > valuation_date]
    eligible = df[df["observation_date"] <= valuation_date]
    if "publication_date" in eligible.columns:
        pub = pd.to_datetime(eligible["publication_date"], errors="coerce").dt.date
        late = eligible[pub.notna() & (pub > valuation_date)]
        if len(late):
            msgs.append(f"{len(late)} observation(s) published after the valuation date were excluded")
            eligible = eligible[~eligible.index.isin(late.index)]
    if eligible.empty:
        msgs.append("No observation on or before the valuation date – value NOT fabricated; manual entry with source required")
        if len(after):
            msgs.append(f"{len(after)} later observation(s) exist but are not used without explicit instruction")
        return {"status": "missing", "observation": None, "messages": msgs}
    row = eligible.sort_values("observation_date").iloc[-1]
    gap = (valuation_date - row["observation_date"]).days
    status = "ok"
    if gap > max_gap_days:
        status = "warning"
        msgs.append(f"Nearest observation is {gap} days before the valuation date (tolerance {max_gap_days})")
    elif gap > 0:
        msgs.append(f"Valuation date not a reporting day; latest prior observation ({gap} day(s) earlier) used")
    return {"status": status, "observation": row.to_dict(), "gap_days": gap, "messages": msgs}


# --------------------------------------------------------------------------- CAPM / Kd / WACC
@dataclass
class Premium:
    name: str
    value: float
    approved: bool = False
    rationale: str = ""


def cost_of_equity(rf: float, beta: float, erp: float, premiums: list[Premium] | None = None,
                   erp_includes_country_risk: bool = False) -> dict:
    """Conventional CAPM Ke = Rf + B x ERP, plus only *approved* optional premiums."""
    premiums = premiums or []
    base = rf + beta * erp
    included, excluded, flags = [], [], []
    for p in premiums:
        if p.value == 0:
            continue
        if p.name == "country_risk_premium" and erp_includes_country_risk:
            flags.append("Country risk premium added although selected ERP already includes country risk "
                         "– potential double counting")
        (included if p.approved else excluded).append(p)
    total_prem = sum(p.value for p in included)
    for p in excluded:
        flags.append(f"{p.name} ({p.value:.4%}) not approved – excluded from cost of equity")
    if any(p.name == "company_specific_premium" for p in included):
        flags.append("Company-specific premium applied – confirm the risk is not already reflected in forecasts")
    return {"rf": rf, "beta": beta, "erp": erp, "conventional_ke": base,
            "premiums_included": [asdict(p) for p in included],
            "premiums_excluded": [asdict(p) for p in excluded],
            "ke": base + total_prem, "model": "extended" if included else "conventional", "flags": flags}


def after_tax_cost_of_debt(pre_tax_kd: float, tax_rate: float) -> float:
    return pre_tax_kd * (1 - tax_rate)


def wacc(ke: float, pre_tax_kd: float, tax_rate: float, equity_value: float | None = None,
         debt_value: float | None = None, target_debt_weight: float | None = None) -> dict:
    """WACC = E/(D+E) x Ke + D/(D+E) x Kd x (1 - T). Weights from values or a target D/(D+E)."""
    if target_debt_weight is not None:
        if not 0 <= target_debt_weight < 1:
            raise ValueError("Target debt weight must be in [0, 1)")
        wd = target_debt_weight
        basis = "target capital structure"
    else:
        if equity_value is None or debt_value is None or equity_value + debt_value <= 0:
            raise ValueError("Equity and debt values required for market/book-value weights")
        wd = debt_value / (equity_value + debt_value)
        basis = "value weights"
    we = 1 - wd
    kd_post = after_tax_cost_of_debt(pre_tax_kd, tax_rate)
    w = we * ke + wd * kd_post
    return {"ke": ke, "pre_tax_kd": pre_tax_kd, "tax_rate": tax_rate, "after_tax_kd": kd_post,
            "equity_weight": we, "debt_weight": wd, "weights_total": we + wd,
            "implied_de": wd / we if we else float("inf"), "wacc": w, "basis": basis}
