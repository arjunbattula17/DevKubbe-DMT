# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Metin yardımcıları: Türkçe/Arapça'ya uygun temizleme, görünür uzunluk, kelime sayımı, katlama ve tarih okuma.

- Uzunluk "kullanıcının gördüğü karakter" (grafem) olarak sayılır: Arapça harekeler, birleşik emoji ve
  görünmez yön işaretleri ayrı karakter sayılmaz.
- Kelimeler harf/rakam/işaret dizileridir; "Umre'ye" tek kelimedir, harekeli Arapça kelime bölünmez.
- Büyük/küçük harf katlaması Türkçe kurala uyar (I → ı, İ → i).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime

import regex

# Görünmez biçim karakterleri (Cf): yumuşak tire, Arapça harf işareti, sıfır genişlikli boşluk/birleştiriciler,
# soldan-sağa/sağdan-sola işaretleri ve gömmeler, kelime birleştirici, yalıtımlar, BOM.
_INVISIBLE = re.compile("[\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff]")
_WS = re.compile(r"\s+")
_GRAPHEME = regex.compile(r"\X")
_WORD = regex.compile(r"[\p{L}\p{N}\p{M}]+(?:['’][\p{L}\p{M}]+)*")
_PUNCT = regex.compile(r"[\p{P}\p{S}]+")


def strip_bom(text: str) -> str:
    """Belge başındaki BOM'u (bir ya da daha fazla) atar. Atılmazsa HTML ayrıştırıcı <title>'ı gövdeye taşır."""
    return text.lstrip("\ufeff")


def clean(text: str | None) -> str:
    """NFC, görünmez karakterler atılır, her tür boşluk (nbsp dahil) tek boşluğa iner, kenarlar kırpılır."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = _INVISIBLE.sub("", text)
    return _WS.sub(" ", text).strip()


def visible_len(text: str) -> int:
    """Görünür karakter (grafem) sayısı; metin önce clean() edilmiş olmalı."""
    return len(_GRAPHEME.findall(text))


def words(text: str) -> list[str]:
    return _WORD.findall(text)


def word_count(text: str) -> int:
    return len(_WORD.findall(text))


def tr_lower(text: str) -> str:
    """Türkçe küçük harf: 'IĞDIR' → 'ığdır', 'İSTANBUL' → 'istanbul'."""
    return text.replace("I", "ı").replace("İ", "i").lower()


def fold(text: str) -> str:
    """Karşılaştırma anahtarı: temiz, Türkçe küçük harf, noktalama/simgesiz, tek boşluklu."""
    return _WS.sub(" ", _PUNCT.sub(" ", tr_lower(clean(text)))).strip()


def lower_variants(text: str) -> tuple[str, ...]:
    """Desen eşleştirmesi için iki küçük harf biçimi: Türkçe kurallı ve genel (Türkçe klavyesiz yazılmış metin)."""
    a, b = tr_lower(text), text.lower()
    return (a,) if a == b else (a, b)


def snippet(text: str, limit: int = 160) -> str:
    text = clean(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# --- tarih okuma ----------------------------------------------------------------------------------
_TR_MONTHS = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8,
              "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}
_TR_DATE = re.compile(r"\b(\d{1,2})\s+(" + "|".join(_TR_MONTHS) + r")\s+(\d{4})\b")


def parse_datetime(value: str | None) -> tuple[datetime, bool] | None:
    """ISO 8601 tarih/zaman → (UTC datetime, saat dilimi belirtilmiş mi). Okunamazsa None.

    Yalnızca tarih ('2026-03-12') gün başı UTC kabul edilir; saat dilimi yoksa UTC varsayılır ama
    'belirtilmemiş' olarak işaretlenir (Google saat dilimi önerir).
    """
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    try:
        dt = datetime.fromisoformat(v.replace(" ", "T", 1) if re.match(r"^\d{4}-\d\d-\d\d \d", v) else v)
    except ValueError:
        return None
    has_tz = dt.tzinfo is not None
    if not has_tz:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC), has_tz


def parse_tr_date(text: str) -> datetime | None:
    """Görünür Türkçe tarih: '12 Mart 2026' → 2026-03-12 00:00 UTC."""
    m = _TR_DATE.search(tr_lower(text))
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), _TR_MONTHS[m.group(2)], int(m.group(1)), tzinfo=UTC)
    except ValueError:
        return None
