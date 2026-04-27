from __future__ import annotations

import httpx
from fastapi import Request, Response

from app.core.config import settings

HOP_BY_HOP: frozenset[str] = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)


def _resolve_upstream(path: str) -> str | None:
    if path.startswith("/api/u1"):
        return settings.USER_SERVICE_URL.rstrip("/")
    if path.startswith("/api/o1"):
        return settings.ORDER_SERVICE_URL.rstrip("/")
    if path.startswith("/api/n1"):
        return settings.NOTIFICATION_SERVICE_URL.rstrip("/")
    if path.startswith("/api/v1/notifications"):
        return settings.NOTIFICATION_SERVICE_URL.rstrip("/")
    if path.startswith("/api/v1"):
        return settings.VEHICLE_SERVICE_URL.rstrip("/")
    return None


def _filter_request_headers(request: Request, raw_path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in request.headers.items():
        lk = key.lower()
        if lk in HOP_BY_HOP:
            continue
        out[key] = value

    user_ctx = getattr(request.state, "user_payload", None)
    if isinstance(user_ctx, dict):
        out["X-User-Id"] = user_ctx["user_id"]
        if user_ctx.get("email"):
            out["X-User-Email"] = str(user_ctx["email"])
        if user_ctx.get("mobile_no"):
            out["X-User-Mobile"] = str(user_ctx["mobile_no"])
        if user_ctx.get("role_id") is not None:
            out["X-Role-Id"] = str(user_ctx["role_id"])
        if user_ctx.get("role_type"):
            out["X-User-Role"] = str(user_ctx["role_type"])
        if user_ctx.get("hub_id") is not None:
            out["X-Hub-Id"] = str(user_ctx["hub_id"])

    if raw_path.startswith("/api/v1/notifications") and settings.NOTIFICATION_INTERNAL_API_KEY.strip():
        out["X-Internal-Api-Key"] = settings.NOTIFICATION_INTERNAL_API_KEY.strip()
    return out


def _filter_response_headers(headers: httpx.Headers) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in headers.items():
        lk = key.lower()
        if lk in HOP_BY_HOP:
            continue
        if lk == "content-length":
            continue
        out[key] = value
    return out


async def forward_request(request: Request) -> Response:
    raw_path = request.url.path
    base = _resolve_upstream(raw_path)
    if base is None:
        return Response(content=b'{"error":"Not found"}', status_code=404, media_type="application/json")

    url = base + raw_path
    if request.url.query:
        url = f"{url}?{request.url.query}"

    body = await request.body()
    headers = _filter_request_headers(request, raw_path)

    async with httpx.AsyncClient(timeout=settings.PROXY_TIMEOUT_SEC) as client:
        upstream = await client.request(
            request.method,
            url,
            headers=headers,
            content=body if body else None,
        )

    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=_filter_response_headers(upstream.headers),
        media_type=upstream.headers.get("content-type"),
    )
