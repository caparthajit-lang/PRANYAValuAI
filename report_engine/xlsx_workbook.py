"""XLSX working papers with live Excel formulas for CAPM, WACC, beta, DCF and discounts.

Inputs are blue, formulas black, and every formula sheet carries an "Engine value" column so a
reviewer can compare Excel results with the Python calculation engine.
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from financial_engine.taxonomy import label_of

INPUT = Font(color="1F4FBF")
BOLD = Font(bold=True)
HEAD = PatternFill("solid", fgColor="DCE6F1")
PCT, NUM, BETA = "0.00%", "#,##0.00", "0.0000"


def _hdr(ws, row, values):
    for j, v in enumerate(values, start=1):
        c = ws.cell(row=row, column=j, value=v)
        c.font, c.fill = BOLD, HEAD


def _title(ws, text, note=""):
    ws["A1"] = text
    ws["A1"].font = Font(bold=True, size=13, color="1F4E79")
    if note:
        ws["A2"] = note
        ws["A2"].font = Font(italic=True, size=9)
    ws.column_dimensions["A"].width = 44
    for col in "BCDEFGHIJK":
        ws.column_dimensions[col].width = 16


def _inp(ws, ref, value, fmt=None):
    ws[ref] = value
    ws[ref].font = INPUT
    if fmt:
        ws[ref].number_format = fmt


def _f(ws, ref, formula, fmt=None, bold=False):
    ws[ref] = formula
    if fmt:
        ws[ref].number_format = fmt
    if bold:
        ws[ref].font = BOLD


def build_workbook(snap: dict, path: Path, provenance: list[dict] | None = None) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    unit = f"{snap['currency']} {snap['unit']}"
    a, c = snap["assignment"], snap["company"]

    # ---------------------------------------------------------------- Legend
    lg = wb.create_sheet("Legend")
    _title(lg, "Legend and notes")
    rows = [("Blue font", "Input value (from approved data / adopted parameter)"),
            ("Black font", "Excel formula"), ("Engine value", "Value computed by the PRANYAValuAI Python engine "
                                                            "for cross-check"),
            ("Units", f"Amounts in {unit} unless stated; rates as decimals formatted as %"),
            ("Status", "Working papers generated from the model snapshot; see Provenance sheet for sources")]
    for i, (k, v) in enumerate(rows, start=4):
        lg.cell(row=i, column=1, value=k).font = INPUT if k == "Blue font" else BOLD
        lg.cell(row=i, column=2, value=v)
    if a.get("is_synthetic") or c.get("is_synthetic"):
        lg["A10"] = "SYNTHETIC DEMONSTRATION DATA – NOT A REAL VALUATION"
        lg["A10"].font = Font(bold=True, color="B03A2E")

    # ---------------------------------------------------------------- Source financials & analysis
    hist = snap.get("historical")
    if hist:
        sf = wb.create_sheet("Source financials")
        _title(sf, "Approved historical financials", f"{unit}")
        per = hist["periods"]
        _hdr(sf, 4, ["Line item"] + per)
        for i, (k, vals) in enumerate(hist["table"].items(), start=5):
            sf.cell(row=i, column=1, value=label_of(k))
            for j, p in enumerate(per, start=2):
                cell = sf.cell(row=i, column=j, value=vals.get(p))
                cell.font, cell.number_format = INPUT, NUM
        if provenance:
            r0 = 6 + len(hist["table"])
            _hdr(sf, r0, ["Line item", "Period", "Value", "Origin", "Source reference", "Approved by"])
            for i, pr in enumerate(provenance, start=r0 + 1):
                for j, k in enumerate(["line_item", "period", "value", "origin", "source_ref", "approved_by"], 1):
                    sf.cell(row=i, column=j, value=str(pr.get(k)) if k in ("source_ref",) else pr.get(k))
        ha = wb.create_sheet("Historical analysis")
        _title(ha, "Ratio analysis (engine values)")
        _hdr(ha, 4, ["Ratio"] + per)
        for i, (k, vals) in enumerate(hist["ratios"].items(), start=5):
            ha.cell(row=i, column=1, value=k)
            for j, p in enumerate(per, start=2):
                ha.cell(row=i, column=j, value=vals.get(p)).number_format = "0.0000"

    # ---------------------------------------------------------------- Forecast
    fc = snap.get("forecast")
    if fc:
        fs = wb.create_sheet("Forecast")
        _title(fs, f"Forecast – {fc['scenario']} scenario", unit)
        _hdr(fs, 4, ["Line"] + fc["periods"])
        for i, (k, vals) in enumerate(fc["table"].items(), start=5):
            fs.cell(row=i, column=1, value=k)
            for j, p in enumerate(fc["periods"], start=2):
                fs.cell(row=i, column=j, value=vals.get(p)).number_format = NUM
        r0 = 6 + len(fc["table"])
        _hdr(fs, r0, ["Driver"] + fc["periods"])
        for i, (k, vals) in enumerate(fc["drivers"].items(), start=r0 + 1):
            fs.cell(row=i, column=1, value=k)
            for j, y in enumerate(sorted(vals, key=int), start=2):
                cell = fs.cell(row=i, column=j, value=vals[y])
                cell.font = INPUT

    params = snap.get("parameters") or {}
    # ---------------------------------------------------------------- Peers & bottom-up beta (formulas)
    mlt = snap.get("multiples")
    if mlt:
        ps = wb.create_sheet("Peer set")
        _title(ps, "Peer set and multiples", "EV = market cap + debt - cash")
        cols = ["name", "market_cap", "debt", "cash", "revenue", "ebitda", "pat", "levered_beta", "tax_rate", "included"]
        _hdr(ps, 4, cols + ["EV", "EV/EBITDA", "EV/Revenue", "P/E"])
        for i, row in enumerate(mlt["peers"].values(), start=5):
            for j, k in enumerate(cols, start=1):
                cell = ps.cell(row=i, column=j, value=row.get(k))
                cell.font = INPUT
            _f(ps, f"K{i}", f"=B{i}+C{i}-D{i}", NUM)
            _f(ps, f"L{i}", f'=IF(F{i}>0,K{i}/F{i},"n.m.")', "0.00")
            _f(ps, f"M{i}", f'=IF(E{i}>0,K{i}/E{i},"n.m.")', "0.00")
            _f(ps, f"N{i}", f'=IF(G{i}>0,B{i}/G{i},"n.m.")', "0.00")
    bd = params.get("beta", {}).get("details", {})
    if bd.get("peer_table"):
        bs = wb.create_sheet("Bottom-up beta")
        _title(bs, "Bottom-up beta (Hamada)", "Bu = BL / (1 + (1 - t) x D/E);  BL = Bu x (1 + (1 - t) x D/E)")
        _hdr(bs, 4, ["Peer", "Levered beta", "Debt", "Market cap", "Tax rate", "Included (1/0)", "D/E",
                     "Unlevered beta", "Engine value"])
        start = 5
        for i, r in enumerate(bd["peer_table"], start=start):
            bs.cell(row=i, column=1, value=r["name"])
            for col, k in (("B", "levered_beta"), ("C", "debt"), ("D", "market_cap"), ("E", "tax_rate")):
                _inp(bs, f"{col}{i}", r[k])
            _inp(bs, f"F{i}", 1 if r["included"] and not r.get("exclusion_reason") else 0)
            _f(bs, f"G{i}", f"=C{i}/D{i}", "0.0000")
            _f(bs, f"H{i}", f"=B{i}/(1+(1-E{i})*G{i})", BETA)
            bs.cell(row=i, column=9, value=r["unlevered_beta"]).number_format = BETA
        end = start + len(bd["peer_table"]) - 1
        r = end + 2
        bs[f"A{r}"] = f"Selected statistic ({bd.get('statistic')}) of included peers"
        fn = "MEDIAN" if bd.get("statistic") == "median" else "AVERAGE"
        _f(bs, f"B{r}", f'={fn}(IF(F{start}:F{end}=1,H{start}:H{end}))', BETA, True)
        bs[f"I{r}"] = bd.get("selected_unlevered_beta")
        bs[f"A{r + 1}"], bs[f"A{r + 2}"] = "Subject D/E", "Subject tax rate"
        _inp(bs, f"B{r + 1}", bd.get("subject_de"), "0.0000")
        _inp(bs, f"B{r + 2}", bd.get("subject_tax"), PCT)
        bs[f"A{r + 3}"] = "Relevered beta"
        _f(bs, f"B{r + 3}", f"=B{r}*(1+(1-B{r + 2})*B{r + 1})", BETA, True)
        bs[f"I{r + 3}"] = bd.get("relevered_beta")
        bs[f"A{r + 5}"] = ("Note: the median/average cell is an array formula; in older Excel versions confirm with "
                           "Ctrl+Shift+Enter.")
    elif bd.get("raw_beta") is not None:
        br = wb.create_sheet("Beta regression")
        _title(br, "Regression beta (engine output)")
        for i, k in enumerate(["raw_beta", "adjusted_beta", "alpha", "r_squared", "std_error", "t_stat",
                               "observations", "start", "end", "frequency"], start=4):
            br.cell(row=i, column=1, value=k)
            br.cell(row=i, column=2, value=bd.get(k))

    # ---------------------------------------------------------------- ERP / CAPM / Kd / WACC
    capm = snap.get("capm")
    ep = wb.create_sheet("ERP")
    _title(ep, "Equity risk premium")
    e = params.get("erp", {})
    for i, (k, v) in enumerate([("Adopted ERP", e.get("value")), ("Method", e.get("method")),
                                ("Source", e.get("source")), ("Observation date", str(e.get("observation_date"))),
                                ("Includes country risk", str((e.get("details") or {}).get("includes_country_risk"))),
                                ("Details", str(e.get("details")))], start=4):
        ep.cell(row=i, column=1, value=k)
        ep.cell(row=i, column=2, value=v)
    ep["B4"].number_format = PCT

    if capm:
        cs = wb.create_sheet("CAPM")
        _title(cs, "Cost of equity – CAPM", "Ke = Rf + Beta x ERP + approved premiums")
        _hdr(cs, 4, ["Component", "Value", "Engine value"])
        cs["A5"], cs["A6"], cs["A7"] = "Risk-free rate", "Beta", "Equity risk premium"
        _inp(cs, "B5", capm["rf"], PCT)
        _inp(cs, "B6", capm["beta"], BETA)
        _inp(cs, "B7", capm["erp"], PCT)
        prem = sum(x["value"] for x in capm.get("premiums_included", []))
        cs["A8"] = "Approved additional premiums"
        _inp(cs, "B8", prem, PCT)
        cs["A9"] = "Cost of equity (Ke)"
        _f(cs, "B9", "=B5+B6*B7+B8", PCT, True)
        cs["C9"] = capm["ke"]
        cs["C9"].number_format = PCT
        for i, f in enumerate(capm.get("flags", []), start=11):
            cs.cell(row=i, column=1, value=f"Flag: {f}")
    wacc = snap.get("wacc")
    if wacc:
        kd = wb.create_sheet("Cost of debt")
        _title(kd, "Cost of debt")
        kd["A4"], kd["A5"], kd["A6"] = "Pre-tax cost of debt", "Tax rate", "Post-tax cost of debt"
        _inp(kd, "B4", wacc["pre_tax_kd"], PCT)
        _inp(kd, "B5", wacc["tax_rate"], PCT)
        _f(kd, "B6", "=B4*(1-B5)", PCT, True)
        kd["C6"] = wacc["after_tax_kd"]
        kd["C6"].number_format = PCT
        kd["A8"] = "Source: " + str(params.get("pre_tax_cost_of_debt", {}).get("source"))
        wc = wb.create_sheet("WACC")
        _title(wc, "Weighted average cost of capital", f"Weights basis: {wacc['basis']}")
        _hdr(wc, 4, ["Component", "Value", "Engine value"])
        wc["A5"], wc["A6"], wc["A7"], wc["A8"] = "Cost of equity", "Post-tax cost of debt", "Equity weight", "Debt weight"
        _f(wc, "B5", "=CAPM!B9", PCT)
        _f(wc, "B6", "='Cost of debt'!B6", PCT)
        _inp(wc, "B7", wacc["equity_weight"], PCT)
        _f(wc, "B8", "=1-B7", PCT)
        wc["A9"] = "Weights total"
        _f(wc, "B9", "=B7+B8", PCT)
        wc["A10"] = "WACC"
        _f(wc, "B10", "=B7*B5+B8*B6", PCT, True)
        wc["C10"] = wacc["wacc"]
        wc["C10"].number_format = PCT

    # ---------------------------------------------------------------- DCF
    fcff = snap.get("dcf_fcff")
    if fcff and wacc:
        d = wb.create_sheet("DCF")
        _title(d, "DCF – FCFF", f"{unit}; discount factor = 1/(1+WACC)^t")
        sched = fcff["schedule"]
        n = len(sched)
        _hdr(d, 4, ["Particulars"] + [r["index"] for r in sched])
        d["A5"], d["A6"], d["A7"], d["A8"], d["A9"] = ("FCFF", "Discount period (t)", "Discount factor",
                                                        "Present value", "Engine PV")
        for j, r in enumerate(sched, start=2):
            col = get_column_letter(j)
            _inp(d, f"{col}5", r["cash_flow"], NUM)
            _inp(d, f"{col}6", r["period"], "0.00")
            _f(d, f"{col}7", f"=1/(1+WACC!$B$10)^{col}6", "0.0000")
            _f(d, f"{col}8", f"={col}5*{col}7", NUM)
            d[f"{col}9"] = r["present_value"]
            d[f"{col}9"].number_format = NUM
        last = get_column_letter(n + 1)
        rows = [("Sum of PV of FCFF", f"=SUM(B8:{last}8)", fcff["sum_pv_cash_flows"])]
        r = 11
        d[f"A{r}"] = "Terminal growth (g)"
        _inp(d, f"B{r}", fcff.get("terminal_growth") or 0, PCT)
        d[f"A{r + 1}"] = "Final-year FCFF (unadjusted)"
        _inp(d, f"B{r + 1}", (snap.get("forecast") or {}).get("table", {}).get("fcff", {}).get(sched[-1]["index"]), NUM)
        d[f"A{r + 2}"] = "TV discount period"
        _inp(d, f"B{r + 2}", sched[-1]["period"] if fcff["convention"] == "year_end" else sched[-1]["period"] + 0.5, "0.00")
        _hdr(d, r + 4, ["Particulars", "Excel", "Engine value"])
        lines = [("Sum of PV of FCFF", f"=SUM(B8:{last}8)", fcff["sum_pv_cash_flows"])]
        if fcff["terminal_method"] == "gordon":
            lines.append(("Terminal value", f"=B{r + 1}*(1+B{r})/(WACC!B10-B{r})", fcff["terminal_value"]))
        else:
            lines.append(("Terminal value (exit multiple)", fcff["terminal_value"], fcff["terminal_value"]))
        lines.append(("PV of terminal value", f"=B{r + 6}/(1+WACC!B10)^B{r + 2}", fcff["pv_terminal_value"]))
        lines.append(("Enterprise value", f"=B{r + 5}+B{r + 7}", fcff["operating_value"]))
        rr = r + 5
        for k, (label, formula, engine) in enumerate(lines):
            d[f"A{rr + k}"] = label
            _f(d, f"B{rr + k}", formula, NUM, label == "Enterprise value")
            d[f"C{rr + k}"] = engine
            d[f"C{rr + k}"].number_format = NUM
        ev_row = rr + len(lines) - 1
        brow = ev_row + 1
        for k, (label, val) in enumerate(fcff["bridge"][1:]):
            d[f"A{brow + k}"] = label
            _inp(d, f"B{brow + k}", val, NUM)
        eq_row = brow + len(fcff["bridge"]) - 1
        d[f"A{eq_row}"] = "Equity value"
        _f(d, f"B{eq_row}", f"=SUM(B{ev_row}:B{eq_row - 1})", NUM, True)
        d[f"C{eq_row}"] = fcff["equity_value"]
        d[f"A{eq_row + 1}"], d[f"A{eq_row + 2}"] = "Unit factor (to currency)", "Shares"
        _inp(d, f"B{eq_row + 1}", snap["unit_factor"])
        _inp(d, f"B{eq_row + 2}", (snap.get("dcf_config") or {}).get("shares"), "#,##0")
        d[f"A{eq_row + 3}"] = f"Value per share ({snap['currency']})"
        _f(d, f"B{eq_row + 3}", f"=B{eq_row}*B{eq_row + 1}/B{eq_row + 2}", NUM, True)
        d[f"C{eq_row + 3}"] = fcff["per_share_value"]
        _ = rows

    # ---------------------------------------------------------------- Multiples
    if mlt:
        mm = wb.create_sheet("Multiples")
        _title(mm, "Market approach")
        _hdr(mm, 4, ["Multiple", "Count", "Mean", "Median", "Min", "Max"])
        for i, (k, v) in enumerate(mlt["statistics"].items(), start=5):
            mm.cell(row=i, column=1, value=k)
            for j, s in enumerate(["count", "mean", "median", "min", "max"], start=2):
                mm.cell(row=i, column=j, value=v.get(s)).number_format = "0.00"
        _hdr(mm, 10, ["Applied multiple", "Selected", "Subject metric", "Equity value"])
        for i, ap in enumerate(mlt["applied"].values(), start=11):
            mm.cell(row=i, column=1, value=ap.get("multiple"))
            if "error" in ap:
                mm.cell(row=i, column=2, value=ap["error"])
                continue
            _inp(mm, f"B{i}", ap["selected_multiple"], "0.00")
            _inp(mm, f"C{i}", ap["subject_metric"], NUM)
            mm.cell(row=i, column=4, value=ap["equity_value"]).number_format = NUM

    # ---------------------------------------------------------------- DLOC/DLOM
    disc = snap.get("discounts")
    if disc:
        dd = wb.create_sheet("DLOC_DLOM")
        _title(dd, f"Discounts – {disc['method']} method")
        dd["A4"], dd["A5"], dd["A6"] = "Starting (weighted) value", "DLOC", "DLOM"
        _inp(dd, "B4", disc["starting_value"], NUM)
        _inp(dd, "B5", disc["dloc"], PCT)
        _inp(dd, "B6", disc["dlom"], PCT)
        dd["A7"] = "Adjusted value"
        formula = "=B4*(1-B5)*(1-B6)" if disc["method"] == "sequential" else "=B4*(1-B5-B6)"
        _f(dd, "B7", formula, NUM, True)
        dd["C7"] = disc["final_value"]
        dd["A9"] = "Rationale: " + str(disc.get("rationale") or "[REVIEW REQUIRED]")

    # ---------------------------------------------------------------- Sensitivity
    sens = snap.get("sensitivity")
    if sens:
        ss = wb.create_sheet("Sensitivity")
        _title(ss, "Sensitivity analysis", sens["measure"])
        r = 4
        for key in ("wacc_vs_growth", "beta_vs_erp", "growth_vs_margin"):
            g = sens[key]
            ss.cell(row=r, column=1, value=f"{g['row_label']} \\ {g['col_label']}").font = BOLD
            for j, cv in enumerate(g["cols"], start=2):
                ss.cell(row=r, column=j, value=cv).fill = HEAD
            for i, (rv, vals) in enumerate(zip(g["rows"], g["values"]), start=r + 1):
                ss.cell(row=i, column=1, value=rv).fill = HEAD
                for j, v in enumerate(vals, start=2):
                    ss.cell(row=i, column=j, value=v).number_format = NUM
            r += len(g["rows"]) + 3

    # ---------------------------------------------------------------- Provenance & summary
    pv = wb.create_sheet("Provenance")
    _title(pv, "Parameter provenance register")
    cols = ["parameter", "value", "status", "method", "source", "source_ref", "observation_date",
            "publication_date", "is_override", "override_reason", "approved_by"]
    _hdr(pv, 4, cols)
    for i, (k, v) in enumerate(params.items(), start=5):
        pv.cell(row=i, column=1, value=k)
        for j, col in enumerate(cols[1:], start=2):
            pv.cell(row=i, column=j, value=str(v.get(col)) if v.get(col) is not None else None)

    _title(ws, f"{c['name']} – valuation working papers",
           f"Valuation date {a['valuation_date']} | {unit} | generated from model snapshot")
    _hdr(ws, 4, ["Output", "Value"])
    summary = [("Cost of equity", "=CAPM!B9" if capm else None, PCT), ("WACC", "=WACC!B10" if wacc else None, PCT)]
    concl = snap.get("conclusion")
    if concl:
        summary += [("Concluded equity value", concl["equity_value"], NUM),
                    (f"Value per share ({snap['currency']})", concl["per_share_value"], NUM)]
    for i, (k, v, fmt) in enumerate(summary, start=5):
        ws.cell(row=i, column=1, value=k)
        cell = ws.cell(row=i, column=2, value=v)
        cell.number_format = fmt
    for wsx in wb.worksheets:
        for row in wsx.iter_rows():
            for cell in row:
                cell.alignment = Alignment(vertical="top")
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
