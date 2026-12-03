# PRANYAValuAI – Company Valuation & Report Automation (v2.0 capstone)

AI-assisted company valuation, CAPM/WACC and automated valuation reporting, built as an ICAI AI CA Level 2
capstone. The architecture is designed to be hardened later for commercial use.

> **Professional decision-support tool.** Every valuation conclusion, assumption, disclosure and output
> needs review and approval by a qualified professional. The app does not replace the independent
> judgement, statutory duties or sign-off of a registered valuer. ICAI approval, endorsement or publication
> is not claimed.

## What it does

| Area | Capability |
|---|---|
| Assignments | Client and company master, valuation assignment (purpose, basis, premise, valuation and report dates, subject interest, framework, scope), status |
| Document intelligence | Upload of PDF, XLSX, CSV and DOCX with validation (extension, file signature, size, safe names) and SHA-256 hashing; classification; unit, period and audited-status detection; extraction with **file, sheet and cell or page references** and confidence scores; trial-balance aggregation |
| Financial mapping | Mapping to a canonical chart of accounts, with user mappings remembered. Nothing enters the model until an approver approves it. Manual entries need evidence. Reconciliation checks cover A = E + L, PBT, PAT and cash movement |
| Historical analysis | Derived lines, 18 ratios with their formulas, working-capital days, net debt, and normalisation adjustments with evidence and approval |
| Forecast | Driver-based base, upside and downside scenarios; PPE, NWC and debt roll-forwards; FCFF and FCFE; integrity checks; approval per scenario; audited edits |
| MarketData hub | A **working Damodaran connector** that discovers current and archived vintages and imports country ERP/CRP, historical returns and India or regional industry betas, with publication dates read from inside each file. An **authorised-feed adapter** for FBIL, RBI DBIE, Nifty, NSE and BSE handles licensed endpoints (CSV or JSON, field mapping, auth header, licence confirmation). Official manual-download exports are parsed natively. Health checks, retry, cache, timeouts and full provenance throughout. Data published after the valuation date is flagged and cannot be adopted |
| Beta | Regression beta (daily, weekly or monthly; raw and Blume-adjusted; R², standard error, t-statistic; warnings), bottom-up Hamada beta (peer-specific D/E and tax, mean or median, exclusions), and professional override with a reason |
| CAPM / ERP | Risk-free rate selected **as at the valuation date** and never fabricated. Published, historical (aligned arithmetic or geometric) and implied ERP. Optional premiums count only once approved. Country-risk double counting is detected |
| WACC | Pre-tax and post-tax Kd, target or market weights that reconcile to 100%, and consistency checks |
| Valuation | FCFF DCF at WACC and FCFE DCF at Ke; year-end or mid-year conventions; stub period; Gordon or exit-multiple terminal value; equity bridge; per-share value; EV/EBITDA, EV/Revenue and P/E; adjusted NAV |
| Adjustments | Structured DLOC/DLOM assessment with **no default percentages**, sequential or additive application, a reconciliation matrix with weights, and a reviewer-approved conclusion |
| Sensitivity | WACC × g, beta × ERP, and growth × margin, all recalculated live |
| AI review | A deterministic exception list (Prompts F and G logic), rule-based forecast and peer reviews (C and E), document search over local sources (RAG), and optional OpenAI/Gemini drafting from the Prompt A–J library, which is schema-validated and labelled as draft |
| Reporting | An editable DOCX (styles, header and footer, page numbers, TOC field, charts), a PDF (contents page and DRAFT watermark) and an XLSX working-paper workbook with **live Excel formulas** (CAPM, Kd, WACC, Hamada, DCF, DLOC/DLOM). A deterministic QC check (Prompt J) runs on each version, and issue is gated |
| Audit trail | Actor, timestamp, object, field, old and new value, reason, source and approval for every change. **Issued snapshots are frozen and reproducible** |

## Quick start (Windows)

```bat
scripts\install.bat        :: creates .venv, installs requirements, copies .env.example -> .env
scripts\run_web.bat        :: http://localhost:8501
scripts\run_desktop.bat    :: desktop launcher (local server + browser window)
scripts\run_tests.bat      :: pytest suite + JUnit XML in documentation\
scripts\build_exe.bat      :: PyInstaller build -> dist\PRANYAValuAI\PRANYAValuAI.exe
```

Prerequisites: Windows 10/11, Python 3.11 or later (tested on 3.12.10). No API keys are required.

### Demonstration in 2 minutes
1. Open **Assignments**, then choose **Load demo – scripted approvals**. Or choose *I will review & approve* to
   walk through every approval yourself.
2. Visit **CAPM / ERP → WACC → Valuation models → Adjustments → Sensitivity**.
3. Open **Report builder → Generate**, then **Versions & issue**: download the DOCX, PDF and XLSX, check QC, and issue.
4. Change beta on **Beta analysis**. The live model recalculates, but the issued snapshot stays frozen
   (**Reproduce from frozen snapshot**).

The demo company, *Demo Precision Components Private Limited*, is **fictitious**. Every file in
`sample_data/` is synthetic and labelled NOT LIVE. You can regenerate them with `python scripts/generate_sample_data.py`.

## Configuration
Copy `.env.example` to `.env`. Every setting is optional:
* `PRANYA_AI_PROVIDER=openai|gemini` with `OPENAI_API_KEY` and `OPENAI_MODEL`, or `GEMINI_API_KEY` and `GEMINI_MODEL`. AI also
  stays off until **Settings → Authorise sending approved assignment data** is switched on.
* Connector endpoints (`PRANYA_FBIL_ENDPOINT` and the others) should be set **only** for authorised or licensed access. Without
  them the manual import workflow is used.
* `PRANYA_DATA_DIR` and `PRANYA_DB_URL` set the storage location (SQLite by default, portable to PostgreSQL).

## Architecture (summary)
```
Streamlit UI (frontend/*)  ──►  services/ (application layer: audit, approvals, provenance, pipeline)
                                   │
   ┌───────────────┬───────────────┼────────────────┬───────────────┬──────────────┐
document_engine  financial_engine  valuation_engine  market_data     ai_engine     report_engine
 (parsers)       (taxonomy,        (CAPM/WACC, DCF,  (connectors,    (providers,   (content model →
                  analysis,         multiples, NAV,   importers)      prompts, RAG,  DOCX / PDF / XLSX,
                  forecast)         DLOC/DLOM)                        reviews)       charts, QC)
                                   │
                          database/ (SQLAlchemy models, SQLite)
```
Web and desktop launchers share the same services and database. For more detail see
[documentation/architecture.md](documentation/architecture.md).

## Methodology formulas
* Regression beta = Cov(Ri, Rm) / Var(Rm); Blume-adjusted = ⅔·β + ⅓
* Unlevered β = βL / [1 + (1 − t)·D/E]; relevered β = βU × [1 + (1 − t)·D/E]
* Ke = Rf + β × ERP (+ CRP + size + company-specific premiums, only if approved)
* Kd(post-tax) = Kd × (1 − t); WACC = E/(D+E)·Ke + D/(D+E)·Kd·(1 − t)
* FCFF = EBIT(1 − t) + D&A − Capex − ΔNWC; FCFE = FCFF − Interest(1 − t) + Net borrowing
* Gordon TV = CFₙ(1 + g)/(r − g) (blocked when g ≥ r); equity = EV + cash + non-operating assets − debt − debt-like items − NCI

Full notes: [documentation/methodology.md](documentation/methodology.md).

## Testing
`scripts\run_tests.bat` runs **72 tests** (set `PRANYA_NETWORK_TESTS=1` to include the live Damodaran test). They cover connector parsers and the feed adapter against a local HTTP server, engine benchmarks (including an independent statsmodels
regression and the §C CAPM fixture 6.75% + 0.79 × 5.32% = 10.9528%), all 20 CAPM test cases, extraction accuracy
against the reference dataset, end-to-end workflow, report-versus-engine QC, snapshot reproducibility, and a
headless render of all 18 screens. See [documentation/test_report.md](documentation/test_report.md).

## Documentation
| Document | Content |
|---|---|
| [architecture.md](documentation/architecture.md) | Components, data flow, database design, deployment |
| [user_manual.md](documentation/user_manual.md) | Step-by-step demonstration workflow |
| [methodology.md](documentation/methodology.md) | Financial model, beta, ERP, CAPM, WACC, DCF, adjustments, limitations |
| [data_sources.md](documentation/data_sources.md) | Market-data source register, access methods, licence caveats, provenance |
| [ai_documentation.md](documentation/ai_documentation.md) | Providers, prompts A–J, RAG, guardrails, human review |
| [security_privacy.md](documentation/security_privacy.md) | Secrets, uploads, AI data handling, backup and restore |
| [test_report.md](documentation/test_report.md) | Test cases, expected and actual results |
| [submission_checklist.md](documentation/submission_checklist.md) | ICAI capstone package checklist and commercial roadmap |

## Known limitations
* OCR for scanned PDFs is detected and reported but not executed; install Tesseract and pytesseract as a future extension,
  or enter values manually with evidence.
* `.xls` (legacy Excel) files are stored but not parsed; convert them to `.xlsx`.
* Forecast integration is partial: PPE, NWC and debt roll-forwards are covered, but there is no full three-statement balance-sheet forecast.
* The retriever uses local TF-IDF. FAISS or Chroma with embeddings sits behind the same interface as a future extension.
* The FBIL, RBI, Nifty, NSE and BSE feeds need an endpoint you are licensed or authorised to use. Their public
  websites are not scraped. Without a licensed endpoint, use their official download files, which the importer
  reads natively. The Damodaran connector works without any configuration.
* The capstone runs in single-workstation mode with role switching. Authenticated RBAC is on the commercial roadmap.

## Licences and third-party packages
Python dependencies are listed in `requirements.txt`: Streamlit, pandas, NumPy, SciPy, statsmodels, Plotly,
openpyxl, python-docx, ReportLab, pypdf, SQLAlchemy, python-dotenv, matplotlib and pytest, all under permissive
open-source licences (Apache-2.0, BSD, MIT or similar). Check market-data licences with each provider. AI providers are
governed by their own terms.

## Versioning and contribution
Semantic versioning (`config/settings.py → APP_VERSION`). Contributions must keep every financial calculation deterministic and
covered by tests, and must not commit secrets or client data.
