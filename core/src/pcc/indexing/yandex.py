# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yandex Webmaster API v4 istemcisi (OAuth belirteci ile) — gsc-panel/yandex.py'nin taşınmış hâli.

GERÇEK API İLE HENÜZ DENENMEDİ: alan adları resmî belgelerden ve gsc-panel'den alındı. Belirteç kullanıcı
tarafından https://oauth.yandex.com/authorize?response_type=token&client_id=<ID> ile alınıp yapıştırılır;
adres çubuğundaki `#access_token=…` parçası da kabul edilir. Kimlik deposunda `yandex` etiketiyle şifreli durur.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs, quote

ROOT = "https://api.webmaster.yandex.net/v4"


class YandexError(RuntimeError):
    def __init__(self, message: str, code: str | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.code, self.status = code, status

    @property
    def quota(self) -> bool:
        return self.code == "QUOTA_EXCEEDED" or self.status == 429

    @property
    def auth(self) -> bool:
        return self.status in (401, 403) or self.code in ("INVALID_OAUTH_TOKEN", "INVALID_USER_ID",
                                                           "HOST_NOT_VERIFIED")

    @property
    def already_added(self) -> bool:
        return self.code == "URL_ALREADY_ADDED"


def clean_token(raw: str) -> str:
    token = (raw or "").strip()
    if token.startswith("#") or "access_token=" in token:
        token = parse_qs(token.split("#", 1)[-1]).get("access_token", [""])[0]
    if len(token) < 20 or " " in token:
        raise YandexError("Bu bir Yandex OAuth belirtecine benzemiyor")
    return token


def host_name(host_id: str) -> str:
    """'https:ornek.com:443' → 'ornek.com'."""
    parts = host_id.split(":")
    return (parts[1] if len(parts) >= 2 else host_id).lower()


class YandexClient:
    def __init__(self, token: str, user_id: int | None = None, *, transport: Any = None, timeout: float = 60.0,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        import httpx2

        self.user_id = user_id
        self._sleep = sleep
        self._http = httpx2.Client(base_url=ROOT, transport=transport, timeout=httpx2.Timeout(timeout, connect=10.0),
                                   headers={"Authorization": f"OAuth {token}", "Content-Type": "application/json",
                                            "User-Agent": "PCC/1.0 (Yandex Webmaster)"})

    def __enter__(self) -> YandexClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self._http.close()

    def _call(self, path: str, params: dict[str, Any] | None = None, body: Any = None) -> Any:
        for attempt in range(3):
            try:
                if body is None:
                    r = self._http.get(path, params=params)
                else:
                    r = self._http.post(path, params=params, json=body)
            except Exception as exc:
                if attempt == 2:
                    raise YandexError(f"Yandex'e ulaşılamadı ({type(exc).__name__})") from exc
                self._sleep(2.0 * (attempt + 1))
                continue
            if r.status_code >= 500 and attempt < 2:
                self._sleep(2.0 * (attempt + 1))
                continue
            try:
                data = r.json() if r.content else {}
            except ValueError:
                data = {}
            if r.status_code >= 400:
                d = data if isinstance(data, dict) else {}
                raise YandexError(str(d.get("error_message") or d.get("error_code") or f"HTTP {r.status_code}")[:300],
                                  d.get("error_code"), r.status_code)
            return data
        raise YandexError("Yandex isteği başarısız")

    def me(self) -> int:
        self.user_id = int(self._call("/user")["user_id"])
        return self.user_id

    def _host(self, host_id: str) -> str:
        if self.user_id is None:
            self.me()
        return f"/user/{self.user_id}/hosts/{quote(host_id, safe='')}"

    def hosts(self) -> list[dict[str, Any]]:
        if self.user_id is None:
            self.me()
        return list((self._call(f"/user/{self.user_id}/hosts") or {}).get("hosts") or [])

    def summary(self, host_id: str) -> dict[str, Any]:
        return self._call(self._host(host_id) + "/summary") or {}

    def sitemaps(self, host_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        cursor = None
        while True:
            params: dict[str, Any] = {"limit": 100}
            if cursor:
                params["from"] = cursor
            part = (self._call(self._host(host_id) + "/sitemaps", params) or {}).get("sitemaps") or []
            out += part
            if len(part) < 100:
                return out
            cursor = part[-1]["sitemap_id"]

    def add_sitemap(self, host_id: str, url: str) -> None:
        """Sitemap'i Yandex'e ekler (user-added-sitemaps). Silme çağrısı bilerek yok."""
        self._call(self._host(host_id) + "/user-added-sitemaps", body={"url": url})

    def recrawl_quota(self, host_id: str) -> tuple[int, int]:
        """(günlük kota, bugün kalan)."""
        r = self._call(self._host(host_id) + "/recrawl/quota") or {}
        return int(r.get("daily_quota") or 0), int(r.get("quota_remainder") or 0)

    def recrawl(self, host_id: str, url: str) -> int | None:
        r = self._call(self._host(host_id) + "/recrawl/queue", body={"url": url}) or {}
        rem = r.get("quota_remainder")
        return int(rem) if rem is not None else None
