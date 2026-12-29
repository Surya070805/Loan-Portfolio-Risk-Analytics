-- Migration 006: Post-decision verification lifecycle & CFPB Reg B adverse action persistence
-- Additive and backward-compatible: existing rows and CHECK constraints stay intact.

ALTER TABLE intake_applications
    ADD COLUMN IF NOT EXISTS kyc_status            TEXT NOT NULL DEFAULT 'NOT_STARTED'
        CHECK (kyc_status IN ('NOT_STARTED', 'PENDING', 'VERIFIED', 'FAILED', 'NOT_REQUIRED')),
    ADD COLUMN IF NOT EXISTS docs_status           TEXT NOT NULL DEFAULT 'NOT_STARTED'
        CHECK (docs_status IN ('NOT_STARTED', 'PENDING', 'VERIFIED', 'FAILED', 'NOT_REQUIRED')),
    ADD COLUMN IF NOT EXISTS principal_reasons     JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS adverse_action_notice TEXT;
