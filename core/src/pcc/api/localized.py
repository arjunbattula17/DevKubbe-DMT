# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 92: dil seçimi ve yerelleştirilmiş JSON yanıtı.

`LangMiddleware` isteğin `Accept-Language` başlığından dili seçer (CORS'ta zaten izinli standart başlık; ayrı ön
denetim gerekmez). `LocalizedJSONResponse` varsayılan yanıt sınıfıdır: dil İngilizceyse kullanıcı metinlerini
`pcc.i18n.translate_payload` ile çevirir. Türkçede hiçbir şey değişmez.
"""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from pcc.i18n import current_lang, lang_from_header, set_lang, translate_payload


class LocalizedJSONResponse(JSONResponse):
    def render(self, content: Any) -> bytes:
        if current_lang() == "en":
            content = translate_payload(content, "en")
        return super().render(content)


class LangMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            header = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"accept-language"), "")
            set_lang(lang_from_header(header))
        await self.app(scope, receive, send)
