import json
import os
from dotenv import load_dotenv
from pymongo import MongoClient
from tqdm import tqdm
import re

load_dotenv()

# Connect to MongoDB
mongo_uri = os.getenv("MONGO_URI")
mongo_db_name = os.getenv("MONGO_DB_NAME")
mongo_collection_name = os.getenv("MONGO_COLLECTION_NAME")

client = MongoClient(mongo_uri)
db = client[mongo_db_name]
collection = db[mongo_collection_name]

# Sample tag list (expand as needed)
TAG_KEYWORDS = {
    "double dribble": ["double dribble", "dribble again", "second dribble"],
    "technical foul": ["technical foul", "unsporting", "bench", "taunting"],
    "dunking": ["dunk", "dunking", "grasp the ring"],
    "traveling": ["travel", "pivot", "illegal movement"],
    "goaltending": ["goaltending", "basket interference"],
    "timeout": ["timeout", "time-out", "charged time-out"],
    "jump ball": ["jump ball", "held ball", "simultaneous"],
    "free throw": ["free throw", "line violation", "shooter"],
    "three seconds": ["three seconds", "lane violation"],
    "out of bounds": ["out-of-bounds", "sideline", "end line", "boundary"],
    "foul": ["foul", "illegal contact", "penalty"],
    "blocking": ["blocking", "block"],
    "charging": ["charging", "charge"],
    "backcourt": ["backcourt", "over-and-back"],
    "possession arrow": ["alternating-possession", "arrow"]
}

def tag_article_text(text):
    tags = []
    lower_text = text.lower()
    for tag, keywords in TAG_KEYWORDS.items():
        if any(re.search(r'\b' + re.escape(k) + r'\b', lower_text) for k in keywords):
            tags.append(tag)
    return tags

def main():
    articles = list(collection.find({}))
    print(f"🔍 Tagging {len(articles)} articles...")

    updated_count = 0
    for article in tqdm(articles):
        tags = tag_article_text(article.get("article_text", ""))
        if tags:
            collection.update_one(
                {"_id": article["_id"]},
                {"$set": {"tags": tags}}
            )
            updated_count += 1

    print(f"✅ Tagging complete. {updated_count} articles updated with semantic tags.")

if __name__ == "__main__":
    main()
