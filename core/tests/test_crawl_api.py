# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tarayıcı API'si: envanter, sayfa ayrıntısı, değişiklikler, koşular, sitemap/robots, alarmlar, genel bakış."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from pcc.server_guard import permitted
from pcc.services import Services
from test_crawl_run import BASE, Site, article, crawl, gsc_known, make_project  # noqa: F401 — gsc_known fixture


def _two_crawls(svc: Services) -> int:
    pid = make_project(svc)
    crawl(svc, Site(), pid)
    site = Site(build="b2")
    html = {"content-type": "text/html; charset=utf-8"}
    site.pages["/blog/a"] = (200, html, article("Umre Rehberi 2027", "Umre için hazırlık adımları " * 20,
                                                build="b2").encode())
    site.pages["/blog/b"] = (404, html, b"yok")
    crawl(svc, site, pid)
    return pid


def test_inventory_and_page_detail(client: TestClient, svc: Services, gsc_known: None) -> None:  # noqa: F811
    pid = _two_crawls(svc)
    r = client.get(f"/api/projects/{pid}/pages", params={"sort": "url", "limit": 50})
    assert r.status_code == 200
    data = r.json()
    assert data["total"] >= 12 and data["states"]["ok"] >= 5 and data["types"]["blog_article"] >= 2
    a = next(i for i in data["items"] if i["url"] == f"{BASE}/blog/a")
    assert a["title"] == "Umre Rehberi 2027" and a["page_type"] == "blog_article" and a["in_sitemap"] == 1
    removed = client.get(f"/api/projects/{pid}/pages", params={"state": "removed"}).json()
    assert {i["url"].removeprefix(BASE) for i in removed["items"]} >= {"/blog/b", "/kayip"}
    # Süzgeç sayaçları: durumlar seçili tip içinde, tipler seçili durum içinde sayılır (Blog sekmesi yalnız yazıları)
    blogs = client.get(f"/api/projects/{pid}/pages", params={"page_type": "blog_article"}).json()
    assert sum(blogs["states"].values()) == data["types"]["blog_article"] < sum(data["states"].values())
    assert sum(removed["types"].values()) == data["states"]["removed"]
    assert blogs["project_total"] == removed["project_total"] == sum(data["states"].values())
    orphans = client.get(f"/api/projects/{pid}/pages", params={"flag": "orphan"}).json()
    assert all(i["inlinks"] == 0 for i in orphans["items"])
    detail = client.get(f"/api/pages/{a['id']}").json()
    assert detail["page"]["project_name"] == "Örnek Site" and detail["page"]["sources"] == ["sitemap"]
    assert len(detail["snapshots"]) == 2 and detail["snapshots"][0]["fields"]["title"] == "Umre Rehberi 2027"
    assert detail["changes"][0]["kind"] == "changed" and "title" in detail["changes"][0]["fields"]
    assert detail["inlinks"] and detail["images"]
    # Kesilen listelerin gerçek toplamı ayrıca döner (arayüz "ilk N / toplam" gösterir).
    assert detail["inlinks_total"] == len(detail["inlinks"]) and detail["outlinks_total"] == len(detail["outlinks"])
    sid = detail["snapshots"][0]["id"]
    text = client.get(f"/api/pages/{a['id']}/snapshots/{sid}/text")
    assert text.status_code == 200 and "hazırlık adımları" in text.text
    html = client.get(f"/api/pages/{a['id']}/snapshots/{sid}/html")
    assert html.headers["content-type"].startswith("text/plain") and "<title>Umre Rehberi 2027</title>" in html.text
    assert client.get("/api/pages/999999").status_code == 404


def test_changes_runs_sitemaps_alerts_overview(client: TestClient, svc: Services, gsc_known: None) -> None:  # noqa: F811
    pid = _two_crawls(svc)
    changes = client.get("/api/changes", params={"project_id": pid, "important": True}).json()
    assert {c["kind"] for c in changes} == {"changed", "removed"}
    assert all(c["project_name"] == "Örnek Site" for c in changes)
    runs = client.get("/api/crawl/runs", params={"project_id": pid}).json()
    assert len(runs) == 2 and runs[0]["important_changes"] == 2 and runs[0]["status"] == "completed"
    detail = client.get(f"/api/crawl/runs/{runs[0]['id']}").json()
    assert "10.0.0.1" in detail["stats"]["servers"]
    sitemaps = client.get(f"/api/projects/{pid}/sitemaps").json()
    broken = next(s for s in sitemaps if s["url"].endswith("sitemap-2.xml"))
    assert broken["errors"][0]["line"] == 4
    robots = client.get(f"/api/projects/{pid}/robots").json()
    assert "Disallow: /gizli/" in robots["latest"]["body"]
    kinds = {a["kind"] for a in client.get("/api/alerts", params={"project_id": pid}).json()}
    assert kinds == {"sitemap_invalid", "indexed_lost"}
    svc.scheduler.ensure_defaults()   # gece planı (arka plan bu testte başlatılmıyor)
    ov = client.get("/api/crawl/overview").json()
    assert ov["measured"] and ov["totals"]["pages"] >= 12 and ov["changes_7d"] == 2
    assert ov["alerts"]["critical"] == 1 and ov["next_nightly_tr"]
    proj = next(p for p in ov["projects"] if p["id"] == pid)
    assert proj["open_alerts"] == 2 and proj["blog"] >= 2


def test_start_crawls(client: TestClient, svc: Services) -> None:
    pid = make_project(svc)
    r = client.post(f"/api/projects/{pid}/crawl", json={"mode": "full"})
    assert r.status_code == 202 and r.json()["created"]
    again = client.post(f"/api/projects/{pid}/crawl", json={"mode": "full"})
    assert again.json()["job_id"] == r.json()["job_id"] and not again.json()["created"]   # tekilleştirme
    assert client.post(f"/api/projects/{pid}/crawl", json={"mode": "pages"}).status_code == 400
    pages = client.post(f"/api/projects/{pid}/crawl", json={"mode": "pages", "urls": [f"{BASE}/blog/a"]})
    assert pages.status_code == 202
    job = svc.queue.get(pages.json()["job_id"])
    assert job["kind"] == "crawl.pages" and job["payload"]["urls"] == [f"{BASE}/blog/a"]
    refused = client.post("/api/crawl/nightly/run", json={})
    assert refused.status_code == 400 and "onay" in refused.json()["detail"]
    ok = client.post("/api/crawl/nightly/run", json={"confirm": True})
    assert ok.status_code == 202 and svc.queue.get(ok.json()["job_id"])["payload"] == {"force": True}
    assert client.get("/api/projects/999/pages").status_code == 404


def test_crawl_permissions_in_server_mode() -> None:
    assert permitted("viewer", "GET", "/api/projects/1/pages")
    assert not permitted("viewer", "POST", "/api/projects/1/crawl")
    assert permitted("editor", "POST", "/api/projects/1/crawl")
    assert not permitted("editor", "POST", "/api/crawl/nightly/run")   # tüm siteler: yalnızca yönetici
    assert permitted("admin", "POST", "/api/crawl/nightly/run")


def test_noindex_flag(client: TestClient, svc: Services, gsc_known: None) -> None:  # noqa: F811
    pid = make_project(svc)
    site = Site()
    html = {"content-type": "text/html; charset=utf-8"}
    noindex = '<head><meta name="robots" content="noindex, follow">'
    body = article("Hakkımızda", "Biz kimiz " * 10).replace("<head>", noindex)
    site.pages["/hakkimizda"] = (200, html, body.encode())
    crawl(svc, site, pid)
    data = client.get(f"/api/projects/{pid}/pages", params={"flag": "noindex"}).json()
    assert data["total"] == 1 and data["items"][0]["url"] == f"{BASE}/hakkimizda"
    assert data["items"][0]["noindex"] is True
    a = client.get(f"/api/projects/{pid}/pages", params={"q": "/blog/a"}).json()["items"][0]
    assert a["noindex"] is False


def test_change_summary_and_detail(client: TestClient, svc: Services, gsc_known: None,  # noqa: F811
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    empty = int(svc.projects.create({"name": "Boş Site", "primary_domain": "bos.test"})["id"])
    # Hiç taranmamış projede sayılar ölçülmedi (None), 0 değil (kural 6)
    s0 = client.get("/api/changes/summary", params={"project_id": empty}).json()
    assert s0["measured"] is False and s0["counts"]["new"] is None and s0["total"] is None
    pid = _two_crawls(svc)
    s = client.get("/api/changes/summary", params={"project_id": pid, "important": True}).json()
    assert s["measured"] and s["days"] == 7
    assert s["counts"] == {"new": 0, "changed": 1, "removed": 1, "returned": 0, "redirected": 0} and s["total"] == 2

    changes = {c["kind"]: c for c in client.get("/api/changes", params={"project_id": pid, "important": True}).json()}
    d = client.get(f"/api/changes/{changes['changed']['id']}").json()
    assert d["path"] == "/blog/a" and d["project_name"] == "Örnek Site" and d["page_state"] == "ok"
    assert d["before"]["status"] == 200 and d["after"]["id"] == changes["changed"]["to_snapshot_id"]
    title = next(x for x in d["diffs"] if x["field"] == "title")
    assert title["old"] == ["Umre Rehberi"] and title["new"] == ["Umre Rehberi 2027"]
    h1 = next(x for x in d["diffs"] if x["field"] == "h1")
    assert h1["new"] == ["Umre Rehberi 2027"]
    assert all(x["field"] != "main_text" for x in d["diffs"])

    removed = client.get(f"/api/changes/{changes['removed']['id']}").json()
    status = next(x for x in removed["diffs"] if x["field"] == "status")
    assert status["old"] == ["200"] and status["new"] == ["404"]

    # Ana metin: satır satır değil, kelime sayısı ve benzerlik
    site = Site(build="b2")
    html = {"content-type": "text/html; charset=utf-8"}
    site.pages["/blog/a"] = (200, html, article("Umre Rehberi 2027", "Umre için hazırlık adımları " * 20,
                                                build="b2").encode())
    site.pages["/blog/b"] = (404, html, b"yok")
    site.pages["/blog/c"] = (200, html, article("Vize", "Tamamen farklı yeni bir içerik " * 30, build="b2").encode())
    crawl(svc, site, pid)
    text_change = next(c for c in client.get("/api/changes", params={"project_id": pid}).json()
                       if c["path"] == "/blog/c")
    t = client.get(f"/api/changes/{text_change['id']}").json()
    assert t["text"]["new_words"] > t["text"]["old_words"] > 0
    assert t["text"]["similarity"] is not None and t["text"]["similarity"] < 0.5

    assert client.get("/api/changes/999999").status_code == 404
    # Üyesi olmadığı projenin değişikliği görünmez: listede yok, ayrıntı 404, özet ölçülmedi
    monkeypatch.setattr("pcc.team.access.visible_projects", lambda db: frozenset({empty}))
    assert client.get("/api/changes").json() == []
    assert client.get(f"/api/changes/{changes['changed']['id']}").status_code == 404
    assert client.get("/api/changes/summary").json()["measured"] is False


def test_change_routes_open_to_viewer() -> None:
    assert permitted("viewer", "GET", "/api/changes/summary")
    assert permitted("viewer", "GET", "/api/changes/12")


def test_git_recent_lists_latest_commits(client: TestClient, svc: Services) -> None:
    pid = make_project(svc)
    empty = client.get("/api/git/recent").json()
    assert empty["commits"] == [] and empty["repos"] == 0
    with svc.db.tx() as c:
        for i, subject in enumerate(["ilk", "Umre sayfası düzeltildi", "son"]):
            c.execute("INSERT INTO repo_commits(project_id, sha, committed_at, author, subject, detected_at)"
                      " VALUES (?,?,?,?,?,?)", (pid, f"{i:040x}", f"2026-11-0{i + 1}T10:00:00Z", "Ali", subject,
                                                f"2026-11-0{i + 1}T10:05:00Z"))
    data = client.get("/api/git/recent", params={"limit": 2}).json()
    assert [c["subject"] for c in data["commits"]] == ["son", "Umre sayfası düzeltildi"]
    assert data["commits"][0]["project_name"] == "Örnek Site"
    assert client.get("/api/git/recent", params={"limit": 99}).status_code == 422
    assert permitted("viewer", "GET", "/api/git/recent")
