import logging
from datetime import datetime, timezone

from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from app.models import CakeCustomization, OrderCreate, OrderStatus
from app.services.cake_studio import estimate_cake_price

logger = logging.getLogger(__name__)


def create_order_record(
    order_data: OrderCreate,
    collection: Collection,
    customers: Collection,
    *,
    telegram_chat_id: int | None = None,
    estimated_price: int | None = None,
    cake_shape: str | None = None,
    cake_color: str | None = None,
    cake_customization: CakeCustomization | None = None,
    cake_preview_requested: bool = False,
) -> tuple[dict, bool]:
    now = datetime.now(timezone.utc)
    order = order_data.model_dump(mode="json", exclude={"total_price"})
    order.update(
        {
            "total_price": None,
            "order_status": OrderStatus.NEW.value,
            "payment_status": "pending",
            "payment_method": None,
            "payment_reference": None,
            "payment_created_at": None,
            "payment_completed_at": None,
            "telegram_notification_status": "not_sent",
            "telegram_chat_id": telegram_chat_id,
            "created_at": now,
            "updated_at": now,
        }
    )
    if cake_shape is not None:
        price_breakdown = estimate_cake_price(
            order_data.cake_flavour,
            order_data.cake_weight,
            order_data.cake_design,
            cake_shape,
        )
        order["estimated_price"] = price_breakdown["total_price"]
        order["cake_shape"] = cake_shape
        if estimated_price is not None and estimated_price != price_breakdown["total_price"]:
            logger.info("Customer cake price estimate differed from the server calculation.")
    if cake_color is not None:
        order["cake_color"] = cake_color
    if cake_customization is not None:
        order["cake_customization"] = cake_customization.model_dump(
            mode="json",
            exclude_none=True,
        )
    if cake_shape is not None or cake_color is not None or cake_preview_requested:
        preview_status = (
            "pending"
            if cake_preview_requested and telegram_chat_id is not None
            else "not_registered"
            if cake_preview_requested
            else "not_provided"
        )
        order["cake_preview_metadata"] = {
            "status": preview_status,
            **({"mime_type": "image/png"} if cake_preview_requested else {}),
            "created_at": now,
        }
    customer_fields = {
        "customer_name": order_data.customer_name,
        "updated_at": now,
    }
    if telegram_chat_id is not None:
        customer_fields.update(
            {
                "telegram_chat_id": telegram_chat_id,
                "telegram_registered_at": now,
            }
        )
    customers.update_one(
        {"customer_phone": order_data.customer_phone},
        {
            "$set": customer_fields,
            "$setOnInsert": {"customer_phone": order_data.customer_phone},
        },
        upsert=True,
    )
    try:
        inserted = collection.insert_one(order)
    except DuplicateKeyError:
        existing = collection.find_one({"call_id": order_data.call_id})
        if existing is None:
            raise
        logger.info("Found an existing order for idempotency key %s", order_data.call_id)
        return existing, True
    saved = collection.find_one({"_id": inserted.inserted_id})
    if saved is None:
        raise RuntimeError("The saved order could not be read back from MongoDB.")
    return saved, False
