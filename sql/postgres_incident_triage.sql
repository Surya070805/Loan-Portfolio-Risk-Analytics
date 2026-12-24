-- ============================================================================
-- LendingClub Underwriting CRM — PostgreSQL Incident & Failure Triage Pack
-- Target database: Neon PostgreSQL (schema: crm_service/db/schema.sql)
-- Tables: loan_leads, lead_events, webhooks, webhook_deliveries, policy_checks
-- Purpose: Rapidly isolate failed webhooks, slow ML calls, stuck leads,
--          RAG hallucinations, and single-request root causes via SQL.
-- ============================================================================

-- 1. Failed webhook deliveries grouped by endpoint & HTTP status (last 24h)
SELECT
    w.name AS webhook_name,
    w.target_url,
    wd.event_type,
    COALESCE(wd.status_code::text, 'TIMEOUT/NETWORK') AS http_status,
    COUNT(*) AS failure_count,
    ROUND(AVG(wd.latency_ms), 1) AS avg_latency_ms,
    MAX(wd.delivered_at) AS last_failed_at,
    MAX(LEFT(wd.error_message, 140)) AS sample_error
FROM webhook_deliveries wd
JOIN webhooks w ON w.id = wd.webhook_id
WHERE wd.success = FALSE
  AND wd.delivered_at >= NOW() - INTERVAL '24 hours'
GROUP BY w.name, w.target_url, wd.event_type, COALESCE(wd.status_code::text, 'TIMEOUT/NETWORK')
ORDER BY failure_count DESC, last_failed_at DESC;


-- 2. Leads stuck in 'NEW' stage (ML scoring failed or never completed)
SELECT
    l.id AS lead_id,
    l.full_name,
    l.stage,
    l.loan_amnt,
    l.fico_score,
    l.created_at,
    ROUND(EXTRACT(EPOCH FROM (NOW() - l.created_at)) / 60.0, 1) AS minutes_stuck,
    latest_evt.event_type AS last_event_type,
    latest_evt.message AS last_event_message
FROM loan_leads l
LEFT JOIN LATERAL (
    SELECT e.event_type, e.message
    FROM lead_events e
    WHERE e.lead_id = l.id
    ORDER BY e.created_at DESC
    LIMIT 1
) latest_evt ON TRUE
WHERE l.stage = 'NEW'
  AND l.scored_at IS NULL
  AND l.created_at < NOW() - INTERVAL '5 minutes'
ORDER BY l.created_at ASC
LIMIT 50;


-- 3. Slow ML underwriting scoring calls (p50 / p95 / p99 & max by day)
SELECT
    DATE_TRUNC('day', scored_at) AS day_utc,
    COUNT(*) AS scored_leads,
    ROUND(AVG(ml_latency_ms), 1) AS avg_ms,
    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY ml_latency_ms)::numeric, 1) AS p50_ms,
    ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY ml_latency_ms)::numeric, 1) AS p95_ms,
    ROUND(PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY ml_latency_ms)::numeric, 1) AS p99_ms,
    ROUND(MAX(ml_latency_ms), 1) AS max_ms,
    COUNT(*) FILTER (WHERE ml_latency_ms > 1000) AS slow_over_1s
FROM loan_leads
WHERE scored_at IS NOT NULL
  AND ml_latency_ms IS NOT NULL
GROUP BY DATE_TRUNC('day', scored_at)
ORDER BY day_utc DESC
LIMIT 30;


-- 4. Hourly webhook error rate & latency spike detection
SELECT
    DATE_TRUNC('hour', delivered_at) AS hour_utc,
    COUNT(*) AS total_deliveries,
    COUNT(*) FILTER (WHERE success = FALSE) AS failed_deliveries,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE success = FALSE) / NULLIF(COUNT(*), 0),
        2
    ) AS error_rate_pct,
    ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms)::numeric, 1) AS p95_latency_ms,
    ROUND(MAX(latency_ms), 1) AS max_latency_ms
FROM webhook_deliveries
WHERE delivered_at >= NOW() - INTERVAL '7 days'
GROUP BY DATE_TRUNC('hour', delivered_at)
ORDER BY hour_utc DESC
LIMIT 48;


-- 5. RAG hallucination & low-grounding incidents (policy_checks)
SELECT
    id,
    created_at,
    provider,
    period_filter,
    grounding_score,
    hallucination,
    citations_count,
    ROUND(total_ms, 1) AS total_ms,
    LEFT(query_text, 120) AS query_preview,
    LEFT(summary, 160) AS summary_preview
FROM policy_checks
WHERE hallucination = TRUE
   OR grounding_score < 0.60
   OR citations_count = 0
ORDER BY created_at DESC
LIMIT 50;


-- 6. Underwriting error / fallback audit events across lead timeline
SELECT
    e.created_at,
    e.lead_id,
    l.full_name,
    l.stage,
    e.event_type,
    e.actor,
    e.message,
    e.metadata
FROM lead_events e
JOIN loan_leads l ON l.id = e.lead_id
WHERE LOWER(e.event_type) LIKE '%error%'
   OR LOWER(e.event_type) LIKE '%fail%'
   OR LOWER(e.message) LIKE '%timeout%'
   OR LOWER(e.message) LIKE '%offline%'
   OR LOWER(e.message) LIKE '%error%'
ORDER BY e.created_at DESC
LIMIT 50;


-- 7. End-to-end trace for a single lead (replace UUID before running)
-- Mirrors tracing a single failed call across recordings, events, and webhooks.
WITH target_lead AS (
    SELECT id
    FROM loan_leads
    -- Replace with the lead UUID from a support ticket:
    ORDER BY created_at DESC
    LIMIT 1
)
SELECT
    e.created_at,
    'lead_event' AS source,
    e.event_type AS event_name,
    e.actor,
    e.message AS detail,
    e.metadata::text AS extra
FROM lead_events e
JOIN target_lead t ON t.id = e.lead_id
UNION ALL
SELECT
    wd.delivered_at AS created_at,
    'webhook_delivery' AS source,
    wd.event_type AS event_name,
    w.name AS actor,
    CASE WHEN wd.success THEN 'HTTP ' || COALESCE(wd.status_code::text, '?')
         ELSE 'FAILED (' || COALESCE(wd.status_code::text, 'NETWORK') || '): ' || COALESCE(wd.error_message, '')
    END AS detail,
    jsonb_build_object('target_url', w.target_url, 'latency_ms', wd.latency_ms)::text AS extra
FROM webhook_deliveries wd
JOIN webhooks w ON w.id = wd.webhook_id
JOIN target_lead t
  ON wd.payload->'data'->>'lead_id' = t.id::text
  OR wd.payload->>'lead_id' = t.id::text
ORDER BY created_at ASC;


-- 8. Latest stage transition per lead (ROW_NUMBER window pattern)
WITH ranked_events AS (
    SELECT
        e.lead_id,
        e.event_type,
        e.actor,
        e.message,
        e.created_at,
        ROW_NUMBER() OVER (PARTITION BY e.lead_id ORDER BY e.created_at DESC) AS rn
    FROM lead_events e
)
SELECT
    l.id AS lead_id,
    l.full_name,
    l.stage,
    l.risk_grade,
    l.predicted_pd,
    l.ml_latency_ms,
    re.event_type AS latest_event,
    re.actor AS latest_actor,
    re.created_at AS latest_event_at
FROM loan_leads l
LEFT JOIN ranked_events re
       ON re.lead_id = l.id AND re.rn = 1
ORDER BY l.updated_at DESC
LIMIT 50;
