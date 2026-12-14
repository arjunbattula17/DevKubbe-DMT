# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 33: segment kırılımı, GSC × tarama kesişimi (sorunlu sayfalar) ve deploy zaman çizelgesi."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from pcc.gsc import analysis
from pcc.gsc.ingest import ingest_dim_daily, ingest_page_daily, ingest_site_totals
from pcc.gsc.panel import PanelError
from pcc.services import Services
from pcc.timeutil import now_iso
from test_traffic import END, make_project, span

ALFA = "sc-domain:alfa.com"


def add_page_full(svc: Services, pid: int, url: str, *, state: str = "ok", last_status: int | None = 200,
                  in_sitemap: int = 1, robots: str | None = None, x_robots: str | None = None,
                  canonical: list[str] | None = None, verdict: str | None = None) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        page_id = c.execute(
            "INSERT INTO pages(project_id, url, path, sources_json, in_sitemap, in_gsc, first_seen_at,"
            " last_seen_at, state, last_status, last_checked_at) VALUES (?, ?, ?, '[]', ?, 0, ?, ?, ?, ?, ?)",
            (pid, url, url, in_sitemap, now, now, state, last_status, now)).lastrowid
        fields = {"robots": robots, "x_robots": x_robots, "canonical": canonical or []}
        snap_id = c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, fields_json, extractor_version)"
            " VALUES (?, ?, ?, ?, 'v1')", (page_id, now, last_status or 0, json.dumps(fields))).lastrowid
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap_id, page_id))
        if verdict is not None:
            c.execute(
                "INSERT INTO url_inspection_latest(project_id, url, property, source, verdict)"
                " VALUES (?, ?, ?, 'pcc', ?)", (pid, url, ALFA, verdict))
    return page_id


def add_commit(svc: Services, pid: int, sha: str, committed_at: str, subject: str = "deploy") -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO repo_commits(project_id, sha, committed_at, author, subject, detected_at)"
                  " VALUES (?, ?, ?, 'murat', ?, ?)", (pid, sha, committed_at, subject, now_iso()))


@pytest.fixture
def alfa(svc: Services) -> int:
    return make_project(svc, "Alfa", "alfa.com", ALFA)


# --- classify_page ----------------------------------------------------------------------------------------------

def test_classify_removed_is_critical() -> None:
    page = {"url": "https://a.com/x", "state": "removed", "last_status": None, "in_sitemap": True,
            "verdict": "PASS", "noindex": False, "canonical_url": None}
    assert analysis.classify_page(page, clicks=5, impressions=10) == {"severity": "critical", "reason": "removed"}


@pytest.mark.parametrize("status", [404, 500, 0])
def test_classify_http_error_is_critical(status: int) -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": status, "in_sitemap": True,
            "verdict": "PASS", "noindex": False, "canonical_url": None}
    assert analysis.classify_page(page, 1, 1) == {"severity": "critical", "reason": "http-error"}


def test_classify_noindex_with_clicks_is_critical() -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": 200, "in_sitemap": True,
            "verdict": "PASS", "noindex": True, "canonical_url": None}
    assert analysis.classify_page(page, clicks=3, impressions=10) == {"severity": "critical",
                                                                       "reason": "noindex-with-clicks"}


def test_classify_noindex_without_clicks_is_none() -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": 200, "in_sitemap": True,
            "verdict": "PASS", "noindex": True, "canonical_url": None}
    assert analysis.classify_page(page, clicks=0, impressions=10) is None


def test_classify_canonical_mismatch_with_clicks_is_critical() -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": 200, "in_sitemap": True,
            "verdict": "PASS", "noindex": False, "canonical_url": "https://a.com/y"}
    assert analysis.classify_page(page, clicks=2, impressions=5) == {
        "severity": "critical", "reason": "canonical-mismatch-with-clicks"}


def test_classify_canonical_same_url_is_fine() -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": 200, "in_sitemap": True,
            "verdict": "PASS", "noindex": False, "canonical_url": "https://a.com/x"}
    assert analysis.classify_page(page, clicks=2, impressions=5) is None


def test_classify_redirect_is_warning() -> None:
    page = {"url": "https://a.com/x", "state": "redirect", "last_status": 301, "in_sitemap": True,
            "verdict": None, "noindex": False, "canonical_url": None}
    assert analysis.classify_page(page, 0, 4) == {"severity": "warning", "reason": "redirect"}


def test_classify_blocked_is_warning() -> None:
    page = {"url": "https://a.com/x", "state": "blocked", "last_status": None, "in_sitemap": True,
            "verdict": None, "noindex": False, "canonical_url": None}
    assert analysis.classify_page(page, 0, 4) == {"severity": "warning", "reason": "blocked"}


def test_classify_not_indexed_with_impressions_is_warning() -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": 200, "in_sitemap": True,
            "verdict": "NEUTRAL", "noindex": False, "canonical_url": None}
    assert analysis.classify_page(page, 0, 7) == {"severity": "warning", "reason": "not-indexed"}


def test_classify_not_in_sitemap_with_impressions_is_warning() -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": 200, "in_sitemap": False,
            "verdict": "PASS", "noindex": False, "canonical_url": None}
    assert analysis.classify_page(page, 0, 7) == {"severity": "warning", "reason": "not-in-sitemap"}


def test_classify_not_crawled_with_impressions_is_info() -> None:
    assert analysis.classify_page(None, clicks=0, impressions=12) == {"severity": "info", "reason": "not-crawled"}


def test_classify_not_crawled_without_traffic_is_none() -> None:
    assert analysis.classify_page(None, clicks=0, impressions=0) is None


def test_classify_healthy_page_is_none() -> None:
    page = {"url": "https://a.com/x", "state": "ok", "last_status": 200, "in_sitemap": True,
            "verdict": "PASS", "noindex": False, "canonical_url": None}
    assert analysis.classify_page(page, 10, 50) is None


# --- segments ----------------------------------------------------------------------------------------------------

def test_segments_device_position_is_impression_weighted(svc: Services, alfa: int) -> None:
    ingest_site_totals(svc.db, alfa, ALFA, [{"date": d, "clicks": 5, "impressions": 100, "ctr": 0.05,
                                             "position": 8.0} for d in span(28, END)])
    ingest_dim_daily(svc.db, alfa, ALFA, "device",
                     [{"date": d, "value": "MOBILE", "clicks": 8, "impressions": 100, "ctr": 0.08, "position": 5.0}
                      for d in span(28, END)] +
                     [{"date": d, "value": "DESKTOP", "clicks": 2, "impressions": 20, "ctr": 0.1, "position": 20.0}
                      for d in span(28, END)])
    out = analysis.segments(svc, alfa, days=28)
    assert out["empty"] is False
    rows = {r["value"]: r for r in out["device"]["rows"]}
    assert rows["MOBILE"]["clicks"] == 28 * 8
    assert rows["MOBILE"]["position"] == pytest.approx(5.0)
    assert rows["DESKTOP"]["position"] == pytest.approx(20.0)
    assert out["coverage"]["days_with_data"] == 28


def test_segments_coverage_shorter_than_requested(svc: Services, alfa: int) -> None:
    ingest_site_totals(svc.db, alfa, ALFA, [{"date": d, "clicks": 1, "impressions": 10, "ctr": 0.1, "position": 8.0}
                                            for d in span(28, END)])
    ingest_dim_daily(svc.db, alfa, ALFA, "device",
                     [{"date": d, "value": "MOBILE", "clicks": 1, "impressions": 10, "ctr": 0.1, "position": 8.0}
                      for d in span(10, END)])
    out = analysis.segments(svc, alfa, days=28)
    assert out["coverage"]["days_requested"] == 28
    assert out["coverage"]["days_with_data"] == 10


def test_segments_empty_without_google_property(svc: Services) -> None:
    beta = make_project(svc, "Beta", "beta.com")
    assert analysis.segments(svc, beta, days=28) == {"empty": True}


# --- issues --------------------------------------------------------------------------------------------------------

def test_issues_finds_critical_and_warning(svc: Services, alfa: int) -> None:
    ingest_site_totals(svc.db, alfa, ALFA, [{"date": d, "clicks": 1, "impressions": 10, "ctr": 0.1, "position": 8.0}
                                            for d in span(28, END)])
    ingest_page_daily(svc.db, alfa, ALFA,
                      [{"date": d, "page": "https://alfa.com/noindex", "clicks": 3, "impressions": 20,
                        "ctr": 0.15, "position": 4.0} for d in span(28, END)] +
                      [{"date": d, "page": "https://alfa.com/not-indexed", "clicks": 0, "impressions": 15,
                        "ctr": 0, "position": 30.0} for d in span(28, END)] +
                      [{"date": d, "page": "https://alfa.com/healthy", "clicks": 5, "impressions": 20,
                        "ctr": 0.25, "position": 2.0} for d in span(28, END)])
    add_page_full(svc, alfa, "https://alfa.com/noindex", robots="noindex, follow", verdict="PASS")
    add_page_full(svc, alfa, "https://alfa.com/not-indexed", verdict="NEUTRAL")
    add_page_full(svc, alfa, "https://alfa.com/healthy", verdict="PASS")
    out = analysis.issues(svc, alfa, days=28)
    by_page = {r["page"]: r for r in out["rows"]}
    assert by_page["https://alfa.com/noindex"]["severity"] == "critical"
    assert by_page["https://alfa.com/not-indexed"]["severity"] == "warning"
    assert "https://alfa.com/healthy" not in by_page
    assert out["counts"] == {"critical": 1, "warning": 1, "info": 0}


def test_issues_empty_without_google_property(svc: Services) -> None:
    beta = make_project(svc, "Beta", "beta.com")
    out = analysis.issues(svc, beta, days=28)
    assert out == {"empty": True, "rows": [], "counts": {"critical": 0, "warning": 0, "info": 0}}


# --- timeline --------------------------------------------------------------------------------------------------

def test_timeline_marks_recent_deploy_as_pending(svc: Services, alfa: int) -> None:
    today = date.today()
    add_commit(svc, alfa, "deadbeef", f"{today.isoformat()}T10:00:00+03:00")
    out = analysis.timeline(svc, alfa, days=28)
    assert len(out["deploy_impact"]) == 1
    assert out["deploy_impact"][0]["pending"] is True
    assert out["deploy_impact"][0]["after"] is None


def test_timeline_computes_before_after_when_data_exists(svc: Services, alfa: int) -> None:
    deploy_day = END - timedelta(days=10)
    before_days = [(deploy_day - timedelta(days=i)).isoformat() for i in range(1, 8)]
    after_days = [(deploy_day + timedelta(days=i)).isoformat() for i in range(1, 8)]
    ingest_site_totals(svc.db, alfa, ALFA, [{"date": d, "clicks": 3, "impressions": 30, "ctr": 0.1, "position": 8.0}
                                            for d in before_days + after_days + [deploy_day.isoformat()]])
    add_commit(svc, alfa, "cafef00d", f"{deploy_day.isoformat()}T09:00:00+03:00")
    # Pencere bugünden geriye sayılır; sabit tarihli veri her gün geride kalır (2026-12-10'da 60 gün yetmedi).
    out = analysis.timeline(svc, alfa, days=(date.today() - deploy_day).days + 30)
    impact = out["deploy_impact"][0]
    assert impact["pending"] is False
    assert impact["before"]["clicks"] == 3 * 7
    assert impact["after"]["clicks"] == 3 * 7


def test_timeline_unknown_project_raises(svc: Services) -> None:
    with pytest.raises(PanelError):
        analysis.timeline(svc, 999999, days=28)


# --- uç noktalar -----------------------------------------------------------------------------------------------

def test_segments_endpoint(client: TestClient, svc: Services, alfa: int) -> None:
    ingest_site_totals(svc.db, alfa, ALFA, [{"date": d, "clicks": 1, "impressions": 10, "ctr": 0.1, "position": 8.0}
                                            for d in span(28, END)])
    r = client.get(f"/api/gsc/panel/{alfa}/segments", params={"days": 28})
    assert r.status_code == 200
    data = r.json()
    assert data["empty"] is False
    # gsc_dim_daily'de hiç veri yok: kapsam sıfır, kural 6 — "sağlıklı" denmez, "ölçülmedi" görünür.
    assert data["coverage"]["days_with_data"] == 0
    assert data["device"]["rows"] == []


def test_issues_and_timeline_endpoints_unknown_project(client: TestClient) -> None:
    assert client.get("/api/gsc/panel/999999/issues").status_code == 400
    assert client.get("/api/gsc/panel/999999/timeline").status_code == 400
