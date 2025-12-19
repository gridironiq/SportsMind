import json
import os
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("MONGO_DB_NAME", "hoopmind_db")
COLLECTION_NAME = os.getenv("MONGO_COLLECTION_NAME", "articles")

client = MongoClient(MONGO_URI)
db = client[DB_NAME]
collection = db[COLLECTION_NAME]

# Clear old data
collection.delete_many({})

# Load from JSON
with open("./data/Formatted_Articles_NoDuplicates.json", "r", encoding="utf-8") as f:
    articles = json.load(f)

# Insert
collection.insert_many(articles)
print(f"✅ Inserted {len(articles)} articles into MongoDB collection '{COLLECTION_NAME}'")

# Optional: Create index for search
collection.create_index([("rule_title", "text"), ("section_title", "text"), ("article_text", "text")])
print("🔍 Created text index for rule search.")
