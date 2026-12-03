# Test report

**Environment:** Windows 10 Pro 19045, Python 3.12.10, Streamlit 1.68.0, pandas 3.1.2, NumPy 2.5.5,
statsmodels 0.15.0. **Command:** `scripts\run_tests.bat` (or `python -m pytest -rA`).
**Result:** 71 passed, 1 skipped (the opt-in live network test, which passes with `PRANYA_NETWORK_TESTS=1`),
0 failed. JUnit XML is written to `documentation/test_results.xml`.

## Connector tests (`tests/test_connectors.py`)
| Test | Result |
|---|---|
| Damodaran `ctryprem` parser: India total ERP, CRP, mature ERP, update date, USD currency, unknown country rejected | Pass |
| Damodaran `histretSP` parser: annual S&P total return, T-bond and T-bill series | Pass |
| Damodaran industry-beta parser: unlevered beta plus levered beta, D/E, tax and firm count | Pass |
| Wrong file layout rejected; `totalbeta*` excluded; non-NYU hosts refused | Pass |
| Import service: provenance stored; a vintage published after the valuation date is flagged | Pass |
| Feed adapter: not configured, then licence unconfirmed, then fetch blocked | Pass |
| Feed adapter, CSV: day-first dates, bad rows reported, date range enforced, credentials never displayed | Pass |
| Feed adapter, JSON series: records path, thousand separators; bad credentials give a clear "access denied" | Pass |
| Feed import service: SHA-256 provenance; risk-free selection ignores values after the valuation date | Pass |
| Official export files: Nifty `Date/Open/.../Close`, TRI preferred over Close, ISO dates, NSE `PREV. CLOSE` ignored | Pass |
| **Live** (opt-in): Damodaran host reachable; `ctryprem24.xlsx` is dated 1-Jan-2025; India ERP within range | Pass (run 2 Dec 2026) |

Live UI check (agent API): health checks showed Damodaran *available* and the feeds *not_configured* with guidance.
Fetching `ctryprem24.xlsx` imported 3 observations published 2025-01-01, and a re-fetch was de-duplicated.
`betaIndia.xls` (published 2026-01-05) was imported but flagged, and the Beta page refused to adopt it for the
31-Mar-2025 valuation.

## Specification test cases (§17)
| ID | Test | Automated test | Result |
|---|---|---|---|
| CAPM-01 | Historical 10Y yield import: observation date, tenor, value, source | `test_capm01_02_risk_free_selection_and_missing`, `test_rf_selected_as_at_valuation_date` | Pass |
| CAPM-02 | Missing historical rate: no fabrication, exception shown | `test_capm01_02_…` (status `missing`, observation `None`) | Pass |
| CAPM-03 | Regression beta against an independent benchmark | `test_capm03_regression_matches_statsmodels` (β, α, R², SE and n match statsmodels OLS) | Pass |
| CAPM-04 | Peer unlevered beta | `test_capm04_unlever_and_capm05_relever`, `test_bottom_up_beta_peer_specific_inputs_and_exclusion` | Pass |
| CAPM-05 | Relevered beta uses the selected D/E and tax | same as CAPM-04 | Pass |
| CAPM-06 | Historical ERP periods aligned | `test_capm06_historical_erp_alignment` | Pass |
| CAPM-07 | Implied ERP method disclosed | `test_capm07_implied_erp_discloses_method` | Pass |
| CAPM-08 | Ke = Rf + β × ERP | `test_capm_fixture_from_spec` (10.9528%, shown as 10.95%) | Pass |
| CAPM-09 | Optional premiums only when approved | `test_capm09_premiums_only_when_approved_and_capm10_duplication`, `test_capm09_unapproved_premium_excluded` | Pass |
| CAPM-10 | Country-risk duplication flagged | `test_capm10_country_risk_duplication_flagged` | Pass |
| CAPM-11 | Pre-tax and post-tax Kd reconcile | `test_capm11_cost_of_debt_and_capm12_wacc` | Pass |
| CAPM-12 | WACC weights total 100% and WACC matches benchmark | same as CAPM-11 | Pass |
| CAPM-13 | Valuation date changed: inputs flagged for review | `test_capm13_valuation_date_change_flags_parameters` | Pass |
| CAPM-14 | Provider unavailable: graceful, with manual fallback | `test_capm14_provider_unavailable_graceful` | Pass |
| CAPM-15 | Beta changed: Ke, WACC and DCF recalculate | `test_capm15_16_beta_change_recalculates` | Pass |
| CAPM-16 | WACC changed: DCF and sensitivity recalculate | same as CAPM-15 | Pass |
| CAPM-17 | Source missing: cannot be approved | `test_capm17_no_source_cannot_be_approved` | Pass |
| CAPM-18 | Manual override records user, time and reason | `test_capm18_override_records_user_time_reason` | Pass |
| CAPM-19 | CAPM annexure matches the engine | `test_capm19_20_report_matches_engine_and_snapshot_preserved` (QC: DOCX and Excel against the engine) | Pass |
| CAPM-20 | Reopened issued assignment: snapshot preserved | same as CAPM-19 (live value changes, frozen value and reproduced DOCX do not) | Pass |

## Acceptance areas (§16)
| Area | Evidence |
|---|---|
| Document extraction | XLSX and PDF: 160 of 160 values match the reference dataset exactly, with file, sheet and cell or page references. Values need approval, and preparers cannot approve |
| Financial mapping | Canonical mapping; reconciliation checks pass on the demo |
| Historical analysis | Ratios are computed from approved data; formulas are documented |
| Forecasting | `test_forecast_roll_forwards_and_fcff` (hand calculation); blank drivers are rejected; edits are audited and reset approval |
| DCF | Year-end, mid-year, FCFE bridge, exit multiple and invalid g are each checked against hand calculations |
| Adjustments | Spec illustration: sequential 20% + 20% on 100 = 64, additive = 60, no default discount |
| Report generation | DOCX, PDF and XLSX are generated. QC confirms the Excel CAPM, WACC and DCF formulas reproduce engine values to 1e-12 |
| Audit trail | Overrides and approvals are recorded; issue requires the reviewer role and a full checklist |
| Failure handling | Bad files (wrong extension or signature, path traversal) are rejected; malformed imports are reported |
| UI | All 18 screens render without exceptions on the approved demo (`tests/test_ui_pages.py`) |
| Desktop packaging | `scripts\build_exe.bat` builds `dist\PRANYAValuAI\PRANYAValuAI.exe` (one-folder, about 337 MB, about 5.5 minutes on the test machine). Verified by launching the EXE headless, loading the demo, rendering the dashboard, CAPM, valuation, sensitivity and reports pages with no exceptions, and generating DOCX, PDF and XLSX inside the bundle |

## Defects found and fixed during testing
* The sensitivity grid rounded the base WACC to 6 decimals, so its centre cell differed from the base DCF by
  ₹0.0006 per share. Fixed by using exact grid values; caught by `test_end_to_end_demo_valuation`.
* Unit detection missed "in INR lakhs". The regex was widened to allow a currency word.

## Known limitations
OCR is not executed, `.xls` files are not parsed, the forecast is not a full three-statement model, and the
retriever is TF-IDF. See README → Known limitations.
