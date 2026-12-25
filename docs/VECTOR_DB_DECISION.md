# Vector Database & Zero-Downtime RAG Upgrade Strategy

## Why ChromaDB Today — and When to Upgrade

| Corpus Scale / Requirement | Best Choice | Why |
|---|---|---|
| **2,100 regulatory chunks, single-tenant (today)** | **ChromaDB** (active via [vector_store.py](../lendingclub_credit_rag/vector_store.py)) | Zero network hop, \$0/mo, sub-50ms ANN lookup, full offline support. |
| **10k–250k chunks + already using Neon Postgres** | **Neon `pgvector` (HNSW)** | **Preferred first upgrade** over Pinecone: keeps policy chunks, `loan_leads`, and `policy_checks` inside **one transactional DB** (atomic deletes, SQL joins, RLS, one backup pipeline, zero new vendor bill). |
| **>1M chunks, 50+ tenants, strict p99 SLA, high QPS** | **Qdrant / Pinecone** | Dedicated distributed HNSW cluster, namespace isolation, autoscaling read replicas without taxing OLTP Postgres CPU/RAM. |

> **Why not jump straight to Pinecone right now?** Adding a separate managed vector SaaS for `2,100` chunks (≈ 3.2 MB of 384-d float32 vectors) adds network latency, a second API key, and sync drift with zero retrieval accuracy gain.

---

## Blue/Green Zero-Downtime Re-Indexing (Swapping Embeddings or Chunking)

1. **Build new collection/table versioned by schema:** e.g. `policy_chunks_bge_v2` alongside active `policy_chunks_minilm_v1`.
2. **Run CI eval gate against the candidate:** `python lendingclub_credit_rag/evaluate_rag.py --strict` against [golden_eval_set.json](../lendingclub_credit_rag/golden_eval_set.json) (must beat or maintain `Recall@4 >= 85%`, `MRR@4 >= 0.65`, `0` hallucinations).
3. **Flip active alias atomically** via env var / pointer row (`ACTIVE_VECTOR_COLLECTION=policy_chunks_bge_v2`).
4. **Keep previous collection warm for 7 days** for instant 1-env-var rollback if production grounding score drops.
