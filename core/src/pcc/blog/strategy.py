# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Makale stratejisi (Faz 70): her projenin repo kökündeki `MAKALE-STRATEJISI.md` dosyası.

"Makale yazdır" (Gündem Radarı) Claude'a bu dosyaya harfiyen uymasını söyler; dosya projenin TEK makale
stratejisidir (eski belgeler projede `docs/eski-stratejiler/`'e taşındı). DevKubbe dosyayı okur, zorunlu bölümleri
denetler ve düzenlemeyi dosyaya yazar: masaüstünde doğrudan proje klasörüne, sunucuda kaydedenin bilgisayarındaki
ajanla (`blog.write_strategy`). Sunucu ana dalın kopyasını okuduğu için kaydedilen içerik push'a kadar
`blog_strategy_drafts`'ta "push bekliyor" olarak tutulur. Üzerine yazılan önceki sürüm yedeklenir (kural 2).
"""

from __future__ import annotations

import hashlib
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

from pcc.timeutil import now_iso

FILENAME = "MAKALE-STRATEJISI.md"
MAX_BYTES = 200_000
MIN_WORDS = 1200
# Zorunlu `##` bölümleri (bu sırayla). Değişirse projelerdeki dosyalar ve `tr.radar.strategy` yardımı güncellenir.
SECTIONS: tuple[str, ...] = (
    "Site ve hedef kitle",
    "Kanıt: tıklama getiren yazılar",
    "Konu seçimi ve öncelik",
    "Anahtar kelime ve arama niyeti",
    "Makale yapısı",
    "Ton ve dil",
    "SEO ve GEO kuralları",
    "Doğruluk ve kaynaklar",
    "Görsel kuralları",
    "Teknik biçim",
    "Yasaklar",
    "Güncelleme kaydı",
)
_HEADING = re.compile(r"^##[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
_UPDATED = re.compile(r"Güncellendi:\s*(\d{4}-\d{2}-\d{2})")


class StrategyError(ValueError):
    """Kullanıcıya gösterilecek Türkçe hata."""


def _key(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.replace("ı", "i").replace("İ", "i").casefold())
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in folded if not unicodedata.combining(c)))


def check(text: str) -> dict[str, Any]:
    """Zorunlu bölümler, kelime sayısı, güncelleme tarihi ve kalite durumu (`tam` / `eksik`)."""
    found = {_key(h) for h in _HEADING.findall(text)}
    sections = [{"title": s, "present": _key(s) in found} for s in SECTIONS]
    missing = [s["title"] for s in sections if not s["present"]]
    words = len(re.findall(r"\w+", text))
    m = _UPDATED.search(text[:2000])
    return {"sections": sections, "missing": missing, "words": words, "min_words": MIN_WORDS,
            "updated": m.group(1) if m else None,
            "quality": "tam" if not missing and words >= MIN_WORDS else "eksik"}


RADAR_RULES_MAX = 1600


def radar_rules(text: str | None) -> str | None:
    """Gündem Radarı değerlendirmesine giden site kuralı (Faz 71): "Konu seçimi ve öncelik" bölümünde "Gündem Radarı"
    geçen satırdan bölüm sonuna kadar. Bulunamazsa None (değerlendirme yalnız site odağıyla yapılır)."""
    if not text:
        return None
    heads = list(_HEADING.finditer(text))
    for i, h in enumerate(heads):
        if _key(h.group(1)) != _key("Konu seçimi ve öncelik"):
            continue
        body = text[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        at = body.find("Gündem Radarı haberinden")   # asıl kural paragrafı; yoksa ilk anıldığı satır
        at = at if at >= 0 else body.find("Gündem Radarı")
        if at < 0:
            return None
        start = body.rfind("\n", 0, at) + 1
        block = re.sub(r"\n{3,}", "\n\n", body[start:].strip())
        return block[:RADAR_RULES_MAX].rstrip() or None
    return None


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate(text: str) -> str:
    """Kaydedilecek içerik: UTF-8, boş değil, sınırlı boyut, ilk satır `# ` başlığı. Satır sonları LF'ye çekilir."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    if not text.strip():
        raise StrategyError("Strateji boş olamaz")
    if "\x00" in text:
        raise StrategyError("Strateji metninde geçersiz karakter var")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise StrategyError(f"Strateji en çok {MAX_BYTES // 1000} KB olabilir")
    if not text.lstrip().startswith("# "):
        raise StrategyError("Strateji '# <Site adı> — Makale Stratejisi' başlığıyla başlamalı")
    return text if text.endswith("\n") else text + "\n"


def read_file(repo: Path) -> str | None:
    path = repo / FILENAME
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES * 2:
            return None
        # CRLF'li \u00e7al\u0131\u015fma kopyas\u0131 (core.autocrlf) ayn\u0131 i\u00e7erik say\u0131l\u0131r
        return path.read_bytes().decode("utf-8").lstrip("\ufeff").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return None


def write_local(repo: Path, text: str, *, backup_dir: Path) -> dict[str, Any]:
    """Dosyayı proje klasörüne atomik yazar (masaüstünde ya da ajanda). Önceki sürüm yedeklenir."""
    text = validate(text)
    if not repo.is_dir():
        raise StrategyError("Projenin klasörü bulunamadı")
    path = repo / FILENAME
    old = path.read_bytes() if path.is_file() else None
    backup = None
    if old is not None:
        if old.decode("utf-8", "replace").lstrip("\ufeff") == text:
            return {"path": FILENAME, "changed": False, "sha256": sha(text), "backup": None}
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"{now_iso().replace(':', '').replace('-', '')}-{FILENAME}"
        backup.write_bytes(old)
    tmp = path.with_name(path.name + ".pcc-tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)
    if read_file(repo) != text:
        if old is not None:
            path.write_bytes(old)
        raise StrategyError("Strateji dosyası doğrulanamadı; eski hâline döndürüldü")
    return {"path": FILENAME, "changed": True, "sha256": sha(text), "backup": backup.name if backup else None}
