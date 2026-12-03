"""Prompt library loader (Prompts A–J from the master specification live in ai_engine/prompts/*.md)."""
from __future__ import annotations

from config import settings

PROMPTS = {
    "A": ("document_extraction", "Document extraction"),
    "B": ("financial_analysis", "Financial analysis"),
    "C": ("forecast_review", "Forecast review"),
    "D": ("capm_parameter_research", "CAPM parameter research"),
    "E": ("beta_peer_review", "Beta peer review"),
    "F": ("market_data_consistency", "Market data consistency"),
    "G": ("valuation_risk_review", "Valuation risk review"),
    "H": ("report_drafting", "Report drafting"),
    "I": ("executive_summary", "Executive summary"),
    "J": ("quality_control", "Quality control"),
}
GUARDRAIL = (
    "\n\nGlobal rules: use ONLY the data supplied in this message. Do not invent values, sources, dates or "
    "standards compliance. Preserve every number exactly. Mark anything missing as [REVIEW REQUIRED]. "
    "Respond with a single JSON object only.")


def load(code: str) -> str:
    fname, _ = PROMPTS[code]
    return (settings.PROMPT_DIR / f"{code}_{fname}.md").read_text(encoding="utf-8-sig") + GUARDRAIL
