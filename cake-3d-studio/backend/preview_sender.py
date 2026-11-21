import base64
import binascii
import logging
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PREVIEW_BYTES = 4 * 1024 * 1024
TELEGRAM_CAPTION_LIMIT = 1024


def decode_png_data_url(data_url: str) -> bytes:
    prefix = "data:image/png;base64,"
    if not data_url.startswith(prefix):
        raise ValueError("The cake preview is not a PNG data URL.")
    try:
        image = base64.b64decode(data_url[len(prefix):], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("The cake preview contains invalid base64 data.") from exc
    if len(image) > MAX_PREVIEW_BYTES or not image.startswith(PNG_SIGNATURE):
        raise ValueError("The cake preview is invalid or too large.")
    return image


def build_preview_caption(order_id: str, order: dict[str, Any]) -> str:
    shape = str(order.get("cake_shape") or "round").capitalize()
    design = str(order.get("cake_design") or "Custom design")
    inscription = str(order.get("cake_message") or "None")
    estimated_price = int(order.get("estimated_price") or 0)
    caption = (
        f"Order #{order_id} · 3D cake preview\n"
        f"Shape: {shape}\n"
        f"Flavor: {order['cake_flavour']}\n"
        f"Weight: {order['cake_weight']}\n"
        f"Design: {design}\n"
        f'Inscription: "{inscription}"\n'
        f"Estimated price: ₹{estimated_price:,}\n"
        f"{order['pickup_or_delivery'].capitalize()}: {order['required_date']} at {order['required_time']}"
    )
    return caption[:TELEGRAM_CAPTION_LIMIT]


def send_telegram_preview(
    chat_id: int,
    image_data_url: str,
    caption: str,
    bot_token: str,
) -> dict[str, Any]:
    try:
        image = decode_png_data_url(image_data_url)
    except ValueError:
        logger.warning("Telegram cake preview was not sent because the preview image was invalid.")
        return {"status": "failed", "error": "The cake preview image was invalid."}

    if not bot_token:
        return {"status": "disabled", "error": "Telegram bot credentials are not configured."}

    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{bot_token}/sendPhoto",
            data={"chat_id": str(chat_id), "caption": caption[:TELEGRAM_CAPTION_LIMIT]},
            files={"photo": ("cake-preview.png", image, "image/png")},
            timeout=15,
        )
        response.raise_for_status()
        payload: Any = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Telegram rejected a cake preview with HTTP %s.", exc.response.status_code)
        return {"status": "failed", "error": f"Telegram HTTP {exc.response.status_code}"}
    except (httpx.RequestError, ValueError):
        logger.warning("Telegram cake preview request failed.")
        return {"status": "failed", "error": "Telegram preview request failed."}

    if not isinstance(payload, dict) or payload.get("ok") is not True:
        error_code = payload.get("error_code") if isinstance(payload, dict) else None
        logger.warning("Telegram did not accept the cake preview (error_code=%s).", error_code)
        return {"status": "failed", "error": "Telegram did not accept the preview."}

    result = payload.get("result")
    photos = result.get("photo") if isinstance(result, dict) else None
    file_id = photos[-1].get("file_id") if isinstance(photos, list) and photos else None
    sent_at = datetime.now(timezone.utc)
    logger.info("Telegram accepted a cake preview.")
    return {"status": "sent", "sent_at": sent_at, "file_id": file_id}
