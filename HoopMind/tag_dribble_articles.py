from pymongo import MongoClient
import os

MONGO_URI = os.getenv("MONGO_URI")  # same as in query_engine.py
client = MongoClient(MONGO_URI)
db = client["hoopmind_db"]
col = db["articles"]

# ART. 1 definition
col.update_one(
    {"rule_id": 3, "section_id": 15, "article_id": 1},
    {"$set": {"tags": ["dribble", "definition", "ball_handler", "player_control"]}},
)

# ART. 3 dribble begins
col.update_one(
    {"rule_id": 3, "section_id": 15, "article_id": 3},
    {"$set": {"tags": ["dribble", "start_dribble", "ball_handler", "player_control"]}},
)

# ART. 4 dribble ends
col.update_one(
    {"rule_id": 3, "section_id": 15, "article_id": 4},
    {"$set": {"tags": ["dribble", "end_dribble", "ball_handler", "player_control"]}},
)

# ART. 5 interrupted dribble
col.update_one(
    {"rule_id": 3, "section_id": 15, "article_id": 5},
    {"$set": {"tags": ["dribble", "interrupted_dribble", "ball_handler", "player_control"]}},
)

# ART. 6 during interrupted dribble / closely guarded
col.update_one(
    {"rule_id": 3, "section_id": 15, "article_id": 6},
    {"$set": {"tags": ["dribble", "closely_guarded", "ball_handler", "player_control"]}},
)

print("Updated dribble tags.")
