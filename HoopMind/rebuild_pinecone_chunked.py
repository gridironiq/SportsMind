"""
Rebuild Pinecone with CHUNKED rule clauses (high-precision retrieval)

What this does:
- Reads articles from MongoDB (hoopmind_db.articles by default)
- Splits each article into small, searchable "clauses" (chunks)
- Embeds each chunk using OpenAI embeddings
- Upserts to Pinecone with metadata that points back to the Mongo article (_id + rule/section/article)
- Uses namespace from .env (PINECONE_NAMESPACE, default "rules")

Why this matters:
- Your current wrong matches happen because full-article embeddings blend multiple concepts.
- Chunking makes Pinecone return the exact sentence/paragraph about "both hands simultaneously", etc.

Usage:
  (venv) python rebuild_pinecone_chunked.py

Optional env toggles:
- CLEAR_NAMESPACE=1   (dangerous: wipes vectors in that namespace before rebuilding)
- MAX_ARTICLES=0      (0=all)
- BATCH_SIZE=96
- CHUNK_MAX_CHARS=420
- CHUNK_OVERLAP_CHARS=80
"""

from __future__ import annotations

import os
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

def _env(name: str, default: str = "") -> str:
    v = os.getenv(name)
    return default if v is None else str(v).strip()

def _env_bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "y", "on")

def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except Exception:
        return default

# ---- ENV (supports your naming)
MONGO_URI = _env("MONGO_URI")
MONGO_DB_NAME = _env("MONGO_DB_NAME", "hoopmind_db")
MONGO_COLLECTION_NAME = _env("MONGO_COLLECTION_NAME", "articles")
RULE_YEAR = _env("RULE_YEAR", "")  # optional filter if field exists

PINECONE_API_KEY = _env("PINECONE_API_KEY")
PINECONE_INDEX_NAME = _env("PINECONE_INDEX_NAME")
PINECONE_NAMESPACE = _env("PINECONE_NAMESPACE", "rules")

EMBEDDING_MODEL = _env("EMBEDDING_MODEL") or _env("OPENAI_EMBED_MODEL") or "text-embedding-3-small"

CLEAR_NAMESPACE = _env_bool("CLEAR_NAMESPACE", False)
MAX_ARTICLES = _env_int("MAX_ARTICLES", 0)
BATCH_SIZE = _env_int("BATCH_SIZE", 96)

CHUNK_MAX_CHARS = _env_int("CHUNK_MAX_CHARS", 420)
CHUNK_OVERLAP_CHARS = _env_int("CHUNK_OVERLAP_CHARS", 80)

# ---- Clients
def get_mongo_collection():
    if not MONGO_URI:
        raise RuntimeError("Missing MONGO_URI in .env")
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=30000)
    client.admin.command("ping")
    return client[MONGO_DB_NAME][MONGO_COLLECTION_NAME]

def get_pinecone_index():
    if not (PINECONE_API_KEY and PINECONE_INDEX_NAME):
        raise RuntimeError("Missing PINECONE_API_KEY or PINECONE_INDEX_NAME in .env")
    from pinecone import Pinecone  # type: ignore
    pc = Pinecone(api_key=PINECONE_API_KEY)
    return pc.Index(PINECONE_INDEX_NAME)

def get_openai_client():
    from openai import OpenAI  # type: ignore
    return OpenAI()

# ---- Chunking
def normalize_ws(s: str) -> str:
    return " ".join((s or "").split()).strip()

def split_paragraphs(text: str) -> List[str]:
    # Keep rulebook structure as much as possible
    raw = (text or "").strip()
    if not raw:
        return []
    blocks = re.split(r"\n\s*\n", raw)
    out = []
    for b in blocks:
        b = normalize_ws(b)
        if b:
            out.append(b)
    return out

def chunk_text(text: str, max_chars: int, overlap: int) -> List[str]:
    text = normalize_ws(text)
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + max_chars)
        chunk = text[start:end]
        chunks.append(chunk.strip())
        if end == n:
            break
        start = max(0, end - overlap)
    # de-dup near-identical tail chunks
    dedup = []
    for c in chunks:
        if not dedup:
            dedup.append(c)
        else:
            if c == dedup[-1]:
                continue
            dedup.append(c)
    return dedup

def build_chunks(article_text: str) -> List[str]:
    # paragraph-first chunking
    paras = split_paragraphs(article_text)
    if not paras:
        return []
    all_chunks: List[str] = []
    for p in paras:
        all_chunks.extend(chunk_text(p, CHUNK_MAX_CHARS, CHUNK_OVERLAP_CHARS))
    # keep them reasonably unique
    uniq = []
    seen = set()
    for c in all_chunks:
        key = c.lower()
        if key in seen:
            continue
        seen.add(key)
        uniq.append(c)
    return uniq

# ---- Embeddings + upsert
def embed_batch(client, texts: List[str]) -> List[List[float]]:
    resp = client.embeddings.create(model=EMBEDDING_MODEL, input=texts)
    return [list(d.embedding) for d in resp.data]

def article_filter_query(col) -> Dict[str, Any]:
    # Only filter by rule_year if the field exists and RULE_YEAR is set
    if not RULE_YEAR:
        return {}
    try:
        has = col.find_one({"rule_year": {"$exists": True}}, {"_id": 1})
        return {"rule_year": RULE_YEAR} if has else {}
    except Exception:
        return {}

def build_vector_id(article: Dict[str, Any], chunk_idx: int) -> str:
    ry = str(article.get("rule_year") or "")
    rn = str(article.get("rule_number") or "")
    sn = str(article.get("section_number") or "")
    an = str(article.get("article_number") or "")
    mid = str(article.get("_id"))
    # stable + unique
    return f"{ry}|{rn}|{sn}|{an}|{mid}|c{chunk_idx}"

def build_metadata(article: Dict[str, Any], chunk_text: str, chunk_idx: int) -> Dict[str, Any]:
    return {
        "mongo_id": str(article.get("_id")),
        "rule_year": str(article.get("rule_year") or ""),
        "rule_number": str(article.get("rule_number") or ""),
        "section_number": str(article.get("section_number") or ""),
        "article_number": str(article.get("article_number") or ""),
        "rule_title": str(article.get("rule_title") or ""),
        "section_title": str(article.get("section_title") or ""),
        "chunk_index": int(chunk_idx),
        "chunk_text": chunk_text,  # keep for debugging / future UI
        # helpful extra signals if you have them
        "tags": article.get("tags") or [],
        "key_line": str(article.get("key_line") or ""),
    }

def batched(iterable: List[Any], n: int) -> Iterable[List[Any]]:
    for i in range(0, len(iterable), n):
        yield iterable[i:i+n]

def main():
    col = get_mongo_collection()
    idx = get_pinecone_index()
    oa = get_openai_client()

    if CLEAR_NAMESPACE:
        print(f"[Rebuild] Clearing Pinecone namespace '{PINECONE_NAMESPACE}' (delete_all=True)...")
        idx.delete(delete_all=True, namespace=PINECONE_NAMESPACE)
        time.sleep(1.0)

    q = article_filter_query(col)
    cursor = col.find(q, {
        "_id": 1,
        "rule_year": 1,
        "rule_number": 1,
        "rule_title": 1,
        "section_number": 1,
        "section_title": 1,
        "article_number": 1,
        "article_text": 1,
        "tags": 1,
        "key_line": 1,
    })

    articles: List[Dict[str, Any]] = []
    for doc in cursor:
        if not doc.get("article_text"):
            continue
        articles.append(doc)
        if MAX_ARTICLES and len(articles) >= MAX_ARTICLES:
            break

    print(f"[Rebuild] Articles loaded: {len(articles)}")

    vectors_total = 0
    upserted_total = 0

    for a_idx, article in enumerate(articles, 1):
        chunks = build_chunks(str(article.get("article_text") or ""))
        if not chunks:
            continue

        vectors_total += len(chunks)

        # embed + upsert in batches
        for chunk_batch in batched(list(enumerate(chunks)), BATCH_SIZE):
            texts = [t for _, t in chunk_batch]
            embs = embed_batch(oa, texts)

            vectors = []
            for (chunk_i, chunk_text), emb in zip(chunk_batch, embs):
                vid = build_vector_id(article, chunk_i)
                md = build_metadata(article, chunk_text, chunk_i)
                vectors.append({"id": vid, "values": emb, "metadata": md})

            idx.upsert(vectors=vectors, namespace=PINECONE_NAMESPACE)
            upserted_total += len(vectors)

        if a_idx % 50 == 0:
            print(f"[Rebuild] Progress: {a_idx}/{len(articles)} articles, upserted={upserted_total}")

    print(f"[Rebuild] Done. total_chunks={vectors_total}, upserted={upserted_total}, namespace={PINECONE_NAMESPACE}")

if __name__ == "__main__":
    main()
