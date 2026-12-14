# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""IndexNow istemci arayüzü (Bing/Yandex ortak protokolü — https://www.indexnow.org/).

BU FAZDA GERÇEK INDEXNOW ÇAĞRISI YAPILMAZ (REAL_INDEXNOW_ENABLED kasıtlı olarak sabit kapalı — bkz.
`pcc.gsc.client.REAL_GSC_ENABLED` ile aynı desen). Protokol tek bir uç noktaya (api.indexnow.org) adres listesi
gönderir; Bing ve Yandex bu listeyi aralarında paylaşır. Gerçek anahtar/çağrı ayrı bir kullanıcı onayıyla eklenecek.

Google Indexing API bu modülde YOKTUR: Google, bu API'yi yalnızca iş ilanı/canlı yayın sayfaları için izinli
kılar; normal sayfalarda kullanımı politika ihlalidir.
"""

from __future__ import annotations

from typing import Any, Protocol

REAL_INDEXNOW_ENABLED = False  # kasıtlı olarak sabit kapalı; açılması ayrı kullanıcı onayı + kod değişikliği ister


class IndexNowError(RuntimeError):
    pass


class IndexNowClient(Protocol):
    def submit(self, urls: list[str]) -> None: ...


class DisabledIndexNowClient:
    """Gerçek bağlantı açılana kadar varsayılan istemci: her çağrı açık bir hata verir (sahte veri üretmez)."""

    def submit(self, urls: list[str]) -> None:
        raise IndexNowError("Gerçek IndexNow bağlantısı bu sürümde kapalı")


class FakeIndexNowClient:
    """Test ve arayüz geliştirmesi için; gerçek ağ çağrısı yapmaz."""

    def __init__(self) -> None:
        self.submitted: list[str] = []

    def submit(self, urls: list[str]) -> None:
        self.submitted.extend(urls)


def default_client() -> Any:
    return DisabledIndexNowClient()
