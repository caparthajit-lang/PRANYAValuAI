"""Review assistance: deterministic rule-based reviewers plus optional LLM drafting.

Deterministic reviewers always run (no AI needed). The LLM path receives only approved data the
user explicitly chose to send, and its output is stored as a draft for human editing/approval.
"""
from __future__ import annotations

import json

import numpy as np

from ai_engine import prompts
from ai_engine.providers import AIResult, get_provider
from report_engine.fmt import dt, num, pct


def forecast_review(model: dict) -> list[dict]:
    """Prompt C (deterministic version): compare drivers against historical trends."""
    out = []
    hist, fc = model.get("historical"), model.get("forecast")
    if not hist or not fc:
        return [{"driver": "-", "issue": "Historical or forecast data not available", "evidence": "", "suggestion": ""}]
    r = hist["ratios"]
    d = fc["drivers"]
    hg = r.loc["revenue_growth"].dropna()
    hm = r.loc["ebitda_margin"].dropna()
    g_avg = float(hg.mean()) if len(hg) else np.nan
    if float(d.loc["revenue_growth"].max()) > g_avg + 0.05:
        out.append({"driver": "revenue_growth", "issue": "Forecast growth exceeds historical average by >5 pts",
                    "evidence": f"historical avg {pct(g_avg)}, max forecast {pct(float(d.loc['revenue_growth'].max()))}",
                    "suggestion": "Obtain order-book / capacity evidence or moderate growth"})
    if float(d.loc["ebitda_margin"].max()) > float(hm.max()) + 0.02:
        out.append({"driver": "ebitda_margin", "issue": "Forecast margin above best historical margin by >2 pts",
                    "evidence": f"historical max {pct(float(hm.max()))}",
                    "suggestion": "Document cost initiatives supporting margin expansion"})
    cap = r.loc["capex_pct_revenue"].dropna()
    dep = r.loc["depreciation_pct_revenue"].dropna()
    if len(cap) and float(d.loc["capex_pct_revenue"].iloc[-1]) < float(d.loc["depreciation_pct_revenue"].iloc[-1]):
        out.append({"driver": "capex_pct_revenue", "issue": "Terminal-year capex below depreciation",
                    "evidence": "Steady-state growth normally needs capex ≥ depreciation",
                    "suggestion": "Review terminal-year reinvestment consistency with growth"})
    nwc_hist = r.loc["nwc_pct_revenue"].dropna()
    if len(nwc_hist) and abs(float(d.loc["nwc_pct_revenue"].mean()) - float(nwc_hist.iloc[-1])) > 0.05:
        out.append({"driver": "nwc_pct_revenue", "issue": "Working capital intensity differs from latest actual by >5 pts",
                    "evidence": f"latest {pct(float(nwc_hist.iloc[-1]))}", "suggestion": "Reconcile with debtor/creditor days"})
    if not out:
        out.append({"driver": "all", "issue": "No rule-based exceptions", "evidence": f"avg historical growth {pct(g_avg)}; "
                    f"capex/dep history {pct(float(cap.mean()) if len(cap) else None)}/{pct(float(dep.mean()) if len(dep) else None)}",
                    "suggestion": "Professional review still required"})
    return out


def peer_review(peers_df) -> list[dict]:
    """Prompt E (deterministic version)."""
    out = []
    if peers_df is None or peers_df.empty:
        return [{"question": "No peers imported", "evidence": ""}]
    inc = peers_df[peers_df["included"].astype(bool)]
    b = inc["levered_beta"].dropna()
    if len(b) >= 3:
        q1, q3 = np.percentile(b, [25, 75])
        iqr = q3 - q1
        for _, r in inc.iterrows():
            if r["levered_beta"] is not None and (r["levered_beta"] > q3 + 1.5 * iqr or r["levered_beta"] < q1 - 1.5 * iqr):
                out.append({"question": f"{r['name']}: beta {r['levered_beta']:.2f} is an outlier – retain?",
                            "evidence": f"IQR range {q1:.2f}–{q3:.2f}"})
    if len(inc) < 4:
        out.append({"question": f"Only {len(inc)} included peers – is the sample sufficient?", "evidence": ""})
    for _, r in inc.iterrows():
        if not r.get("source"):
            out.append({"question": f"{r['name']}: source missing", "evidence": ""})
        if not r.get("inclusion_rationale"):
            out.append({"question": f"{r['name']}: inclusion rationale missing", "evidence": ""})
    excluded = peers_df[~peers_df["included"].astype(bool)]
    for _, r in excluded.iterrows():
        out.append({"question": f"{r['name']} excluded – rationale: {r.get('inclusion_rationale') or 'not documented'}",
                    "evidence": ""})
    return out or [{"question": "No rule-based peer questions", "evidence": ""}]


def template_executive_summary(snap: dict) -> str:
    """Prompt I fallback: deterministic summary built only from snapshot numbers."""
    a, c = snap["assignment"], snap["company"]
    concl = snap.get("conclusion") or {}
    capm, wacc = snap.get("capm") or {}, snap.get("wacc") or {}
    methods = ", ".join(f"{m['method']} ({pct(m['weight'], 0)})" for m in (snap.get("reconciliation") or {})
                        .get("matrix", []) if m["weight"]) or "[REVIEW REQUIRED]"
    value = (f"{snap['currency']} {num(concl.get('equity_value'))} {snap['unit']} "
             f"({snap['currency']} {num(concl.get('per_share_value'))} per share)") if concl else "[REVIEW REQUIRED]"
    return (f"{c['name']} – valuation of {a.get('subject_interest') or '[REVIEW REQUIRED]'} as at "
            f"{dt(a.get('valuation_date'))} for the purpose of {a.get('purpose') or '[REVIEW REQUIRED]'}. "
            f"Basis of value: {a.get('basis_of_value') or '[REVIEW REQUIRED]'}; premise: "
            f"{a.get('premise_of_value') or '[REVIEW REQUIRED]'}. Methods and weights: {methods}. Key assumptions: "
            f"cost of equity {pct(capm.get('ke'))}, WACC {pct(wacc.get('wacc'))}, terminal growth "
            f"{pct((snap.get('dcf_fcff') or {}).get('terminal_growth'))}. Concluded value: {value}. The conclusion is "
            f"subject to the limitations stated in the report and to approval by the valuer.")


def run_prompt(code: str, payload: dict, required_keys: list[str]) -> AIResult:
    """Send a prompt with a JSON payload of approved data to the configured provider."""
    provider = get_provider()
    return provider.complete_json(prompts.load(code), json.dumps(payload, default=str)[:60000], required_keys)


def numbers_preserved(source_text: str, draft_text: str) -> list[str]:
    """Guardrail: list numbers in an AI draft that do not appear in the supplied data."""
    import re
    src = set(re.findall(r"\d[\d,]*\.?\d*", source_text))
    return [n for n in re.findall(r"\d[\d,]*\.?\d*", draft_text) if n not in src and len(n) > 2]
