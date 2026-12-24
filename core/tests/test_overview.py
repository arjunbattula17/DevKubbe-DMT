# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tüm projeler özeti ve gecikmiş tarama uyarısı (ağ yok)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from pcc.crawl.overdue import OVERDUE_HOURS, crawl_freshness
from pcc.services import Services
from pcc.timeutil import iso, now_iso, utcnow


def make_project(svc: Services, name: str) -> int:
    return svc.projects.create({"name": name, "primary_domain": f"{name.lower()}.com", "connections": []})["id"]


def add_crawl_run(svc: Services, *, hours_ago: float, kind: str = "nightly", status: str = "completed",
                  pages_done: int | None = None) -> None:
    at = iso(utcnow() - timedelta(hours=hours_ago))
    stats = "{}" if pages_done is None else f'{{"pages_done": {pages_done}}}'
    with svc.db.tx() as c:
        c.execute("INSERT INTO crawl_runs(kind, status, reason_tr, project_ids_json, started_at, finished_at,"
                  " stats_json) VALUES (?, ?, 'test', '[]', ?, ?, ?)", (kind, status, at, at, stats))


def test_unmeasured_projects_are_none_not_zero(client: TestClient, svc: Services) -> None:
    pid = make_project(svc, "Sefer")
    for area in ("geo", "security", "uitest"):
        rows = client.get(f"/api/overview/{area}").json()["rows"]
        row = next(r for r in rows if r["project_id"] == pid)
        assert row.get("scanned_at", row.get("run_at")) is None, area
        assert "headers_missing" not in row and "bots" not in row
    perf = client.get("/api/overview/performance").json()
    assert perf["engine_enabled"] is False
    assert next(r for r in perf["rows"] if r["project_id"] == pid)["worst_lcp_ms"] is None


def test_images_unfetched_counts_are_none(client: TestClient, svc: Services) -> None:
    pid = make_project(svc, "Gorsel")
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO images(project_id, url, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?)",
                  (pid, "https://gorsel.com/a.png", now, now))
    row = next(r for r in client.get("/api/overview/images").json()["rows"] if r["project_id"] == pid)
    assert row["total"] == 1 and row["fetched"] == 0
    assert row["counts"]["large"] is None and row["counts"]["missing"] is None
    assert row["counts"]["orphan"] == 1  # indirme gerektirmeyen filtre ölçülmüştür


def test_gsc_overview_unconnected_project_has_no_metrics(client: TestClient, svc: Services) -> None:
    pid = make_project(svc, "Baglantisiz")
    row = next(r for r in client.get("/api/overview/gsc").json()["rows"] if r["project_id"] == pid)
    assert row["connected"] is False
    assert "current" not in row and "previous" not in row


def test_gsc_overview_shows_period_comparison(client: TestClient, svc: Services) -> None:
    from unittest.mock import patch

    from pcc.gsc.ingest import ingest_site_totals

    property_ = "sc-domain:baglantili.com"
    pid = svc.projects.create({"name": "Baglantili", "primary_domain": "baglantili.com",
                              "connections": [{"kind": "gsc", "config": {"property": property_}}]})["id"]
    ingest_site_totals(svc.db, pid, property_, [
        {"date": "2026-02-07", "clicks": 10, "impressions": 100, "ctr": 0.1, "position": 5.0},
    ])
    with patch("pcc.timeutil.utcnow", return_value=datetime(2026, 2, 8, 12, 0, tzinfo=UTC)):
        row = next(r for r in client.get("/api/overview/gsc").json()["rows"] if r["project_id"] == pid)
    assert row["connected"] is True and row["property"] == property_
    assert row["current"]["clicks"] == 10 and row["current"]["impressions"] == 100
    assert row["previous"]["clicks"] is None  # önceki 7 günde veri yok: "0" değil "ölçülmedi" (kural 6)


def test_archived_projects_excluded(client: TestClient, svc: Services) -> None:
    pid = make_project(svc, "Eski")
    with svc.db.tx() as c:
        c.execute("UPDATE projects SET status='archived' WHERE id=?", (pid,))
    rows = client.get("/api/overview/geo").json()["rows"]
    assert pid not in {r["project_id"] for r in rows}


def test_unknown_area_and_scan_requires_confirm(client: TestClient, svc: Services) -> None:
    make_project(svc, "Onay")
    assert client.get("/api/overview/yok").status_code == 404
    r = client.post("/api/overview/geo/scan", json={}, headers={"X-PCC-Request": "1"})
    assert r.status_code == 400
    r = client.post("/api/overview/geo/scan", json={"confirm": True}, headers={"X-PCC-Request": "1"})
    assert r.status_code == 202 and r.json()["queued"] == 1
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='overview.geo.scan_all'") == 1


def test_crawl_freshness(svc: Services) -> None:
    assert crawl_freshness(svc.db)["overdue"] is False  # proje yoksa gecikme yok
    make_project(svc, "Taze")
    never = crawl_freshness(svc.db)  # hiç taranmadı: gecikme değil, ölçülmemiş (kural 6)
    assert never["overdue"] is False and never["last_full_at"] is None and never["age_hours"] is None
    add_crawl_run(svc, hours_ago=OVERDUE_HOURS + 5)
    add_crawl_run(svc, hours_ago=1, kind="pages")  # sayfa kontrolü tam tarama sayılmaz
    assert crawl_freshness(svc.db)["overdue"] is True
    add_crawl_run(svc, hours_ago=3, kind="full")
    info = crawl_freshness(svc.db)
    assert info["overdue"] is False and info["age_hours"] is not None


def test_stopped_nightly_that_crawled_counts_as_full_crawl(svc: Services) -> None:
    """Devre kesici/yeniden başlatmayla "durduruldu" biten ama sayfa taramış gece koşusu "son tam tarama N gün önce"
    uyarısı açtırmaz; hiç sayfa taramadan duran koşu açtırır."""
    make_project(svc, "Gece")
    add_crawl_run(svc, hours_ago=OVERDUE_HOURS + 200)
    add_crawl_run(svc, hours_ago=2, status="stopped", pages_done=0)
    assert crawl_freshness(svc.db)["overdue"] is True
    add_crawl_run(svc, hours_ago=5, status="stopped", pages_done=7917)
    assert crawl_freshness(svc.db)["overdue"] is False


def test_overdue_check_notifies_once(svc: Services) -> None:
    from pcc.crawl.overdue import check_job

    class Ctx:
        def __init__(self, s: Services) -> None:
            self.svc = s

    make_project(svc, "Bildirim")
    add_crawl_run(svc, hours_ago=OVERDUE_HOURS + 5)
    assert check_job(Ctx(svc))["overdue"] is True  # type: ignore[arg-type]
    check_job(Ctx(svc))  # type: ignore[arg-type]
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='crawl.overdue'") == 1


def test_never_crawled_is_not_overdue_but_first_crawl_stays_planned(client: TestClient, svc: Services) -> None:
    """Hiç taranmamış projede "gecikti" denmez, bildirim açılmaz; ilk tarama gece planına ve elle başlatmaya bağlıdır,
    gecikme alanına değil."""
    from pcc.crawl.overdue import check_job
    from pcc.jobs.scheduler import Scheduler

    class Ctx:
        def __init__(self, s: Services) -> None:
            self.svc = s

    pid = make_project(svc, "Yeni")
    fresh = client.get("/api/crawl/overview").json()["freshness"]
    assert fresh["overdue"] is False and fresh["last_full_at"] is None
    assert check_job(Ctx(svc)) == {"overdue": False}  # type: ignore[arg-type]
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='crawl.overdue'") == 0
    row = next(r for r in client.get("/api/overview/images").json()["rows"] if r["project_id"] == pid)
    assert row["crawled"] is False and set(row["counts"].values()) == {None}
    Scheduler(svc).ensure_defaults()
    assert svc.db.scalar("SELECT enabled FROM schedules WHERE key='crawl.nightly'") == 1
    r = client.post("/api/crawl/nightly/run", json={"confirm": True}, headers={"X-PCC-Request": "1"})
    assert r.status_code in (200, 202)
    assert svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='crawl.nightly'") == 1


def test_recover_closes_orphan_running_crawl(svc: Services) -> None:
    at = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO crawl_runs(job_id, kind, status, reason_tr, project_ids_json, started_at, stats_json)"
                  " VALUES (NULL, 'nightly', 'running', 'test', '[]', ?, '{}')", (at,))
    svc.queue.recover("yeniboot")
    assert svc.db.scalar("SELECT status FROM crawl_runs") == "stopped"


def test_overdue_reason_follows_nightly_setting(client: TestClient, svc: Services) -> None:
    """Gece taraması ayarlardan kapalıyken gecikmenin nedeni "bilgisayar kapalıydı" yazılmaz."""
    from pcc.crawl.overdue import check_job

    class Ctx:
        def __init__(self, s: Services) -> None:
            self.svc = s

    make_project(svc, "Gece")
    add_crawl_run(svc, hours_ago=OVERDUE_HOURS + 5)
    svc.settings.update({"crawl.enabled": False})
    assert client.get("/api/crawl/overview").json()["freshness"]["nightly_enabled"] is False
    assert check_job(Ctx(svc))["overdue"] is True  # type: ignore[arg-type]
    body = svc.db.scalar("SELECT body_tr FROM notifications WHERE kind='crawl.overdue'")
    assert "ayarlardan kapalı" in body and "bilgisayar" not in body


def test_security_tls_falls_back_to_daily_check(client: TestClient, svc: Services) -> None:
    ok = make_project(svc, "Sertifika")
    bad = make_project(svc, "Bozuk")
    none = make_project(svc, "Hic")
    with svc.db.tx() as c:
        c.execute("INSERT INTO tls_status(project_id, host, checked_at, not_after, issuer, error) VALUES"
                  " (?, 'sertifika.com', ?, ?, 'R3', NULL)",
                  (ok, now_iso(), iso(utcnow() + timedelta(days=40, hours=1))))
        c.execute("INSERT INTO tls_status(project_id, host, checked_at, not_after, issuer, error) VALUES"
                  " (?, 'bozuk.com', ?, NULL, NULL, 'sertifika doğrulanamadı: süresi dolmuş')", (bad, now_iso()))
    rows = {r["project_id"]: r for r in client.get("/api/overview/security").json()["rows"]}
    assert rows[ok]["scanned_at"] is None and rows[ok]["tls_daily_days"] == 40 and rows[ok]["tls_daily_error"] is None
    assert rows[bad]["tls_daily_days"] is None and "doğrulanamadı" in rows[bad]["tls_daily_error"]
    assert rows[none]["tls_daily_checked_at"] is None and rows[none]["tls_daily_days"] is None
