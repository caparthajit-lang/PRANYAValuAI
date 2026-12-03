"""Asset approach (adjusted NAV), DLOC/DLOM assessment and method reconciliation.

No default discount percentages are applied anywhere: DLOC/DLOM rates are user inputs that
start at zero and require a documented assessment and approval.
"""
from __future__ import annotations


def adjusted_nav(book_assets: dict[str, float], book_liabilities: dict[str, float],
                 fair_value_adjustments: list[dict] | None = None, contingent_liabilities: float = 0.0) -> dict:
    """fair_value_adjustments: [{item, adjustment, tax_effect, source}] – adjustment +ve increases NAV."""
    fair_value_adjustments = fair_value_adjustments or []
    total_assets = sum(book_assets.values())
    total_liabs = sum(book_liabilities.values())
    book_nav = total_assets - total_liabs
    adj_total = sum(float(a.get("adjustment", 0)) - float(a.get("tax_effect", 0)) for a in fair_value_adjustments)
    nav = book_nav + adj_total - contingent_liabilities
    return {"book_assets": total_assets, "book_liabilities": total_liabs, "book_nav": book_nav,
            "fair_value_adjustments": fair_value_adjustments, "net_adjustments": adj_total,
            "contingent_liabilities": contingent_liabilities, "adjusted_nav": nav}


ASSESSMENT_QUESTIONS = {
    "interest_is_controlling": "Is the subject interest a controlling interest?",
    "starting_value_reflects_control": "Does the starting value already reflect control (e.g. control cash flows)?",
    "securities_marketable": "Are the securities readily marketable (listed / liquid)?",
    "transfer_restrictions": "Are there transfer restrictions (AoA, SHA, lock-in)?",
    "exit_rights": "Are there exit rights (put options, tag-along, IPO path)?",
    "transaction_evidence": "Is there relevant transaction evidence for discounts?",
}


def apply_discounts(value: float, dloc: float, dlom: float, method: str = "sequential") -> dict:
    """Sequential: V x (1-DLOC) x (1-DLOM). Additive: V x (1 - DLOC - DLOM)."""
    for name, r in (("DLOC", dloc), ("DLOM", dlom)):
        if not 0 <= r < 1:
            raise ValueError(f"{name} must be between 0% and 100%")
    if method == "sequential":
        after_dloc = value * (1 - dloc)
        final = after_dloc * (1 - dlom)
        steps = [("Starting value", value), ("Less: DLOC", -(value - after_dloc)),
                 ("Value after DLOC", after_dloc), ("Less: DLOM", -(after_dloc - final)), ("Adjusted value", final)]
    elif method == "additive":
        if dloc + dlom >= 1:
            raise ValueError("Combined additive discount must be below 100%")
        final = value * (1 - dloc - dlom)
        steps = [("Starting value", value), ("Less: DLOC", -value * dloc), ("Less: DLOM", -value * dlom),
                 ("Adjusted value", final)]
    else:
        raise ValueError("method must be sequential or additive")
    effective = 1 - final / value if value else 0.0
    return {"method": method, "dloc": dloc, "dlom": dlom, "starting_value": value, "final_value": final,
            "effective_discount": effective, "steps": steps}


def assessment_flags(answers: dict, dloc: float, dlom: float) -> list[str]:
    flags = []
    if dloc > 0 and answers.get("interest_is_controlling"):
        flags.append("DLOC applied to a controlling interest – confirm rationale")
    if dloc > 0 and not answers.get("starting_value_reflects_control"):
        flags.append("DLOC applied but starting value is not on a control basis – risk of double discount")
    if dlom > 0 and answers.get("securities_marketable"):
        flags.append("DLOM applied to marketable securities – confirm rationale")
    if (dloc > 0 or dlom > 0) and not answers.get("rationale"):
        flags.append("Discount applied without documented rationale")
    return flags


def reconcile(methods: list[dict]) -> dict:
    """methods: [{method, equity_value, weight}] with weights in decimals; only valued methods count."""
    valued = [m for m in methods if m.get("equity_value") is not None]
    total_w = sum(float(m.get("weight", 0)) for m in valued)
    values = [m["equity_value"] for m in valued]
    out = {"methods": valued, "weights_total": total_w,
           "range_low": min(values) if values else None, "range_high": max(values) if values else None}
    if valued and abs(total_w - 1) < 1e-9:
        out["weighted_value"] = sum(m["equity_value"] * float(m.get("weight", 0)) for m in valued)
        out["status"] = "ok"
    else:
        out["weighted_value"] = None
        out["status"] = "weights_do_not_total_100"
    return out
