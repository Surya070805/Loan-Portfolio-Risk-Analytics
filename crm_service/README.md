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
| `POST` | `/api/leads/:id/ecoa` | Generate/refresh CFPB Reg B adverse action notice |
| `POST` | `/api/policy/query` | Run Hybrid RAG query via FastAPI and log to `policy_checks` |
| `GET` | `/api/webhooks` | List registered webhook subscriptions |
| `POST` | `/api/webhooks` | Register a new webhook subscription |
| `DELETE` | `/api/webhooks/:id` | Delete a webhook subscription |
| `GET` | `/api/webhooks/deliveries` | View signed webhook delivery logs |

## Quick Start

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
