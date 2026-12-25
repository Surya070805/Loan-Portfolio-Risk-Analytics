-- Migration 002: Webhook retry tracking, dead-letter queue (DLQ), and async scoring job queue
-- Uses Postgres FOR UPDATE SKIP LOCKED pattern — zero extra broker required at moderate scale.

ALTER TABLE webhook_deliveries
    ADD COLUMN IF NOT EXISTS attempt_count INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS max_attempts  INTEGER NOT NULL DEFAULT 3,
    ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS dead_lettered BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS replayed_at   TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_webhook_deliveries_retry
    ON webhook_deliveries(dead_lettered, success, next_retry_at)
    WHERE success = FALSE AND dead_lettered = FALSE;

CREATE TABLE IF NOT EXISTS scoring_jobs (
    id            BIGSERIAL PRIMARY KEY,
    lead_id       UUID NOT NULL REFERENCES loan_leads(id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'PENDING'
                  CHECK (status IN ('PENDING', 'RUNNING', 'COMPLETED', 'DEAD_LETTER')),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts  INTEGER NOT NULL DEFAULT 3,
    last_error    TEXT,
    trace_id      TEXT,
    next_run_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_scoring_jobs_claimable
    ON scoring_jobs(status, next_run_at)
    WHERE status = 'PENDING';
