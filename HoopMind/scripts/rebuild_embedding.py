import os
import json
from tqdm import tqdm
from openai import OpenAI
from dotenv import load_dotenv
from pinecone import Pinecone

load_dotenv()

# Load config
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
PINECONE_INDEX_NAME = os.getenv("PINECONE_INDEX_NAME")
PINECONE_NAMESPACE = os.getenv("PINECONE_NAMESPACE")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

openai = OpenAI(api_key=OPENAI_API_KEY)
pinecone = Pinecone(api_key=PINECONE_API_KEY)

# Prompt user for rulebook year
rulebook_year = input("📘 Enter rulebook year (e.g. 2017-2018): ").strip()

# Load JSON articles
with open("./data/Formatted_Articles_NoDuplicates.json", "r", encoding="utf-8") as f:
    articles = json.load(f)

# Connect to Pinecone
index = pinecone.Index(PINECONE_INDEX_NAME)

# Semantic summaries (manually mapped)
tagged_summaries = {
    "double dribble": "This rule covers violations where a player illegally dribbles the ball twice.",
    "illegal pregame dunk": "This rule addresses dunking during pregame warmups, which is considered a technical foul.",
    "free throw attempt after time expired": "This rule governs whether free throws should be attempted after the game clock has expired.",
    "three-second violation": "This rule defines how long an offensive player may remain in the lane."
}

# Build vectors
vectors = []
print(f"🔄 Building embeddings for {len(articles)} articles...")
for a in tqdm(articles):
    base_text = f"{a['rule_title']} {a['section_title']} {a['article_text']}"
    semantic_prefix = ""

    # Apply semantic lead-ins based on keywords
    for tag, lead in tagged_summaries.items():
        if tag in a['article_text'].lower():
            semantic_prefix = lead + " "
            break

    full_text = semantic_prefix + base_text
    embedding = openai.embeddings.create(model=EMBEDDING_MODEL, input=full_text)
    vector = {
        "id": f"{rulebook_year}_{a['rule_id']}_{a['section_id']}_{a['article_id']}",
        "values": embedding.data[0].embedding,
        "metadata": {
            "rule_id": a["rule_id"],
            "section_id": a["section_id"],
            "article_id": a["article_id"],
            "rule_number": a["rule_number"],
            "section_number": a["section_number"],
            "article_number": a["article_number"],
            "rule_title": a["rule_title"],
            "section_title": a["section_title"],
            "article_text": a["article_text"],
            "rule_year": rulebook_year,
        },
    }
    vectors.append(vector)

# Upload in batches
print(f"⬆️ Uploading {len(vectors)} vectors to Pinecone...")
for i in range(0, len(vectors), 100):
    batch = vectors[i:i+100]
    index.upsert(vectors=batch, namespace=PINECONE_NAMESPACE)
    print(f"📤 Uploaded batch {i//100 + 1} ({len(batch)} vectors)")

print("✅ All embeddings uploaded.")
