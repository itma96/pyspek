import os
from pymongo import AsyncMongoClient

# MongoDB configuration
MONGODB_USER = os.getenv("MONGODB_USER", "pyspek-dev")
MONGODB_PASS = os.getenv("MONGODB_PASS", "pyspek")
MONGODB_HOST = os.getenv("MONGODB_HOST", "mongodb.dev.proxmox.homelab")
MONGODB_PORT = os.getenv("MONGODB_PORT", "27017")
MONGODB_DB = os.getenv("MONGODB_DB", "pyspek-dev")

MONGODB_URI = (
    f"mongodb://{MONGODB_USER}:{MONGODB_PASS}@{MONGODB_HOST}:{MONGODB_PORT}/{MONGODB_DB}"
)


def get_db():
    return AsyncMongoClient(MONGODB_URI)[MONGODB_DB]
