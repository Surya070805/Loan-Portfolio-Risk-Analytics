# LendingClub Underwriting CRM Service (Node.js + Express + PostgreSQL)

A production-style **Node.js + Express + PostgreSQL** CRM, workflow, and signed webhook engine that integrates directly with the Python **FastAPI** ML & Hybrid RAG service (`../api.py`).

Your existing **Streamlit Cloud deployment (`app.py`) is completely unaffected** by this folder.

## Architecture

```text
Browser / Client / Webhook Receiver
        │
        ▼
Node.js + Express CRM (port 4000)  ──►  PostgreSQL 16 (leads, events, webhooks, policy_checks)
        │
        ├── POST /predict          ──►  Python FastAPI (port 8000): XGBoost PD Scoring
        ├── POST /policy-query     ──►  Python FastAPI (port 8000): ChromaDB + BM25 Hybrid RAG
        ├── POST /adverse-action   ──►  Python FastAPI (port 8000): CFPB Reg B Form C-1
        └── HMAC-SHA256 Webhooks   ──►  Outbound CRM / WhatsApp / Slack / Alert Receivers
```

## Key Features
- **Normalized PostgreSQL schema** (`db/schema.sql`): `loan_leads`, `lead_events` (immutable audit timeline), `webhooks`, `webhook_deliveries`, and `policy_checks`.
- **Event-driven signed webhooks**: Every outbound webhook (`lead.scored`, `lead.declined`, `lead.stage_changed`) is signed with **HMAC-SHA256** (`X-Signature-256`) and logged with latency & HTTP status.
- **Automated underwriting workflow**: Creating a lead automatically scores it via FastAPI, routes it to `APPROVED` / `MANUAL_REVIEW` / `DECLINED`, and generates a CFPB Reg B notice for declines.
- **Production hardening**: `helmet`, `cors`, `express-rate-limit`, `zod` request validation, `pino` structured logging, and graceful shutdown (`SIGINT`/`SIGTERM`).
- **Built-in interactive CRM console**: Served at `http://localhost:4000`.

## API Endpoints

| Method | Route | Description |
|--------|-------|-------------|
| `GET` | `/health` | Live dependency check (PostgreSQL + FastAPI ML) |
| `GET` | `/api/leads/stats` | PostgreSQL-aggregated KPIs (counts, volume, avg PD, avg FICO) |
| `GET` | `/api/leads` | List/filter leads by `stage`, `risk_grade`, `search` |
| `POST` | `/api/leads` | Create lead → auto-score via FastAPI → auto-route → dispatch webhooks |
| `GET` | `/api/leads/:id` | Lead details + immutable `lead_events` audit timeline |
| `PATCH` | `/api/leads/:id/stage` | Update CRM stage/assigned agent + emit webhook |
| `POST` | `/api/leads/:id/notes` | Log analyst call / follow-up note |
| `POST` | `/api/leads/:id/rescore` | Re-run XGBoost underwriting |
| `POST` | `/api/leads/:id/review` | Resolve a current manual review and record the analyst finding |
| `POST` | `/api/leads/:id/ecoa` | Generate/refresh CFPB Reg B adverse action notice |
| `POST` | `/api/policy/query` | Run Hybrid RAG query via FastAPI and log to `policy_checks` |
| `GET` | `/api/webhooks` | List registered webhook subscriptions |
| `POST` | `/api/webhooks` | Register a new webhook subscription |
| `DELETE` | `/api/webhooks/:id` | Delete a webhook subscription |
| `GET` | `/api/webhooks/deliveries` | View signed webhook delivery logs |

## Manual review and model comparison

Open **Review queue** in the console to see cases in review, oldest first. The local
FastAPI scorer evaluates the packaged XGBoost champion and an unweighted logistic
challenger against the same policy. Disagreement moves the application to manual
review. If the challenger is unavailable, the existing champion policy applies.
The queue shows both recommendations and raw model scores when they are available.

Risk managers and admins can resolve a case with a final stage, a structured
finding and a note. The review checks the scoring request to catch a stale case.
Scoring and reviewer findings appear as events in the lead timeline. The existing
Gradio backend can still supply its original prediction fields. It must return the
new comparison fields to support disagreement routing.

The logistic challenger uses the 60,000 funded rows in the benchmark's approved
2015–2016 split, with unweighted logistic regression and the packaged preprocessor.
Its coefficient artifact includes that preprocessor's fingerprint. Regenerate the
challenger alongside any change to the packaged preprocessor.

## Offline swap analysis and reject inference

From the repository root in the existing MLflow environment, run the experiment
against the verified rejected CSV and accepted-data Gold Parquet.

```powershell
$env:PYTHONIOENCODING = 'utf-8'
& ./.mlflow-local/venv/Scripts/python.exe -m lendingclub_credit_rag.reject_inference --rejected '../Finance_Dataset.csv/rejected_2007_to_2018Q4.csv' --tracking-uri 'http://127.0.0.1:5050'
```

The **lendingclub-reject-inference** experiment stores a coverage and metrics report,
the support table, and the approve/review/decline swap matrix. The swap matrix
replays benchmark fits on the same funded holdout. The CRM uses its packaged
models. Rejected records contribute amount and DTI frequencies from training
vintages. Known repayment outcomes come from funded loans, and 2017 Brier score
selects the weight cap before 2018 evaluation.

## Quick Start

### Stage 0 intake and review

Open `/apply` for direct applications, broker uploads, and status tracking. Point
`HF_API_URL` at the FastAPI service that exposes `POST /score`. Locally it can
point to `http://127.0.0.1:8000`. Set `HF_TOKEN` for a private Hugging Face
Space. Use the CRM's `DATABASE_URL` for the existing Neon database and run
`npm run migrate` from `crm_service`. Migration 004 creates the intake table
and indexes. The legacy CRM continues to use its existing lead tables.

Run `streamlit run app.py` from the repository root with `CRM_API_URL` set to
the CRM origin, then open **Intake Review**. Enter a risk-manager or admin
bearer token issued with the CRM's configured `AUTH_SECRET`. The queue requires
an authenticated reviewer and rejects tokens from the public demo-token route.
Resolving an application updates the record that the borrower can refresh
using the same application ID.

Broker uploads accept up to ten CSV or JSON applications and show a result for
each row. Rows count individually toward the shared limit of five submissions
in 60 seconds per IP or session. Use synthetic application details when
demonstrating the portal.

### Option 1: Docker Compose (recommended)
From the repository root:
```bash
docker compose up --build
```
- CRM Console & API: `http://localhost:4000`
- FastAPI Docs: `http://localhost:8000/docs`
- PostgreSQL: `localhost:5432`

### Option 2: Local Node.js
```bash
cd crm_service
cp .env.example .env
npm install
npm run dev
```

### Run Tests
```bash
cd crm_service
npm test
```
