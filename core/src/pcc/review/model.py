# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Kuyruğu sabitleri ve Claude incelemesinin `[SONUÇ]` satırlarını ayrıştırma (Faz 64)."""

from __future__ import annotations

import re
from typing import Any

# Hücreler: açık/koyu tema × mobil/tablet/masaüstü. UI testinin "mobil (yatay)" bileşimi hücre değildir
# (ayrıntıda görünür).
THEMES: tuple[str, ...] = ("light", "dark")
DEVICES: tuple[str, ...] = ("mobile", "tablet", "desktop")
CELL_KEYS: tuple[str, ...] = tuple(f"{t}.{d}" for t in THEMES for d in DEVICES)
THEME_TR: dict[str, str] = {"light": "açık", "dark": "koyu"}
DEVICE_TR: dict[str, str] = {"mobile": "mobil", "tablet": "tablet", "desktop": "masaüstü"}
CELL_STATES: tuple[str, ...] = ("bekliyor", "tamam", "sorun")
CELL_STATE_TR: dict[str, str] = {"bekliyor": "bekliyor", "tamam": "tamam", "sorun": "sorun var"}

STATUSES: tuple[str, ...] = ("bekliyor", "inceleniyor", "tamam", "sorunlu", "atlandi")
OPEN_STATUSES: tuple[str, ...] = ("bekliyor", "inceleniyor", "sorunlu")
CLOSED_STATUSES: tuple[str, ...] = ("tamam", "atlandi")
STATUS_TR: dict[str, str] = {"bekliyor": "Bekliyor", "inceleniyor": "İnceleniyor", "tamam": "Tamam (sorun yok)",
                             "sorunlu": "Sorunlu", "atlandi": "Atlandı"}

SOURCES: tuple[str, ...] = ("change", "manual", "uitest")
SOURCE_TR: dict[str, str] = {"change": "Tarama değişikliği", "manual": "Elle eklendi", "uitest": "UI testi"}

# Otomatik besleme kipi (proje başına). removed/redirected hiçbir kipte eklenmez: tasarım kontrolü gerektirmez.
AUTO_MODES: tuple[str, ...] = ("kapali", "yeni", "tasarim", "onemli")
DEFAULT_AUTO_MODE = "tasarim"
AUTO_MODE_TR: dict[str, str] = {
    "kapali": "Kapalı (yalnız elle eklenen sayfalar)",
    "yeni": "Yalnız yeni ve yeniden yayına giren sayfalar",
    "tasarim": "Yeni sayfalar + başlık, H1, başlık yapısı, ana metin ya da görsel değişikliği",
    "onemli": "Yeni sayfalar + tüm önemli değişiklikler (meta, canonical, schema dahil)",
}
# 'tasarim' kipinde sayfanın görünüşünü değiştiren alanlar (crawl/diff.py alan adları).
DESIGN_FIELDS: frozenset[str] = frozenset({"title", "h1", "headings", "main_text", "images"})

NOTE_MAX = 4000
BULK_MAX = 500
LIST_MAX = 2000
INSPECT_MAX_ITEMS = 10  # tek Claude oturumunda en çok bu kadar sayfa (her biri 6 bileşim)


def cell_key(theme: str, device: str) -> str:
    return f"{theme}.{device}"


def cell_label(key: str) -> str:
    theme, _, device = key.partition(".")
    return f"{THEME_TR.get(theme, theme)}/{DEVICE_TR.get(device, device)}"


# --- Claude sonucu --------------------------------------------------------------------------------------------
_RESULT_LINE = re.compile(r"^\s*[-*]?\s*\[SON[UÜ][CÇ]\]\s*#(\d+)\s+([^:]+?)\s*:\s*(.*)$", re.IGNORECASE)
_THEME_WORDS = {"açık": "light", "acik": "light", "light": "light", "koyu": "dark", "dark": "dark"}
_DEVICE_WORDS = {"mobil": "mobile", "mobile": "mobile", "tablet": "tablet", "masaüstü": "desktop",
                 "masaustu": "desktop", "desktop": "desktop"}
_SPLIT = re.compile(r"\s+[—–-]\s+|\s*[—–]\s*")


def _fold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower().strip()


def _state_of(word: str) -> str | None:
    """'tamam' / 'sorun' / None (yapılamadı ya da tanınmayan). 'sorun yok' tamamdır."""
    w = _fold(word)
    if _OK_WORD.match(w):
        return "tamam"
    if _BAD_WORD.match(w):
        return "sorun"
    return None


_OK_WORD = re.compile(r"^(sorun yok|sorunsuz|tamam|ok|geçti)\b")
_BAD_WORD = re.compile(r"^(sorun|sorunlu|sorun var|hata|hatalı|kusurlu|bozuk)\b")


def parse_results(text: str | None, item_ids: list[int]) -> dict[int, dict[str, Any]]:
    """`[SONUÇ] #<id> <tema>/<cihaz>: <tamam|sorun|yapılamadı> — <gerekçe>` ve `[SONUÇ] #<id> genel: <özet>`
    satırlarını kayıt kayıt ayırır. Dönüş: {id: {"cells": {anahtar: (durum|None, not)}, "general": [metin]}}.
    Listede olmayan kimlik ve tanınmayan satır yok sayılır (kural 6: Claude 'tamam' yazmadıysa hücre tamam olmaz)."""
    wanted = set(item_ids)
    out: dict[int, dict[str, Any]] = {}
    for line in (text or "").splitlines():
        m = _RESULT_LINE.match(line)
        if not m:
            continue
        item_id = int(m.group(1))
        if item_id not in wanted:
            continue
        target = _fold(m.group(2))
        rest = m.group(3).strip()
        entry = out.setdefault(item_id, {"cells": {}, "general": []})
        if target.startswith("genel"):
            if rest:
                entry["general"].append(rest)
            continue
        theme_word, _, device_word = target.partition("/")
        theme = _THEME_WORDS.get(theme_word.strip())
        device = _DEVICE_WORDS.get(device_word.strip())
        if theme is None or device is None:
            entry["general"].append(f"{m.group(2).strip()}: {rest}")
            continue
        parts = _SPLIT.split(rest, maxsplit=1)
        verdict = parts[0]
        note = parts[1].strip() if len(parts) > 1 else ""
        entry["cells"][cell_key(theme, device)] = (_state_of(verdict), note or verdict)
    return out
