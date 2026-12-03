"""Build a renderer-neutral report content model (list of blocks) from an approved model snapshot.

The snapshot is the JSON form of services.valuation.build_model(); the same content feeds the DOCX
and PDF renderers, which guarantees identical numbers across outputs.
"""
from __future__ import annotations

from pathlib import Path

from config import settings
from financial_engine.taxonomy import label_of
from report_engine import charts
from report_engine.fmt import dt, mult, num, pct, text

TEMPLATES = {
    "full": "Full equity valuation report (reference-style structure)",
    "capm_annexure": "CAPM / WACC annexure only",
}
SECTIONS = [
    ("appointment", "Appointment, scope and intended users"),
    ("executive_summary", "Executive summary"),
    ("company_background", "Company background and share capital"),
    ("industry_overview", "Business and industry overview"),
    ("historical", "Historical financial information"),
    ("projections", "Projected financial information"),
    ("approaches", "Valuation approaches and methodology"),
    ("basis", "Basis, premise and assumptions"),
    ("dcf", "DCF workings"),
    ("capm", "CAPM and WACC"),
    ("market_asset", "Market and asset approaches"),
    ("discounts", "DLOC / DLOM"),
    ("sensitivity", "Sensitivity analysis"),
    ("conclusion", "Valuation conclusion"),
    ("limitations", "Limitations, disclaimers and independence"),
    ("annexures", "Annexures"),
]
NARRATIVE_SECTIONS = {
    "company_background": "Company background",
    "industry_overview": "Business and industry overview",
    "information_relied": "Information relied upon",
    "limitations": "Limitations and disclaimers",
    "independence": "Independence and caveats",
}
DEFAULT_NARRATIVES = {
    "limitations": (
        "This report has been prepared from information provided by management and from the sources listed in "
        "the annexures. The valuer has not audited or independently verified that information except as stated. "
        "Valuation is a matter of professional judgement; different valuers may reasonably reach different "
        "conclusions. The value is specific to the stated purpose, valuation date and basis of value and must not "
        "be used for any other purpose. Projections reflect management's expectations at the valuation date; actual "
        "results will differ and the differences may be material. The valuer accepts no responsibility to any party "
        "other than the intended users named in this report."),
}


def _independence_text(a: dict) -> str:
    valuer = a.get("valuer_details") or "The valuer"
    return (f"Declaration of the valuer: {valuer} declares that the valuer is independent of the subject company, "
            "its shareholders and the intended users; has no present or prospective interest in the subject company "
            "or the subject interest; has no conflict of interest in carrying out this engagement; and that the fee "
            "for this engagement is not contingent on the value concluded in this report.")


def _weights_text(rec: dict) -> str:
    used = [f"{m['method']} {pct(m['weight'], 0)}" for m in rec.get("matrix", []) if m["weight"]]
    return ("Weights applied: " + ", ".join(used) + ". Other methods are presented for corroboration only."
            if used else "No method weights have been set.")


def _peer_text(mlt: dict) -> str:
    peers = mlt.get("peers")
    if hasattr(peers, "to_dict"):
        rows = peers.to_dict("records")
    elif isinstance(peers, dict):
        rows = list(peers.values())
    else:
        rows = list(peers or [])
    if not rows:
        return "Peer set as listed in the working papers."
    inc = [r for r in rows if bool(r.get("included", True))]
    exc = [r.get("name") + (f" ({r['inclusion_rationale']})" if r.get("inclusion_rationale") else "")
           for r in rows if r not in inc]
    return (f"{len(inc)} of {len(rows)} comparable companies included in the multiple statistics"
            + (f"; excluded: {', '.join(exc)}." if exc else "."))

PL_ROWS = ["revenue", "other_income", "cost_of_materials", "employee_expenses", "other_expenses", "depreciation",
           "finance_costs", "exceptional_items", "pbt", "tax_expense", "pat"]
BS_ROWS = ["share_capital", "other_equity", "long_term_borrowings", "short_term_borrowings", "trade_payables",
           "other_current_liabilities", "provisions", "total_equity_liabilities", "ppe", "cwip", "intangible_assets",
           "non_current_investments", "inventories", "trade_receivables", "cash_equivalents", "other_current_assets",
           "total_assets"]
RATIO_ROWS = [("revenue_growth", "pct"), ("ebitda_margin", "pct"), ("pat_margin", "pct"), ("receivable_days", "d"),
              ("inventory_days", "d"), ("payable_days", "d"), ("debt_equity", "x"), ("roce", "pct"),
              ("cash_conversion", "pct")]


def _fmt_ratio(v, kind):
    if kind == "pct":
        return pct(v)
    if kind == "x":
        return mult(v)
    return num(v, 0)


def build_report(snap: dict, narratives: dict[str, str], template: str = "full", status: str = "DRAFT",
                 report_id: str = "", sections: list[str] | None = None, chart_dir: Path | None = None) -> list[dict]:
    a, c = snap["assignment"], snap["company"]
    unit = f"{snap['currency']} {snap['unit']}"
    sections = sections or [s for s, _ in SECTIONS]
    narr = {**DEFAULT_NARRATIVES, "independence": _independence_text(a),
            **{k: v for k, v in narratives.items() if v}}
    B: list[dict] = []

    def h(level, t):
        B.append({"type": "heading", "level": level, "text": t})

    def p(t, style=None):
        B.append({"type": "para", "text": t, "style": style})

    def table(title, columns, rows, numeric_from=1):
        B.append({"type": "table", "title": title, "columns": columns, "rows": rows, "numeric_from": numeric_from})

    # ------------------------------------------------------------------ cover
    B.append({"type": "title", "text": "Report on Valuation of Equity Shares" if template == "full"
              else "CAPM and WACC Annexure"})
    B.append({"type": "subtitle", "text": c["name"]})
    rows = [["Report ID", report_id or "[assigned on generation]"], ["Report status", status],
            ["Subject company", c["name"]], ["Registration no. (CIN)", text(c.get("registration_no"))],
            ["Subject interest", text(a.get("subject_interest"))], ["Purpose", text(a.get("purpose"))],
            ["Basis of value", text(a.get("basis_of_value"))], ["Premise of value", text(a.get("premise_of_value"))],
            ["Valuation date", dt(a.get("valuation_date"))], ["Report date", dt(a.get("report_date"))],
            ["Valuer", text(a.get("valuer_details"))], ["Amounts", f"{unit} unless stated otherwise"]]
    table("Report particulars", ["Particular", "Detail"], rows, numeric_from=99)
    if a.get("is_synthetic") or c.get("is_synthetic"):
        p("SYNTHETIC DEMONSTRATION – fictitious company and data. Not a valuation of any real entity.", "warning")
    p(settings.DISCLAIMER, "note")
    B.append({"type": "pagebreak"})
    B.append({"type": "toc"})
    B.append({"type": "pagebreak"})

    concl = snap.get("conclusion") or {}
    capm = snap.get("capm") or {}
    wacc = snap.get("wacc") or {}
    fcff = snap.get("dcf_fcff") or {}
    params = snap.get("parameters") or {}

    if template == "capm_annexure":
        sections = ["capm"]

    for key in sections:
        title = dict(SECTIONS)[key]
        if key == "appointment":
            h(1, title)
            table("Engagement", ["Item", "Detail"], [
                ["Purpose of valuation", text(a.get("purpose"))], ["Scope", text(a.get("scope"))],
                ["Intended users", text(a.get("intended_users"))], ["Framework / standards", text(a.get("framework"))],
            ], numeric_from=99)
        elif key == "executive_summary":
            h(1, title)
            if concl:
                p(f"Based on the approaches, assumptions and limitations described in this report, the value of "
                  f"{text(a.get('subject_interest'))} of {c['name']} as at {dt(a.get('valuation_date'))} is "
                  f"{snap['currency']} {num(concl['equity_value'])} {snap['unit']}"
                  + (f", equivalent to {snap['currency']} {num(concl['per_share_value'])} per equity share "
                     f"(on {num(concl['shares'], 0)} shares)." if concl.get("per_share_value") else "."))
                if not concl.get("approved"):
                    p("[REVIEW REQUIRED] The valuation conclusion has not yet been approved by the reviewer.", "warning")
            else:
                p("[REVIEW REQUIRED] Valuation conclusion not available – required inputs are incomplete.", "warning")
            if narr.get("executive_commentary"):
                p(narr["executive_commentary"])
            rows = [["Cost of equity (Ke)", pct(capm.get("ke"))], ["WACC", pct(wacc.get("wacc"))],
                    ["Terminal growth", pct(fcff.get("terminal_growth"))],
                    ["Forecast scenario", (snap.get("forecast") or {}).get("scenario", "–")]]
            for m in (snap.get("reconciliation") or {}).get("matrix", []):
                if m["weight"]:
                    rows.append([f"Method weight – {m['method']}", pct(m["weight"], 0)])
            table("Key assumptions", ["Assumption", "Value"], rows)
        elif key in ("company_background", "industry_overview"):
            h(1, title)
            p(narr.get(key) or "[REVIEW REQUIRED]")
            if key == "company_background":
                table("Share capital", ["Item", "Value"], [
                    ["Equity shares outstanding", num(c.get("shares_outstanding"), 0)],
                    ["Diluted shares used", num((snap.get("dcf_config") or {}).get("shares"), 0)],
                    ["Face value per share", num(c.get("face_value"))]])
        elif key == "historical" and snap.get("historical"):
            hist = snap["historical"]
            per = hist["periods"]
            h(1, title)
            p(f"Approved historical financial statements ({unit}). Source references for every value are listed "
              "in the provenance annexure.")
            tbl = hist["table"]
            table("Statement of profit and loss", ["Particulars"] + per,
                  [[label_of(k)] + [num(tbl.get(k, {}).get(x)) for x in per] for k in PL_ROWS if k in tbl])
            table("Balance sheet", ["Particulars"] + per,
                  [[label_of(k)] + [num(tbl.get(k, {}).get(x)) for x in per] for k in BS_ROWS if k in tbl])
            rt = hist["ratios"]
            table("Key ratios", ["Ratio"] + per, [[k.replace("_", " ").capitalize()] +
                                                  [_fmt_ratio(rt.get(k, {}).get(x), kind) for x in per]
                                                  for k, kind in RATIO_ROWS])
            norm = hist["normalisation"]
            table("Normalised EBITDA", ["Particulars"] + per,
                  [[r.replace("_", " ").capitalize()] + [num(norm[r].get(x)) for x in per] for r in norm])
            for ad in hist.get("adjustments", []):
                p(f"Normalisation {ad['period']}: {num(ad['amount'])} – {ad['reason']} (evidence: {ad['evidence']})",
                  "note")
            if chart_dir:
                img = charts.revenue_ebitda_chart(snap, chart_dir)
                if img:
                    B.append({"type": "image", "path": str(img), "caption": "Revenue and EBITDA – historical and forecast"})
        elif key == "projections" and snap.get("forecast"):
            f = snap["forecast"]
            h(1, title)
            p(f"Forecast scenario: {f['scenario']}. Forecasts are management-provided drivers reviewed and approved "
              "in the application; they are not guaranteed outcomes.")
            lines = ["revenue", "ebitda", "depreciation", "ebit", "tax_on_ebit", "capex", "change_in_nwc", "fcff",
                     "interest", "net_borrowing", "fcfe"]
            table("Forecast free cash flows", ["Particulars"] + f["periods"],
                  [[ln.replace("_", " ").upper() if len(ln) <= 5 else ln.replace("_", " ").capitalize()]
                   + [num(f["table"][ln].get(x)) for x in f["periods"]] for ln in lines])
            drv = f["drivers"]
            years = sorted(next(iter(drv.values())).keys(), key=lambda x: int(x))
            table("Forecast drivers", ["Driver"] + f["periods"],
                  [[k.replace("_", " ")] + [(num(drv[k].get(y)) if k == "net_borrowing" else pct(drv[k].get(y)))
                                             for y in years] for k in drv])
        elif key == "approaches":
            h(1, title)
            rec = snap.get("reconciliation") or {}
            rows = []
            for m in rec.get("matrix", []):
                status_ = "Selected" if m["weight"] else ("Considered – not weighted" if m["equity_value"] is not None
                                                         else "Not applied")
                rows.append([m["method"], status_, num(m["equity_value"]), pct(m["weight"], 0)])
            table("Approaches considered", ["Method", "Treatment", f"Equity value ({unit})", "Weight"], rows, 2)
            p("Rationale: " + (rec.get("rationale") or _weights_text(rec)))
        elif key == "basis":
            h(1, title)
            p(f"Basis of value: {text(a.get('basis_of_value'))}. Premise: {text(a.get('premise_of_value'))}.")
            p("Information relied upon: " + (narr.get("information_relied") or "[REVIEW REQUIRED]"))
        elif key == "dcf" and fcff:
            h(1, title)
            p(f"Free cash flow to firm discounted at WACC {pct(fcff['discount_rate'])} using the "
              f"{fcff['convention'].replace('_', '-')} convention; terminal value by "
              f"{'Gordon growth at ' + pct(fcff['terminal_growth']) if fcff['terminal_method'] == 'gordon' else 'exit multiple'}.")
            sched = fcff["schedule"]
            table("FCFF discounting", ["Period", "FCFF", "Discount period", "Discount factor", "Present value"],
                  [[r["index"], num(r["cash_flow"]), num(r["period"], 2), num(r["discount_factor"], 4),
                    num(r["present_value"])] for r in sched])
            table("Enterprise value to equity value", ["Particulars", f"{unit}"],
                  [["Sum of PV of FCFF", num(fcff["sum_pv_cash_flows"])],
                   ["Terminal value", num(fcff["terminal_value"])],
                   ["PV of terminal value", num(fcff["pv_terminal_value"])]]
                  + [[k, num(v)] for k, v in fcff["bridge"]] + [["Equity value", num(fcff["equity_value"])],
                                                                 ["Value per share (" + snap["currency"] + ")",
                                                                  num(fcff["per_share_value"])]])
            p(f"Terminal value represents {pct(fcff['tv_share'], 1)} of enterprise value.", "note")
            fcfe = snap.get("dcf_fcfe")
            if fcfe:
                p(f"Cross-check – FCFE discounted at cost of equity {pct(fcfe['discount_rate'])}: equity value "
                  f"{num(fcfe['equity_value'])} {snap['unit']}.")
        elif key == "capm" and capm:
            _capm_section(B, snap, h, p, table, unit)
        elif key == "market_asset":
            h(1, title)
            mlt = snap.get("multiples")
            if mlt:
                st = mlt["statistics"]
                table("Peer multiple statistics", ["Multiple", "Count", "Mean", "Median", "Min", "Max"],
                      [[k, num(v["count"], 0), mult(v["mean"]), mult(v["median"]), mult(v["min"]), mult(v["max"])]
                       for k, v in st.items()])
                rows = []
                for k, ap in mlt["applied"].items():
                    if "error" in ap:
                        rows.append([ap["multiple"], "–", "–", ap["error"]])
                    else:
                        rows.append([ap["multiple"], f"{mult(ap['selected_multiple'])} ({ap.get('basis')})",
                                     num(ap["subject_metric"]), num(ap["equity_value"])])
                table("Application to subject", ["Multiple", "Selected", "Subject metric", "Equity value"], rows)
                p("Peer selection rationale: " + (mlt.get("rationale") or _peer_text(mlt)))
            nav = snap.get("nav")
            if nav:
                table(f"Adjusted net asset value (as at {nav['as_at']})", ["Particulars", unit], [
                    ["Book value of assets", num(nav["book_assets"])],
                    ["Book value of liabilities", num(-nav["book_liabilities"])],
                    ["Book NAV", num(nav["book_nav"])], ["Fair value adjustments (net of tax)", num(nav["net_adjustments"])],
                    ["Contingent liabilities", num(-nav["contingent_liabilities"])],
                    ["Adjusted NAV", num(nav["adjusted_nav"])]])
        elif key == "discounts":
            h(1, title)
            d = snap.get("discounts")
            if d:
                from valuation_engine.adjustments import ASSESSMENT_QUESTIONS
                table("Assessment", ["Question", "Response"],
                      [[q, "Yes" if d["answers"].get(k) else "No"] for k, q in ASSESSMENT_QUESTIONS.items()], 99)
                table(f"Adjustment ({d['method']} method)", ["Step", unit], [[s, num(v)] for s, v in d["steps"]])
                p(f"DLOC {pct(d['dloc'])}; DLOM {pct(d['dlom'])}; effective discount {pct(d['effective_discount'])}.")
                if d.get("rationale"):
                    p("Rationale: " + d["rationale"])
            else:
                p("[REVIEW REQUIRED] Discount assessment not completed.", "warning")
        elif key == "sensitivity" and snap.get("sensitivity"):
            h(1, title)
            s = snap["sensitivity"]
            p(f"Measure: {s['measure']} ({snap['currency']}).")
            for grid_key, fmt_r, fmt_c in (("wacc_vs_growth", pct, pct), ("beta_vs_erp", lambda v: num(v, 2), pct),
                                           ("growth_vs_margin", pct, pct)):
                g = s[grid_key]
                table(f"{g['row_label']} (rows) vs {g['col_label']} (columns)",
                      [g["row_label"]] + [fmt_c(x) for x in g["cols"]],
                      [[fmt_r(r)] + [num(v) for v in row] for r, row in zip(g["rows"], g["values"])])
        elif key == "conclusion":
            h(1, title)
            rec = snap.get("reconciliation") or {}
            rows = [[m["method"], num(m["equity_value"]), pct(m["weight"], 0)] for m in rec.get("matrix", [])
                    if m["weight"]]
            rows.append(["Weighted equity value", num(rec.get("weighted_value")), pct(rec.get("weights_total"), 0)])
            table("Reconciliation of values", ["Method", f"Equity value ({unit})", "Weight"], rows)
            if concl:
                table("Concluded value", ["Particulars", "Value"], [
                    ["Equity value after DLOC/DLOM (" + unit + ")", num(concl["equity_value"])],
                    ["Number of shares", num(concl["shares"], 0)],
                    ["Value per share (" + snap["currency"] + ")", num(concl["per_share_value"])],
                    ["Range across methods (" + unit + ")", f"{num(concl['range_low'])} – {num(concl['range_high'])}"]])
            if chart_dir:
                img = charts.football_field(snap, chart_dir)
                if img:
                    B.append({"type": "image", "path": str(img), "caption": "Equity value by method"})
        elif key == "limitations":
            h(1, title)
            p(narr.get("limitations"))
            p(narr.get("independence"))
            p(settings.DISCLAIMER, "note")
        elif key == "annexures":
            h(1, title)
            h(2, "Annexure A – Parameter provenance register")
            table("Adopted parameters", ["Parameter", "Value", "Status", "Source", "Observation date", "Method"],
                  [[k.replace("_", " "), pct(v["value"]) if k != "beta" else num(v["value"], 4), v["status"],
                    text(v.get("source")), str(v.get("observation_date") or "–"), text(v.get("method"))]
                   for k, v in params.items()], 99)
            h(2, "Annexure B – Open exceptions at generation")
            ex = snap.get("exceptions", [])
            table("Exceptions", ["Severity", "Area", "Message"], [[e["severity"], e["area"], e["message"]]
                                                                  for e in ex] or [["–", "–", "None"]], 99)
    return B


def _capm_section(B, snap, h, p, table, unit):
    capm, wacc, params = snap["capm"], snap.get("wacc") or {}, snap.get("parameters") or {}
    h(1, "CAPM and WACC")
    p("Cost of equity is estimated using the Capital Asset Pricing Model: Ke = Rf + Beta × ERP"
      + (" + approved additional premiums." if capm.get("premiums_included") else "."))
    rows = []
    for k, label in (("risk_free_rate", "Risk-free rate (Rf)"), ("beta", "Beta"), ("erp", "Equity risk premium")):
        v = params.get(k, {})
        rows.append([label, num(v.get("value"), 4) if k == "beta" else pct(v.get("value")), text(v.get("source")),
                     str(v.get("observation_date") or "–"), v.get("status", "–")])
    for prem in capm.get("premiums_included", []):
        rows.append([prem["name"].replace("_", " ").capitalize(), pct(prem["value"]), "see annexure", "–", "approved"])
    table("CAPM inputs", ["Input", "Value", "Source", "Observation date", "Status"], rows, 99)
    table("Cost of equity", ["Component", "Value"], [
        ["Risk-free rate", pct(capm["rf"])], ["Beta", num(capm["beta"], 4)], ["ERP", pct(capm["erp"])],
        ["Beta × ERP", pct(capm["beta"] * capm["erp"])]] +
        [[f"Add: {x['name'].replace('_', ' ')}", pct(x["value"])] for x in capm.get("premiums_included", [])] +
        [["Cost of equity (Ke)", pct(capm["ke"])]])
    bd = params.get("beta", {}).get("details", {})
    if bd.get("peer_table"):
        h(2, "Bottom-up beta")
        p(f"Peer betas unlevered using the Hamada relationship and relevered at subject D/E "
          f"{num(bd.get('subject_de'), 4)} and tax rate {pct(bd.get('subject_tax'))}; statistic: {bd.get('statistic')}.")
        table("Peer beta schedule", ["Peer", "Levered beta", "D/E", "Tax", "Unlevered beta", "Included"],
              [[r["name"], num(r["levered_beta"], 3), num(r["debt_to_equity"], 3), pct(r["tax_rate"]),
                num(r["unlevered_beta"], 3), "Yes" if r["included"] and not r.get("exclusion_reason") else
                f"No – {r.get('exclusion_reason')}"] for r in bd["peer_table"]], 99)
    elif bd.get("industry"):
        h(2, "Industry beta")
        p(f"Industry average unlevered beta for '{bd['industry']}' of {num(bd.get('unlevered_beta'), 4)} "
          f"({text(bd.get('dataset'))}) relevered at subject D/E {num(bd.get('subject_de'), 4)} and tax rate "
          f"{pct(bd.get('subject_tax'))} to {num(bd.get('relevered_beta'), 4)} (Hamada).")
    elif bd.get("raw_beta") is not None:
        h(2, "Regression beta")
        table("Regression statistics", ["Statistic", "Value"], [
            ["Raw beta", num(bd["raw_beta"], 4)], ["Adjusted beta", num(bd.get("adjusted_beta"), 4)],
            ["R-squared", num(bd.get("r_squared"), 4)], ["Standard error", num(bd.get("std_error"), 4)],
            ["Observations", num(bd.get("observations"), 0)], ["Period", f"{bd.get('start')} to {bd.get('end')}"],
            ["Frequency", str(bd.get("frequency"))]])
    erp_d = params.get("erp", {}).get("details", {})
    p(f"ERP approach: {text(params.get('erp', {}).get('method'))}. Country risk included in ERP: "
      f"{'Yes' if capm.get('erp_includes_country_risk') else 'No'}.")
    if erp_d.get("market"):
        p(f"ERP market: {erp_d.get('market')}; currency: {erp_d.get('currency', '–')}.", "note")
    flags = capm.get("flags", [])
    p("Double-counting review: " + ("; ".join(flags) if flags else "no duplication of country, size or "
                                    "company-specific risk identified."))
    if wacc:
        table("Weighted average cost of capital", ["Component", "Value"], [
            ["Cost of equity", pct(wacc["ke"])], ["Pre-tax cost of debt", pct(wacc["pre_tax_kd"])],
            ["Tax rate", pct(wacc["tax_rate"])], ["Post-tax cost of debt", pct(wacc["after_tax_kd"])],
            ["Equity weight", pct(wacc["equity_weight"])], ["Debt weight", pct(wacc["debt_weight"])],
            ["Total weights", pct(wacc["weights_total"])], ["WACC", pct(wacc["wacc"])]])
        p(f"Weights basis: {wacc['basis']}. " + text((snap.get("capital_structure") or {}).get("rationale")))
