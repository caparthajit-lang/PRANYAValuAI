# User manual – demonstration workflow

Start the app with `scripts\run_web.bat`. Navigation runs down the left sidebar, and the **Active assignment**
selector sits at the top of it.

## 0. Roles
**Settings → Act as** switches between *Demo Valuer (admin)*, *Valuation Analyst (preparer)* and
*Engagement Reviewer (reviewer)*. Preparers can enter data but cannot approve it.

## 1. Create the engagement
* **Clients & companies**: add a client, then a company with its share count and face value.
* **Assignments**: create the assignment with purpose, basis and premise, valuation and report dates, subject
  interest, currency, model unit (for example INR lakhs), framework, intended users, scope and valuer.
  *Shortcut:* **Load demo – I will review & approve** loads all the synthetic data and leaves every approval to you.

## 2. Documents and mapping
* **Document centre**: upload statements (XLSX, PDF, CSV or DOCX). Check the detected class, unit and periods, and
  review the extracted values with their file, sheet and cell or page references.
* **Financial mapping → Review extracted values**: confirm the document unit, correct any mappings (the dropdown
  uses the canonical taxonomy), tick the rows to approve, and click **Save mappings and approve**.
  Check **Approved model data → Reconciliation checks**: all should pass.
* Add any missing values under **Manual entry**, with an evidence reference.

## 3. Historical analysis and forecast
* **Historical analysis**: review the ratios. Under **Normalisation**, add one-off items with a reason and
  evidence, then approve them. The demo uses a FY2024 legal settlement of 60.
* **Forecast model**: import or edit the drivers for each scenario, give a reason for any change, and **Approve**
  each scenario. All integrity checks should pass.

## 4. Market data and cost of capital
* **MarketData hub**: run the connector health checks (they show *not_configured* without authorised endpoints),
  then import observations, time series and peers. Observations dated after the valuation date are flagged.
* **Beta analysis**: use *Bottom-up* (median of included peers, relevered at the subject's D/E), *Regression*
  (stock against index, frequency, lookback) or *Override* (needs a reason). **Adopt** the beta you want.
* **CAPM / ERP**: adopt the risk-free rate (the latest observation on or before the valuation date) and an ERP
  (published, historical or implied). Add optional premiums only with justification. Then, under **Cost of equity &
  approvals**, approve each parameter. A parameter without a source cannot be approved.
* **WACC**: adopt the cost of debt and tax rate, then save and **approve** the capital structure.

## 5. Valuation, adjustments and sensitivity
* **Valuation models**: set the DCF scenario, convention, terminal growth and bridge items, then **Approve**.
  Review the FCFF and FCFE results, the multiples (choose a statistic or an override) and the NAV.
* **Adjustments & conclusion**: answer the DLOC/DLOM questionnaire, enter rates with a rationale (both start at 0%),
  and approve. Set the method weights so they total 100%, give the rationale, and **approve the reconciliation**.
* **Sensitivity**: review the WACC × g, beta × ERP and growth × margin grids.

## 6. Review and report
* **AI review**: clear the high-severity exceptions, read the rule-based forecast and peer reviews, and search the
  source documents. Optional AI drafting is available if it is configured and authorised.
* **Report builder → Narrative sections**: write and approve the company background, industry overview,
  information relied upon, limitations and independence statements.
* **Generate** a draft. Under **Versions & issue**, download the DOCX, PDF and XLSX, check that every QC row
  passes, and click **Issue this version** (reviewer or admin only). Issue is blocked until every checklist item is
  complete, and also if any input has changed since the draft was generated.
* **Reproduce from frozen snapshot** re-renders an issued version without recalculating anything.

## 7. Audit trail
**Audit trail** lists every change, with filters and CSV export, along with every approval decision.
