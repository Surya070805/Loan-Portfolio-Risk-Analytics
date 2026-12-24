# Incident Runbook & Weekly Findings Report

> **LendingClub Credit Intelligence & Underwriting CRM** — Operational triage playbook, real postmortems, and SQL-first debugging workflow for production reliability across **Node.js/PostgreSQL (Vercel + Neon)**, **Python ML/RAG (Hugging Face Spaces)**, and **Streamlit Cloud**.

---

## 1. Fast Triage Playbook (Start Here During an Incident)

| Symptom | First Check | SQL / Endpoint to Run |
|---------|-------------|-----------------------|
| CRM shows DB or ML offline | Check dependency payload & status codes | `GET /health` → inspect `dependencies.postgresql` & `dependencies.fastapi_ml` |
| Lead saved, no PD score / stuck in `NEW` | Scoring request timed out or threw 5xx | [postgres_incident_triage.sql](../sql/postgres_incident_triage.sql) **#2** (stuck leads) & **#6** (`ML_SCORE_FAILED` events) |
| Partner didn't receive webhook alert | Check delivery HTTP status & latency | [postgres_incident_triage.sql](../sql/postgres_incident_triage.sql) **#1** (24h failures) & **#4** (hourly error spike) |
| Slow scoring / cold-start latency spike | Compare p50/p95/p99 by day or module | [postgres_incident_triage.sql](../sql/postgres_incident_triage.sql) **#3** (PG) & [diagnostics.sql](../sql/diagnostics.sql) **#2, #4** (SQLite) |
| Wrong / ungrounded AI policy answer | Inspect grounding score & citations | [postgres_incident_triage.sql](../sql/postgres_incident_triage.sql) **#5** (PG) & [diagnostics.sql](../sql/diagnostics.sql) **#3** (SQLite) |
| Support ticket for a specific lead/user | Rebuild full end-to-end event timeline | [postgres_incident_triage.sql](../sql/postgres_incident_triage.sql) **#7** (`lead_events` + `webhook_deliveries` UNION) |

---

## 2. Documented Production Incidents & Fixes

### INC-001 — CRM UI Reported "FastAPI ML: offline" While Service Was Healthy (`d858ada`)
- **Symptom:** The CRM console header pill displayed `FastAPI ML: offline` even though `/health` returned HTTP 200 and ML scoring succeeded.
- **Root Cause:** In `crm_service/src/app.js`, `{ status: "up", ...mlCheck.value }` placed the object spread *after* `status: "up"`, so the upstream payload's `status: "ok"` overwrote `"up"`. The frontend in `crm_service/public/index.html` strictly checked `=== "up"`.
- **SQL Check:** Confirm leads were still being scored (`scored_at IS NOT NULL`) to separate a UI/status-contract bug from a real ML outage:
  ```sql
  SELECT COUNT(*) AS scored_last_1h, MAX(scored_at) AS last_scored_at
  FROM loan_leads
  WHERE scored_at >= NOW() - INTERVAL '1 hour';
  ```
- **Fix:** Reversed spread order to `{ ...mlCheck.value, status: "up" }` in `crm_service/src/app.js` and updated the UI check to accept `["up", "ok"]`.
- **Verification:** Commit `d858ada` deployed to Vercel; live `/health` and CRM UI badge both report online.

### INC-002 — Node.js CRM ↔ Hugging Face Spaces Protocol Mismatch (`6b47259`)
- **Symptom:** Direct `POST /predict`, `POST /policy-query`, and `POST /adverse-action` calls from Node.js failed when pointed at the Hugging Face Gradio Space URL (`*.hf.space`), leaving new leads unscored (`ML_SCORE_FAILED`).
- **Root Cause:** Hugging Face Gradio Spaces expose a two-step async SSE protocol (`/gradio_api/call/<fn>` → `event_id` → SSE stream), not plain synchronous REST routes.
- **SQL Check:** Isolated unscored leads via [postgres_incident_triage.sql](../sql/postgres_incident_triage.sql) **#2** and **#6** (`ML_SCORE_FAILED` in `lead_events`).
- **Fix:** Added `callGradioEndpoint()` inside [mlClient.js](../crm_service/src/services/mlClient.js) with URL detection (`.hf.space`), `AbortSignal.timeout`, SSE `data:` parsing, and explicit `502` error propagation.
- **Verification:** Live CRM lead creation now scores via XGBoost, routes stage automatically, and persists `ml_latency_ms` in Neon PostgreSQL.

### INC-003 — ZeroGPU / CUDA Init Failure on CPU-Only Spaces & Serverless Postgres (`5c9aba0`)
- **Symptom:** Deploying `all-MiniLM-L6-v2` + ChromaDB (`2,100` vectors) on CPU-only Hugging Face Spaces risked GPU quota errors, while Express needed to run cleanly on Vercel serverless without a long-lived HTTP listener.
- **Root Cause:** Default PyTorch CUDA probing conflicts with ZeroGPU/CPU containers; standard `app.listen()` servers aren't compatible with Vercel serverless function invocations.
- **Fix:**
  - Forced CPU-only PyTorch init (`CUDA_VISIBLE_DEVICES=""` and `torch.cuda.is_available = lambda: False`) so all `2,100` vectors load deterministically on CPU.
  - Added Vercel serverless Express entrypoint (`crm_service/api/index.js`) and `vercel.json` routing backed by Neon pooled PostgreSQL.
- **Verification:** Production `/health` reports `postgresql: up (neondb)`, `ml_ready: true`, `rag_status: ready`, and `chromadb_vectors: 2100`.

### INC-004 — Diagnostic Script Pointing to Wrong SQLite File Comment
- **Symptom:** Opening `sql/diagnostics.sql` in an editor SQL runner defaulted to `chroma_db/chroma.sqlite3` instead of `telemetry.db`, causing `no such table: audit_logs`.
- **Root Cause:** Stale header directive on line 1 (`-- database: ../lendingclub_credit_rag/chroma_db/chroma.sqlite3`).
- **Fix:** Updated line 1 of [diagnostics.sql](../sql/diagnostics.sql) to `-- database: ../lendingclub_credit_rag/telemetry.db` and added an in-app read-only SQL Diagnostics Explorer to `app_pages/system_audit_logs.py`.

---

## 3. Weekly Findings Summary (Snapshot: Dec 19–24, 2026)

Source: `lendingclub_credit_rag/telemetry.db` (`audit_logs`) & `crm_service` commit history.

| Metric | Current Value | Target | Status |
|---|---|---|---|
| Total logged inference events (local telemetry) | `5` (`3` ML, `2` RAG) | — | Healthy |
| Error count / Error rate | `0` (`0.0%`) | `< 1.0%` | Pass |
| Avg total latency | `475.54 ms` (ML `503.16 ms`, RAG `434.12 ms`) | `< 1,000 ms` | Pass |
| Max observed latency | `856.41 ms` (`underwriting_ml`) | `< 1,500 ms` | Pass |
| Avg RAG retrieval vs. generation | `430.51 ms` retrieval / `0.70 ms` offline gen | — | Expected (retrieval-bound) |
| Avg RAG grounding score | `87.22%` (`0.8722`) | `>= 60%` | Pass |
| Hallucination flags | `0` (`0.0%`) | `0%` | Pass |
| Avg predicted PD (logged runs) | `13.36%` | — | Nominal |

### Key Trends & Next Improvements
1. **RAG latency is 99.8% retrieval (`430.5 ms` vs `0.7 ms` offline synthesis):** Worth caching repeated queries or benchmarking `all-MiniLM-L6-v2` warm-query embeddings if traffic scales.
2. **Close the observability loop on `telemetry.db` vs. Neon PostgreSQL:** Local Streamlit telemetry lives in SQLite, while CRM traffic lives in Neon PostgreSQL. Next iteration can ship Streamlit inference logs directly to a shared Postgres table or centralize `request_id` correlation across both services.
3. **Add a tagged RAG regression set:** Capture real low-grounding / wrong-answer policy questions with expected citations and run them in `.github/workflows/ci.yml` on every prompt or retrieval change.
