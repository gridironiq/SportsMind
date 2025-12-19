# app/services/adjudicator.py

from typing import Dict, Any


def _normalize_tags(raw) -> set:
    if not raw:
        return set()
    if isinstance(raw, str):
        return {t.strip().lower() for t in raw.split(",") if t.strip()}
    if isinstance(raw, (list, tuple)):
        return {str(t).strip().lower() for t in raw if str(t).strip()}
    return {str(raw).strip().lower()} if str(raw).strip() else set()


def _short_snippet(text: str, max_chars: int = 280) -> str:
    """
    Return a compact one-paragraph snippet of the article text.
    Used only as a quick reference, not a full repeat.
    """
    if not text:
        return ""
    s = " ".join(text.split())  # collapse whitespace
    if len(s) <= max_chars:
        return s
    # Cut at the last period before max_chars if possible
    cut = s.rfind(".", 0, max_chars)
    if cut == -1:
        cut = max_chars
    return s[:cut].rstrip() + "…"


def generate_adjudication(question: str, article: Dict[str, Any]) -> str:
    """
    Generate a short HTML explanation for the matched rule.
    This deliberately avoids pasting the full article text again.
    """
    rule_title = article.get("rule_title", "")
    section_title = article.get("section_title", "")
    article_number = article.get("article_number", "")
    article_text = article.get("article_text", "")
    tags = _normalize_tags(article.get("tags"))

    q_lower = question.lower()

    # Determine basic classification
    is_technical = "technical_foul" in tags or "technical foul" in tags
    is_violation = "violation" in tags and not is_technical
    is_foul = "foul" in tags and not is_technical

    call_type = "rule"
    if is_technical:
        call_type = "technical foul"
    elif is_violation:
        call_type = "violation"
    elif is_foul:
        call_type = "foul"

    # Special explanation for dunking / hanging on the rim
    dunk_query = any(
        kw in q_lower
        for kw in [
            "hang on the rim",
            "hang on the ring",
            "grasp the ring",
            "dunk",
            "dunking",
        ]
    )

    if dunk_query and is_technical:
        explanation = (
            "This rule treats grasping or hanging on the ring as a technical foul, "
            "unless the player is doing so to prevent injury to themself or another player. "
            "The standard penalty is two free throws for the opponents and the ball awarded "
            "to the offended team at the division line, opposite the table."
        )
    else:
        explanation = (
            f"This {call_type} rule governs situations like the one you asked about. "
            f"It explains when the officials should call a {call_type} and how the ball "
            "and any free throws are awarded."
        )

    snippet = _short_snippet(article_text)

    html_parts = []

    html_parts.append(
        f"<p><strong>Interpretation:</strong> Based on your question — "
        f"“{question}” — the applicable {call_type} appears in "
        f"<strong>{rule_title}</strong> under <strong>{section_title}</strong>, "
        f"Article {article_number}.</p>"
    )

    if snippet:
        html_parts.append(
            f"<p><strong>Rule Snapshot:</strong> {snippet}</p>"
        )

    html_parts.append(
        "<p><strong>Referee Interpretation:</strong> "
        f"{explanation}"
        "</p>"
    )

    return "\n".join(html_parts)
