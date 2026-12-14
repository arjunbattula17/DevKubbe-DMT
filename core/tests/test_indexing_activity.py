# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 19c: İndeksleme Etkinlik paneli — sıradaki işin neden beklediği, biten işin Türkçe özeti."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from pcc.indexing import model
from pcc.indexing.activity import activity, has_problems, next_step
from pcc.services import Services


def _set(svc: Services, job_id: int, **cols: object) -> None:
    sets = ", ".join(f"{k}=?" for k in cols)
    with svc.db.tx() as c:
        c.execute(f"UPDATE jobs SET {sets} WHERE id=?", (*cols.values(), job_id))


def _project(svc: Services, name: str = "Sefer Yolu") -> int:
    with svc.db.tx() as c:
        return int(c.execute("INSERT INTO projects(name, slug, created_at, updated_at) VALUES (?, ?, ?, ?)"
                             " RETURNING id", (name, "ornekseyahat", "2026-10-15", "2026-10-15")).fetchone()[0])


def test_queued_sitemap_refresh_explains_crawler_blocker(svc: Services) -> None:
    pid = _project(svc)
    blog, _ = svc.queue.enqueue("crawl.pages", project_id=pid, payload={"project_id": pid, "urls": []},
                                title_tr="Blog sayfa kontrolü")
    _set(svc, blog, status="running", started_at="2026-10-15T10:52:00.000Z", progress=0.4,
         progress_text="40/100 sayfa")
    other, _ = svc.queue.enqueue("crawl.pages", project_id=pid, payload={"project_id": pid, "urls": []},
                                 dedupe_key="ikinci")
    refresh, _ = svc.queue.enqueue("crawl.sitemaps", payload={"project_id": None})

    out = activity(svc)
    assert [j["id"] for j in out["active"]] == [refresh]  # sayfa kontrolleri indeksleme işi değil, listede yok
    wait = out["active"][0]["wait"]
    assert wait["ahead"] == 1 and wait["position"] == 2
    assert "site tarayıcısı" in wait["reason_tr"] and "Blog sayfa kontrolü (Sefer Yolu)" in wait["reason_tr"]
    assert {b["id"] for b in wait["blockers"]} == {blog, other}
    assert wait["blockers"][0]["progress_text"] == "40/100 sayfa"

    # Öne alınan (öncelik 50) sitemap okuması sıradaki sayfa kontrolünün önüne geçer.
    _set(svc, refresh, priority=50)
    wait = activity(svc)["active"][0]["wait"]
    assert wait["ahead"] == 0 and wait["position"] == 1


def test_completed_and_failed_jobs_have_turkish_summary_and_hint(svc: Services) -> None:
    sync, _ = svc.queue.enqueue("indexing.engine_sync", payload={})
    result = {"google": {"sites": 12, "projects": 10, "sitemaps": 19, "errors": []},
              "bing": {"sites": 15, "projects": 13, "errors": [{"error_tr": "x"}]},
              "yandex": {"sites": 0, "errors": [], "skipped": "Yandex belirteci yok"}}
    _set(svc, sync, status="completed", result_json=json.dumps(result), finished_at="2026-10-15T10:52:41.000Z")
    bad, _ = svc.queue.enqueue("gsc.inspect", payload={"project_id": 1}, dedupe_key="b")
    _set(svc, bad, status="failed", error="Google hesabı bağlı değil (İndeksleme → Bağlantılar)")

    recent = {j["id"]: j for j in activity(svc)["recent"]}
    assert recent[sync]["summary_tr"] == ("Google: 12 site (projeye bağlı: 10), 19 sitemap eşitlendi"
                                          " · Bing: 15 site (projeye bağlı: 13) eşitlendi · 1 hata"
                                          " · Yandex: atlandı (Yandex belirteci yok)")
    assert "Google'a bağlanın" in (recent[bad]["hint_tr"] or "")
    # Bing hatalı eşitlendi: iş "tamamlandı" ama sorunlu işaretlenir (arayüz yeşil göstermez)
    assert recent[sync]["problems"] is True and recent[bad]["problems"] is False
    assert not has_problems({"kind": "indexing.sitemap_submit"}, {"results": {"submitted": 2, "failed": 0}})
    assert has_problems({"kind": "gsc.inspect"}, {"inspected": 5, "stopped_tr": "kota doldu"})
    assert next_step(None) is None
    assert model.engine_sync_line("google", {"errors": [{"error_tr": "x"}]}) == "Google: eşitlenemedi · 1 hata"
    assert model.engine_sync_line("bing", {"sites": 1200, "errors": []}) == "Bing: 1.200 site eşitlendi"
    assert model.engine_sync_line("google", {"sites": 12, "projects": 11, "sitemaps": 3, "errors": []}) == (
        "Google: 12 site (projeye bağlı: 11), 3 sitemap eşitlendi")
    assert model.engine_sync_line("google", {"sites": 2, "projects": 2, "errors": []}) == "Google: 2 site eşitlendi"


def test_activity_api_and_sitemap_refresh_priority(client: TestClient, svc: Services) -> None:
    r = client.post("/api/indexing/sitemaps/refresh", json={"project_id": None}, headers={"X-PCC-Request": "1"})
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    assert svc.db.scalar("SELECT priority FROM jobs WHERE id=?", (job_id,)) == 50
    # Yinelenen istek (dedupe) yeni iş açmaz; bekleyen işin önceliği yine öne alınmış kalır.
    _set(svc, job_id, priority=100)
    again = client.post("/api/indexing/sitemaps/refresh", json={"project_id": None}, headers={"X-PCC-Request": "1"})
    assert again.json() == {"job_id": job_id, "created": False}
    assert svc.db.scalar("SELECT priority FROM jobs WHERE id=?", (job_id,)) == 50
    body = client.get("/api/indexing/activity").json()
    assert body["active"][0]["id"] == job_id and body["active"][0]["wait"]["reason_tr"]
    assert "online" in body and "server_time" in body


def test_sites_overview_counts(client: TestClient, svc: Services) -> None:
    pid = _project(svc)
    with svc.db.tx() as c:
        c.execute("INSERT INTO url_inspection_latest(project_id, url, property, source, inspected_at, verdict)"
                  " VALUES (?, 'https://a/1', 'sc-domain:a', 'pcc', '2026-10-15', 'PASS'),"
                  " (?, 'https://a/2', 'sc-domain:a', 'pcc', '2026-10-14', 'NEUTRAL')", (pid, pid))
        c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, fetched_at) VALUES"
                  " (?, 'bing', '2026-10-01', 10, 'x'), (?, 'bing', '2026-10-14', 42, 'x')", (pid, pid))
    rows = client.get("/api/indexing/sites").json()
    row = next(r for r in rows if r["project_id"] == pid)
    assert row["inspection"] == {"total": 2, "indexed": 1, "last_at": "2026-10-15"}
    # Faz 55: resmî sayı (sitemap'teki sayfalar) ayrı alandır; sitemap sayfası yoksa None (sıfır değil).
    assert row["sitemap_inspection"] is None
    assert row["engines"]["bing"]["in_index"] == 42 and row["engines"]["google"] is None
    assert row["pending_batches"] == 0 and row["has_gsc"] is False
    with svc.db.tx() as c:  # eşitlemede alan adıyla eşleşen Google mülkü de "bağlı" sayılır
        c.execute("INSERT INTO engine_sites(engine, site, project_id) VALUES ('google', 'sc-domain:a', ?)", (pid,))
    row = next(r for r in client.get("/api/indexing/sites").json() if r["project_id"] == pid)
    assert row["has_gsc"] is True
    assert next(p for p in svc.projects.list() if p["id"] == pid)["gsc_matched"] == "sc-domain:a"


def test_sites_overview_last_activity_includes_all_sites_jobs(client: TestClient, svc: Services) -> None:
    """Tüm siteleri kapsayan işler projeye yazılmaz; projede bıraktıkları iz "Son etkinlik"e yansır."""
    pid = _project(svc)
    rows = client.get("/api/indexing/sites").json()
    assert next(r for r in rows if r["project_id"] == pid)["last_activity_at"] is None  # iz yoksa uydurulmaz
    with svc.db.tx() as c:
        c.execute("INSERT INTO sitemaps(project_id, url, source, fetched_at) VALUES"
                  " (?, 'https://a/sitemap.xml', 'robots', '2026-10-15T08:00:00.000Z')", (pid,))
        c.execute("INSERT INTO engine_sites(engine, site, project_id, last_sync_at) VALUES"
                  " ('bing', 'https://a/', ?, '2026-10-15T09:30:00.000Z')", (pid,))
    rows = client.get("/api/indexing/sites").json()
    assert next(r for r in rows if r["project_id"] == pid)["last_activity_at"] == "2026-10-15T09:30:00.000Z"
