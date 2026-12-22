-- database: ../lendingclub_credit_rag/chroma_db/chroma.sqlite3
-- ============================================================================
-- LendingClub Credit Intelligence Platform — SQL Failure, Latency & Quality Diagnostics
-- Target database: lendingclub_credit_rag/telemetry.db (SQLite)
-- ============================================================================
-- 1. Recent failures / exceptions for rapid triage
SELECT
    timestamp,
    request_id,
    module,
    endpoint,
    provider,
    query_summary,
    total_ms,
    error_message
FROM
    audit_logs
WHERE
    status = 'error'
ORDER BY
    timestamp DESC
LIMIT
    25;

-- 2. Latency breakdown & error rate by module
SELECT
    module,
    COUNT(*) AS total_requests,
    SUM(
        CASE
            WHEN status = 'error' THEN 1
            ELSE 0
        END
    ) AS errors,
    ROUND(
        100.0 * SUM(
            CASE
                WHEN status = 'error' THEN 1
                ELSE 0
            END
        ) / COUNT(*),
        2
    ) AS error_rate_pct,
    ROUND(AVG(retrieval_ms), 1) AS avg_retrieval_ms,
    ROUND(AVG(generation_ms), 1) AS avg_generation_ms,
    ROUND(AVG(total_ms), 1) AS avg_total_ms,
    ROUND(MAX(total_ms), 1) AS max_total_ms
FROM
    audit_logs
GROUP BY
    module
ORDER BY
    total_requests DESC;

-- 3. Potential RAG hallucinations (low grounding score or hallucination_flag = 1)
SELECT
    timestamp,
    request_id,
    provider,
    period_filter,
    query_summary,
    grounding_score,
    hallucination_flag,
    top_cosine_score,
    citation_count
FROM
    audit_logs
WHERE
    module = 'rag'
    AND (
        hallucination_flag = 1
        OR grounding_score < 0.60
    )
ORDER BY
    timestamp DESC
LIMIT
    25;

-- 4. Slow requests (> 1000 ms)
SELECT
    timestamp,
    request_id,
    module,
    endpoint,
    provider,
    retrieval_ms,
    generation_ms,
    total_ms
FROM
    audit_logs
WHERE
    total_ms > 1000
ORDER BY
    total_ms DESC
LIMIT
    20;

-- 5. Underwriting decision distribution & average predicted PD
SELECT
    decision,
    COUNT(*) AS applicant_count,
    ROUND(AVG(predicted_pd) * 100, 2) AS avg_pd_pct,
    ROUND(MIN(predicted_pd) * 100, 2) AS min_pd_pct,
    ROUND(MAX(predicted_pd) * 100, 2) AS max_pd_pct
FROM
    audit_logs
WHERE
    module = 'underwriting_ml'
    AND status = 'success'
GROUP BY
    decision
ORDER BY
    applicant_count DESC;
