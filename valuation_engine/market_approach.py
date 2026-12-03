"""Comparable-company multiples (EV/EBITDA, EV/Revenue, P/E)."""
from __future__ import annotations

import numpy as np
import pandas as pd

MULTIPLES = {
    "ev_ebitda": ("EV/EBITDA", "ebitda", "EV"),
    "ev_revenue": ("EV/Revenue", "revenue", "EV"),
    "pe": ("P/E", "pat", "Equity"),
}


def peer_multiples(peers: pd.DataFrame) -> pd.DataFrame:
    """peers: name, market_cap, debt, cash, revenue, ebitda, pat, included. EV = mcap + debt - cash."""
    df = peers.copy()
    for c in ["market_cap", "debt", "cash", "revenue", "ebitda", "pat"]:
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    df["ev"] = df["market_cap"] + df["debt"].fillna(0) - df["cash"].fillna(0)
    df["ev_ebitda"] = np.where(df["ebitda"] > 0, df["ev"] / df["ebitda"], np.nan)
    df["ev_revenue"] = np.where(df["revenue"] > 0, df["ev"] / df["revenue"], np.nan)
    df["pe"] = np.where(df["pat"] > 0, df["market_cap"] / df["pat"], np.nan)
    return df


def multiple_statistics(df: pd.DataFrame) -> pd.DataFrame:
    used = df[df.get("included", True).astype(bool)] if "included" in df.columns else df
    rows = {}
    for key, (label, _, _) in MULTIPLES.items():
        s = used[key].dropna()
        rows[label] = {"count": int(s.count()), "mean": s.mean(), "median": s.median(),
                       "min": s.min(), "max": s.max()}
    return pd.DataFrame(rows).T


def apply_multiple(key: str, multiple: float, subject_metric: float, net_debt: float = 0.0,
                   non_operating_assets: float = 0.0) -> dict:
    label, metric, kind = MULTIPLES[key]
    if subject_metric is None or subject_metric <= 0:
        return {"multiple": label, "error": f"Subject {metric} is not positive – multiple not meaningful"}
    value = multiple * subject_metric
    if kind == "EV":
        equity = value - net_debt + non_operating_assets
        return {"multiple": label, "selected_multiple": multiple, "subject_metric": subject_metric,
                "enterprise_value": value, "net_debt": net_debt, "non_operating_assets": non_operating_assets,
                "equity_value": equity}
    return {"multiple": label, "selected_multiple": multiple, "subject_metric": subject_metric,
            "equity_value": value + non_operating_assets, "non_operating_assets": non_operating_assets}
