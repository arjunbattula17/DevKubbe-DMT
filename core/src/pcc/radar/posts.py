# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı yazı kaydı (Faz 75): proje deposundaki `.claude/gundem-radari.json`.

Radar konusu için yazı yazan ya da var olan yazıyı güncelleyen Claude oturumu (ya da kişi) kaydı bu dosyaya ekler;
DevKubbe dosyayı yalnız OKUR (masaüstü: proje klasörü, sunucu: ana dalın kopyası) ve yazıyı konuya bağlar. Böylece
"Makale yazdır" dışında yazılan yazı da radar listesinde "yazıldı" görünür.

    {"surum": 1, "yazilar": [
      {"konu": 36, "yazi": "diyanet-sevval-umresi-2027", "tur": "yeni"},
      {"haber": "https://hacumre.diyanet.gov.tr/Detay/885/", "yazi": "diyanet-mart-2027-umre-turlari",
       "tur": "guncelleme"}
    ]}

- `konu`: radar konu numarası (DevKubbe'de kartta "#36"). Bilinmiyorsa `haber`: konudaki herhangi bir haberin adresi.
- `yazi`: Blog Merkezi'ndeki kısa ad (slug); yazının yolu ya da tam adresi de olur.
- `tur`: `yeni` (varsayılan) ya da `guncelleme`. Diğer alanlar (`tarih`, `not`…) yok sayılır.

Saf fonksiyonlar: dosya/veritabanı yok. Okuma `pcc.strategy.schema.load_text` ile (boyut/derinlik sınırlı).
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from pcc.strategy.schema import StrategyValidationError, load_text

FILE_REL = PurePosixPath(".claude") / "gundem-radari.json"
MAX_FILE_BYTES = 256 * 1024
MAX_ENTRIES = 2000
SLUG_MAX = 300
URL_MAX = 2000
KINDS = ("yeni", "guncelleme")


class PostsFileError(ValueError):
    pass


def news_key(url: str) -> str:
    """Haber adresini karşılaştırma anahtarı: şema, `www.`, sondaki `/` ve çapa farkı yok; sorgu korunur."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    return f"{host}{path}" + (f"?{parts.query}" if parts.query else "")


def parse(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Dosyayı okur: (geçerli kayıtlar, Türkçe hata satırları). Bozuk kayıt atlanır, diğerleri okunur."""
    try:
        data = load_text(text, "json")
    except StrategyValidationError as exc:
        # json modülünün İngilizce iletisi arayüze gitmez; yalnız yeri yazılır.
        where = exc.errors[0]["path"] if exc.errors else "(belge)"
        raise PostsFileError(f"JSON okunamadı ({where})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("yazilar"), list):
        raise PostsFileError("Dosyada 'yazilar' listesi yok")
    rows = data["yazilar"]
    if len(rows) > MAX_ENTRIES:
        raise PostsFileError(f"En çok {MAX_ENTRIES} kayıt olabilir")
    out: list[dict[str, Any]] = []
    errors: list[str] = []
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            errors.append(f"{n}. kayıt nesne değil")
            continue
        topic = row.get("konu")
        news = row.get("haber")
        slug = row.get("yazi")
        kind = row.get("tur") or "yeni"
        if isinstance(topic, str) and topic.strip().lstrip("#").isdigit():
            topic = int(topic.strip().lstrip("#"))
        if topic is not None and (isinstance(topic, bool) or not isinstance(topic, int) or topic < 1):
            errors.append(f"{n}. kayıt: 'konu' pozitif bir sayı olmalı")
            continue
        if news is not None and (not isinstance(news, str) or not news.startswith(("http://", "https://"))
                                 or len(news) > URL_MAX):
            errors.append(f"{n}. kayıt: 'haber' http(s) ile başlayan bir adres olmalı")
            continue
        if topic is None and news is None:
            errors.append(f"{n}. kayıt: 'konu' ya da 'haber' gerekli")
            continue
        if not isinstance(slug, str) or not slug.strip() or len(slug.strip()) > SLUG_MAX:
            errors.append(f"{n}. kayıt: 'yazi' (Blog Merkezi kısa adı) gerekli")
            continue
        if kind not in KINDS:
            errors.append(f"{n}. kayıt: 'tur' 'yeni' ya da 'guncelleme' olmalı")
            continue
        out.append({"topic_id": topic, "news_url": news, "slug": slug.strip(), "kind": kind})
    return out, errors
