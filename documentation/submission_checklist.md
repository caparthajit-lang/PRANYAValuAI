# ICAI AICA Level 2 capstone – submission checklist

Follow the current course and DLH instructions for naming, repository visibility, deadlines and file limits.
Do not claim ICAI approval, endorsement or publication until it has been formally confirmed.

| Item | Location / status |
|---|---|
| Project summary (problem, solution, users, innovation, outcomes) | To prepare: summarise README "What it does" plus this document |
| Source repository (no secrets or client data) | Project root; `.gitignore` excludes `.env`, `data/`, `*.db`, `dist/` |
| README | `README.md` |
| Architecture documentation | `documentation/architecture.md` |
| AI documentation | `documentation/ai_documentation.md` |
| Valuation methodology | `documentation/methodology.md` |
| Market-data documentation | `documentation/data_sources.md` |
| Test report | `documentation/test_report.md` plus `documentation/test_results.xml` (from `scripts\run_tests.bat`) |
| User manual | `documentation/user_manual.md` |
| Demo video | To record: follow the user manual with "Load demo – I will review & approve" |
| Screenshots | To capture from the running app (dashboard, CAPM, DCF, report builder, audit trail) |
| Sample outputs | Generate from Report builder (DOCX, PDF, XLSX in `data/outputs/<assignment>/v<n>/`) |
| Submission ZIP | Source + documentation + screenshots + test evidence; exclude `.venv`, `data`, `dist`, `build` |

## Definition of done (§25) – status
| Requirement | Status |
|---|---|
| Create assignment | Done |
| Upload and approve sample financial statements | Done (XLSX, PDF and TB extraction with approval) |
| Analyse historical data | Done |
| Build forecasts (base, upside, downside) | Done |
| Import and trace historical market data | Done (provenance, hashes, valuation-date flags) |
| Beta, ERP, CAPM, WACC | Done (regression, bottom-up, override; published, historical, implied ERP) |
| DCF valuation | Done (FCFF and FCFE) |
| Sensitivity analysis | Done |
| Adjustments | Done (DLOC/DLOM questionnaire, reconciliation) |
| DOCX, PDF and XLSX outputs | Done (with QC) |
| Reproduce approved snapshot | Done (frozen snapshot plus hash, reproduce button) |
| Web app launches reliably | Done (`run_web.bat`) |
| Desktop build documented | Done (`build_exe.bat`, `desktop/pranyavaluai.spec`) |
| Core automated tests pass | Done (56 of 56) |

## Commercial roadmap (phase 10 – after the capstone)
1. Authentication (SSO/OIDC) and role-based access, with maker-checker enforcement (preparer ≠ approver).
2. PostgreSQL, tenant separation, encrypted storage of uploads, and centralised backups.
3. Licensed market-data feeds (exchange, FBIL, index providers), with mapped and validated connectors.
4. OCR pipeline (Tesseract or a cloud OCR under a DPA), and a vector store (FAISS or Chroma) with local embeddings.
5. Full three-statement forecast integration and additional methods (CCM by transaction, option-based DLOM models).
6. Configurable report templates per purpose and jurisdiction, a template designer, and e-signature workflow.
7. Licensing, support processes, SOC 2 or ISO 27001 readiness, and a separate commercial-readiness review.
