import logging
import re
from datetime import datetime, timezone
from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pymongo.collection import Collection

from app.auth import require_owner, require_vapi_secret
from app.config import setting
from app.database import get_customers_collection, get_orders_collection
from app.models import (
    LoginResponse,
    NotificationResult,
    OrderCreate,
    OrderStatus,
    OrderStatusUpdate,
    OwnerLogin,
)
from app.services.order_creation import create_order_record
from app.services.notifications import send_order_ready_notification, telegram_chat_id_for_order

logger = logging.getLogger(__name__)
router = APIRouter(tags=["orders"])


def _owner_collection(
    _: Annotated[str, Depends(require_owner)],
    collection: Annotated[Collection, Depends(get_orders_collection)],
) -> Collection:
    return collection


def _require_vapi_secret(vapi_secret: Annotated[str | None, Header(alias="X-Vapi-Secret")] = None) -> None:
    require_vapi_secret(vapi_secret)


def _vapi_collection(
    _: Annotated[None, Depends(_require_vapi_secret)],
    collection: Annotated[Collection, Depends(get_orders_collection)],
) -> Collection:
    return collection


OwnerCollection = Annotated[Collection, Depends(_owner_collection)]
VapiCollection = Annotated[Collection, Depends(_vapi_collection)]
CustomerCollection = Annotated[Collection, Depends(get_customers_collection)]


def _serialize_order(order: dict) -> dict:
    result = dict(order)
    result["id"] = str(result.pop("_id"))
    result.pop("telegram_chat_id", None)
    for field in (
        "created_at",
        "updated_at",
        "telegram_notification_sent_at",
        "payment_created_at",
        "payment_completed_at",
    ):
        value = result.get(field)
        if isinstance(value, datetime):
            result[field] = value.isoformat().replace("+00:00", "Z")
    return result


def _include_registration_status(order: dict, customers: Collection) -> dict:
    order["telegram_registration_status"] = (
        "registered" if telegram_chat_id_for_order(order, customers) is not None else "not_registered"
    )
    order.setdefault("telegram_notification_status", "not_sent")
    return order


def _order_or_404(collection: Collection, order_id: str) -> dict:
    if not ObjectId.is_valid(order_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid order ID.")
    order = collection.find_one({"_id": ObjectId(order_id)})
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    return order


@router.post("/api/auth/login", response_model=LoginResponse)
def owner_login(credentials: OwnerLogin) -> LoginResponse:
    from app.auth import authenticate_owner

    return LoginResponse(access_token=authenticate_owner(credentials.username, credentials.password))


@router.post("/api/orders", status_code=status.HTTP_201_CREATED)
def create_order(
    order_data: OrderCreate,
    collection: VapiCollection,
    customers: CustomerCollection,
) -> dict:
    saved, duplicate = create_order_record(order_data, collection, customers)
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "An order for this Vapi call was already submitted.",
                "existing_order_id": str(saved["_id"]),
            },
        )
    return _serialize_order(saved)


@router.get("/api/orders")
def list_orders(
    collection: OwnerCollection,
    customers: CustomerCollection,
    search: Annotated[str | None, Query(max_length=100)] = None,
    order_status: Annotated[list[OrderStatus] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    skip: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    query: dict = {}
    if order_status:
        statuses = [item.value for item in order_status]
        query["order_status"] = statuses[0] if len(statuses) == 1 else {"$in": statuses}
    if search and search.strip():
        pattern = re.escape(search.strip())
        query["$or"] = [
            {"customer_name": {"$regex": pattern, "$options": "i"}},
            {"customer_phone": {"$regex": pattern, "$options": "i"}},
            {"cake_type": {"$regex": pattern, "$options": "i"}},
        ]
    orders = collection.find(query).sort("created_at", -1).skip(skip).limit(limit)
    return {
        "items": [
            _serialize_order(_include_registration_status(order, customers))
            for order in orders
        ],
        "total": collection.count_documents(query),
        "limit": limit,
        "skip": skip,
    }


@router.get("/api/orders/{order_id}")
def get_order(order_id: str, collection: OwnerCollection, customers: CustomerCollection) -> dict:
    order = _order_or_404(collection, order_id)
    return _serialize_order(_include_registration_status(order, customers))


@router.patch("/api/orders/{order_id}/status")
def update_order_status(
    order_id: str,
    update: OrderStatusUpdate,
    collection: OwnerCollection,
    customers: CustomerCollection,
) -> dict:
    order = _order_or_404(collection, order_id)
    new_status = update.order_status.value
    previous_status = order["order_status"]
    allowed_transitions = {
        OrderStatus.NEW.value: {OrderStatus.PREPARING.value, OrderStatus.READY.value, OrderStatus.CANCELLED.value},
        OrderStatus.PREPARING.value: {OrderStatus.READY.value, OrderStatus.CANCELLED.value},
        OrderStatus.READY.value: {OrderStatus.COMPLETED.value, OrderStatus.CANCELLED.value},
        OrderStatus.COMPLETED.value: set(),
        OrderStatus.CANCELLED.value: set(),
    }

    if new_status == previous_status == OrderStatus.READY.value:
        notification = NotificationResult(
            status=order.get("telegram_notification_status", "already_attempted"),
            message="This order was already marked Ready. Use Retry Telegram notification for a failed delivery.",
            sent_at=order.get("telegram_notification_sent_at"),
            error=order.get("telegram_notification_error"),
        )
        return {
            "order": _serialize_order(_include_registration_status(order, customers)),
            "notification": notification.model_dump(),
        }

    if new_status not in allowed_transitions[previous_status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order cannot move from {previous_status} to {new_status}.",
        )

    now = datetime.now(timezone.utc)
    order_updates = {"order_status": new_status, "updated_at": now}
    if new_status == OrderStatus.READY.value:
        order_updates["telegram_notification_status"] = "sending"
    result = collection.update_one(
        {"_id": order["_id"], "order_status": previous_status},
        {"$set": order_updates},
    )
    if result.modified_count != 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order status changed; refresh and try again.")

    order["order_status"] = new_status
    order["updated_at"] = now
    notification = NotificationResult(status="not_applicable", message="No notification was requested.")
    if new_status == OrderStatus.READY.value:
        order["telegram_notification_status"] = "sending"
        notification = send_order_ready_notification(order, customers)
        _save_notification_result(collection, order["_id"], notification)
        order.update(_notification_fields(notification))

    return {
        "order": _serialize_order(_include_registration_status(order, customers)),
        "notification": notification.model_dump(),
    }


def _notification_fields(notification: NotificationResult) -> dict:
    return {
        "telegram_notification_status": notification.status,
        "telegram_notification_message": notification.message,
        "telegram_notification_sent_at": notification.sent_at,
        "telegram_notification_error": notification.error,
    }


def _save_notification_result(collection: Collection, order_id: ObjectId, notification: NotificationResult) -> None:
    collection.update_one(
        {"_id": order_id},
        {"$set": {**_notification_fields(notification), "updated_at": datetime.now(timezone.utc)}},
    )


@router.post("/api/orders/{order_id}/telegram-notification/retry")
def retry_telegram_notification(
    order_id: str,
    collection: OwnerCollection,
    customers: CustomerCollection,
) -> dict:
    order = _order_or_404(collection, order_id)
    if order["order_status"] != OrderStatus.READY.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only Ready orders can retry notifications.")
    if telegram_chat_id_for_order(order, customers) is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The customer has not registered with the Telegram bot.",
        )
    if not setting("TELEGRAM_BOT_TOKEN") or not setting("TELEGRAM_BOT_USERNAME"):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Telegram is not configured.")
    if order.get("telegram_notification_status") == "sent":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Telegram already accepted this notification.")

    previous_status = order.get("telegram_notification_status", "not_sent")
    if previous_status == "sending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A Telegram notification attempt is already in progress.")

    claimed = collection.update_one(
        {
            "_id": order["_id"],
            "order_status": OrderStatus.READY.value,
            "telegram_notification_status": previous_status,
        },
        {
            "$set": {
                "telegram_notification_status": "sending",
                "telegram_notification_error": None,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    if claimed.modified_count != 1:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Notification changed; refresh and try again.")

    order["telegram_notification_status"] = "sending"
    notification = send_order_ready_notification(order, customers)
    _save_notification_result(collection, order["_id"], notification)
    order.update(_notification_fields(notification))
    return {
        "order": _serialize_order(_include_registration_status(order, customers)),
        "notification": notification.model_dump(),
    }


@router.get("/api/stats")
def get_stats(collection: OwnerCollection) -> dict:
    total = collection.count_documents({})
    return {
        "total_orders": total,
        "new_orders": collection.count_documents({"order_status": OrderStatus.NEW.value}),
        "confirmed_orders": collection.count_documents({"customer_confirmed": True}),
        "ready_orders": collection.count_documents({"order_status": OrderStatus.READY.value}),
        "completed_orders": collection.count_documents({"order_status": OrderStatus.COMPLETED.value}),
        "preparing_orders": collection.count_documents({"order_status": OrderStatus.PREPARING.value}),
        "cancelled_orders": collection.count_documents({"order_status": OrderStatus.CANCELLED.value}),
    }
