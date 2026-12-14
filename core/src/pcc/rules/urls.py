# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Adres karşılaştırma: aynı sayfayı gösteren adresleri aynı biçime indirger (canonical ve kendine bağlantı için)."""

from __future__ import annotations

from fnmatch import fnmatchcase
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = ("utm_*", "gclid", "fbclid", "yclid", "msclkid")


def normalize(url: str, ignore_params: tuple[str, ...] | list[str] = TRACKING_PARAMS) -> str:
    """Şema/alan adı küçük harf, varsayılan port yok, yüzde kodlaması tek biçim, parça (#) yok,
    izleme parametreleri atılmış. Yol büyük/küçük harf duyarlıdır ve sondaki '/' korunur (Google ikisini
    farklı adres sayar)."""
    p = urlsplit(url.strip())
    scheme = p.scheme.lower()
    host = (p.hostname or "").lower().rstrip(".")
    port = p.port
    default = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = host if port is None or default else f"{host}:{port}"
    path = quote(unquote(p.path or "/"), safe="/%:@!$&'()*+,;=-._~")
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not any(fnmatchcase(k.lower(), pat) for pat in ignore_params)]
    return urlunsplit((scheme, netloc, path, urlencode(query, doseq=True), ""))
