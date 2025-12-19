"""
Generate a HoopMind regression test pack from MongoDB articles.

Creates a CSV with "ground truth" expected IDs taken directly from the articles collection,
so you don't have to manually craft expected mappings question-by-question.

Default behavior generates TWO question variants per article:
1) quote-based: uses the first ~180 chars of rule text (very deterministic)
2) tag-based: uses semantic tags (more natural)

Usage:
  python tools/generate_test_pack.py --out tests/test_pack_auto.csv --limit 0
"""

from __future__ import annotations

import argparse
import csv
import os
import re
from dataclasses import dataclass
from typing import Dict, Any, Iterable, List, Optional, Tuple

from dotenv import load_dotenv
from pymongo import MongoClient


def _clean_ws(s: str) -> str:
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _strip_art_prefix(text: str) -> str:
    # Remove leading "ART. 12 ..." or "ART. 12. ..." without destroying content
    t = text.strip()
    t = re.sub(r"^\s*ART\.\s*\d+\s*\.{0,3}\s*", "", t, flags=re.IGNORECASE)
    return t.strip()


def _first_chunk(text: str, max_chars: int = 180) -> str:
    t = _clean_ws(text)
    t = _strip_art_prefix(t)
    if len(t) <= max_chars:
        return t
    # Cut at word boundary
    cut = t[:max_chars]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut + "…"


def _tags_to_question(tags: List[str]) -> Optional[str]:
    tags = [t.strip() for t in (tags or []) if str(t).strip()]
    if not tags:
        return None
    # Use up to 3 tags to form a natural query
    pick = tags[:3]
    if len(pick) == 1:
        return f"In NFHS basketball, what is the rule regarding {pick[0]}?"
    if len(pick) == 2:
        return f"In NFHS basketball, what is the ruling for {pick[0]} involving {pick[1]}?"
    return f"In NFHS basketball, what is the rule about {pick[0]} / {pick[1]} / {pick[2]}?"


def _quote_to_question(text: str) -> str:
    chunk = _first_chunk(text, 180)
    return f'Explain the NFHS basketball rule that states: "{chunk}"'


def _safe_int(val: Any) -> Optional[int]:
    try:
        if val is None:
            return None
        return int(val)
    except Exception:
        return None


def iter_articles(
    mongo_uri: str,
    db_name: str,
    collection_name: str,
    limit: int = 0,
) -> Iterable[Dict[str, Any]]:
    client = MongoClient(mongo_uri)
    col = client[db_name][collection_name]

    projection = {
        "rule_id": 1,
        "section_id": 1,
        "article_id": 1,
        "rule_year": 1,
        "rule_number": 1,
        "section_number": 1,
        "article_number": 1,
        "rule_title": 1,
        "section_title": 1,
        "article_text": 1,
        "tags": 1,
    }

    cursor = col.find({}, projection=projection).sort(
        [("rule_id", 1), ("section_id", 1), ("article_id", 1)]
    )

    if limit and limit > 0:
        cursor = cursor.limit(limit)

    for doc in cursor:
        yield doc


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, help="Output CSV path")
    parser.add_argument("--limit", type=int, default=0, help="0 = all, else limit docs")
    parser.add_argument(
        "--variants",
        default="quote,tags",
        help="Comma list: quote,tags (default: quote,tags)",
    )
    args = parser.parse_args()

    mongo_uri = os.getenv("MONGODB_URI", "").strip()
    db_name = os.getenv("MONGODB_DB", "hoopmind_db").strip()
    col_name = os.getenv("MONGODB_COLLECTION", "articles").strip()

    if not mongo_uri:
        raise SystemExit("Missing MONGODB_URI in environment/.env")

    variants = [v.strip().lower() for v in args.variants.split(",") if v.strip()]
    if not variants:
        variants = ["quote", "tags"]

    out_path = args.out
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    rows: List[Dict[str, Any]] = []
    test_num = 0

    for doc in iter_articles(mongo_uri, db_name, col_name, limit=args.limit):
        rule_id = _safe_int(doc.get("rule_id"))
        section_id = _safe_int(doc.get("section_id"))
        article_id = _safe_int(doc.get("article_id"))
        article_text = (doc.get("article_text") or "").strip()
        tags = doc.get("tags") or []

        # Skip empty
        if not (rule_id and section_id and article_id and article_text):
            continue

        for variant in variants:
            question = None
            if variant == "quote":
                question = _quote_to_question(article_text)
            elif variant == "tags":
                question = _tags_to_question(tags) or _quote_to_question(article_text)
            else:
                continue

            test_num += 1
            rows.append(
                {
                    "test_id": f"T{test_num:05d}",
                    "variant": variant,
                    "question": question,
                    "expected_rule_year": doc.get("rule_year") or "",
                    "expected_rule_id": rule_id,
                    "expected_section_id": section_id,
                    "expected_article_id": article_id,
                    "expected_rule_number": doc.get("rule_number") or "",
                    "expected_section_number": doc.get("section_number") or "",
                    "expected_article_number": doc.get("article_number") or "",
                    "expected_rule_title": doc.get("rule_title") or "",
                    "expected_section_title": doc.get("section_title") or "",
                }
            )

    fieldnames = list(rows[0].keys()) if rows else []
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"[OK] Wrote {len(rows)} tests → {out_path}")


if __name__ == "__main__":
    main()
