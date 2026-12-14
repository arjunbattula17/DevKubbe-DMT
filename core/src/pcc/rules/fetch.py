# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ağ erişimi: dedektörler ağa doğrudan çıkmaz, bağlamdaki Fetcher üzerinden ister.

- StubFetcher : testlerdeki 'mocks' tanımları (ağ yok, deterministik)
- LiveFetcher : Kural Laboratuvarı (gerçek istek; boyut/süre sınırlı, çerez/kimlik göndermez)
Bağlamda Fetcher yoksa ağ gerektiren kontroller ATLANDI olur (asla "geçti" sayılmaz).

Güvenlik: sayfa içeriğinden gelen adresler (ör. og:image) özel/yerel ağ adreslerine gidemez (SSRF koruması);
kullanıcının Laboratuvar'a kendisi yazdığı adres buna dahil değildir (ör. yerel geliştirme sunucusu).
"""

from __future__ import annotations

import ipaddress
import re
import socket
import time
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit

from pcc import __version__
from pcc.rules import imagesize

USER_AGENT = f"Mozilla/5.0 (compatible; ProjectControlCenter/{__version__}; kural-laboratuvari)"
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_SNIFF_BYTES = 64 * 1024
MAX_TEXT_BYTES = 2 * 1024 * 1024            # metin kaynakları (robots.txt, alternatif dil sayfası)
MAX_REDIRECTS = 5
_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([a-zA-Z0-9_\-]+)""", re.I)


@dataclass(frozen=True, slots=True)
class Resource:
    url: str                                   # son adres (yönlendirmelerden sonra)
    status: int                                # son durum kodu (0 = ulaşılamadı)
    content_type: str | None = None
    width: int | None = None
    height: int | None = None
    size: int | None = None
    redirects: tuple[tuple[int, str], ...] = ()
    error: str | None = None
    error_kind: str | None = None             # blocked | unreachable | undefined | redirects
    text: str | None = None                    # yalnızca Fetcher.text(): çözülmüş gövde


@dataclass(slots=True)
class PageFetch:
    requested_url: str
    final_url: str
    status: int
    headers: dict[str, str]
    redirects: tuple[tuple[int, str], ...]
    html: str
    size: int
    truncated: bool
    content_type: str | None
    elapsed_ms: int
    challenge: bool = False
    notes: list[str] = field(default_factory=list)


class Fetcher(Protocol):
    def resource(self, url: str, *, want_image: bool = False) -> Resource: ...

    def text(self, url: str, *, accept: str = "*/*", max_bytes: int = MAX_TEXT_BYTES) -> Resource: ...


class StubFetcher:
    """Test taklitleri: {adres: {status, content_type, width, height, location, size, body, error}}.

    Taklit edilmemiş bir /robots.txt adresi 404 sayılır (site robots.txt'siz: her şey serbest); diğer
    taklit edilmemiş adresler "tanımlı değil" hatası verir (test yazarı taklidi unutmuştur).
    """

    def __init__(self, mocks: dict[str, Any] | None) -> None:
        self.mocks = mocks or {}

    def text(self, url: str, *, accept: str = "*/*", max_bytes: int = MAX_TEXT_BYTES) -> Resource:
        hops: list[tuple[int, str]] = []
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            m = self.mocks.get(current)
            if m is None:
                if urlsplit(current).path == "/robots.txt":
                    return Resource(current, 404, "text/html", redirects=tuple(hops), text="")
                return Resource(current, 0, redirects=tuple(hops), error=f"test ortamında tanımlı değil: {current}",
                                error_kind="undefined")
            if m.get("error"):
                return Resource(current, 0, redirects=tuple(hops), error=f"ulaşılamadı: {m['error']}",
                                error_kind="unreachable")
            status = int(m.get("status", 200))
            if 300 <= status < 400 and m.get("location"):
                nxt = urljoin(current, str(m["location"]))
                hops.append((status, nxt))
                current = nxt
                continue
            body = str(m.get("body") or "")[:max_bytes]
            ctype = m.get("content_type") or ("text/plain" if current.endswith(".txt") else "text/html")
            return Resource(current, status, ctype, size=len(body.encode("utf-8")), redirects=tuple(hops), text=body)
        return Resource(current, 0, redirects=tuple(hops), error="çok fazla yönlendirme", error_kind="redirects")

    def resource(self, url: str, *, want_image: bool = False) -> Resource:
        hops: list[tuple[int, str]] = []
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            m = self.mocks.get(current)
            if m is None:
                return Resource(current, 0, redirects=tuple(hops), error=f"test ortamında tanımlı değil: {current}",
                                error_kind="undefined")
            status = int(m.get("status", 200))
            if 300 <= status < 400 and m.get("location"):
                nxt = urljoin(current, str(m["location"]))
                hops.append((status, nxt))
                current = nxt
                continue
            return Resource(current, status, m.get("content_type"), m.get("width"), m.get("height"), m.get("size"),
                            tuple(hops))
        return Resource(current, 0, redirects=tuple(hops), error="çok fazla yönlendirme", error_kind="redirects")


def is_private_host(host: str) -> bool:
    """Ad, özel/yerel/ayrılmış bir IP'ye çözülüyorsa True (çözülemezse False: istek zaten başarısız olur)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        if ip.version == 6 and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if not ip.is_global:  # özel, yerel, link-local, CGNAT (100.64/10), ayrılmış…
            return True
    return False


def _decode(body: bytes, content_type: str | None) -> str:
    charset = None
    if content_type:
        m = re.search(r"charset=([\w\-]+)", content_type, re.I)
        charset = m.group(1) if m else None
    if not charset:
        m = _META_CHARSET.search(body[:4096])
        charset = m.group(1).decode("ascii", "ignore") if m else "utf-8"
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def looks_like_challenge(status: int, headers: dict[str, str], body: str) -> bool:
    """Cloudflare / bot koruma sayfası mı? (Böyle bir sayfada kural çalıştırmak sahte bulgu üretir.)"""
    if headers.get("cf-mitigated", "").lower() == "challenge":
        return True
    if status in (403, 429, 503) and "cloudflare" in headers.get("server", "").lower():
        markers = ("challenge-platform", "cf-chl", "Just a moment", "Attention Required", "cf_chl_opt")
        return any(m in body[:20000] for m in markers)
    return False


class LiveFetcher:
    """Gerçek ağ. İstemci dışarıdan verilir (testlerde httpx2.MockTransport ile)."""

    def __init__(self, client: Any, *, trusted_hosts: set[str] | None = None) -> None:
        self.client = client
        self.trusted_hosts = {h.lower() for h in (trusted_hosts or set())}
        self._cache: dict[tuple[str, bool], Resource] = {}
        self._texts: dict[str, Resource] = {}

    def _blocked(self, url: str) -> str | None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return "yalnızca http/https adresleri kontrol edilir"
        host = parts.hostname.lower()
        if host in self.trusted_hosts:
            return None
        if is_private_host(host):
            return "özel/yerel ağ adresi; güvenlik nedeniyle kontrol edilmedi"
        return None

    def resource(self, url: str, *, want_image: bool = False) -> Resource:
        key = (url, want_image)
        if key not in self._cache:
            self._cache[key] = self._resource(url, want_image)
        return self._cache[key]

    def _probe(self, url: str, want_image: bool) -> tuple[int, dict[str, str], bytes]:
        """Önce HEAD; HEAD desteklenmiyorsa ya da görsel boyutu gerekiyorsa ilk 64 KB'lık GET (Range)."""
        r = self.client.head(url, headers={"User-Agent": USER_AGENT})
        headers = {k.lower(): v for k, v in r.headers.items()}
        if 300 <= r.status_code < 400:
            return r.status_code, headers, b""
        if r.status_code in (403, 405, 501) or (want_image and 200 <= r.status_code < 300):
            with self.client.stream("GET", url, headers={"User-Agent": USER_AGENT,
                                                         "Range": f"bytes=0-{MAX_SNIFF_BYTES - 1}"}) as g:
                data = b""
                for chunk in g.iter_bytes():
                    data += chunk
                    if len(data) >= MAX_SNIFF_BYTES:
                        break
                status = 200 if g.status_code == 206 else g.status_code
                return status, {k.lower(): v for k, v in g.headers.items()}, data
        return r.status_code, headers, b""

    def _resource(self, url: str, want_image: bool) -> Resource:
        hops: list[tuple[int, str]] = []
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            blocked = self._blocked(current)
            if blocked:
                return Resource(current, 0, redirects=tuple(hops), error=blocked, error_kind="blocked")
            try:
                status, headers, data = self._probe(current, want_image)
            except Exception as exc:  # ağ hatası: sonuç 'ulaşılamadı' kanıtıdır
                return Resource(current, 0, redirects=tuple(hops), error=f"ulaşılamadı: {type(exc).__name__}",
                                error_kind="unreachable")
            if 300 <= status < 400 and headers.get("location"):
                nxt = urljoin(current, headers["location"])
                hops.append((status, nxt))
                current = nxt
                continue
            ctype = (headers.get("content-type") or "").split(";")[0].strip().lower() or None
            width = height = None
            dims = imagesize.sniff(data) if want_image and data else None
            if dims:
                _, width, height = dims
            size = headers.get("content-range", "").rpartition("/")[2] or headers.get("content-length")
            return Resource(current, status, ctype, width, height, int(size) if size and size.isdigit() else None,
                            tuple(hops))
        return Resource(current, 0, redirects=tuple(hops), error="çok fazla yönlendirme", error_kind="redirects")

    def text(self, url: str, *, accept: str = "*/*", max_bytes: int = MAX_TEXT_BYTES) -> Resource:
        """Metin kaynağı (robots.txt, alternatif dil sayfası): GET, boyut sınırlı, yönlendirmeler tek tek ve
        her adımda SSRF kontrolüyle izlenir. Aynı adres bir değerlendirmede bir kez istenir (önbellek)."""
        if url not in self._texts:
            self._texts[url] = self._text(url, accept, max_bytes)
        return self._texts[url]

    def _text(self, url: str, accept: str, max_bytes: int) -> Resource:
        hops: list[tuple[int, str]] = []
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            blocked = self._blocked(current)
            if blocked:
                return Resource(current, 0, redirects=tuple(hops), error=blocked, error_kind="blocked")
            try:
                with self.client.stream("GET", current, headers={"User-Agent": USER_AGENT, "Accept": accept}) as r:
                    location = r.headers.get("location")
                    if 300 <= r.status_code < 400 and location:
                        nxt = urljoin(current, location)
                        hops.append((r.status_code, nxt))
                        current = nxt
                        continue
                    body = b""
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) >= max_bytes:
                            body = body[:max_bytes]
                            break
                    raw_type = r.headers.get("content-type")
                    ctype = (raw_type or "").split(";")[0].strip().lower() or None
                    return Resource(current, r.status_code, ctype, size=len(body), redirects=tuple(hops),
                                    text=_decode(body, raw_type))
            except Exception as exc:  # ağ hatası: sonuç 'ulaşılamadı' kanıtıdır
                return Resource(current, 0, redirects=tuple(hops), error=f"ulaşılamadı: {type(exc).__name__}",
                                error_kind="unreachable")
        return Resource(current, 0, redirects=tuple(hops), error="çok fazla yönlendirme", error_kind="redirects")

    def page(self, url: str) -> PageFetch:
        """Laboratuvar için sayfa getirir (kullanıcının yazdığı adres; JavaScript çalıştırılmaz)."""
        start = time.monotonic()
        hops: list[tuple[int, str]] = []
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            with self.client.stream("GET", current, headers={"User-Agent": USER_AGENT,
                                                             "Accept": "text/html,application/xhtml+xml"}) as r:
                if 300 <= r.status_code < 400 and r.headers.get("location"):
                    nxt = urljoin(current, r.headers["location"])
                    hops.append((r.status_code, nxt))
                    current = nxt
                    continue
                body = b""
                truncated = False
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_PAGE_BYTES:
                        body, truncated = body[:MAX_PAGE_BYTES], True
                        break
                headers = {k.lower(): v for k, v in r.headers.items()}
                ctype = headers.get("content-type")
                html = _decode(body, ctype)
                fetch = PageFetch(url, current, r.status_code, headers, tuple(hops), html, len(body), truncated,
                                  (ctype or "").split(";")[0].strip().lower() or None,
                                  int((time.monotonic() - start) * 1000))
                fetch.challenge = looks_like_challenge(r.status_code, headers, html)
                return fetch
        raise RuntimeError("çok fazla yönlendirme")
