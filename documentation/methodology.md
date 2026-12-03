# Valuation methodology notes

All calculations are deterministic Python functions with unit tests. Rates are held as decimals at full
precision, and rounding happens only when values are presented (`report_engine/fmt.py`).

## Historical analysis
EBITDA = Revenue − materials − employee − other expenses (other income excluded). EBIT = EBITDA − D&A.
Operating NWC = Inventories + Receivables + Other CA − Payables − Other CL. Ratio formulas are listed in
`financial_engine/analysis.py: RATIO_FORMULAS` and shown on screen. Normalised EBITDA = reported EBITDA plus
approved adjustments, each with a reason and evidence. Missing data stays blank and is never filled.

## Forecast
For each year: Revenue = previous × (1 + g); EBITDA = Revenue × margin; D&A, Capex and closing NWC are
percentages of revenue; tax on EBIT = max(EBIT, 0) × t.
FCFF = EBIT − tax on EBIT + D&A − Capex − ΔNWC. Interest = average debt × rate. FCFE = FCFF − Interest(1 − t) + net borrowing.
Checks: PPE roll-forward, debt roll-forward and the FCFF identity. Opening balances come from the latest approved year.

## Beta
* **Regression (listed)**: prices are aligned on common dates and resampled (W-FRI or month-end). Simple
  returns are calculated and OLS gives β = Cov/Var, with α, R², SE(β), t and n. Blume adjustment is ⅔β + ⅓.
  Warnings cover too few observations (minimum 120 daily, 52 weekly or 36 monthly), R² below 0.10, non-matching
  dates, and market outliers beyond 4σ (a possible corporate action). The regression period cannot extend past
  the valuation date in the UI.
* **Bottom-up (unlisted)**: each peer is unlevered with its own D/E (debt ÷ market cap) and tax rate. The mean or
  median of included peers is taken, then relevered at the subject's D/E and tax rate. The demo uses the WACC target
  structure for this, and any inconsistency is flagged. Exclusions are explicit and carry reasons.
* **Override**: needs a value, source, date, method and reason, followed by reviewer approval.

## Equity risk premium
* **Published**: an observation with its market, currency, method and whether it includes country risk. Observations
  published after the valuation date are flagged and cannot be selected.
* **Historical**: only years present in both the market and risk-free series are used. Excluded years are disclosed.
  Arithmetic gives mean(Rm − Rf); geometric gives GM(Rm) − GM(Rf). A warning appears when the market series is not
  total return.
* **Implied (single-stage)**: E(Rm) = D₀(1 + g)/P₀ + g, and ERP = E(Rm) − Rf. Limitations are disclosed.

## Cost of equity, cost of debt and WACC
Conventional Ke = Rf + β × ERP is the default. Country, size or company-specific premiums are added **only when
approved**. Unapproved premiums are listed as excluded. A CRP added to an ERP that already includes country risk
produces a high-severity double-counting flag.
Kd(post) = Kd × (1 − t). WACC = We·Ke + Wd·Kd(1 − t), using target or market-value weights, and the weights must reconcile to 100%.
Consistency checks cover the currency of Rf and ERP against the valuation currency, the WACC tax rate against the forecast
tax rate, the relevering D/E against the WACC D/E, and the gap between FCFE and FCFF values.

## DCF
Discount factor = 1/(1 + r)^t. The year-end convention uses t = f, f + 1, …; mid-year uses f/2, f + 0.5, …, where f is
the first-period (stub) fraction. Terminal value is Gordon CFₙ(1 + g)/(r − g), which is invalid when g ≥ r and then
gives an error and no value, or an exit multiple × final-year EBITDA. TV is discounted from the end of the explicit
period. FCFF uses WACC and the bridge EV + cash + non-operating assets − borrowings − debt-like items − NCI.
FCFE uses Ke, adds surplus cash and non-operating assets, and does not deduct debt. Per-share value =
equity × unit factor ÷ diluted shares. Warnings flag a terminal-value share above 75%, growth above 8% and negative equity.

## Market approach
EV = market cap + debt − cash. EV/EBITDA and EV/Revenue need a positive denominator, and P/E needs positive PAT.
The tool shows count, mean, median, minimum and maximum, then applies the selected statistic or a documented
override to the subject's latest normalised EBITDA, revenue and normalised PAT. EV multiples are bridged to equity.

## Asset approach
Adjusted NAV = book assets − book liabilities + fair-value adjustments (net of tax effect) − contingent liabilities.
Specialist valuations are entered as sourced adjustments.

## DLOC / DLOM and conclusion
A structured questionnaire covers control, whether the starting value is on a control basis, marketability,
transfer restrictions, exit rights and transaction evidence. Rates start at 0% and **are never defaulted**; the reference
report's 20% / 20% is not applied. Sequential: V(1 − DLOC)(1 − DLOM). Additive: V(1 − DLOC − DLOM). Flags cover a
DLOC on a controlling interest, a DLOC on a non-control starting value, a DLOM on marketable shares, and a missing rationale.
Method weights must total 100%. The system shows the range and a weighted value, and the conclusion requires reviewer approval.

## Reference report treatment
The Innovodigm Private Limited sample figures (Rf 6.75%, β 0.79, ERP 5.32%, Ke 10.95%, DLOC 20%, DLOM 20%) appear
**only** as a unit-test fixture (`tests/test_capm_engine.py::test_capm_fixture_from_spec`). They are not defaults
anywhere in the application. The report template follows a configurable, reference-style section order. That reference
report was not available in the workspace, so its exact headings and terminology should be checked against the real
document before the template is finalised.
