# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tarayıcı getiricisi: bütçeli, koşullu (ETag/Last-Modified), yönlendirmeleri tek tek izleyen, boyut sınırlı.

- Her istek (yönlendirme adımları dahil) sunucu bütçesinden geçer.
- HTML olmayan yanıtın gövdesi indirilmez (PDF, görsel); sayfa "taranmıyor" sayılır.
- Kimlik bilgisi/çerez gönderilmez; dürüst bir User-Agent kullanılır.
- Proje alan adları dışına giden yönlendirme izlenmez (hedef kaydedilir).
- Özel/yerel ağ adreslerine istek atılmaz (yerel test sunucusu açıkça güvenilir sayılmadıkça).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

from pcc import __version__
from pcc.crawl.polite import Budgets
from pcc.rules.fetch import _decode, is_private_host, looks_like_challenge

# Kimlik ve robots belirteci eski adla kalır: sitelerin robots.txt/izin kuralları bu ada yazılmış olabilir.
USER_AGENT = f"Mozilla/5.0 (compatible; ProjectControlCenter/{__version__}; site sahibi denetimi)"
ROBOTS_TOKEN = "projectcontrolcenter"  # noqa: S105 — robots.txt ürün adı, gizli değer değil
MAX_BODY = 5 * 1024 * 1024
MAX_REDIRECTS = 5


@dataclass(slots=True)
class FetchResult:
    url: str
    final_url: str
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    redirects: list[tuple[int, str]] = field(default_factory=list)
    body: bytes = b""
    text: str | None = None
    content_type: str | None = None
    elapsed_ms: int = 0
    error: str | None = None
    challenge: bool = False
    not_modified: bool = False
    truncated: bool = False
    stopped: bool = False          # bütçe/durdurma nedeniyle istek yapılmadı

    @property
    def is_html(self) -> bool:
        return bool(self.content_type and ("html" in self.content_type))


class CrawlFetcher:
    def __init__(self, client: Any, budgets: Budgets, *, trusted_hosts: frozenset[str] = frozenset(),
                 user_agent: str = USER_AGENT) -> None:
        self.client = client
        self.budgets = budgets
        self.trusted_hosts = {h.lower() for h in trusted_hosts}
        self.user_agent = user_agent

    def _blocked(self, url: str) -> str | None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return "yalnızca http/https adresleri taranır"
        host = parts.hostname.lower()
        if host in self.trusted_hosts:
            return None
        if is_private_host(host):
            return "özel/yerel ağ adresi; güvenlik nedeniyle taranmadı"
        return None

    def get(self, url: str, *, server_key: str, stop: threading.Event, follow_hosts: frozenset[str],
            etag: str | None = None, last_modified: str | None = None, accept: str = "text/html,application/xhtml+xml",
            want_body: str = "html", max_bytes: int = MAX_BODY, follow: bool = True,
            cache_bust: str | None = None) -> FetchResult:
        """want_body: 'html' (yalnızca HTML gövdesi) · 'any' (sitemap, robots: her tür).
        follow=False: yönlendirme izlenmez (sayfa taraması: hedef ayrı sayfa olarak kuyruğa alınır, iki kez
        istenmez); sonuçta durum ilk yanıtın kodu (301/302…), final_url yönlendirme hedefidir.
        cache_bust: verilirse istek `?_pcc_nonce=<değer>` ile yapılır ve no-cache başlıkları eklenir
        (doğrulama motoru: önbellek kırılmadan taze kanıt sayılmaz; cf-cache-status yanıt başlıklarında
        zaten tutulur, result.headers.get('cf-cache-status') ile okunur)."""
        hops: list[tuple[int, str]] = []
        current = f"{url}{'&' if '?' in url else '?'}_pcc_nonce={cache_bust}" if cache_bust else url
        started = time.monotonic()
        for _ in range(MAX_REDIRECTS + 1):
            blocked = self._blocked(current)
            if blocked:
                return FetchResult(url, current, 0, redirects=hops, error=blocked)
            if not self.budgets.acquire(server_key, stop):
                return FetchResult(url, current, 0, redirects=hops, error="durduruldu", stopped=True)
            t0 = time.monotonic()
            headers = {"User-Agent": self.user_agent, "Accept": accept, "Accept-Language": "tr,en;q=0.5"}
            if cache_bust:
                headers["Cache-Control"] = "no-cache"
                headers["Pragma"] = "no-cache"
            if etag and not hops:
                headers["If-None-Match"] = etag
            if last_modified and not hops:
                headers["If-Modified-Since"] = last_modified
            status = 0
            try:
                with self.client.stream("GET", current, headers=headers) as r:
                    status = r.status_code
                    resp_headers = {k.lower(): v for k, v in r.headers.items()}
                    location = resp_headers.get("location")
                    if 300 <= status < 400 and status != 304 and location:
                        nxt = urljoin(current, location)   # bozuk adres hata verebilir: hak iki kez bırakılmasın
                        elapsed = int((time.monotonic() - t0) * 1000)
                        self.budgets.release(server_key, status, elapsed)
                        hops.append((status, nxt))
                        host = (urlsplit(nxt).hostname or "").lower()
                        if not follow or host not in follow_hosts:
                            return FetchResult(url, nxt, status, resp_headers, hops,
                                               elapsed_ms=int((time.monotonic() - started) * 1000),
                                               error=None)
                        current = nxt
                        continue
                    ctype = (resp_headers.get("content-type") or "").split(";")[0].strip().lower() or None
                    body = b""
                    truncated = False
                    if status != 304 and (want_body == "any" or (ctype and "html" in ctype)):
                        for chunk in r.iter_bytes():
                            body += chunk
                            if len(body) > max_bytes:
                                body, truncated = body[:max_bytes], True
                                break
                    elapsed = int((time.monotonic() - t0) * 1000)
            except Exception as exc:  # ağ hatası: kanıt "ulaşılamadı"
                elapsed = int((time.monotonic() - t0) * 1000)
                self.budgets.release(server_key, 0, elapsed)
                return FetchResult(url, current, 0, redirects=hops, elapsed_ms=elapsed,
                                   error=f"ulaşılamadı: {type(exc).__name__}")
            self.budgets.release(server_key, status, elapsed)
            result = FetchResult(url, current, status, resp_headers, hops, body, None, ctype,
                                 int((time.monotonic() - started) * 1000), not_modified=status == 304,
                                 truncated=truncated)
            if body:
                result.text = _decode(body, resp_headers.get("content-type"))
                result.challenge = looks_like_challenge(status, resp_headers, result.text)
            return result
        return FetchResult(url, current, 0, redirects=hops, error="çok fazla yönlendirme")
