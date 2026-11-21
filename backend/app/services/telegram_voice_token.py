import base64
import hashlib
import hmac
import json
import re
import time

from app.config import setting

TOKEN_TTL_SECONDS = 60 * 60


def create_telegram_voice_token(chat_id: int) -> str:
    secret = setting("TELEGRAM_WEBHOOK_SECRET")
    if not secret:
        raise RuntimeError("Telegram webhook authentication is not configured.")

    payload = json.dumps(
        {"chat_id": chat_id, "exp": int(time.time()) + TOKEN_TTL_SECONDS},
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    encoded_payload = base64.urlsafe_b64encode(payload).rstrip(b"=").decode()
    unsigned_token = f"v1.{encoded_payload}"
    signature = hmac.new(secret.encode(), unsigned_token.encode(), hashlib.sha256).hexdigest()
    return f"{unsigned_token}.{signature}"


def decode_telegram_voice_token(token: str) -> int:
    secret = setting("TELEGRAM_WEBHOOK_SECRET")
    if not secret:
        raise ValueError("Telegram voice token is invalid or expired.")

    parts = token.split(".")
    if (
        len(parts) != 3
        or parts[0] != "v1"
        or not re.fullmatch(r"[A-Za-z0-9_-]+", parts[1])
        or not re.fullmatch(r"[0-9a-f]{64}", parts[2])
    ):
        raise ValueError("Telegram voice token is invalid or expired.")

    unsigned_token = f"{parts[0]}.{parts[1]}"
    expected_signature = hmac.new(secret.encode(), unsigned_token.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(parts[2], expected_signature):
        raise ValueError("Telegram voice token is invalid or expired.")

    try:
        payload_bytes = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        payload = json.loads(payload_bytes)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Telegram voice token is invalid or expired.") from exc

    if (
        not isinstance(payload, dict)
        or set(payload) != {"chat_id", "exp"}
        or isinstance(payload.get("chat_id"), bool)
        or not isinstance(payload.get("chat_id"), int)
        or payload["chat_id"] <= 0
        or isinstance(payload.get("exp"), bool)
        or not isinstance(payload.get("exp"), int)
    ):
        raise ValueError("Telegram voice token is invalid or expired.")

    now = int(time.time())
    if payload["exp"] <= now or payload["exp"] > now + TOKEN_TTL_SECONDS:
        raise ValueError("Telegram voice token is invalid or expired.")
    return payload["chat_id"]
