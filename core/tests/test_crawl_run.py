# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tarayıcı uçtan uca (sahte site, gerçek ağ yok): robots, sitemap dizini, bozuk sitemap, yönlendirme, 404/500,
bağlantıyla keşif, sayfa tipi, değişim algılama, alarmlar ve sunucu koruması."""

from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest

from pcc.crawl import polite
from pcc.crawl.alerts import SiteAlerts
from pcc.crawl.polite import Budgets
from pcc.crawl.runner import CHALLENGES_TO_STOP, CrawlRun
from pcc.services import Services

HOST = "www.ornek.test"
BASE = f"https://{HOST}"


def article(title: str, body: str, *, build: str = "b1", links: str = "") -> str:
    return f"""<!doctype html><html lang="tr"><head><title>{title}</title>
<meta name="description" content="{title} açıklaması"><link rel="canonical" href="{BASE}/blog/a">
<script src="/_next/static/{build}/app.js"></script></head><body>
<header><nav><a href="/">Ana sayfa</a> <a href="/blog/a">A</a></nav></header>
<main><article><h1>{title}</h1><p>{body}</p>
<img src="/gorsel/{title[:1].lower()}.webp" alt="görsel">{links}</article></main>
<footer>© 2026</footer><script id="__NEXT_DATA__">{{"buildId":"{build}"}}</script></body></html>"""


class Site:
    """Sahte site: adres → (durum, başlıklar, gövde). İstekler sayılır."""

    def __init__(self, build: str = "b1") -> None:
        self.requests: list[str] = []
        self.pages: dict[str, tuple[int, dict[str, str], bytes]] = {}
        html = {"content-type": "text/html; charset=utf-8"}
        xml = {"content-type": "application/xml"}
        robots = f"User-agent: *\nDisallow: /gizli/\nSitemap: {BASE}/sitemap_index.xml\n"
        self.pages["/robots.txt"] = (200, {"content-type": "text/plain"}, robots.encode())
        self.pages["/sitemap_index.xml"] = (200, xml, f"""<?xml version="1.0"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>{BASE}/sitemap-1.xml</loc></sitemap><sitemap><loc>{BASE}/sitemap-2.xml</loc></sitemap>
</sitemapindex>""".encode())
        self.pages["/sitemap-1.xml"] = (200, xml, f"""<?xml version="1.0"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>{BASE}/</loc></url><url><loc>{BASE}/blog/a</loc></url><url><loc>{BASE}/blog/b</loc></url>
<url><loc>{BASE}/gizli/x</loc></url><url><loc>{BASE}/eski</loc></url></urlset>""".encode())
        self.pages["/sitemap-2.xml"] = (200, xml, f"""<?xml version="1.0"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>{BASE}/blog/c</loc></url>
<url><loc>{BASE}/umre-&-hac</loc></url>
<url><loc>{BASE}/hata</loc></url><url><loc>{BASE}/kayip</loc></url></urlset>""".encode())
        home_links = ('<a href="/blog/a">A</a> <a href="/blog/b">B</a> <a href="/hakkimizda">Hakkımızda</a>'
                      ' <a href="/blog/a?utm_source=x">A2</a> <a href="/belge.pdf">PDF</a>'
                      ' <a href="https://baska.test/x">Dış</a> <a href="/gizli/y">Gizli</a>'
                      ' <a href="/cdn-cgi/l/email-protection#7c1d">[email&#160;protected]</a>')
        self.pages["/"] = (200, html, article("Ana Sayfa", "Hoş geldiniz.", build=build, links=home_links).encode())
        self.pages["/blog/a"] = (200, html, article("Umre Rehberi", "Umre için hazırlık adımları " * 20,
                                                    build=build).encode())
        self.pages["/blog/b"] = (200, html, article("Hac Rehberi", "Hac ibadeti " * 25, build=build).encode())
        self.pages["/blog/c"] = (200, html, article("Vize", "Vize işlemleri " * 25, build=build).encode())
        self.pages["/hakkimizda"] = (200, html, article("Hakkımızda", "Biz kimiz " * 10, build=build).encode())
        self.pages["/eski"] = (301, {"location": f"{BASE}/yeni"}, b"")
        self.pages["/yeni"] = (200, html, article("Yeni", "Yeni sayfa " * 10, build=build).encode())
        self.pages["/hata"] = (500, html, b"<h1>Sunucu hatasi</h1>")
        self.pages["/kayip"] = (404, html, b"<h1>Bulunamadi</h1>")

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path + (f"?{request.url.query.decode()}" if request.url.query else "")
        self.requests.append(path)
        assert "ProjectControlCenter" in request.headers["user-agent"]
        status, headers, body = self.pages.get(request.url.path, (404, {"content-type": "text/html"}, b"yok"))
        return httpx2.Response(status, headers=headers, content=body)


def make_project(svc: Services) -> int:
    p = svc.projects.create({"name": "Örnek Site", "primary_domain": HOST, "server_ref": "10.0.0.1",
                             "connections": [{"kind": "gsc", "config": {"property": f"{BASE}/"}}]})
    return int(p["id"])


def crawl(svc: Services, site: Site, project_id: int, *, kind: str = "full", urls: Any = None) -> dict[str, Any]:
    client = httpx2.Client(transport=httpx2.MockTransport(site.handler))
    run = CrawlRun(svc, kind=kind, project_ids=[project_id], reason_tr="test", client=client,
                   trusted_hosts=frozenset({HOST}), urls=urls)
    run.budgets = Budgets(concurrency=2, min_interval_ms=0)
    return run.run()


@pytest.fixture
def gsc_known(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """GSC'nin bildiği adresler: sitemap'te olmayan bir sayfa ve dizinde (PASS) olan blog/b."""
    monkeypatch.setattr(svc.legacy, "known_urls", lambda prop: {f"{BASE}/blog/b": "PASS", f"{BASE}/eski-gsc": None})
    monkeypatch.setattr(svc.legacy, "known_sitemaps", lambda prop: [f"{BASE}/sitemap-1.xml"])


def page(svc: Services, project_id: int, path: str) -> dict[str, Any]:
    row = svc.db.one("SELECT * FROM pages WHERE project_id=? AND url=?", (project_id, BASE + path))
    assert row is not None, path
    return row


def test_first_crawl_builds_inventory(svc: Services, gsc_known: None) -> None:
    pid = make_project(svc)
    site = Site()
    result = crawl(svc, site, pid)
    assert result["status"] == "completed", result
    stats = result["projects"][str(pid)]["stats"]
    assert result["projects"][str(pid)]["baseline"] is True
    # robots: /gizli/ hiç istenmedi; sorgulu ve PDF bağlantıları kuyruğa alınmadı; dış alan adına gidilmedi
    assert not any(r.startswith("/gizli") for r in site.requests)
    assert "/belge.pdf" not in site.requests and not any("utm_source" in r for r in site.requests)
    # Cloudflare e-posta koruması bağlantısı sayfa değil: istenmez, envantere girmez
    assert not any(r.startswith("/cdn-cgi") for r in site.requests)
    assert svc.db.scalar("SELECT count(*) FROM pages WHERE url LIKE '%/cdn-cgi/%'") == 0
    # gizli/x (sitemap) ve gizli/y (bağlantı) robots engeli; kayip, eski-gsc ve bozuk sitemap'teki adres 404
    assert stats["excluded"] == 2 and stats["removed"] == 3 and stats["error"] == 1 and stats["redirect"] == 1
    assert site.requests.count("/yeni") == 1 and "/sitemap.xml" in site.requests
    assert page(svc, pid, "/gizli/x")["excluded_reason"] == "robots.txt engeli"
    a = page(svc, pid, "/blog/a")
    assert a["state"] == "ok" and a["page_type"] == "blog_article" and a["in_sitemap"] == 1
    assert page(svc, pid, "/hakkimizda")["sources_json"] == '["link"]'   # sitemap'te yok: bağlantıyla bulundu
    assert page(svc, pid, "/eski")["state"] == "redirect" and page(svc, pid, "/yeni")["state"] == "ok"
    assert page(svc, pid, "/eski-gsc")["in_gsc"] == 1 and page(svc, pid, "/blog/b")["in_gsc"] == 1
    assert page(svc, pid, "/hata")["last_status"] == 500 and page(svc, pid, "/kayip")["state"] == "removed"
    snap = svc.db.one("SELECT * FROM page_snapshots WHERE id=?", (a["current_snapshot_id"],))
    fields = json.loads(snap["fields_json"])
    assert fields["title"] == "Umre Rehberi" and fields["h1"] == ["Umre Rehberi"]
    assert svc.db.scalar("SELECT count(*) FROM page_changes") == 0          # ilk tarama = temel çizgi
    # bağlantı grafiği, görseller, sitemap ve robots kayıtları
    home = page(svc, pid, "/")
    assert svc.db.scalar("SELECT count(*) FROM links WHERE source_page_id=? AND internal=1", (home["id"],)) >= 3
    assert page(svc, pid, "/hakkimizda")["inlinks"] >= 1
    assert svc.db.scalar("SELECT count(*) FROM images WHERE project_id=?", (pid,)) >= 3
    sm2 = svc.db.one("SELECT * FROM sitemaps WHERE url=?", (f"{BASE}/sitemap-2.xml",))
    errs = json.loads(sm2["errors_json"])
    assert errs[0]["line"] == 4 and "&" in errs[0]["message_tr"] and sm2["url_count"] == 4
    assert svc.db.one("SELECT kind FROM sitemaps WHERE url=?", (f"{BASE}/sitemap_index.xml",))["kind"] == "index"
    assert svc.db.scalar("SELECT count(*) FROM robots_snapshots WHERE project_id=?", (pid,)) == 1
    # alarm: bozuk sitemap (satır/sütunla), tekil
    alerts = SiteAlerts(svc).list(project_id=pid)
    assert [a["kind"] for a in alerts] == ["sitemap_invalid"] and "satır 4" in alerts[0]["detail_tr"]
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='site.alert'") == 1
    # ham HTML ve ana metin sıkıştırılmış dosya olarak saklandı
    blob = snap["html_blob"]
    assert blob and (svc.paths.blobs / "html" / blob[:2] / f"{blob}.zst").is_file()


def test_second_crawl_detects_real_changes_only(svc: Services, gsc_known: None) -> None:
    pid = make_project(svc)
    crawl(svc, Site(), pid)
    site = Site(build="b2")  # yeni derleme kimliği: gürültü
    html = {"content-type": "text/html; charset=utf-8"}
    site.pages["/blog/a"] = (200, html, article("Umre Rehberi 2027", "Umre için hazırlık adımları " * 20,
                                                build="b2").encode())
    site.pages["/blog/b"] = (404, html, b"yok")
    site.pages["/kayip"] = (200, html, article("Geri geldi", "Yeniden yayında " * 10, build="b2").encode())
    result = crawl(svc, site, pid)
    stats = result["projects"][str(pid)]["stats"]
    changes = {r["url"].removeprefix(BASE): r for r in svc.db.query(
        "SELECT c.*, p.url FROM page_changes c JOIN pages p ON p.id=c.page_id")}
    assert set(changes) == {"/blog/a", "/blog/b", "/kayip"}, changes.keys()
    fields_a = set(json.loads(changes["/blog/a"]["fields_json"]))   # şablonda başlık açıklama ve H1'de de geçiyor
    assert changes["/blog/a"]["kind"] == "changed" and {"title", "description", "h1"} <= fields_a
    assert changes["/blog/b"]["kind"] == "removed" and changes["/kayip"]["kind"] == "returned"
    assert stats["important_changes"] == 3
    # sahte değişiklik yok: derleme kimliği değişen diğer sayfalar için kayıt yok, anlık görüntü eklenmedi
    home = page(svc, pid, "/")
    assert svc.db.scalar("SELECT count(*) FROM page_snapshots WHERE page_id=?", (home["id"],)) == 1
    # dizindeki (GSC PASS) sayfa kayboldu → kritik alarm
    lost = [a for a in SiteAlerts(svc).list(project_id=pid) if a["kind"] == "indexed_lost"]
    assert lost and lost[0]["severity"] == "critical" and lost[0]["details"]["count"] == 1


def test_pages_run_and_not_modified(svc: Services, gsc_known: None) -> None:
    pid = make_project(svc)
    site = Site()
    site.pages["/blog/c"] = (200, {"content-type": "text/html", "etag": '"v1"'},
                             article("Vize", "Vize işlemleri " * 25).encode())
    crawl(svc, site, pid)
    assert page(svc, pid, "/blog/c")["etag"] == '"v1"'

    class NotModified(Site):
        def handler(self, request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/blog/c" and request.headers.get("if-none-match") == '"v1"':
                self.requests.append("/blog/c (304)")
                return httpx2.Response(304)
            return super().handler(request)

    site2 = NotModified()
    result = crawl(svc, site2, pid, kind="pages", urls={pid: [f"{BASE}/blog/c", f"{BASE}/blog/a"]})
    assert "/blog/c (304)" in site2.requests
    assert set(site2.requests) == {"/robots.txt", "/blog/c (304)", "/blog/a"}   # yalnızca istenenler
    assert result["projects"][str(pid)]["stats"]["not_modified"] == 1


def test_missing_html_blob_is_restored_without_change(svc: Services, gsc_known: None) -> None:
    """Taşınan veride görüntülerin HTML dosyası yoktur: değişmeyen sayfa 304 istemeden yeniden saklanır."""
    pid = make_project(svc)
    site = Site()
    site.pages["/blog/c"] = (200, {"content-type": "text/html", "etag": '"v1"'},
                             article("Vize", "Vize işlemleri " * 25).encode())
    crawl(svc, site, pid)
    for path in ("/", "/blog/c"):
        snap = svc.db.one("SELECT html_blob FROM page_snapshots WHERE id=?",
                          (page(svc, pid, path)["current_snapshot_id"],))
        (svc.paths.blobs / "html" / snap["html_blob"][:2] / f"{snap['html_blob']}.zst").unlink()

    class Conditional(Site):
        def handler(self, request: httpx2.Request) -> httpx2.Response:
            if request.headers.get("if-none-match"):
                self.requests.append(f"{request.url.path} (304)")
                return httpx2.Response(304)
            return super().handler(request)

    site2 = Conditional()
    site2.pages["/blog/c"] = site.pages["/blog/c"]
    crawl(svc, site2, pid, kind="pages", urls={pid: [f"{BASE}/", f"{BASE}/blog/c", f"{BASE}/blog/a"]})
    assert "/blog/c (304)" not in site2.requests
    assert svc.db.scalar("SELECT count(*) FROM page_changes") == 0
    for path, snaps in (("/", 2), ("/blog/c", 2), ("/blog/a", 1)):
        row = page(svc, pid, path)
        assert svc.db.scalar("SELECT count(*) FROM page_snapshots WHERE page_id=?", (row["id"],)) == snaps, path
        snap = svc.db.one("SELECT html_blob FROM page_snapshots WHERE id=?", (row["current_snapshot_id"],))
        assert (svc.paths.blobs / "html" / snap["html_blob"][:2] / f"{snap['html_blob']}.zst").is_file(), path


def test_bot_challenge_stops_without_fake_findings(svc: Services, gsc_known: None) -> None:
    pid = make_project(svc)
    crawl(svc, Site(), pid)

    class Challenged(Site):
        def handler(self, request: httpx2.Request) -> httpx2.Response:
            if request.url.path in ("/robots.txt",) or "sitemap" in request.url.path:
                return super().handler(request)
            self.requests.append(request.url.path)
            return httpx2.Response(403, headers={"server": "cloudflare", "content-type": "text/html"},
                                   content=b"<title>Just a moment...</title><div id=challenge-platform></div>")

    site = Challenged()
    result = crawl(svc, site, pid)
    info = result["projects"][str(pid)]
    # concurrency=2 ile eşik aşıldığı anda zaten işlenmekte olan bir istek daha "blocked"
    # dönebilir (gerçek bir yarış değil, paralelliğin doğal sonucu): üst sınır concurrency-1 kadar fazla.
    blocked = info["stats"]["blocked"]
    assert CHALLENGES_TO_STOP <= blocked <= CHALLENGES_TO_STOP + 1 and "Bot koruması" in info["stopped_reason"]
    assert svc.db.scalar("SELECT count(*) FROM page_changes") == 0
    assert page(svc, pid, "/blog/a")["state"] == "ok"   # engel sayfası "kaldırıldı" sayılmaz
    assert any(a["kind"] == "bot_challenge" for a in SiteAlerts(svc).list(project_id=pid))


def test_circuit_breaker_stops_on_server_errors(svc: Services, gsc_known: None,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(polite, "PAUSE_FIRST_S", 0)
    pid = make_project(svc)

    class Failing(Site):
        def handler(self, request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/robots.txt" or "sitemap" in request.url.path:
                return super().handler(request)
            self.requests.append(request.url.path)
            return httpx2.Response(503, headers={"content-type": "text/html"}, content=b"bakim")

    site = Failing()
    result = crawl(svc, site, pid)
    assert result["status"] == "stopped"
    server = result["servers"]["10.0.0.1"]
    assert server["stopped"] and server["trips"] == 3 and "5xx" in server["events"][0]["reason_tr"]
    pages_requested = [r for r in site.requests if not r.startswith("/robots") and "sitemap" not in r]
    assert len(pages_requested) <= 10   # devre kesici erken durdurdu


def test_budget_spacing_and_breaker_unit() -> None:
    clock = {"t": 0.0}
    b = Budgets(concurrency=2, min_interval_ms=1000, clock=lambda: clock["t"])
    import threading

    stop = threading.Event()
    assert b.acquire("s", stop)
    slot = b.server("s").gate.next_slot
    assert slot == 1.0                     # sonraki istek en erken 1 sn sonra
    b.release("s", 200, 100)
    for _ in range(10):
        b.server("s").gate.next_slot = clock["t"]
        assert b.acquire("s", stop)
        b.release("s", 200, 100)
    assert b.server("s").baseline_ms == 100
    reason = None
    slow = 0
    while reason is None and slow < 5:
        b.server("s").gate.next_slot = clock["t"]
        assert b.acquire("s", stop)
        reason = b.release("s", 200, 2500)
        slow += 1
    # son 5 yanıtın ortancası yavaşladığında (3 yavaş yanıt) devre kesici mola verir
    assert slow == 3 and reason and "yanıt süresi" in reason and b.server("s").paused_until == 300.0
    clock["t"] = 400.0                     # mola bitti
    assert b.acquire("s", stop)
    assert "429" in (b.release("s", 429, 10) or "")
    assert b.server("s").trips == 2 and b.server("s").paused_until == 1000.0   # ikinci mola: 10 dk


def _warm(b: Budgets, key: str, ms: int = 100) -> None:
    for _ in range(10):
        b.server(key).gate.take(b.concurrency)
        b.release(key, 200, ms)


def _slow_until_trip(b: Budgets, key: str) -> str:
    reason = None
    while reason is None:
        b.server(key).gate.take(b.concurrency)
        reason = b.release(key, 200, 2500)
    return reason


def test_breaker_shared_slowness_is_not_counted() -> None:
    """Gece taramasında iki sunucu aynı dakikada 'yavaşladı' → sebep tarayıcının kendi yükü; mola verilir,
    durdurma sayacına eklenmez. Tek sunucuda kalan yavaşlık eskisi gibi sayılır ve 3. kez durdurur."""
    clock = {"t": 0.0}
    b = Budgets(concurrency=2, min_interval_ms=0, clock=lambda: clock["t"], wall=lambda: 0.0)
    _warm(b, "a")
    _warm(b, "b")
    assert _slow_until_trip(b, "a")
    assert b.server("a").trips == 1               # yalnız a yavaş: sayıldı
    clock["t"] = 30.0
    assert _slow_until_trip(b, "b")               # b de 30 sn sonra yavaşladı → ortak yavaşlık
    sa, sb = b.server("a"), b.server("b")
    assert sb.trips == 0 and sb.shared_pauses == 1 and sb.paused_until == 330.0
    assert sa.trips == 0 and sa.shared_pauses == 1   # a'nın sayılmış tetiklenmesi geri alındı
    assert "durdurma sayacına eklenmedi" in sb.events[-1]["action_tr"]
    assert b.stats()["b"]["shared_pauses"] == 1
    for _ in range(5):                            # her seferinde ortak yavaşlık: hiç durmaz
        clock["t"] += 400.0
        _slow_until_trip(b, "a")
        _slow_until_trip(b, "b")
    assert not sa.stopped and not sb.stopped and sa.trips + sb.trips <= 1


def test_breaker_isolated_and_errors_still_count() -> None:
    clock = {"t": 0.0}
    b = Budgets(concurrency=2, min_interval_ms=0, clock=lambda: clock["t"], wall=lambda: 0.0)
    _warm(b, "a")
    _warm(b, "b")
    clock["t"] = 100.0                            # b etkin değil (son yanıtı 60 sn'den eski) → karşılaştırılmaz
    for _ in range(3):
        _slow_until_trip(b, "a")
        clock["t"] += 2000.0
    assert b.server("a").stopped and b.server("a").trips == 3 and b.server("a").shared_pauses == 0
    # 5xx her zaman sayılır, b az önce yavaşlamış olsa bile
    _warm(b, "c")
    _slow_until_trip(b, "c")
    b.server("b").gate.take(b.concurrency)
    b.release("b", 200, 100)
    for _ in range(3):
        b.server("b").gate.take(b.concurrency)
        reason = b.release("b", 503, 100)
    assert reason and "5xx" in reason and b.server("b").trips == 1


def test_reserved_cloudflare_path_is_excluded_not_broken(svc: Services, gsc_known: None) -> None:
    """Eski sürümün envantere aldığı /cdn-cgi/ sayfası istek atılmadan dışarıda bırakılır, kırık bağlantı sayılmaz."""
    pid = make_project(svc)
    crawl(svc, Site(), pid)
    url = f"{BASE}/cdn-cgi/l/email-protection"
    home = page(svc, pid, "/")
    with svc.db.tx() as c:
        c.execute("INSERT INTO pages(project_id, url, path, state, last_status, sources_json, first_seen_at,"
                  " last_seen_at) VALUES (?, ?, '/cdn-cgi/l/email-protection', 'removed', 404, '[\"link\"]',"
                  " '2026-10-01T00:00:00Z', '2026-10-01T00:00:00Z')", (pid, url))
        target = c.execute("SELECT id FROM pages WHERE url=?", (url,)).fetchone()[0]
        c.execute("UPDATE links SET target_page_id=? WHERE source_page_id=? AND target_url=?",
                  (target, home["id"], url))
    site = Site()
    result = crawl(svc, site, pid)
    assert "/cdn-cgi/l/email-protection" not in site.requests
    row = page(svc, pid, "/cdn-cgi/l/email-protection")
    assert row["state"] == "excluded" and row["last_status"] is None and "cdn-cgi" in row["excluded_reason"]
    assert result["projects"][str(pid)]["stats"]["broken_links"] == 0


def test_unchanged_pages_do_not_rewrite_link_graph(svc: Services, gsc_known: None) -> None:
    """Değişmeyen sayfanın bağlantı/görsel kayıtları her taramada silinip yazılmaz; değişen sayfanınki güncellenir."""
    pid = make_project(svc)
    crawl(svc, Site(), pid)
    home, blog_a = page(svc, pid, "/"), page(svc, pid, "/blog/a")

    def ids(page_id: int) -> list[int]:
        return [r["id"] for r in svc.db.query("SELECT id FROM links WHERE source_page_id=? ORDER BY id", (page_id,))]

    home_links, a_links = ids(home["id"]), ids(blog_a["id"])
    assert home_links and a_links
    hak = page(svc, pid, "/hakkimizda")
    assert svc.db.scalar("SELECT count(*) FROM links WHERE target_page_id=?", (hak["id"],)) >= 1   # hedef bağlandı
    site = Site(build="b2")   # derleme kimliği değişti, bağlantılar aynı
    html = {"content-type": "text/html; charset=utf-8"}
    site.pages["/blog/a"] = (200, html, article("Umre Rehberi", "Umre için hazırlık adımları " * 20, build="b2",
                                                links='<a href="/blog/c">Vize rehberi</a>').encode())
    crawl(svc, site, pid)
    assert ids(home["id"]) == home_links                       # yeniden yazılmadı
    assert ids(blog_a["id"]) != a_links                        # yeni bağlantı eklendi → yeniden yazıldı
    new_target = svc.db.one("SELECT target_page_id FROM links WHERE source_page_id=? AND target_url=?",
                            (blog_a["id"], f"{BASE}/blog/c"))
    assert new_target["target_page_id"] == page(svc, pid, "/blog/c")["id"]
    seen = svc.db.scalar("SELECT min(last_seen_at) FROM images WHERE project_id=?", (pid,))
    assert seen >= svc.db.scalar("SELECT max(started_at) FROM crawl_runs")   # görseller bu taramada görüldü


def test_pages_run_does_not_resolve_sitemap_alert(svc: Services, gsc_known: None) -> None:
    """Sayfa kontrolü sitemap okumaz: tam taramanın açtığı sitemap alarmı sahte "düzeldi" ile kapanmamalı."""
    pid = make_project(svc)
    crawl(svc, Site(), pid)
    assert any(a["kind"] == "sitemap_invalid" for a in SiteAlerts(svc).list(project_id=pid))
    result = crawl(svc, Site(), pid, kind="pages", urls={pid: [f"{BASE}/blog/a"]})
    assert result["status"] == "completed"
    assert any(a["kind"] == "sitemap_invalid" for a in SiteAlerts(svc).list(project_id=pid))
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='site.alert.resolved'") == 0


def test_projects_on_same_server_are_interleaved(svc: Services, gsc_known: None) -> None:
    """Aynı sunucudaki iki proje sırayla değil dönüşümlü taranır (büyük site hep sona kalmasın)."""
    a = make_project(svc)
    b = int(svc.projects.create({"name": "İkinci Site", "primary_domain": "www.ikinci.test",
                                 "server_ref": "10.0.0.1"})["id"])
    site = Site()
    html = {"content-type": "text/html; charset=utf-8"}
    second = {"/": article("İkinci", "İkinci site " * 10), "/s1": article("S1", "Bir " * 20),
              "/s2": article("S2", "İki " * 20), "/s3": article("S3", "Üç " * 20)}
    b_sitemap = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                 + "".join(f"<url><loc>https://www.ikinci.test{u}</loc></url>" for u in second) + "</urlset>")
    order: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if request.url.host == "www.ikinci.test":
            if path == "/sitemap.xml":
                return httpx2.Response(200, headers={"content-type": "application/xml"}, content=b_sitemap.encode())
            if path in second:
                order.append(f"B{path}")
                return httpx2.Response(200, headers=html, content=second[path].encode())
            return httpx2.Response(404, headers=html, content=b"yok")
        response = site.handler(request)
        if not path.endswith((".xml", ".txt")):
            order.append(f"A{path}")
        return response

    run = CrawlRun(svc, kind="full", project_ids=[a, b], reason_tr="test",
                   client=httpx2.Client(transport=httpx2.MockTransport(handler)),
                   trusted_hosts=frozenset({HOST, "www.ikinci.test"}))
    run.budgets = Budgets(concurrency=1, min_interval_ms=0)
    result = run.run()
    assert result["status"] == "completed"
    assert order[:2] == ["A/", "B/"], order[:8]                 # iki ana sayfa önce, sonra dönüşümlü
    b_pages = [i for i, x in enumerate(order) if x.startswith("B")]
    assert len(b_pages) == 4 and b_pages[-1] <= 8, order        # B, A'nın tüm tohumlarını (12 sayfa) beklemedi
