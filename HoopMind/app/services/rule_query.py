# app/services/rule_query.py

from app.services.query_engine import query_rule  # ✅ Corrected function

def get_rule_answer(question):
    """
    Wraps the core rule query logic and returns a structured result.

    Args:
        question (str): The free-form user question.

    Returns:
        dict: Rule result including title, section, article, and explanation.
    """
    return query_rule(question)
