from __future__ import annotations

import time
from dataclasses import dataclass

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings

try:
    import redis  # type: ignore
except ImportError:  # pragma: no cover
    redis = None


@dataclass
class _Bucket:
    tokens: float
    last: float


_mem: dict[str, _Bucket] = {}


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def _key(request: Request) -> str:
    # Keep it simple: per-IP global bucket.
    return f"rl:{_client_ip(request)}"


def _take_mem(key: str, now: float, refill_per_sec: float, capacity: int) -> bool:
    b = _mem.get(key)
    if b is None:
        b = _Bucket(tokens=float(capacity), last=now)
        _mem[key] = b
    elapsed = max(0.0, now - b.last)
    b.last = now
    b.tokens = min(float(capacity), b.tokens + elapsed * refill_per_sec)
    if b.tokens < 1.0:
        return False
    b.tokens -= 1.0
    return True


def _redis_client():
    url = settings.RATE_LIMIT_REDIS_URL.strip()
    if not url or redis is None:
        return None
    try:
        return redis.Redis.from_url(url, decode_responses=True)
    except Exception:
        return None


LUA_TAKE = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local refill = tonumber(ARGV[2])
local cap = tonumber(ARGV[3])

local data = redis.call("HMGET", key, "tokens", "last")
local tokens = tonumber(data[1])
local last = tonumber(data[2])
if tokens == nil then tokens = cap end
if last == nil then last = now end
local elapsed = math.max(0, now - last)
tokens = math.min(cap, tokens + elapsed * refill)
local allowed = 0
if tokens >= 1 then
  allowed = 1
  tokens = tokens - 1
end
redis.call("HMSET", key, "tokens", tokens, "last", now)
redis.call("EXPIRE", key, 120)
return allowed
"""


def _take_redis(key: str, now: float, refill_per_sec: float, capacity: int) -> bool:
    r = _redis_client()
    if r is None:
        return _take_mem(key, now, refill_per_sec, capacity)
    try:
        allowed = r.eval(LUA_TAKE, 1, key, now, refill_per_sec, capacity)
        return bool(int(allowed) == 1)
    except Exception:
        return _take_mem(key, now, refill_per_sec, capacity)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if not settings.RATE_LIMIT_ENABLED:
            return await call_next(request)
        if request.method == "OPTIONS":
            return await call_next(request)

        now = time.time()
        key = _key(request)
        refill = max(float(settings.RATE_LIMIT_RPS), 0.1)
        cap = max(int(settings.RATE_LIMIT_BURST), 1)
        ok = _take_redis(key, now, refill, cap)
        if not ok:
            return JSONResponse(status_code=429, content={"error": "Rate limit exceeded"})
        return await call_next(request)

