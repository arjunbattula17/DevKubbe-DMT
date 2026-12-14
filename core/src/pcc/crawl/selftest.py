# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Paketlenmiş tarayıcının öz-testi: ağa çıkmaz, veri klasörüne yazmaz (geçici klasör kullanır).

Kurulum paketinde sessizce eksik kalabilecek parçaları dener: zstd (C uzantısı), expat ve gzip (sitemap),
Lexbor ayrıştırıcı (sayfa alanları), httpx2 + truststore (Windows sertifika deposu).
"""

from __future__ import annotations

import gzip
import tempfile
import time
from pathlib import Path
from typing import Any

from pcc.crawl.blobstore import BlobStore
from pcc.crawl.diff import compare
from pcc.crawl.extract import extract, similarity
from pcc.crawl.robots import Robots
from pcc.crawl.sitemap import parse_sitemap

_NS = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
_HTML = """<!doctype html><html lang="tr"><head><title>{title}</title>
<meta name="description" content="Umre için hazırlık"><link rel="canonical" href="https://o.test/umre">
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"Article","headline":"Umre"}}</script>
<script id="__NEXT_DATA__" type="application/json">{{"buildId":"{build}"}}</script>
</head><body><h1>Umre Rehberi</h1><main><p>Umre için hazırlık adımları ve gerekli belgeler burada.</p>
<a href="/hac">Hac</a><img src="/_next/image?url=%2Fkapak.webp&amp;w=640" alt="Kâbe"></main></body></html>"""


def _state(snap: Any) -> dict[str, Any]:
    return {"status": 200, "final_url": None, "hashes": snap.hashes}


def run() -> dict[str, Any]:
    t0 = time.perf_counter()
    checks: dict[str, bool] = {}

    robots = Robots.parse("\ufeffUser-agent: *\nDisallow: /gizli/\nAllow: /gizli/acik$\n")
    checks["robots"] = (not robots.allowed("projectcontrolcenter", "/gizli/x")
                        and robots.allowed("projectcontrolcenter", "/gizli/acik") and not robots.blocks_all())

    good = parse_sitemap(gzip.compress(b'<?xml version="1.0"?>' + _NS + b"<url><loc>https://o.test/a</loc></url>"
                                       b"</urlset>"), url="https://o.test/sitemap.xml.gz")
    broken = parse_sitemap(b'<?xml version="1.0"?>\n' + _NS + b"\n<url><loc>https://o.test/a?x=1&y=2</loc></url>\n"
                           b"</urlset>", url="https://o.test/sitemap.xml")
    checks["sitemap"] = (good.strict_ok and [e.loc for e in good.entries] == ["https://o.test/a"]
                         and not broken.strict_ok and bool(broken.errors) and broken.errors[0].line == 3
                         and len(broken.entries) == 1)

    hosts = frozenset({"o.test"})
    first = extract(_HTML.format(title="Umre Rehberi", build="a1"), "https://o.test/umre", project_hosts=hosts)
    rebuilt = extract(_HTML.format(title="Umre Rehberi", build="b2"), "https://o.test/umre", project_hosts=hosts)
    edited = extract(_HTML.format(title="Umre Rehberi 2027", build="b2"), "https://o.test/umre", project_hosts=hosts)
    checks["extract"] = (first.fields["title"] == "Umre Rehberi" and first.fields["h1"] == ["Umre Rehberi"]
                         and first.fields["schema"][0]["types"] == ["Article"]
                         and [i.url for i in first.images] == ["https://o.test/kapak.webp"]
                         and [lk.url for lk in first.links] == ["https://o.test/hac"]
                         and "hazırlık adımları" in first.main_text)
    same = compare("ok", _state(first), "ok", _state(rebuilt))          # yalnızca build kimliği değişti
    changed = compare("ok", _state(first), "ok", _state(edited),
                      text_similarity=lambda: similarity(first.main_text, edited.main_text))
    checks["diff"] = same.kind is None and changed.kind == "changed" and "title" in changed.fields

    with tempfile.TemporaryDirectory(prefix="pcc-crawl-selftest-") as tmp:
        store = BlobStore(Path(tmp))
        data = _HTML.encode("utf-8") * 20
        key = store.put("html", data)
        raw = next(Path(tmp).rglob("*.zst")).read_bytes()
        checks["zstd"] = store.get("html", key) == data and raw[:4] == b"\x28\xb5\x2f\xfd" and len(raw) < len(data)

    import httpx2

    with httpx2.Client() as client:          # SSL bağlamı burada kurulur (truststore → Windows sertifika deposu)
        checks["http_client"] = client is not None

    # GEO ve güvenlik taramalarının kendi istemcileri: paket içinde eksik modül ancak burada görünür.
    from pcc.geo.service import default_http_fetcher as geo_fetcher
    from pcc.secaudit.service import default_http_fetcher as security_fetcher

    blocked = geo_fetcher({"o.test"}).get("https://baska.test/")    # izlenmeyen host: ağa çıkmadan reddedilir
    checks["probe_clients"] = security_fetcher({"o.test"}) is not None and blocked.error_kind == "blocked"

    # UI testi: CDP istemcisi (websocket-client) ve sayfa betikleri pakette olmalı; tarayıcı başlatılmaz.
    import websocket

    from pcc.uitest import browser

    checks["uitest_browser"] = hasattr(websocket, "create_connection") and "elementsFromPoint" in browser.CONTRAST_JS

    failed = sorted(k for k, ok in checks.items() if not ok)
    return {"total": len(checks), "passed": len(checks) - len(failed), "failed": failed,
            "duration_ms": round((time.perf_counter() - t0) * 1000)}
