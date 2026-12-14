# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 54: Görsel Merkezi "Kapak yok" — çıkarıcının kapak işareti, sürüm yükseltmesinin sahte değişiklik
üretmemesi, ölçülmemiş sayfaların "kapak yok" sayılmaması (kural 6) ve API (sahte site, gerçek ağ yok)."""

from __future__ import annotations

from typing import Any

import httpx2
import pytest

from pcc.crawl.extract import EXTRACTOR_VERSION, extract
from pcc.services import Services
from test_crawl_run import BASE, Site, article, crawl, gsc_known, make_project  # noqa: F401 — gsc_known fikstürü

HTML = {"content-type": "text/html; charset=utf-8"}
BLOG_MATCH = {"patterns": ["/blog/*", "/*/blog/*"], "exclude": ["/blog/sayfa/*", "/blog/kategori/**",
                                                                "/blog/etiket/**"]}


def set_cover(svc: Services, pid: int, selector: str | None) -> None:
    slots = {"cover_image": selector} if selector else {}
    svc.page_types.upsert(pid, "blog_article", name_tr="Blog makalesi", match=BLOG_MATCH, slots=slots, priority=30)


def no_image_article() -> bytes:
    html = article("Görselsiz", "Bu yazıda görsel yok " * 20)
    assert '<img src="/gorsel/g.webp" alt="görsel">' in html
    return html.replace('<img src="/gorsel/g.webp" alt="görsel">', "").encode()


def cover_filter(svc: Services, pid: int) -> dict[str, Any]:
    return next(f for f in svc.images.summary(pid)["filters"] if f["kind"] == "no_cover")


# --- çıkarıcı -------------------------------------------------------------------------------------------------

_PAGE = """<html><head><title>Umre</title></head><body><header><img src="/logo.png" alt="logo"></header>
<main><article>{hero}<h1>Umre rehberi</h1><p>Metin metin metin.</p><img src="/govde.webp" alt="g"></article></main>
</body></html>"""


def test_extract_marks_cover_by_selector_and_container() -> None:
    hero = '<figure class="kapak"><picture><img data-src="/kapak.webp" alt="k"></picture></figure>'
    snap = extract(_PAGE.format(hero=hero), "https://o.test/blog/a", slots={"cover_image": ".kapak"})
    assert snap.cover is not None and snap.cover.url == "https://o.test/kapak.webp" and snap.cover.matched == ".kapak"
    # Seçici gruptaki alternatifler sırayla denenir; ilk alternatif eşleşmezse sonraki kullanılır.
    snap = extract(_PAGE.format(hero=""), "https://o.test/blog/a", slots={"cover_image": ".yok img, article img"})
    assert snap.cover is not None and snap.cover.url == "https://o.test/govde.webp"
    assert snap.cover.selector == ".yok img, article img" and snap.cover.matched == "article img"


def test_extract_cover_missing_vs_unmeasured() -> None:
    # Seçici sayfada görsel bulamadı → ölçüldü, kapak yok (url None).
    snap = extract(_PAGE.format(hero=""), "https://o.test/blog/a", slots={"cover_image": ".kapak img"})
    assert snap.cover is not None and snap.cover.url is None
    # Yalnız data: yer tutucu → gerçek görsel yok.
    snap = extract(_PAGE.format(hero='<div class="kapak"><img src="data:image/gif;base64,R0lG"></div>'),
                   "https://o.test/blog/a", slots={"cover_image": ".kapak"})
    assert snap.cover is not None and snap.cover.url is None
    # Seçici tanımsız ya da geçersiz → ölçülmedi (None), "kapak yok" değil.
    assert extract(_PAGE.format(hero=""), "https://o.test/blog/a").cover is None
    assert extract(_PAGE.format(hero=""), "https://o.test/blog/a", slots={"cover_image": "a[["}).cover is None


def test_extract_cover_does_not_change_hashes_or_fields() -> None:
    """Sürüm 3 yalnız kapak işareti ekler: özetler ve alanlar aynı kalır, sahte "değişti" kaydı olmaz."""
    html = _PAGE.format(hero='<img class="kapak" src="/kapak.webp" alt="ك">')
    with_cover = extract(html, "https://o.test/blog/a", slots={"cover_image": ".kapak"})
    without = extract(html, "https://o.test/blog/a")
    assert with_cover.hashes == without.hashes and with_cover.fields == without.fields
    assert EXTRACTOR_VERSION == "3"


# --- tarama ---------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("gsc_known")
def test_crawl_marks_cover_and_filter_counts(svc: Services) -> None:
    pid = make_project(svc)
    set_cover(svc, pid, "article img")
    site = Site()
    site.pages["/blog/c"] = (200, HTML, no_image_article())
    crawl(svc, site, pid)
    rows = {r["url"].removeprefix(BASE): r for r in svc.db.query(
        "SELECT url, page_type, cover_url, cover_selector, cover_checked_at FROM pages WHERE project_id=?"
        " AND state='ok'", (pid,))}
    assert rows["/blog/a"]["cover_url"] == f"{BASE}/gorsel/u.webp"
    assert rows["/blog/a"]["cover_selector"] == "article img"
    assert rows["/blog/c"]["cover_url"] is None and rows["/blog/c"]["cover_checked_at"] is not None
    f = cover_filter(svc, pid)
    # Uygun: yalnız blog_article (a, b, c); ana sayfa ve "diğer" sayfalar kapak seçicisi tanımlamıyor.
    assert f["count"] == 1 and f["cover"]["eligible"] == 3 and f["cover"]["unmeasured"] == 0
    listed = svc.images.list(pid, filter_kind="no_cover")
    assert [p["url"] for p in listed["pages"]] == [f"{BASE}/blog/c"]


@pytest.mark.usefixtures("gsc_known")
def test_no_cover_types_is_unmeasured_not_zero(svc: Services) -> None:
    pid = make_project(svc)
    crawl(svc, Site(), pid)
    f = cover_filter(svc, pid)
    assert f["count"] is None and f["cover"]["eligible"] == 0 and f["cover"]["types"] == []
    assert svc.images.list(pid, filter_kind="no_cover")["pages"] == []


@pytest.mark.usefixtures("gsc_known")
def test_version_bump_measures_without_fake_changes_or_graph_rewrite(svc: Services) -> None:
    """Eski sürümle (2) taranmış veritabanı: kapak ölçülene kadar "ölçülmedi"; yeniden taramada değişiklik kaydı,
    yeni anlık görüntü ya da bağlantı/görsel kaydı yeniden yazımı olmaz."""
    pid = make_project(svc)
    site = Site()
    site.pages["/blog/c"] = (200, HTML, no_image_article())
    crawl(svc, site, pid)
    with svc.db.tx() as c:   # Faz 54 öncesi durum: kapak sütunları boş, anlık görüntüler sürüm 2
        c.execute("UPDATE pages SET cover_selector=NULL, cover_url=NULL, cover_checked_at=NULL")
        c.execute("UPDATE page_snapshots SET extractor_version='2'")
    set_cover(svc, pid, "article img")
    f = cover_filter(svc, pid)
    assert f["count"] is None and f["cover"]["eligible"] == 3 and f["cover"]["unmeasured"] == 3   # kural 6
    assert svc.images.list(pid, filter_kind="no_cover")["pages"] == []

    def graph() -> tuple[list[Any], list[Any], int, int]:
        links = [r["id"] for r in svc.db.query("SELECT id FROM links ORDER BY id")]
        usages = [tuple(r.values()) for r in svc.db.query("SELECT rowid, image_id, page_id FROM image_usages"
                                                         " ORDER BY rowid")]
        return (links, usages, int(svc.db.scalar("SELECT count(*) FROM page_snapshots") or 0),
                int(svc.db.scalar("SELECT count(*) FROM page_changes") or 0))

    before = graph()
    site2 = Site(build="b2")   # yalnız derleme kimliği farklı
    site2.pages["/blog/c"] = (200, HTML, no_image_article())
    crawl(svc, site2, pid)
    assert graph() == before    # değişiklik kaydı yok, anlık görüntü eklenmedi, grafik yeniden yazılmadı
    f = cover_filter(svc, pid)
    assert f["count"] == 1 and f["cover"]["unmeasured"] == 0
    # Seçici değişirse önceki ölçüm eskir: yeniden taranana kadar yine ölçülmedi.
    set_cover(svc, pid, "article picture img")
    f = cover_filter(svc, pid)
    assert f["count"] is None and f["cover"]["unmeasured"] == 3


@pytest.mark.usefixtures("gsc_known")
def test_not_modified_pages_are_refetched_once_for_cover(svc: Services) -> None:
    """ETag'li sayfa 304 dönerse çıkarılamaz: kapak bu seçiciyle ölçülmediyse koşulsuz istenir, sonra yine koşullu."""
    pid = make_project(svc)
    etag_page = (200, {"content-type": "text/html", "etag": '"v1"'}, article("Vize", "Vize işlemleri " * 25).encode())

    class NotModified(Site):
        def __init__(self) -> None:
            super().__init__()
            self.pages["/blog/c"] = etag_page

        def handler(self, request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/blog/c" and request.headers.get("if-none-match") == '"v1"':
                self.requests.append("/blog/c (304)")
                return httpx2.Response(304)
            return super().handler(request)

    crawl(svc, NotModified(), pid)                       # kapak seçicisi yok: ölçüm varsayılan seçiciyle
    set_cover(svc, pid, "article img")
    urls = {pid: [f"{BASE}/blog/c"]}
    site = NotModified()
    crawl(svc, site, pid, kind="pages", urls=urls)
    assert "/blog/c" in site.requests and "/blog/c (304)" not in site.requests      # koşulsuz istendi
    row = svc.db.one("SELECT cover_url, cover_selector FROM pages WHERE url=?", (f"{BASE}/blog/c",))
    assert row == {"cover_url": f"{BASE}/gorsel/v.webp", "cover_selector": "article img"}
    site = NotModified()
    crawl(svc, site, pid, kind="pages", urls=urls)
    assert "/blog/c (304)" in site.requests                                         # ölçüldü: yine koşullu
    assert svc.db.one("SELECT cover_url FROM pages WHERE url=?", (f"{BASE}/blog/c",))["cover_url"] is not None


@pytest.mark.usefixtures("gsc_known")
def test_api_no_cover_filter(client: Any, svc: Services) -> None:
    pid = make_project(svc)
    set_cover(svc, pid, "article img")
    site = Site()
    site.pages["/blog/c"] = (200, HTML, no_image_article())
    crawl(svc, site, pid)
    r = client.get(f"/api/projects/{pid}/images/summary")
    assert r.status_code == 200
    f = next(x for x in r.json()["filters"] if x["kind"] == "no_cover")
    assert f["title_tr"] == "Kapak yok" and f["count"] == 1 and f["needs_fetch"] is False
    assert f["cover"]["types"] == [{"key": "blog_article", "name_tr": "Blog makalesi", "selector": "article img"}]
    r = client.get(f"/api/projects/{pid}/images", params={"filter": "no_cover"})
    assert r.status_code == 200
    body = r.json()
    assert body["filter"] == "no_cover" and [p["url"] for p in body["pages"]] == [f"{BASE}/blog/c"]
    assert body["cover"]["eligible"] == 3 and body["cover"]["measured"] == 3
