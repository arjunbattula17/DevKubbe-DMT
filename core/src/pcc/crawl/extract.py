# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sayfa anlık görüntüsü: Google'ın gördüğü anlamlı alanlar ve alan bazlı özetler (Faz 3 sayfa modeliyle).

Ham HTML'in özeti kullanılmaz: Next.js derleme kimlikleri, nonce'lar ve betikler her dağıtımda değişir ve sahte
"değişti" üretir. Bunun yerine görünen ve SEO açısından anlamlı alanlar karşılaştırılır.
Ana metin blok blok alınır; bağlantı yoğun bloklar (menü, "ilgili yazılar" listeleri) dışarıda kalır, böylece
rastgele dönen kutular ana metin değişikliği sayılmaz.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from selectolax.lexbor import SelectolaxError

from pcc.rules import text as tx
from pcc.rules.model import Context
from pcc.rules.page import DetectorError, Page, TypedNode, split_selector_group
from pcc.rules.urls import normalize

# 3 (Faz 54): kapak görseli (sayfa tipinin cover_image seçicisi) işaretlenir. Özetler (hashes) ve alanlar (fields)
# değişmedi: sürüm yükseltmesi sahte "değişti" kaydı ya da yeni anlık görüntü üretmez.
EXTRACTOR_VERSION = "3"
BLOCK_TAGS = ("p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "td", "th", "dd", "dt",
              "figcaption", "summary")
_BLOCK_SELECTOR = ", ".join(BLOCK_TAGS)
LINK_DENSITY_MAX = 0.5
MAX_HEADINGS = 150
_SCHEMA_KEYS = ("name", "headline", "datePublished", "dateModified", "price", "priceCurrency", "ratingValue",
                "reviewCount", "telephone", "addressLocality")


@dataclass(slots=True)
class LinkOut:
    url: str
    internal: bool
    in_content: bool
    nofollow: bool
    anchor: str


@dataclass(slots=True)
class ImageOut:
    url: str
    alt: str | None
    role: str                     # content | og
    optimized: bool = False       # sayfada /_next/image?url=… üzerinden (küçültülerek) sunuluyor


@dataclass(slots=True)
class CoverOut:
    """Kapak görseli ölçümü. `selector`: ölçümde kullanılan cover_image seçici grubu; `url` None → seçici sayfada
    görsel bulamadı (kapak yok). Ölçülemeyen sayfada (seçici tanımsız/geçersiz) Snapshot.cover None'dır."""

    selector: str
    url: str | None
    matched: str | None = None    # gruptaki eşleşen seçici parçası


@dataclass(slots=True)
class Snapshot:
    fields: dict[str, Any]
    hashes: dict[str, str]
    main_text: str
    links: list[LinkOut] = field(default_factory=list)
    images: list[ImageOut] = field(default_factory=list)
    cover: CoverOut | None = None


def digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _norm(text: str | None) -> str | None:
    if text is None:
        return None
    return unicodedata.normalize("NFC", tx.clean(text))


def is_optimized_src(src: str) -> bool:
    """Görsel bir optimizasyon uç noktasından mı geliyor (Next.js /_next/image?url=…)?"""
    first = (src or "").strip().split(",")[0].split(" ")[0]
    parts = urlsplit(first)
    return parts.path.endswith("/_next/image") and "url" in parse_qs(parts.query)


def image_url(page: Page, src: str) -> str | None:
    """Görsel adresi: data: atılır; Next.js görsel uç noktası (/_next/image?url=…) kaynak adrese çevrilir."""
    src = (src or "").strip()
    if not src or src.startswith("data:"):
        return None
    absolute = page.resolve(src.split(",")[0].split(" ")[0])
    if not absolute:
        return None
    parts = urlsplit(absolute)
    if parts.path.endswith("/_next/image") and parts.query:
        inner = parse_qs(parts.query).get("url", [None])[0]
        if inner:
            absolute = urljoin(absolute, inner)
    return normalize(absolute)


def _img_src(node: Any) -> str:
    a = node.attributes
    for key in ("src", "data-src", "srcset", "data-srcset"):
        value = (a.get(key) or "").strip()
        if value and not value.startswith("data:"):
            return value
    return ""


def cover_image(page: Page, ctx: Context) -> CoverOut | None:
    """Sayfa tipinin cover_image seçicisine uyan ilk görsel (görünür ağaçta). Seçici bir <img>'yi ya da görsel
    içeren bir kapsayıcıyı (figure, picture, .hero…) gösterebilir; gruptaki alternatifler sırayla denenir.
    Seçici tanımsız ya da geçersizse None döner: ölçülmedi sayılır, "kapak yok" değildir (kural 6)."""
    group = ctx.slots.get("cover_image")
    if not group:
        return None
    for alt in split_selector_group(group):
        try:
            nodes = page.vdoc.css(alt)
        except SelectolaxError:
            return None
        for node in nodes:
            for img in ([node] if node.tag == "img" else node.css("img")):
                u = image_url(page, _img_src(img))
                if u:
                    return CoverOut(group, u, alt)
    return CoverOut(group, None, None)


def _ancestor_is_block(node: Any, stop: Any) -> bool:
    parent = node.parent
    while parent is not None and parent is not stop:
        if parent.tag in BLOCK_TAGS:
            return True
        parent = parent.parent
    return False


def main_text(page: Page, scope: Any) -> str:
    """Ana metin: blok öğelerin metni (iç içe bloklar bir kez), bağlantı yoğunluğu yüksek bloklar hariç.
    Blok etiketi az kullanan (div tabanlı) sayfalarda tüm görünür kapsam metni kullanılır."""
    if scope is None:
        return ""
    blocks: list[str] = []
    for el in scope.css(_BLOCK_SELECTOR):
        if _ancestor_is_block(el, scope):
            continue
        text = tx.clean(el.text(separator=" ", strip=True))
        if not text:
            continue
        linked = sum(len(tx.clean(a.text(separator=" ", strip=True))) for a in el.css("a"))
        if linked / max(1, len(text)) > LINK_DENSITY_MAX:
            continue
        blocks.append(text)
    joined = "\n".join(blocks)
    full = page.visible_text(scope)
    if len(joined) < 0.3 * len(full):
        joined = full
    return unicodedata.normalize("NFC", joined)


def _schema_summary(nodes: list[TypedNode]) -> list[dict[str, Any]]:
    out = []
    for n in nodes:
        item: dict[str, Any] = {"types": sorted(n.types)}
        for key in _SCHEMA_KEYS:
            v = n.data.get(key)
            if isinstance(v, str | int | float):
                item[key] = str(v)[:200]
        author = n.data.get("author")
        if isinstance(author, dict) and isinstance(author.get("name"), str):
            item["author"] = author["name"][:120]
        elif isinstance(author, list):
            item["author"] = ", ".join(a.get("name", "") for a in author if isinstance(a, dict))[:200]
        same_as = n.data.get("sameAs")
        if isinstance(same_as, str):
            item["sameAs"] = [same_as]
        elif isinstance(same_as, list):
            item["sameAs"] = [s for s in same_as if isinstance(s, str)][:10]
        main = n.data.get("mainEntity")
        if "FAQPage" in n.types and isinstance(main, list):
            item["questions"] = len(main)
        items = n.data.get("itemListElement")
        if "BreadcrumbList" in n.types and isinstance(items, list):
            item["breadcrumb"] = [str(i.get("name", ""))[:80] for i in items if isinstance(i, dict)]
        out.append(item)
    return sorted(out, key=lambda d: json.dumps(d, sort_keys=True, ensure_ascii=False))


def extract(html: str, url: str, *, headers: dict[str, str] | None = None, project_hosts: frozenset[str] = frozenset(),
            slots: dict[str, str] | None = None, slot_overrides: frozenset[str] = frozenset()) -> Snapshot:
    headers = headers or {}
    page = Page(html, url)
    ctx = Context(page_url=url, project_hosts=project_hosts, slots=slots or {}, slot_overrides=slot_overrides)
    body = page.vdoc.body
    scope_note = "tüm sayfa gövdesi"
    try:
        scope, info = page.scope("main_content", ctx) if ctx.slots.get("main_content") else (None, None)
        if scope is None:
            scope = page.content_doc.body
            scope_note = "üst bilgi/menü/alt bilgi/yan sütun dışındaki gövde"
        elif info is not None:
            scope_note = info.describe()
    except DetectorError as exc:
        scope = page.content_doc.body
        scope_note = f"{exc} — üst bilgi/menü/alt bilgi dışındaki gövde kullanıldı"

    text = main_text(page, scope)
    h1 = [h.text for h in page.headings(body) if h.level == 1]
    headings = [[h.level, h.text[:200]] for h in page.headings(scope)][:MAX_HEADINGS]
    # normalize(): kök adreste ("https://x.com") sondaki "/" eksik gelebilir (Next.js gibi
    # çerçeveler trailingSlash=false ile bunu href'ten kırpar); own_url (pages.url, GSC) hep
    # "/" ile tutulduğundan normalize etmezsek kök sayfa kendine işaret ettiği halde "kanonik
    # başka adrese işaret ediyor" diye hatalı kritik bulgu üretilir (Faz 33 sonrası görüldü).
    canonical = [normalize(page.resolve(c.href) or c.href) for c in page.canonicals]
    hreflang = sorted([lt.hreflang or "", page.resolve(lt.href) or lt.href] for lt in page.link_tags
                      if "alternate" in lt.rel and lt.hreflang)
    og = {m.property: _norm(m.content) for m in page.metas
          if m.property and m.property in ("og:title", "og:description", "og:image", "og:type")}

    content_urls = {normalize(x.url) for x in page.links(scope, ctx) if x.url}
    links: list[LinkOut] = []
    seen_links: set[tuple[str, bool]] = set()
    for x in page.links(body, ctx):
        if not x.url:
            continue
        target = normalize(x.url)
        key = (target, target in content_urls)
        if key in seen_links:
            continue
        seen_links.add(key)
        links.append(LinkOut(target, x.internal, target in content_urls, "nofollow" in x.rel, x.text[:200]))

    images: list[ImageOut] = []
    seen_images: set[str] = set()
    for img in page.images(scope):
        u = image_url(page, img.src)
        if u and u not in seen_images:
            seen_images.add(u)
            images.append(ImageOut(u, img.alt, "content", is_optimized_src(img.src)))
    og_image = og.get("og:image")
    if og_image:
        u = image_url(page, og_image)
        # Kasten seen_images'a bakmadan eklenir: hero gorseli genelde og:image ile
        # ayni dosya (sayfa icinde de gosterilir). Oradaki dedup content gorselleri
        # tekillestirmek icindi; og rolunu de ona tabi tutmak ayni dosya content'te
        # gecince og:image meta etiketi VARKEN "missing_og" yanlis pozitifi uretiyordu
        # (büyük bir sitede 4488/4558 "OG yok" bulgusu bu yuzdendi).
        if u:
            images.append(ImageOut(u, None, "og"))

    words = tx.word_count(text)
    fields: dict[str, Any] = {
        "title": _norm(page.title),
        "description": _norm(page.meta_content(name="description")),
        "robots": _norm(page.robots),
        "x_robots": _norm(headers.get("x-robots-tag")),
        "canonical": canonical,
        "lang": page.html_attrs.get("lang"),
        "h1": h1,
        "headings": headings,
        "schema": _schema_summary(page.schema_nodes),
        "hreflang": hreflang,
        "og": og,
        "word_count": words,
        "text_chars": len(text),
        "links_count": {"internal": sum(1 for x in links if x.internal),
                        "external": sum(1 for x in links if not x.internal)},
        "images_count": {"total": len(images), "missing_alt": sum(1 for i in images if i.role == "content"
                                                                   and i.alt is None)},
        "jsonld_errors": [b.error for b in page.jsonld_blocks if not b.ok],
        "content_scope": scope_note,
        "truncated": page.truncated,
    }
    hashes = {key: digest(fields[key]) for key in ("title", "description", "robots", "x_robots", "canonical", "lang",
                                                   "h1", "headings", "schema", "hreflang", "og")}
    hashes["main_text"] = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    hashes["links"] = digest(sorted({x.url for x in links if x.internal}))
    hashes["images"] = digest(sorted({i.url for i in images if i.role == "content"}))
    # Kapak özetlere ve alanlara girmez: değişim algılamayı ve anlık görüntü kaydını etkilemez.
    return Snapshot(fields, hashes, text, links, images, cover_image(page, ctx))


def shingles(text: str, size: int = 3) -> set[int]:
    words = tx.words(tx.fold(text))
    if len(words) < size:
        return {hash(" ".join(words))} if words else set()
    return {hash(" ".join(words[i:i + size])) for i in range(len(words) - size + 1)}


def similarity(a: str, b: str) -> float:
    """Ana metin benzerliği (3 kelimelik parçaların Jaccard oranı): 1 = aynı."""
    if a == b:
        return 1.0
    sa, sb = shingles(a), shingles(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / max(1, len(sa | sb))
