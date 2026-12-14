# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sitemap Merkezi: karşılaştırma, yapılacaklar listesi, önizlemeli tek tık gönderim ve yalnız-sitemap okuma.
Gerçek ağ yok: Google/Bing/Yandex httpx2.MockTransport, site sahte CrawlRun istemcisi."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import httpx2
import pytest

from pcc.crawl.polite import Budgets
from pcc.crawl.runner import CrawlRun
from pcc.indexing.service import IndexingError
from pcc.indexing.sitemaps import age_days, variant_key
from pcc.services import Services
from pcc.timeutil import iso, now_iso, utcnow
from test_crawl_run import BASE, HOST, Site
from test_crawl_run import make_project as make_crawl_project
from test_indexing import BING_KEY, connect_google, make_project, use_transport

ROOT = "https://ornek.com/sitemap.xml"
CHILD = "https://ornek.com/sitemap-yazilar.xml"


def own_sitemap(svc: Services, pid: int, url: str, *, status: int = 200, kind: str | None = "urlset",
                parent: int | None = None, source: str = "known", count: int = 0,
                errors: list[dict[str, Any]] | None = None) -> int:
    with svc.db.tx() as c:
        return int(c.execute(
            "INSERT INTO sitemaps(project_id, url, parent_id, kind, source, fetched_at, status, url_count, errors_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, url, parent, kind, source, now_iso(), status, count, json.dumps(errors or []))).lastrowid)


def robots(svc: Services, pid: int, sitemaps: list[str]) -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO robots_snapshots(project_id, host, fetched_at, status, body, sitemaps_json)"
                  " VALUES (?, 'ornek.com', ?, 200, 'x', ?)", (pid, now_iso(), json.dumps(sitemaps)))


def engine_sitemap(svc: Services, pid: int, engine: str, path: str, *, errors: int = 0, read_days: float | None = 1,
                   count: int | None = None) -> None:
    read = iso(utcnow() - timedelta(days=read_days)) if read_days is not None else None
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_sitemaps(project_id, engine, path, last_downloaded, errors, url_count,"
                  " fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (pid, engine, path, read, errors, count, now_iso()))


def engine_site(svc: Services, pid: int, engine: str, site: str, label: str | None = None) -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_sites(engine, site, project_id, credential_label, last_sync_at)"
                  " VALUES (?, ?, ?, ?, ?)", (engine, site, pid, label, now_iso()))


def site_with_index(svc: Services) -> int:
    pid = make_project(svc)
    root = own_sitemap(svc, pid, ROOT, kind="index")
    own_sitemap(svc, pid, CHILD, parent=root, source="index", count=40)
    robots(svc, pid, [ROOT])
    return pid


def codes(actions: list[dict[str, Any]], engine: str | None = None) -> set[str]:
    return {a["code"] for a in actions if engine is None or a["engine"] == engine}


# --- yardımcılar ---------------------------------------------------------------------------------------------


def test_variant_key_and_age() -> None:
    assert variant_key("http://www.Ornek.com/sitemap.xml") == variant_key("https://ornek.com/sitemap.xml")
    assert variant_key("https://ornek.com/a.xml") != variant_key("https://ornek.com/b.xml")
    assert age_days(None) is None and age_days("bozuk") is None
    assert 9 < (age_days((utcnow() - timedelta(days=10)).date().isoformat()) or 0) < 11
    assert age_days("2026-10-01T00:00:00.000+03:00") is not None


# --- karşılaştırma ve yapılacaklar -------------------------------------------------------------------------


def test_comparison_rows_and_actions(svc: Services) -> None:
    pid = site_with_index(svc)
    own_sitemap(svc, pid, "https://ornek.com/eski.xml", status=404, kind=None, source="engine")
    own_sitemap(svc, pid, "https://ornek.com/bozuk.xml", source="gsc",
                errors=[{"severity": "error", "message_tr": "Etiket kapanmamış", "line": 3, "column": 7}])
    connect_google(svc)
    engine_site(svc, pid, "google", "sc-domain:ornek.com")
    engine_sitemap(svc, pid, "google", ROOT, read_days=30)
    engine_sitemap(svc, pid, "google", "http://ornek.com/sitemap.xml")
    engine_sitemap(svc, pid, "google", "https://ornek.com/eski.xml")
    engine_sitemap(svc, pid, "google", CHILD, errors=2, count=10)

    c = svc.sitemap_center.comparison(pid)
    rows = {r["url"]: r for r in c["rows"]}
    assert rows[ROOT]["on_site"]["url_count"] == 40 and rows[ROOT]["in_robots"] and rows[ROOT]["submit_candidate"]
    assert rows[CHILD]["on_site"]["parent_url"] == ROOT and not rows[CHILD]["submit_candidate"]
    assert rows["http://ornek.com/sitemap.xml"]["on_site"] is None
    assert rows[ROOT]["variants"] == ["http://ornek.com/sitemap.xml"]
    assert rows[ROOT]["engines"]["google"]["read_age_days"] >= 29
    acts = c["actions"]
    g = codes(acts, "google")
    assert {"engine_stale", "engine_duplicates", "engine_registered_broken", "engine_errors", "count_gap"} <= g
    assert "not_submitted" not in g                       # kök sitemap Google'da kayıtlı
    assert {"site_broken", "xml_errors"} <= codes(acts)
    assert "req_bing_no_key" in codes(acts, "bing") and "req_yandex_no_token" in codes(acts, "yandex")
    broken = next(a for a in acts if a["code"] == "engine_registered_broken")
    assert broken["fix"] == "manual" and broken["action"] is None and "silmez" in broken["detail_tr"]
    stale = next(a for a in acts if a["code"] == "engine_stale")
    assert stale["fix"] == "auto" and stale["action"] == {"type": "submit", "engines": ["google"], "urls": [ROOT],
                                                          "force": True}
    assert [a["severity"] for a in acts] == sorted((a["severity"] for a in acts),
                                                   key=["critical", "high", "medium", "low", "info"].index)


def test_sitemap_no_longer_referenced_is_not_an_alarm(svc: Services) -> None:
    """Motordan kaldırılmış, robots.txt'te olmayan eski sitemap kaydı (son okuması eski geçişte kalmış) "sitede
    açılmıyor" diye yüksek öncelikli iş açmaz; satır silinmez, tabloda görünür (Örnek Vize, 2026-11-11)."""
    pid = site_with_index(svc)
    old = iso(utcnow() - timedelta(days=27))
    gone = own_sitemap(svc, pid, "https://ornek.com/kaldirilan-sayfalar.xml", status=404, kind=None,
                       source="engine")
    with svc.db.tx() as c:
        c.execute("UPDATE sitemaps SET fetched_at=? WHERE id=?", (old, gone))
    c = svc.sitemap_center.comparison(pid)
    row = c["rows"][[r["url"] for r in c["rows"]].index("https://ornek.com/kaldirilan-sayfalar.xml")]
    assert row["on_site"]["retired"] and row["on_site"]["status"] == 404
    assert "site_broken" not in codes(c["actions"])
    # Motorda hâlâ kayıtlıysa (ya da robots.txt'te geçiyorsa) sorun olarak kalır.
    engine_sitemap(svc, pid, "google", "https://ornek.com/kaldirilan-sayfalar.xml")
    assert "site_broken" in codes(svc.sitemap_center.comparison(pid)["actions"])


def test_actions_when_nothing_read_and_google_missing(svc: Services) -> None:
    pid = make_project(svc)
    acts = svc.sitemap_center.comparison(pid)["actions"]
    assert "own_never_read" in codes(acts)
    never = next(a for a in acts if a["code"] == "own_never_read")
    assert never["action"] == {"type": "refresh"} and never["fix"] == "auto"
    assert "req_google_not_connected" in codes(acts, "google")


def test_google_without_write_scope_is_requirement(svc: Services) -> None:
    pid = site_with_index(svc)
    svc.indexing.google._store_token({"access_token": "ya29.salt-okuma", "refresh_token": "1//r", "expires_in": 3600,
                                      "scope": "https://www.googleapis.com/auth/webmasters.readonly openid"})
    reqs = svc.sitemap_center.requirements(pid)
    assert reqs["google"]["code"] == "google_no_write_scope" and "yazma izniyle" in reqs["google"]["text_tr"]
    plan = svc.sitemap_center.plan([pid], ["google"])
    assert plan["send_count"] == 0 and plan["blockers"][0]["engine"] == "google"


def test_robots_without_sitemap_line_and_no_sitemap(svc: Services) -> None:
    pid = make_project(svc)
    own_sitemap(svc, pid, ROOT, status=404, kind=None)
    robots(svc, pid, [])
    acts = svc.sitemap_center.comparison(pid)["actions"]
    assert {"no_sitemap", "robots_no_sitemap", "site_broken"} <= codes(acts)
    with pytest.raises(IndexingError, match="Gönderilecek sitemap yok"):
        svc.sitemap_center.start_submit([pid], ["google"])


# --- önizleme ve gönderim -------------------------------------------------------------------------------------


def engines_handler(state: dict[str, Any]) -> Any:
    def handler(request: httpx2.Request) -> httpx2.Response:
        state.setdefault("methods", []).append((request.method, request.url.path))
        host, path = request.url.host, request.url.path
        if host == "searchconsole.googleapis.com":
            if request.method == "PUT":
                if state.get("google_auth_fail"):
                    return httpx2.Response(403, json={"error": {"message": "Request had insufficient authentication"
                                                                           " scopes.", "status": "PERMISSION_DENIED"}})
                state.setdefault("google", []).append(path)
                return httpx2.Response(204)
            if path.endswith("/sites"):
                return httpx2.Response(200, json={"siteEntry": [{"siteUrl": "sc-domain:ornek.com",
                                                                 "permissionLevel": "siteOwner"}]})
            if path.endswith("/sitemaps"):
                return httpx2.Response(200, json={"sitemap": [{"path": ROOT, "isPending": True}]})
        if host == "ssl.bing.com":
            name = path.rsplit("/", 1)[-1]
            if name == "SubmitFeed":
                state.setdefault("bing", []).append(json.loads(request.content))
                return httpx2.Response(200, json={"d": None})
            if name == "GetUserSites":
                return httpx2.Response(200, json={"d": [{"Url": "https://ornek.com/", "IsVerified": True}]})
            if name == "GetFeeds":
                return httpx2.Response(200, json={"d": [{"Url": ROOT, "Status": "Pending"}]})
            if name == "GetCrawlStats":
                return httpx2.Response(200, json={"d": []})
            if name == "GetUrlSubmissionQuota":
                return httpx2.Response(200, json={"d": {"DailyQuota": 10, "MonthlyQuota": 100}})
        return httpx2.Response(404)
    return handler


def test_preview_then_submit_sends_exactly_preview(svc: Services) -> None:
    pid = site_with_index(svc)
    connect_google(svc)
    state: dict[str, Any] = {}
    use_transport(svc, engines_handler(state))
    svc.indexing.add_bing_key(BING_KEY, test=False)
    engine_site(svc, pid, "google", "sc-domain:ornek.com")
    engine_site(svc, pid, "bing", "https://ornek.com/", label="bing:1")
    engine_sitemap(svc, pid, "google", ROOT, read_days=2)          # kayıtlı ve taze → atlanır

    plan = svc.sitemap_center.plan([pid], ["google", "bing"])
    by = {(i["engine"], i["sitemap_url"]): i for i in plan["items"]}
    assert not by[("google", ROOT)]["will_send"] and "Zaten kayıtlı" in by[("google", ROOT)]["reason_tr"]
    assert by[("bing", ROOT)]["will_send"] and by[("bing", ROOT)]["site"] == "https://ornek.com/"
    assert plan["send_count"] == 1 and plan["skip_count"] == 1

    forced = svc.sitemap_center.plan([pid], ["google"], force=True)
    assert forced["send_count"] == 1

    run = svc.sitemap_center.start_submit([pid], ["google", "bing"])
    assert run["status"] == "queued" and run["item_count"] == 1 and run["job_id"]
    assert [i["engine"] for i in run["items"]] == ["bing"]
    done = svc.sitemap_center.run_submit(run["id"])
    assert done["status"] == "done" and done["items"][0]["status"] == "submitted"
    assert state["bing"] == [{"siteUrl": "https://ornek.com/", "feedUrl": ROOT}]
    assert "google" not in state                                    # Google'a gönderilmedi (önizlemede atlandı)
    # Gönderimden sonra Bing listesi tazelendi.
    assert svc.db.scalar("SELECT pending FROM engine_sitemaps WHERE project_id=? AND engine='bing'", (pid,)) == 1
    # Hiçbir motora silme isteği gitmez.
    assert not any(m == "DELETE" or "Remove" in p for m, p in state["methods"])
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action LIKE 'indexing.sitemap_submit%'") == 2
    assert svc.sitemap_center.list_runs(project_id=pid)[0]["id"] == run["id"]


def test_all_sites_submit_google_and_auth_error_stops_engine(svc: Services) -> None:
    a = site_with_index(svc)
    b = make_project(svc, domain="ikinci.com", prop="sc-domain:ikinci.com")
    own_sitemap(svc, b, "https://ikinci.com/sitemap.xml", count=5)
    connect_google(svc)
    state: dict[str, Any] = {"google_auth_fail": True}
    use_transport(svc, engines_handler(state))
    plan = svc.sitemap_center.plan(None, ["google"])
    assert {i["project_id"] for i in plan["items"] if i["will_send"]} == {a, b}
    run = svc.sitemap_center.start_submit(None, ["google"])
    assert run["project_id"] is None
    done = svc.sitemap_center.run_submit(run["id"])
    statuses = sorted(i["status"] for i in done["items"])
    assert statuses == ["failed", "skipped"] and done["status"] == "failed"
    assert "Search Console izni" in (done["error_tr"] or "")


def test_google_submit_puts_full_sitemap_url(svc: Services) -> None:
    pid = site_with_index(svc)
    connect_google(svc)
    state: dict[str, Any] = {}
    use_transport(svc, engines_handler(state))
    run = svc.sitemap_center.start_submit([pid], ["google"])
    svc.sitemap_center.run_submit(run["id"])
    assert state["google"] == ["/webmasters/v3/sites/sc-domain:ornek.com/sitemaps/https://ornek.com/sitemap.xml"]


def test_overview_states(svc: Services) -> None:
    pid = site_with_index(svc)
    connect_google(svc)
    engine_site(svc, pid, "google", "sc-domain:ornek.com")
    ov = svc.sitemap_center.overview()
    p = next(x for x in ov["projects"] if x["project_id"] == pid)
    assert p["own_count"] == 2 and p["candidates"] == 1 and p["robots_has_sitemap"]
    assert p["engines"]["google"]["state"] == "missing" and p["engines"]["bing"]["state"] == "blocked"
    assert ov["totals"]["high"] >= 1


# --- yalnız sitemap okuma ------------------------------------------------------------------------------------


def test_sitemaps_only_run_reads_robots_and_sitemaps_only(svc: Services) -> None:
    site = Site()
    site.pages["/motordaki-eski.xml"] = (404, {"content-type": "text/html"}, b"yok")
    pid = make_crawl_project(svc)
    engine_sitemap(svc, pid, "google", f"{BASE}/motordaki-eski.xml")
    client = httpx2.Client(transport=httpx2.MockTransport(site.handler))
    run = CrawlRun(svc, kind="recheck", project_ids=[pid], reason_tr="test", client=client,
                   trusted_hosts=frozenset({HOST}), sitemaps_only=True)
    run.budgets = Budgets(concurrency=2, min_interval_ms=0)
    out = run.run()
    assert out["status"] == "completed"
    assert set(site.requests) <= {"/robots.txt", "/sitemap_index.xml", "/sitemap-1.xml", "/sitemap-2.xml",
                                  "/sitemap.xml", "/motordaki-eski.xml"}
    assert "/blog/a" not in site.requests
    urls = {r["url"]: r for r in svc.db.query("SELECT url, status, source FROM sitemaps WHERE project_id=?", (pid,))}
    assert urls[f"{BASE}/motordaki-eski.xml"]["status"] == 404 and urls[f"{BASE}/motordaki-eski.xml"]["source"] == \
        "engine"
    assert urls[f"{BASE}/sitemap-2.xml"]["status"] == 200
    assert svc.db.scalar("SELECT count(*) FROM pages WHERE project_id=?", (pid,)) == 0


# --- API -------------------------------------------------------------------------------------------------------


def test_api_endpoints(client, svc: Services) -> None:
    pid = site_with_index(svc)
    assert client.get("/api/indexing/sitemaps/overview").status_code == 200
    r = client.get(f"/api/projects/{pid}/sitemap-comparison")
    assert r.status_code == 200 and r.json()["rows"]
    assert client.get("/api/projects/9999/sitemap-comparison").status_code == 404
    r = client.post("/api/indexing/sitemaps/submit/preview", json={"project_id": pid, "engines": ["google"]})
    assert r.status_code == 200 and r.json()["blockers"]
    r = client.post("/api/indexing/sitemaps/submit", json={"project_id": pid, "engines": ["google"]})
    assert r.status_code == 400 and "Gönderilecek sitemap yok" in r.text
    r = client.post("/api/indexing/sitemaps/refresh", json={"project_id": pid})
    assert r.status_code == 200 and r.json()["job_id"]
    assert svc.db.scalar("SELECT kind FROM jobs WHERE id=?", (r.json()["job_id"],)) == "crawl.sitemaps"
    assert client.get("/api/indexing/sitemaps/runs").json() == []


def test_empty_urlset_is_never_submitted(svc: Services) -> None:
    pid = make_project(svc)
    news = "https://ornek.com/sitemap-news.xml"
    own_sitemap(svc, pid, ROOT, count=12)
    own_sitemap(svc, pid, news, source="robots", count=0)
    robots(svc, pid, [ROOT, news])
    urls = {c["url"] for c in svc.sitemap_center.submit_candidates(pid)}
    assert urls == {ROOT}
