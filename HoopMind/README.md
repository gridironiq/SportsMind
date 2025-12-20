# 🏀 HoopMind – NFHS Basketball Rule Assistant

HoopMind is an AI-powered NFHS basketball rule assistant designed for **high school officials, trainers, and assigners**.  

You type a **game situation** or a **rule question**, and HoopMind:

1. Finds the most relevant NFHS rule article (Rule → Section → Article), and  
2. Returns:
   - The **matched rule metadata**
   - The **canonical rule text**
   - A **referee-style explanation** in plain language.

HoopMind lives inside the **SportsMind** suite of sports AI tools.

---

## 🔧 Core Features

- 🔍 **Semantic Rule Search**  
  Uses embeddings + **Pinecone** to match free-text questions to the closest NFHS rule article.

- 📚 **Structured Rule Storage (MongoDB Atlas)**  
  NFHS rules are stored with full hierarchy:
  - `rule_id` → `section_id` → `article_id`
  - Plus titles and full article text.

- 🧠 **Referee-Style Interpretation**  
  For each question, HoopMind explains:
  - *What the rule says*
  - *How to adjudicate the play*
  - In language a working official can quickly use.

- 🖥️ **Web UI for Live Questions**  
  Flask-based interface:
  - Enter a situation like “Can a player dunk during warmups?”
  - See the matched rule, section, article, and explanation.

- ✅ **Regression Test Suite**  
  Automated scripts test how well the engine maps test questions to the correct rules.

---

## 📊 Rule Matching Performance (Internal Tests)

On the current NFHS basketball **test pack (80 questions)**:

- **Rule-level accuracy:** ~**88.75%**  
  ✅ Correct `rule_id` (e.g., Rule 1 vs Rule 2), even if section/article is slightly off.

- **Exact match (rule + section + article):** ~**51.25%**  
  ✅ Strict match on `rule_id`, `section_id`, and `article_id`.

These are **strict automated metrics**.  
For a working official, landing on the correct **Rule** (and usually the correct **Section**) is already highly usable, since they can read the nearby articles in context.

---

## 📁 Project Structure (HoopMind app)

From this folder: `SportsMind/HoopMind`

```text
HoopMind/
├─ app/
│  ├─ services/           # query engine, Pinecone + MongoDB logic
│  ├─ templates/          # HTML templates (UI)
│  ├─ static/             # CSS, JS, images (including HoopMind branding)
│  └─ ...
├─ tools/
│  ├─ run_regression_tests.py        # article-level regression tests
│  ├─ run_regression_rule_metrics.py # rule-level scoring
│  └─ ...
├─ tests/
│  ├─ test_pack_auto.csv             # NFHS test questions + expected rules
│  └─ results_auto.csv               # latest test results (optional)
├─ requirements.txt
├─ run.py                            # Flask entry point
└─ (local only) .env                 # API keys & config – NOT committed
