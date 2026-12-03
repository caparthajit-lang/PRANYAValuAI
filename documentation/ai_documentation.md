# AI documentation – providers, prompts, retrieval, guardrails

## Design principle
AI assists with extraction review, research, review and drafting. **It never performs or changes financial
calculations.** Every number in the model and the reports comes from the deterministic engine, so the
application is fully usable with `PRANYA_AI_PROVIDER=none`.

## Providers
`ai_engine/providers.py` defines one abstract provider with REST implementations for OpenAI (chat completions in JSON
mode) and Gemini (`generateContent` with a JSON MIME type). Both run at temperature 0, with a timeout, and take keys
and models from environment variables only. Any network or HTTP failure raises `ProviderError`, which is shown as a
message and never crashes the app.

## Prompt library (A–J)
These are stored verbatim from the master specification in `ai_engine/prompts/*.md`. A global guardrail suffix
adds: use only the supplied data, never invent values, sources or compliance claims, keep numbers exact, mark gaps
`[REVIEW REQUIRED]`, and return JSON only.

| Code | Purpose | Deterministic counterpart in this build |
|---|---|---|
| A | Document extraction | `document_engine/parsers.py` (rule-based extraction with references) |
| B | Financial analysis | `financial_engine/analysis.py` |
| C | Forecast review | `ai_engine/review.forecast_review` |
| D | CAPM parameter research | MarketData hub selection as at the valuation date |
| E | Beta peer review | `ai_engine/review.peer_review` |
| F | Market data consistency | exceptions in `services/valuation.build_model` |
| G | Valuation risk review | exceptions in `services/valuation.build_model` |
| H | Report drafting | `report_engine/content.py` from the snapshot, plus narratives written by the user |
| I | Executive summary | `ai_engine/review.template_executive_summary` |
| J | Quality control | `services/reporting.quality_check` (DOCX and XLSX against the engine) |

## Guardrails
1. **Consent**: AI calls need a configured provider **and** the Settings toggle that authorises external processing (off by default).
2. **Data minimisation**: only the approved dataset shown on screen is sent. Uploaded confidential documents are never sent.
3. **Schema validation**: output must be JSON with the required keys, or it is rejected.
4. **Number check**: `numbers_preserved()` lists any numbers in an AI draft that are not in the supplied data.
5. **Labelling**: outputs are marked "AI DRAFT – suggestion only" and saved only as *draft* narratives
   (origin `ai_draft`). Text containing `[REVIEW REQUIRED]` cannot be approved.
6. **No model writes**: AI output is never written into parameters, forecasts or valuation configuration.

## Retrieval (RAG)
Document text is chunked into pieces of up to 1,500 characters, each tagged with its sheet or page reference, and
stored per assignment, so retrieval uses only that assignment's authorised documents. Search is local TF-IDF cosine
similarity in NumPy, and every hit shows its document and page or sheet reference. A FAISS or Chroma vector store
with local embeddings is a future extension behind the same `rag.search()` interface.

## Human-in-the-loop
Extracted figures, peers, beta, ERP, premiums, forecasts, discount rates, adjustments, narratives and the final
conclusion each need explicit approval by a reviewer or admin. Every approval is recorded in `approvals` and `audit_events`.
