"""
Run HoopMind regression tests from a CSV file.

Each row must include:
- question
- expected_rule_id, expected_section_id, expected_article_id

Output:
- CSV with predicted IDs + pass/fail
- console summary + a few top failures

Usage:
  python tools/run_regression_tests.py --csv tests/test_pack_auto.csv --out tests/test_results.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from typing import Any, Dict, Optional, Tuple

from dotenv import load_dotenv
import traceback

# Ensure project root (one level up from tools/) is on sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _safe_int(x: Any) -> Optional[int]:
    try:
        if x is None:
            return None
        s = str(x).strip()
        if s == "":
            return None
        return int(float(s))
    except Exception:
        return None


def _import_get_rule_answer():
    """
    Import get_rule_answer from your HoopMind query engine.

    We try common locations:
    - app.services.query_engine
    - query_engine (at project root)
    """
    # 1) app/services/query_engine.py
    try:
        from app.services.query_engine import get_rule_answer  # type: ignore
        return get_rule_answer
    except Exception:
        pass

    # 2) query_engine.py at project root
    try:
        from query_engine import get_rule_answer  # type: ignore
        return get_rule_answer
    except Exception as e:
        raise ImportError(
            "Could not import get_rule_answer. "
            "Make sure query_engine.py (or app/services/query_engine.py) exists and that "
            "you're running this from the project root, e.g.:\n\n"
            "  (venv312) python tools/run_regression_tests.py --csv tests/test_pack_auto.csv --out tests/results_auto.csv\n"
        ) from e


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", required=True, help="Input test pack CSV")
    parser.add_argument("--out", required=True, help="Output results CSV")
    parser.add_argument("--max", type=int, default=0, help="0=all, else limit rows")
    parser.add_argument("--sleep", type=float, default=0.0, help="sleep seconds between calls")
    parser.add_argument("--show-fails", type=int, default=15, help="print first N failures")
    args = parser.parse_args()

    get_rule_answer = _import_get_rule_answer()

    in_path = args.csv
    out_path = args.out
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    total = 0
    passed = 0
    failed_rows = []

    t0 = time.time()

    with open(in_path, "r", encoding="utf-8") as f_in, open(out_path, "w", newline="", encoding="utf-8") as f_out:
        reader = csv.DictReader(f_in)
        fieldnames = list(reader.fieldnames or []) + [
            "pred_rule_id",
            "pred_section_id",
            "pred_article_id",
            "pred_rule_number",
            "pred_section_number",
            "pred_article_number",
            "pred_rule_title",
            "pred_section_title",
            "pred_score",
            "pass",
            "error",
        ]
        writer = csv.DictWriter(f_out, fieldnames=fieldnames)
        writer.writeheader()

        for row in reader:
            if args.max and total >= args.max:
                break

            total += 1
            question = (row.get("question") or "").strip()
            exp_rule_id = _safe_int(row.get("expected_rule_id"))
            exp_section_id = _safe_int(row.get("expected_section_id"))
            exp_article_id = _safe_int(row.get("expected_article_id"))

            error = ""
            pred = None

            try:
                pred, interpretation_html, rule_snapshot, referee_view = get_rule_answer(question)
            except Exception:
                error = traceback.format_exc()
                pred = None
                print("\n=== ERROR for test_id={} ===".format(row.get("test_id")))
                print("Question:", question)
                print(error)

            pred_rule_id = _safe_int(pred.get("rule_id")) if pred else None
            pred_section_id = _safe_int(pred.get("section_id")) if pred else None
            pred_article_id = _safe_int(pred.get("article_id")) if pred else None

            is_pass = (
                pred_rule_id == exp_rule_id
                and pred_section_id == exp_section_id
                and pred_article_id == exp_article_id
            )

            if is_pass:
                passed += 1
            else:
                failed_rows.append(
                    {
                        "test_id": row.get("test_id"),
                        "question": question,
                        "expected": (exp_rule_id, exp_section_id, exp_article_id),
                        "predicted": (pred_rule_id, pred_section_id, pred_article_id),
                        "score": pred.get("final_score") if pred else None,
                    }
                )

            row_out = dict(row)
            row_out.update(
                {
                    "pred_rule_id": pred_rule_id,
                    "pred_section_id": pred_section_id,
                    "pred_article_id": pred_article_id,
                    "pred_rule_number": pred.get("rule_number") if pred else "",
                    "pred_section_number": pred.get("section_number") if pred else "",
                    "pred_article_number": pred.get("article_number") if pred else "",
                    "pred_rule_title": pred.get("rule_title") if pred else "",
                    "pred_section_title": pred.get("section_title") if pred else "",
                    "pred_score": pred.get("final_score") if pred else "",
                    "pass": "PASS" if is_pass else "FAIL",
                    "error": error,
                }
            )
            writer.writerow(row_out)

            if args.sleep:
                time.sleep(args.sleep)

    dt = time.time() - t0
    acc = (passed / total * 100.0) if total else 0.0

    print("=" * 60)
    print(f"Total tests: {total}")
    print(f"Passed:      {passed}")
    print(f"Failed:      {total - passed}")
    print(f"Accuracy:    {acc:.2f}%")
    print(f"Runtime:     {dt:.1f}s")
    print("=" * 60)

    if failed_rows and args.show_fails:
        print("\nTop failures:")
        for i, fr in enumerate(failed_rows[: args.show_fails], start=1):
            print(f"{i:02d}) {fr.get('test_id')} score={fr.get('score')}")
            print(f"    Q: {fr.get('question')}")
            print(f"    Expected: {fr.get('expected')}")
            print(f"    Predicted: {fr.get('predicted')}")
            print("-" * 60)

    print(f"\n[OK] Results written → {out_path}")


if __name__ == "__main__":
    main()
