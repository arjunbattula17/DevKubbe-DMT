# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Kuyruğu şablon grupları (Faz 74): aynı klasördeki sayfalar aynı tasarımı paylaşır.

Örnek: bir kurye sitesinin 17 ilçe sayfası (`/hizmet-bolgeleri/<ilce>-vip-kurye`) üst bilgi, menü, alt bilgi ve CSS'i
tek kaynaktan alır; ama ana içerik her sayfada elle yazılmıştır (kiminde tablo yok, kiminde iki tablo, kiminde SSS
kutusu). Bu yüzden "birine bakmak hepsine bakmaktır" yalnız aynı içerik türündeki sayfalar için doğrudur: her içerik
türünden bir temsilci kontrol edilir, diğer sayfalar kendi UI testi temizse kullanıcının onayıyla kapanır.

Bu modül saf fonksiyonlardır (veritabanı yok); kuyruk mantığı `service.ReviewQueue.templates`'tedir.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

GROUP_MIN = 3   # bir klasörde en az bu kadar açık kayıt varsa şablon grubu sayılır

# Mobilde düzeni en çok bozan içerik blokları; bulunup bulunmamaları içerik türünü belirler.
BLOCKS: tuple[tuple[str, str], ...] = (
    ("table", "tablo"),
    ("details", "açılır kutu"),
    ("form", "form"),
    ("iframe", "gömülü içerik"),
    ("video", "video"),
)
_BLOCK_RE = {key: re.compile(rf"<{key}\b", re.IGNORECASE) for key, _ in BLOCKS}
_MAIN_RE = re.compile(r"<main\b.*?</main\s*>", re.IGNORECASE | re.DOTALL)
UNKNOWN_TR = "içerik okunamadı"


def template_key(url: str) -> str | None:
    """Sayfanın şablon anahtarı: üst klasörü (`/hizmet-bolgeleri/nilufer` → `/hizmet-bolgeleri/`). Kök düzeydeki
    sayfalar (`/hakkimizda`, `/`) ve klasörün kendi sayfası (`/hizmet-bolgeleri/`) gruba girmez: tasarımları
    farklıdır."""
    path = urlsplit(url).path or "/"
    if path.endswith("/"):
        path = path[:-1]
    parent, _, leaf = path.rpartition("/")
    if not parent or not leaf:
        return None
    return f"{parent}/"


def blocks_of(html: str) -> frozenset[str]:
    """Ana içerikte (`<main>` varsa yalnız orada) bulunan blok türleri. Ortak üst/alt bilgideki form gibi bloklar
    grubun her sayfasında aynı olduğu için türü bölmez; yine de `<main>` varsa dışı sayılmaz."""
    m = _MAIN_RE.search(html)
    scope = m.group(0) if m else html
    return frozenset(key for key, _ in BLOCKS if _BLOCK_RE[key].search(scope))


def variant_key(blocks: frozenset[str] | None) -> str:
    return "?" if blocks is None else ",".join(key for key, _ in BLOCKS if key in blocks) or "-"


def variant_label(blocks: frozenset[str] | None) -> str:
    """Türkçe tür adı: "tablo + açılır kutu", "düz metin" ya da "içerik okunamadı"."""
    if blocks is None:
        return UNKNOWN_TR
    names = [name for key, name in BLOCKS if key in blocks]
    return " + ".join(names) if names else "düz metin"
