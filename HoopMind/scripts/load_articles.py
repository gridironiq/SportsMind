# scripts/load_articles.py

import os
import json
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("MONGO_DB_NAME", "hoopmind_db")
COLLECTION_NAME = os.getenv("MONGO_COLLECTION_NAME", "articles")

client = MongoClient(MONGO_URI)
db = client[DB_NAME]
collection = db[COLLECTION_NAME]

# Load article data from JSON file
with open("data/Formatted_Articles_NoDuplicates.json", "r", encoding="utf-8") as f:
    articles = json.load(f)

# Optional: Drop existing articles
collection.drop()

# Insert articles
result = collection.insert_many(articles)
print(f"Inserted {len(result.inserted_ids)} articles into '{COLLECTION_NAME}' collection.")
