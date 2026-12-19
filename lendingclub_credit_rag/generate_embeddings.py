import os
import sys
import json
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
chunks_path = os.path.join(BASE_DIR, "processed_chunks", "lendingclub_policy_chunks.json")
emb_path = os.path.join(BASE_DIR, "processed_chunks", "embeddings.npy")

if os.path.exists(emb_path):
    print("Embeddings already exist!")
    sys.exit(0)

print("Loading chunks...")
with open(chunks_path, 'r', encoding='utf-8') as f:
    chunks = json.load(f)

texts = [c['text'] for c in chunks]
print(f"Loaded {len(texts)} chunks. Loading sentence-transformers model...")

from sentence_transformers import SentenceTransformer
# Use lightweight, fast model
model = SentenceTransformer('all-MiniLM-L6-v2')

print("Encoding chunks into dense vectors...")
embeddings = model.encode(texts, batch_size=64, show_progress_bar=True, normalize_embeddings=True)

np.save(emb_path, embeddings)
print(f"✅ Generated and saved embeddings with shape {embeddings.shape} to {emb_path}")
