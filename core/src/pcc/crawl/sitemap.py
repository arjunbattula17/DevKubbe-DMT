# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Toleranslı sitemap okuyucu: bozuk XML'i hem kurtarır hem satır/sütunla raporlar.

1. Önce katı XML (expat) denenir. Başarılıysa tüm alanlar (loc, lastmod, görseller, hreflang) okunur.
2. Katı ayrıştırma başarısızsa hata satır/sütun ve satır alıntısıyla kaydedilir (Google aynı dosyayı okuyamaz).
   Ardından toleranslı okuma yapılır: <loc> değerleri metinden çıkarılır, böylece tarama yine çalışır.
- gzip (.xml.gz) açılır; açılmış boyut 50 MB, dosya başına 50.000 adres sınırı (sitemap protokolü).
- DOCTYPE/ENTITY bildirimi içeren dosya katı ayrıştırılmaz (XML genişleme saldırılarına karşı); doğrudan
  toleranslı okunur ve hata olarak raporlanır.
"""

from __future__ import annotations

import gzip
import html
import io
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit
from xml.parsers import expat

MAX_UNCOMPRESSED = 50 * 1024 * 1024
MAX_URLS = 50_000
_NS_SITEMAP = "http://www.sitemaps.org/schemas/sitemap/0.9"
_NS_IMAGE = "http://www.google.com/schemas/sitemap-image/1.1"
_NS_XHTML = "http://www.w3.org/1999/xhtml"
_LOC = re.compile(r"<(?:\w+:)?loc>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</(?:\w+:)?loc>", re.S | re.I)
_LASTMOD = re.compile(r"<lastmod>\s*(.*?)\s*</lastmod>", re.S | re.I)
_BLOCK = re.compile(r"<(url|sitemap)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
_W3C_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2}))?)?)?$")

# expat hata iletileri → Türkçe açıklama
_EXPAT_TR = {
    "not well-formed (invalid token)": "geçersiz karakter ya da kaçışlanmamış işaret (ör. çıplak '&' veya '<')",
    "mismatched tag": "açılan ve kapanan etiketler eşleşmiyor",
    "undefined entity": "tanımsız varlık (ör. '&' işareti '&amp;' olarak kaçışlanmamış)",
    "junk after document element": "belge kök etiketinden sonra fazladan içerik var",
    "unclosed token": "kapanmamış etiket ya da değer",
    "no element found": "dosya boş ya da yarıda kesilmiş",
    "XML or text declaration not at start of entity":
        "XML bildirimi dosyanın en başında değil (önünde boşluk ya da karakter var)",
    "syntax error": "XML söz dizimi hatası",
    "unbound prefix": "tanımlanmamış ad alanı öneki",
    "duplicate attribute": "aynı nitelik iki kez yazılmış",
    "reference to invalid character number": "geçersiz karakter başvurusu",
    "illegal character(s) in public id": "geçersiz karakter",
}


@dataclass(slots=True)
class SitemapIssue:
    severity: str                     # error | warning
    message_tr: str
    line: int | None = None
    column: int | None = None
    excerpt: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {"severity": self.severity, "message_tr": self.message_tr, "line": self.line, "column": self.column,
                "excerpt": self.excerpt}


@dataclass(slots=True)
class SitemapEntry:
    loc: str
    lastmod: str | None = None
    images: list[str] = field(default_factory=list)
    alternates: list[tuple[str, str]] = field(default_factory=list)   # (hreflang, href)


@dataclass(slots=True)
class SitemapParse:
    kind: str = "unknown"             # urlset | index | unknown
    entries: list[SitemapEntry] = field(default_factory=list)
    issues: list[SitemapIssue] = field(default_factory=list)
    strict_ok: bool = True
    truncated: bool = False
    bytes: int = 0

    @property
    def children(self) -> list[str]:
        return [e.loc for e in self.entries] if self.kind == "index" else []

    @property
    def errors(self) -> list[SitemapIssue]:
        return [i for i in self.issues if i.severity == "error"]


def _decompress(data: bytes, result: SitemapParse) -> bytes:
    if data[:2] != b"\x1f\x8b":
        return data
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as gz:
            out = gz.read(MAX_UNCOMPRESSED + 1)
    except (OSError, EOFError) as exc:
        result.issues.append(SitemapIssue("error", f"gzip dosyası açılamadı: {exc}"))
        result.strict_ok = False
        return b""
    if len(out) > MAX_UNCOMPRESSED:
        result.truncated = True
        result.issues.append(SitemapIssue("error", "Açılmış sitemap 50 MB sınırını aşıyor; fazlası okunmadı"))
        out = out[:MAX_UNCOMPRESSED]
    return out


def _line_excerpt(text: str, line: int | None, column: int | None) -> str | None:
    if not line:
        return None
    lines = text.splitlines()
    if not 0 < line <= len(lines):
        return None
    src = lines[line - 1]
    col = column or 0
    start = max(0, col - 60)
    return ("…" if start else "") + src[start:col + 60] + ("…" if col + 60 < len(src) else "")


def _strict(text: str, result: SitemapParse) -> bool:
    parser = expat.ParserCreate(namespace_separator=" ")
    stack: list[str] = []
    entries: list[SitemapEntry] = []
    current: SitemapEntry | None = None
    buf: list[str] = []
    root: list[str] = []

    def local(name: str) -> tuple[str, str]:
        ns, _, tag = name.rpartition(" ")
        return ns, tag

    def start(name: str, attrs: dict[str, str]) -> None:
        nonlocal current
        ns, tag = local(name)
        if not stack:
            root.append(tag)
        stack.append(tag)
        buf.clear()
        if tag in ("url", "sitemap") and ns in (_NS_SITEMAP, ""):
            current = SitemapEntry(loc="")
        elif (tag == "link" and ns == _NS_XHTML and current is not None
              and (attrs.get("rel") or "").lower() == "alternate" and attrs.get("href")):
            current.alternates.append((attrs.get("hreflang") or "", attrs["href"].strip()))

    def end(name: str) -> None:
        nonlocal current
        ns, tag = local(name)
        text_value = "".join(buf).strip()
        if current is not None:
            if tag == "loc" and ns == _NS_IMAGE:
                current.images.append(text_value)
            elif tag == "loc":
                current.loc = text_value
            elif tag == "lastmod":
                current.lastmod = text_value or None
            elif tag in ("url", "sitemap"):
                entries.append(current)
                current = None
        if stack:
            stack.pop()
        buf.clear()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = buf.append
    try:
        parser.Parse(text.encode("utf-8"), True)
    except expat.ExpatError as exc:
        message = expat.ErrorString(exc.code) if exc.code else str(exc)
        reason = _EXPAT_TR.get(message, f"XML söz dizimi hatası (expat kodu {exc.code})")
        result.issues.append(SitemapIssue("error", f"XML ayrıştırılamadı: {reason}", exc.lineno, exc.offset + 1,
                                          _line_excerpt(text, exc.lineno, exc.offset)))
        return False
    result.kind = {"urlset": "urlset", "sitemapindex": "index"}.get(root[0] if root else "", "unknown")
    result.entries = entries
    return True


def _tolerant(text: str, result: SitemapParse) -> None:
    lowered = text[:2000].lower()
    result.kind = "index" if "<sitemapindex" in lowered else ("urlset" if "<urlset" in lowered else "unknown")
    entries: list[SitemapEntry] = []
    blocks = list(_BLOCK.finditer(text))
    if blocks:
        for b in blocks:
            loc = _LOC.search(b.group(2))
            if not loc:
                continue
            lastmod = _LASTMOD.search(b.group(2))
            entries.append(SitemapEntry(html.unescape(loc.group(1).strip()),
                                        html.unescape(lastmod.group(1).strip()) if lastmod else None))
    else:
        entries = [SitemapEntry(html.unescape(m.group(1).strip())) for m in _LOC.finditer(text)]
    result.entries = entries


def _validate(result: SitemapParse, sitemap_url: str | None, now: datetime | None) -> None:
    host = (urlsplit(sitemap_url).hostname or "").lower() if sitemap_url else None
    seen: set[str] = set()
    bad, cross, dupes, bad_dates, future = 0, 0, 0, 0, 0
    clean: list[SitemapEntry] = []
    for e in result.entries:
        parts = urlsplit(e.loc)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            bad += 1
            continue
        if host and parts.hostname.lower() != host and result.kind == "urlset":
            cross += 1
        if e.loc in seen:
            dupes += 1
            continue
        seen.add(e.loc)
        if e.lastmod:
            if not _W3C_DATE.match(e.lastmod):
                bad_dates += 1
            elif now is not None and e.lastmod[:10] > now.strftime("%Y-%m-%d"):
                future += 1
        clean.append(e)
    if len(clean) > MAX_URLS:
        result.issues.append(SitemapIssue("error", f"Dosyada {len(clean)} adres var; sınır 50.000 (fazlası okunmadı)"))
        clean = clean[:MAX_URLS]
        result.truncated = True
    result.entries = clean
    if bad:
        result.issues.append(SitemapIssue("error", f"{bad} adres geçersiz (mutlak http/https adresi olmalı)"))
    if cross:
        result.issues.append(SitemapIssue("warning", f"{cross} adres sitemap'in alan adından farklı bir alan adında"))
    if dupes:
        result.issues.append(SitemapIssue("warning", f"{dupes} adres birden fazla kez yazılmış"))
    if bad_dates:
        result.issues.append(SitemapIssue("warning", f"{bad_dates} lastmod değeri W3C tarih biçiminde değil"))
    if future:
        result.issues.append(SitemapIssue("warning", f"{future} lastmod değeri gelecekte"))


def parse_sitemap(data: bytes, *, url: str | None = None, now: datetime | None = None) -> SitemapParse:
    result = SitemapParse(bytes=len(data))
    raw = _decompress(data, result)
    if not raw:
        result.strict_ok = False
        if not result.issues:
            result.issues.append(SitemapIssue("error", "Sitemap dosyası boş"))
        return result
    text = raw.decode("utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    head = text[:4096]
    if "<!DOCTYPE" in head or "<!ENTITY" in head:
        result.strict_ok = False
        result.issues.append(SitemapIssue("error", "DOCTYPE/ENTITY bildirimi var; sitemap'te kullanılmaz (güvenlik "
                                                   "nedeniyle katı okuma yapılmadı)"))
        _tolerant(text, result)
    elif not _strict(text, result):
        result.strict_ok = False
        _tolerant(text, result)
    if result.kind == "unknown" and result.strict_ok:
        result.issues.append(SitemapIssue("error", "Kök etiket <urlset> ya da <sitemapindex> değil"))
    _validate(result, url, now)
    return result
