# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İçerik dedektörleri: SSS (soru-cevap), iç/dış bağlantı sayısı, içerik güncelliği ve görsel özellikleri."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from urllib.parse import urlsplit

import regex

from pcc.crawl.extract import image_url
from pcc.rules import text as tx
from pcc.rules.detectors import detector, scope_label
from pcc.rules.model import ERROR, FAIL, NOT_APPLICABLE, PASS, SKIPPED, WARN, Context, ImageProps, Outcome
from pcc.rules.page import Image, Page
from pcc.rules.params import (
    FaqDetectedParams,
    FreshnessParams,
    ImagePropsParams,
    LinkCountParams,
    image_format,
)
from pcc.rules.urls import normalize


@lru_cache(maxsize=256)
def _compiled(pattern: str) -> regex.Pattern:
    return regex.compile(pattern)


@detector("faq_detected")
def faq_detected(page: Page, p: FaqDetectedParams, ctx: Context) -> Outcome:
    scope, _ = page.scope(p.slot, ctx)
    if scope is None:
        return Outcome(NOT_APPLICABLE, f"'{p.slot}' alanı sayfada yok", reason="scope_missing")
    pairs = page.faq_pairs(scope, [_compiled(h) for h in p.headings], p.min_answer_chars)
    measured = {"pairs": len(pairs)}
    evidence = tuple({"question": x.question, "answer": tx.snippet(x.answer, 120)} for x in pairs[:6])
    if len(pairs) >= p.min_pairs:
        return Outcome(PASS, f"{len(pairs)} soru-cevap bulundu", measured, evidence)
    if not pairs:
        return Outcome(FAIL, f"Soru-cevap (SSS) bölümü bulunamadı (en az {p.min_pairs} gerekli)", measured,
                       reason="missing")
    return Outcome(FAIL, f"{len(pairs)} soru-cevap bulundu (en az {p.min_pairs})", measured, evidence,
                   reason="too_few")


def _count_links(page: Page, p: LinkCountParams, ctx: Context, internal: bool) -> Outcome:
    scope, _ = page.scope(p.slot, ctx)
    where = scope_label(p.slot)
    kind = "iç" if internal else "dış"
    if scope is None:
        return Outcome(NOT_APPLICABLE, f"'{p.slot}' alanı sayfada yok", reason="scope_missing")
    page_key = normalize(ctx.http.final_url if ctx.http else page.url)
    ignore = {r.lower() for r in p.rel_ignore}
    picked: dict[str, str] = {}
    total = 0
    for link in page.links(scope, ctx):
        if not link.url or link.internal != internal or (link.rel & ignore):
            continue
        key = normalize(link.url)
        if internal and key == page_key:
            continue  # sayfanın kendisine bağlantı
        total += 1
        picked.setdefault(key if p.distinct else f"{key}#{total}", link.text)
    n = len(picked)
    measured = {"count": n, "total": total}
    evidence = tuple({"url": u.split("#", 1)[0], "text": tx.snippet(t, 80)} for u, t in list(picked.items())[:6])
    label = f"{where} {n} {'farklı ' if p.distinct else ''}{kind} bağlantı"
    if n < p.min:
        return Outcome(FAIL, f"{label} (en az {p.min})", measured, evidence, reason="too_few")
    if p.warn_below is not None and n < p.warn_below:
        return Outcome(WARN, f"{label} (önerilen en az {p.warn_below})", measured, evidence, reason="few")
    if p.max is not None and n > p.max:
        return Outcome(WARN, f"{label} (en fazla {p.max} önerilir)", measured, evidence, reason="too_many")
    return Outcome(PASS, label, measured, evidence)


@detector("internal_link_count")
def internal_link_count(page: Page, p: LinkCountParams, ctx: Context) -> Outcome:
    return _count_links(page, p, ctx, internal=True)


@detector("external_link_count")
def external_link_count(page: Page, p: LinkCountParams, ctx: Context) -> Outcome:
    return _count_links(page, p, ctx, internal=False)


# --- güncellik --------------------------------------------------------------------------------------
_MODIFIED_LABEL = re.compile(
    r"(son\s+)?güncelle\w*\s*(tarihi)?\s*:?\s*(\d{1,2}\s+\w+\s+\d{4}|\d{1,2}[./]\d{1,2}[./]\d{4})")
_NUMERIC_DATE = re.compile(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})$")


def _visible_modified(text: str) -> datetime | None:
    m = _MODIFIED_LABEL.search(tx.tr_lower(text))
    if not m:
        return None
    raw = m.group(3)
    num = _NUMERIC_DATE.match(raw)
    if num:
        try:
            return datetime(int(num.group(3)), int(num.group(2)), int(num.group(1)), tzinfo=UTC)
        except ValueError:
            return None
    return tx.parse_tr_date(raw)


def page_dates(page: Page) -> dict[str, list[tuple[datetime, str]]]:
    """Sayfadaki yayın/güncelleme tarihleri ve kaynakları (JSON-LD, meta, <time>, görünür metin)."""
    out: dict[str, list[tuple[datetime, str]]] = {"dateModified": [], "datePublished": []}

    def add(kind: str, value: object, source: str) -> None:
        parsed = tx.parse_datetime(value) if isinstance(value, str) else None
        if parsed:
            out[kind].append((parsed[0], source))

    for n in page.schema_nodes:
        for kind in ("dateModified", "datePublished"):
            add(kind, n.data.get(kind), f"{n.types[0] if n.types else 'şema'}.{kind}")
    for prop, kind in (("article:modified_time", "dateModified"), ("og:updated_time", "dateModified"),
                       ("article:published_time", "datePublished")):
        for m in page.find_meta(prop=prop):
            add(kind, m.content, f"meta {prop}")
    for t in page.doc.css("time[datetime]"):
        prop = (t.attributes.get("itemprop") or "").strip()
        if prop in ("dateModified", "datePublished"):
            add(prop, t.attributes.get("datetime"), f"<time itemprop={prop}>")
    visible = _visible_modified(page.visible_text(page.vdoc.body))
    if visible:
        out["dateModified"].append((visible, "görünür metin"))
    return out


@detector("freshness")
def freshness(page: Page, p: FreshnessParams, ctx: Context) -> Outcome:
    dates = page_dates(page)
    candidates = dates["dateModified"] + dates["datePublished"] if p.source == "any" else dates[p.source]
    label = {"dateModified": "Güncellenme tarihi", "datePublished": "Yayın tarihi", "any": "Tarih"}[p.source]
    if not candidates:
        return Outcome(p.on_missing, f"{label} bulunamadı (şema, meta ya da görünür metinde)", reason="missing")
    dt, source = max(candidates, key=lambda c: c[0])
    age = (ctx.now - dt).days
    measured = {"date": dt.date().isoformat(), "age_days": age}
    evidence = ({"source": source, "date": dt.isoformat()},)
    if dt - ctx.now > timedelta(days=1):
        return Outcome(WARN, f"{label} gelecekte görünüyor: {dt.date().isoformat()}", measured, evidence,
                       reason="future")
    if p.fail_after_days is not None and age > p.fail_after_days:
        return Outcome(FAIL, f"İçerik {age} gündür güncellenmemiş (en fazla {p.fail_after_days})", measured,
                       evidence, reason="stale")
    if p.warn_after_days is not None and age > p.warn_after_days:
        return Outcome(WARN, f"İçerik {age} gündür güncellenmemiş ({p.warn_after_days} günden eski)", measured,
                       evidence, reason="aging")
    return Outcome(PASS, f"Son tarih {dt.date().isoformat()} ({age} gün önce)", measured, evidence)


# --- görsel özellikleri ------------------------------------------------------------------------------
_MAX_LIVE_IMAGES = 20        # canlı ölçümde (Laboratuvar) sayfa başına en fazla görsel isteği
_SIZE_ATTR = re.compile(r"^\s*\d+(\.\d+)?\s*(px)?\s*$", re.IGNORECASE)


def _kb(n: int) -> str:
    return f"{n // 1024} KB" if n >= 1024 else f"{n} bayt"


def _image_name(url: str) -> str:
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or url


def _size_need(p: ImagePropsParams) -> str:
    if p.min_width and p.min_height:
        return f"en az {p.min_width}×{p.min_height} px"
    return f"genişlik en az {p.min_width} px" if p.min_width else f"yükseklik en az {p.min_height} px"


def _conditions(p: ImagePropsParams) -> str:
    parts = []
    if p.formats:
        parts.append("biçim: " + ", ".join(p.formats))
    if p.min_width or p.min_height:
        parts.append(_size_need(p))
    if p.max_bytes:
        parts.append(f"en fazla {_kb(p.max_bytes)}")
    if p.require_size_attrs:
        parts.append("width/height öznitelikleri")
    return "; ".join(parts)


def _measure_image(url: str, ctx: Context, live: list[int]) -> tuple[ImageProps | None, Outcome | None]:
    """Görselin ölçümü: önce bağlam (Görsel Merkezi kaydı), yoksa canlı istek (Laboratuvar). None → bilinmiyor."""
    if ctx.images is not None and (url in ctx.images or ctx.fetcher is None):
        return ctx.images.get(url), None
    if ctx.fetcher is None or live[0] >= _MAX_LIVE_IMAGES:
        return None, None
    live[0] += 1
    res = ctx.fetcher.resource(url, want_image=True)
    if res.error_kind == "undefined":
        return None, Outcome(ERROR, f"Görsel: {res.error}", {"url": url}, reason="mock_missing")
    if res.error:
        return None, None      # engellendi / ulaşılamadı: ölçülemedi (kırık sayılmaz)
    return ImageProps(image_format(res.content_type), res.width, res.height, res.size, res.status), None


def _image_issues(props: ImageProps, p: ImagePropsParams) -> tuple[list[tuple[str, str]], bool]:
    """(sorunlar [(kod, açıklama)], ölçümü eksik mi)."""
    status = props.status or 0
    if 400 <= status < 500 and status != 429:
        return [("broken", f"erişilemiyor (HTTP {status})")], False
    if not 200 <= status < 300:
        return [], True
    issues: list[tuple[str, str]] = []
    unknown = False
    if p.formats is not None:
        if props.format is None:
            unknown = True
        elif props.format not in p.formats:
            issues.append(("format", f"biçim {props.format} ({', '.join(p.formats)} bekleniyor)"))
    if (p.min_width or p.min_height) and props.format != "svg":   # vektör görselin piksel boyutu yok
        if (p.min_width and props.width is None) or (p.min_height and props.height is None):
            unknown = True
        elif (props.width or 0) < (p.min_width or 0) or (props.height or 0) < (p.min_height or 0):
            issues.append(("too_small", f"{props.width}×{props.height} px ({_size_need(p)})"))
    if p.max_bytes:
        if props.bytes is None:
            unknown = True
        elif props.bytes > p.max_bytes:
            issues.append(("too_large", f"{_kb(props.bytes)} (en fazla {_kb(p.max_bytes)})"))
    return issues, unknown


@detector("image_props", needs_network=True)
def image_props(page: Page, p: ImagePropsParams, ctx: Context) -> Outcome:
    scope, _ = page.scope(p.slot, ctx)
    where = scope_label(p.slot) + (" (OG görseli dahil)" if p.include_og else "")
    if scope is None:
        return Outcome(NOT_APPLICABLE, f"'{p.slot}' alanı sayfada yok", reason="scope_missing")
    found: dict[str, Image | None] = {}
    for img in page.images(scope):
        url = image_url(page, img.src)
        if url and url not in found:
            found[url] = img
    if p.include_og:
        og = image_url(page, page.meta_content(prop="og:image") or "")
        if og and og not in found:
            found[og] = None
    if not found:
        return Outcome(NOT_APPLICABLE, f"{where} görsel yok", {"images": 0}, reason="no_images")
    needs_data = bool(p.formats or p.min_width or p.min_height or p.max_bytes)
    bad: list[tuple[str, list[tuple[str, str]], ImageProps | None]] = []
    unknown = 0
    live = [0]
    for url, img in found.items():
        issues: list[tuple[str, str]] = []
        if p.require_size_attrs and img is not None and not (
                _SIZE_ATTR.match(img.width or "") and _SIZE_ATTR.match(img.height or "")):
            issues.append(("no_size_attrs", "width/height özniteliği yok"))
        props = None
        missing = False
        if needs_data:
            props, err = _measure_image(url, ctx, live)
            if err is not None:
                return err
            found_issues, missing = _image_issues(props, p) if props is not None else ([], True)
            issues += found_issues
        if issues:
            bad.append((url, issues, props))
        elif missing:
            unknown += 1
    total = len(found)
    measured = {"images": total, "failed": len(bad), "unknown": unknown, "checked": total - len(bad) - unknown}
    if bad:
        evidence = tuple({"url": u, "problem": "; ".join(t for _, t in issues),
                          **({"format": pr.format, "width": pr.width, "height": pr.height, "bytes": pr.bytes}
                             if pr is not None else {})} for u, issues, pr in bad[:6])
        detail = "; ".join(f"{_image_name(u)}: {', '.join(t for _, t in issues)}" for u, issues, _ in bad[:3])
        more = f" (+{len(bad) - 3})" if len(bad) > 3 else ""
        return Outcome(FAIL, f"{where} {len(bad)}/{total} görsel koşulu sağlamıyor: {detail}{more}", measured,
                       evidence, reason=bad[0][1][0][0])
    if unknown:
        why = ("Görsel Merkezi henüz ölçmedi; ağ kapalı" if ctx.images is None and ctx.fetcher is None
               else "ölçüm kaydı yok ya da görsel alınamadı")
        return Outcome(SKIPPED, f"{where} {unknown}/{total} görselin özellikleri bilinmiyor ({why})", measured,
                       reason="images_unknown")
    return Outcome(PASS, f"{where} {total} görsel koşulları sağlıyor ({_conditions(p)})", measured)
