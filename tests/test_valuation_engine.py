"""DCF, multiples, NAV, adjustments and forecast tests against hand-calculated benchmarks."""
import pandas as pd
import pytest

from financial_engine import forecast as fc
from valuation_engine import adjustments as adj
from valuation_engine import dcf, market_approach


def test_dcf_fcff_year_end_matches_hand_calc():
    cfs, r, g = [100.0, 110.0, 120.0], 0.12, 0.05
    res = dcf.run_dcf(cfs, ["Y1", "Y2", "Y3"], r, terminal_growth=g,
                      bridge=dcf.BridgeItems(cash=50, debt=200, debt_like_items=10, non_operating_assets=5),
                      shares=1_000_000, unit_factor=1e5)
    pv = 100 / 1.12 + 110 / 1.12 ** 2 + 120 / 1.12 ** 3
    tv = 120 * 1.05 / 0.07
    ev = pv + tv / 1.12 ** 3
    assert res.sum_pv_cash_flows == pytest.approx(pv)
    assert res.terminal_value == pytest.approx(tv)
    assert res.operating_value == pytest.approx(ev)
    assert res.equity_value == pytest.approx(ev + 50 + 5 - 200 - 10)
    assert res.per_share_value == pytest.approx((ev - 155) * 1e5 / 1e6)
    assert list(res.schedule["discount_factor"]) == pytest.approx([1 / 1.12, 1 / 1.12 ** 2, 1 / 1.12 ** 3])


def test_dcf_mid_year_and_fcfe_bridge():
    res = dcf.run_dcf([100.0, 100.0], ["Y1", "Y2"], 0.10, convention="mid_year", terminal_growth=0.0)
    assert list(res.schedule["period"]) == [0.5, 1.5]
    assert res.pv_terminal_value == pytest.approx(1000 / 1.1 ** 2)
    fcfe = dcf.run_dcf([80.0], ["Y1"], 0.15, basis="FCFE", terminal_growth=0.05,
                       bridge=dcf.BridgeItems(cash=20, debt=999))
    assert fcfe.equity_value == pytest.approx(80 / 1.15 + 80 * 1.05 / 0.10 / 1.15 + 20)  # debt not deducted


def test_dcf_invalid_terminal_growth_flagged():
    res = dcf.run_dcf([100.0], ["Y1"], 0.08, terminal_growth=0.09)
    assert res.errors and res.terminal_value == 0


def test_exit_multiple_terminal_value():
    res = dcf.run_dcf([100.0, 100.0], ["Y1", "Y2"], 0.10, terminal_method="exit_multiple",
                      exit_multiple=8.0, terminal_metric=150.0)
    assert res.terminal_value == 1200.0
    assert res.pv_terminal_value == pytest.approx(1200 / 1.21)


def test_dloc_dlom_sequential_illustration_from_spec():
    res = adj.apply_discounts(100.0, 0.20, 0.20, "sequential")
    assert res["final_value"] == pytest.approx(64.0)
    add = adj.apply_discounts(100.0, 0.20, 0.20, "additive")
    assert add["final_value"] == pytest.approx(60.0)
    none = adj.apply_discounts(100.0, 0.0, 0.0)
    assert none["final_value"] == 100.0  # no default discount applied


def test_assessment_flags():
    flags = adj.assessment_flags({"interest_is_controlling": True}, 0.1, 0.0)
    assert any("controlling" in f for f in flags)


def test_reconciliation_weights():
    ok = adj.reconcile([{"method": "DCF", "equity_value": 100, "weight": 0.6},
                        {"method": "Multiples", "equity_value": 80, "weight": 0.4}])
    assert ok["weighted_value"] == pytest.approx(92.0)
    bad = adj.reconcile([{"method": "DCF", "equity_value": 100, "weight": 0.5}])
    assert bad["weighted_value"] is None


def test_multiples_and_nav():
    peers = pd.DataFrame({"name": ["A"], "market_cap": [900.0], "debt": [200.0], "cash": [100.0],
                          "revenue": [1000.0], "ebitda": [100.0], "pat": [60.0], "included": [True]})
    m = market_approach.peer_multiples(peers)
    assert m.loc[0, "ev_ebitda"] == pytest.approx(10.0)
    assert m.loc[0, "pe"] == pytest.approx(15.0)
    r = market_approach.apply_multiple("ev_ebitda", 10.0, 50.0, net_debt=100.0)
    assert r["equity_value"] == pytest.approx(400.0)
    nav = adj.adjusted_nav({"ppe": 500, "cash": 100}, {"debt": 200},
                           [{"item": "land", "adjustment": 100, "tax_effect": 20}], contingent_liabilities=10)
    assert nav["adjusted_nav"] == pytest.approx(400 + 80 - 10)


def test_forecast_roll_forwards_and_fcff():
    drivers = pd.DataFrame({1: [0.10, 0.20, 0.03, 0.05, 0.15, 0.25, 0.09, -10.0],
                            2: [0.10, 0.20, 0.03, 0.05, 0.15, 0.25, 0.09, -10.0]},
                           index=list(fc.DRIVERS))
    res = fc.build_forecast(fc.OpeningBalances(1000, 400, 140, 100), drivers, ["FY1", "FY2"])
    t = res.table
    assert t.at["revenue", "FY1"] == pytest.approx(1100)
    ebit = 1100 * 0.17
    fcff = ebit * 0.75 + 33 - 55 - (165 - 140)
    assert t.at["fcff", "FY1"] == pytest.approx(fcff)
    assert t.at["closing_debt", "FY2"] == pytest.approx(80)
    assert all(c["status"] == "pass" for c in res.checks)
    interest = (100 + 90) / 2 * 0.09
    assert t.at["fcfe", "FY1"] == pytest.approx(fcff - interest * 0.75 - 10)


def test_forecast_rejects_blank_drivers():
    drivers = pd.DataFrame({1: [0.1] * 7 + [None]}, index=list(fc.DRIVERS))
    with pytest.raises(ValueError):
        fc.build_forecast(fc.OpeningBalances(1, 1, 1, 1), drivers, ["FY1"])
