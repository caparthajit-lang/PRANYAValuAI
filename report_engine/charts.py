"""Static report charts (matplotlib), reproducible from snapshot data."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

NAVY, TEAL, GREY = "#1F4E79", "#2E8B8B", "#9AA5B1"


def revenue_ebitda_chart(snap: dict, out_dir: Path) -> Path | None:
    hist, fc = snap.get("historical"), snap.get("forecast")
    if not hist:
        return None
    per = list(hist["periods"])
    rev = [hist["table"]["revenue"].get(p) for p in per]
    ebitda = [hist["derived"]["ebitda"].get(p) for p in per]
    colors = [NAVY] * len(per)
    if fc:
        per += fc["periods"]
        rev += [fc["table"]["revenue"].get(p) for p in fc["periods"]]
        ebitda += [fc["table"]["ebitda"].get(p) for p in fc["periods"]]
        colors += [GREY] * len(fc["periods"])
    fig, ax = plt.subplots(figsize=(7, 3.2), dpi=150)
    ax.bar(per, rev, color=colors, label="Revenue")
    ax.plot(per, ebitda, color=TEAL, marker="o", label="EBITDA")
    ax.set_ylabel(f"{snap['currency']} {snap['unit']}")
    ax.tick_params(axis="x", labelrotation=45, labelsize=7)
    ax.legend(frameon=False, fontsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    path = out_dir / "chart_revenue_ebitda.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def football_field(snap: dict, out_dir: Path) -> Path | None:
    rec = snap.get("reconciliation") or {}
    rows = [(m["method"], m["equity_value"]) for m in rec.get("matrix", []) if m["equity_value"] is not None]
    if not rows:
        return None
    fig, ax = plt.subplots(figsize=(7, 0.45 * len(rows) + 1.2), dpi=150)
    names = [r[0] for r in rows]
    vals = [r[1] for r in rows]
    ax.barh(names, vals, color=NAVY)
    concl = (snap.get("conclusion") or {}).get("equity_value")
    if concl:
        ax.axvline(concl, color=TEAL, linestyle="--", label="Concluded value")
        ax.legend(frameon=False, fontsize=7)
    ax.set_xlabel(f"Equity value ({snap['currency']} {snap['unit']})")
    ax.tick_params(labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    path = out_dir / "chart_valuation_range.png"
    fig.savefig(path)
    plt.close(fig)
    return path
