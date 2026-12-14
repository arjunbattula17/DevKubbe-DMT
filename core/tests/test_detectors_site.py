# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Site verisi gerektiren dedektörler: indexable, in_sitemap, http_header, hreflang_valid, image_props,
gsc_metric_threshold, robots_ai_access — parametre doğrulama, sonuçlar, site verisinin veritabanından tarama başına
bir kez yüklenmesi, bulgu motorunun bağlamı doldurması ve bulgu taramasının ağa çıkmaması."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx2
import pytest

from pcc.crawl.blobstore import BlobStore
from pcc.crawl.fetcher import FetchResult
from pcc.findings import engine as findings_engine
from pcc.rules import sitedata
from pcc.rules.engine import run_spec
from pcc.rules.fetch import LiveFetcher, StubFetcher
from pcc.rules.model import (
    ERROR,
    TEST_NOW,
    Context,
    GscData,
    GscMetrics,
    GscWindow,
    HttpInfo,
    ImageProps,
    RobotsTxt,
)
from pcc.rules.page import Page
from pcc.services import Services
from pcc.strategy.pagetypes import DEFAULT_SLOTS
from pcc.strategy.schema import StrategyValidationError, parse
from pcc.timeutil import now_iso

HOST = "ornek.test"
ROBOTS = "User-agent: *\nDisallow: /taslak/\n"


def _url(path: str) -> str:
    return f"https://{HOST}{path}"


# --- parametre doğrulama --------------------------------------------------------------------------
@pytest.mark.parametrize(("detector", "fragment"), [
    ("{type: indexable, params: {user_agent: 'Google bot'}}", "tarayıcı adı geçersiz"),
    ("{type: in_sitemap, params: {fazla: 1}}", "bilinmeyen alan"),
    ("{type: http_header, params: {name: X-Powered-By, present: false, equals: PHP}}", "'present: false' iken"),
    ("{type: http_header, params: {name: 'X Bad'}}", "başlık adı geçersiz"),
    ("{type: hreflang_valid, params: {x_default: bazen}}", "geçersiz değer 'bazen'"),
    ("{type: image_props, params: {}}", "en az bir koşul verilmeli"),
    ("{type: image_props, params: {formats: [bmpx]}}", "bilinmeyen görsel biçimi"),
    ("{type: gsc_metric_threshold, params: {metric: clicks}}", "'min' ya da 'max'"),
    ("{type: gsc_metric_threshold, params: {metric: ctr, min: 2}}", "ctr oran olarak yazılır"),
    ("{type: gsc_metric_threshold, params: {metric: clicks, min: 1, days: 600}}", "en fazla 480"),
    ("{type: robots_ai_access, params: {block: ['*']}}", "'*' kullanılamaz"),
    ("{type: robots_ai_access, params: {allow: [GPTBot], block: [gptbot]}}", "hem 'allow' hem 'block'"),
])
def test_parametreler_turkce_dogrulanir(detector: str, fragment: str) -> None:
    text = ("schema: pcc.strategy/v1\nkey: deneme\nname: Deneme\nversion: 1.0.0\nrules:\n"
            f"  - id: DEN-001\n    name: Deneme kuralı\n    detector: {detector}\n")
    with pytest.raises(StrategyValidationError) as exc:
        parse(text, "yaml")
    assert fragment in " | ".join(e["message"] for e in exc.value.errors)


@pytest.mark.parametrize(("site", "fragment"), [
    ("{sitemap: x}", "adres listesi olmalı"),
    ("{robotlar: {}}", "bilinmeyen alan 'robotlar'"),
    ("{gsc: {last_date: dun}}", "tarih olmalı"),
    ("{peers: {'https://a.com/x': {status: 500}}}", "2xx, 3xx ya da 4xx"),
    ("{images: {'/x.webp': {}}}", "tam adres olmalı"),
])
def test_test_orneginin_site_alani_dogrulanir(site: str, fragment: str) -> None:
    text = ("schema: pcc.strategy/v1\nkey: deneme\nname: Deneme\nversion: 1.0.0\nrules:\n"
            "  - id: DEN-001\n    name: Deneme kuralı\n    detector: {type: in_sitemap}\n"
            f"    tests: [{{kind: GOOD, html: x, expect: PASS, site: {site}}}]\n")
    with pytest.raises(StrategyValidationError) as exc:
        parse(text, "yaml")
    assert fragment in exc.value.errors[0]["message"]


# --- dedektör sonuçları (bağlam doğrudan kurulur) ---------------------------------------------------
def _ctx(url: str = "https://ornek.com/tr/umre", **kw: Any) -> Context:
    return Context(page_url=url, slots=dict(DEFAULT_SLOTS), now=TEST_NOW, **kw)


def _run(dtype: str, params: dict[str, Any], html: str, ctx: Context) -> tuple[str, str | None]:
    out = run_spec({"type": dtype, "params": params}, Page(html, ctx.page_url), ctx)
    return out.status, out.reason


def test_kayitli_basliklar_disindaki_basliklar_bilinmiyor_sayilir() -> None:
    snap = {"status": 200, "fields_json": json.dumps({"x_robots": None}),
            "redirects_json": json.dumps([[301, "https://ornek.com/a"]])}
    http = findings_engine.snapshot_http(snap, "https://ornek.com/b")
    assert http.header_scope == frozenset({"x-robots-tag"}) and http.headers == {}
    assert http.redirects == ((301, "https://ornek.com/a"),)
    ctx = _ctx("https://ornek.com/b", http=http)
    assert _run("http_header", {"name": "X-Robots-Tag", "present": False}, "<title>T</title>", ctx) == ("PASS", None)
    assert _run("http_header", {"name": "Cache-Control"}, "<title>T</title>", ctx) == ("SKIPPED", "header_unknown")
    old = findings_engine.snapshot_http({"status": 200, "fields_json": "{}", "redirects_json": "[]"},
                                        "https://ornek.com/b")
    assert old.header_scope == frozenset()  # eski çıkarıcı: X-Robots-Tag de bilinmiyor
    ctx = _ctx("https://ornek.com/b", http=old, robots={"ornek.com": RobotsTxt(404)})
    assert _run("indexable", {}, "<title>T</title>", ctx) == ("SKIPPED", "header_unknown")
    noindex = findings_engine.snapshot_http({"status": 200, "fields_json": json.dumps({"x_robots": "noindex"})}, "u")
    assert noindex.headers == {"x-robots-tag": "noindex"}


def test_tarama_kaydi_canli_robotstan_once_gelir() -> None:
    fetcher = StubFetcher({"https://ornek.com/robots.txt": {"status": 200, "body": "User-agent: *\nAllow: /\n"}})
    ctx = _ctx("https://ornek.com/taslak/a", http=HttpInfo(200, "https://ornek.com/taslak/a"), fetcher=fetcher,
               robots={"ornek.com": RobotsTxt(200, ROBOTS)})
    assert _run("indexable", {}, "<title>T</title>", ctx) == ("FAIL", "robots_blocked")
    ctx.robots = {}
    assert _run("indexable", {}, "<title>T</title>", ctx) == ("PASS", None)  # canlı robots.txt izin veriyor


def test_gorsel_canli_olcum_siniri_asilirsa_atlandi() -> None:
    calls: list[str] = []

    class Counting(StubFetcher):
        def resource(self, url: str, *, want_image: bool = False) -> Any:
            calls.append(url)
            return super().resource(url, want_image=want_image)

    imgs = "".join(f'<img src="/g/{i}.webp" alt="g">' for i in range(25))
    mocks = {f"https://ornek.com/g/{i}.webp": {"status": 200, "content_type": "image/webp", "width": 900,
                                               "height": 500, "size": 1000} for i in range(25)}
    ctx = _ctx(fetcher=Counting(mocks))
    assert _run("image_props", {"formats": ["webp"]}, f"<article>{imgs}</article>", ctx) == ("SKIPPED",
                                                                                            "images_unknown")
    assert len(calls) == 20
    ctx = _ctx(fetcher=Counting(mocks), images={})  # kayıt boş, ağ açık → canlı ölçülür
    assert _run("image_props", {"formats": ["webp"]}, '<article><img src="/g/1.webp"></article>', ctx)[0] == "PASS"
    ctx = _ctx(images={"https://ornek.com/g/1.webp": ImageProps("webp", 900, 500, 1000, 503)})
    assert _run("image_props", {"formats": ["webp"]}, '<article><img src="/g/1.webp"></article>', ctx) == (
        "SKIPPED", "images_unknown")  # geçici sunucu hatası kırık sayılmaz


def test_gsc_verisi_bagliamin_saatine_gore_bayatlar() -> None:
    window = GscWindow(28, "2026-05-02", "2026-05-29", {"https://ornek.com/tr/umre": GscMetrics(9, 300, 4.5)})
    gsc = GscData("sc-domain:ornek.com", "2026-01-01", "2026-05-29", {28: window})
    ctx = _ctx(gsc=gsc)
    assert _run("gsc_metric_threshold", {"metric": "clicks", "min": 5}, "<title>T</title>", ctx) == ("PASS", None)
    ctx.now = TEST_NOW + timedelta(days=30)
    assert _run("gsc_metric_threshold", {"metric": "clicks", "min": 5}, "<title>T</title>", ctx) == (
        "SKIPPED", "gsc_stale")


def test_site_verisi_ihtiyaci_kurallardan_cikarilir() -> None:
    rules = [
        {"id": "A-001", "detector": {"type": "composite", "params": {"all": [
            {"type": "indexable"}, {"type": "gsc_metric_threshold", "params": {"metric": "clicks", "min": 1}}]}}},
        {"id": "A-002", "detector": {"type": "gsc_metric_threshold", "params": {"metric": "ctr", "min": 0.01,
                                                                                "days": 90}}},
        {"id": "A-003", "enabled": False, "detector": {"type": "image_props", "params": {"formats": ["webp"]}}},
        {"id": "A-004", "detector": {"type": "text_length", "params": {"source": "title"}}},
    ]
    needs = sitedata.needs_for(rules)
    assert needs.robots and not needs.sitemap and not needs.images and not needs.hreflang
    assert needs.gsc_days == frozenset({28, 90})
    assert not sitedata.needs_for(rules[3:]).any


# --- veritabanından site verisi -------------------------------------------------------------------
def _project(svc: Services) -> int:
    return svc.projects.create({"name": "Site Verisi", "primary_domain": HOST})["id"]


def _page(svc: Services, pid: int, path: str, html: str | None, *, fields: dict[str, Any] | None = None,
          state: str = "ok", status: int = 200, in_sitemap: int = 0) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        page_id = int(c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at, last_checked_at,"
            " last_status, in_sitemap) VALUES (?, ?, ?, 'blog_article', ?, ?, ?, ?, ?, ?)",
            (pid, _url(path), path, state, now, now, now, status, in_sitemap)).lastrowid)
        if html is not None:
            key = BlobStore(svc.paths.blobs).put("html", html.encode("utf-8"))
            snap = c.execute(
                "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
                " valid, fields_json, hashes_json, html_blob, extractor_version)"
                " VALUES (?, ?, ?, ?, 'text/html', ?, 10, 1, ?, '{}', ?, 'test')",
                (page_id, now, status, _url(path), len(html), json.dumps(fields or {}, ensure_ascii=False), key))
            c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap.lastrowid, page_id))
    return page_id


def _hreflang_html(own: str, other: str, *, x_default: bool, image: str) -> str:
    links = (f'<link rel="alternate" hreflang="{own}" href="{_url("/" + own + "/umre")}">'
             f'<link rel="alternate" hreflang="{other}" href="{_url("/" + other + "/umre")}">')
    if x_default:
        links += f'<link rel="alternate" hreflang="x-default" href="{_url("/" + own + "/umre")}">'
    return (f'<!doctype html><html lang="{own}"><head><title>Umre</title>{links}</head>'
            f'<body><article><h1>Umre</h1><img src="{image}" alt="Kapak" width="800" height="450"></article>'
            "</body></html>")


def _gsc_day(svc: Services, pid: int, prop: str, day: date, page: str, clicks: int, impressions: int,
             position: float) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO gsc_page_daily(project_id, property, date, page, clicks, impressions, ctr, position,"
                  " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)",
                  (pid, prop, day.isoformat(), page, clicks, impressions, position, now, now))


def _site(svc: Services) -> tuple[int, date]:
    """Bir proje: robots.txt kaydı, okunmuş sitemap, ölçülmüş görseller, Search Console verisi, iki dilli sayfalar."""
    pid = _project(svc)
    now = now_iso()
    last = datetime.now(UTC).date() - timedelta(days=3)
    tr_fields = {"x_robots": None, "hreflang": [["tr", _url("/tr/umre")], ["ar", _url("/ar/umre")],
                                                 ["x-default", _url("/tr/umre")]]}
    ar_fields = {"x_robots": "noindex", "hreflang": [["ar", _url("/ar/umre")], ["tr", _url("/tr/umre")]]}
    _page(svc, pid, "/tr/umre", _hreflang_html("tr", "ar", x_default=True, image="/img/a.webp"), fields=tr_fields,
          in_sitemap=1)
    _page(svc, pid, "/ar/umre", _hreflang_html("ar", "tr", x_default=False, image="/img/b.jpg"), fields=ar_fields)
    _page(svc, pid, "/taslak/yazi", "<!doctype html><title>Taslak</title><article><p>Taslak</p></article>")
    _page(svc, pid, "/eski", None, state="redirect", status=301)
    _page(svc, pid, "/silinen", None, state="removed", status=404)
    _page(svc, pid, "/hatali", None, state="error", status=503)
    with svc.db.tx() as c:
        c.execute("INSERT INTO robots_snapshots(project_id, host, fetched_at, status, body) VALUES (?, ?, ?, 200, ?)",
                  (pid, HOST, now, "User-agent: *\nDisallow: /\n"))
        c.execute("INSERT INTO robots_snapshots(project_id, host, fetched_at, status, body) VALUES (?, ?, ?, 200, ?)",
                  (pid, HOST.upper(), now, ROBOTS))  # en son kayıt geçerli (alan adı büyük/küçük harf farkı yok)
        c.execute("INSERT INTO sitemaps(project_id, url, kind, source, fetched_at, status, url_count)"
                  " VALUES (?, ?, 'urlset', 'robots', ?, 200, 1)", (pid, _url("/sitemap.xml"), now))
        for url, fmt, w, size in ((_url("/img/a.webp"), "webp", 1200, 50000), (_url("/img/b.jpg"), "JPEG", 1200,
                                                                                  90000)):
            c.execute("INSERT INTO images(project_id, url, first_seen_at, last_seen_at, format, width, height, bytes,"
                      " last_fetched_at, last_status) VALUES (?, ?, ?, ?, ?, ?, 675, ?, ?, 200)",
                      (pid, url, now, now, fmt, w, size, now))
        c.execute("INSERT INTO images(project_id, url, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?)",
                  (pid, _url("/img/olculmedi.png"), now, now))
        c.execute("INSERT INTO project_connections(project_id, kind, config_json, created_at, updated_at)"
                  " VALUES (?, 'gsc', ?, ?, ?)", (pid, json.dumps({"property": "sc-domain:ornek.test"}), now, now))
    prop = "sc-domain:ornek.test"
    _gsc_day(svc, pid, prop, last, _url("/tr/umre"), 5, 100, 4.0)
    _gsc_day(svc, pid, prop, last - timedelta(days=27), _url("/tr/umre?utm_source=x"), 3, 300, 8.0)
    _gsc_day(svc, pid, prop, last - timedelta(days=28), _url("/tr/umre"), 50, 1000, 1.0)   # 28 günün dışında
    _gsc_day(svc, pid, "https://baska.test/", last, _url("/tr/umre"), 99, 999, 1.0)        # başka mülk
    _gsc_day(svc, pid, prop, last, _url("/ar/umre"), 1, 40, 12.0)
    return pid, last


ALL = sitedata.Needs(robots=True, sitemap=True, images=True, hreflang=True, gsc_days=frozenset({7, 28}))


def test_site_verisi_veritabanindan_yuklenir(svc: Services) -> None:
    pid, last = _site(svc)
    site = sitedata.load(svc.db, pid, ALL)
    assert set(site.robots) == {HOST} and site.robots[HOST].body == ROBOTS and site.robots[HOST].status == 200
    assert site.sitemap_urls == frozenset({_url("/tr/umre")})
    assert site.images is not None and set(site.images) == {_url("/img/a.webp"), _url("/img/b.jpg")}
    assert site.images[_url("/img/b.jpg")] == ImageProps("jpeg", 1200, 675, 90000, 200)
    gsc = site.gsc
    assert gsc is not None and gsc.property == "sc-domain:ornek.test" and gsc.last_date == last.isoformat()
    m28 = gsc.windows[28].pages[_url("/tr/umre")]
    assert (m28.clicks, m28.impressions, m28.position) == (8, 400, 7.0)   # utm'li adres aynı sayfa; konum ağırlıklı
    m7 = gsc.windows[7].pages[_url("/tr/umre")]
    assert (m7.clicks, m7.impressions, m7.position) == (5, 100, 4.0)
    peers = site.peers or {}
    assert peers[_url("/ar/umre")].state == "ok" and ("tr", _url("/tr/umre")) in peers[_url("/ar/umre")].hreflang
    assert peers[_url("/eski")].state == "redirect" and peers[_url("/silinen")].status == 404
    assert _url("/hatali") not in peers and _url("/taslak/yazi") not in peers   # bilinmiyor: listede yok


def test_okunmus_sitemap_yoksa_sitemap_verisi_bilinmiyor(svc: Services) -> None:
    pid = _project(svc)
    _page(svc, pid, "/a", "<title>A</title>", in_sitemap=1)
    site = sitedata.load(svc.db, pid, ALL)
    assert site.sitemap_urls is None and site.images is None and site.gsc is None and site.robots == {}


# --- bulgu motoru -----------------------------------------------------------------------------------
_STRATEGY = """
schema: pcc.strategy/v1
key: site-verisi
name: Site Verisi Denemesi
version: 1.0.0
rules:
  - {id: SIT-001, name: Dizine eklenebilir, detector: {type: indexable}}
  - {id: SIT-002, name: Sitemap'te, detector: {type: in_sitemap}}
  - id: SIT-003
    name: X-Robots-Tag noindex yok
    detector: {type: http_header, params: {name: X-Robots-Tag, present: false}}
  - {id: SIT-004, name: Cache-Control var, detector: {type: http_header, params: {name: Cache-Control}}}
  - {id: SIT-005, name: hreflang, detector: {type: hreflang_valid}}
  - {id: SIT-006, name: WebP görsel, detector: {type: image_props, params: {formats: [webp]}}}
  - {id: SIT-007, name: Tıklama, detector: {type: gsc_metric_threshold, params: {metric: clicks, min: 5}}}
  - {id: SIT-008, name: GPTBot erişimi, detector: {type: robots_ai_access, params: {allow: [GPTBot]}}}
"""


def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("bulgu taraması ağa çıkmamalı")

    for name in ("text", "resource", "page"):
        monkeypatch.setattr(LiveFetcher, name, boom)
    monkeypatch.setattr(httpx2.Client, "send", boom)


def test_bulgu_taramasi_site_verisini_bir_kez_yukler_ve_aga_cikmaz(svc: Services,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    pid, _ = _site(svc)
    svc.strategies.import_text(_STRATEGY, "yaml")
    svc.strategies.activate("site-verisi", "1.0.0")
    svc.strategies.add_assignment("site-verisi", project_id=pid)
    _no_network(monkeypatch)
    loads: list[sitedata.Needs] = []
    real_load, real_eval = sitedata.load, findings_engine.evaluate_rules
    seen: dict[str, dict[str, tuple[str, str | None]]] = {}
    contexts: list[Context] = []

    def counting_load(db: Any, project_id: int, needs: sitedata.Needs) -> sitedata.SiteData:
        loads.append(needs)
        return real_load(db, project_id, needs)

    def recording_eval(rules: Any, page: Page, ctx: Context) -> Any:
        results = real_eval(rules, page, ctx)
        contexts.append(ctx)
        seen[ctx.page_url] = {r.rule_id: (r.status, r.outcome.reason) for r in results}
        return results

    monkeypatch.setattr(sitedata, "load", counting_load)
    monkeypatch.setattr(findings_engine, "evaluate_rules", recording_eval)
    svc.findings.run_project(pid)

    assert loads == [sitedata.Needs(robots=True, sitemap=True, images=True, hreflang=True, gsc_days=frozenset({28}))]
    assert len(contexts) == 3 and all(c.fetcher is None for c in contexts)
    assert all(r[0] != ERROR for page in seen.values() for r in page.values())
    tr, ar, draft = seen[_url("/tr/umre")], seen[_url("/ar/umre")], seen[_url("/taslak/yazi")]
    assert {k: v[0] for k, v in tr.items()} == {
        "SIT-001": "PASS", "SIT-002": "PASS", "SIT-003": "PASS", "SIT-004": "SKIPPED", "SIT-005": "PASS",
        "SIT-006": "PASS", "SIT-007": "PASS", "SIT-008": "PASS"}
    assert tr["SIT-004"][1] == "header_unknown"   # tarayıcı Cache-Control saklamaz: bilinmiyor
    assert ar["SIT-001"] == ("FAIL", "noindex") and ar["SIT-002"] == ("NOT_APPLICABLE", "not_indexable")
    assert ar["SIT-003"] == ("FAIL", "present") and ar["SIT-005"] == ("WARN", "no_x_default")
    assert ar["SIT-006"] == ("FAIL", "format") and ar["SIT-007"] == ("FAIL", "below_min")
    assert draft["SIT-001"] == ("FAIL", "robots_blocked") and draft["SIT-008"] == ("FAIL", "mismatch")
    assert draft["SIT-003"] == ("SKIPPED", "header_unknown")  # eski anlık görüntü: X-Robots-Tag kaydı yok
    assert draft["SIT-005"] == ("NOT_APPLICABLE", "none") and draft["SIT-006"] == ("NOT_APPLICABLE", "no_images")
    keys = {(f["rule_key"], f["page_id"]) for f in svc.db.query("SELECT * FROM findings WHERE project_id=?", (pid,))}
    assert ("SIT-001", svc.db.scalar("SELECT id FROM pages WHERE url=?", (_url("/ar/umre"),))) in keys


def test_laboratuvar_ag_kapaliyken_proje_kaydini_kullanir(svc: Services) -> None:
    pid, _ = _site(svc)
    rule = "{id: LAB-001, name: Sitemap, detector: {type: in_sitemap}}"
    r = svc.lab.run(source="html", html="<title>Umre</title>", page_url=_url("/tr/umre"), project_id=pid,
                    rule_text=rule, network=False)
    assert r["results"][0]["status"] == "PASS"
    rule = "{id: LAB-002, name: GPTBot, detector: {type: robots_ai_access, params: {allow: [GPTBot]}}}"
    r = svc.lab.run(source="html", html="<title>Taslak</title>", page_url=_url("/taslak/yazi"), project_id=pid,
                    rule_text=rule, network=False)
    assert r["results"][0]["status"] == "FAIL"   # tarama kaydındaki robots.txt /taslak/ yolunu engelliyor


def test_dogrulama_taze_basliklari_ve_kayitli_site_verisini_kullanir(svc: Services,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    pid, _ = _site(svc)
    svc.strategies.import_text(_STRATEGY, "yaml")
    svc.strategies.activate("site-verisi", "1.0.0")
    _no_network(monkeypatch)
    ids = {r["rule_key"]: r["id"] for r in svc.db.query(
        "SELECT r.rule_key, max(rv.id) AS id FROM rule_versions rv JOIN rules r ON r.id = rv.rule_id"
        " WHERE r.rule_key IN ('SIT-002', 'SIT-004') GROUP BY r.rule_key")}
    page = svc.db.one("SELECT * FROM pages WHERE url=?", (_url("/tr/umre"),))
    html = _hreflang_html("tr", "ar", x_default=True, image="/img/a.webp")
    fetch = FetchResult(_url("/tr/umre"), _url("/tr/umre"), 200, headers={"cache-control": "max-age=600"},
                        text=html, content_type="text/html")
    out = svc.verification._evaluate_page(pid, page, fetch, [{"rule_key": k, "rule_version_id": v}
                                                             for k, v in sorted(ids.items())])
    assert [(o["rule_key"], o["status"]) for o in out] == [("SIT-002", "PASS"), ("SIT-004", "PASS")]
