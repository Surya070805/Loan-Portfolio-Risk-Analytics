-- LendingClub Underwriting CRM & Webhook Engine (PostgreSQL 16+)
-- Relational schema for leads, immutable audit events, policy checks, and signed webhooks.

CREATE TABLE IF NOT EXISTS loan_leads (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name           TEXT NOT NULL,
    phone               TEXT,
    email               TEXT,
    applicant_address   TEXT DEFAULT 'Not provided',
    assigned_agent      TEXT DEFAULT 'Unassigned',

    -- CRM workflow stage
    stage               TEXT NOT NULL DEFAULT 'NEW'
                        CHECK (stage IN (
                            'NEW',
                            'APPROVED',
                            'MANUAL_REVIEW',
                            'DECLINED',
                            'CONTACTED',
                            'CLOSED'
                        )),

    -- Application-time financial inputs (zero post-origination leakage)
    loan_amnt           NUMERIC(12, 2) NOT NULL CHECK (loan_amnt > 0),
    term                TEXT NOT NULL DEFAULT ' 36 months',
    emp_length          TEXT NOT NULL DEFAULT '5 years',
    home_ownership      TEXT NOT NULL DEFAULT 'MORTGAGE',
    annual_inc          NUMERIC(12, 2) NOT NULL CHECK (annual_inc > 0),
    verification_status TEXT NOT NULL DEFAULT 'Source Verified',
    purpose             TEXT NOT NULL DEFAULT 'debt_consolidation',
    addr_state          CHAR(2) NOT NULL DEFAULT 'CA',
    dti                 NUMERIC(5, 2) NOT NULL CHECK (dti >= 0 AND dti <= 100),
    delinq_2yrs         INTEGER NOT NULL DEFAULT 0 CHECK (delinq_2yrs >= 0),
    fico_score          NUMERIC(5, 1) NOT NULL CHECK (fico_score >= 300 AND fico_score <= 850),
    revol_bal           NUMERIC(12, 2) NOT NULL DEFAULT 10000,
    revol_util          NUMERIC(5, 2) NOT NULL DEFAULT 30,
    total_acc           INTEGER NOT NULL DEFAULT 18,

    -- ML Underwriting outputs (populated from Python FastAPI /predict)
    predicted_pd        NUMERIC(6, 4),
    risk_grade          TEXT,
    decision            TEXT,
    risk_factors        JSONB NOT NULL DEFAULT '[]'::jsonb,
    ml_request_id       TEXT,
    ml_latency_ms       NUMERIC(8, 2),
    ecoa_notice_text    TEXT,
    scored_at           TIMESTAMPTZ,

    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS lead_events (
    id          BIGSERIAL PRIMARY KEY,
    lead_id     UUID NOT NULL REFERENCES loan_leads(id) ON DELETE CASCADE,
    event_type  TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT 'system',
    message     TEXT NOT NULL,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS webhooks (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT NOT NULL,
    target_url  TEXT NOT NULL,
    events      TEXT[] NOT NULL DEFAULT ARRAY['lead.scored', 'lead.declined', 'lead.stage_changed'],
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id              BIGSERIAL PRIMARY KEY,
    webhook_id      UUID NOT NULL REFERENCES webhooks(id) ON DELETE CASCADE,
    event_type      TEXT NOT NULL,
    payload         JSONB NOT NULL,
    status_code     INTEGER,
    success         BOOLEAN NOT NULL DEFAULT FALSE,
    error_message   TEXT,
    latency_ms      NUMERIC(8, 2),
    delivered_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS policy_checks (
    id              BIGSERIAL PRIMARY KEY,
    query_text      TEXT NOT NULL,
    period_filter   TEXT NOT NULL DEFAULT 'All Periods',
    provider        TEXT NOT NULL DEFAULT 'offline',
    grounding_score NUMERIC(5, 4),
    hallucination   BOOLEAN,
    citations_count INTEGER,
    total_ms        NUMERIC(8, 2),
    summary         TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_loan_leads_stage ON loan_leads(stage);
CREATE INDEX IF NOT EXISTS idx_loan_leads_risk_grade ON loan_leads(risk_grade);
CREATE INDEX IF NOT EXISTS idx_loan_leads_created_at ON loan_leads(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_lead_events_lead_id ON lead_events(lead_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_webhook_deliveries_delivered_at ON webhook_deliveries(delivered_at DESC);
