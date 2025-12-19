# app/routes.py
from flask import Blueprint, render_template, request
from markupsafe import Markup

from app.services.query_engine import get_rule_answer

main = Blueprint("main", __name__)

@main.route("/", methods=["GET"])
def index():
    question = (request.args.get("question") or "").strip()
    article = None
    interpretation = ""
    rule_snapshot = ""
    referee_view = ""

    if question:
        article, interpretation_html, rule_snapshot, referee_view = get_rule_answer(question)
        # Mark HTML safe so panel layout renders correctly
        interpretation = Markup(interpretation_html or "")

    return render_template(
        "index.html",
        question=question,
        article=article,
        interpretation=interpretation,
        rule_snapshot=rule_snapshot,
        referee_view=referee_view,
    )