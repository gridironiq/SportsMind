from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError
import os
from dotenv import load_dotenv

load_dotenv()  # loads .env in this folder

uri = os.getenv("MONGO_URI")
print("Using URI:", uri)

try:
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    db = client["nfhs_basketball_rules"]
    print("Database names:", client.list_database_names())
    print("Connected OK.")
except ServerSelectionTimeoutError as e:
    print("ServerSelectionTimeoutError:", e)
except Exception as e:
    print("Other error:", repr(e))
