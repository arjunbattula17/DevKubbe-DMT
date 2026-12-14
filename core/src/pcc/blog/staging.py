# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Hazırlık taslakları: sitenin blog sisteminin DIŞINDA bekleyen yazılar ve mükerrerlik denetimi.

Bazı sitelerde yeni yazılar önce ayrı bir klasörde hazırlanır, yayın günü sitenin içerik yerine taşınır
(Umre Dünyası `seoicerik/taslak/`, Voyago `plans/taslaklar/` — Voyago'nun yazıları veritabanında). Bunlar
sitede görünmez ve Blog Merkezi'nin taslak sayısına girmez; burada ayrı listelenir. Yalnız okunur, yayına alma
yoktur (yayın günü siteye özgü entegrasyon gerekir).

Mükerrerlik: her taslak, sitenin yayındaki yazıları ve taranmış sayfalarıyla karşılaştırılır.
- `same_slug`: aynı adres (yıl eki yok sayılarak) sitede zaten var — kesin.
- `similar`: başlık + adres kelimelerinin benzerliği eşiğin üstünde — elle bakılmalı (kesin değil).
Karşılaştırılacak sayfa yoksa (site hiç taranmadı) sonuç `None` döner, "yeni" denmez.
"""

from __future__ import annotations

import contextlib
import math
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pcc.blog.model import BlogSourceError, markdown_text
from pcc.blog.sources import read_text, split_front
from pcc.rules.text import word_count

# Bilinen hazırlık klasörleri (repo köküne göre). Sitenin içerik klasörü buraya yazılmaz.
STAGING_DIRS = ("seoicerik/taslak", "plans/taslaklar")
MAX_FILES = 2000
SIMILAR = 0.5           # bu benzerlik ve üstü "benzer yazı var"
RELATED = 0.3           # bu ve üstü "ilgili sayfa" olarak listelenir (uyarı değil)
MAX_MATCHES = 3

_LANG = re.compile(r"^(ar|en|tr)-(.+)$")
_H1 = re.compile(r"^#[ \t]+(.+?)[ \t]*$", re.MULTILINE)
_YEAR = re.compile(r"(?:^|-)(?:19|20)\d\d(?=-|$)")
_TR_FOLD = str.maketrans({"ı": "i", "İ": "i", "I": "i", "ç": "c", "ğ": "g", "ö": "o", "ş": "s", "ü": "u",
                          "â": "a", "î": "i", "û": "u"})
_TOKEN = re.compile("[a-z0-9\u0620-\u064a\u066e-\u06d3]+")
# Konuyu ayırt etmeyen kelimeler (Türkçe/İngilizce/Arapça; marka ve yıl).
_STOP = {
    "ve", "ile", "icin", "bir", "bu", "da", "de", "mi", "mu", "midir", "ne", "nedir", "nasil", "neler", "hangi",
    "kac", "en", "iyi", "rehber", "rehberi", "rehberimiz", "kilavuz", "kilavuzu", "hakkinda", "tum", "her", "sey",
    "bilinmesi", "gerekenler", "yapilir", "olur", "edilir", "gibi", "kisa", "cevap", "detayli", "kapsamli",
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "with", "how", "what", "is", "are", "your", "you",
    "guide", "complete", "practical", "best", "top", "tips", "from", "at", "by", "vs", "do", "does", "can",
    "umre", "dunyasi", "voyago", "turkey", "turkiye",
    "في", "من", "إلى", "الى", "على", "عن", "دليل", "و", "مع", "ما", "هي", "هو", "كيف",
}


def fold(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(_TR_FOLD).lower()
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def tokens(*texts: str | None) -> frozenset[str]:
    """Konu kelimeleri: küçük harf, Türkçe harfler sadeleşmiş, yıl/durak kelimeleri atılmış, ilk 5 harfle
    (Türkçe ekler: "umreye"/"umrede" aynı kökte buluşsun)."""
    out: set[str] = set()
    for t in texts:
        for w in _TOKEN.findall(fold(t or "").replace("-", " ")):
            if w in _STOP or w.isdigit() or len(w) < 2:
                continue
            out.add(w[:5])
    return frozenset(out)


def base_slug(slug: str) -> str:
    return _YEAR.sub("", slug.strip("/").rsplit("/", 1)[-1].lower()).strip("-")


@dataclass
class StagingDraft:
    slug: str
    titles: dict[str, str]
    files: list[str]
    langs: list[str]
    word_count: int | None = None
    keyword: str | None = None
    modified_at: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def title(self) -> str:
        return self.titles.get("tr") or self.titles.get("en") or next(iter(self.titles.values()), self.slug)


def find_dirs(repo: Path | None) -> list[str]:
    if repo is None:
        return []
    return [d for d in STAGING_DIRS if (repo / d).is_dir() and any((repo / d).glob("*.md"))]


def fingerprint(repo: Path, dirs: list[str]) -> tuple[Any, ...]:
    out: list[Any] = []
    for d in dirs:
        try:
            with os.scandir(repo / d) as it:
                out.extend((d, e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in it if e.name.endswith(".md"))
        except OSError:
            out.append((d, None))
    return tuple(sorted(out, key=str))


def _titles(front: dict[str, Any]) -> dict[str, str]:
    """`title` sitenin ana (Türkçe) başlığıdır; dil başlıkları ayrı alanlarda (Voyago: titleEn/titleAr)."""
    titles: dict[str, str] = {}
    for key, code in (("titleTr", "tr"), ("title", "tr"), ("titleEn", "en"), ("titleAr", "ar")):
        val = front.get(key)
        if isinstance(val, str) and val.strip() and code not in titles:
            titles[code] = val.strip()
    return titles


def scan(repo: Path, dirs: list[str]) -> list[StagingDraft]:
    """Dil önekli dosyalar (ar-x.md, en-x.md) tek taslakta birleşir. Okunamayan dosya not olarak kalır."""
    by: dict[str, StagingDraft] = {}
    count = 0
    for d in dirs:
        for path in sorted((repo / d).glob("*.md")):
            count += 1
            if count > MAX_FILES:
                break
            m = _LANG.match(path.stem)
            lang, name = (m.group(1), m.group(2)) if m else (None, path.stem)
            rel = f"{d}/{path.name}"
            try:
                text = read_text(path)
                front, body, _ = split_front(text)
            except (OSError, UnicodeDecodeError, BlogSourceError):
                front, body = {}, ""
            slug = str(front.get("slug") or name).strip().strip("/") or name
            draft = by.setdefault(slug, StagingDraft(slug=slug, titles={}, files=[], langs=[]))
            if not front and not body:
                draft.notes.append(f"{rel} okunamadı")
            draft.files.append(rel)
            if lang and lang not in draft.langs:
                draft.langs.append(lang)
            titles = _titles(front)
            if not titles and (h1 := _H1.search(body)):
                titles[lang or "tr"] = h1.group(1).strip()
            for code, title in titles.items():
                draft.titles.setdefault(code, title)
            words = word_count(markdown_text(body)) if body else None
            if words is not None and (lang in (None, "tr", "en") or draft.word_count is None):
                draft.word_count = max(draft.word_count or 0, words)
            kw = front.get("primary_keyword") or front.get("targetKeyword")
            if isinstance(kw, str) and kw.strip():
                draft.keyword = draft.keyword or kw.strip()
            with contextlib.suppress(OSError):
                draft.modified_at = max(draft.modified_at, path.stat().st_mtime)
    return sorted(by.values(), key=lambda x: x.slug)


def _weight(tokens_: frozenset[str], idf: dict[str, float], default: float) -> float:
    return sum(idf.get(t, default) for t in tokens_)


def compare(drafts: list[StagingDraft], existing: list[dict[str, Any]]) -> dict[str, dict[str, Any] | None]:
    """existing: {"path", "title", "url", "kind"} — sitenin yayındaki yazıları ve taranmış sayfaları.
    Her taslak için {"kind": same_slug|similar|new, "matches": [...]} ya da karşılaştırılacak veri yoksa None.

    Benzerlik kelime ağırlıklıdır (IDF): sitede yüzlerce sayfada geçen kelime ("umre", "weather", "istanbul")
    az, ayırt edici kelime (ay adı, yer adı, konu) çok sayılır. Taslağın her dildeki başlığı ayrı karşılaştırılır
    (sayfa tek dildedir); en yüksek skor alınır."""
    if not existing:
        return {d.slug: None for d in drafts}
    pages = []
    seen: set[str] = set()
    for e in existing:
        path = (e.get("path") or "").rstrip("/")
        if not path or path in seen:
            continue
        seen.add(path)
        pages.append({**e, "path": path, "base": base_slug(path),
                      "tokens": tokens(path.rsplit("/", 1)[-1], e.get("title"))})
    df: dict[str, int] = {}
    for p in pages:
        for t in p["tokens"]:
            df[t] = df.get(t, 0) + 1
    n = len(pages)
    idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}
    default = math.log(n + 1) + 1
    out: dict[str, dict[str, Any] | None] = {}
    for d in drafts:
        base = base_slug(d.slug)
        slug_t = tokens(d.slug)
        slug_w = _weight(slug_t, idf, default)
        cands = [slug_t | tokens(t) for t in d.titles.values()] or [slug_t]
        if d.keyword:
            cands.append(slug_t | tokens(d.keyword))
        cands = [(c, _weight(c, idf, default)) for c in cands if c]
        scored: list[tuple[float, dict[str, Any]]] = []
        for p in pages:
            if base and p["base"] == base:
                scored.append((1.0, {**p, "same_slug": True}))
                continue
            pw = _weight(p["tokens"], idf, default)
            best = 0.0
            for c, cw in cands:
                inter = c & p["tokens"]
                # Tek ortak kelime kanıt sayılmaz (başlıksız eski sayfa yalnız adresinden tanınır; "günlüğü" ile
                # "5-günlük" aynı köke düşer).
                if len(inter) < 2 or not pw:
                    continue
                # Ağırlıklı Dice: iki taraftaki ayırt edici kelimelerin ortak payı. Taslağın ayırt edici
                # kelimesi (ay, yer adı) sayfada yoksa skor düşer ("Nisan'da hava" ≠ "Kasım'da hava").
                best = max(best, 2 * _weight(inter, idf, default) / (cw + pw))
            # Adres konunun en sade tanımıdır: taslak adresindeki kelimelerin sayfada olmayan payı kadar düşülür.
            # Aynı başlık kalıbını kullanan seri yazılar ("... Weather in April/November: Temps, Rain") ayrışır.
            if best and slug_w:
                best *= 1 - _weight(slug_t - p["tokens"], idf, default) / slug_w
            if best >= RELATED:
                scored.append((round(best, 2), {**p, "same_slug": False}))
        scored.sort(key=lambda x: (-x[0], x[1]["path"]))
        # Aynı yazının dil kopyaları (/blog/x, /en/blog/x) tek eşleşme sayılır.
        matches, bases = [], set()
        for score, p in scored:
            if p["base"] in bases:
                continue
            bases.add(p["base"])
            matches.append({"url": p.get("url"), "path": p["path"], "title": p.get("title"), "score": score,
                            "same_slug": p["same_slug"], "kind": p.get("kind")})
            if len(matches) >= MAX_MATCHES:
                break
        if matches and matches[0]["same_slug"]:
            kind = "same_slug"
        elif matches and matches[0]["score"] >= SIMILAR:
            kind = "similar"
        else:
            kind = "new"
        out[d.slug] = {"kind": kind, "matches": matches}
    return out
