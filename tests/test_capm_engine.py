"""CAPM / beta / ERP / WACC tests (spec §17 CAPM-03..CAPM-12) against independent benchmarks."""
from datetime import date

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from valuation_engine import capm


def _synthetic_prices(beta=1.2, n=400, seed=7):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2020-01-01", periods=n)
    rm = rng.normal(0.0004, 0.01, n)
    rs = 0.0001 + beta * rm + rng.normal(0, 0.008, n)
    idx = pd.Series(1000 * np.cumprod(1 + rm), index=dates)
    stk = pd.Series(100 * np.cumprod(1 + rs), index=dates)
    return stk, idx


def test_capm_fixture_from_spec():
    """Part II-C fixture: 6.75% + 0.79 x 5.32% = 10.9528% (exact internally, 10.95% displayed)."""
    res = capm.cost_of_equity(0.0675, 0.79, 0.0532)
    assert res["ke"] == pytest.approx(0.109528, abs=1e-12)
    assert f"{res['ke']:.2%}" == "10.95%"
    assert res["model"] == "conventional"


def test_capm03_regression_matches_statsmodels():
    stk, idx = _synthetic_prices()
    res, data = capm.regression_beta(stk, idx, frequency="daily")
    X = sm.add_constant(data["market_return"])
    ols = sm.OLS(data["stock_return"], X).fit()
    assert res.raw_beta == pytest.approx(ols.params["market_return"], rel=1e-10)
    assert res.alpha == pytest.approx(ols.params["const"], rel=1e-8)
    assert res.r_squared == pytest.approx(ols.rsquared, rel=1e-10)
    assert res.std_error == pytest.approx(ols.bse["market_return"], rel=1e-10)
    assert res.observations == int(ols.nobs)
    cov = np.cov(data["stock_return"], data["market_return"], ddof=1)
    assert res.raw_beta == pytest.approx(cov[0, 1] / cov[1, 1], rel=1e-10)
    assert res.adjusted_beta == pytest.approx(2 / 3 * res.raw_beta + 1 / 3, rel=1e-12)


def test_regression_weekly_monthly_and_insufficient_warning():
    stk, idx = _synthetic_prices(n=300)
    res_w, _ = capm.regression_beta(stk, idx, frequency="weekly")
    assert res_w.observations >= 55
    res_m, _ = capm.regression_beta(stk, idx, frequency="monthly")
    assert res_m.observations < capm.MIN_OBSERVATIONS["monthly"]
    assert any("observations" in w for w in res_m.warnings)


def test_capm04_unlever_and_capm05_relever():
    # Independent: BL=1.2, t=25%, D/E=0.5 -> Bu = 1.2 / (1 + 0.75*0.5) = 0.872727...
    bu = capm.unlever_beta(1.2, 0.25, 0.5)
    assert bu == pytest.approx(1.2 / 1.375, rel=1e-12)
    bl = capm.relever_beta(bu, 0.30, 0.25)
    assert bl == pytest.approx(bu * (1 + 0.7 * 0.25), rel=1e-12)
    assert capm.relever_beta(capm.unlever_beta(1.1, 0.25, 0.4), 0.25, 0.4) == pytest.approx(1.1)


def test_bottom_up_beta_peer_specific_inputs_and_exclusion():
    peers = pd.DataFrame({
        "name": ["A", "B", "C", "D"], "levered_beta": [1.0, 1.2, 0.9, 2.5],
        "debt": [100, 300, 0, 50], "market_cap": [1000, 1000, 500, 100],
        "tax_rate": [0.25, 0.30, 0.25, 0.25], "included": [True, True, True, False]})
    res = capm.bottom_up_beta(peers, subject_de=0.2, subject_tax=0.25, statistic="median")
    expected = sorted([1.0 / (1 + 0.75 * 0.1), 1.2 / (1 + 0.7 * 0.3), 0.9])
    assert res["statistics"]["count"] == 3
    assert res["selected_unlevered_beta"] == pytest.approx(expected[1])
    assert res["relevered_beta"] == pytest.approx(expected[1] * (1 + 0.75 * 0.2))
    assert res["peer_table"].loc[3, "exclusion_reason"] == "excluded by user"


def test_capm06_historical_erp_alignment():
    m = pd.Series({2018: 0.10, 2019: 0.12, 2020: -0.05, 2021: 0.20, 2022: 0.08})
    r = pd.Series({2019: 0.07, 2020: 0.06, 2021: 0.06, 2022: 0.07, 2023: 0.07})
    res = capm.historical_erp(m, r, "arithmetic")
    assert res["years"] == [2019, 2020, 2021, 2022]
    assert res["erp"] == pytest.approx(np.mean([0.05, -0.11, 0.14, 0.01]))
    assert res["warnings"]
    g = capm.historical_erp(m, r, "geometric")
    gm = np.prod([1.12, 0.95, 1.20, 1.08]) ** 0.25 - 1
    gr = np.prod([1.07, 1.06, 1.06, 1.07]) ** 0.25 - 1
    assert g["erp"] == pytest.approx(gm - gr)


def test_capm07_implied_erp_discloses_method():
    res = capm.implied_erp_gordon(20000, 0.015, 0.10, 0.07)
    assert res["expected_market_return"] == pytest.approx(0.015 * 1.10 + 0.10)
    assert res["erp"] == pytest.approx(0.015 * 1.10 + 0.10 - 0.07)
    assert "Single-stage" in res["limitations"]


def test_capm09_premiums_only_when_approved_and_capm10_duplication():
    prem = [capm.Premium("country_risk_premium", 0.02, approved=True),
            capm.Premium("size_premium", 0.03, approved=False)]
    res = capm.cost_of_equity(0.07, 1.0, 0.06, prem, erp_includes_country_risk=True)
    assert res["ke"] == pytest.approx(0.07 + 0.06 + 0.02)
    assert any("double counting" in f for f in res["flags"])
    assert any("size_premium" in f for f in res["flags"])
    assert res["model"] == "extended"


def test_capm11_cost_of_debt_and_capm12_wacc():
    assert capm.after_tax_cost_of_debt(0.10, 0.2517) == pytest.approx(0.10 * 0.7483)
    w = capm.wacc(0.14, 0.10, 0.25, equity_value=750, debt_value=250)
    assert w["weights_total"] == pytest.approx(1.0)
    assert w["wacc"] == pytest.approx(0.75 * 0.14 + 0.25 * 0.10 * 0.75)
    t = capm.wacc(0.14, 0.10, 0.25, target_debt_weight=0.3)
    assert t["equity_weight"] == pytest.approx(0.7)
    assert t["implied_de"] == pytest.approx(0.3 / 0.7)


def test_capm01_02_risk_free_selection_and_missing():
    obs = pd.DataFrame({
        "id": [1, 2, 3, 4], "value": [0.070, 0.0705, 0.0710, 0.0690],
        "observation_date": [date(2025, 3, 26), date(2025, 3, 27), date(2025, 3, 28), date(2025, 4, 2)],
        "publication_date": [date(2025, 3, 26), date(2025, 3, 27), date(2025, 3, 28), date(2025, 4, 2)],
        "instrument": ["GS10"] * 4, "tenor": ["10Y"] * 4})
    sel = capm.select_risk_free(obs, date(2025, 3, 31), "GS10", "10Y")
    assert sel["observation"]["value"] == 0.0710
    assert sel["gap_days"] == 3
    missing = capm.select_risk_free(obs, date(2025, 3, 1), "GS10", "10Y")
    assert missing["status"] == "missing" and missing["observation"] is None
    stale = capm.select_risk_free(obs, date(2025, 4, 1) , "GS10", "10Y", max_gap_days=2)
    assert stale["status"] == "warning" or stale["gap_days"] <= 2


def test_rf_excludes_late_publication():
    obs = pd.DataFrame({"id": [1], "value": [0.07], "observation_date": [date(2025, 3, 28)],
                        "publication_date": [date(2025, 4, 15)], "instrument": ["GS10"], "tenor": ["10Y"]})
    sel = capm.select_risk_free(obs, date(2025, 3, 31))
    assert sel["status"] == "missing"
    assert any("published after" in m for m in sel["messages"])
