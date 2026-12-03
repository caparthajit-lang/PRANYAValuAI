# Sample data – SYNTHETIC, NOT LIVE

Every file here is fictitious and was generated deterministically by `scripts/generate_sample_data.py`
(seeded random numbers). None of it represents a real company, a real market quote or a published dataset.

| File | Content |
|---|---|
| `demo_financial_statements.xlsx` / `.pdf` | 5-year (FY2021–FY2025) audited-style P&L, balance sheet and cash flow of *Demo Precision Components Private Limited*, in INR lakhs |
| `demo_trial_balance_FY2025.csv` | Ledger-level trial balance (P&L groups) |
| `demo_forecast_drivers.csv` | Base, upside and downside drivers for 5 years |
| `market_observations_demo.csv` | Daily 10Y G-Sec yields (31-Mar-2025 is deliberately missing), published ERP observations (including one published after the valuation date), CRP, and AA borrowing cost |
| `demo_equity_index_tri_daily.csv`, `demo_listed_comparable_prices_daily.csv` | Daily index TRI and comparable stock prices (true beta ≈ 0.95) |
| `demo_annual_market_total_returns.csv`, `demo_annual_risk_free_returns.csv` | Annual series for historical ERP (deliberately misaligned years) |
| `peer_companies_demo.csv` | Seven fictitious peers with beta, capital structure and financials; one outlier excluded |
| `_reference_financials_canonical.csv` | Canonical reference values used by the extraction tests |
