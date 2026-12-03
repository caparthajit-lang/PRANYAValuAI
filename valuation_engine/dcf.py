"""FCFF / FCFE discounted cash flow with Gordon or exit-multiple terminal value and equity bridge."""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class BridgeItems:
    cash: float = 0.0
    non_operating_assets: float = 0.0
    debt: float = 0.0
    debt_like_items: float = 0.0
    non_controlling_interest: float = 0.0


@dataclass
class DCFResult:
    basis: str
    discount_rate: float
    terminal_growth: float | None
    terminal_method: str
    convention: str
    schedule: pd.DataFrame
    sum_pv_cash_flows: float
    terminal_value: float
    pv_terminal_value: float
    operating_value: float  # EV for FCFF, PV of equity cash flows for FCFE
    bridge: list[tuple[str, float]]
    equity_value: float
    per_share_value: float | None
    tv_share: float
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"basis": self.basis, "discount_rate": self.discount_rate,
                "terminal_growth": self.terminal_growth, "terminal_method": self.terminal_method,
                "convention": self.convention, "schedule": self.schedule.reset_index().to_dict("records"),
                "sum_pv_cash_flows": self.sum_pv_cash_flows, "terminal_value": self.terminal_value,
                "pv_terminal_value": self.pv_terminal_value, "operating_value": self.operating_value,
                "bridge": self.bridge, "equity_value": self.equity_value,
                "per_share_value": self.per_share_value, "tv_share": self.tv_share,
                "warnings": self.warnings, "errors": self.errors}


def discount_periods(n: int, convention: str = "year_end", first_fraction: float = 1.0) -> list[float]:
    if not 0 < first_fraction <= 1:
        raise ValueError("first_fraction must be in (0, 1]")
    ends = [first_fraction + i for i in range(n)]
    if convention == "year_end":
        return ends
    if convention == "mid_year":
        return [first_fraction / 2] + [e - 0.5 for e in ends[1:]]
    raise ValueError("convention must be year_end or mid_year")


def run_dcf(cash_flows: list[float], period_labels: list[str], discount_rate: float, *, basis: str = "FCFF",
            terminal_method: str = "gordon", terminal_growth: float | None = 0.05,
            exit_multiple: float | None = None, terminal_metric: float | None = None,
            convention: str = "year_end", first_fraction: float = 1.0,
            bridge: BridgeItems | None = None, shares: float | None = None, unit_factor: float = 1.0) -> DCFResult:
    """Discount explicit cash flows and a terminal value; build the equity bridge.

    For FCFF the discount rate is WACC and debt is deducted; for FCFE it is Ke and debt is not deducted.
    unit_factor converts model units to currency for the per-share value (e.g. lakhs -> 1e5).
    """
    if basis not in ("FCFF", "FCFE"):
        raise ValueError("basis must be FCFF or FCFE")
    n = len(cash_flows)
    if n == 0 or n != len(period_labels):
        raise ValueError("cash_flows and period_labels must be non-empty and equal length")
    errors, warnings = [], []
    bridge = bridge or BridgeItems()
    cfs = list(cash_flows)
    cfs[0] = cfs[0] * first_fraction
    t = discount_periods(n, convention, first_fraction)
    dfs = [1 / (1 + discount_rate) ** ti for ti in t]
    pvs = [c * f for c, f in zip(cfs, dfs)]
    schedule = pd.DataFrame({"cash_flow": cfs, "period": t, "discount_factor": dfs, "present_value": pvs},
                            index=period_labels)
    tv = 0.0
    if terminal_method == "gordon":
        if terminal_growth is None:
            raise ValueError("terminal_growth required for Gordon growth method")
        if terminal_growth >= discount_rate:
            errors.append(f"Terminal growth ({terminal_growth:.2%}) must be below the discount rate "
                          f"({discount_rate:.2%}) – Gordon growth value is mathematically invalid")
        else:
            tv = cash_flows[-1] * (1 + terminal_growth) / (discount_rate - terminal_growth)
        if terminal_growth > 0.08:
            warnings.append("Terminal growth above 8% nominal – check against long-term economic growth")
    elif terminal_method == "exit_multiple":
        if exit_multiple is None or terminal_metric is None:
            raise ValueError("exit_multiple and terminal_metric required for exit multiple method")
        tv = exit_multiple * terminal_metric
    else:
        raise ValueError("terminal_method must be gordon or exit_multiple")
    tv_period = first_fraction + n - 1  # TV is discounted from the end of the explicit period
    pv_tv = tv / (1 + discount_rate) ** tv_period
    sum_pv = float(sum(pvs))
    op_value = sum_pv + pv_tv
    if basis == "FCFF":
        items = [("Enterprise value (PV of FCFF + PV of TV)", op_value),
                 ("Add: cash and cash equivalents", bridge.cash),
                 ("Add: non-operating assets", bridge.non_operating_assets),
                 ("Less: borrowings", -bridge.debt),
                 ("Less: debt-like items", -bridge.debt_like_items),
                 ("Less: non-controlling interests", -bridge.non_controlling_interest)]
    else:
        items = [("PV of FCFE + PV of TV", op_value),
                 ("Add: surplus cash", bridge.cash),
                 ("Add: non-operating assets", bridge.non_operating_assets),
                 ("Less: debt-like items not in FCFE", -bridge.debt_like_items),
                 ("Less: non-controlling interests", -bridge.non_controlling_interest)]
    equity = float(sum(v for _, v in items))
    per_share = equity * unit_factor / shares if shares else None
    if not shares:
        warnings.append("Share count not provided – per-share value not computed")
    tv_share = pv_tv / op_value if op_value else float("nan")
    if tv_share > 0.75:
        warnings.append(f"Terminal value is {tv_share:.0%} of value – high concentration, review explicit period")
    if equity < 0:
        warnings.append("Negative equity value – review debt, cash flows and assumptions")
    return DCFResult(basis, discount_rate, terminal_growth if terminal_method == "gordon" else None,
                     terminal_method, convention, schedule, sum_pv, tv, pv_tv, op_value, items, equity,
                     per_share, tv_share, warnings, errors)


def sensitivity_grid(func, row_values: list[float], col_values: list[float]) -> pd.DataFrame:
    """Generic 2-D sensitivity: func(row_value, col_value) -> float."""
    data = [[func(r, c) for c in col_values] for r in row_values]
    return pd.DataFrame(data, index=row_values, columns=col_values)
