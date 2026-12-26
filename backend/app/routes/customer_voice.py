import uuid
from datetime import datetime, timezone
from typing import Annotated

from bson import ObjectId
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from pymongo.collection import Collection

from app.config import setting
from app.database import (
    get_customer_conversations_collection,
    get_customers_collection,
    get_orders_collection,
)
from app.models import CustomerConversationMessage, CustomerOrderConfirmation, DemoPaymentResult
from app.services.customer_assistant import (
    advance_conversation,
    confirm_conversation_order,
    create_voice_conversation,
)
from app.services.cake_studio import estimate_cake_price, send_cake_preview_after_confirmation
from app.services.telegram_voice_token import decode_telegram_voice_token

router = APIRouter(prefix="/api/customer-voice", tags=["customer voice"])

ConversationCollection = Annotated[Collection, Depends(get_customer_conversations_collection)]
OrderCollection = Annotated[Collection, Depends(get_orders_collection)]
CustomerCollection = Annotated[Collection, Depends(get_customers_collection)]


def _verified_telegram_chat_id(
    token: Annotated[str | None, Header(alias="X-Telegram-Voice-Token")] = None,
) -> int | None:
    if token is None:
        return None
    try:
        return decode_telegram_voice_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="The Telegram voice link is invalid or expired. Open the bot link again to start a new order.",
        ) from exc


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(
    conversations: ConversationCollection,
    _: Annotated[int | None, Depends(_verified_telegram_chat_id)],
) -> dict:
    return {"conversation_id": create_voice_conversation(conversations)}


@router.post("/conversations/{conversation_id}/messages")
def send_message(
    conversation_id: str,
    payload: CustomerConversationMessage,
    conversations: ConversationCollection,
    _: Annotated[int | None, Depends(_verified_telegram_chat_id)],
) -> dict:
    return advance_conversation(
        conversations,
        conversation_id,
        payload.message,
        expected_channel="voice",
    )


@router.post("/conversations/{conversation_id}/confirm")
@router.post("/conversations/{conversation_id}/orders")
def confirm_order(
    conversation_id: str,
    confirmation: CustomerOrderConfirmation,
    background_tasks: BackgroundTasks,
    conversations: ConversationCollection,
    orders: OrderCollection,
    customers: CustomerCollection,
    telegram_chat_id: Annotated[int | None, Depends(_verified_telegram_chat_id)],
) -> dict:
    if not confirmation.customer_confirmed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The customer must confirm before an order can be saved.",
        )
    customization = confirmation.cake_customization
    order, duplicate = confirm_conversation_order(
        conversations,
        orders,
        customers,
        conversation_id,
        expected_channel="voice",
        telegram_chat_id=telegram_chat_id,
        estimated_price=confirmation.estimated_price,
        cake_shape=confirmation.cake_shape or (customization.cake_shape if customization else None),
        cake_color=confirmation.cake_color or (customization.cake_color if customization else None),
        cake_customization=customization,
        cake_preview_requested=confirmation.cake_preview_png is not None,
    )
    if (
        not duplicate
        and confirmation.cake_preview_png is not None
        and order.get("telegram_chat_id") is not None
    ):
        background_tasks.add_task(
            send_cake_preview_after_confirmation,
            orders,
            order,
            confirmation.cake_preview_png,
            setting("TELEGRAM_BOT_TOKEN"),
        )
    return {
        "id": str(order["_id"]),
        "order_status": order["order_status"],
        "duplicate": duplicate,
        "estimated_price": order.get("estimated_price"),
    }


def _customer_payment_order(
    order_id: str,
    conversation_id: str,
    conversations: Collection,
    orders: Collection,
) -> dict:
    if not ObjectId.is_valid(order_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid order ID.")
    conversation = conversations.find_one(
        {"_id": conversation_id, "channel": "voice", "state": "ordered"}
    )
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    order = orders.find_one(
        {"_id": ObjectId(order_id), "call_id": conversation.get("call_id")}
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    return order


def _payment_response(order: dict) -> dict:
    result = {
        "id": str(order["_id"]),
        "payment_status": order.get("payment_status", "pending"),
        "payment_method": order.get("payment_method"),
        "payment_reference": order.get("payment_reference"),
        "amount": order.get("total_price"),
    }
    for field in ("payment_created_at", "payment_completed_at"):
        value = order.get(field)
        result[field] = value.isoformat().replace("+00:00", "Z") if isinstance(value, datetime) else None
    return result


@router.post("/conversations/{conversation_id}/orders/{order_id}/payment-attempt")
def create_demo_payment_attempt(
    conversation_id: str,
    order_id: str,
    conversations: ConversationCollection,
    orders: OrderCollection,
) -> dict:
    order = _customer_payment_order(order_id, conversation_id, conversations, orders)
    payment_status = order.get("payment_status", "pending")
    if payment_status == "paid":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This order is already paid.")
    if payment_status == "pending" and order.get("payment_reference"):
        return _payment_response(order)
    if payment_status not in {"pending", "failed"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The payment state is invalid.")

    shape = order.get("cake_shape") or (order.get("cake_customization") or {}).get("cake_shape") or "round"
    amount = estimate_cake_price(
        order["cake_flavour"],
        order["cake_weight"],
        order["cake_design"],
        shape,
    )["total_price"]
    reference = f"CAKEAI-DEMO-{uuid.uuid4().hex.upper()}"
    now = datetime.now(timezone.utc)
    update_filter = {"_id": order["_id"]}
    for field in ("payment_status", "payment_reference"):
        update_filter[field] = order[field] if field in order else {"$exists": False}
    updated = orders.update_one(
        update_filter,
        {
            "$set": {
                "payment_status": "pending",
                "payment_method": "upi_demo",
                "payment_reference": reference,
                "payment_created_at": now,
                "payment_completed_at": None,
                "total_price": amount,
                "updated_at": now,
            }
        },
    )
    if updated.modified_count != 1:
        current = orders.find_one({"_id": order["_id"]})
        if current and current.get("payment_status") == "pending" and current.get("payment_reference"):
            return _payment_response(current)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment state changed; refresh and try again.",
        )
    saved = orders.find_one({"_id": order["_id"]})
    if saved is None:
        raise RuntimeError("The payment attempt could not be read back from MongoDB.")
    return _payment_response(saved)


@router.post("/conversations/{conversation_id}/orders/{order_id}/payment-result")
def simulate_demo_payment_result(
    conversation_id: str,
    order_id: str,
    result: DemoPaymentResult,
    conversations: ConversationCollection,
    orders: OrderCollection,
) -> dict:
    order = _customer_payment_order(order_id, conversation_id, conversations, orders)
    if (
        order.get("payment_status") != "pending"
        or order.get("payment_reference") != result.payment_reference
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This payment attempt is no longer pending.",
        )

    now = datetime.now(timezone.utc)
    new_status = "paid" if result.outcome == "success" else "failed"
    updated = orders.update_one(
        {
            "_id": order["_id"],
            "payment_status": "pending",
            "payment_reference": result.payment_reference,
        },
        {
            "$set": {
                "payment_status": new_status,
                "payment_completed_at": now,
                "updated_at": now,
            }
        },
    )
    if updated.modified_count != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This payment attempt was already completed.",
        )
    saved = orders.find_one({"_id": order["_id"]})
    if saved is None:
        raise RuntimeError("The payment result could not be read back from MongoDB.")
    return _payment_response(saved)
