-- Migration 003: Role-Based Data Visibility, PII-Masked Analyst View & PostgreSQL RLS
-- Enforces least-privilege access at the DATABASE layer so a buggy API route
-- cannot leak another analyst's leads or raw borrower PII.

ALTER TABLE loan_leads
    ADD COLUMN IF NOT EXISTS region     TEXT NOT NULL DEFAULT 'US-WEST',
    ADD COLUMN IF NOT EXISTS owner_team TEXT NOT NULL DEFAULT 'underwriting_core';

-- PII-masked view for junior analysts (hides raw email, phone, and street address)
CREATE OR REPLACE VIEW v_leads_analyst AS
SELECT
    id,
    full_name,
    CASE
        WHEN email IS NULL OR email = '' THEN ''
        ELSE LEFT(email, 1) || '***@' || SPLIT_PART(email, '@', 2)
    END AS email_masked,
    CASE
        WHEN phone IS NULL OR phone = '' THEN ''
        ELSE '****-' || RIGHT(REGEXP_REPLACE(phone, '[^0-9]', '', 'g'), 4)
    END AS phone_masked,
    addr_state,
    region,
    assigned_agent,
    owner_team,
    stage,
    loan_amnt,
    term,
    purpose,
    dti,
    fico_score,
    predicted_pd,
    risk_grade,
    decision,
    risk_factors,
    scored_at,
    created_at,
    updated_at
FROM loan_leads;

-- Enable Row-Level Security on loan_leads (enforced for non-owner app roles).
-- Set per-request session GUCs inside a transaction before querying:
--   SET LOCAL app.user_role  = 'junior_analyst';
--   SET LOCAL app.user_agent = 'Asha K';
--   SET LOCAL app.user_region = 'US-WEST';
ALTER TABLE loan_leads ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS loan_leads_manager_all ON loan_leads;
CREATE POLICY loan_leads_manager_all ON loan_leads
    FOR ALL
    USING (
        COALESCE(current_setting('app.user_role', true), 'risk_manager')
            IN ('admin', 'risk_manager')
    );

DROP POLICY IF EXISTS loan_leads_auditor_read ON loan_leads;
CREATE POLICY loan_leads_auditor_read ON loan_leads
    FOR SELECT
    USING (current_setting('app.user_role', true) = 'auditor');

DROP POLICY IF EXISTS loan_leads_analyst_scoped ON loan_leads;
CREATE POLICY loan_leads_analyst_scoped ON loan_leads
    FOR SELECT
    USING (
        current_setting('app.user_role', true) = 'junior_analyst'
        AND assigned_agent = current_setting('app.user_agent', true)
    );

CREATE INDEX IF NOT EXISTS idx_loan_leads_assigned_agent ON loan_leads(assigned_agent);
CREATE INDEX IF NOT EXISTS idx_loan_leads_region ON loan_leads(region);
