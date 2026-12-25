# System Design & Cloud Scaling Architecture

> Compares **today's zero-cost portfolio deployment** against a **50,000 loans/month production fintech deployment** (SOC2-ready, HA, async queues, full traceability).

---

## 1. Current Architecture (Free-Tier Production Showcase)

```mermaid
flowchart LR
    C["Client / Recruiter"] -->|"X-Request-ID<br/>Idempotency-Key<br/>JWT / Demo Role"| N["Node.js + Express (Vercel)<br/>Helmet + Rate Limit + SSRF Guard<br/>Circuit Breaker + Retry/DLQ"]
    N --> PG[("Neon PostgreSQL<br/>loan_leads + RLS + v_leads_analyst<br/>idempotency_keys + webhook_deliveries")]
    N -->|"X-Request-ID<br/>Gradio SSE / REST"| ML["Python ML & Hybrid RAG (HF Spaces)<br/>ModelRegistry: xgboost_v1 + shadow LR<br/>ChromaDB 2,100 chunks + BM25 RRF"]
    N -->|"HMAC-SHA256<br/>exp. backoff"| WH["Partner Webhooks"]
    ST["Streamlit Cloud<br/>SQL Diagnostics Explorer"] --> SQL[("SQLite telemetry.db")]
```

### Real Measured Baseline (`scripts/load_test.mjs`)
Run on Dec 25, 2026 against live `https://loan-portfolio-risk-analytics.vercel.app/health`:

| Requests | Concurrency | Error Rate | Throughput | p50 | p95 | p99 / Max |
|---:|---:|---:|---:|---:|---:|---:|
| `20` | `5` | `0.0%` (`20/20` 200) | `2.89 RPS` | `517.8 ms` | `3,993.7 ms` | `4,311.8 ms` |

**Bottleneck identified:** The 8× jump from `p50 (518 ms)` to `p95 (3,994 ms)` comes from `/health` triggering a synchronous upstream HF Spaces Gradio SSE call on every probe. **Fix at scale:** cache dependency health for 10–15s and move ML scoring off the HTTP intake thread onto an async queue.

---

## 2. Target Production Architecture (50,000 Loans / Month — AWS / GCP)

```mermaid
flowchart TD
    U["Web / Mobile / Partner API"] --> ALB["API Gateway / ALB + WAF<br/>TLS + Rate Limit + OAuth2/JWT"]
    ALB --> API["Node.js CRM API (ECS Fargate / Cloud Run)<br/>2-6 tasks autoscale"]
    API -->|"Txn + Idempotency-Key"| RDS[("Managed Postgres Multi-AZ<br/>RDS / Cloud SQL + pgvector<br/>RLS + PITR Backups")]
    API -->|"Publish score job"| Q["SQS / BullMQ<br/>(Retries + DLQ)"]
    Q --> W["Python ML/RAG Workers<br/>Auto-scaled containers<br/>ModelRegistry + Shadow Mode"]
    W --> RDS
    W --> WHQ["Webhook Delivery Queue<br/>HMAC-SHA256 + Exp. Backoff + DLQ"]
    API & W --> OBS["OpenTelemetry → Grafana / Axiom<br/>Shared trace_id + SQL Drift Alerts"]
```

### Rough Monthly Infrastructure Estimate (50k loans/mo, ~0.02 avg RPS, peak ~20 RPS)

| Layer | Service Example (AWS) | Rough Est. / Month |
|---|---|---:|
| API & Workers | ECS Fargate / Cloud Run (2 API + 1–2 ML workers) | \$60–\$120 |
| Database + Vector | RDS Postgres `db.t4g.small` Multi-AZ (+ `pgvector`) | \$55–\$90 |
| Queues & DLQ | SQS (scoring + webhook delivery + DLQ) | \$2–\$10 |
| Secrets, Logs, Backups | Secrets Manager + CloudWatch / Axiom free tier | \$15–\$40 |
| **Total** | **Lean Series-Seed / SMB Fintech Footprint** | **~\$130–\$260 / mo** |

### Reliability & Security Posture at Scale
- **Recovery Targets:** `RPO <= 5 min` (Postgres PITR), `RTO <= 30 min` (stateless containers + IaC).
- **Network Isolation:** Private VPC subnets for RDS & ML workers; outbound egress allowlist on webhook workers (paired with SSRF guard in [urlGuard.js](../crm_service/src/utils/urlGuard.js)).
- **Data Privacy:** KMS encryption at rest, TLS 1.3 in transit, role-scoped Postgres RLS ([003_rbac_and_rls.sql](../crm_service/db/migrations/003_rbac_and_rls.sql)), PII-masked views for analysts.
