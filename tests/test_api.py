"""FastAPI integration tests covering /health, /predict, /policy-query, /adverse-action, /audit-logs, and /metrics/summary."""
import os
import sys
import tempfile

from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

# Route telemetry logs to an isolated temp SQLite database during automated tests
_fd, _tmp_db = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["TELEMETRY_DB_PATH"] = _tmp_db

import api  # noqa: E402
from lendingclub_credit_rag import telemetry  # noqa: E402

telemetry.DEFAULT_DB_PATH = _tmp_db
client = TestClient(api.app)


def run_api_tests():
    try:
        # 1. /health
        r = client.get("/health")
        assert r.status_code == 200, r.text
        h = r.json()
        assert h["status"] == "ok"
        assert h["ml_ready"] is True
        assert h["chromadb_vectors"] == 2100
        assert h["lakehouse_total_loans"] == 2260668
        print("API /health PASSED:", h)

        # 2. /predict (Prime vs High-Risk)
        prime = {
            "loan_amnt": 15000, "term": " 36 months", "emp_length": "5 years",
            "home_ownership": "MORTGAGE", "annual_inc": 85000,
            "verification_status": "Source Verified", "purpose": "debt_consolidation",
            "addr_state": "CA", "dti": 14.5, "delinq_2yrs": 0, "fico_score": 730,
            "revol_bal": 10500, "revol_util": 28.0, "total_acc": 18,
        }
        r_p = client.post("/predict", json=prime)
        assert r_p.status_code == 200, r_p.text
        bp = r_p.json()
        assert bp["predicted_pd"] < 0.15
        assert "APPROVED" in bp["decision"]
        assert bp["latency_ms"] >= 0
        print(f"API /predict PASSED -> PD={bp['predicted_pd']:.2%}, Grade={bp['risk_grade']}, Latency={bp['latency_ms']:.1f}ms")

        # 3. /policy-query (Hybrid RAG + Grounding + Latency)
        r_q = client.post(
            "/policy-query",
            json={
                "query": "Minimum FICO score 660 and borrower credit criteria",
                "period_filter": "Historical P2P Era (2007-2012)",
                "top_k": 4,
                "provider": "offline",
            },
        )
        assert r_q.status_code == 200, r_q.text
        bq = r_q.json()
        assert bq["grounding"]["hallucination_flag"] is False
        assert bq["grounding"]["grounding_score"] >= 0.60
        assert bq["metrics"]["total_ms"] >= 0
        assert bq["citations_count"] == 4
        print(
            f"API /policy-query PASSED -> Grounding={bq['grounding']['grounding_score']:.2%}, "
            f"Total={bq['metrics']['total_ms']:.1f}ms"
        )

        # 4. /adverse-action
        r_a = client.post(
            "/adverse-action",
            json={
                "applicant_name": "Alex J. Taylor",
                "applicant_address": "1248 Market Street, San Francisco, CA 94103",
                "cra_name": "TransUnion LLC",
                "fico_score": 615,
                "reasons": ["Debt-to-income ratio exceeds 35%"],
            },
        )
        assert r_a.status_code == 200, r_a.text
        assert "Model Form C-1" in r_a.json()["notice_text"]
        print("API /adverse-action PASSED")

        # 5. /audit-logs & /metrics/summary
        r_l = client.get("/audit-logs?limit=10")
        assert r_l.status_code == 200, r_l.text
        assert r_l.json()["count"] == 3

        r_m = client.get("/metrics/summary")
        assert r_m.status_code == 200, r_m.text
        m = r_m.json()
        assert m["total_requests"] == 3
        assert m["error_count"] == 0
        assert m["hallucination_count"] == 0
        print("API /audit-logs & /metrics/summary PASSED:", m)

        print("\nALL FASTAPI INTEGRATION TESTS PASSED!")
    finally:
        for ext in ("", "-wal", "-shm"):
            p = _tmp_db + ext
            if os.path.exists(p):
                os.remove(p)


def test_api_suite():
    run_api_tests()


if __name__ == "__main__":
    run_api_tests()
