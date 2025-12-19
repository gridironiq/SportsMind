import os
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError

# 1) Load .env from the current folder
load_dotenv()

uri = os.getenv("MONGO_URI")

print("MONGO_URI from env:", repr(uri))

if not uri:
    print("ERROR: MONGO_URI is empty or not set")
    raise SystemExit(1)

try:
    print("Trying to connect to MongoDB Atlas with TLS...")
    client = MongoClient(
        uri,
        serverSelectionTimeoutMS=5000,  # 5 seconds
    )
    # "ping" is the simplest command to test connectivity
    result = client.admin.command("ping")
    print("Ping result:", result)
    print("SUCCESS: Connected to MongoDB Atlas.")
except ServerSelectionTimeoutError as e:
    print("ServerSelectionTimeoutError:", e)
finally:
    try:
        client.close()
    except Exception:
        pass
