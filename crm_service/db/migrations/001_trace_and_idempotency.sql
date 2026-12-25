-- Migration 001: End-to-end trace_id correlation & POST /api/leads Idempotency-Key support
-- Safe & additive: all columns are nullable so existing rows and code remain compatible.

ALTER TABLE loan_leads
    ADD COLUMN IF NOT EXISTS trace_id TEXT;

ALTER TABLE lead_events
    ADD COLUMN IF NOT EXISTS trace_id TEXT;

ALTER TABLE webhook_deliveries
    ADD COLUMN IF NOT EXISTS trace_id TEXT;

ALTER TABLE policy_checks
    ADD COLUMN IF NOT EXISTS trace_id TEXT;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key TEXT PRIMARY KEY,
    endpoint        TEXT NOT NULL,
    request_hash    TEXT NOT NULL,
    response_status INTEGER NOT NULL,
    response_body   JSONB NOT NULL,
    trace_id        TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ NOT NULL DEFAULT NOW() + INTERVAL '24 hours'
);

CREATE INDEX IF NOT EXISTS idx_loan_leads_trace_id ON loan_leads(trace_id);
CREATE INDEX IF NOT EXISTS idx_lead_events_trace_id ON lead_events(trace_id);
CREATE INDEX IF NOT EXISTS idx_webhook_deliveries_trace_id ON webhook_deliveries(trace_id);
CREATE INDEX IF NOT EXISTS idx_policy_checks_trace_id ON policy_checks(trace_id);
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_expires_at ON idempotency_keys(expires_at);
