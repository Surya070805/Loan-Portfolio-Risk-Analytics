"""Vector store adapter abstraction decoupling Hybrid RAG from ChromaDB.

Allows zero-rewrite migration from local ChromaDB -> Neon pgvector -> Pinecone / Qdrant
by changing VECTOR_BACKEND and providing the corresponding connection credentials.
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class VectorStoreAdapter(ABC):
    """Common contract for dense vector similarity backends."""

    @abstractmethod
    def count(self) -> int:
        """Return total indexed vector count."""

    @abstractmethod
    def query(
        self,
        embedding: List[float],
        top_k: int = 4,
        where: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Return top-k nearest chunks with score, text, and metadata."""


class ChromaVectorStore(VectorStoreAdapter):
    """Active local persistent backend (ideal for 2,100 chunks, zero extra infra)."""

    def __init__(self, collection: Any):
        self.collection = collection

    def count(self) -> int:
        return int(self.collection.count())

    def query(
        self,
        embedding: List[float],
        top_k: int = 4,
        where: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        kwargs: Dict[str, Any] = {"query_embeddings": [embedding], "n_results": top_k}
        if where:
            kwargs["where"] = where
        res = self.collection.query(**kwargs)
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]
        return [
            {"text": doc, "metadata": meta, "score": round(max(0.0, 1.0 - float(dist)), 4)}
            for doc, meta, dist in zip(docs, metas, dists)
        ]


class PgVectorStore(VectorStoreAdapter):
    """Extension stub for Neon PostgreSQL `pgvector` (best next step before Pinecone)."""

    def __init__(self, database_url: Optional[str] = None, table_name: str = "policy_chunks"):
        self.database_url = database_url or os.getenv("DATABASE_URL", "")
        self.table_name = table_name
        if not self.database_url:
            raise ValueError("DATABASE_URL is required for PgVectorStore.")

    def count(self) -> int:
        raise NotImplementedError("Enable pgvector extension in Neon (`CREATE EXTENSION vector;`) and wire psycopg query.")

    def query(self, embedding: List[float], top_k: int = 4, where: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError("Use `ORDER BY embedding <=> $1 LIMIT $2` against Neon pgvector table.")


class PineconeVectorStore(VectorStoreAdapter):
    """Extension stub for managed Pinecone (justified only at multi-tenant / >1M chunk scale)."""

    def __init__(self, api_key: Optional[str] = None, index_name: str = "lendingclub-policy"):
        self.api_key = api_key or os.getenv("PINECONE_API_KEY", "")
        self.index_name = index_name
        if not self.api_key:
            raise ValueError("PINECONE_API_KEY is required for PineconeVectorStore.")

    def count(self) -> int:
        raise NotImplementedError("Install pinecone client and call index.describe_index_stats().")

    def query(self, embedding: List[float], top_k: int = 4, where: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError("Call index.query(vector=embedding, top_k=top_k, filter=where, include_metadata=True).")
