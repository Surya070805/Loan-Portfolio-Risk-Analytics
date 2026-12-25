-- ============================================================================
-- LendingClub AIOps — Feature Drift, Model Calibration & Alert Threshold SQL
-- Target: Neon PostgreSQL (after migrations 001–003)
-- Purpose: Scheduled hourly/daily queries that feed Slack/email/PagerDuty alerts
--          without alert fatigue (require minimum sample size before alerting).
-- ============================================================================

-- 1. Input Data Drift: Compare last 7d FICO / DTI distribution vs historical baseline
WITH baseline AS (
    SELECT
        AVG(fico_score) AS base_fico,
        STDDEV_POP(fico_score) AS base_fico_sd,
        AVG(dti) AS base_dti
    FROM loan_leads
    WHERE created_at < NOW() - INTERVAL '7 days'
),
recent AS (
    SELECT
        COUNT(*) AS n_recent,
        AVG(fico_score) AS cur_fico,
        AVG(dti) AS cur_dti
    FROM loan_leads
    WHERE created_at >= NOW() - INTERVAL '7 days'
)
SELECT
    r.n_recent,
    ROUND(b.base_fico::numeric, 1) AS baseline_fico,
    ROUND(r.cur_fico::numeric, 1) AS recent_fico,
    ROUND((r.cur_fico - b.base_fico)::numeric, 1) AS fico_delta,
    ROUND(b.base_dti::numeric, 2) AS baseline_dti,
    ROUND(r.cur_dti::numeric, 2) AS recent_dti,
    CASE
        WHEN r.n_recent >= 30 AND (ABS(r.cur_fico - b.base_fico) >= 25 OR ABS(r.cur_dti - b.base_dti) >= 4)
            THEN 'ALERT_DRIFT'
        ELSE 'OK'
    END AS drift_status
FROM recent r
CROSS JOIN baseline b;


-- 2. Prediction Drift: Sharp shift in avg predicted PD or decline rate (last 24h vs 30d)
WITH hist AS (
    SELECT
        AVG(predicted_pd) AS avg_pd_30d,
        AVG(CASE WHEN stage = 'DECLINED' THEN 1.0 ELSE 0.0 END) AS decline_rate_30d
    FROM loan_leads
    WHERE scored_at >= NOW() - INTERVAL '30 days'
      AND scored_at < NOW() - INTERVAL '24 hours'
),
curr AS (
    SELECT
        COUNT(*) AS n_24h,
        AVG(predicted_pd) AS avg_pd_24h,
        AVG(CASE WHEN stage = 'DECLINED' THEN 1.0 ELSE 0.0 END) AS decline_rate_24h
    FROM loan_leads
    WHERE scored_at >= NOW() - INTERVAL '24 hours'
)
SELECT
    c.n_24h,
    ROUND((h.avg_pd_30d * 100)::numeric, 2) AS hist_pd_pct,
    ROUND((c.avg_pd_24h * 100)::numeric, 2) AS curr_pd_pct,
    ROUND((h.decline_rate_30d * 100)::numeric, 2) AS hist_decline_pct,
    ROUND((c.decline_rate_24h * 100)::numeric, 2) AS curr_decline_pct,
    CASE
        WHEN c.n_24h >= 20 AND ABS(c.avg_pd_24h - h.avg_pd_30d) >= 0.05 THEN 'ALERT_PD_SHIFT'
        ELSE 'OK'
    END AS alert_status
FROM curr c
CROSS JOIN hist h;


-- 3. RAG Latency & Hallucination Alert (triggers only if >= 10 queries in last hour)
SELECT
    COUNT(*) AS queries_1h,
    ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY total_ms)::numeric, 1) AS p95_ms,
    ROUND(AVG(grounding_score)::numeric, 4) AS avg_grounding,
    COUNT(*) FILTER (WHERE hallucination = TRUE) AS hallucination_count,
    CASE
        WHEN COUNT(*) >= 10 AND PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY total_ms) > 2500
            THEN 'ALERT_RAG_LATENCY'
        WHEN COUNT(*) >= 10 AND (COUNT(*) FILTER (WHERE hallucination = TRUE))::float / COUNT(*) > 0.05
            THEN 'ALERT_HALLUCINATION_SPIKE'
        ELSE 'OK'
    END AS rag_alert_status
FROM policy_checks
WHERE created_at >= NOW() - INTERVAL '1 hour';


-- 4. Webhook Dead-Letter Queue (DLQ) Alert Summary
SELECT
    w.name AS webhook_name,
    COUNT(*) FILTER (WHERE d.dead_lettered = TRUE AND d.replayed_at IS NULL) AS open_dlq_count,
    MAX(d.delivered_at) AS latest_failure_at,
    CASE
        WHEN COUNT(*) FILTER (WHERE d.dead_lettered = TRUE AND d.replayed_at IS NULL) >= 5
            THEN 'ALERT_DLQ_BACKLOG'
        ELSE 'OK'
    END AS dlq_status
FROM webhook_deliveries d
JOIN webhooks w ON w.id = d.webhook_id
WHERE d.delivered_at >= NOW() - INTERVAL '24 hours'
GROUP BY w.name
ORDER BY open_dlq_count DESC;


-- 5. Cross-Service Trace Lookup (join leads, events, webhooks & policy checks by trace_id)
-- Replace 'trace-it-001' with any X-Request-ID header from logs or a support ticket.
SELECT 'lead' AS source, id::text AS ref_id, stage AS status, created_at, trace_id
FROM loan_leads
WHERE trace_id = 'trace-it-001'
UNION ALL
SELECT 'lead_event' AS source, id::text AS ref_id, event_type AS status, created_at, trace_id
FROM lead_events
WHERE trace_id = 'trace-it-001'
UNION ALL
SELECT 'webhook_delivery' AS source, id::text AS ref_id,
       COALESCE(status_code::text, 'ERR') AS status, delivered_at AS created_at, trace_id
FROM webhook_deliveries
WHERE trace_id = 'trace-it-001'
ORDER BY created_at ASC;
