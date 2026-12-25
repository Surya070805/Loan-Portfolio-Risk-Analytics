import json
import os
import sys
import tempfile
import py_compile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from lendingclub_credit_rag.llm_pipeline import CreditPolicyLLMPipeline
from lendingclub_credit_rag.schemas import CreditPolicyAnalysis, GroundingReport
from lendingclub_credit_rag import telemetry


def run_evaluation():
    print("Initializing CreditPolicyLLMPipeline...")
    pipe = CreditPolicyLLMPipeline()

    # 1. ChromaDB count & metadata integrity
    total_vecs = pipe.collection.count()
    sample = pipe.collection.get(limit=total_vecs, include=["metadatas"])
    empty_titles = sum(1 for m in sample["metadatas"] if not m.get("document_title"))
    empty_topics = sum(1 for m in sample["metadatas"] if not m.get("policy_category"))
    print(f"[1] ChromaDB Vector Count: {total_vecs} | Empty Titles: {empty_titles} | Empty Topics: {empty_topics}")
    assert total_vecs == 2100, f"Expected 2100 vectors, got {total_vecs}"
    assert empty_titles == 0, "Found empty document_title in ChromaDB metadata!"
    assert empty_topics == 0, "Found empty policy_category in ChromaDB metadata!"

    # 2. Lakehouse stats check
    print(
        f"[2] Lakehouse Stats: {pipe.lh_stats.get('total_rows', 0):,} loans | "
        f"${pipe.lh_stats.get('total_funded', 0.0)/1e9:.2f}B | "
        f"Matured Default: {pipe.lh_stats.get('matured_default_rate', 0.0):.2%}"
    )
    assert pipe.lh_stats.get("total_rows") == 2260668, "Expected 2,260,668 reconciled loans!"

    # 3. Period filter verification (all 5 eras must return > 0 hits)
    periods = [
        ("Historical P2P Era (2007-2012)", "LC_SEC_2009_PROSPECTUS"),
        ("Credit Tightening Era (2016-2017)", "LC_SEC_2017_10K"),
        ("Modern Institutional Era (2018-2020)", "LC_SEC_2019_CREDIT_POLICY"),
        ("Digital Marketplace Bank Era (Post-Radius Bank Acquisition)", "LC_SEC_2025_10K"),
        ("Universal Regulatory Framework", "REG_CFPB_ECOA_REGB"),
    ]
    print("[3] Testing Period Filters:")
    for period_label, expected_doc_id in periods:
        hits = pipe.search_hybrid("credit underwriting eligibility policy", period_filter=period_label, top_k=3)
        assert len(hits) > 0, f"Period filter '{period_label}' returned 0 hits!"
        matched_ids = {h["metadata"]["document_id"] for h in hits}
        assert expected_doc_id in matched_ids, f"Expected {expected_doc_id} for {period_label}, got {matched_ids}"
        print(f"    OK: '{period_label}' -> {len(hits)} hits (doc={expected_doc_id})")

    # 4. Golden Retrieval Benchmark (Dense vs Hybrid RRF)
    strict_mode = "--strict" in sys.argv
    golden_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_eval_set.json")
    if strict_mode and os.path.exists(golden_path):
        with open(golden_path, "r", encoding="utf-8") as gf:
            golden_rows = json.load(gf)
        benchmark = [(r["query"], r["expected_doc_id"], r.get("period_filter", "All Periods")) for r in golden_rows]
        print(f"[4] Strict Golden Eval Gate ({len(benchmark)} queries from golden_eval_set.json):")
    else:
        benchmark = [
            ("Minimum FICO score 660 and borrower credit criteria", "LC_SEC_2009_PROSPECTUS", "All Periods"),
            ("Underwriting weaknesses and elevated losses in grades E F G", "LC_SEC_2017_10K", "All Periods"),
            ("Charge-off timeline 120 days delinquency and third-party collections", "LC_SEC_2019_CREDIT_POLICY", "All Periods"),
            ("Radius Bank acquisition and marketplace bank retained loans", "LC_SEC_2025_10K", "All Periods"),
            ("Regulation B 12 CFR 1002.9 adverse action notice 30 days", "REG_CFPB_ECOA_REGB", "All Periods"),
        ]
        print("[4] Golden Retrieval, Grounding & Latency Evaluation (Top-4 Recall, MRR & Audit Log):")

    dense_hits_top4 = 0
    hybrid_hits_top4 = 0
    hybrid_mrr = 0.0
    grounding_scores = []
    latencies_ms = []

    tmp_db_fd, tmp_db_path = tempfile.mkstemp(suffix=".db")
    os.close(tmp_db_fd)

    try:
        for query, expected_doc, p_filter in benchmark:
            dense_res = pipe.search_chroma(query, period_filter=p_filter, top_k=4)
            run = pipe.run_query(
                query,
                period_filter=p_filter,
                top_k=4,
                provider="offline",
                endpoint="evaluate_rag",
                db_path=tmp_db_path,
            )
            hybrid_res = run["chunks"]
            analysis = run["analysis"]
            grounding = run["grounding"]
            metrics = run["metrics"]

            d_docs = [r["metadata"]["document_id"] for r in dense_res]
            h_docs = [r["metadata"]["document_id"] for r in hybrid_res]

            if expected_doc in d_docs:
                dense_hits_top4 += 1
            if expected_doc in h_docs:
                hybrid_hits_top4 += 1
                rank = h_docs.index(expected_doc) + 1
                hybrid_mrr += 1.0 / rank

            assert isinstance(analysis, CreditPolicyAnalysis)
            assert isinstance(grounding, GroundingReport)
            assert len(analysis.citations) > 0
            assert analysis.citations[0].document_title != "SEC Filing"
            assert not grounding.hallucination_flag, f"Unexpected hallucination flag for '{query}': {grounding.ungrounded_items}"

            grounding_scores.append(grounding.grounding_score)
            latencies_ms.append(metrics["total_ms"])

            print(
                f"    Query: '{query[:42]}...' | {expected_doc} | "
                f"Dense={'HIT' if expected_doc in d_docs else 'MISS'} | "
                f"Hybrid={'HIT' if expected_doc in h_docs else 'MISS'} | "
                f"Grounding={grounding.grounding_score:.2f} | Latency={metrics['total_ms']:.1f}ms"
            )

        n = len(benchmark)
        recall_at_4 = hybrid_hits_top4 / n
        mrr_at_4 = hybrid_mrr / n
        avg_grounding = sum(grounding_scores) / n
        avg_latency = sum(latencies_ms) / n
        print(f"    Dense Recall@4  : {dense_hits_top4}/{n} ({dense_hits_top4/n:.0%})")
        print(f"    Hybrid Recall@4 : {hybrid_hits_top4}/{n} ({recall_at_4:.0%}) | MRR@4: {mrr_at_4:.3f}")
        print(f"    Avg Grounding   : {avg_grounding:.2%} | Avg Total Latency: {avg_latency:.1f}ms")
        min_recall = 0.85 if strict_mode else 1.0
        min_mrr = 0.65 if strict_mode else 0.0
        assert recall_at_4 >= min_recall, f"Hybrid Recall@4 {recall_at_4:.2%} below threshold {min_recall:.0%}"
        assert mrr_at_4 >= min_mrr, f"Hybrid MRR@4 {mrr_at_4:.3f} below threshold {min_mrr:.3f}"

        # Verify SQLite telemetry persisted all 5 benchmark runs
        summary = telemetry.get_metrics_summary(db_path=tmp_db_path)
        assert summary["total_requests"] == n, f"Expected {n} logged requests, got {summary['total_requests']}"
        assert summary["hallucination_count"] == 0
        print(f"    SQLite Telemetry: {summary['total_requests']} events logged, {summary['error_count']} errors, {summary['hallucination_count']} hallucinations")
    finally:
        for ext in ("", "-wal", "-shm"):
            p = tmp_db_path + ext
            if os.path.exists(p):
                os.remove(p)

    # 5. Syntax compile check for app.py
    py_compile.compile(os.path.join(ROOT_DIR, "app.py"), doraise=True)
    print("[5] Syntax verification passed for app.py!")
    print("\nALL RAG EVALUATIONS PASSED!")


if __name__ == "__main__":
    run_evaluation()
