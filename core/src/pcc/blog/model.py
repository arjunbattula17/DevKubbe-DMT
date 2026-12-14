# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Blog kaynak modeli ve ağ kullanmayan kaynak analizi (taslaklar dahil)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pcc.rules.text import strip_bom, word_count
from pcc.timeutil import tr_now

DRAFT = "draft"
PUBLISHED = "published"

_IMG_EXT = r"\.(?:webp|jpe?g|png|gif|avif|svg)"
_MD_IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*([^)\s]+)")
_HTML_IMG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_HTML_ALT = re.compile(r"\balt\s*=\s*([\"'])(.*?)\1", re.IGNORECASE | re.DOTALL)
_HTML_SRC = re.compile(r"\bsrc\s*=\s*([\"'])(.*?)\1", re.IGNORECASE | re.DOTALL)
_MD_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(\s*([^)\s]+)")
_HTML_A = re.compile(r"<a\b[^>]*\bhref\s*=\s*([\"'])(.*?)\1", re.IGNORECASE | re.DOTALL)
_MD_HEADING = re.compile(r"^(#{1,6})\s+\S", re.MULTILINE)
_FAQ = re.compile(r"(sıkça sorulan|s\.s\.s|\bsss\b|faq)", re.IGNORECASE)
_CODE_FENCE = re.compile(r"```.*?```", re.DOTALL)
_MD_SYNTAX = re.compile(r"!\[[^\]]*\]\([^)]*\)|\]\([^)]*\)|<[^>]+>|[#*_>`|\[\]-]")


class BlogSourceError(Exception):
    """Kullanıcıya Türkçe gösterilecek kaynak okuma/yazma hatası."""


@dataclass
class SourcePost:
    slug: str
    title: str
    status: str
    source_file: str
    published_at: str | None = None
    updated_at: str | None = None
    url_path: str | None = None
    cover_image: str | None = None
    body: str = ""
    body_kind: str = "markdown"   # markdown | prose (TS dize sabitlerinden toplanan metin)
    images: list[dict[str, Any]] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    headings: int | None = None
    faq: bool | None = None
    description: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class FileEdit:
    path: Path
    before: bytes
    after: bytes


def today_iso() -> str:
    """Yayın tarihi Türkiye takvim günüdür (sunucu kipinde makine saati UTC olabilir)."""
    return tr_now().date().isoformat()


def same_format_date(old: str | None, today: str) -> str:
    """Eski değerin biçimi korunur: ISO zaman damgası ise gece yarısı UTC, değilse YYYY-MM-DD."""
    if old and "T" in old:
        return f"{today}T00:00:00.000Z"
    return today


def markdown_parts(md: str) -> dict[str, Any]:
    """Markdown/HTML gövdesinden görseller, bağlantılar, başlık sayısı ve SSS varlığı."""
    md = strip_bom(md)
    images: list[dict[str, Any]] = [{"src": m.group(2), "alt": m.group(1).strip()} for m in _MD_IMAGE.finditer(md)]
    for tag in _HTML_IMG.findall(md):
        src = _HTML_SRC.search(tag)
        alt = _HTML_ALT.search(tag)
        images.append({"src": src.group(2) if src else "", "alt": alt.group(2).strip() if alt else ""})
    links = [m.group(1) for m in _MD_LINK.finditer(md)] + [m.group(2) for m in _HTML_A.finditer(md)]
    return {"images": images, "links": links, "headings": len(_MD_HEADING.findall(md)),
            "faq": bool(_FAQ.search(md))}


def markdown_text(md: str) -> str:
    return _MD_SYNTAX.sub(" ", _CODE_FENCE.sub(" ", strip_bom(md)))


def is_image_path(value: str) -> bool:
    return bool(re.search(_IMG_EXT + r"(?:\?.*)?$", value, re.IGNORECASE))


def link_target(href: str, hosts: frozenset[str]) -> tuple[str, str | None]:
    """('internal'|'external'|'other', iç yol). 'blog:slug' (ornekbagis) iç bağlantı sayılır."""
    href = href.strip().strip("<>")
    if href.startswith("blog:"):
        return "internal", f"/blog/{href[5:].strip('/')}"
    if href.startswith(("#", "mailto:", "tel:", "javascript:")) or not href:
        return "other", None
    if href.startswith("//"):
        href = "https:" + href
    m = re.match(r"https?://([^/?#]+)(.*)$", href, re.IGNORECASE)
    if m:
        host = m.group(1).lower()
        if host in hosts or host.removeprefix("www.") in {h.removeprefix("www.") for h in hosts}:
            return "internal", _clean_path(m.group(2) or "/")
        return "external", None
    if href.startswith("/"):
        return "internal", _clean_path(href)
    return "other", None


def _clean_path(path: str) -> str:
    path = re.split(r"[?#]", path, maxsplit=1)[0] or "/"
    return path.rstrip("/") or "/"


def analyze(post: SourcePost, *, hosts: frozenset[str], known_paths: dict[str, str],
            public_dir: Path | None, live_paths: dict[str, int | None] | None = None) -> dict[str, Any]:
    """Kaynak analizi (ağ yok). known_paths: kaynaktaki yazıların yolu → durumu (draft/published);
    live_paths: taranmış sayfa yolu → son HTTP durumu (yalnız 'ok' ya da hata durumundaki sayfalar).

    Kırık iç bağlantı (yalnız /blog/<slug> hedefleri): hedef taslaksa, ya da kaynakta yok ve canlıda
    hata veriyorsa kesin; kaynakta yok ve canlıda hiç görülmediyse 'doğrulanmadı' (kesin sayılmaz).
    Blog dışı iç yollar kaynaktan doğrulanamaz; canlı analiz onları ayrıca değerlendirir."""
    live_paths = live_paths or {}
    text = markdown_text(post.body) if post.body_kind == "markdown" else post.body
    images = list(post.images)
    # Kapak (hero) görseli sayfada da gösterilir; canlı sayım onu da sayar. Gövdede yoksa ekle.
    if post.cover_image and not any(i.get("cover") or i.get("src") == post.cover_image for i in images):
        images.insert(0, {"src": post.cover_image, "alt": post.title, "cover": True})
    internal: list[str] = []
    external = 0
    broken: list[dict[str, Any]] = []
    for href in post.links:
        kind, path = link_target(href, hosts)
        if kind == "external":
            external += 1
        elif kind == "internal" and path:
            internal.append(path)
            if path.startswith("/blog/") and path.count("/") == 2 and not is_image_path(path):
                state = known_paths.get(path)
                if state == DRAFT and post.status == PUBLISHED:
                    broken.append({"target": path, "reason": "Hedef yazı taslak (sitede görünmez)",
                                   "certain": True})
                elif state is None and path in live_paths:
                    code = live_paths[path]
                    if code is not None and code >= 400:
                        broken.append({"target": path, "reason": f"Kaynakta yok, canlıda {code}",
                                       "certain": True})
                elif state is None:
                    broken.append({"target": path, "reason": "Kaynakta yok, canlıda henüz doğrulanmadı",
                                   "certain": False})
    missing_files: list[str] = []
    if public_dir is not None:
        for img in images:
            src = str(img.get("src") or "")
            if (src.startswith("/") and not src.startswith("//")
                    and not (public_dir / src.lstrip("/").split("?")[0]).is_file()):
                missing_files.append(src)
    return {
        "word_count": word_count(text) if text.strip() else None,
        "image_count": len(images),
        "images_missing_alt": sum(1 for i in images if not str(i.get("alt") or "").strip()),
        "images_missing_file": missing_files,
        "internal_links": len(internal),
        "internal_unique": len(set(internal)),
        "external_links": external,
        "broken_links": broken,
        "headings": post.headings,
        "has_faq": post.faq,
        "title_len": len(post.title or ""),
        "description_len": len(post.description) if post.description is not None else None,
        "has_cover": bool(post.cover_image),
    }
