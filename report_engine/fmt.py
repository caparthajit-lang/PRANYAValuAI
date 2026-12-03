"""Presentation formatting. Rounding happens only here, never in calculations."""
from __future__ import annotations

import math
from datetime import date, datetime


def _indian_group(int_part: str) -> str:
    if len(int_part) <= 3:
        return int_part
    head, tail = int_part[:-3], int_part[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups) + "," + tail


def num(v, decimals: int = 2, indian: bool = True) -> str:
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return "–"
    neg = v < 0
    s = f"{abs(v):.{decimals}f}"
    ip, _, dp = s.partition(".")
    ip = _indian_group(ip) if indian else f"{int(ip):,}"
    out = ip + ("." + dp if dp else "")
    return f"({out})" if neg else out


def pct(v, decimals: int = 2) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    return f"{v * 100:.{decimals}f}%"


def mult(v, decimals: int = 2) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "–"
    return f"{v:.{decimals}f}x"


def dt(v) -> str:
    if v is None:
        return "[REVIEW REQUIRED]"
    if isinstance(v, str):
        try:
            v = date.fromisoformat(v[:10])
        except ValueError:
            return v
    if isinstance(v, datetime):
        v = v.date()
    return v.strftime("%d %B %Y")


def text(v) -> str:
    return str(v).strip() if v not in (None, "") else "[REVIEW REQUIRED]"
