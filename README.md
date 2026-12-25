# LendingClub Credit Intelligence & Underwriting Platform

[![Credit Intelligence Platform CI](https://github.com/Surya070805/Loan-Portfolio-Risk-Analytics/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Surya070805/Loan-Portfolio-Risk-Analytics/actions/workflows/ci.yml)

> End-to-end **Polyglot Production Platform** combining **Data Engineering**, **Enterprise BI (Power BI / Fabric)**, **Leakage-Free Credit Risk ML**, **Hybrid Regulatory RAG**, and a **Node.js + PostgreSQL Underwriting CRM** across **2,260,668 SEC LendingClub loans ($34.00B)**.

---

## Live Deployments (Try It in 30 Seconds)

| Service | Live Link | What It Does & How to Use It | Stack |
|---------|-----------|------------------------------|-------|
| **Underwriting CRM Console** | [**loan-portfolio-risk-analytics.vercel.app**](https://loan-portfolio-risk-analytics.vercel.app) | Full-stack loan intake CRM & workflow tracker. Click **Prime**, **Review**, or **High risk** → submit to persist in **Neon PostgreSQL**, run live XGBoost PD scoring, auto-route stage, and register **HMAC-SHA256 webhooks**. | Node.js, Express, Neon PostgreSQL, Vercel |
| **System Health Check** | [**`/health`**](https://loan-portfolio-risk-analytics.vercel.app/health) | Live dependency check confirming PostgreSQL (`neondb`), XGBoost ML (`ml_ready: true`), and Hybrid RAG (`chromadb_vectors: 2100`). | Express + PostgreSQL + HF Spaces |
| **Streamlit Credit Intelligence Hub** | [**lendingclub-credit-intelligence.streamlit.app**](https://lendingclub-credit-intelligence.streamlit.app/) | Interactive executive analytics, portfolio charts (A–G grades), underwriting simulator, Hybrid SEC/CFPB Policy RAG (offline mode works with zero API keys), CFPB Reg B Form C-1 notice generator, and SQLite audit logs. | Python, Streamlit, XGBoost, ChromaDB |
| **ML & Hybrid RAG Backend** | [**23f2003050-lendingclub-ml-api.hf.space**](https://23f2003050-lendingclub-ml-api.hf.space) | CPU-backed inference service exposing XGBoost PD scoring, Hybrid RAG policy search, and ECOA adverse action generation via Gradio API. | Python, FastAPI, XGBoost, ChromaDB, HF Spaces |

> **Tip for Reviewers:** Both apps run completely without API keys or login. On the **CRM**, try creating a lead with any preset to watch real-time scoring and persistence. On **Streamlit**, keep **Offline local synthesis** selected to query SEC filings immediately.

---

## Quick Navigation

- [Live Deployments](#live-deployments-try-it-in-30-seconds)
- [At a Glance (Recruiter Summary)](#at-a-glance-recruiter-summary)
- [System Architecture](#system-architecture)
- [Core Engineering Pillars](#core-engineering-pillars)
- [Key Technical Challenges Solved](#key-technical-challenges-solved)
- [Technology Stack](#technology-stack)
- [API & CRM Endpoints](#api--crm-endpoints)
- [Repository Structure](#repository-structure)
- [Incident Runbook & SQL Triage](#incident-runbook--sql-triage)
- [Production Hardening, Architecture & Product Docs](#production-hardening-architecture--product-docs)
- [Quick Start (Run Locally or with Docker)](#quick-start-run-locally-or-with-docker)
- [Testing & Verification](#testing--verification)

---

## At a Glance (Recruiter Summary)

- **Scale:** Complete **2,260,668 funded loans ($34.00B)** (2007–2018) + **27.65M rejected applications** analyzed for reject inference.
- **Data Engineering:** Streaming **MinIO S3 + DuckDB** medallion ETL cutting raw CSV footprint from `1.8 GB` to `41.8 MB` Parquet with **sub-second (`0.85s`)** vectorized SQL scans.
- **ML & AI:** Leakage-free **XGBoost PD engine** (~56 ms inference) + **Hybrid RAG** (ChromaDB `2,100` vectors + BM25 Reciprocal Rank Fusion, `Recall@4 = 100%`, `MRR@4 = 0.850`).
- **Full-Stack Backend:** Production-style **Node.js + Express + PostgreSQL (Neon)** microservice with normalized relational schema, immutable audit events, Zod validation, rate limiting, and **HMAC-SHA256 signed webhooks**.
- **Compliance:** Automated **CFPB Regulation B (ECOA) Model Form C-1** adverse action notices with Pydantic-validated policy cross-verification.

---

## System Architecture

```mermaid
flowchart TD
    subgraph User["Users & External Systems"]
        UI_CRM["CRM Console (Vercel)<br/>loan-portfolio-risk-analytics.vercel.app"]
        UI_ST["BI & RAG Hub (Streamlit Cloud)<br/>lendingclub-credit-intelligence.streamlit.app"]
        WH["Webhook Receivers<br/>(HMAC-SHA256 Signed Alerts)"]
    end

    subgraph NodeCRM["Node.js + Express CRM Service (crm_service/)"]
        API_NODE["Express REST API + Zod + Helmet + Rate Limit"]
        PG[("Neon PostgreSQL<br/>loan_leads, lead_events,<br/>webhooks, policy_checks")]
    end

    subgraph PyML["Python ML & Hybrid RAG Engine (api.py / HF Spaces)"]
        XGB["Calibrated XGBoost PD Engine<br/>(Application-Time Features Only)"]
        RAG["Hybrid Regulatory RAG<br/>(ChromaDB 2,100 Vectors + BM25 RRF)"]
        ECOA["CFPB Reg B Form C-1 Generator"]
    end

    subgraph Lakehouse["Offline Data Engineering & Enterprise BI"]
        RAW["MinIO S3 Bronze<br/>2.26M Funded + 27.65M Rejected"]
        DUCK["DuckDB SIMD ETL → ZSTD Parquet<br/>(41.8 MB Star Schema)"]
        BI["Power BI (PBIP/TMDL/DAX)<br/>& Microsoft Fabric Direct Lake"]
    end

    UI_CRM --> API_NODE
    API_NODE --> PG
    API_NODE --> XGB & RAG & ECOA
    API_NODE --> WH
    UI_ST --> XGB & RAG & ECOA
    RAW --> DUCK --> BI
    RAW --> XGB
```

---

## Core Engineering Pillars

### 1. Node.js + PostgreSQL Underwriting CRM (`crm_service/`)
- **Polyglot separation of concerns:** Node.js/Express owns CRM state, workflows, audit logs, and webhooks; Python/FastAPI handles ML & RAG inference.
- **Normalized PostgreSQL schema** (`crm_service/db/schema.sql`): `loan_leads`, `lead_events` (immutable audit timeline), `webhooks`, `webhook_deliveries`, and `policy_checks`.
- **Event-driven signed webhooks:** Every `lead.scored`, `lead.declined`, and `lead.stage_changed` event is signed with **HMAC-SHA256** (`X-Signature-256`) and logged with latency and HTTP status.
- **Production hardening:** `helmet`, `cors`, `express-rate-limit`, `zod` validation, `pino` structured logging, graceful shutdown, and Vercel serverless support (`crm_service/api/index.js`).

### 2. Full Portfolio Data Engineering (`etl/`)
- **Complete SEC Reconciliation:** Reconciles **100% of all 2,260,668 originated loans** across two lifecycle eras:
  - **2007–2014 Foundation & GFC Vintage:** `466,345` loans ($6.66B funded, 100% matured outcomes).
  - **2015–2018 Modern Institutional Era:** `1,794,323` loans ($27.34B funded, `is_matured` seasoning flag).
- **Local Lakehouse:** Streams multi-GB CSVs from MinIO S3 via DuckDB HTTPFS into compressed Star Schema Parquet (`vw_loans`, `dim_date`, `dim_grade`, `dim_purpose`, `dim_geography`).

### 3. Enterprise BI & Fabric Semantic Models (`.pbip` / PBIR / TMDL)
- **Three parallel BI pipelines** in Power BI Developer Mode (`TMDL` + `PBIR`):
  - [Finance Dash Board (2007-2014 Vintage).pbip](Finance%20Dash%20Board%20(2007-2014%20Vintage).pbip) — Historical GFC/IPO vintage analytics.
  - [Finance Dash Board (Lakehouse).pbip](Finance%20Dash%20Board%20(Lakehouse).pbip) — Connected to Microsoft Fabric `lh_lending_club` alongside Direct Lake benchmarking.
  - [Finance Dash Board.pbip](Finance%20Dash%20Board.pbip) — Local ZSTD Gold Parquet analytics model with **22 DAX measures**.

### 4. Leakage-Free Credit Risk Modeling (`notebooks/`, `lendingclub_credit_rag/`)
- Predicts **Probability of Default (PD)** strictly using **application-time features** (`fico_score`, `dti`, `annual_inc`, `revol_bal`, `revol_util`, `loan_amnt`, `term`, `emp_length`, `home_ownership`, `purpose`, `verification_status`) — zero post-origination leakage (`recoveries`, `total_pymnt`).
- Outputs Basel-aligned Credit Grades (`A`–`G`), automated approval/review/decline routing, and top quantitative risk drivers.

### 5. Hybrid Regulatory RAG & CFPB Reg B Compliance (`lendingclub_credit_rag/`, `app.py`)
- **Primary Filing Corpus (`2,100` chunks):** Indexed from 5 real regulatory sources:
  1. LendingClub 2009 SEC Prospectus (Form 424B3)
  2. LendingClub 2017 Annual Report (Form 10-K)
  3. LendingClub 2019 Credit & Collection Policy (Exhibit 10.1)
  4. LendingClub 2024–2025 Annual Report (Form 10-K, post-Radius Bank acquisition)
  5. CFPB Regulation B / Equal Credit Opportunity Act (12 C.F.R. Part 1002)
- **Hybrid Retrieval + RRF:** Fuses **ChromaDB** dense cosine similarity (`all-MiniLM-L6-v2`, 384-d) with **BM25** lexical scoring via Reciprocal Rank Fusion (`Recall@4 = 100%`, `MRR@4 = 0.850`).
- **Pydantic Data Contracts & Grounding Audit:** Cross-checks claims against reconciled portfolio stats (`portfolio_stats.json`) and generates downloadable CFPB **Model Form C-1** notices.

---

## Key Technical Challenges Solved

1. **Data Reconciliation (~1.05M filtered subset → 2.26M full SEC dataset):** Replaced brittle SQL imports with streaming MinIO + DuckDB ETL, separating matured 2007–2014 vintage loans from 2015–2018 modern loans with automated reconciliation verification (`etl/verify_reconciliation.py`).
2. **Semantic Model & Connection Mismatches:** Standardized Power BI models across SQL Server Express, local Parquet, and Microsoft Fabric Lakehouse (`Direct Lake`) using a unified Star Schema in **PBIP/TMDL** with consistent DAX measures.
3. **Reject Inference & Post-Origination Leakage:** Addressed selection bias using the **27.65M rejected applications** in the modeling notebook and strictly removed post-origination leakage features.
4. **Cloud Deployment Constraints (ZeroGPU + Serverless):** Adapted the Node.js CRM for **Vercel serverless + Neon pooled PostgreSQL**, isolated Python ML/RAG on Hugging Face Spaces using native Gradio CPU endpoints, and forced CPU-only PyTorch init (`CUDA_VISIBLE_DEVICES=""` + `torch.cuda.is_available = lambda: False`) so all 2,100 ChromaDB vectors load reliably with zero GPU quota errors.

---

## Technology Stack

| Layer | Technologies |
|-------|--------------|
| **Frontend / UI** | Streamlit (`1.63`), HTML/CSS/JS CRM Console |
| **Backend Services** | Node.js, Express, FastAPI, Uvicorn, Gradio API |
| **Databases & Storage** | PostgreSQL (Neon), DuckDB, ChromaDB (Vector DB), SQLite, SQL Server, MinIO (S3), Parquet |
| **ML & AI / RAG** | XGBoost, Scikit-learn, Sentence-Transformers (`all-MiniLM-L6-v2`), BM25 + RRF, Pydantic, Gemini/OpenAI (optional) |
| **BI & Analytics** | Power BI (PBIP, PBIR, TMDL, DAX), Microsoft Fabric Direct Lake |
| **DevOps & Hosting** | Vercel, Hugging Face Spaces, Streamlit Cloud, Docker, Docker Compose, GitHub Actions CI |
| **Validation & Security** | Zod, Helmet, Express Rate Limit, Pino, HMAC-SHA256 Webhooks |

---

## API & CRM Endpoints

| Service | Method | Route | Description |
|---------|--------|-------|-------------|
| CRM (Node.js) | `GET` | `/health` | Live check for Neon PostgreSQL, ML model, and ChromaDB vectors |
| CRM (Node.js) | `GET` | `/api/leads/stats` | PostgreSQL-aggregated KPIs (counts, volume, avg PD, avg FICO) |
| CRM (Node.js) | `GET` | `/api/leads` | List/filter leads by `stage`, `risk_grade`, `search` |
| CRM (Node.js) | `POST` | `/api/leads` | Create lead → auto-score via ML API → auto-route → dispatch webhooks |
| CRM (Node.js) | `GET` | `/api/leads/:id` | Lead details + immutable `lead_events` audit timeline |
| CRM (Node.js) | `PATCH` | `/api/leads/:id/stage` | Update CRM stage / agent + emit signed webhook |
| CRM (Node.js) | `POST` | `/api/leads/:id/notes` | Log analyst call / follow-up note |
| CRM (Node.js) | `POST` | `/api/policy/query` | Run Hybrid RAG query and log to `policy_checks` |
| CRM (Node.js) | `POST` | `/api/webhooks` | Register HMAC-SHA256 signed webhook subscription |
| ML API (Python) | `POST` | `/predict` | XGBoost default probability, Basel grade & risk drivers |
| ML API (Python) | `POST` | `/policy-query` | Hybrid ChromaDB + BM25 RRF policy query with grounding audit |
| ML API (Python) | `POST` | `/adverse-action` | Generate CFPB Regulation B Model Form C-1 notice |

---

## Repository Structure

```text
├── .github/workflows/ci.yml              # Automated CI validation (ML inference + Hybrid RAG)
├── .streamlit/config.toml                # Streamlit fintech theme & typography config
├── Dockerfile                            # Container image (Streamlit / FastAPI)
├── docker-compose.yml                    # One-command Postgres 16 + FastAPI + Node.js CRM
├── requirements.txt                      # Python dependencies
├── app.py                                # Streamlit Credit Intelligence Hub
├── api.py                                # FastAPI ML, Hybrid RAG & ECOA REST service
│
├── crm_service/                          # Node.js + Express + PostgreSQL CRM (Vercel-ready)
│   ├── api/index.js                      # Vercel serverless Express entrypoint
│   ├── vercel.json                       # Serverless routing config
│   ├── db/schema.sql                     # Normalized PostgreSQL 16 schema
│   ├── public/index.html                 # Interactive CRM console UI
│   ├── src/                              # Routes, ML client, HMAC webhook service, middleware
│   └── test/app.test.js                  # Node built-in test suite (node --test)
│
├── etl/                                  # DuckDB + MinIO S3 Gold Star Schema ETL
├── notebooks/                            # ML credit default modeling & reject inference
├── lendingclub_credit_rag/               # Hybrid RAG, ChromaDB (2,100 vectors) & ML artifacts
├── docs/INCIDENT_RUNBOOK.md              # Incident playbook, real postmortems & weekly summary
├── sql/                                  # SQL Server queries, SQLite & PostgreSQL incident triage
├── tests/                                # Python API & platform verification tests
└── Finance Dash Board*.pbip              # Power BI / Fabric Lakehouse PBIP projects
```

---

## Incident Runbook & SQL Triage

- **[docs/INCIDENT_RUNBOOK.md](docs/INCIDENT_RUNBOOK.md)** — Symptom-to-SQL triage playbook, 4 documented production incidents/fixes (`d858ada`, `6b47259`, `5c9aba0`, and `diagnostics.sql` path fix), and weekly telemetry snapshot.
- **[sql/postgres_incident_triage.sql](sql/postgres_incident_triage.sql)** — 8 production PostgreSQL queries for webhook failures, stuck leads (`NEW`), daily p50/p95/p99 ML latency, RAG hallucinations, and single-lead end-to-end event tracing.
- **[sql/diagnostics.sql](sql/diagnostics.sql)** — 5 SQLite diagnostic queries powering the live **SQL Diagnostics Explorer** inside the Streamlit **System Audit Logs** page.
- **[sql/aiops_drift_and_alerts.sql](sql/aiops_drift_and_alerts.sql)** — 5 AIOps SQL queries for input/prediction drift, RAG latency/hallucination alerts, DLQ backlogs, and cross-service `trace_id` correlation.

---

## Production Hardening, Architecture & Product Docs

| Pillar | What's Shipped | Doc / Code |
|---|---|---|
| **Security & RBAC / RLS** | HS256 JWT auth + `DEMO_MODE` role switcher, `403` RBAC guards, SSRF-hardened webhooks, PII-masked `v_leads_analyst` view & Postgres RLS | [003_rbac_and_rls.sql](crm_service/db/migrations/003_rbac_and_rls.sql), [auth.js](crm_service/src/middleware/auth.js), [urlGuard.js](crm_service/src/utils/urlGuard.js) |
| **Reliability & Load Proof** | `X-Request-ID` trace propagation, `Idempotency-Key`, webhook exponential-backoff retries + DLQ replay, ML circuit breaker, live benchmark (`20/20` HTTP 200, `0%` err, `p50 517.8 ms`, `p95 3,993.7 ms`) | [webhookService.js](crm_service/src/services/webhookService.js), [circuitBreaker.js](crm_service/src/services/circuitBreaker.js), [load_test.mjs](scripts/load_test.mjs) |
| **DataOps & Schema Safety** | Zero-dependency idempotent SQL migration runner (`npm run migrate`) + ETL validation & quarantine rules | [migrate.js](crm_service/src/db/migrate.js), [data_quality.py](etl/data_quality.py), [SCHEMA_EVOLUTION_PLAYBOOK.md](docs/SCHEMA_EVOLUTION_PLAYBOOK.md) |
| **MLOps & Vector DB Strategy** | Swappable `ModelRegistry` (`xgboost_v1` active + `scorecard_lr_v1` shadow), `VectorStoreAdapter` (ChromaDB / `pgvector` / Pinecone), blue/green re-indexing | [model_registry.py](lendingclub_credit_rag/model_registry.py), [vector_store.py](lendingclub_credit_rag/vector_store.py), [VECTOR_DB_DECISION.md](docs/VECTOR_DB_DECISION.md) |
| **3-Job CI Test Pyramid** | Python ML/API + 20-query Golden RAG `--strict` gate, Node.js CRM + real `postgres:16` integration & triage SQL validation, SQLite & ETL checks | [ci.yml](.github/workflows/ci.yml), [golden_eval_set.json](lendingclub_credit_rag/golden_eval_set.json), [integration.test.js](crm_service/test/integration.test.js) |
| **System Design & Wedge** | Free-tier vs 50k loans/mo AWS/GCP cost & DR design + SMB NBFC/fintech product thesis | [SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md), [PRODUCT_THESIS.md](docs/PRODUCT_THESIS.md) |

---

## Quick Start (Run Locally or with Docker)

### Option 1: Full Stack via Docker Compose (PostgreSQL + FastAPI + Node.js CRM)
```bash
docker compose up --build
```
- CRM Console & API: `http://localhost:4000`
- FastAPI Swagger Docs: `http://localhost:8000/docs`
- PostgreSQL: `localhost:5432`

### Option 2: Run Streamlit Hub Locally
```bash
pip install -r requirements.txt
streamlit run app.py --server.port 8501
```
*(Or double-click `run_app.bat` on Windows. Works immediately offline with zero API keys.)*

### Option 3: Run Node.js CRM Service Locally
```bash
cd crm_service
cp .env.example .env
npm install
npm run dev
```

---

## Testing & Verification

```bash
# Python ML, Hybrid RAG & API checks
python tests/test_platform.py

# Node.js CRM tests (Zod validation, HMAC-SHA256 signing, routing)
cd crm_service && npm test
```

Latest verified checks:
- `crm_service`: **12/12** unit tests passing (`node --test`; `integration.test.js` runs strictly in CI against `postgres:16`).
- `etl/data_quality.py --self-test`: passed (`2` valid, `3` quarantined).
- Live `/health` load test (`20` reqs, concurrency `5`): **20/20 HTTP 200 (`0%` error), `2.89 RPS`, `p50 517.8 ms`, `p95 3,993.7 ms`**.
- Production `/health`: `postgresql: up (neondb)`, `ml_ready: true`, `rag_status: ready`, `chromadb_vectors: 2100`.
