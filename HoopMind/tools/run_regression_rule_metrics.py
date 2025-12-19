"""
HoopMind – Rule-level regression metrics

This script reads the *results CSV* produced by run_regression_tests.py
(e.g., tests/results_auto.csv) and computes:

- Exact article-level accuracy  (rule + section + article)
- Rule-level accuracy           (rule only)
- Rule+Section-level accuracy   (rule + section)

Usage:
    python tools/run_regression_rule_metrics.py --csv tests/results_auto.csv
"""

from __future__ import annotations

import argparse
import csv
from typing import Optional


def _safe_int(v: Optional[str]) -> Optional[int]:
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute rule-level regression metrics from results CSV.")
    parser.add_argument(
        "--csv",
        required=True,
        help="Path to results CSV produced by run_regression_tests.py (e.g., tests/results_auto.csv)",
    )
    args = parser.parse_args()

    path = args.csv

    total = 0
    exact_ok = 0          # rule + section + article all match
    rule_ok = 0           # rule matches
    rule_section_ok = 0   # rule + section match

    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            print("[ERROR] CSV has no header row.")
            return

        # Sanity check
        required = {
            "expected_rule_id",
            "expected_section_id",
            "expected_article_id",
            "pred_rule_id",
            "pred_section_id",
            "pred_article_id",
        }
        missing = required - set(reader.fieldnames)
        if missing:
            print(f"[ERROR] CSV is missing required columns: {', '.join(sorted(missing))}")
            return

        rows_with_pred = 0

        for row in reader:
            total += 1

            exp_rule = _safe_int(row.get("expected_rule_id"))
            exp_sec = _safe_int(row.get("expected_section_id"))
            exp_art = _safe_int(row.get("expected_article_id"))

            pred_rule = _safe_int(row.get("pred_rule_id"))
            pred_sec = _safe_int(row.get("pred_section_id"))
            pred_art = _safe_int(row.get("pred_article_id"))

            # If we don't even have expected IDs, skip this row entirely
            if exp_rule is None or exp_sec is None or exp_art is None:
                continue

            has_pred = pred_rule is not None or pred_sec is not None or pred_art is not None
            if has_pred:
                rows_with_pred += 1

            # Exact article-level match (strict)
            if pred_rule == exp_rule and pred_sec == exp_sec and pred_art == exp_art:
                exact_ok += 1

            # Rule-level match
            if pred_rule == exp_rule:
                rule_ok += 1

                # Rule + Section match
                if pred_sec == exp_sec:
                    rule_section_ok += 1

    if total == 0:
        print("[WARN] No rows processed.")
        return

    # Convert to percentages
    def pct(n: int, d: int) -> float:
        return (n / d * 100.0) if d else 0.0

    print("============================================================")
    print(f"Results file: {path}")
    print(f"Total test rows:          {total}")
    print(f"Rows with any prediction: {rows_with_pred}")
    print("------------------------------------------------------------")
    print(f"Exact (rule+section+article) matches: {exact_ok}  ({pct(exact_ok, total):5.2f}%)")
    print(f"Rule-level matches only:              {rule_ok}   ({pct(rule_ok, total):5.2f}%)")
    print(f"Rule+Section-level matches:           {rule_section_ok} ({pct(rule_section_ok, total):5.2f}%)")
    print("============================================================")

    # Optional: a softer view, only among rows where we had predictions
    if rows_with_pred > 0 and rows_with_pred != total:
        print("\n(Among rows where the engine returned any prediction)")
        print(f"Exact article-level:   {pct(exact_ok, rows_with_pred):5.2f}%")
        print(f"Rule-level:            {pct(rule_ok, rows_with_pred):5.2f}%")
        print(f"Rule+Section-level:    {pct(rule_section_ok, rows_with_pred):5.2f}%")


if __name__ == "__main__":
    main()
