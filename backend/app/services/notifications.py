import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from app.config import notifications_configured, setting
from app.models import NotificationResult

logger = logging.getLogger(__name__)


def telegram_chat_id_for_order(order: dict, customers) -> int | None:
    if order.get("telegram_chat_id") is not None:
        return order["telegram_chat_id"]
    customer = customers.find_one({"customer_phone": order["customer_phone"]})
    return customer.get("telegram_chat_id") if customer else None


def send_telegram_message(chat_id: int, text: str, reply_markup: dict | None = None) -> NotificationResult:
    bot_token = setting("TELEGRAM_BOT_TOKEN")
    if not bot_token:
        return NotificationResult(
            status="disabled",
            message="Telegram notifications are not configured.",
        )

    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": text,
                **({"reply_markup": reply_markup} if reply_markup is not None else {}),
            },
            timeout=10,
        )
        response.raise_for_status()
        payload: Any = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Telegram rejected a message with HTTP %s", exc.response.status_code)
        return NotificationResult(
            status="failed",
            message="Telegram rejected the message.",
            error=f"Telegram HTTP {exc.response.status_code}",
        )
    except (httpx.RequestError, ValueError):
        logger.warning("Telegram message request failed.")
        return NotificationResult(
            status="failed",
            message="Telegram could not be reached or returned an invalid response.",
            error="Telegram request failed.",
        )

    if not isinstance(payload, dict) or payload.get("ok") is not True:
        error_code = payload.get("error_code") if isinstance(payload, dict) else None
        error = f"Telegram API error {error_code}" if isinstance(error_code, int) else "Telegram API did not confirm delivery."
        logger.warning("Telegram API did not accept a message (%s).", error)
        return NotificationResult(
            status="failed",
            message="Telegram did not confirm the message.",
            error=error,
        )

    sent_at = datetime.now(timezone.utc)
    logger.info("Telegram accepted a message.")
    return NotificationResult(
        status="sent",
        message="Telegram accepted the message.",
        sent_at=sent_at,
    )


def send_order_ready_notification(order: dict, customers) -> NotificationResult:
    chat_id = telegram_chat_id_for_order(order, customers)
    if chat_id is None:
        return NotificationResult(
            status="unregistered",
            message="No Telegram message was sent. The customer has not started the CakeAI bot.",
        )
    if not notifications_configured():
        return NotificationResult(
            status="disabled",
            message="Telegram bot credentials or username are not configured.",
        )

    fulfilment = "pickup" if order["pickup_or_delivery"] == "pickup" else "delivery"
    order_id = order.get("_id", order.get("id", "unknown"))
    text = (
        f"Hello {order['customer_name']}! Order #{order_id} is ready for {fulfilment}.\n"
        f"Details: {order['cake_weight']} {order['cake_flavour']} {order['cake_type']}; "
        f"design: {order['cake_design']}; required {order['required_date']} at {order['required_time']}.\n"
        "Thank you for choosing CakeAI!"
    )
    return send_telegram_message(chat_id, text)
