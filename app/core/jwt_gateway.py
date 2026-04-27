"""Validate FSC access JWTs (issued by fsc-user-microservice)."""

from __future__ import annotations

from typing import Any

import jwt

from app.core.config import settings


class GatewayAuthError(Exception):
    def __init__(self, message: str, status_code: int = 401) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def verify_access_token(token: str) -> dict[str, Any]:
    """
    Decode and validate access token.
    Expected payload (fsc-user-microservice): sub, typ=access, role_id, hub_id, email, mobile_no, exp, iat.
    """
    secret = settings.JWT_SECRET_KEY.strip()
    if not secret:
        raise GatewayAuthError("Gateway JWT_SECRET_KEY is not configured", status_code=503)

    try:
        payload = jwt.decode(token, secret, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as e:
        raise GatewayAuthError("Token has expired", status_code=401) from e
    except jwt.PyJWTError as e:
        raise GatewayAuthError("Invalid or expired token", status_code=401) from e

    if payload.get("typ") != "access":
        raise GatewayAuthError("Invalid token type", status_code=401)

    user_id = payload.get("sub") or payload.get("user_id")
    if not user_id:
        raise GatewayAuthError("Invalid token structure", status_code=401)

    return {
        "user_id": str(user_id),
        "role_id": payload.get("role_id"),
        "role_type": str(payload.get("role_type") or ""),
        "hub_id": payload.get("hub_id"),
        "email": payload.get("email") or "",
        "mobile_no": payload.get("mobile_no") or "",
        "raw": payload,
    }
