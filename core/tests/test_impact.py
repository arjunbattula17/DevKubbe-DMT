# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Etki Ölçümü (Faz 15): önce/sonra pencere, site-geneli kontrol grubu, takvim notları,
nedensellik iddiasız dil. Yeni dış ağ isteği yoktur — mevcut DB verisi üzerinde SQL."""

from __future__ import annotations

from datetime import UTC, datetime

from pcc.crawl.blobstore import BlobStore
from pcc.gsc.ingest import ingest_page_daily, ingest_site_totals
from pcc.impact.service import ImpactError
from pcc.services import Services
from pcc.timeutil import iso, now_iso

HOST = "ornek.test"
PROPERTY = "sc-domain:ornek.test"

_YAML = """
schema: pcc.strategy/v1
key: test-etki
name: Test Etki Stratejisi
version: 1.0.0
category: seo
description: Test stratejisi
applies_to:
  page_types: [blog_article]
rules:
  - id: TEST-001
    name: Title uzunluk testi
    category: seo
    severity: high
    risk: A
    detector:
      {type: text_length, params: {source: title, unit: chars, pass: [10, 65], warn: [5, 80], on_missing: FAIL}}
    recommendation: Title ekleyin.
"""


def _project(svc: Services, *, with_gsc: bool = True) -> int:
    connections = [{"kind": "gsc", "config": {"property": PROPERTY}}] if with_gsc else []
    return svc.projects.create({"name": "Örnek", "primary_domain": HOST, "connections": connections})["id"]


def _add_page(svc: Services, project_id: int, path: str, title: str) -> int:
    blobs = BlobStore(svc.paths.blobs)
    html = f'<!doctype html><html lang="tr"><head><title>{title}</title></head><body><h1>{title}</h1></body></html>'
    html_key = blobs.put("html", html.encode())
    url = f"https://{HOST}{path}"
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at,"
            " last_checked_at, last_status) VALUES (?, ?, ?, 'blog_article', 'ok', ?, ?, ?, 200)",
            (project_id, url, path, now, now, now))
        page_id = int(cur.lastrowid)
        cur2 = c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
            " valid, fields_json, hashes_json, html_blob, extractor_version)"
            " VALUES (?, ?, 200, ?, 'text/html', ?, 10, 1, '{}', '{}', ?, 'test')",
            (page_id, now, url, len(html), html_key))
        snap_id = int(cur2.lastrowid)
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap_id, page_id))
    return page_id


def _completed_task(svc: Services, project_id: int, path: str, *, completed_at: str) -> tuple[int, str]:
    """Bir sayfaya bağlı bulgudan görev oluşturur, tamamlanana kadar geçişleri yapar, sonra
    `completed_at`'i teste uygun sabit bir tarihe çeker (gerçek akışta bu tarih `now_iso()`'dur;
    burada pencere matematiğini test edebilmek için geriye tarihlendiriliyor)."""
    svc.strategies.import_text(_YAML, "yaml")
    svc.strategies.activate("test-etki", "1.0.0")
    svc.strategies.add_assignment("test-etki", project_id=project_id)
    _add_page(svc, project_id, path, "Kısa")  # 4 karakter → FAIL
    svc.findings.run_project(project_id)
    finding = svc.db.one("SELECT * FROM findings WHERE project_id=?", (project_id,))
    task = svc.tasks.create_from_finding(finding["id"], action_channel="manual")
    for status in ("reviewed", "planned", "in_progress", "done", "deployed", "verifying", "verified", "completed"):
        task = svc.tasks.transition(task["id"], status)
    with svc.db.tx() as c:
        c.execute("UPDATE tasks SET completed_at=? WHERE id=?", (completed_at, task["id"]))
    page_url = svc.db.one("SELECT url FROM pages WHERE id=?", (finding["page_id"],))["url"]
    return task["id"], page_url


# --- ölçülemiyor durumları --------------------------------------------------------------------------


def test_not_measurable_when_task_not_completed(svc: Services) -> None:
    pid = _project(svc)
    svc.strategies.import_text(_YAML, "yaml")
    svc.strategies.activate("test-etki", "1.0.0")
    svc.strategies.add_assignment("test-etki", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")
    svc.findings.run_project(pid)
    finding = svc.db.one("SELECT * FROM findings WHERE project_id=?", (pid,))
    task = svc.tasks.create_from_finding(finding["id"], action_channel="manual")

    result = svc.impact.measure_task(task["id"])
    assert result["measurable"] is False
    assert "tamamlanmadı" in result["reason_tr"]


def test_not_measurable_without_gsc_property(svc: Services) -> None:
    pid = _project(svc, with_gsc=False)
    anchor = iso(datetime(2026, 2, 1, 12, 0, tzinfo=UTC))
    task_id, _ = _completed_task(svc, pid, "/blog/a", completed_at=anchor)

    result = svc.impact.measure_task(task_id)
    assert result["measurable"] is False
    assert "Search Console mülkü" in result["reason_tr"]


def test_not_measurable_without_any_gsc_data(svc: Services) -> None:
    pid = _project(svc)
    anchor = iso(datetime(2026, 2, 1, 12, 0, tzinfo=UTC))
    task_id, _ = _completed_task(svc, pid, "/blog/a", completed_at=anchor)

    result = svc.impact.measure_task(task_id)
    assert result["measurable"] is False
    assert "ölçülemiyor" in result["reason_tr"] or "veri yok" in result["reason_tr"]


def test_unknown_task_raises(svc: Services) -> None:
    try:
        svc.impact.measure_task(999999)
        raise AssertionError("ImpactError beklenirken hata fırlatılmadı")
    except ImpactError as e:
        assert "bulunamadı" in str(e)


# --- pencere hesaplama: sınır tarihleri dahil/hariç ---------------------------------------------------


def test_window_excludes_anchor_day_and_covers_28_days_each_side(svc: Services) -> None:
    pid = _project(svc)
    anchor_dt = datetime(2026, 2, 15, 12, 0, tzinfo=UTC)  # Pasifik tarihi: 2026-02-15 (PST, UTC-8)
    task_id, page_url = _completed_task(svc, pid, "/blog/a", completed_at=iso(anchor_dt))

    # Önce penceresi: 2026-01-18 .. 2026-02-14 (anchor hariç, 28 gün). Sonra: 2026-02-16 .. 2026-03-15.
    ingest_page_daily(svc.db, pid, PROPERTY, [
        {"date": "2026-01-18", "page": page_url, "clicks": 10, "impressions": 100, "ctr": 0.1, "position": 10.0},
        {"date": "2026-02-14", "page": page_url, "clicks": 10, "impressions": 100, "ctr": 0.1, "position": 10.0},
        # Anchor günü (2026-02-15) KASITLI OLARAK sayılmamalı: öncekine de sonrakine de girmemeli.
        {"date": "2026-02-15", "page": page_url, "clicks": 999, "impressions": 999, "ctr": 0.9, "position": 1.0},
        {"date": "2026-02-16", "page": page_url, "clicks": 20, "impressions": 100, "ctr": 0.2, "position": 5.0},
        {"date": "2026-03-15", "page": page_url, "clicks": 20, "impressions": 100, "ctr": 0.2, "position": 5.0},
        # Pencere dışı (önce başlangıcından 1 gün önce, sonra bitişinden 1 gün sonra) sayılmamalı.
        {"date": "2026-01-17", "page": page_url, "clicks": 500, "impressions": 500, "ctr": 0.5, "position": 1.0},
        {"date": "2026-03-16", "page": page_url, "clicks": 500, "impressions": 500, "ctr": 0.5, "position": 1.0},
    ])
    ingest_site_totals(svc.db, pid, PROPERTY, [
        {"date": d, "clicks": c, "impressions": 100, "ctr": 0.1, "position": 10.0}
        for d, c in [("2026-01-18", 10), ("2026-02-14", 10), ("2026-02-16", 10), ("2026-03-15", 10)]
    ])

    result = svc.impact.measure_task(task_id)
    assert result["measurable"] is True
    assert result["anchor_pacific_date"] == "2026-02-15"
    assert result["page"]["before"]["clicks"] == 20  # yalnız 18 Oca + 14 Şub
    assert result["page"]["after"]["clicks"] == 40  # yalnız 16 Şub + 15 Mar
    assert result["page"]["before"]["days"] == 2
    assert result["page"]["after"]["days"] == 2


def test_control_group_is_site_wide_total(svc: Services) -> None:
    pid = _project(svc)
    anchor_dt = datetime(2026, 2, 15, 12, 0, tzinfo=UTC)
    task_id, page_url = _completed_task(svc, pid, "/blog/a", completed_at=iso(anchor_dt))

    ingest_page_daily(svc.db, pid, PROPERTY, [
        {"date": "2026-02-01", "page": page_url, "clicks": 10, "impressions": 100, "ctr": 0.1, "position": 10.0},
        {"date": "2026-02-20", "page": page_url, "clicks": 20, "impressions": 100, "ctr": 0.2, "position": 5.0},
    ])
    # Site geneli ayrı tutulur — sayfa toplamının basit toplamı değildir (Faz 8 gerçeği).
    ingest_site_totals(svc.db, pid, PROPERTY, [
        {"date": "2026-02-01", "clicks": 1000, "impressions": 10000, "ctr": 0.1, "position": 10.0},
        {"date": "2026-02-20", "clicks": 1100, "impressions": 10000, "ctr": 0.11, "position": 10.0},
    ])

    result = svc.impact.measure_task(task_id)
    assert result["measurable"] is True
    assert result["site_control"]["before"]["clicks"] == 1000
    assert result["site_control"]["after"]["clicks"] == 1100
    assert result["site_control"]["clicks_delta_pct"] == 10.0
    assert result["page"]["clicks_delta_pct"] == 100.0
    # Sayfa artışı site genelinden belirgin şekilde fazla — ama bu bir nedensellik iddiası değil.
    assert result["relative_clicks_delta_pct"] == 90.0


def test_partial_window_is_flagged(svc: Services) -> None:
    pid = _project(svc)
    anchor_dt = datetime(2026, 2, 15, 12, 0, tzinfo=UTC)
    task_id, page_url = _completed_task(svc, pid, "/blog/a", completed_at=iso(anchor_dt))
    # Sadece 1 gün öncesi veri var — 28 günün tamamı değil.
    ingest_page_daily(svc.db, pid, PROPERTY, [
        {"date": "2026-02-14", "page": page_url, "clicks": 5, "impressions": 50, "ctr": 0.1, "position": 10.0},
    ])
    ingest_site_totals(svc.db, pid, PROPERTY, [
        {"date": "2026-02-14", "clicks": 500, "impressions": 5000, "ctr": 0.1, "position": 10.0},
    ])

    result = svc.impact.measure_task(task_id)
    assert result["measurable"] is True
    assert result["partial_window_tr"] is not None


# --- nedensellik iddiasız dil ------------------------------------------------------------------------


_FORBIDDEN_PHRASES = ("sebep oldu", "nedeniyle arttı", "nedeniyle düştü", "yüzünden", "sayesinde")


def test_measure_result_language_has_no_causal_claim(svc: Services) -> None:
    pid = _project(svc)
    anchor_dt = datetime(2026, 2, 15, 12, 0, tzinfo=UTC)
    task_id, page_url = _completed_task(svc, pid, "/blog/a", completed_at=iso(anchor_dt))
    ingest_page_daily(svc.db, pid, PROPERTY, [
        {"date": "2026-02-14", "page": page_url, "clicks": 5, "impressions": 50, "ctr": 0.1, "position": 10.0},
        {"date": "2026-02-16", "page": page_url, "clicks": 50, "impressions": 50, "ctr": 1.0, "position": 1.0},
    ])
    ingest_site_totals(svc.db, pid, PROPERTY, [
        {"date": "2026-02-14", "clicks": 500, "impressions": 5000, "ctr": 0.1, "position": 10.0},
        {"date": "2026-02-16", "clicks": 500, "impressions": 5000, "ctr": 0.1, "position": 10.0},
    ])

    result = svc.impact.measure_task(task_id)
    text = " ".join(str(v) for v in result.values() if isinstance(v, str))
    for phrase in _FORBIDDEN_PHRASES:
        assert phrase not in text.lower()
    assert "değişiklik sonrası" in result["language_note_tr"]


def test_i18n_impact_tab_strings_have_no_causal_claim() -> None:
    # tr.ts ayrı derlenir (TypeScript); burada en azından bu fazın backend tarafında üretilen tüm
    # Türkçe metinlerin nedensellik iddiası içermediği doğrulanıyor (yukarıdaki test). Bu test, i18n
    # dosyasının da aynı yasaklı ifadeleri içermediğini dosya düzeyinde kontrol eder.
    from pathlib import Path

    tr_path = Path(__file__).resolve().parents[2] / "apps" / "desktop" / "src" / "i18n" / "tr.ts"
    if not tr_path.exists():
        return  # çekirdek testleri arayüz dizini olmadan da çalışabilmeli
    content = tr_path.read_text(encoding="utf-8").lower()
    start = content.find("impacttab")
    end = content.find("searchconsole", start)
    section = content[start:end] if start != -1 and end != -1 else content
    for phrase in _FORBIDDEN_PHRASES:
        assert phrase not in section


# --- takvim notları -----------------------------------------------------------------------------------


def test_calendar_notes_include_fixed_ramadan_entries(svc: Services) -> None:
    pid = _project(svc)
    notes = svc.impact.calendar_notes(pid)
    assert any(n["kind"] == "ramadan" and n["source"] == "fixed" for n in notes)


def test_add_manual_calendar_note(svc: Services) -> None:
    pid = _project(svc)
    note = svc.impact.add_calendar_note(pid, kind="deploy", date_start="2026-02-10", date_end=None,
                                        title_tr="Yeni blog yayını")
    notes = svc.impact.calendar_notes(pid)
    assert any(n["id"] == note["id"] and n["title_tr"] == "Yeni blog yayını" for n in notes)


def test_add_calendar_note_rejects_unknown_kind(svc: Services) -> None:
    pid = _project(svc)
    try:
        svc.impact.add_calendar_note(pid, kind="not_a_kind", date_start="2026-02-10", date_end=None,
                                     title_tr="x")
        raise AssertionError("ImpactError beklenirken hata fırlatılmadı")
    except ImpactError:
        pass
