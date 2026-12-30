"""Eveez-style edge JWT: block unauthenticated calls except an explicit whitelist."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.jwt_gateway import GatewayAuthError, verify_access_token


def _default_exempt_exact() -> frozenset[str]:
    return frozenset(
        {
            "/",
            "/health",
            "/gateway/docs",
            "/gateway/openapi.json",
            "/api/u1/auth/register",
            "/api/u1/auth/login",
            "/api/u1/auth/send-otp",
            "/api/u1/auth/verify-otp",
            "/api/u1/auth/refresh",
            "/api/u1/auth/is_user_registered",
            "/api/u1/auth/forgot-password",
            "/api/u1/auth/reset-password",
        }
    )


def _extra_exempt_exact() -> frozenset[str]:
    raw = settings.AUTH_EXEMPT_PATHS_EXTRA.strip()
    if not raw:
        return frozenset()
    return frozenset(p.strip() for p in raw.split(",") if p.strip())


def _extra_exempt_prefixes() -> tuple[str, ...]:
    raw = settings.AUTH_EXEMPT_PREFIXES_EXTRA.strip()
    if not raw:
        return ()
    return tuple(p.strip() for p in raw.split(",") if p.strip())


def _is_exempt(path: str, method: str) -> bool:
    if path in _default_exempt_exact() or path in _extra_exempt_exact():
        return True
    for prefix in _extra_exempt_prefixes():
        if path.startswith(prefix):
            return True
    if method == "GET" and path in ("/api/o1/catalogue", "/api/o1/sos-issues"):
        return True
    return False


class GatewayJWTMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method == "OPTIONS":
            return await call_next(request)

        path = request.url.path

        if not settings.JWT_AUTH_ENABLED:
            return await call_next(request)

        if _is_exempt(path, request.method):
            return await call_next(request)

        auth = request.headers.get("Authorization") or ""
        if not auth.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"error": "Authorization token is missing or invalid"},
            )

        token = auth[7:].strip()
        if not token:
            return JSONResponse(
                status_code=401,
                content={"error": "Invalid Authorization header format"},
            )

        try:
            user_payload = verify_access_token(token)
        except GatewayAuthError as e:
            return JSONResponse(status_code=e.status_code, content={"error": e.message})

        request.state.user_payload = user_payload
        return await call_next(request)
