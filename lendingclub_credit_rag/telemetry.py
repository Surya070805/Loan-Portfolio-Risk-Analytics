"""Structured JSON logging and SQLite audit/failure-tracing telemetry for ML & RAG pipelines."""
import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.getenv("TELEMETRY_DB_PATH", os.path.join(BASE_DIR, "telemetry.db"))


def _get_logger() -> logging.Logger:
    logger = logging.getLogger("lendingclub_telemetry")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


_logger = _get_logger()


def _connect(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB_PATH
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Create the audit_logs table and indexes if they do not exist."""
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                request_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                module TEXT NOT NULL,
                endpoint TEXT NOT NULL,
                provider TEXT,
                period_filter TEXT,
                query_summary TEXT,
                retrieval_ms REAL,
                generation_ms REAL,
                total_ms REAL,
                top_rrf_score REAL,
                top_cosine_score REAL,
                citation_count INTEGER,
                grounding_score REAL,
                hallucination_flag INTEGER DEFAULT 0,
                predicted_pd REAL,
                decision TEXT,
                status TEXT NOT NULL,
                error_message TEXT
            );
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_logs(timestamp DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_status ON audit_logs(status);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_module ON audit_logs(module);")
        conn.commit()
    finally:
        conn.close()


def log_event(
    *,
    module: str,
    endpoint: str,
    status: str = "success",
    provider: Optional[str] = None,
    period_filter: Optional[str] = None,
    query_summary: Optional[str] = None,
    retrieval_ms: Optional[float] = None,
    generation_ms: Optional[float] = None,
    total_ms: Optional[float] = None,
    top_rrf_score: Optional[float] = None,
    top_cosine_score: Optional[float] = None,
    citation_count: Optional[int] = None,
    grounding_score: Optional[float] = None,
    hallucination_flag: bool = False,
    predicted_pd: Optional[float] = None,
    decision: Optional[str] = None,
    error_message: Optional[str] = None,
    request_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> str:
    """Emit a structured JSON log line and persist the event into SQLite audit_logs."""
    init_db(db_path)
    req_id = request_id or str(uuid.uuid4())
    ts = datetime.now(timezone.utc).isoformat()
    safe_summary = (query_summary[:240] if query_summary else None)
    safe_error = (error_message[:500] if error_message else None)

    record = {
        "request_id": req_id,
        "timestamp": ts,
        "module": module,
        "endpoint": endpoint,
        "provider": provider,
        "period_filter": period_filter,
        "query_summary": safe_summary,
        "retrieval_ms": round(retrieval_ms, 2) if retrieval_ms is not None else None,
        "generation_ms": round(generation_ms, 2) if generation_ms is not None else None,
        "total_ms": round(total_ms, 2) if total_ms is not None else None,
        "top_rrf_score": round(top_rrf_score, 5) if top_rrf_score is not None else None,
        "top_cosine_score": round(top_cosine_score, 4) if top_cosine_score is not None else None,
        "citation_count": citation_count,
        "grounding_score": round(grounding_score, 4) if grounding_score is not None else None,
        "hallucination_flag": int(bool(hallucination_flag)),
        "predicted_pd": round(predicted_pd, 4) if predicted_pd is not None else None,
        "decision": decision,
        "status": status,
        "error_message": safe_error,
    }

    _logger.info(json.dumps(record))

    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO audit_logs (
                request_id, timestamp, module, endpoint, provider, period_filter,
                query_summary, retrieval_ms, generation_ms, total_ms,
                top_rrf_score, top_cosine_score, citation_count,
                grounding_score, hallucination_flag, predicted_pd, decision,
                status, error_message
            ) VALUES (
                :request_id, :timestamp, :module, :endpoint, :provider, :period_filter,
                :query_summary, :retrieval_ms, :generation_ms, :total_ms,
                :top_rrf_score, :top_cosine_score, :citation_count,
                :grounding_score, :hallucination_flag, :predicted_pd, :decision,
                :status, :error_message
            )
            """,
            record,
        )
        conn.commit()
    finally:
        conn.close()

    return req_id


def fetch_recent_logs(
    limit: int = 50,
    status_filter: Optional[str] = None,
    module_filter: Optional[str] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Query recent audit logs for debugging and observability."""
    init_db(db_path)
    clauses: List[str] = []
    params: List[Any] = []
    if status_filter and status_filter != "all":
        clauses.append("status = ?")
        params.append(status_filter)
    if module_filter and module_filter != "all":
        clauses.append("module = ?")
        params.append(module_filter)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(int(limit))

    conn = _connect(db_path)
    try:
        rows = conn.execute(
            f"SELECT * FROM audit_logs {where_sql} ORDER BY timestamp DESC LIMIT ?",
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_metrics_summary(db_path: Optional[str] = None) -> Dict[str, Any]:
    """Return SQL-aggregated operational, latency, error, and hallucination metrics."""
    init_db(db_path)
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_requests,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS error_count,
                AVG(total_ms) AS avg_total_ms,
                MAX(total_ms) AS max_total_ms,
                AVG(retrieval_ms) AS avg_retrieval_ms,
                AVG(generation_ms) AS avg_generation_ms,
                AVG(grounding_score) AS avg_grounding_score,
                SUM(CASE WHEN module = 'rag' THEN 1 ELSE 0 END) AS rag_requests,
                SUM(CASE WHEN module = 'rag' AND hallucination_flag = 1 THEN 1 ELSE 0 END) AS hallucination_count,
                AVG(CASE WHEN module = 'underwriting_ml' THEN predicted_pd END) AS avg_predicted_pd
            FROM audit_logs
            """
        ).fetchone()

        by_mod_rows = conn.execute(
            """
            SELECT
                module,
                COUNT(*) AS requests,
                SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS errors,
                AVG(total_ms) AS avg_ms
            FROM audit_logs
            GROUP BY module
            ORDER BY requests DESC
            """
        ).fetchall()

        total = int(row["total_requests"] or 0)
        errors = int(row["error_count"] or 0)
        rag_reqs = int(row["rag_requests"] or 0)
        hallucinations = int(row["hallucination_count"] or 0)

        return {
            "total_requests": total,
            "error_count": errors,
            "error_rate": round(errors / total, 4) if total else 0.0,
            "avg_total_ms": round(float(row["avg_total_ms"]), 2) if row["avg_total_ms"] is not None else 0.0,
            "max_total_ms": round(float(row["max_total_ms"]), 2) if row["max_total_ms"] is not None else 0.0,
            "avg_retrieval_ms": round(float(row["avg_retrieval_ms"]), 2) if row["avg_retrieval_ms"] is not None else 0.0,
            "avg_generation_ms": round(float(row["avg_generation_ms"]), 2) if row["avg_generation_ms"] is not None else 0.0,
            "avg_grounding_score": round(float(row["avg_grounding_score"]), 4) if row["avg_grounding_score"] is not None else None,
            "rag_requests": rag_reqs,
            "hallucination_count": hallucinations,
            "hallucination_rate": round(hallucinations / rag_reqs, 4) if rag_reqs else 0.0,
            "avg_predicted_pd": round(float(row["avg_predicted_pd"]), 4) if row["avg_predicted_pd"] is not None else None,
            "by_module": [
                {
                    "module": r["module"],
                    "requests": int(r["requests"]),
                    "errors": int(r["errors"] or 0),
                    "avg_ms": round(float(r["avg_ms"]), 2) if r["avg_ms"] is not None else 0.0,
                }
                for r in by_mod_rows
            ],
        }
    finally:
        conn.close()
