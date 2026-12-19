import os
import sys
import json
import re
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding='utf-8')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "raw_documents")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed_chunks")
MANIFEST_PATH = os.path.join(BASE_DIR, "metadata_manifest.json")

def clean_html_text(html_content):
    soup = BeautifulSoup(html_content, "html.parser")
    
    # Remove script, style, and navigation tags
    for tag in soup(["script", "style", "noscript", "header", "footer"]):
        tag.decompose()
        
    text = soup.get_text(separator="\n")
    # Normalize multiple whitespaces and excessive newlines
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n\s*\n+', '\n\n', text)
    return text.strip()

def chunk_text(text, chunk_size=1200, overlap=200):
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        
        # Try to break at a paragraph or sentence boundary
        if end < len(text):
            last_break = max(chunk.rfind("\n\n"), chunk.rfind(". "))
            if last_break > chunk_size // 2:
                chunk = chunk[:last_break + 1]
                end = start + len(chunk)
                
        cleaned_chunk = chunk.strip()
        if len(cleaned_chunk) > 100:  # Skip tiny fragments
            chunks.append(cleaned_chunk)
        start = end - overlap
    return chunks

def process_corpus():
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
        
    all_chunks = []
    total_chunk_count = 0
    
    for doc in manifest:
        file_path = os.path.join(RAW_DIR, doc["filename"])
        if not os.path.exists(file_path):
            print(f"⚠️ Missing: {doc['filename']}")
            continue
            
        print(f"📄 Processing & Chunking: {doc['document_title']}...")
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            raw_html = f.read()
            
        cleaned_text = clean_html_text(raw_html)
        doc_chunks = chunk_text(cleaned_text, chunk_size=1200, overlap=200)
        
        for idx, chunk in enumerate(doc_chunks):
            chunk_obj = {
                "chunk_id": f"{doc['document_id']}_{idx:04d}",
                "document_id": doc["document_id"],
                "document_title": doc["document_title"],
                "source": doc["source"],
                "document_type": doc["document_type"],
                "applicable_period": doc["applicable_period"],
                "effective_date": doc["effective_date"],
                "publication_date": doc["publication_date"],
                "authority": doc["authority"],
                "source_url": doc["source_url"],
                "policy_category": doc["policy_category"],
                "chunk_index": idx,
                "text": chunk
            }
            all_chunks.append(chunk_obj)
            
        print(f"   ✅ Generated {len(doc_chunks):,} section-aware chunks.")
        total_chunk_count += len(doc_chunks)
        
    output_path = os.path.join(PROCESSED_DIR, "lendingclub_policy_chunks.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, indent=2)
        
    print(f"\n🎉 Total Knowledge Chunks Created: {total_chunk_count:,}")
    print(f"💾 Master Knowledge Chunks saved to: {output_path}")

if __name__ == "__main__":
    process_corpus()

