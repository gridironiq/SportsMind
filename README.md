# SportsMind

SportsMind is a collection of AI-powered tools for sports officials, trainers, and assigners.

Right now, the flagship app is **HoopMind** – an NFHS basketball rule assistant that helps referees quickly find the right rule, understand it in plain language, and apply it during games or film review.

---

## Apps in This Repo

### 🏀 HoopMind – NFHS Rule Assistant

**HoopMind** is an AI rule interpreter for high school basketball.  
It’s built to answer questions like:

> “Can a player dunk during warmups?”  
> “What’s the rule on court markings and unobstructed space?”  
> “Is this basket interference or legal?”

#### Core Features

- 🔍 **Semantic rule search**  
  Uses embeddings + Pinecone to match natural-language questions to the best NFHS rule article.

- 📚 **Canonical rule text**  
  Rule text is stored in MongoDB Atlas with full `rule → section → article` structure.

- 🧠 **Referee-style explanation**  
  AI generates an interpretation that explains *how to rule on the play*, not just quote the rule.

- 🖥️ **Web UI for live questions**  
  Flask app with a simple interface: type a game situation, get the matched rule + interpretation.

- ✅ **Regression test suite**  
  Automated tests verify that the engine maps common questions to the correct rule IDs.

#### Rule Matching Performance (Internal Tests)

On the current NFHS basketball test pack (80 questions):

- **Rule-level accuracy:** ~**88.75%**  
  ✅ Correct `rule_id` (e.g., Rule 1 vs Rule 2), even if section/article is slightly off.

- **Exact match (rule + section + article):** ~**51.25%**  
  ✅ Strict match on `rule_id`, `section_id`, and `article_id`.

These are strict automated metrics. For a working official, landing on the correct **Rule** (and often the correct **Section**) is already highly usable, since they can read the surrounding articles in context.

---

## Project Structure

```text
SportsMind/
├─ HoopMind/              # Main HoopMind app
│  ├─ app/                # Flask app / services / templates / static assets
│  ├─ tools/              # Regression + utility scripts
│  ├─ tests/              # Test packs and results
│  ├─ requirements.txt    # Python dependencies
│  ├─ run.py              # Flask entry point
│  └─ .env                # (LOCAL ONLY – NOT COMMITTED) API keys & config
├─ .gitignore
└─ README.md
