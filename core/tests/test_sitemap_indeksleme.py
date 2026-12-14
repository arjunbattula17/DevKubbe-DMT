# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 9: Sitemap üçgenlemesi ve IndexNow onay akışı (gerçek API çağrısı yok)."""

from __future__ import annotations

import pytest

from pcc.indexnow.client import DisabledIndexNowClient, FakeIndexNowClient, IndexNowError
from pcc.services import Services
from pcc.sitemaps.service import SitemapsServiceError
from pcc.timeutil import now_iso

_counter = [0]


def make_project(svc: Services) -> int:
    _counter[0] += 1
    name = f"Örnek {_counter[0]}"
    return svc.projects.create({"name": name, "primary_domain": f"ornek{_counter[0]}.com",
                                "connections": []})["id"]


def add_page(svc: Services, pid: int, url: str, *, state: str, in_sitemap: int, in_gsc: int) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute(
            "INSERT INTO pages(project_id, url, path, sources_json, in_sitemap, in_gsc, first_seen_at,"
            " last_seen_at, state) VALUES (?, ?, ?, '[]', ?, ?, ?, ?, ?)",
            (pid, url, "/" + url.rsplit("/", 1)[-1], in_sitemap, in_gsc, now, now, state))


def add_sitemap(svc: Services, pid: int, url: str, urls: list[str]) -> int:
    with svc.db.tx() as c:
        c.execute("INSERT INTO sitemaps(project_id, url, kind, source, fetched_at, status, url_count)"
                  " VALUES (?, ?, 'urlset', 'known', ?, 200, ?)", (pid, url, now_iso(), len(urls)))
        sid = int(c.execute("SELECT id FROM sitemaps WHERE project_id=? AND url=?", (pid, url)).fetchone()[0])
        c.executemany("INSERT INTO sitemap_urls(sitemap_id, url, lastmod) VALUES (?, ?, NULL)",
                      [(sid, u) for u in urls])
    return sid


# --- üçgenleme ----------------------------------------------------------------------------------------


def test_triangulation_classifies_four_mismatch_kinds(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/kirik", state="error", in_sitemap=1, in_gsc=0)
    add_page(svc, pid, "https://ornek.com/yetim", state="ok", in_sitemap=0, in_gsc=0)
    add_page(svc, pid, "https://ornek.com/gsc-de-var", state="ok", in_sitemap=0, in_gsc=1)
    add_page(svc, pid, "https://ornek.com/sadece-sitemap", state="ok", in_sitemap=1, in_gsc=0)
    add_page(svc, pid, "https://ornek.com/temiz", state="ok", in_sitemap=1, in_gsc=1)

    result = svc.sitemaps.triangulation(pid)
    by_kind = {c["kind"]: c for c in result["categories"]}

    assert by_kind["sitemap_unreachable"]["count"] == 1
    assert by_kind["sitemap_unreachable"]["sample"][0]["url"].endswith("/kirik")

    # "yetim" (ne sitemap'te ne GSC'de) VE "gsc-de-var" (GSC'de ama sitemap'te değil) ikisi de taranmış/sitemap'te
    # değil durumunda; kategoriler birbirini dışlamaz.
    assert by_kind["crawled_not_sitemap"]["count"] == 2
    crawled_urls = {r["url"] for r in by_kind["crawled_not_sitemap"]["sample"]}
    assert crawled_urls == {"https://ornek.com/yetim", "https://ornek.com/gsc-de-var"}

    assert by_kind["gsc_not_sitemap"]["count"] == 1
    assert by_kind["gsc_not_sitemap"]["sample"][0]["url"].endswith("/gsc-de-var")

    assert by_kind["sitemap_not_gsc"]["count"] == 1
    assert by_kind["sitemap_not_gsc"]["sample"][0]["url"].endswith("/sadece-sitemap")

    # "sadece-sitemap" asla "indekste değil" diye kesin iddia edilmez — metin temkinli olmalı.
    assert "bilinmiyor" in by_kind["sitemap_not_gsc"]["detail_tr"]
    assert "GELMEZ" in by_kind["sitemap_not_gsc"]["detail_tr"]


def _snapshot(svc: Services, pid: int, url: str, fields: str) -> None:
    with svc.db.tx() as c:
        page_id = c.execute("SELECT id FROM pages WHERE project_id=? AND url=?", (pid, url)).fetchone()[0]
        cur = c.execute("INSERT INTO page_snapshots(page_id, fetched_at, status, fields_json, extractor_version)"
                        " VALUES (?, ?, 200, ?, 'test')", (page_id, now_iso(), fields))
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (cur.lastrowid, page_id))


def test_crawled_not_sitemap_skips_noindex_foreign_canonical_and_query(svc: Services, client) -> None:
    """Faz 63: sitemap'e girmemesi gereken sayfalar "taranıyor ama sitemap'te yok" sayılmaz."""
    pid = make_project(svc)
    urls = {"aday": "https://ornek.com/aday", "kendi": "https://ornek.com/kendi",
            "noindex": "https://ornek.com/kapali", "baska": "https://ornek.com/kopya",
            "sorgu": "https://ornek.com/liste?sayfa=2"}
    for u in urls.values():
        add_page(svc, pid, u, state="ok", in_sitemap=0, in_gsc=0)
    _snapshot(svc, pid, urls["kendi"], '{"canonical": ["https://ornek.com/kendi"]}')
    _snapshot(svc, pid, urls["noindex"], '{"robots": "noindex, follow", "canonical": []}')
    _snapshot(svc, pid, urls["baska"], '{"canonical": ["https://ornek.com/asil"]}')

    by_kind = {c["kind"]: c for c in svc.sitemaps.triangulation(pid)["categories"]}
    assert {r["url"] for r in by_kind["crawled_not_sitemap"]["sample"]} == {urls["aday"], urls["kendi"]}
    r = client.get(f"/api/projects/{pid}/pages", params={"flag": "not_in_sitemap"})
    assert {p["url"] for p in r.json()["items"]} == {urls["aday"], urls["kendi"]}


def test_triangulation_unknown_project_raises(svc: Services) -> None:
    from pcc.projects import ProjectNotFound

    with pytest.raises(ProjectNotFound):
        svc.sitemaps.triangulation(999_999)


# --- IndexNow onay akışı (gerçek çağrı yok) ------------------------------------------------------------


def test_indexnow_submission_requires_candidate_urls(svc: Services) -> None:
    pid = make_project(svc)
    with pytest.raises(SitemapsServiceError):
        svc.sitemaps.request_indexnow_submission(pid)


def test_indexnow_submission_from_pages_then_decide(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=1, in_gsc=1)
    add_page(svc, pid, "https://ornek.com/b", state="ok", in_sitemap=1, in_gsc=0)
    add_page(svc, pid, "https://ornek.com/disarida", state="ok", in_sitemap=0, in_gsc=0)

    req = svc.sitemaps.request_indexnow_submission(pid)
    assert req["status"] == "pending_approval" and req["url_count"] == 2

    decided = svc.sitemaps.decide_indexnow_submission(req["id"], True, decided_by="murat")
    assert decided["status"] == "approved" and decided["decided_by"] == "murat"
    with pytest.raises(SitemapsServiceError):
        svc.sitemaps.decide_indexnow_submission(req["id"], True, decided_by="murat")

    listed = svc.sitemaps.list_indexnow_submissions(pid)
    assert listed[0]["status_tr"] == "Onaylandı"


def test_indexnow_submission_from_specific_sitemap(svc: Services) -> None:
    pid = make_project(svc)
    sid = add_sitemap(svc, pid, "https://ornek.com/sitemap.xml",
                      ["https://ornek.com/a", "https://ornek.com/b", "https://ornek.com/c"])
    req = svc.sitemaps.request_indexnow_submission(pid, sitemap_id=sid)
    assert req["url_count"] == 3 and req["sitemap_id"] == sid


def test_indexnow_submission_foreign_sitemap_rejected(svc: Services) -> None:
    pid1 = make_project(svc)
    pid2 = make_project(svc)
    sid = add_sitemap(svc, pid1, "https://ornek.com/sitemap.xml", ["https://ornek.com/a"])
    with pytest.raises(SitemapsServiceError):
        svc.sitemaps.request_indexnow_submission(pid2, sitemap_id=sid)


# --- gerçek IndexNow çağrısı bu fazda kapalı -------------------------------------------------------


def test_real_indexnow_disabled_by_default() -> None:
    from pcc.indexnow.client import REAL_INDEXNOW_ENABLED

    assert REAL_INDEXNOW_ENABLED is False
    with pytest.raises(IndexNowError):
        DisabledIndexNowClient().submit(["https://ornek.com/a"])


def test_fake_indexnow_client_never_hits_network() -> None:
    client = FakeIndexNowClient()
    client.submit(["https://ornek.com/a", "https://ornek.com/b"])
    assert client.submitted == ["https://ornek.com/a", "https://ornek.com/b"]


# --- API uçları -----------------------------------------------------------------------------------


def test_api_triangulation_and_indexnow_flow(client, svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=1, in_gsc=1)
    add_page(svc, pid, "https://ornek.com/yetim", state="ok", in_sitemap=0, in_gsc=0)

    r = client.get(f"/api/projects/{pid}/sitemap-triangulation")
    assert r.status_code == 200
    kinds = {c["kind"] for c in r.json()["categories"]}
    assert kinds == {"sitemap_unreachable", "crawled_not_sitemap", "gsc_not_sitemap", "sitemap_not_gsc",
                     "sitemap_not_indexed"}

    r = client.post(f"/api/projects/{pid}/indexnow-submissions", json={"sitemap_id": None})
    assert r.status_code == 200
    submission_id = r.json()["id"]

    r = client.get(f"/api/projects/{pid}/indexnow-submissions")
    assert r.status_code == 200 and len(r.json()) == 1

    r = client.post(f"/api/indexnow-submissions/{submission_id}/decide", json={"approve": True})
    assert r.status_code == 200 and r.json()["status"] == "approved"

    r = client.post(f"/api/indexnow-submissions/{submission_id}/decide", json={"approve": True})
    assert r.status_code == 400


# --- sağlık kontrolü (Faz 26) ---------------------------------------------------------------------------


def test_health_without_pages_is_not_missing(svc: Services) -> None:
    """Hiç taranmamış (sayfası olmayan) proje 'sitemap yok' sayılmaz — henüz tarama yapılmadığı anlamına gelir,
    sitemap sorunuyla karıştırılmaz."""
    pid = make_project(svc)
    assert svc.sitemaps.check_health(pid) == []


def test_health_missing_when_pages_exist_without_sitemap(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=0, in_gsc=0)
    assert svc.sitemaps.check_health(pid) == [{"kind": "missing", "url": None, "detail_tr": "Hiç sitemap bulunamadı"}]


def test_health_error_from_bad_http_status(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=1, in_gsc=0)
    sid = add_sitemap(svc, pid, "https://ornek.com/sitemap.xml", ["https://ornek.com/a"])
    with svc.db.tx() as c:
        c.execute("UPDATE sitemaps SET status=500 WHERE id=?", (sid,))
    assert svc.sitemaps.check_health(pid) == [
        {"kind": "error", "url": "https://ornek.com/sitemap.xml", "detail_tr": "HTTP 500"}]


def test_health_stale_when_old_fetch(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=1, in_gsc=0)
    sid = add_sitemap(svc, pid, "https://ornek.com/sitemap.xml", ["https://ornek.com/a"])
    with svc.db.tx() as c:
        c.execute("UPDATE sitemaps SET fetched_at='2020-01-01T00:00:00.000Z' WHERE id=?", (sid,))
    assert svc.sitemaps.check_health(pid) == [
        {"kind": "stale", "url": "https://ornek.com/sitemap.xml", "detail_tr": "Uzun süredir yenilenmedi"}]


def test_health_fresh_sitemap_is_healthy(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=1, in_gsc=0)
    add_sitemap(svc, pid, "https://ornek.com/sitemap.xml", ["https://ornek.com/a"])
    assert svc.sitemaps.check_health(pid) == []


def test_health_ignores_sitemaps_no_longer_referenced(svc: Services) -> None:
    """Son tarama geçişinde okunmayan (robots.txt'ten/motordan/dizinden çıkmış) eski kayıt ne 404 hatası ne "eski"
    sayılır; hâlâ robots.txt'te geçen eski kayıt ise uyarı vermeye devam eder (Örnek Gezi, Örnek Vize)."""
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=1, in_gsc=0)
    add_sitemap(svc, pid, "https://ornek.com/sitemap.xml", ["https://ornek.com/a"])
    gone = add_sitemap(svc, pid, "http://ornek.com/sitemap.xml", [])
    broken = add_sitemap(svc, pid, "https://ornek.com/kaldirilan.xml", [])
    with svc.db.tx() as c:
        c.execute("UPDATE sitemaps SET fetched_at='2026-10-15T23:00:00.000Z', source='engine' WHERE id IN (?, ?)",
                  (gone, broken))
        c.execute("UPDATE sitemaps SET status=404 WHERE id=?", (broken,))
    assert svc.sitemaps.check_health(pid) == []
    with svc.db.tx() as c:
        c.execute("INSERT INTO robots_snapshots(project_id, host, fetched_at, status, body, sitemaps_json)"
                  " VALUES (?, 'ornek.com', ?, 200, 'x', ?)", (pid, now_iso(), '["http://ornek.com/sitemap.xml"]'))
    assert svc.sitemaps.check_health(pid) == [
        {"kind": "stale", "url": "http://ornek.com/sitemap.xml", "detail_tr": "Uzun süredir yenilenmedi"}]


def test_notify_health_sends_single_notification_and_dedupes_same_day(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=0, in_gsc=0)
    svc.sitemaps.notify_health(pid)
    svc.sitemaps.notify_health(pid)  # aynı gün ikinci çağrı dedupe_key ile tekilleşir
    notes = svc.notifications.list()
    assert len(notes) == 1 and notes[0]["kind"] == "sitemaps.health"


def test_notify_health_healthy_project_sends_nothing(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a", state="ok", in_sitemap=1, in_gsc=0)
    add_sitemap(svc, pid, "https://ornek.com/sitemap.xml", ["https://ornek.com/a"])
    svc.sitemaps.notify_health(pid)
    assert svc.notifications.list() == []
