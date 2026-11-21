import logging

from fastapi import APIRouter, HTTPException, status

from app.config import notifications_configured, setting
from app.database import ping_database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/api/health")
def health_check() -> dict:
    try:
        ping_database()
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The backend is running, but MongoDB is unavailable. Check MONGODB_URI and MongoDB status.",
        ) from exc
    return {
        "status": "ok",
        "database": "connected",
        "customer_voice": {
            "frontend_url_configured": bool(setting("CUSTOMER_VOICE_FRONTEND_URL")),
        },
        "notifications": {
            "configured": notifications_configured(),
            "webhook_configured": bool(setting("TELEGRAM_WEBHOOK_SECRET")),
            "provider": "telegram",
            "bot_username": setting("TELEGRAM_BOT_USERNAME").lstrip("@"),
        },
    }
