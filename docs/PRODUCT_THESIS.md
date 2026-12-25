# Product Thesis & Real-World Wedge

> Answers the founder/investor question: **"What exact problem are you solving, who pays for it, what do you cut, and why you?"**

---

## 1. The One Razor-Sharp Wedge

**Product:** **Auditable Credit Decision & Adverse-Action Engine** for **SMB NBFCs & Early-Stage Fintech Lenders** (500–50,000 applications/month).

**Problem:** Small/mid-size lenders face a painful gap between brittle spreadsheets and \$100k+/yr enterprise platforms (Experian, Zest AI, Blend):
- Underwriters review edge-case loans manually and inconsistently.
- Regulators (RBI Fair Practices Code / CFPB Reg B ECOA) demand **specific, defensible denial reasons** and immutable audit trails within strict deadlines.
- When an ML decision or AI policy summary goes wrong, ops teams lack **one SQL-queryable trace** linking borrower intake → model version → policy citation → customer notice.

**Who Pays First:** Head of Risk / Credit Ops at SMB NBFCs, digital lenders, or embedded-finance platforms (**\$300–\$2,000 / mo SaaS** or per-decision pricing).

---

## 2. What I Would Cut to Ship the MVP Wedge (Focus Over Breadth)

For the **commercial v1**, cut distractions and double down on one workflow:
- **Cut:** Power BI multi-vintage historical dashboards, offline MinIO S3 data lakehouse UI, general-purpose portfolio charts.
- **Keep & Nail:** `POST /application` → idempotent intake → calibrated glass-box PD score (active + shadow model) → policy-grounded **CFPB/RBI adverse action notice** → HMAC-signed webhook → **role-scoped analyst queue + SQL audit trace (`trace_id`)**.

---

## 3. Why This Beats Status Quo

| Alternative | Strength | Weakness | Our Wedge |
|---|---|---|---|
| **Spreadsheets + Manual Ops** | Free, flexible | Slow, zero audit trail, PII leaks, inconsistent denials | Automated scoring + RBAC/RLS + immutable `lead_events` in minutes |
| **Enterprise Suites (Zest AI / Experian)** | Deep bureau data, battle-tested | Long sales cycles, opaque pricing, black-box UI | Lightweight API-first, glass-box `xgboost_v1` vs `scorecard_lr_v1` shadow comparison, policy-cited notices |
| **Generic LLM Wrapper** | Fast prototype | Hallucinations, zero leakage discipline, no compliance log | Grounded Hybrid RAG + CI regression gate (`evaluate_rag.py --strict`) + zero-leakage application-time features |

---

## 4. The Single Killer Metric & 5-User Validation Plan

- **Killer Metric:** **Time-to-Auditable-Decision** (minutes from application submission to scored decision + regulatory notice ready for inspection) — secondary: **Audit Prep Time** per disputed denial.
- **5-User Validation Experiment (Zero Budget):**
  1. Put the live CRM + demo role switcher in front of **5 credit analysts / fintech engineers / NBFC founders**.
  2. Ask them to submit 3 applications (`Prime`, `Review`, `High Risk`), switch to `junior_analyst` (verify PII masking), and trace 1 declined lead in SQL.
  3. Log every friction point, confusing field, and bug directly in [INCIDENT_RUNBOOK.md](INCIDENT_RUNBOOK.md), ship fixes within 48h, and publish before/after timings.
