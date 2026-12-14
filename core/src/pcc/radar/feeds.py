# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı (Faz 69): haber kaynaklarını okuma — yalnız GET, robots.txt'e uyar, koşullu istek (ETag/304).

Kaynak türleri:
- `rss`: RSS 2.0, RSS 1.0 (RDF) ya da Atom. Bing Haber bağlantısı (`apiclick.aspx?url=`) asıl habere çevrilir.
- `sitemap`: urlset (Google News sitemap'inin `news:title`/`news:publication_date` alanlarıyla) — yeni adresler.
- `page`: duyuru sayfası; aynı alandaki, yolu `link_prefix` ile başlayan bağlantılar haber sayılır.

XML önce katı (expat) okunur; varlık bildirimi (DTD entity) reddedilir. Katı okuma başarısızsa (HTML varlığı, bozuk
karakter) yalnız `<item>`/`<entry>` blokları düzenli ifadeyle okunur. Ayrıştırıcılar saf fonksiyonlardır.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlsplit, urlunsplit
from xml.parsers import expat

from pcc import __version__
from pcc.crawl.robots import Robots, from_response
from pcc.radar import model
from pcc.timeutil import iso, parse_iso

USER_AGENT = f"Mozilla/5.0 (compatible; ProjectControlCenter/{__version__}; gundem-radari)"
ROBOTS_TOKEN = "projectcontrolcenter"  # noqa: S105 — robots.txt ürün adı, gizli değer değil
MAX_REDIRECTS = 5


class FeedError(ValueError):
    pass


@dataclass(slots=True)
class Entry:
    url: str
    title: str
    summary: str | None = None
    published_at: str | None = None
    publisher: str | None = None


@dataclass(slots=True)
class Fetched:
    status: int
    body: bytes = b""
    etag: str | None = None
    last_modified: str | None = None
    final_url: str = ""
    headers: dict[str, str] = field(default_factory=dict)


# --- yardımcılar -------------------------------------------------------------------------------------------------
def when(value: str | None) -> str | None:
    """RSS (RFC 822) ya da ISO tarih → UTC ISO; okunamazsa None."""
    if not value or not value.strip():
        return None
    text = value.strip()
    dt = None
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        try:
            dt = parse_iso(text.replace(" ", "T", 1) if re.match(r"^\d{4}-\d{2}-\d{2} \d", text) else text)
        except ValueError:
            return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return iso(dt.astimezone(UTC).replace(microsecond=0))


def unwrap(url: str) -> str:
    """Toplayıcı yönlendirme bağlantısını asıl adrese çevirir (Bing Haber `apiclick.aspx?url=`)."""
    parts = urlsplit(url)
    if parts.netloc.lower().endswith("bing.com") and parts.path.lower().endswith("/apiclick.aspx"):
        target = parse_qs(parts.query).get("url", [""])[0]
        if target.startswith(("http://", "https://")):
            return target
    return url


def clean_url(url: str, base: str | None = None) -> str | None:
    """Mutlak http(s) adres (parça kimliği atılmış); değilse None."""
    if not url:
        return None
    full = urljoin(base, url.strip()) if base else url.strip()
    parts = urlsplit(full)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    full = urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))
    return full if 8 <= len(full) <= 2000 else None


def title_from_slug(url: str) -> str:
    path = unquote(urlsplit(url).path).rstrip("/")
    slug = path.rsplit("/", 1)[-1]
    slug = re.sub(r"\.(html?|php|aspx?)$", "", slug)
    slug = re.sub(r"[-_]+", " ", slug)
    slug = re.sub(r"\s\d{5,}$", "", slug).strip()
    return slug[:1].upper() + slug[1:] if slug else url


def _entry(url: str | None, title: str | None, summary: str | None, published: str | None,
           publisher: str | None) -> Entry | None:
    link = clean_url(unwrap(url or ""))
    if not link:
        return None
    title_text = model.clean_text(title, model.TITLE_MAX) or title_from_slug(link)
    return Entry(url=link, title=title_text, summary=model.clean_text(summary, model.SUMMARY_MAX),
                 published_at=when(published), publisher=model.clean_text(publisher, 120))


# --- XML (RSS / Atom / sitemap) ------------------------------------------------------------------------------------
_ITEM_TAGS = {"item", "entry", "url"}
_TITLE_TAGS = {"title"}
_SUMMARY_TAGS = {"description", "summary", "content", "encoded"}
_DATE_TAGS = {"pubdate", "published", "updated", "date", "lastmod", "publication_date"}
_PUBLISHER_TAGS = {"source", "name"}


def _strict_xml(body: bytes) -> tuple[str, list[Entry]]:
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def no_entities(*_args: Any) -> None:
        raise FeedError("XML varlık bildirimi içeriyor (güvenlik nedeniyle okunmaz)")

    parser.EntityDeclHandler = no_entities
    root: list[str] = []
    stack: list[str] = []
    entries: list[Entry] = []
    current: dict[str, str] | None = None
    buf: list[str] = []

    def start(name: str, attrs: dict[str, str]) -> None:
        nonlocal current
        tag = name.rpartition(" ")[2].lower()
        if not stack:
            root.append(tag)
        stack.append(tag)
        buf.clear()
        if tag in _ITEM_TAGS and current is None:
            current = {}
        elif current is not None and tag == "link":
            href = attrs.get("href")
            rel = (attrs.get("rel") or "alternate").lower()
            if href and rel == "alternate" and "link" not in current:
                current["link"] = href

    def end(name: str) -> None:
        nonlocal current
        tag = name.rpartition(" ")[2].lower()
        text = "".join(buf).strip()
        if current is not None:
            parent = stack[-2] if len(stack) >= 2 else ""
            if tag in _ITEM_TAGS and parent not in _ITEM_TAGS:
                url = current.get("link") or current.get("loc") or current.get("guid")
                entry = _entry(url, current.get("title"), current.get("summary"), current.get("date"),
                               current.get("publisher"))
                if entry is not None:
                    entries.append(entry)
                current = None
            elif text:
                if tag == "link" and "link" not in current:
                    current["link"] = text
                elif tag == "loc" and "loc" not in current:
                    current["loc"] = text
                elif tag == "guid" and text.startswith(("http://", "https://")):
                    current.setdefault("guid", text)
                elif tag in _TITLE_TAGS and "title" not in current:
                    current["title"] = text
                elif tag in _SUMMARY_TAGS and "summary" not in current:
                    current["summary"] = text
                elif tag in _DATE_TAGS and "date" not in current:
                    current["date"] = text
                elif tag in _PUBLISHER_TAGS and "publisher" not in current:
                    current["publisher"] = text
        if stack:
            stack.pop()
        buf.clear()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = buf.append
    try:
        parser.Parse(body, True)
    except expat.ExpatError as exc:
        raise FeedError(f"XML ayrıştırılamadı (satır {exc.lineno})") from exc
    return (root[0] if root else ""), entries


_BLOCK = re.compile(r"<(item|entry)\b[^>]*>(.*?)</\1\s*>", re.DOTALL | re.IGNORECASE)


def _field(block: str, *names: str) -> str | None:
    for name in names:
        m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}\s*>", block, re.DOTALL | re.IGNORECASE)
        if m:
            value = re.sub(r"^\s*<!\[CDATA\[(.*)\]\]>\s*$", r"\1", m.group(1), flags=re.DOTALL)
            if value.strip():
                return value.strip()
    return None


_LENIENT_MAX_CHARS = 1_000_000  # bozuk beslemede tembel düzenli ifade karesel yavaşlamasın


def _lenient_xml(text: str) -> list[Entry]:
    entries: list[Entry] = []
    for _tag, block in _BLOCK.findall(text[:_LENIENT_MAX_CHARS]):
        link = _field(block, "link")
        if not link:
            m = re.search(r"<link\b[^>]*href=[\"']([^\"']+)[\"']", block, re.IGNORECASE)
            link = m.group(1) if m else _field(block, "guid")
        entry = _entry(link, _field(block, "title"), _field(block, "description", "summary", "content"),
                       _field(block, "pubDate", "published", "updated", "dc:date"), _field(block, "source"))
        if entry is not None:
            entries.append(entry)
    return entries


def parse_xml(body: bytes, kind: str) -> list[Entry]:
    """RSS/Atom/sitemap gövdesi → haberler (kaynaktaki sırayla, tekrarsız)."""
    try:
        root, entries = _strict_xml(body)
    except FeedError as exc:
        if "varlık" in str(exc):
            raise
        text = body.decode("utf-8", errors="replace")
        entries = _lenient_xml(text)
        if not entries and kind == "sitemap":
            entries = [e for e in (_entry(u, None, None, None, None) for u in
                                   re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", text)) if e is not None]
        if not entries:
            raise
        root = ""
    if kind == "sitemap" and root == "sitemapindex":
        raise FeedError("Bu bir sitemap dizini; haber sitemap'inin kendisini ekleyin")
    if kind == "rss" and root in ("urlset", "sitemapindex"):
        raise FeedError("Bu bir sitemap; kaynak türünü 'Sitemap' seçin")
    if root and root not in ("rss", "feed", "rdf", "urlset"):
        raise FeedError(f"Tanınan bir RSS/Atom/sitemap biçimi değil (kök öğe: {root[:40]})")
    seen: set[str] = set()
    out: list[Entry] = []
    for e in entries:
        if e.url not in seen:
            seen.add(e.url)
            out.append(e)
    return out[: model.MAX_ITEMS_PER_SOURCE]


# --- duyuru sayfası ------------------------------------------------------------------------------------------------
class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "a":
            self._href = dict(attrs).get("href") or None
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(self._text)))
            self._href = None

    def handle_data(self, data: str) -> None:
        if self._href is not None and not self._skip:
            self._text.append(data)


def parse_page(body: bytes, base_url: str, link_prefix: str | None) -> list[Entry]:
    """Sayfadaki aynı alana ait, yolu `link_prefix` ile başlayan bağlantılar (en uzun bağlantı metniyle)."""
    text = body.decode("utf-8", errors="replace")
    parser = _Links()
    parser.feed(text)
    host = urlsplit(base_url).netloc.lower()
    prefix = (link_prefix or "").strip()
    found: dict[str, str] = {}
    order: list[str] = []
    for href, label in parser.links:
        url = clean_url(href, base_url)
        if url is None:
            continue
        parts = urlsplit(url)
        if parts.netloc.lower() != host:
            continue
        path = unquote(parts.path)
        if prefix and not path.lower().startswith(prefix.lower()):
            continue
        if not prefix and path.rstrip("/") == urlsplit(base_url).path.rstrip("/"):
            continue
        title = model.clean_text(label, model.TITLE_MAX) or ""
        if url not in found:
            order.append(url)
            found[url] = title
        elif len(title) > len(found[url]):
            found[url] = title
    out: list[Entry] = []
    for url in order[: model.MAX_ITEMS_PER_SOURCE]:
        title = found[url] if len(found[url]) >= 12 else title_from_slug(url)
        out.append(Entry(url=url, title=title))
    return out


def parse(kind: str, body: bytes, base_url: str, link_prefix: str | None = None) -> list[Entry]:
    if kind == "page":
        return parse_page(body, base_url, link_prefix)
    return parse_xml(body, kind)


# --- ağ ------------------------------------------------------------------------------------------------------------
def _check_host(url: str) -> None:
    """Masaüstünde `pcc.egress` yoktur: kaynak ya da yönlendirmesi iç ağa (localhost, 192.168…) gitmesin."""
    from pcc.rules.fetch import is_private_host

    host = urlsplit(url).hostname or ""
    if not host or is_private_host(host):
        raise FeedError("Yerel/iç ağ adresi okunmaz")


def _get(client: Any, url: str, headers: dict[str, str],
         on_redirect: Callable[[str], None] | None = None) -> Fetched:
    current = url
    _check_host(current)
    for _ in range(MAX_REDIRECTS + 1):
        with client.stream("GET", current, headers=headers) as r:
            status = r.status_code
            if status in (301, 302, 303, 307, 308) and r.headers.get("location"):
                nxt = clean_url(r.headers["location"], current)
                if nxt is None:
                    raise FeedError("Geçersiz yönlendirme adresi")
                _check_host(nxt)
                if on_redirect is not None:
                    on_redirect(nxt)
                current = nxt
                continue
            body = b""
            if status == 200:
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > model.MAX_RESPONSE_BYTES:
                        raise FeedError("Yanıt çok büyük (5 MB üstü)")
            return Fetched(status=status, body=body, etag=r.headers.get("etag"),
                           last_modified=r.headers.get("last-modified"), final_url=current,
                           headers={k.lower(): v for k, v in r.headers.items()})
    raise FeedError("Çok fazla yönlendirme")


class Reader:
    """Bir okuma turu: tek HTTP istemcisi, alan başına bir kez okunan robots.txt."""

    def __init__(self, *, transport: Any = None, timeout: float = 20.0) -> None:
        import httpx2

        self._client = httpx2.Client(transport=transport, timeout=httpx2.Timeout(timeout, connect=8.0),
                                     follow_redirects=False)
        self._robots: dict[str, Robots | None] = {}

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Reader:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def robots_allows(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            try:
                got = _get(self._client, f"{origin}/robots.txt", {"User-Agent": USER_AGENT})
                text = got.body.decode("utf-8", errors="replace") if got.status == 200 else None
                self._robots[origin] = from_response(got.status, text)
            except Exception:  # ulaşılamadı: Google gibi davran, tarama yapma
                self._robots[origin] = None
        robots = self._robots[origin]
        if robots is None:
            return False
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        return robots.allowed(ROBOTS_TOKEN, path)

    def fetch(self, url: str, *, etag: str | None = None, last_modified: str | None = None) -> Fetched:
        if not self.robots_allows(url):
            raise FeedError("robots.txt bu adresin okunmasına izin vermiyor (ya da robots.txt okunamadı)")
        headers = {"User-Agent": USER_AGENT,
                   "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.8"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        def _redirect_allowed(nxt: str) -> None:  # başka alana yönlenen adreste o alanın robots.txt'i de geçerli
            if urlsplit(nxt).netloc.lower() != urlsplit(url).netloc.lower() and not self.robots_allows(nxt):
                raise FeedError("Yönlendirilen adresin robots.txt'i okumaya izin vermiyor")

        try:
            got = _get(self._client, url, headers, _redirect_allowed)
        except FeedError:
            raise
        except Exception as exc:
            raise FeedError(f"Kaynağa ulaşılamadı ({type(exc).__name__})") from exc
        if got.status == 304:
            return got
        if got.status == 403:
            raise FeedError("Erişim engellendi (403): site bot korumasıyla isteği reddediyor")
        if got.status == 404:
            raise FeedError("Adres bulunamadı (404)")
        if got.status == 429:
            raise FeedError("Site çok sık istek nedeniyle geçici olarak reddetti (429)")
        if got.status != 200:
            raise FeedError(f"Kaynak hata döndürdü: HTTP {got.status}")
        return got
