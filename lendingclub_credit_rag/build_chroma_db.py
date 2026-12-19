import os
import sys
import json
import numpy as np
import chromadb

sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHUNKS_PATH = os.path.join(BASE_DIR, "processed_chunks", "lendingclub_policy_chunks.json")
EMB_PATH = os.path.join(BASE_DIR, "processed_chunks", "embeddings.npy")
CHROMA_PATH = os.path.join(BASE_DIR, "chroma_db")

print("Initializing persistent ChromaDB client at:", CHROMA_PATH)
client = chromadb.PersistentClient(path=CHROMA_PATH)

# Create or get collection
collection_name = "lendingclub_credit_policy"
try:
    client.delete_collection(name=collection_name)
    print(f"Cleared existing collection '{collection_name}'")
except Exception:
    pass

collection = client.create_collection(
    name=collection_name,
    metadata={"hnsw:space": "cosine"}
)

print("Loading chunks and embeddings...")
with open(CHUNKS_PATH, 'r', encoding='utf-8') as f:
    chunks = json.load(f)

embeddings = np.load(EMB_PATH)

print(f"Indexing {len(chunks)} chunks into ChromaDB...")

# Prepare batch insert
batch_size = 500
for i in range(0, len(chunks), batch_size):
    end_i = min(i + batch_size, len(chunks))
    b_chunks = chunks[i:end_i]
    b_embs = embeddings[i:end_i].tolist()
    
    ids = [c.get('chunk_id', f"chunk_{idx}") for idx, c in zip(range(i, end_i), b_chunks)]
    documents = [c['text'] for c in b_chunks]
    metadatas = [{
        "doc_id": c.get('document_id', c.get('doc_id', '')),
        "document_id": c.get('document_id', c.get('doc_id', '')),
        "source_title": c.get('document_title', c.get('source_title', '')),
        "document_title": c.get('document_title', c.get('source_title', '')),
        "document_type": c.get('document_type', ''),
        "authority": c.get('authority', ''),
        "effective_date": c.get('effective_date', ''),
        "applicable_period": c.get('applicable_period', ''),
        "primary_topic": c.get('policy_category', c.get('primary_topic', '')),
        "policy_category": c.get('policy_category', c.get('primary_topic', '')),
        "source_url": c.get('source_url', '') or '',
        "chunk_index": int(c.get('chunk_index', idx))
    } for idx, c in zip(range(i, end_i), b_chunks)]
    
    collection.add(
        ids=ids,
        embeddings=b_embs,
        documents=documents,
        metadatas=metadatas
    )
    print(f"  Indexed batch {i} to {end_i}...")

print(f"✅ ChromaDB successfully indexed! Total documents in vector DB: {collection.count()}")

# Quick test query
test_res = collection.query(
    query_embeddings=[embeddings[0].tolist()],
    n_results=2
)
print("ChromaDB query test verified:", len(test_res['ids'][0]), "results returned.")
