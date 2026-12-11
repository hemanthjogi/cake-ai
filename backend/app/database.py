from functools import lru_cache

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from app.config import setting


class DatabaseConfigurationError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def get_mongo_client() -> MongoClient:
    uri = setting("MONGODB_URI")
    if not uri:
        raise DatabaseConfigurationError("MONGODB_URI is not configured.")
    return MongoClient(uri, serverSelectionTimeoutMS=5000, tz_aware=True)


def get_database() -> Database:
    name = setting("DATABASE_NAME", setting("MONGODB_DATABASE", "cakeai"))
    return get_mongo_client()[name]


def get_orders_collection() -> Collection:
    collection = get_database()["orders"]
    collection.create_index("call_id", unique=True, name="unique_call_id")
    collection.create_index(
        "payment_reference",
        unique=True,
        partialFilterExpression={"payment_reference": {"$type": "string"}},
        name="unique_payment_reference",
    )
    return collection


def get_customers_collection() -> Collection:
    collection = get_database()["customers"]
    collection.create_index("customer_phone", unique=True, name="unique_customer_phone")
    for index_name, index in collection.index_information().items():
        if index.get("unique") and list(index.get("key", [])) == [("telegram_chat_id", 1)]:
            collection.drop_index(index_name)
    collection.create_index("telegram_chat_id", name="telegram_chat_id_1")
    return collection


def get_telegram_registrations_collection() -> Collection:
    collection = get_database()["telegram_registrations"]
    collection.create_index("token_hash", unique=True, name="unique_registration_token")
    collection.create_index("expires_at", expireAfterSeconds=0, name="registration_expiry")
    return collection


def get_customer_conversations_collection() -> Collection:
    collection = get_database()["customer_conversations"]
    collection.create_index("updated_at", expireAfterSeconds=86400, name="customer_conversation_expiry")
    return collection


def ping_database() -> None:
    get_mongo_client().admin.command("ping")
