from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from pymongo.collection import Collection

from app.config import setting
from app.database import (
    get_customer_conversations_collection,
    get_customers_collection,
    get_orders_collection,
)
from app.models import CustomerConversationMessage, CustomerOrderConfirmation
from app.services.customer_assistant import (
    advance_conversation,
    confirm_conversation_order,
    create_voice_conversation,
)
from app.services.cake_studio import send_cake_preview_after_confirmation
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
