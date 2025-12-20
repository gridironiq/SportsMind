# app/services/query_engine.py
"""
HoopMind Rule Query Engine (drop-in, tuned)

What this module does:
- Loads config from .env
- Retrieves candidate rules from MongoDB ($text search) and Pinecone (semantic search)
- Detects "issue intent" (Correctable Error, OOB airborne, Coach conduct, court/equipment, etc.)
- Applies routing priors so the right rules & sections win
- Builds the Option B "boxed panels" UI layout:
    Quick Ruling / Layman Terms / Official Adjudication / Rule Basis

Return signature (used by routes.py):
    article, interpretation_html, rule_snapshot, referee_view = get_rule_answer(question)
"""

import os
import re
import math
import html
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

# Mongo
from pymongo import MongoClient
from pymongo.errors import OperationFailure

load_dotenv()


# -----------------------------
# Helpers / Env
# -----------------------------

def _env(*names: str, default: Optional[str] = None) -> Optional[str]:
    """Return the first non-empty env var value from names."""
    for n in names:
        v = os.getenv(n)
        if v and str(v).strip():
            return str(v).strip()
    return default


MONGODB_URI = _env("MONGODB_URI", "MONGO_URI", "MONGODB_ATLAS_URI")
MONGODB_DB = _env("MONGODB_DB", "MONGO_DB", default="hoopmind_db")
MONGODB_COLLECTION = _env("MONGODB_COLLECTION", "MONGO_COLLECTION", default="articles")

TEXT_INDEX_NAME = _env("MONGO_TEXT_INDEX_NAME", default="text_search_index")

PINECONE_INDEX_NAME = _env("PINECONE_INDEX_NAME", default="nfhs-basketball-rules-index")
PINECONE_NAMESPACE = _env("PINECONE_NAMESPACE", default="rules")

TOP_K_MONGO = int(_env("TOP_K_MONGO", default="35"))
TOP_K_PINECONE = int(_env("TOP_K_PINECONE", default="40"))
MAX_FINAL_CANDIDATES = int(_env("MAX_FINAL_CANDIDATES", default="50"))


# -----------------------------
# Mongo Singleton
# -----------------------------

_mongo_client: Optional[MongoClient] = None
_mongo_col = None


def _get_mongo_collection():
    """Return a pymongo Collection or None if Mongo isn't configured."""
    global _mongo_client, _mongo_col
    if _mongo_col is not None:
        return _mongo_col

    if not MONGODB_URI:
        return None

    _mongo_client = MongoClient(MONGODB_URI)
    db = _mongo_client[MONGODB_DB]
    _mongo_col = db[MONGODB_COLLECTION]

    # Ensure text index exists (best-effort; don't crash app if it fails)
    try:
        _mongo_col.create_index(
            [
                ("rule_title", "text"),
                ("section_title", "text"),
                ("key_line", "text"),
                ("article_text", "text"),
                ("article_text_full", "text"),
                ("tags", "text"),
            ],
            name=TEXT_INDEX_NAME,
            default_language="english",
        )
    except OperationFailure as e:
        # 85 = IndexOptionsConflict (usually means index already exists differently)
        if getattr(e, "code", None) != 85:
            print(f"[HoopMind] Could not create/verify text index: {e!r}")

    return _mongo_col


def get_mongo_collection():
    """Public alias used by tools/scripts and older versions of the code."""
    return _get_mongo_collection()


# -----------------------------
# Intent detection + priors
# -----------------------------

_INTENTS = {
    "correctable_error": [
        r"\bcorrectable error\b",
        r"\b2-10\b",
        r"\bwrong shooter\b",
        r"\bbonus\b.*\bnot\b.*\bawarded\b",
        r"\bmerited\b.*\bfree throw\b.*\bnot\b.*\bawarded\b",
        r"\bunmerited\b.*\bfree throw\b",
        r"\bnot notified\b",
        r"\bshould have shot\b",
        r"\bshot the wrong\b",
    ],
    "oob_airborne": [
        r"\bout of bounds\b",
        r"\bjumps?\b.*\bout of bounds\b",
        r"\bairborne\b",
        r"\btouches?\b.*\bball\b.*\bin the air\b",
        r"\blast (spot|place)\b.*\btouched\b",
    ],
    "coach_conduct": [
        r"\bcoach\b.*\bwalks?\b.*\bfloor\b",
        r"\bcoach\b.*\bonto\b.*\bcourt\b",
        r"\bprotest\b",
        r"\bargue\b.*\bcall\b",
        r"\bbench\b.*\btechnical\b",
    ],
    "illegal_dribble_two_hands": [
        r"\bdribbl\w+\b.*\btwo hands\b",
        r"\bdribbl\w+\b.*\bboth hands\b",
    ],
    # NEW: pregame / warmup dunk intent
    "pregame_dunk": [
        r"\bdunk\w*\b.*\bwarm-?ups?\b",
        r"\bwarm-?ups?\b.*\bdunk\w*\b",
        r"\bpregame\b.*\bdunk\w*\b",
        r"\bdunk\w*\b.*\bpregame\b",
        r"\bpre-?game\b.*\bdunk\w*\b",
    ],
    "court_markings_equipment": [
        r"\bcourt_markings\b",
        r"\bline_markings\b",
        r"playing court",
        r"\bsidelines?\b",
        r"\bend lines?\b",
        r"division line",
        r"restraining circle",
        r"three-?point line",
        r"free-throw lane",
        r"lane-?space",
        r"\bbackboards?\b",
        r"\bbasket(?:\s+ring)?\b",
        r"\brim\b",
        r"\bnet\b",
        r"\bofficial court\b",
        r"\bunofficial court\b",
    ],
}


def detect_intent(question: str) -> str:
    """Heuristic intent detection with some hard-coded special cases."""
    q = (question or "").lower()

    # --- SPECIAL CASES (more specific first) ---

    # basket_backboard involving equipment / out of bounds cluster
    if "basket_backboard" in q and "equipment" in q:
        return "basket_backboard_equipment"

    # equipment involving out of bounds
    if "equipment" in q and "out of bounds" in q:
        return "equipment_oob"

    # generic "rule regarding equipment"
    if "rule regarding equipment" in q or "regarding equipment" in q:
        return "equipment_generic"

    # Very common natural-language phrasing for this case
    if "dunk" in q and ("warmup" in q or "warmups" in q or "warm-ups" in q or "warm ups" in q or "pregame" in q or "pre-game" in q):
        return "pregame_dunk"

    # --- Generic pattern-based intents ---
    for intent, patterns in _INTENTS.items():
        hits = 0
        for p in patterns:
            if re.search(p, q):
                hits += 1
        if intent in ("illegal_dribble_two_hands", "pregame_dunk") and hits >= 1:
            return intent
        if hits >= 2:
            return intent

    return "none"


def expand_query(question: str, intent: str) -> str:
    q = (question or "").strip()
    if intent == "correctable_error":
        return (
            f"{q} | correctable error Rule 2-10 | wrong shooter | merited FT not awarded | "
            "unmerited FT awarded | bonus not awarded"
        )
    if intent == "oob_airborne":
        return (
            f"{q} | Rule 7 out of bounds | airborne player status last spot touched | "
            "out-of-bounds player touching ball | Rule 4-35"
        )
    if intent == "coach_conduct":
        return (
            f"{q} | bench technical | coach conduct technical | Rule 10 administrative technical coach | "
            "leaving coaching box"
        )
    if intent == "illegal_dribble_two_hands":
        return (
            f"{q} | illegal dribble | double dribble | two hands simultaneously | "
            "Rule 4 dribble definition | Rule 9 violations"
        )
    if intent == "pregame_dunk":
        return (
            f"{q} | pregame dunk | warmup dunk | dunking during warmups | "
            "Rule 10 player technical | dead ball dunk technical foul"
        )
    if intent == "equipment_oob":
        return (
            f"{q} | Rule 1 equipment | basket, backboard, support, ring, net causing out of bounds | "
            "ball touching supports behind backboard | basket or backboard making ball out of bounds | "
            "Rule 1-5 equipment, Rule 1-7 basket backboard"
        )
    if intent == "basket_backboard_equipment":
        return (
            f"{q} | Rule 1 basket and backboard specifications | basket ring, backboard markings, padding, supports | "
            "Rule 1-7 basket/backboard, Rule 1-8 padding | basket, ring, backboard equipment"
        )
    if intent == "equipment_generic":
        return (
            f"{q} | Rule 1-5 equipment specifications | basket, backboard, supports, ring, net | "
            "equipment causing ball out of bounds | lane line and semicircle same color as three-point line"
        )
    return q


def _rule_prior_boost(intent: str, doc: Dict[str, Any]) -> float:
    """Additive boost so the right rule & section family wins for known intents."""
    rule_id = str(doc.get("rule_id") or "")
    section_id = str(doc.get("section_id") or "")
    section_title = (doc.get("section_title") or "").lower()
    rule_title = (doc.get("rule_title") or "").lower()
    tags_list = doc.get("tags") or []
    if isinstance(tags_list, str):
        tags_list = [tags_list]
    tags = " ".join(tags_list).lower()
    body = (
        (doc.get("article_text_full") or "")
        + " "
        + (doc.get("article_text") or "")
    ).lower()

    # --- Correctable error / OOB / coach conduct / dribble intents (existing) ---

    if intent == "correctable_error":
        if rule_id == "2" or "correctable" in rule_title or "correctable" in section_title or "correctable" in tags:
            return 0.35
        return -0.10

    if intent == "oob_airborne":
        if rule_id == "7" or "out-of-bounds" in rule_title or "out of bounds" in rule_title:
            return 0.30
        if rule_id == "4" and ("location" in section_title or "location" in rule_title):
            return 0.10
        return -0.05

    if intent == "coach_conduct":
        if rule_id == "10" or "technical" in tags or "bench" in tags or "technical" in section_title:
            return 0.25
        return -0.05

    if intent == "illegal_dribble_two_hands":
        if rule_id in ("4", "9") or "dribble" in tags or "dribble" in section_title:
            return 0.18
        return -0.02

    # --- NEW: pregame / warmup dunk (Rule 10, player technical) ---

    if intent == "pregame_dunk":
        boost = 0.0

        # Strongly prefer Rule 10 (Player Technicals cluster)
        if rule_id == "10":
            boost += 0.70
        else:
            boost -= 0.40

        # Extra credit if the article actually talks about dunking/stuffing
        if "dunk" in body or "stuff" in body:
            boost += 0.60

        # And even more if it references warmups / pregame / dead ball situations
        if "warmup" in body or "warm-ups" in body or "warm ups" in body or "warmups" in body or "pregame" in body or "pre-game" in body:
            boost += 0.40
        if "dead ball" in body:
            boost += 0.15

        # Slight edge to sections that look like player technicals
        if "player technical" in section_title:
            boost += 0.20

        return boost

    # --- Court markings / equipment cluster (Rule 1, prefer sections 2,3,4,5) ---

    if intent == "court_markings_equipment":
        if rule_id != "1":
            return -0.80
        # Heavily prefer Rule 1 Sections 2,3,4,5; mild for 7,8; penalize “other” sections like 6,11,15.
        if section_id in ("2", "3", "4", "5"):
            return 1.60
        if section_id in ("7", "8"):
            return 1.20
        if section_id in ("6", "11", "15"):
            return 0.20
        return 0.80

    # --- Equipment involving out of bounds (Rule 1, prefer Section 5) ---

    if intent == "equipment_oob":
        if rule_id != "1":
            return -0.90
        if section_id == "5":
            return 1.80
        if section_id in ("7", "8"):
            return 1.40
        if section_id in ("11", "15"):
            return 0.20
        return 0.90

    # --- Basket/backboard equipment cluster (Rule 1, prefer Sections 7 & 8) ---

    if intent == "basket_backboard_equipment":
        if rule_id != "1":
            return -0.90
        if section_id == "7":
            return 1.90
        if section_id == "8":
            return 1.60
        if section_id == "5":
            return 0.50
        return 0.90

    # --- Generic “equipment” intent (Rule 1, prefer Section 5, then 7 & 8) ---

    if intent == "equipment_generic":
        if rule_id != "1":
            return -0.80
        if section_id == "5":
            return 1.70
        if section_id in ("7", "8"):
            return 1.30
        return 0.80

    return 0.0


# -----------------------------
# Retrieval: Mongo
# -----------------------------

def extract_quoted_excerpt(question: str) -> str:
    """Extract a quoted excerpt (between double quotes) from a question, if present."""
    if not question:
        return ""
    # Straight quotes
    m = re.search(r'"([^"]{20,})"', question)
    if not m:
        # Smart quotes
        m = re.search(r"[“”]([^“”]{20,})[“”]", question)
    if not m:
        return ""
    excerpt = " ".join(m.group(1).split())
    # Keep it reasonably short for regex performance (still distinctive enough)
    if len(excerpt) > 180:
        excerpt = excerpt[:180].rstrip()
    return excerpt


def _mongo_excerpt_search(excerpt: str, limit: int = 10) -> List[Dict[str, Any]]:
    """
    Fuzzy Mongo search for a quoted rule excerpt.

    Instead of requiring the entire quoted text to match exactly (which breaks on
    ellipses, line breaks, punctuation, etc.), we:
      - normalize the excerpt
      - extract meaningful words
      - require several of those words to appear in the same article
    """
    col = get_mongo_collection()
    if col is None or not excerpt:
        return []

    # Normalize and tokenize
    norm = (
        excerpt.replace("…", " ")
        .replace("—", " ")
        .replace("–", " ")
    ).lower()
    words = re.findall(r"[a-z0-9']+", norm)

    # Simple stopword filter and min length
    stop = {
        "the", "and", "or", "of", "to", "a", "an", "in", "on", "for",
        "with", "at", "by", "from", "as", "is", "are", "be", "shall",
        "that", "this", "there", "it", "its", "each", "any"
    }
    tokens = [w for w in words if len(w) >= 4 and w not in stop]

    # Take the first few "anchor" words from the excerpt
    anchor = tokens[:6]
    if not anchor:
        return []

    # Build a query that requires ALL anchor words to appear in either
    # article_text or article_text_full.
    clauses = []
    for w in anchor:
        pat = re.escape(w)
        clauses.append({
            "$or": [
                {"article_text": {"$regex": pat, "$options": "i"}},
                {"article_text_full": {"$regex": pat, "$options": "i"}},
            ]
        })

    query = {"$and": clauses}

    try:
        docs = list(col.find(query).limit(int(limit)))
    except Exception as e:
        print(f"[HoopMind] Excerpt search failed: {e!r}")
        return []

    # Give these a strong synthetic score so they win reranking
    for d in docs:
        text = (d.get("article_text") or d.get("article_text_full") or "").lower()
        match_count = sum(1 for w in anchor if w in text)
        d["_score"] = 8.0 + match_count  # high so excerpt matches dominate
        d["_source"] = "mongo_excerpt"

    return docs


def _mongo_search(question: str, intent: str) -> List[Dict[str, Any]]:
    col = _get_mongo_collection()
    if col is None:
        return []

    expanded = expand_query(question, intent)
    docs: List[Dict[str, Any]] = []
    try:
        cursor = (
            col.find({"$text": {"$search": expanded}}, {"score": {"$meta": "textScore"}})
            .sort([("score", {"$meta": "textScore"})])
            .limit(TOP_K_MONGO)
        )
        for d in cursor:
            d["_source"] = "mongo_text"
            d["_score"] = float(d.get("score", 0.0))
            docs.append(d)
        return docs
    except Exception as e:
        # Common: wrong DB/collection, missing text index, etc.
        print(f"[HoopMind] Mongo $text search failed: {e!r}")

    # Regex fallback
    words = [w for w in re.split(r"[^a-zA-Z0-9]+", expanded.lower()) if len(w) >= 4]
    words = list(dict.fromkeys(words))[:10]
    if not words:
        return []

    regex = "|".join(map(re.escape, words))
    try:
        cursor = col.find({"article_text": {"$regex": regex, "$options": "i"}}).limit(TOP_K_MONGO)
        for d in cursor:
            d["_source"] = "mongo_regex"
            d["_score"] = 0.25
            docs.append(d)
    except Exception as e:
        print(f"[HoopMind] Mongo regex fallback failed: {e!r}")

    return docs


# -----------------------------
# Retrieval: Pinecone (via your existing wrapper)
# -----------------------------

def _pinecone_search(question: str, intent: str) -> List[Dict[str, Any]]:
    """
    We intentionally call your existing `vector_search()` so we don't break your embedding logic.
    """
    expanded = expand_query(question, intent)

    try:
        from app.services.pinecone_query import vector_search  # type: ignore
    except Exception:
        return []

    try:
        matches = vector_search(expanded) or []
    except Exception as e:
        print(f"[HoopMind] Pinecone vector_search failed: {e!r}")
        return []

    hydrated = _hydrate_pinecone_matches(matches)
    print(f"[HoopMind][DEBUG] Pinecone matches: {len(hydrated)}")
    return hydrated


def _hydrate_pinecone_matches(matches: Any) -> List[Dict[str, Any]]:
    """
    Convert Pinecone matches into rule docs.

    Supports these match shapes:
      - dict: {"id": "...", "score": 0.72, "metadata": {...}}
      - tuple/list: (id, score) or (id, score, metadata)
      - object: has attributes .id .score .metadata
    """
    col = _get_mongo_collection()
    hydrated: List[Dict[str, Any]] = []

    def _match_to_dict(m: Any) -> Dict[str, Any]:
        if isinstance(m, dict):
            return m
        if isinstance(m, (tuple, list)):
            d = {"id": m[0] if len(m) > 0 else None, "score": m[1] if len(m) > 1 else 0.0}
            if len(m) > 2:
                d["metadata"] = m[2]
            return d
        # object
        d = {}
        for k in ("id", "score", "metadata"):
            if hasattr(m, k):
                d[k] = getattr(m, k)
        return d

    for m in matches or []:
        mdict = _match_to_dict(m)
        mid = mdict.get("id")
        score = float(mdict.get("score") or 0.0)
        meta = mdict.get("metadata") or {}

        # Defensive: avoid AttributeError('str'.get)
        if isinstance(meta, str):
            meta = {"raw": meta}
        if not isinstance(meta, dict):
            meta = {}

        doc: Optional[Dict[str, Any]] = None

        # If we can, hydrate full article from Mongo.
        if col is not None:
            mongo_id = meta.get("mongo_id") or meta.get("_id")
            if mongo_id:
                try:
                    doc = col.find_one({"_id": mongo_id})
                except Exception:
                    doc = None

            if doc is None:
                rid = meta.get("rule_id")
                sid = meta.get("section_id")
                aid = meta.get("article_id")
                if rid and sid and aid:
                    doc = col.find_one({"rule_id": str(rid), "section_id": str(sid), "article_id": str(aid)})

        # Fall back to metadata-only
        if doc is None:
            doc = {
                "rule_id": meta.get("rule_id"),
                "section_id": meta.get("section_id"),
                "article_id": meta.get("article_id"),
                "rule_title": meta.get("rule_title"),
                "section_title": meta.get("section_title"),
                "key_line": meta.get("key_line"),
                "article_text": meta.get("text") or meta.get("article_text") or "",
                "tags": meta.get("tags") or [],
            }

        doc["_source"] = "pinecone"
        doc["_score"] = score
        doc["_match_id"] = mid
        hydrated.append(doc)

    return hydrated


# -----------------------------
# Ranking / Selection
# -----------------------------

def _normalize_score(score: float) -> float:
    # squash to 0..1-ish for combining sources
    if score <= 0:
        return 0.0
    return 1 - math.exp(-score / 3.0)


def _final_rank(expanded_query: str, intent: str, docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ranked: List[Dict[str, Any]] = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        base = float(d.get("_score") or d.get("score") or 0.0)
        base = _normalize_score(base)
        boost = _rule_prior_boost(intent, d)
        final = max(0.0, base + boost)
        d["_final"] = final
        ranked.append(d)

    ranked.sort(key=lambda x: x.get("_final", 0.0), reverse=True)
    return ranked[:MAX_FINAL_CANDIDATES]


# -----------------------------
# UI formatting (Option B boxed panels)
# -----------------------------

def _escape(s: str) -> str:
    return html.escape(s or "", quote=False)


def _as_lines(text: str) -> str:
    # plaintext -> <br> lines
    safe = _escape(text).replace("\n", "<br>")
    return f"<div class='hm-lines'>{safe}</div>"


def _panel(title: str, icon: str, cls: str, body_html: str) -> str:
    return (
        f"<div class='hm-panel {cls}'>"
        f"  <div class='hm-panel-hd'>{_escape(icon)} <span>{_escape(title)}</span></div>"
        f"  <div class='hm-panel-bd'>{body_html}</div>"
        f"</div>"
    )

def _is_pregame_dunk_situation(intent: str, question: str, article: Dict[str, Any]) -> bool:
    """
    Safety net: even if intent detection misses it, treat this as a pregame-dunk situation if:
      - question mentions dunk + warmup/pregame
      - AND article is Rule 10 and talks about dunking
    """
    q = (question or "").lower()
    # If already classified as pregame_dunk, trust that
    if intent == "pregame_dunk":
        return True

    if "dunk" not in q:
        return False
    warm_words = ("warmup", "warmups", "warm-ups", "warm ups", "pregame", "pre-game")
    if not any(w in q for w in warm_words):
        return False

    rid = str(article.get("rule_id") or "")
    body = (
        (article.get("article_text_full") or "")
        + " "
        + (article.get("article_text") or "")
    ).lower()

    if rid == "10" and ("dunk" in body or "stuff" in body):
        return True
    return False


def build_option_b_boxes(intent: str, question: str, article: Dict[str, Any]) -> str:
    """
    4-box layout:
      🟨 Quick Ruling
      🟦 Layman Terms
      🟧 Official Adjudication
      🟩 Rule Basis
    """
    rule_title = article.get("rule_title") or ""
    section_title = article.get("section_title") or ""
    rid = article.get("rule_id") or ""
    sid = article.get("section_id") or ""
    aid = article.get("article_id") or ""

    # Allow the safety-net heuristic to upgrade the intent
    effective_intent = intent
    if _is_pregame_dunk_situation(intent, question, article):
        effective_intent = "pregame_dunk"

    # Generic defaults (works for any rule)
    quick = "Call: Apply the rule matched below.\nResult: Administer per NFHS procedure."
    layman = "Plain English: This rule explains what is legal/illegal in the situation described."
    official = "Whistle when the violation/foul occurs → signal appropriately → administer throw-in/free throws per the rule."
    basis = f"Rule {rid} | Section {sid} | Article {aid} — {rule_title} / {section_title}"

    if effective_intent == "oob_airborne":
        quick = "Call: Out-of-bounds violation\nResult: Opponent’s ball — throw-in at the nearest spot."
        layman = (
            "If a player jumps from out of bounds, they are still considered out of bounds while airborne "
            "(status comes from the last spot they touched the floor).\n"
            "So when they touch the ball in the air, the ball becomes out of bounds."
        )
        official = (
            "Whistle when the airborne out-of-bounds player touches the ball → signal out of bounds + direction → "
            "award a throw-in to the opponent at the nearest spot."
        )
        basis = f"{rule_title} | {section_title} — ART. {aid} (Out-of-bounds player touching the ball)"

    if effective_intent == "correctable_error":
        quick = "Call: Correctable error (if criteria met)\nResult: Stop play (when allowed) and correct the error per Rule 2-10."
        layman = (
            "Some scoring/FT mistakes can be fixed if discovered within the correct time window.\n"
            "Examples: wrong shooter, merited free throw not attempted, unmerited free throw attempted, or a bonus not awarded when it should have been."
        )
        official = (
            "Identify the correctable-error type → confirm the correction window is still open → "
            "cancel/award points and administer the missed/extra free throws per Rule 2-10 → resume play properly."
        )
        basis = "Rule 2-10 (Correctable Errors) — apply the specific subtype and time window."

    if effective_intent == "coach_conduct":
        quick = "Call: Bench/coach technical (conduct)\nResult: Technical foul — administer per Rule 10."
        layman = (
            "A coach coming onto the floor to protest or show up officials is typically unsporting bench conduct.\n"
            "Manage it early—warn if appropriate, penalize if it continues or is overt."
        )
        official = (
            "If behavior is unsporting: stop play when appropriate → assess bench/coach technical → "
            "award free throws + possession per NFHS technical administration."
        )
        basis = "Rule 10 (Technical Fouls / Bench Conduct) — use the section/article returned."

    if effective_intent == "pregame_dunk":
        quick = "Call: Player technical for illegal pregame dunk.\nResult: Assess a technical foul to the team for the player’s dunk during warmups."
        layman = (
            "Players are not allowed to dunk or stuff the ball during pregame warmups or at halftime. "
            "Doing so is treated as a player technical foul charged to the team."
        )
        official = (
            "If a player dunks during pregame warmups: notify the table → charge a player technical foul to that team → "
            "start the game by administering the technical free throws and awarding the ball per NFHS procedures."
        )
        basis = (
            f"Rule {rid} | Section {sid} | Article {aid} — {rule_title} / {section_title} "
            "(dunking a dead ball / dunking during warmups)"
        )

    html_out = "<div class='hm-panels'>"
    html_out += _panel("Quick Ruling", "🟨", "hm-yellow", _as_lines(quick))
    html_out += _panel("Layman Terms", "🟦", "hm-blue", _as_lines(layman))
    html_out += _panel("Official Adjudication", "🟧", "hm-orange", _as_lines(official))
    html_out += _panel("Rule Basis", "🟩", "hm-green", _as_lines(basis))
    html_out += "</div>"
    return html_out


def build_snapshot(article: Dict[str, Any]) -> str:
    return f"{article.get('rule_title') or ''} | {article.get('section_title') or ''}"


def build_referee_view(intent: str, question: str, article: Dict[str, Any]) -> str:
    if _is_pregame_dunk_situation(intent, question, article):
        return (
            "Treat dunking during pregame warmups as a player technical foul charged to the team. "
            "Report the technical, shoot the free throws to start the game, then award the ball according "
            "to NFHS technical-foul administration."
        )

    if intent == "oob_airborne":
        return (
            "Player status is determined by the last spot touched on the floor. "
            "A player who jumped from out of bounds is out of bounds while airborne; "
            "when that player touches the ball, the ball is out of bounds. "
            "Resume with an opponent throw-in at the nearest spot."
        )
    if intent == "correctable_error":
        return (
            "Identify the specific correctable-error subtype and confirm the correction window is still open (Rule 2-10). "
            "Then correct by awarding/canceling points and administering missed/extra free throws per the rule. "
            "Resume play from the proper point of interruption."
        )
    if intent == "coach_conduct":
        return (
            "Use presence + communication first, but if the coach enters the floor to protest or is unsporting, "
            "penalize with the appropriate bench/coach technical and administer per Rule 10."
        )
    return "Match the play to the operative language in the article and administer the penalty/procedure specified there."


# -----------------------------
# Public API
# -----------------------------

def get_rule_answer(question: str) -> Tuple[Optional[Dict[str, Any]], str, str, str]:
    """
    Main entry point used by Flask routes.

    Returns:
      article (dict or None),
      interpretation_html (str),
      rule_snapshot (str),
      referee_view (str)
    """
    if not question or not question.strip():
        return None, "", "", ""

    intent = detect_intent(question)
    expanded = expand_query(question, intent)
    excerpt = extract_quoted_excerpt(question)
    excerpt_docs: List[Dict[str, Any]] = _mongo_excerpt_search(excerpt, limit=10) if excerpt else []

    # Use the RAW question here; _mongo_search/_pinecone_search do their own expand_query
    mongo_docs = _mongo_search(question, intent)
    pine_docs = _pinecone_search(question, intent)

    # Candidate pool
    candidates: List[Dict[str, Any]] = []

    if excerpt_docs:
        candidates.extend(excerpt_docs)
    if mongo_docs:
        candidates.extend([d for d in mongo_docs if isinstance(d, dict)])
    if pine_docs:
        candidates.extend([d for d in pine_docs if isinstance(d, dict)])

    # Intent-specific hard routing for court/equipment intents.
    if intent in ("court_markings_equipment", "equipment_oob", "basket_backboard_equipment", "equipment_generic"):
        # If any Rule 1 candidates exist, keep only Rule 1 to prevent drift to Rules 2/3/7/etc.
        rule1 = [c for c in candidates if str(c.get("rule_id") or c.get("rule_number") or "") == "1"]
        if rule1:
            candidates = rule1

    # If we have excerpt-based hits, we trust those most.
    if excerpt_docs:
        candidates = excerpt_docs

    if not candidates:
        print("[HoopMind] No candidates returned.")
        return None, "", "", ""

    ranked = _final_rank(expanded, intent, candidates)
    best = ranked[0]

    # normalize ids for display
    for k in ("rule_id", "section_id", "article_id"):
        if best.get(k) is not None:
            best[k] = str(best[k])

    interpretation_html = build_option_b_boxes(intent, question, best)
    rule_snapshot = build_snapshot(best)
    referee_view = build_referee_view(intent, question, best)

    return best, interpretation_html, rule_snapshot, referee_view
# ---------------------------------------------------------------------------
# HoopMind override: richer intent detection & rule priors for dunking cases
# ---------------------------------------------------------------------------

# Extend intent patterns with dunk-specific cases.
_INTENTS.update({
    "pregame_dunk": [
        r"\bdunk\b",
        r"warm[\s-]?ups?",
        r"warm[\s-]?up",
        r"pre[\s-]?game",
    ],
    "deadball_dunk": [
        r"\bdunk\b",
        r"dead[\s-]?ball",
    ],
})


def detect_intent(question: str) -> str:
    """
    Return a coarse 'intent' label to guide query expansion and rule priors.

    We keep this intentionally lightweight: a small pattern library rather than
    an ML classifier, so it is deterministic and easy to reason about.
    """
    q = (question or "").lower().strip()
    if not q:
        return "generic"

    # If the user literally quotes a rule reference, treat as generic lookup.
    if ("rule " in q and any(ch.isdigit() for ch in q)) and "?" not in q:
        return "generic"

    # Pattern-driven intents
    for intent, patterns in _INTENTS.items():
        hits = 0
        for pat in patterns:
            if re.search(pat, q):
                hits += 1

        # Some intents can fire on a single strong hit
        if intent in {"illegal_dribble_two_hands"} and hits >= 1:
            return intent

        # Default: require at least two different pattern hits
        if hits >= 2:
            return intent

    return "generic"


def expand_query(question: str, intent: str) -> str:
    """
    Expand a natural-language question into a richer search string for
    vector search. We OR-in rule numbers, terminology, and synonyms that
    help Pinecone land closer to the correct article.
    """
    q = (question or "").strip()

    if intent == "correctable_error":
        return (
            f"{q} | correctable error | Rule 2-10 | wrong shooter | "
            "unmerited free throw | merited free throw not awarded | "
            "free throw attempted at wrong basket | erroneously counted or cancelled score"
        )

    if intent == "oob_airborne":
        return (
            f'{q} | out-of-bounds airborne player | Rule 7 out of bounds | '
            "airborne player jumps from inbounds and returns to the floor | "
            "last to touch | first to touch | player location status"
        )

    if intent == "coach_conduct":
        return (
            f"{q} | coach conduct technical | bench technical foul | Rule 10-5 bench technical | "
            "unsporting behavior by coach | leaving coaching box | disqualified coach"
        )

    if intent == "illegal_dribble_two_hands":
        return (
            f"{q} | illegal dribble with two hands | double dribble | "
            "dribble ends when the player catches or causes the ball to come to rest | "
            "Rule 4 dribble definition | Rule 9 violations dribbling"
        )

    if intent == "pregame_dunk":
        return (
            f"{q} | pregame dunk during warmups | warm-up dunk | "
            "player dunking or stuffing the ball during pregame warmups | "
            "bench technical for pregame dunk | Rule 10 player or bench technical"
        )

    if intent == "deadball_dunk":
        return (
            f"{q} | dead ball dunk | dunk or stuff a dead ball | "
            "grasp either basket at any time during the game except to prevent injury | "
            "player technical foul for dunking or stuffing a dead ball | "
            'Rule 10 Section 4 Article 3'
        )

    # Fallback: return the raw question (vector search still works fine)
    return q


def _rule_prior_boost(intent: str, doc: Dict[str, Any]) -> float:
    """
    Small, deterministic rule 'priors' to gently bias ranking toward the
    most likely rule/section/article for a given intent.

    This *adds* to the vector similarity score; it never fully overrides it.
    """
    rule_id = str(doc.get("rule_id", "") or "")
    section_id = str(doc.get("section_id", "") or "")
    article_id = str(doc.get("article_id", "") or "")
    rule_title = (doc.get("rule_title") or "").lower()
    section_title = (doc.get("section_title") or "").lower()
    article_title = (doc.get("article_title") or "").lower()
    body = (doc.get("body") or "").lower()

    boost = 0.0

    # --- Correctable error (Rule 2-10) ------------------------------------
    if intent == "correctable_error":
        if rule_id == "2":
            boost += 0.35
        if "correctable" in body or "2-10" in body or "2-10-" in body:
            boost += 0.35
        return boost

    # --- Out-of-bounds / airborne status (Rule 7 / player location) -------
    if intent == "oob_airborne":
        if rule_id == "7":
            boost += 0.25
        if "out-of-bounds" in rule_title or "out of bounds" in rule_title:
            boost += 0.25
        if "airborne" in body and ("player location" in body or "established" in body):
            boost += 0.25
        return boost

    # --- Coach / bench conduct technicals (Rule 10-5) ---------------------
    if intent == "coach_conduct":
        if rule_id == "10":
            boost += 0.15
        if "bench technical" in section_title or "coach" in section_title:
            boost += 0.30
        if "coach" in body and ("unsporting" in body or "disqualified" in body):
            boost += 0.30
        return boost

    # --- Illegal two-handed dribble / double dribble ----------------------
    if intent == "illegal_dribble_two_hands":
        if rule_id in {"4", "9"}:
            boost += 0.15
        if "dribble" in section_title or "dribble" in rule_title:
            boost += 0.15
        if "illegal dribble" in body or "double dribble" in body:
            boost += 0.30
        return boost

    # --- Pregame dunk during warmups --------------------------------------
    if intent == "pregame_dunk":
        # Warmup / pregame language
        if any(term in body for term in ["warm-up", "warmups", "warm ups", "pregame", "pre-game"]):
            boost += 0.40

        # Player / bench technical in Rule 10
        if rule_id == "10":
            if section_id in {"3", "4", "5"}:
                boost += 0.25

        # Slight extra preference for the classic dunk/grasp basket article
        if rule_id == "10" and section_id == "4" and article_id == "3":
            boost += 0.15

        return boost

    # --- Dead-ball dunk (Rule 10-4-3: dunk or stuff a dead ball) ----------
    if intent == "deadball_dunk":
        # Strong prior for Rule 10, Section 4, Article 3
        if rule_id == "10" and section_id == "4" and article_id == "3":
            boost += 0.60

        # Extra if the body literally mentions dead-ball dunking language
        key_phrases = [
            "dunk or stuff, or attempt to dunk or stuff a dead ball",
            "dunk or stuff a dead ball",
            "attempt to dunk or stuff a dead ball",
        ]
        if any(phrase in body for phrase in key_phrases):
            boost += 0.25

        # De-emphasize generic bench technical articles for this intent
        if rule_id == "10" and section_id == "5":
            boost -= 0.20

        return boost

    # All other intents: no special prior
    return boost
