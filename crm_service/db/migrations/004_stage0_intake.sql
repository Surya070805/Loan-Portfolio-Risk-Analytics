-- Stage 0 applications are separate from the legacy loan_leads workflow.
CREATE TABLE IF NOT EXISTS intake_applications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    channel TEXT NOT NULL CHECK (channel IN ('DIRECT_CUSTOMER', 'BROKER_PARTNER')),
    broker_id TEXT,
    features JSONB NOT NULL,
    client_ip_key TEXT NOT NULL,
    session_key TEXT NOT NULL,
    form_loaded_at TIMESTAMPTZ NOT NULL,
    time_to_submit_ms INTEGER NOT NULL CHECK (time_to_submit_ms >= 0),
    paste_count INTEGER NOT NULL CHECK (paste_count >= 0),
    stage0_status TEXT NOT NULL CHECK (stage0_status IN ('PASSED', 'REJECTED')),
    stage0_reason TEXT,
    lr_score DOUBLE PRECISION CHECK (lr_score BETWEEN 0 AND 1),
    xgb_score DOUBLE PRECISION CHECK (xgb_score BETWEEN 0 AND 1),
    swap_type TEXT,
    routing_decision TEXT CHECK (routing_decision IN ('AUTO_APPROVE', 'AUTO_REJECT', 'MANUAL_REVIEW')),
    final_status TEXT NOT NULL CHECK (final_status IN (
        'DECLINED_STAGE_0', 'SCORING', 'SCORING_UNAVAILABLE', 'APPROVED', 'REJECTED', 'MANUAL_REVIEW'
    )),
    reviewer_id TEXT,
    reviewer_note TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CHECK ((channel = 'BROKER_PARTNER') = (broker_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS intake_applications_ip_time ON intake_applications (client_ip_key, created_at);
CREATE INDEX IF NOT EXISTS intake_applications_session_time ON intake_applications (session_key, created_at);
CREATE INDEX IF NOT EXISTS intake_applications_review_queue
    ON intake_applications (created_at, id) WHERE final_status = 'MANUAL_REVIEW';
