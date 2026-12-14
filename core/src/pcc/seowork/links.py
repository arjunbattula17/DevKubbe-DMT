# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yayın yerleri (Faz 56b): bağlantı adresinin denetimi ve backlink botunun `takip.csv` dosyasının okunması.

Saf fonksiyonlar; veritabanına yazmaz. Bot dosyasında yalnız "Published URL" alanı dolu (yayına çıkmış) satırlar
yayın yeridir; planlanan/atlanan platformlar alınmaz.
"""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from pcc.seowork import model


class LinkInputError(ValueError):
    pass


def clean_url(value: Any, field: str = "Adres") -> str:
    text = str(value or "").strip()
    if not text:
        raise LinkInputError(f"{field} boş olamaz")
    if len(text) > model.URL_MAX:
        raise LinkInputError(f"{field} en çok {model.URL_MAX} karakter olabilir")
    parts = urlsplit(text)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or any(c.isspace() for c in text):
        raise LinkInputError(f"{field} http:// ya da https:// ile başlayan bir adres olmalı: {text[:80]}")
    return text


def host_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _blank(value: str | None) -> str | None:
    text = (value or "").strip()
    return None if text in ("", "-") else text


def _day(value: str | None) -> str | None:
    text = _blank(value)
    if not text or len(text) != 10:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _rel(value: str | None) -> str:
    text = (value or "").lower()
    if "takipli" in text or "dofollow" in text:
        return "takipli"  # sayfada en az bir takipli bağlantı var
    if "nofollow" in text:
        return "takipsiz"
    return "bilinmiyor"


_BOT_KIND = {"yazi": "yazi", "profil": "profil", "link": "baglanti_sayfasi", "belge": "belge"}
_BOT_STATUS = {"VERIFIED": "dogrulandi", "PUBLISHED": "yayinda"}
_REQUIRED = ("Platform", "Published URL", "Operation Status")


def _cut(value: str | None, limit: int) -> str | None:
    text = _blank(value)
    return text[:limit] if text else None


def parse_bot_csv(text: str) -> dict[str, Any]:
    """Backlink botunun takip.csv'si → {"links": [...], "skipped": n, "problems": [...]}.

    Durum: VERIFIED → doğrulandı, PUBLISHED → yayında; adresi olup başka durumda olan (noindex, hedef bağlantı yok,
    giriş bekliyor) → sorunlu. Aynı adres iki kez geçerse ilki alınır."""
    if len(text) > model.IMPORT_MAX:
        raise LinkInputError("Dosya çok büyük (en çok 1 MB)")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    fields = reader.fieldnames or []
    missing = [f for f in _REQUIRED if f not in fields]
    if missing:
        raise LinkInputError("Backlink botunun takip.csv dosyası tanınmadı (eksik sütun: " + ", ".join(missing) + ")")
    links: list[dict[str, Any]] = []
    seen: set[str] = set()
    skipped = 0
    problems: list[str] = []
    for i, row in enumerate(reader, start=2):
        if i - 1 > model.IMPORT_ROWS_MAX:
            raise LinkInputError(f"Dosyada en çok {model.IMPORT_ROWS_MAX} satır olabilir")
        raw = _blank(row.get("Published URL"))
        if not raw:
            skipped += 1
            continue
        try:
            url = clean_url(raw)
        except LinkInputError as exc:
            problems.append(f"{i}. satır: {exc}")
            continue
        if url in seen:
            continue
        seen.add(url)
        issues = _blank(row.get("Issues"))
        links.append({
            "url": url,
            "platform": _cut(row.get("Platform"), model.LINK_TEXT_MAX),
            "kind": _BOT_KIND.get((row.get("Publication Type") or "").strip(), "diger"),
            "title": _cut(row.get("Publication Title"), model.LINK_TEXT_MAX),
            "target_url": _cut(row.get("Target Website URL"), model.URL_MAX),
            "anchor": _cut(row.get("Anchor Text"), model.LINK_TEXT_MAX),
            "rel": _rel(row.get("Link Rel")),
            "status": _BOT_STATUS.get((row.get("Operation Status") or "").strip().upper(), "sorunlu"),
            "published_on": _day(row.get("Publication Date")),
            "verified_on": _day(row.get("Last Verification Date")),
            "note": issues[:model.NOTE_MAX] if issues else None,
        })
    return {"links": links, "skipped": skipped, "problems": problems[:50]}
