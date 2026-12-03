"""Create the synthetic demonstration assignment through the normal service layer.

auto_approve=False loads and extracts data but leaves every review/approval to the user.
auto_approve=True additionally performs the scripted approvals (used for tests and the scripted demo);
every such approval is recorded in the audit trail as performed by the acting user.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
from sqlalchemy.orm import Session

from config import settings
from database.models import User
from market_data import importers
from services import assignments, documents, financials, market, parameters
from services.core import approve_config, set_config
from services.reporting import approve_narrative, save_narrative
from valuation_engine import capm

DEMO_VALUATION_DATE = date(2025, 3, 31)


def _read(name: str) -> bytes:
    return (settings.SAMPLE_DATA_DIR / name).read_bytes()


def create_demo(session: Session, user: User, auto_approve: bool = False) -> int:
    client = assignments.create_client(session, user, "Demo Holdings (SYNTHETIC)", contact_person="Demo CFO",
                                       notes="Fictitious client for capstone demonstration")
    company = assignments.create_company(
        session, user, "Demo Precision Components Private Limited", client_id=client.id,
        registration_no="U00000XX2010PTC000000 (fictitious)", sector="Auto components – precision machining",
        currency="INR", listed=False, shares_outstanding=5_000_000, diluted_shares=5_000_000, face_value=10.0,
        capital_structure_notes="50,00,000 equity shares of INR 10 each; no instruments convertible into equity",
        data_permissions="Synthetic data – no restrictions", is_synthetic=True)
    a = assignments.create_assignment(
        session, user, company.id, "Fair value of equity shares – demonstration", DEMO_VALUATION_DATE,
        purpose="Illustrative valuation of 100% equity for internal management decision-making (SYNTHETIC DEMO)",
        basis_of_value="Fair value", premise_of_value="Going concern", report_date=date(2025, 5, 15),
        subject_interest="100% of the equity shares (controlling interest)",
        framework="Framework/standards to be confirmed by the valuer for the specific engagement",
        intended_users="Board of directors of the demo company (fictitious)",
        scope="Valuation of equity shares on a going-concern basis using income, market and asset approaches",
        currency="INR", unit="lakhs", valuer_details="Demo Valuer, Registered Valuer (fictitious) – IBBI/RV/00/0000/00000",
        is_synthetic=True)
    aid = a.id

    # documents
    fs = documents.upload_document(session, user, aid, "demo_financial_statements.xlsx",
                                   _read("demo_financial_statements.xlsx"))
    documents.upload_document(session, user, aid, "demo_trial_balance_FY2025.csv", _read("demo_trial_balance_FY2025.csv"))
    documents.upload_document(session, user, aid, "demo_financial_statements.pdf", _read("demo_financial_statements.pdf"))

    # market data (global) and peers
    market.ensure_source_catalogue(session)
    obs = importers.import_observations(_read("market_observations_demo.csv"), "market_observations_demo.csv")
    market.save_observations(session, user, obs)
    meta_common = {"provider": "PRANYAValuAI demo", "access_method": "Bundled sample file",
                   "licence_note": "Illustrative only", "is_synthetic": True, "currency": "INR"}
    ds_ids = {}
    for fname, kind, name, rtype in [
        ("demo_equity_index_tri_daily.csv", "index_price", "DEMO EQUITY INDEX TRI (synthetic)", "total_return"),
        ("demo_listed_comparable_prices_daily.csv", "stock_price", "Demo listed comparable (synthetic)", "price"),
        ("demo_annual_market_total_returns.csv", "annual_return", "Demo market annual total returns (synthetic)",
         "total_return"),
        ("demo_annual_risk_free_returns.csv", "annual_return", "Demo annual risk-free returns (synthetic)", "yield")]:
        s, res = importers.import_series(_read(fname), fname)
        ds = market.save_series(session, user, s, {**meta_common, "name": name, "kind": kind, "return_type": rtype,
                                                   "source_name": f"Synthetic dataset {fname} (NOT LIVE)"},
                                res.file_hash)
        ds_ids[fname] = ds.id
    market.save_peers(session, user, aid, importers.import_peers(_read("peer_companies_demo.csv"),
                                                                 "peer_companies_demo.csv"))
    financials.import_drivers_csv(session, user, aid, _read("demo_forecast_drivers.csv"),
                                  "demo_forecast_drivers.csv (management projections – SYNTHETIC)")
    save_narrative(session, user, aid, "company_background",
                   "Demo Precision Components Private Limited (fictitious) manufactures machined steel and aluminium "
                   "components for automotive OEMs from a single plant. It was incorporated in 2010 and its equity is "
                   "held by Demo Holdings. All facts are synthetic for demonstration.", "user")
    save_narrative(session, user, aid, "industry_overview",
                   "The (fictitious) company operates in the auto-components segment, where demand follows vehicle "
                   "production, raw-material costs follow steel and aluminium prices and customers are concentrated. "
                   "This overview is illustrative and not sourced from real industry data.", "user")
    save_narrative(session, user, aid, "information_relied",
                   "Synthetic audited-style financial statements FY2021–FY2025, synthetic trial balance FY2025, "
                   "management forecast drivers, synthetic peer and market datasets bundled in sample_data/.", "user")
    if not auto_approve:
        return aid

    # ------------------------------------------------------------------ scripted review & approvals
    ext = documents.extracted_frame(session, aid, "extracted")
    ids = ext[(ext["document"] == fs.filename)]["id"].tolist()
    documents.approve_extracted(session, user, aid, ids, 1.0)
    n = financials.add_normalisation(session, user, aid, "FY2024", "other_expenses", 60.0,
                                     "One-off legal settlement cost included in other expenses (non-recurring)",
                                     "Board minutes 12-Feb-2024 (synthetic)")
    financials.approve_normalisation(session, user, n.id)
    for scen in ("base", "upside", "downside"):
        financials.approve_scenario(session, user, aid, scen)

    rf_df = market.risk_free_candidates(session)
    rf_df["value"] = rf_df["value_decimal"]
    sel = capm.select_risk_free(rf_df, DEMO_VALUATION_DATE, "GOI 10Y benchmark (demo)", "10Y")
    o = sel["observation"]
    parameters.adopt_parameter(session, user, aid, "risk_free_rate", o["value"],
                               method="10Y government security yield on/before valuation date",
                               source_name=o["source_name"], source_ref=f"market_observation#{o['id']}",
                               observation_date=o["observation_date"], publication_date=o["publication_date"],
                               details={"currency": o["currency"], "instrument": o["instrument"], "tenor": o["tenor"],
                                        "gap_days": sel["gap_days"], "messages": sel["messages"]})
    erp = market.observations_frame(session, "erp")
    e = erp[(erp["market"] == "India") & (pd.to_datetime(erp["observation_date"]).dt.date <= DEMO_VALUATION_DATE)].iloc[-1]
    parameters.adopt_parameter(session, user, aid, "erp", market.as_decimal(e["value"], e["unit"]),
                               method="Published ERP (implied, includes country risk)", source_name=e["source_name"],
                               source_ref=f"market_observation#{e['id']}", observation_date=e["observation_date"],
                               publication_date=e["publication_date"],
                               details={"includes_country_risk": True, "currency": e["currency"], "market": e["market"],
                                        "approach": "published"})
    target_wd = 0.20
    subject_de = target_wd / (1 - target_wd)
    peers = market.peers_frame(session, aid)
    bu = capm.bottom_up_beta(peers, subject_de, 0.2517, "median")
    parameters.save_working(session, user, aid, "bottom_up_beta", {**bu, "peer_table": bu["peer_table"].to_dict("records")})
    parameters.adopt_parameter(session, user, aid, "beta", bu["relevered_beta"],
                               method="Bottom-up beta: median unlevered peer beta relevered (Hamada)",
                               source_name="Synthetic peer dataset (peer_companies_demo.csv)",
                               source_ref="workings: bottom_up_beta", observation_date=date(2025, 3, 31),
                               details={**{k: v for k, v in bu.items() if k != "peer_table"},
                                        "peer_table": bu["peer_table"].to_dict("records")})
    kd = market.observations_frame(session, "pre_tax_cost_of_debt").iloc[-1]
    parameters.adopt_parameter(session, user, aid, "pre_tax_cost_of_debt", market.as_decimal(kd["value"], kd["unit"]),
                               method="Observed AA-rated borrowing cost", source_name=kd["source_name"],
                               source_ref=f"market_observation#{kd['id']}", observation_date=kd["observation_date"],
                               publication_date=kd["publication_date"], details={"currency": "INR"})
    parameters.adopt_parameter(session, user, aid, "tax_rate", 0.2517, method="Statutory rate incl. surcharge & cess",
                               source_name="Income-tax Act rate assumed for demo (s.115BAA effective rate)",
                               details={"currency": "INR"})
    for k in parameters.REQUIRED:
        parameters.approve_parameter(session, user, aid, k)

    set_config(session, user, aid, "capital_structure", {"basis": "target", "target_debt_weight": target_wd,
               "rationale": "Target D/(D+E) of 20% based on peer median leverage (synthetic)"})
    set_config(session, user, aid, "dcf", {"scenario": "base", "terminal_growth": 0.05, "convention": "year_end",
               "terminal_method": "gordon", "rationale": "Long-term nominal growth assumption (demo)"})
    set_config(session, user, aid, "multiples", {"ev_ebitda": {"statistic": "median", "override": None},
               "ev_revenue": {"statistic": "median", "override": None}, "pe": {"statistic": "median", "override": None},
               "rationale": "Included peers with similar product mix; speciality alloy outlier excluded"})
    set_config(session, user, aid, "discounts", {
        "answers": {"interest_is_controlling": True, "starting_value_reflects_control": True,
                    "securities_marketable": False, "transfer_restrictions": True, "exit_rights": False,
                    "transaction_evidence": False},
        "dloc": 0.0, "dlom": 0.10, "method": "sequential",
        "rationale": "Controlling interest – no DLOC. Illustrative 10% DLOM for unlisted shares without an exit "
                     "route (demo assumption; to be assessed for each engagement)."})
    set_config(session, user, aid, "reconciliation", {"weights": {"DCF – FCFF": 0.7, "Market – EV/EBITDA": 0.3},
               "rationale": "Income approach given primary weight; market approach as corroboration (demo)"})
    for key in ("capital_structure", "dcf", "discounts", "reconciliation", "multiples"):
        approve_config(session, user, aid, key)
    for sec in ("company_background", "industry_overview", "information_relied"):
        approve_narrative(session, user, aid, sec)
    return aid
