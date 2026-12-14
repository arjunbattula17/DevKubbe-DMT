# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yerel API koruması (saf ASGI ara katmanı; SSE akışlarıyla uyumlu).

1. Host başlığı yalnızca 127.0.0.1:<port> / localhost:<port> olabilir (DNS rebinding koruması).
2. Origin başlığı varsa yalnızca Tauri penceresi (ve geliştirmede Vite) kabul edilir.
3. /api/* altındaki her istek her açılışta yeniden üretilen Bearer token ister.
4. CORS ön-uçuş (OPTIONS) istekleri yalnızca izinli origin'ler için, token'sız yanıtlanır.
5. Yakalanmamış hata (500) da CORS başlığıyla döner: FastAPI'nin genel hata yanıtı bu katmanın dışında üretilir ve
   başlıksız 500'ü masaüstü penceresi okuyamaz, "çekirdeğe/sunucuya ulaşılamadı" (ağ hatası) sanır.
"""

from __future__ import annotations

import hmac
import json
import logging
from collections.abc import Awaitable, Callable, Iterable

from pcc.i18n import translate

TAURI_ORIGINS = frozenset({"http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"})
DEV_ORIGINS = frozenset({"http://127.0.0.1:1420", "http://localhost:1420"})
UNEXPECTED_TR = "Beklenmeyen bir hata oluştu; ayrıntılar log dosyasında."
log = logging.getLogger("pcc.app")

_CORS_HEADERS = [
    (b"access-control-allow-headers", b"authorization, content-type"),
    (b"access-control-allow-methods", b"GET, POST, PUT, PATCH, DELETE, OPTIONS"),
    (b"access-control-max-age", b"600"),
    (b"vary", b"Origin"),
]

ASGIApp = Callable[[dict, Callable[[], Awaitable[dict]], Callable[[dict], Awaitable[None]]], Awaitable[None]]


class LocalGuard:
    def __init__(
        self,
        app: ASGIApp,
        *,
        token: str,
        allowed_hosts: Callable[[], Iterable[str]],
        allow_dev_origins: bool = False,
    ) -> None:
        self.app = app
        self.token = token.encode()
        self.allowed_hosts = allowed_hosts
        self.origins = TAURI_ORIGINS | (DEV_ORIGINS if allow_dev_origins else frozenset())

    async def __call__(self, scope: dict, receive, send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        host = headers.get("host", "")
        if host not in set(self.allowed_hosts()):
            await _reject(send, scope, 421, "Geçersiz Host başlığı")
            return

        origin = headers.get("origin")
        if origin is not None and origin not in self.origins:
            await _reject(send, scope, 403, "İzin verilmeyen kaynak (Origin)")
            return

        path: str = scope.get("path", "")
        method: str = scope.get("method", "GET")

        if scope["type"] == "http" and method == "OPTIONS" and origin:
            await send({
                "type": "http.response.start",
                "status": 204,
                "headers": [(b"access-control-allow-origin", origin.encode()), *_CORS_HEADERS],
            })
            await send({"type": "http.response.body", "body": b""})
            return

        if path.startswith("/api/"):
            auth = headers.get("authorization", "")
            supplied = auth[7:].encode() if auth.lower().startswith("bearer ") else b""
            if not supplied or not hmac.compare_digest(supplied, self.token):
                await _reject(send, scope, 401, "Yetkisiz istek")
                return

        if scope["type"] == "http":
            cors = [(b"access-control-allow-origin", origin.encode()), *_CORS_HEADERS] if origin else []
            started = False

            async def send_wrapper(message: dict) -> None:
                nonlocal started
                if message["type"] == "http.response.start":
                    started = True
                    extra = [(b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"), *cors]
                    message = {**message, "headers": [*message.get("headers", []), *extra]}
                await send(message)

            try:
                await self.app(scope, receive, send_wrapper)
            except Exception:
                if started:
                    raise
                log.exception("Beklenmeyen hata")
                await _reject(send, scope, 500, UNEXPECTED_TR, cors)
        else:
            await self.app(scope, receive, send)


async def _reject(send, scope: dict, status: int, detail: str, extra: list | None = None) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 4401 if status == 401 else 4403})
        return
    body = json.dumps({"detail": translate(detail)}, ensure_ascii=False).encode("utf-8")  # Faz 92: seçili dil
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [(b"content-type", b"application/json; charset=utf-8"), (b"cache-control", b"no-store"),
                    *(extra or [])],
    })
    await send({"type": "http.response.body", "body": body})
