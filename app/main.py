from urllib.parse import urlencode, urlparse, urlunparse

import websockets
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.middleware.jwt_middleware import GatewayJWTMiddleware
from app.middleware.rate_limit_middleware import RateLimitMiddleware
from app.proxy import forward_request


def create_app() -> FastAPI:
    app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION, docs_url="/gateway/docs", openapi_url="/gateway/openapi.json")

    # Order: JWT runs inside CORS (CORS added last = outermost, runs first on request)
    app.add_middleware(GatewayJWTMiddleware)
    app.add_middleware(RateLimitMiddleware)

    origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.get("/")
    async def root() -> dict:
        return {"service": settings.APP_NAME, "docs": "/gateway/docs", "health": "/health"}

    @app.get("/health")
    async def gateway_health() -> dict:
        return {
            "status": "ok",
            "service": settings.APP_NAME,
            "jwt_auth_enabled": settings.JWT_AUTH_ENABLED,
            "routes": {
                "user": settings.USER_SERVICE_URL,
                "vehicle": settings.VEHICLE_SERVICE_URL,
                "notification": settings.NOTIFICATION_SERVICE_URL,
                "order": settings.ORDER_SERVICE_URL,
            },
        }

    @app.api_route(
        "/api/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def proxy_api(path: str, request: Request):
        del path
        return await forward_request(request)

    @app.websocket("/ws/jobs/{job_id}/tracking")
    async def ws_job_tracking(websocket: WebSocket, job_id: str) -> None:
        """
        Spec contract:
          client connects to ws://gateway/ws/jobs/{job_id}/tracking
        Gateway authenticates via Bearer access token, then proxies to Order MS WS.
        """
        auth = websocket.headers.get("Authorization") or ""
        if not auth.startswith("Bearer "):
            await websocket.close(code=4401)
            return
        token = auth[7:].strip()
        if not token:
            await websocket.close(code=4401)
            return

        await websocket.accept()

        # Convert ORDER_SERVICE_URL (http/https) → ws/wss and attach token query param.
        parsed = urlparse(settings.ORDER_SERVICE_URL.rstrip("/"))
        scheme = "wss" if parsed.scheme == "https" else "ws"
        ws_url = urlunparse(
            (
                scheme,
                parsed.netloc,
                f"/ws/jobs/{job_id}/tracking",
                "",
                urlencode({"token": token}),
                "",
            )
        )

        try:
            async with websockets.connect(ws_url) as upstream:
                async def _client_to_upstream() -> None:
                    try:
                        while True:
                            msg = await websocket.receive_text()
                            await upstream.send(msg)
                    except WebSocketDisconnect:
                        return
                    except Exception:
                        return

                async def _upstream_to_client() -> None:
                    try:
                        async for msg in upstream:
                            if isinstance(msg, bytes):
                                await websocket.send_bytes(msg)
                            else:
                                await websocket.send_text(str(msg))
                    except Exception:
                        return

                import asyncio

                t1 = asyncio.create_task(_client_to_upstream())
                t2 = asyncio.create_task(_upstream_to_client())
                done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
        except Exception:
            try:
                await websocket.close(code=1011)
            except Exception:
                pass

    return app


app = create_app()
