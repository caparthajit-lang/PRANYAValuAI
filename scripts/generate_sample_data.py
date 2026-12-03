"""Generate the SYNTHETIC demonstration dataset in sample_data/ (deterministic, seeded).

Every file and value produced here is fictitious and labelled as synthetic/non-live data.
Run:  python scripts/generate_sample_data.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "sample_data"
OUT.mkdir(exist_ok=True)

COMPANY = "Demo Precision Components Private Limited"
YEARS = ["FY2021", "FY2022", "FY2023", "FY2024", "FY2025"]
TAX = 0.2517
BANNER = "SYNTHETIC DEMONSTRATION DATA – FICTITIOUS COMPANY – NOT FOR REAL USE"


def build_financials() -> pd.DataFrame:
    rev = [8000.0, 9200.0, 10580.0, 11850.0, 13035.0]
    lt = [1500.0, 1400.0, 1250.0, 1100.0, 950.0]
    st = [600.0, 650.0, 700.0, 720.0, 750.0]
    prev = {"ppe": 3000.0, "debt": 1600.0 + 550.0, "other_equity": 2700.0, "rev": 7200.0}
    # opening cash (31-Mar-2020) computed with the same balance-sheet construction
    o_rev = prev["rev"]
    o_assets = 3000 + 150 + 80 + 400 + o_rev * .53 * 75 / 365 + o_rev * 70 / 365 + .04 * o_rev
    o_liab = 500 + 2700 + 1600 + 550 + o_rev * .53 * 60 / 365 + .03 * o_rev + .01 * o_rev
    prev_cash = round(o_liab - o_assets, 2)
    rows: dict[str, list[float]] = {}

    def put(k, v):
        rows.setdefault(k, []).append(round(v, 2))

    ppe, oe, debt_prev = prev["ppe"], prev["other_equity"], prev["debt"]
    for i, r in enumerate(rev):
        cogs, emp, oth = .53 * r, .12 * r, .17 * r
        oi = .005 * r
        dep = .035 * r
        capex = .06 * r
        debt = lt[i] + st[i]
        fin = .095 * (debt + debt_prev) / 2
        exc = 150.0 if YEARS[i] == "FY2023" else 0.0
        pbt = r + oi - cogs - emp - oth - dep - fin + exc
        tax = TAX * pbt
        pat = pbt - tax
        div = .10 * pat
        ppe = ppe + capex - dep
        oe = oe + pat - div
        inv, rec, oca = cogs * 75 / 365, r * 70 / 365, .04 * r
        pay, ocl, prov = cogs * 60 / 365, .03 * r, .01 * r
        non_cash = ppe + 150 + 80 + 400 + inv + rec + oca
        liab = 500 + oe + lt[i] + st[i] + pay + ocl + prov
        cash = liab - non_cash
        assert cash > 0, f"negative cash in {YEARS[i]}"
        cfi = -capex + exc  # FY2023 includes proceeds from sale of surplus land (carrying value nil)
        cff = (debt - debt_prev) - fin - div
        cfo = (cash - prev_cash) - cfi - cff
        for k, v in [("revenue", r), ("other_income", oi), ("cost_of_materials", cogs),
                     ("employee_expenses", emp), ("other_expenses", oth), ("depreciation", dep),
                     ("finance_costs", fin), ("exceptional_items", exc), ("pbt", pbt), ("tax_expense", tax),
                     ("pat", pat), ("share_capital", 500), ("other_equity", oe), ("long_term_borrowings", lt[i]),
                     ("short_term_borrowings", st[i]), ("trade_payables", pay), ("other_current_liabilities", ocl),
                     ("provisions", prov), ("ppe", ppe), ("cwip", 150), ("intangible_assets", 80),
                     ("non_current_investments", 400), ("inventories", inv), ("trade_receivables", rec),
                     ("cash_equivalents", cash), ("other_current_assets", oca), ("cfo", cfo), ("capex", -capex),
                     ("cfi", cfi), ("cff", cff)]:
            put(k, v)
        prev_cash, debt_prev = cash, debt
    df = pd.DataFrame(rows, index=YEARS).T
    # rounded totals so that the published statements foot exactly
    assets = ["ppe", "cwip", "intangible_assets", "non_current_investments", "inventories", "trade_receivables",
              "cash_equivalents", "other_current_assets"]
    liabs = ["share_capital", "other_equity", "long_term_borrowings", "short_term_borrowings", "trade_payables",
             "other_current_liabilities", "provisions"]
    df.loc["total_assets"] = df.loc[assets].sum().round(2)
    df.loc["total_equity_liabilities"] = df.loc[liabs].sum().round(2)
    # make rounding residual sit in cash so the balance sheet balances exactly
    diff = (df.loc["total_equity_liabilities"] - df.loc["total_assets"]).round(2)
    df.loc["cash_equivalents"] += diff
    df.loc["total_assets"] = df.loc[assets].sum().round(2)
    pbt_calc = (df.loc["revenue"] + df.loc["other_income"] - df.loc[["cost_of_materials", "employee_expenses",
                "other_expenses", "depreciation", "finance_costs"]].sum() + df.loc["exceptional_items"]).round(2)
    df.loc["pbt"] = pbt_calc
    df.loc["pat"] = (df.loc["pbt"] - df.loc["tax_expense"]).round(2)
    # recompute CFO as plug after rounding so cash movement reconciles exactly
    cash = df.loc["cash_equivalents"]
    prev = pd.Series([prev_cash_initial(df)] + list(cash.iloc[:-1]), index=YEARS)
    df.loc["cfo"] = (cash - prev - df.loc["cfi"] - df.loc["cff"]).round(2)
    return df.round(2)


_OPENING_CASH = {}


def prev_cash_initial(df) -> float:
    o_rev = 7200.0
    o_assets = 3000 + 150 + 80 + 400 + o_rev * .53 * 75 / 365 + o_rev * 70 / 365 + .04 * o_rev
    o_liab = 500 + 2700 + 1600 + 550 + o_rev * .53 * 60 / 365 + .03 * o_rev + .01 * o_rev
    return round(o_liab - o_assets, 2)


SECTIONS = {
    "Statement of Profit and Loss": [
        ("Revenue from operations", "revenue"), ("Other income", "other_income"),
        ("Cost of materials consumed", "cost_of_materials"), ("Employee benefits expense", "employee_expenses"),
        ("Other expenses", "other_expenses"), ("Depreciation and amortisation expense", "depreciation"),
        ("Finance costs", "finance_costs"), ("Exceptional items", "exceptional_items"),
        ("Profit before tax", "pbt"), ("Tax expense", "tax_expense"), ("Profit for the year", "pat")],
    "Balance Sheet": [
        ("Property, plant and equipment", "ppe"), ("Capital work-in-progress", "cwip"),
        ("Intangible assets", "intangible_assets"), ("Non-current investments", "non_current_investments"),
        ("Inventories", "inventories"), ("Trade receivables", "trade_receivables"),
        ("Cash and cash equivalents", "cash_equivalents"), ("Other current assets", "other_current_assets"),
        ("Total assets", "total_assets"), ("Equity share capital", "share_capital"),
        ("Other equity", "other_equity"), ("Long-term borrowings", "long_term_borrowings"),
        ("Short-term borrowings", "short_term_borrowings"), ("Trade payables", "trade_payables"),
        ("Other current liabilities", "other_current_liabilities"), ("Provisions", "provisions"),
        ("Total equity and liabilities", "total_equity_liabilities")],
    "Cash Flow Statement": [
        ("Net cash from operating activities", "cfo"), ("Purchase of property, plant and equipment", "capex"),
        ("Net cash used in investing activities", "cfi"), ("Net cash from financing activities", "cff")],
}


def write_statements_xlsx(df: pd.DataFrame) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    for title, items in SECTIONS.items():
        ws = wb.create_sheet(title[:31])
        ws["A1"] = f"{COMPANY} – {title} (Audited)"
        ws["A1"].font = Font(bold=True)
        ws["A2"] = "(All amounts in INR lakhs)"
        ws["A3"] = BANNER
        ws.append([])
        ws.append(["Particulars"] + YEARS)
        for label, key in items:
            ws.append([label] + [float(v) for v in df.loc[key]])
        ws.column_dimensions["A"].width = 48
    wb.save(OUT / "demo_financial_statements.xlsx")


def write_statements_pdf(df: pd.DataFrame) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(OUT / "demo_financial_statements.pdf"), pagesize=A4)
    for title, items in SECTIONS.items():
        y = 800
        c.setFont("Helvetica-Bold", 11)
        c.drawString(40, y, f"{COMPANY}")
        y -= 16
        c.drawString(40, y, f"{title} (Audited)")
        y -= 14
        c.setFont("Helvetica", 8)
        c.drawString(40, y, "(All amounts in INR lakhs)   " + BANNER)
        y -= 22
        c.setFont("Helvetica-Bold", 8)
        c.drawString(40, y, "Particulars")
        for j, yr in enumerate(YEARS):
            c.drawRightString(330 + j * 55, y, yr)
        c.setFont("Helvetica", 8)
        for label, key in items:
            y -= 14
            c.drawString(40, y, label)
            for j, v in enumerate(df.loc[key]):
                txt = f"({abs(v):,.2f})" if v < 0 else f"{v:,.2f}"
                c.drawRightString(330 + j * 55, y, txt)
        c.showPage()
    c.save()


def write_trial_balance(df: pd.DataFrame) -> None:
    p = "FY2025"
    ledgers = [
        ("Sales – domestic", "Revenue from operations", 0, df.at["revenue", p] * .8),
        ("Sales – export", "Revenue from operations", 0, df.at["revenue", p] * .2),
        ("Interest on deposits", "Other income", 0, df.at["other_income", p]),
        ("Raw material consumption", "Cost of materials consumed", df.at["cost_of_materials", p], 0),
        ("Salaries and wages", "Employee benefits expense", df.at["employee_expenses", p] * .9, 0),
        ("Contribution to PF", "Employee benefits expense", df.at["employee_expenses", p] * .1, 0),
        ("Power and fuel", "Other expenses", df.at["other_expenses", p] * .6, 0),
        ("Repairs and admin", "Other expenses", df.at["other_expenses", p] * .4, 0),
        ("Depreciation", "Depreciation and amortisation expense", df.at["depreciation", p], 0),
        ("Interest on term loan", "Finance costs", df.at["finance_costs", p], 0),
        ("Income tax", "Tax expense", df.at["tax_expense", p], 0),
    ]
    tb = pd.DataFrame(ledgers, columns=["Ledger", "Group", "Debit", "Credit"]).round(2)
    tb["Period"] = p
    with open(OUT / "demo_trial_balance_FY2025.csv", "w", encoding="utf-8", newline="") as f:
        tb.to_csv(f, index=False)


def write_forecast_drivers() -> None:
    base = {
        "revenue_growth": [0.10, 0.09, 0.08, 0.07, 0.06],
        "ebitda_margin": [0.180, 0.182, 0.184, 0.185, 0.185],
        "depreciation_pct_revenue": [0.035] * 5,
        "capex_pct_revenue": [0.060, 0.055, 0.050, 0.045, 0.040],
        "nwc_pct_revenue": [0.22] * 5,
        "tax_rate": [TAX] * 5,
        "interest_rate": [0.095] * 5,
        "net_borrowing": [-100.0] * 5,
    }
    rows = []
    for scen, gshift, mshift in [("base", 0, 0), ("upside", 0.02, 0.01), ("downside", -0.03, -0.015)]:
        for drv, vals in base.items():
            for i, v in enumerate(vals, start=1):
                if drv == "revenue_growth":
                    v = v + gshift
                if drv == "ebitda_margin":
                    v = v + mshift
                rows.append({"scenario": scen, "driver": drv, "year_index": i, "value": round(v, 6),
                             "rationale": "Management projection (SYNTHETIC demo)"})
    pd.DataFrame(rows).to_csv(OUT / "demo_forecast_drivers.csv", index=False)


def write_market_data() -> None:
    rng = np.random.default_rng(2025)
    # 10-year G-sec yields (percent), business days, with a holiday gap on 31-Mar-2025
    dates = pd.bdate_range("2024-10-01", "2025-06-30")
    dates = dates[~dates.isin(pd.to_datetime(["2025-03-31", "2024-12-25", "2025-01-26"]))]
    trend = np.linspace(6.86, 6.48, len(dates))
    y = np.round(trend + rng.normal(0, 0.02, len(dates)), 4)
    obs = pd.DataFrame({
        "source_id": "SYNTHETIC", "provider": "PRANYAValuAI demo",
        "source_name": "Synthetic 10Y G-Sec yield series (NOT LIVE)", "source_url": "",
        "access_method": "Bundled sample file", "licence_note": "Illustrative only",
        "parameter": "risk_free_rate", "value": y, "unit": "percent", "currency": "INR",
        "instrument": "GOI 10Y benchmark (demo)", "tenor": "10Y", "market": "India",
        "observation_date": dates.date, "publication_date": dates.date,
        "methodology": "Annualised yield to maturity, semi-annual compounding (demo)",
        "includes_country_risk": "", "is_synthetic": True})
    extra = pd.DataFrame([
        {"source_id": "SYNTHETIC", "provider": "PRANYAValuAI demo",
         "source_name": "Synthetic published ERP dataset (NOT LIVE)", "access_method": "Bundled sample file",
         "licence_note": "Illustrative only", "parameter": "erp", "value": 7.20, "unit": "percent",
         "currency": "INR", "market": "India", "observation_date": "2025-01-05", "publication_date": "2025-01-05",
         "methodology": "Mature-market implied ERP plus country risk premium (demo)",
         "includes_country_risk": True, "is_synthetic": True},
        {"source_id": "SYNTHETIC", "provider": "PRANYAValuAI demo",
         "source_name": "Synthetic published ERP dataset (NOT LIVE)", "access_method": "Bundled sample file",
         "licence_note": "Illustrative only", "parameter": "erp", "value": 4.50, "unit": "percent",
         "currency": "USD", "market": "Mature market", "observation_date": "2025-01-05",
         "publication_date": "2025-01-05", "methodology": "Implied ERP for a mature market (demo)",
         "includes_country_risk": False, "is_synthetic": True},
        {"source_id": "SYNTHETIC", "provider": "PRANYAValuAI demo",
         "source_name": "Synthetic country risk dataset (NOT LIVE)", "access_method": "Bundled sample file",
         "licence_note": "Illustrative only", "parameter": "country_risk_premium", "value": 2.70,
         "unit": "percent", "currency": "USD", "market": "India", "observation_date": "2025-01-05",
         "publication_date": "2025-01-05", "methodology": "Sovereign default spread x equity/bond volatility (demo)",
         "includes_country_risk": "", "is_synthetic": True},
        {"source_id": "SYNTHETIC", "provider": "PRANYAValuAI demo",
         "source_name": "Synthetic published ERP dataset (NOT LIVE)", "access_method": "Bundled sample file",
         "licence_note": "Illustrative only", "parameter": "erp", "value": 7.05, "unit": "percent",
         "currency": "INR", "market": "India", "observation_date": "2025-07-01", "publication_date": "2025-07-01",
         "methodology": "Later update published AFTER the demo valuation date (should be flagged)",
         "includes_country_risk": True, "is_synthetic": True},
        {"source_id": "SYNTHETIC", "provider": "PRANYAValuAI demo",
         "source_name": "Synthetic AA-rated corporate bond yields (NOT LIVE)", "access_method": "Bundled sample file",
         "licence_note": "Illustrative only", "parameter": "pre_tax_cost_of_debt", "value": 9.40,
         "unit": "percent", "currency": "INR", "instrument": "AA corporate 5Y (demo)", "tenor": "5Y",
         "market": "India", "observation_date": "2025-03-28", "publication_date": "2025-03-28",
         "methodology": "Observed borrowing-rate evidence for similar credit (demo)", "is_synthetic": True},
    ])
    pd.concat([obs, extra], ignore_index=True).to_csv(OUT / "market_observations_demo.csv", index=False)

    # Daily index (total return) and a listed comparable's prices
    d = pd.bdate_range("2020-04-01", "2025-03-31")
    rm = rng.normal(0.0005, 0.011, len(d))
    rs = 0.0001 + 0.95 * rm + rng.normal(0, 0.012, len(d))
    pd.DataFrame({"date": d.date, "close": np.round(10000 * np.cumprod(1 + rm), 2)}).to_csv(
        OUT / "demo_equity_index_tri_daily.csv", index=False)
    pd.DataFrame({"date": d.date, "close": np.round(250 * np.cumprod(1 + rs), 2)}).to_csv(
        OUT / "demo_listed_comparable_prices_daily.csv", index=False)

    # Annual series for historical ERP (decimals)
    yrs = np.arange(2005, 2025)
    pd.DataFrame({"year": yrs, "return": np.round(rng.normal(0.135, 0.20, len(yrs)), 4)}).to_csv(
        OUT / "demo_annual_market_total_returns.csv", index=False)
    yrs_rf = np.arange(2004, 2025)
    pd.DataFrame({"year": yrs_rf, "return": np.round(rng.normal(0.074, 0.006, len(yrs_rf)), 4)}).to_csv(
        OUT / "demo_annual_risk_free_returns.csv", index=False)


def write_peers() -> None:
    names = ["Alpha Precision Engineering Ltd", "Bharat Forge-Style Castings Ltd", "Coastal Auto Components Ltd",
             "Deccan Machined Parts Ltd", "Eastern Gears & Shafts Ltd", "Fusion Metal Works Ltd",
             "Galaxy Speciality Alloys Ltd"]
    names = [n.replace("Bharat Forge-Style", "Bharatiya Demo") + " (SYNTHETIC)" for n in names]
    data = {
        "name": names, "country": "India", "industry": "Auto components & precision engineering (demo)",
        "levered_beta": [0.92, 1.08, 0.85, 1.15, 0.98, 1.02, 1.95],
        "beta_period": "5Y weekly vs demo index to 31-Mar-2025",
        "market_cap": [42000, 18500, 9600, 27500, 6100, 12800, 3900],
        "debt": [5200, 4100, 1300, 6900, 900, 2500, 2100],
        "cash": [1800, 900, 600, 1400, 300, 700, 150],
        "tax_rate": [TAX, TAX, TAX, 0.30, TAX, TAX, TAX],
        "revenue": [28000, 15500, 7400, 21000, 5200, 9800, 4100],
        "ebitda": [4900, 2500, 1150, 3500, 760, 1650, 380],
        "pat": [2600, 1200, 600, 1700, 380, 820, 60],
        "financial_period": "FY2025", "observation_date": "2025-03-31",
        "source": "Synthetic peer dataset (NOT LIVE) – sample_data/peer_companies_demo.csv",
        "inclusion_rationale": ["Similar product mix", "Similar customers", "Similar scale (smaller)",
                                "Similar product mix; higher leverage", "Similar scale", "Similar end-markets",
                                "Speciality alloys – different risk profile (outlier beta)"],
        "included": [True, True, True, True, True, True, False], "is_synthetic": True,
    }
    pd.DataFrame(data).to_csv(OUT / "peer_companies_demo.csv", index=False)


def main() -> None:
    df = build_financials()
    write_statements_xlsx(df)
    write_statements_pdf(df)
    write_trial_balance(df)
    write_forecast_drivers()
    write_market_data()
    write_peers()
    df.to_csv(OUT / "_reference_financials_canonical.csv")
    print(f"Synthetic sample data written to {OUT}")


if __name__ == "__main__":
    main()
