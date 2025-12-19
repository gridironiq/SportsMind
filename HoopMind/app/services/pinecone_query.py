"""
Pinecone semantic search stub for HoopMind.

This is wired so that query_engine can call semantic_search(question, top_k).

Right now this is a thin wrapper around Pinecone + OpenAI embeddings.
You still need:
    - PINECONE_API_KEY
    - PINECONE_INDEX_NAME
    - PINECONE_NAMESPACE    (default: "rules")
    - OPENAI_API_KEY
    - EMBEDDING_MODEL    (default: "text-embedding-3-small")

Metadata in your index should include: rule_id, section_id, article_id
so query_engine can match back to Mongo.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List

from dotenv import load_dotenv
from openai import OpenAI
from pinecone import Pinecone

load_dotenv()
logger = logging.getLogger("hoopmind.pinecone_query")
if not logger.handlers:
    handler = logging.StreamHandler()
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
PINECONE_INDEX_NAME = os.getenv("PINECONE_INDEX_NAME", "nfhs-basketball-rules_index")
PINECONE_NAMESPACE = os.getenv("PINECONE_NAMESPACE", "rules")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

_openai_client = OpenAI()
_pc = None
_index = None

if not PINECONE_API_KEY:
    logger.warning("PINECONE_API_KEY not set; semantic search will be disabled.")
else:
    _pc = Pinecone(api_key=PINECONE_API_KEY)
    _index = _pc.Index(PINECONE_INDEX_NAME)
    logger.info("Connected to Pinecone index %s", PINECONE_INDEX_NAME)


def _embed(text: str) -> List[float]:
    resp = _openai_client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=text,
    )
    return resp.data[0].embedding


def semantic_search(question: str, top_k: int = 10) -> List[Dict[str, Any]]:
    """Return Pinecone matches with rule/section/article IDs in metadata.

    Expected metadata keys in your index:
        - rule_id (int)
        - section_id (int)
        - article_id (int)

    query_engine will map these back to Mongo articles.
    """
    if not _index:
        return []

    vec = _embed(question)
    res = _index.query(
        namespace=PINECONE_NAMESPACE,
        vector=vec,
        top_k=top_k,
        include_metadata=True,
    )

    out: List[Dict[str, Any]] = []
    for m in res.matches:
        md = dict(m.metadata or {})
        md["_hm_semantic_score"] = float(m.score)
        # Ensure ints if stored as strings
        for key in ("rule_id", "section_id", "article_id"):
            if key in md and not isinstance(md[key], int):
                try:
                    md[key] = int(md[key])
                except Exception:
                    pass
        out.append(md)

    return out
