import hmac
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import setting

bearer_scheme = HTTPBearer(auto_error=False)


def authenticate_owner(username: str, password: str) -> str:
    configured_username = setting("OWNER_USERNAME")
    configured_password = setting("OWNER_PASSWORD")
    jwt_secret = setting("OWNER_JWT_SECRET")
    if not configured_username or not configured_password or len(jwt_secret) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Owner login is not securely configured on the backend.",
        )
    if not (
        hmac.compare_digest(username, configured_username)
        and hmac.compare_digest(password, configured_password)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password.")
    expires_at = datetime.now(timezone.utc) + timedelta(hours=12)
    return jwt.encode({"sub": configured_username, "exp": expires_at}, jwt_secret, algorithm="HS256")


def require_owner(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> str:
    secret = setting("OWNER_JWT_SECRET")
    if len(secret) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Owner authentication is not securely configured on the backend.",
        )
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Owner login is required.")
    try:
        payload = jwt.decode(credentials.credentials, secret, algorithms=["HS256"])
        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject:
            raise jwt.InvalidTokenError("Missing subject.")
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired owner session.") from exc
    return subject


def require_vapi_secret(secret: str | None) -> None:
    expected = setting("VAPI_WEBHOOK_SECRET")
    if len(expected) < 32:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Vapi order submission is not securely configured on the backend.",
        )
    if secret is None or not hmac.compare_digest(secret, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Vapi webhook credential.")
