# Architecture

## Components
| Package | Responsibility | Key modules |
|---|---|---|
| `frontend/` | Streamlit screens (18), presentation only | `common.py` (session, user, action wrapper), one file per screen |
| `services/` | Application layer: orchestration, approvals, audit, provenance | `valuation.py` (pipeline), `parameters.py`, `documents.py`, `financials.py`, `market.py`, `reporting.py`, `demo.py`, `core.py` |
| `financial_engine/` | Deterministic financial analysis | `taxonomy.py`, `analysis.py`, `forecast.py` |
| `valuation_engine/` | Deterministic valuation maths | `capm.py`, `dcf.py`, `market_approach.py`, `adjustments.py` |
| `market_data/` | Connector framework and manual import | `connectors.py`, `importers.py` |
| `document_engine/` | Validation, parsing and provenance | `parsers.py` |
| `ai_engine/` | Optional AI and review helpers | `providers.py`, `prompts.py` with `prompts/*.md`, `rag.py`, `review.py` |
| `report_engine/` | Report content model and renderers | `content.py`, `docx_renderer.py`, `pdf_renderer.py`, `xlsx_workbook.py`, `charts.py`, `fmt.py` |
| `database/` | ORM models, engine, migrations | `models.py`, `db.py`, `migrations/` |
| `config/` | Settings from the environment | `settings.py` |

## Data flow
```mermaid
flowchart LR
  U[Upload PDF/XLSX/CSV/DOCX] --> V[Validate + hash] --> P[Parse + map + source refs]
  P --> R{Approver review}
  R -->|approved| H[(historical_financials)]
  M[Market data import / connector] --> O[(market_observations / datasets)]
  O --> A[Adopt parameter + provenance] --> Q{Approve – source required}
  H --> F[Forecast drivers → FCFF/FCFE]
  Q --> K[CAPM → WACC]
  F --> D[DCF / multiples / NAV]
  K --> D --> X[Reconcile → DLOC/DLOM → conclusion]
  X --> S[Snapshot JSON] --> G[DOCX / PDF / XLSX + QC]
  G --> I{Issue – all approvals}
  I --> Z[(report_versions: frozen snapshot + hash)]
```
`services.valuation.build_model()` is the single source of truth. It always recomputes from stored inputs,
which covers CAPM-15/16. Reports are rendered **only** from the JSON snapshot of that model. Issued
versions keep their snapshot and SHA-256 hash, so reproduction never re-queries market data (CAPM-20).

## Database design (SQLite via SQLAlchemy)
users, clients, companies, assignments, documents, document_chunks, extracted_financials, financial_mappings,
historical_financials, normalisation_adjustments, forecast_assumptions, forecast_outputs, market_sources,
market_observations, market_datasets, market_series_points, peer_companies, capm_parameters, workings
(beta regression, bottom-up beta, CAPM, WACC and DCF workings), assignment_configs (capital structure, DCF,
multiples, NAV, discounts, reconciliation), report_versions, report_disclosures, approvals, audit_events,
application_settings and schema_version.

A parameter row is never edited in place. Adopting a new value supersedes the old row, so the full history
remains available.

## Controls built into the architecture
* **Approval gate**: approvals need the reviewer or admin role (`services.core.require_approver`).
* **Source gate**: a parameter cannot be approved without a source (CAPM-17), and an override needs a reason (CAPM-18).
* **Valuation-date gate**: risk-free selection never uses observations after the valuation date. Parameters dated
  after the valuation date raise high-severity exceptions, and changing the valuation date flags market
  parameters as `review_required` (CAPM-13).
* **Issue gate**: issue needs a complete checklist, a QC pass and an unchanged snapshot hash since generation.

## Deployment
* **Web**: `scripts\run_web.bat` starts `streamlit run app.py` on port 8501.
* **Desktop**: `main.py` starts the same app on a free local port and opens the browser. `desktop\pranyavaluai.spec`
  packages it with PyInstaller into a one-folder build, and the data folder is created next to the EXE.
* **Server / commercial**: point `PRANYA_DB_URL` at PostgreSQL, run behind an authenticating reverse proxy, and replace
  role switching with SSO-backed RBAC.
