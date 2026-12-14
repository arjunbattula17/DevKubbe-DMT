# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gelen Mesajlar (Faz 59): sitenin salt-okunur gelen kutusu adresini çeken istemci.

Yalnız GET; anahtar `Authorization: Bearer` başlığında gider, loga/hata metnine yazılmaz. Yönlendirme izlenmez
(başka bir alana yönlendirmede başlık düşer ya da yanlış yere gider): kullanıcıya doğru adres söylenir.
"""

from __future__ import annotations

import json
from typing import Any

from pcc import __version__
from pcc.inbox import model

USER_AGENT = f"ProjectControlCenter/{__version__} (Gelen Mesajlar; salt-okunur)"


class InboxError(ValueError):
    pass


class InboxNotFound(InboxError):
    pass


def fetch_page(url: str, token: str, *, since: str | None, limit: int = model.PAGE_LIMIT,
               transport: Any = None, timeout: float = 20.0) -> tuple[list[Any], bool]:
    """Bir sayfa kayıt çeker: (ham kayıtlar, has_more). Hatalar Türkçe `InboxError`."""
    import httpx2

    params: dict[str, Any] = {"limit": limit}
    if since:
        params["since"] = since
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": USER_AGENT}
    try:
        with httpx2.Client(transport=transport, timeout=httpx2.Timeout(timeout, connect=8.0),
                           follow_redirects=False) as http, http.stream("GET", url, params=params,
                                                                        headers=headers) as r:
            status = r.status_code
            location = r.headers.get("location", "")
            body = b""
            if status == 200:
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > model.MAX_RESPONSE_BYTES:
                        raise InboxError("Yanıt çok büyük (5 MB üstü); site sözleşmedeki sınırı aşıyor")
    except InboxError:
        raise
    except Exception as exc:
        raise InboxError(f"Siteye ulaşılamadı ({type(exc).__name__})") from exc
    if status in (301, 302, 303, 307, 308):
        raise InboxError(f"Adres yönlendiriyor ({status} → {location[:200]}); bağlantıdaki adresi bununla"
                         " değiştirin")
    if status == 404:
        raise InboxError("Adres bulunamadı (404): site henüz güncellenmemiş ya da sitede DEVKUBBE_INBOX_TOKEN"
                         " tanımlı değil")
    if status == 401:
        raise InboxError("Anahtar kabul edilmedi (401): sitedeki DEVKUBBE_INBOX_TOKEN ile DevKubbe'deki anahtar"
                         " aynı değil")
    if status == 403:
        raise InboxError("Erişim engellendi (403): Cloudflare ya da güvenlik duvarı isteği engelliyor olabilir")
    if status == 429:
        raise InboxError("Site çok sık istek nedeniyle geçici olarak reddetti (429)")
    if status != 200:
        raise InboxError(f"Site hata döndürdü: HTTP {status}")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise InboxError("Yanıt JSON değil (bot koruması ya da hata sayfası olabilir)") from None
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise InboxError("Yanıt sözleşmedeki biçimde değil (items listesi yok)")
    version = data.get("version")
    if version not in (1, "1"):
        raise InboxError(f"Desteklenmeyen sözleşme sürümü: {str(version)[:20]}")
    return data["items"], bool(data.get("has_more"))
