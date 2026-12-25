# Schema Evolution & Flexible Data Pipeline Playbook

> **Worked Example:** Adding two new underwriting features — `employment_verified_flag` (`BOOLEAN`) and `bank_cashflow_score` (`NUMERIC(5,2)`) — **without breaking live API callers, historical 2.26M loans, or Power BI models.**

---

## Golden Rule: Expand → Backfill → Switch → Contract

Never rename/drop a column or make a new input mandatory in a single deploy.

| Step | Layer | Change | Backward-Compatibility Rule |
|---|---|---|---|
| **1. Bronze / Silver ETL** | `etl/` + [data_quality.py](../etl/data_quality.py) | Extract new fields if present; validate ranges (`0 <= bank_cashflow_score <= 100`); route bad rows to quarantine JSON/Parquet. | Missing values default to `NULL` on older 2007–2018 vintage partitions. |
| **2. Gold Parquet** | `gold/vw_loans.parquet` | Write new partition/version (`v2`) preserving all existing columns. | Never remove/rename existing column types consumed by Power BI. |
| **3. BI / Fabric Semantic Model** | `*.SemanticModel` (TMDL) | Add optional measures (`Avg Cashflow Score`) referencing nullable column. | Existing 22 DAX measures remain untouched. |
| **4. PostgreSQL Migration** | `crm_service/db/migrations/004_*.sql` | `ALTER TABLE loan_leads ADD COLUMN IF NOT EXISTS bank_cashflow_score NUMERIC(5,2);` | Nullable column = zero-lock metadata change in Postgres 16; run via `npm run migrate` (idempotent via `schema_migrations`). |
| **5. Node.js API Validation** | `crm_service/src/routes/leads.js` (Zod) | Add `bank_cashflow_score: z.coerce.number().min(0).max(100).optional()` | Older clients omitting the field still succeed (`HTTP 201`). |
| **6. ML Feature Contract** | [model_registry.py](../lendingclub_credit_rag/model_registry.py) | Register `v2` model manifest declaring `feature_version: "v2"`; run `v1` active + `v2` in **shadow mode** first. | Compare AUC / Brier / decision agreement before flipping default. |
| **7. Idempotent Backfill** | Partitioned ETL re-run | Reprocess only the affected year/month partition (`WHERE issue_year = 2026 AND issue_month = 12`) using `ON CONFLICT (id) DO NOTHING` / `DO UPDATE`. | Safe to re-run twice after a mid-job crash with zero duplicate loans. |

---

## Running & Verifying Migrations

```bash
cd crm_service
npm run migrate   # Applies schema.sql + pending db/migrations/*.sql in order
npm run migrate   # Second run reports: {"applied":[],"totalMigrations":3}
```

## Validating Raw Batches Before Gold Load

```bash
python etl/data_quality.py --self-test
```

Bad rows (duplicates, nulls, out-of-range FICO/DTI/amount) are quarantined with exact error codes (`duplicate:id`, `range:dti_out_of_bounds`, etc.) rather than halting or silently corrupting downstream analytics and ML models.
