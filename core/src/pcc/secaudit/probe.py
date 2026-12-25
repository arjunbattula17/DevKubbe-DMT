# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Pasif HTTP/TLS problama: tek seferli, düşük hacimli, salt-okunur. Dedektörler ağa doğrudan çıkmaz,
bağlamdaki Fetcher/TlsProbe üzerinden ister (bkz. pcc.rules.fetch ile aynı desen).

Güvenlik: yalnızca `trusted_hosts` içindeki (projenin kendi) host'lara istek atılır; özel/yerel ağ
adreslerine (SSRF koruması) ve üçüncü taraf hedeflere ASLA istek atılmaz. Gerçek problar `Polite…` sarmalayıcılarıyla
sunucu bütçesinden geçer (bkz. pcc.crawl.polite): art arda gönderilmez, süren taramayla toplamı sınırı aşmaz.
"""

from __future__ import annotations

import hashlib
import socket
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

from pcc.crawl.polite import Budgets
from pcc.rules.fetch import USER_AGENT, is_private_host

MAX_PROBE_BYTES = 64 * 1024
TLS_TIMEOUT_S = 5.0


@dataclass(frozen=True, slots=True)
class ProbeResponse:
    url: str
    status: int                     # 0 = ulaşılamadı/engellendi
    headers: dict[str, str] = field(default_factory=dict)
    size: int | None = None
    content_hash: str | None = None  # içerik ASLA saklanmaz; yalnızca sha256 hash
    error: str | None = None
    error_kind: str | None = None   # blocked | unreachable


@dataclass(frozen=True, slots=True)
class TlsInfo:
    host: str
    reachable: bool
    not_after: str | None = None
    days_remaining: int | None = None
    issuer: str | None = None
    chain_length: int | None = None
    error_tr: str | None = None


class HttpFetcher(Protocol):
    def get(self, url: str, *, headers: dict[str, str] | None = None) -> ProbeResponse: ...


class TlsProbe(Protocol):
    def probe(self, host: str) -> TlsInfo: ...


class PoliteHttpFetcher:
    """Her HTTP probunu sunucu bütçesinden geçirir (devre kesicisiz, bkz. `Budgets.slot`)."""

    def __init__(self, inner: HttpFetcher, budgets: Budgets, key: str) -> None:
        self.inner = inner
        self.budgets = budgets
        self.key = key

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> ProbeResponse:
        with self.budgets.slot(self.key):
            return self.inner.get(url, headers=headers)


class PoliteTlsProbe:
    """TLS el sıkışması da sunucuya bir bağlantıdır; aynı bütçeden geçer."""

    def __init__(self, inner: TlsProbe, budgets: Budgets, key: str) -> None:
        self.inner = inner
        self.budgets = budgets
        self.key = key

    def probe(self, host: str) -> TlsInfo:
        with self.budgets.slot(self.key):
            return self.inner.probe(host)


class StubHttpFetcher:
    """Test taklidi: {url: {status, headers, body}}. Ağ yok, deterministik."""

    def __init__(self, mocks: dict[str, Any] | None) -> None:
        self.mocks = mocks or {}
        self.requests: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> ProbeResponse:
        self.requests.append((url, dict(headers or {})))
        m = self.mocks.get(url)
        if m is None:
            return ProbeResponse(url, 0, error=f"test ortamında tanımlı değil: {url}", error_kind="unreachable")
        body = m.get("body", b"")
        if isinstance(body, str):
            body = body.encode("utf-8")
        return ProbeResponse(
            url, int(m.get("status", 200)), dict(m.get("headers", {})), len(body),
            hashlib.sha256(body).hexdigest() if body else None,
        )


class LiveHttpFetcher:
    """Gerçek ağ; istemci dışarıdan verilir (testlerde httpx MockTransport ile). Yalnızca trusted_hosts."""

    def __init__(self, client: Any, *, trusted_hosts: set[str]) -> None:
        self.client = client
        self.trusted_hosts = {h.lower() for h in trusted_hosts}

    def _blocked(self, url: str) -> str | None:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return "yalnızca http/https adresleri kontrol edilir"
        host = parts.hostname.lower()
        if host not in self.trusted_hosts:
            return "izlenmeyen host; güvenlik nedeniyle kontrol edilmedi"
        if is_private_host(host):
            return "özel/yerel ağ adresi; güvenlik nedeniyle kontrol edilmedi"
        return None

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> ProbeResponse:
        blocked = self._blocked(url)
        if blocked:
            return ProbeResponse(url, 0, error=blocked, error_kind="blocked")
        req_headers = {"User-Agent": USER_AGENT, **(headers or {})}
        try:
            with self.client.stream("GET", url, headers=req_headers) as r:
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) >= MAX_PROBE_BYTES:
                        break
                resp_headers = {k.lower(): v for k, v in r.headers.items()}
                return ProbeResponse(url, r.status_code, resp_headers, len(body),
                                     hashlib.sha256(body).hexdigest() if body else None)
        except Exception as exc:  # ağ hatası: 'ulaşılamadı' kanıttır, sahte veri üretilmez
            return ProbeResponse(url, 0, error=f"ulaşılamadı: {type(exc).__name__}", error_kind="unreachable")


class StubTlsProbe:
    def __init__(self, mocks: dict[str, TlsInfo] | None) -> None:
        self.mocks = mocks or {}

    def probe(self, host: str) -> TlsInfo:
        return self.mocks.get(host, TlsInfo(host, reachable=False, error_tr="test ortamında tanımlı değil"))


class LiveTlsProbe:
    """Gerçek TLS el sıkışması (443); sertifika okunur, veri gönderilmez. Yalnızca trusted_hosts."""

    def __init__(self, *, trusted_hosts: set[str]) -> None:
        self.trusted_hosts = {h.lower() for h in trusted_hosts}

    def probe(self, host: str) -> TlsInfo:
        h = host.lower()
        if h not in self.trusted_hosts:
            return TlsInfo(host, reachable=False, error_tr="izlenmeyen host; güvenlik nedeniyle kontrol edilmedi")
        if is_private_host(h):
            return TlsInfo(host, reachable=False, error_tr="özel/yerel ağ adresi; güvenlik nedeniyle kontrol edilmedi")
        ctx = ssl.create_default_context()
        try:
            with socket.create_connection((host, 443), timeout=TLS_TIMEOUT_S) as sock, \
                 ctx.wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
                chain_length = len(tls.get_verified_chain()) if hasattr(tls, "get_verified_chain") else None
        except Exception as exc:
            return TlsInfo(host, reachable=False, error_tr=f"TLS bağlantısı başarısız: {type(exc).__name__}")
        not_after_raw = cert.get("notAfter")
        not_after = days_remaining = None
        if not_after_raw:
            dt = datetime.strptime(not_after_raw, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
            not_after = dt.isoformat()
            days_remaining = (dt - datetime.now(UTC)).days
        issuer = ", ".join(f"{k}={v}" for pair in cert.get("issuer", ()) for k, v in pair) or None
        return TlsInfo(host, True, not_after, days_remaining, issuer, chain_length)
