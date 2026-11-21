import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(dotenv_path=BACKEND_ENV_FILE)

LOCALHOST_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
]


def setting(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def cors_origins() -> list[str]:
    configured = setting("CORS_ORIGINS")
    origins = [origin.strip() for origin in configured.split(",") if origin.strip()]
    include_localhost = setting(
        "INCLUDE_LOCALHOST_CORS",
        "true" if not configured else "false",
    ).lower() in {"1", "true", "yes", "on"}
    if include_localhost:
        origins.extend(LOCALHOST_CORS_ORIGINS)
    return list(dict.fromkeys(origins))


def notifications_configured() -> bool:
    return bool(setting("TELEGRAM_BOT_TOKEN") and setting("TELEGRAM_BOT_USERNAME"))
