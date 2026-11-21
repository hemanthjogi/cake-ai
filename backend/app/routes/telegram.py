import hashlib
import hmac
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from typing import Annotated
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from app.auth import require_owner
from app.config import notifications_configured, setting
from app.database import (
    get_customer_conversations_collection,
    get_customers_collection,
    get_orders_collection,
    get_telegram_registrations_collection,
)
from app.models import TelegramUpdate
from app.services.customer_assistant import (
    advance_conversation,
    confirm_conversation_order,
    is_explicit_confirmation,
    start_telegram_conversation,
)
from app.services.notifications import send_telegram_message
from app.services.telegram_voice_token import create_telegram_voice_token

logger = logging.getLogger(__name__)
router = APIRouter(tags=["telegram"])
REGISTRATION_SUCCESS_MESSAGE = (
    "CakeAI notifications activated successfully! "
    "You will receive your cake order updates here."
)


def _owner_collection(
    _: Annotated[str, Depends(require_owner)],
    collection: Annotated[Collection, Depends(get_orders_collection)],
) -> Collection:
    return collection


def _webhook_secret(secret: Annotated[str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = None) -> None:
    expected = setting("TELEGRAM_WEBHOOK_SECRET")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram webhook authentication is not configured.",
        )
    if secret is None or not hmac.compare_digest(secret, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Telegram webhook credential.")


OwnerCollection = Annotated[Collection, Depends(_owner_collection)]
CustomerCollection = Annotated[Collection, Depends(get_customers_collection)]
RegistrationCollection = Annotated[Collection, Depends(get_telegram_registrations_collection)]
ConversationCollection = Annotated[Collection, Depends(get_customer_conversations_collection)]


def _registration_reply(chat_id: int, text: str) -> dict:
    result = send_telegram_message(chat_id, text)
    if result.status == "failed":
        logger.warning("Telegram registration reply was not accepted by Telegram.")
    return {"ok": True, "message_status": result.status}


def _welcome_reply(chat_id: int) -> dict:
    username = setting("TELEGRAM_BOT_USERNAME").lstrip("@")
    voice_url = setting("CUSTOMER_VOICE_FRONTEND_URL")
    buttons = []
    try:
        parsed_voice_url = urlsplit(voice_url)
        hostname = parsed_voice_url.hostname
        is_loopback = hostname == "localhost"
        if hostname:
            try:
                is_loopback = is_loopback or ip_address(hostname).is_loopback
            except ValueError:
                pass
        voice_link_configured = (
            parsed_voice_url.scheme == "https"
            and bool(hostname)
            and parsed_voice_url.username is None
            and parsed_voice_url.password is None
            and not is_loopback
        )
    except ValueError:
        voice_link_configured = False
    if voice_link_configured:
        voice_url_parts = urlsplit(voice_url)
        query = [(key, value) for key, value in parse_qsl(voice_url_parts.query) if key != "tg_token"]
        query.append(("tg_token", create_telegram_voice_token(chat_id)))
        voice_url = urlunsplit(
            (
                voice_url_parts.scheme,
                voice_url_parts.netloc,
                voice_url_parts.path,
                urlencode(query),
                voice_url_parts.fragment,
            )
        )
        buttons.append({"text": "Start your cake order", "url": voice_url})
    if re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        buttons.append({"text": "AI Chat Assistance", "url": f"https://t.me/{username}?start=chat"})
    reply_markup = {"inline_keyboard": [[button] for button in buttons]} if buttons else None
    text = "Welcome to CakeAI! Start your cake order with our AI voice assistant:"
    if voice_link_configured:
        text += f"\n{voice_url}\n\nYou can also order by messaging the bot."
    else:
        logger.warning("Telegram /start response has no customer voice website URL configured.")
        text += " The customer ordering website is not configured yet. Please contact the bakery."
    result = (
        send_telegram_message(chat_id, text, reply_markup)
        if reply_markup is not None
        else send_telegram_message(chat_id, text)
    )
    if result.status == "failed":
        logger.warning("Telegram welcome message was not accepted by Telegram.")
    return {
        "ok": True,
        "message_status": result.status,
        "voice_link_configured": voice_link_configured,
    }


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _process_start(
    update: TelegramUpdate,
    orders: Collection,
    customers: Collection,
    registrations: Collection,
    conversations: Collection,
) -> dict:
    message = update.message
    if message is None or message.text is None:
        return {"ok": True, "ignored": True}
    text = message.text.strip()
    command = re.match(r"^/start(?:@[A-Za-z0-9_]+)?(?:\s+(\S+))?\s*$", text)
    if command is None:
        return {"ok": True, "ignored": True}
    chat_id = message.chat.id
    if message.chat.type != "private":
        return {"ok": True, "ignored": True}

    raw_token = command.group(1)
    if not raw_token:
        return _welcome_reply(chat_id)
    if raw_token == "chat":
        start_telegram_conversation(conversations, chat_id, restart=True)
        return _registration_reply(
            chat_id,
            "AI Chat Assistance is ready. Tell me about the cake you would like to order.",
        )

    now = datetime.now(timezone.utc)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    registration = registrations.find_one({"token_hash": token_hash})
    if registration is None:
        return _registration_reply(
            chat_id,
            "This CakeAI registration link is invalid or expired. Please ask the bakery for a new link.",
        )

    if registration.get("used_at") is not None:
        if registration.get("chat_id") == chat_id:
            return _registration_reply(chat_id, REGISTRATION_SUCCESS_MESSAGE)
        return _registration_reply(
            chat_id,
            "This registration link has already been used. Please ask the bakery owner for a new link.",
        )

    if _as_utc(registration["expires_at"]) <= now:
        return _registration_reply(
            chat_id,
            "This CakeAI registration link is invalid or expired. Please ask the bakery for a new link.",
        )

    order_id = registration.get("order_id")
    if not isinstance(order_id, ObjectId) or orders.find_one({"_id": order_id}) is None:
        return _registration_reply(
            chat_id,
            "This order could not be found. Please ask the bakery owner for a new registration link.",
        )

    customer_phone = registration["customer_phone"]
    customer = customers.find_one({"customer_phone": customer_phone})
    if customer is None:
        return _registration_reply(
            chat_id,
            "Your order registration could not be matched. Please contact the bakery owner.",
        )
    other_customer = customers.find_one(
        {"telegram_chat_id": chat_id, "customer_phone": {"$ne": customer_phone}}
    )
    if other_customer is not None:
        return _registration_reply(
            chat_id,
            "This Telegram account is already linked to a different CakeAI customer. Please contact the bakery owner.",
        )

    claimed = registrations.find_one_and_update(
        {
            "_id": registration["_id"],
            "used_at": {"$exists": False},
            "expires_at": {"$gt": now},
            "$or": [
                {"claimed_chat_id": {"$exists": False}},
                {"claimed_chat_id": chat_id},
            ],
        },
        {"$set": {"claimed_chat_id": chat_id}},
    )
    if claimed is None:
        latest = registrations.find_one({"_id": registration["_id"]})
        if latest and latest.get("used_at") is not None and latest.get("chat_id") == chat_id:
            return _registration_reply(chat_id, "Your Telegram account is already registered for CakeAI updates.")
        return _registration_reply(
            chat_id,
            "This registration link was already used or opened by another Telegram account. Please ask the bakery for a new link.",
        )

    try:
        customer_update = customers.update_one(
            {
                "customer_phone": customer_phone,
                "$or": [
                    {"telegram_chat_id": {"$exists": False}},
                    {"telegram_chat_id": None},
                    {"telegram_chat_id": chat_id},
                ],
            },
            {
                "$set": {
                    "telegram_chat_id": chat_id,
                    "telegram_registered_at": now,
                    "updated_at": now,
                }
            },
        )
    except DuplicateKeyError:
        customer_update = None

    if customer_update is None or customer_update.matched_count != 1:
        registrations.update_one(
            {"_id": registration["_id"], "used_at": {"$exists": False}},
            {"$unset": {"claimed_chat_id": ""}},
        )
        return _registration_reply(
            chat_id,
            "This customer already has a different Telegram account registered. Please contact the bakery owner.",
        )

    registrations.update_one(
        {"_id": registration["_id"], "claimed_chat_id": chat_id, "used_at": {"$exists": False}},
        {
            "$set": {"used_at": now, "chat_id": chat_id},
            "$unset": {"claimed_chat_id": ""},
        },
    )
    return _registration_reply(
        chat_id,
        REGISTRATION_SUCCESS_MESSAGE,
    )


@router.post("/api/orders/{order_id}/telegram-registration-link")
def create_registration_link(
    order_id: str,
    orders: OwnerCollection,
    customers: CustomerCollection,
    registrations: RegistrationCollection,
) -> dict:
    if not ObjectId.is_valid(order_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid order ID.")
    order = orders.find_one({"_id": ObjectId(order_id)})
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    username = setting("TELEGRAM_BOT_USERNAME").lstrip("@")
    if not notifications_configured() or not setting("TELEGRAM_WEBHOOK_SECRET"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Configure the Telegram bot token, username, and webhook secret first.",
        )
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Set a valid TELEGRAM_BOT_USERNAME before generating registration links.",
        )
    customers.update_one(
        {"customer_phone": order["customer_phone"]},
        {
            "$setOnInsert": {
                "customer_phone": order["customer_phone"],
                "customer_name": order["customer_name"],
                "updated_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
    customer = customers.find_one({"customer_phone": order["customer_phone"]})
    if customer and customer.get("telegram_chat_id") is not None:
        return {
            "telegram_registration_status": "registered",
            "message": "This customer has already registered the Telegram bot.",
        }

    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    registrations.insert_one(
        {
            "token_hash": hashlib.sha256(raw_token.encode()).hexdigest(),
            "order_id": order["_id"],
            "customer_phone": order["customer_phone"],
            "created_at": datetime.now(timezone.utc),
            "expires_at": expires_at,
        }
    )
    return {
        "telegram_registration_status": "not_registered",
        "registration_url": f"https://t.me/{quote(username)}?start={quote(raw_token)}",
        "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
        "message": "Share this private link with the customer. They must open it and press Start in Telegram.",
    }


@router.post("/api/telegram/webhook")
def telegram_webhook(
    update: TelegramUpdate,
    _: Annotated[None, Depends(_webhook_secret)],
    orders: Annotated[Collection, Depends(get_orders_collection)],
    customers: CustomerCollection,
    registrations: RegistrationCollection,
    conversations: ConversationCollection,
) -> dict:
    if update.message is None:
        return {"ok": True, "ignored": True}
    message = update.message
    text = (message.text or "").strip()
    if re.match(r"^/start(?:@[A-Za-z0-9_]+)?(?:\s+\S+)?\s*$", text):
        return _process_start(update, orders, customers, registrations, conversations)
    if not text or text.startswith("/") or message.chat.type != "private":
        return {"ok": True, "ignored": True}

    conversation_id = start_telegram_conversation(conversations, message.chat.id)
    conversation = conversations.find_one({"_id": conversation_id})
    if (
        conversation
        and conversation.get("state") == "ready_to_confirm"
        and is_explicit_confirmation(text)
    ):
        try:
            saved, _ = confirm_conversation_order(
                conversations,
                orders,
                customers,
                conversation_id,
                expected_channel="telegram",
                telegram_chat_id=message.chat.id,
            )
        except HTTPException as exc:
            return _registration_reply(message.chat.id, str(exc.detail))
        return _registration_reply(
            message.chat.id,
            f"Your order has been confirmed and sent to the bakery. Order #{saved['_id']}.",
        )
    try:
        turn = advance_conversation(
            conversations,
            conversation_id,
            text,
            expected_channel="telegram",
        )
    except HTTPException as exc:
        return _registration_reply(message.chat.id, str(exc.detail))
    result = send_telegram_message(message.chat.id, turn["assistant_text"])
    if result.status == "failed":
        logger.warning("Telegram AI reply was not accepted by Telegram.")
    return {"ok": True, "message_status": result.status}
