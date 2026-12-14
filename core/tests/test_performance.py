# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 11: Performans — temsilci sayfa seçimi, ölçüm (sahte istemci, gerçek ağ yok), geçmiş."""

from __future__ import annotations

from pcc.performance.client import DisabledPsiClient, FakePsiClient, PerformanceError
from pcc.services import Services
from pcc.timeutil import now_iso

_counter = [0]


def make_project(svc: Services) -> int:
    _counter[0] += 1
    return svc.projects.create({"name": f"Perf {_counter[0]}", "primary_domain": f"perf{_counter[0]}.com",
                                "connections": []})["id"]


def add_page(svc: Services, pid: int, url: str, page_type: str) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, sources_json, first_seen_at, last_seen_at, state)"
            " VALUES (?, ?, '/x', ?, '[]', ?, ?, 'ok')", (pid, url, page_type, now, now))
        return int(cur.lastrowid)


def add_traffic(svc: Services, pid: int, url: str, clicks: int) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute(
            "INSERT INTO gsc_page_daily(project_id, property, date, page, clicks, impressions, ctr, position,"
            " created_at, updated_at) VALUES (?, 'sc-domain:ornek.com', date('now'), ?, ?, ?, 0, 0, ?, ?)",
            (pid, url, clicks, clicks * 10, now, now))


def test_representative_pages_covers_types_and_traffic(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/", "home")
    add_page(svc, pid, "https://ornek.com/blog/a", "blog_article")
    add_page(svc, pid, "https://ornek.com/blog/b", "blog_article")
    add_traffic(svc, pid, "https://ornek.com/blog/b", 500)

    pages = svc.performance.representative_pages(pid)
    urls = {p["url"] for p in pages}
    assert "https://ornek.com/" in urls
    # page_type bazlı seçim: aynı tipten (blog_article) yalnızca bir örnek GROUP BY ile gelir, ama trafikli
    # sayfa (b) ayrıca eklenir çünkü henüz picked_urls'te olan "a" değildir.
    assert "https://ornek.com/blog/b" in urls


def test_measure_due_disabled_client_counts_as_failed(svc: Services) -> None:
    # Doğrudan çağrı PerformanceError fırlatır (REAL_PSI_ENABLED=False); measure_due bunu her
    # sayfa/cihaz için yakalar ve "failed" sayar, akışı durdurmaz — tek bir hata diğer ölçümleri bloklamaz.
    try:
        DisabledPsiClient().measure("https://ornek.com/", "mobile")
    except PerformanceError:
        pass
    else:
        raise AssertionError("beklenen PerformanceError")

    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/", "home")
    result = svc.performance.measure_due(pid, client=DisabledPsiClient())
    assert result["measured"] == 0
    assert result["failed"] == 2


def test_measure_due_with_fake_client_stores_history(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/", "home")
    client = FakePsiClient()
    result = svc.performance.measure_due(pid, client=client)
    assert result["measured"] == 2  # mobile + desktop
    assert result["failed"] == 0

    summary = svc.performance.summary(pid)
    home = next(p for p in summary["pages"] if p["url"] == "https://ornek.com/")
    assert home["measured"] is True
    assert home["latest"]["lcp_ms"] == 2000.0

    history = svc.performance.history(pid, url="https://ornek.com/")
    assert len(history["items"]) == 2


def test_summary_reports_unmeasured_as_not_measured(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/", "home")
    summary = svc.performance.summary(pid)
    assert summary["pages"][0]["measured"] is False
    assert summary["pages"][0]["latest"] is None
