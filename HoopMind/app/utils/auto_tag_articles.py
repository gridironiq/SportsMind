"""
Auto-tag NFHS articles for HoopMind based on rule_number and section_title.

Usage (from your venv, with .env loaded):

    python auto_tag_articles.py

This will:
- Connect to Mongo using MONGO_URI, MONGO_DB_NAME, MONGO_COLLECTION_NAME
- Iterate through all articles
- Infer tags like "equipment", "court_layout", "behavior", "technical_foul", etc.
- Merge inferred tags with any existing tags on the document.
"""

import os
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI")
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME")
MONGO_COLLECTION_NAME = os.getenv("MONGO_COLLECTION_NAME")

# Safety: set to True to see what would happen without writing to DB
DRY_RUN = False


def get_collection():
    client = MongoClient(MONGO_URI)
    db = client[MONGO_DB_NAME]
    return db[MONGO_COLLECTION_NAME]


def normalize_tags(raw):
    """
    Ensure we always work with a lowercase set of tags.
    Existing tags may be a list or comma-separated string.
    """
    if not raw:
        return set()

    if isinstance(raw, str):
        parts = [t.strip().lower() for t in raw.split(",") if t.strip()]
        return set(parts)

    if isinstance(raw, (list, tuple)):
        return set(str(t).strip().lower() for t in raw if str(t).strip())

    # Fallback for any weird types
    return set(str(raw).strip().lower()) if str(raw).strip() else set()


def infer_tags(doc):
    """
    Infer tags based on rule_number, rule_title, section_title, and article_text.

    Tag vocabulary is aligned with INTENT_PREFERRED_TAGS in query_engine.py:
    - "equipment", "court_markings", "dimensions", "court_layout",
      "basket_backboard", "line_markings"
    - "behavior", "violation", "foul", "personal_foul", "technical_foul",
      "unsporting", "contact", "player_action"
    """
    tags = set()

    rule_number = str(doc.get("rule_number", "")).strip()
    rule_title = (doc.get("rule_title") or "").upper()
    section_title = (doc.get("section_title") or "").upper()
    article_text = (doc.get("article_text") or "").upper()

    # -------------------------
    # Rule-wide defaults
    # -------------------------
    if rule_number == "1":
        # Court and Equipment
        tags.update({"equipment", "court_layout"})
    elif rule_number == "2":
        # Officials and Duties (still about behavior, but not fouls)
        tags.update({"behavior", "player_action"})
    elif rule_number in {"3", "4", "5", "6", "7", "8"}:
        # Players, definitions, timing, live/dead ball, OOB, FT – all gameplay behavior
        tags.update({"behavior", "player_action"})
    elif rule_number == "9":
        # Violations
        tags.update({"behavior", "violation"})
    elif rule_number == "10":
        # Fouls
        tags.update({"behavior", "foul"})

    # -------------------------
    # Equipment / court markings by section
    # -------------------------
    equipment_keywords = [
        "COURT", "EQUIPMENT", "BACKBOARD", "BASKET", "RING", "GOAL",
        "LINES", "MARKINGS", "CENTER CIRCLE", "FREE-THROW", "FREE THROW",
        "THREE-POINT", "3-POINT", "LANE", "RESTRICTED AREA"
    ]
    if any(k in section_title for k in equipment_keywords) or any(
        k in rule_title for k in equipment_keywords
    ):
        tags.add("equipment")

    if any(k in section_title for k in ["LINE", "LINES", "MARKING", "MARKINGS"]):
        tags.update({"court_markings", "line_markings"})

    if any(k in section_title for k in ["BACKBOARD", "BASKET", "RING", "GOAL"]):
        tags.add("basket_backboard")

    # If the section mentions dimensions/measurements
    if any(k in section_title for k in ["DIMENSION", "DIMENSIONS", "MEASUREMENT", "INCH", "FOOT", "FEET"]):
        tags.add("dimensions")

    # -------------------------
    # Behavior / violation by section/article wording
    # -------------------------
    if "VIOLATION" in section_title or "VIOLATION" in article_text:
        tags.update({"behavior", "violation"})

    if "FOUL" in section_title or "FOUL" in article_text:
        tags.add("foul")

    if "TECHNICAL" in section_title or "TECHNICAL FOUL" in article_text:
        tags.update({"behavior", "technical_foul"})

    if "PERSONAL FOUL" in section_title or "PERSONAL FOUL" in article_text:
        tags.update({"behavior", "personal_foul", "contact"})

    if "UNSPORTSMANLIKE" in section_title or "UNSPORTING" in section_title or \
       "UNSPORTSMANLIKE" in article_text or "UNSPORTING" in article_text:
        tags.update({"behavior", "unsporting"})

    # General player action words
    if any(k in article_text for k in [
        "PLAYER", "CONTACT", "SCREEN", "CHARGE", "BLOCK",
        "REACH-IN", "GRASP THE RING", "HANG ON THE RIM",
        "DUNK", "ILLEGAL"
    ]):
        tags.update({"behavior", "player_action"})

    # Contact-specific
    if "CONTACT" in section_title or "CONTACT" in article_text:
        tags.add("contact")

    return tags


def main():
    col = get_collection()
    total = col.count_documents({})
    print(f"Found {total} articles. DRY_RUN = {DRY_RUN}")

    updated_count = 0

    for doc in col.find({}):
        existing = normalize_tags(doc.get("tags"))
        inferred = infer_tags(doc)

        combined = existing | inferred
        if combined != existing:
            updated_count += 1
            print(
                f"[UPDATE] _id={doc['_id']}, "
                f"rule={doc.get('rule_number')} sec={doc.get('section_number')} "
                f"old={sorted(existing)} new={sorted(combined)}"
            )

            if not DRY_RUN:
                col.update_one(
                    {"_id": doc["_id"]},
                    {"$set": {"tags": sorted(combined)}}
                )

    print(f"Done. Documents updated: {updated_count} / {total}")


if __name__ == "__main__":
    main()
