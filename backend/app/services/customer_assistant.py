import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException, status
from groq import APIError, APIStatusError, Groq
from pydantic import ValidationError
from pymongo.collection import Collection

from app.config import setting
from app.models import AssistantTurn, OrderCreate
from app.services.order_creation import create_order_record

logger = logging.getLogger(__name__)


def _safe_provider_error_body(error: APIStatusError) -> str:
    response = error.response
    try:
        payload = response.json() if response is not None else {"message": error.message}
    except (AttributeError, TypeError, ValueError):
        payload = {"message": error.message}

    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        payload = {"error": payload["error"]}
    sensitive_keys = {
        "name", "phone", "email", "address", "customer", "user", "prompt", "content",
        "key", "api_key", "apikey", "token", "secret", "authorization",
    }

    def redact(value: Any, key: str = "") -> Any:
        normalized_key = re.sub(r"[^a-z]", "", key.lower())
        if normalized_key in {re.sub(r"[^a-z]", "", field) for field in sensitive_keys}:
            return "[REDACTED]"
        if isinstance(value, dict):
            return {field: redact(item, field) for field, item in value.items()}
        if isinstance(value, list):
            return [redact(item) for item in value]
        if not isinstance(value, str):
            return value

        value = re.sub(
            r"(?i)\b(?:sk-[A-Za-z0-9_-]{8,}|gsk_[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{20,}|Bearer\s+\S+)",
            "[REDACTED]",
            value,
        )
        value = re.sub(
            r"(?i)\b(?:key|api[_-]?key|token|secret|authorization)\s*[:=]\s*[\"']?[^,;\s\"'}]+",
            "[REDACTED]",
            value,
        )
        value = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]", value)
        value = re.sub(r"(?<!\w)\+?\d[\d().\-\s]{7,}\d(?!\w)", "[REDACTED_PHONE]", value)
        value = re.sub(
            r"(?i)\b\d{1,6}\s+[\w.'-]+(?:\s+[\w.'-]+){0,4}\s+(?:street|st|road|rd|avenue|ave|lane|ln|drive|dr)\b[^,;]*",
            "[REDACTED_ADDRESS]",
            value,
        )
        return value

    return json.dumps(redact(payload), ensure_ascii=True, default=str)[:1000]


ORDER_FIELDS = (
    "customer_name",
    "customer_phone",
    "cake_type",
    "cake_flavour",
    "cake_weight",
    "cake_design",
    "cake_message",
    "occasion",
    "pickup_or_delivery",
    "required_date",
    "required_time",
    "delivery_address",
    "special_instructions",
)

ASSISTANT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "assistant_text": {"type": "string"},
        "order_fields": {
            "type": "object",
            "properties": {
                field: {
                    "anyOf": [
                        {"type": "string"},
                        {"type": "null"},
                    ]
                }
                for field in ORDER_FIELDS
            },
            "required": list(ORDER_FIELDS),
            "additionalProperties": False,
        },
        "ready_to_confirm": {"type": "boolean"},
    },
    "required": ["assistant_text", "order_fields", "ready_to_confirm"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You are CakeAI, a helpful bakery cake-order assistant. Collect these details naturally,
asking for only one missing item at a time: customer name, phone number, cake type, flavour, weight,
design, cake message, occasion, pickup or delivery, required date, required time, delivery address
(only for delivery), and special instructions. Customers may say they have no cake message or special
instructions; record those as "None". Do not invent any detail or price. The bakery has no
configured pricing data, so never quote a price.

Use the supplied conversation and current order draft. Return only a JSON object with exactly these
keys: assistant_text (a natural response), order_fields (an object containing every order field using
the exact schema names, with unknown values null), and ready_to_confirm (a boolean). Preserve known
values unless the customer corrects them. Use YYYY-MM-DD for required_date and 24-hour HH:MM for
required_time. Set pickup_or_delivery to exactly "pickup" or "delivery". Mark ready_to_confirm true
only when every required field is present, including an address for delivery, and assistant_text
reads the entire order back and asks the customer to explicitly confirm. Never claim the order was
saved. The server requires a separate explicit confirmation before saving."""


def blank_order_fields() -> dict[str, str]:
    return {field: "" for field in ORDER_FIELDS}


def create_voice_conversation(conversations: Collection) -> str:
    conversation_id = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    conversations.insert_one(
        {
            "_id": conversation_id,
            "channel": "voice",
            "call_id": f"voice-{uuid.uuid4()}",
            "order_fields": blank_order_fields(),
            "messages": [],
            "message_count": 0,
            "state": "collecting",
            "created_at": now,
            "updated_at": now,
        }
    )
    return conversation_id


def _request_groq(messages: list[dict[str, str]]) -> Any:
    api_key = setting("GROQ_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI conversations are not configured. Set GROQ_API_KEY on the backend.",
        )
    model = setting("GROQ_MODEL", "openai/gpt-oss-20b")
    client = Groq(api_key=api_key, timeout=30.0)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "cakeai_assistant_turn",
                    "strict": True,
                    "schema": ASSISTANT_RESPONSE_SCHEMA,
                },
            },
            temperature=0.3,
            max_completion_tokens=900,
        )
        return response.choices[0].message.content
    except APIStatusError as exc:
        logger.warning(
            "Groq returned HTTP %s; exception_type=%s; error_body=%s",
            exc.status_code,
            type(exc).__name__,
            _safe_provider_error_body(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI assistant could not complete this response. Please try again.",
        ) from exc
    except (APIError, httpx.RequestError, ValueError) as exc:
        logger.warning("AI provider request failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI assistant is temporarily unavailable. Please try again.",
        ) from exc
    finally:
        client.close()


def _parse_assistant_turn(content: str) -> AssistantTurn:
    response_data = json.loads(content)
    if not isinstance(response_data, dict):
        raise ValueError("Assistant response must be a JSON object.")

    order_fields = response_data.get("order_fields")
    if not isinstance(order_fields, dict) or set(order_fields) != set(ORDER_FIELDS):
        raise ValueError("Assistant response must include every order field.")

    return AssistantTurn.model_validate(response_data)


def _required_order_is_complete(fields: dict[str, str]) -> bool:
    required = (
        "customer_name",
        "customer_phone",
        "cake_type",
        "cake_flavour",
        "cake_weight",
        "cake_design",
        "cake_message",
        "occasion",
        "pickup_or_delivery",
        "required_date",
        "required_time",
        "special_instructions",
    )
    if any(not isinstance(fields.get(field), str) or not fields[field].strip() for field in required):
        return False
    if (
        fields["pickup_or_delivery"].strip().lower() == "delivery"
        and not isinstance(fields.get("delivery_address"), str)
    ):
        return False
    if fields["pickup_or_delivery"].strip().lower() == "delivery" and not fields["delivery_address"].strip():
        return False
    if fields["pickup_or_delivery"].strip().lower() not in {"pickup", "delivery"}:
        return False

    try:
        OrderCreate.model_validate(
            {
                **fields,
                "total_price": None,
                "customer_confirmed": True,
                "call_id": "readiness-check",
            }
        )
    except ValidationError as exc:
        invalid_fields = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "type": error["type"],
            }
            for error in exc.errors(include_input=False)
        ]
        logger.warning("Assistant marked an invalid order ready; validation errors=%s", invalid_fields)
        return False
    return True


def advance_conversation(
    conversations: Collection,
    conversation_id: str,
    message: str,
    *,
    expected_channel: str,
) -> dict:
    conversation = conversations.find_one({"_id": conversation_id, "channel": expected_channel})
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if conversation.get("state") == "ordered":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This order was already submitted. Start a new conversation for another order.",
        )

    prior_messages = conversation.get("messages", [])[-12:]
    message_count = conversation.get("message_count", len(conversation.get("messages", [])))
    if message_count >= 40:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="This conversation has reached its message limit. Start a new conversation to continue.",
        )
    current_fields = conversation.get("order_fields") or blank_order_fields()
    prompt = [
        {"role": "system", "content": f"{SYSTEM_PROMPT}\n\nCurrent order draft:\n{json.dumps(current_fields)}"},
        *prior_messages,
        {"role": "user", "content": message},
    ]
    try:
        content = _request_groq(prompt)
        turn = _parse_assistant_turn(content)
    except (ValidationError, TypeError, ValueError) as exc:
        logger.warning("AI provider response did not match the assistant schema.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI assistant returned an invalid response. Please try again.",
        ) from exc

    updated_fields = dict(current_fields)
    for field in ORDER_FIELDS:
        value = getattr(turn.order_fields, field)
        if value is not None:
            updated_fields[field] = value.strip()

    ready_to_confirm = turn.ready_to_confirm and _required_order_is_complete(updated_fields)
    now = datetime.now(timezone.utc)
    history = [
        *conversation.get("messages", []),
        {"role": "user", "content": message},
        {"role": "assistant", "content": turn.assistant_text},
    ][-24:]
    message_count_filter = (
        {"message_count": message_count}
        if "message_count" in conversation
        else {"message_count": {"$exists": False}}
    )
    updated = conversations.update_one(
        {
            "_id": conversation_id,
            "state": {"$ne": "ordered"},
            **message_count_filter,
        },
        {
            "$set": {
                "messages": history,
                "message_count": message_count + 2,
                "order_fields": updated_fields,
                "state": "ready_to_confirm" if ready_to_confirm else "collecting",
                "updated_at": now,
            }
        },
    )
    if updated.modified_count != 1:
        latest = conversations.find_one({"_id": conversation_id, "channel": expected_channel})
        if latest and latest.get("message_count", len(latest.get("messages", []))) >= 40:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="This conversation has reached its message limit. Start a new conversation to continue.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This conversation changed while the response was being processed. Please try again.",
        )
    return {
        "assistant_text": turn.assistant_text,
        "order_fields": updated_fields,
        "ready_to_confirm": ready_to_confirm,
    }


def start_telegram_conversation(conversations: Collection, chat_id: int, *, restart: bool = False) -> str:
    conversation_id = f"telegram:{chat_id}"
    now = datetime.now(timezone.utc)
    conversations.update_one(
        {"_id": conversation_id},
        {
            "$setOnInsert": {
                "channel": "telegram",
                "call_id": f"telegram-{uuid.uuid4()}",
                "order_fields": blank_order_fields(),
                "messages": [],
                "message_count": 0,
                "state": "collecting",
                "created_at": now,
                "updated_at": now,
            }
        },
        upsert=True,
    )
    current = conversations.find_one({"_id": conversation_id})
    if restart and current and current.get("state") == "ordered":
        conversations.update_one(
            {"_id": conversation_id},
            {
                "$set": {
                    "call_id": f"telegram-{uuid.uuid4()}",
                    "order_fields": blank_order_fields(),
                    "messages": [],
                    "message_count": 0,
                    "state": "collecting",
                    "created_at": now,
                    "updated_at": now,
                }
            },
        )
    return conversation_id


def is_explicit_confirmation(message: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:yes(?:[, ]+(?:i confirm|that is correct|that's correct))?|yeah|yep|correct|confirm|confirmed|i confirm|that is correct)[.! ]*",
            message.strip(),
            re.IGNORECASE,
        )
    )


def confirm_conversation_order(
    conversations: Collection,
    orders: Collection,
    customers: Collection,
    conversation_id: str,
    *,
    expected_channel: str,
    telegram_chat_id: int | None = None,
    estimated_price: int | None = None,
    cake_shape: str | None = None,
    cake_color: str | None = None,
    cake_preview_requested: bool = False,
) -> tuple[dict, bool]:
    conversation = conversations.find_one({"_id": conversation_id, "channel": expected_channel})
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if conversation.get("state") == "ordered":
        existing = orders.find_one({"call_id": conversation["call_id"]})
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The saved order could not be verified. Please contact the bakery.",
            )
        return existing, True
    if conversation.get("state") != "ready_to_confirm":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The order is not ready to confirm. Please complete the required details first.",
        )

    fields = conversation["order_fields"]
    try:
        order_data = OrderCreate.model_validate(
            {
                **fields,
                "total_price": None,
                "customer_confirmed": True,
                "call_id": conversation["call_id"],
            }
        )
    except ValidationError as exc:
        invalid_fields = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "type": error["type"],
            }
            for error in exc.errors(include_input=False)
        ]
        logger.warning("Order confirmation validation failed; validation errors=%s", invalid_fields)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Some order details need correction. Please update them before confirming.",
        ) from exc

    saved, duplicate = create_order_record(
        order_data,
        orders,
        customers,
        telegram_chat_id=telegram_chat_id,
        estimated_price=estimated_price,
        cake_shape=cake_shape,
        cake_color=cake_color,
        cake_preview_requested=cake_preview_requested,
    )
    conversations.update_one(
        {"_id": conversation_id, "state": {"$ne": "ordered"}},
        {
            "$set": {
                "state": "ordered",
                "order_id": saved["_id"],
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    return saved, duplicate
