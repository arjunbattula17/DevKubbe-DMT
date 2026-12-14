# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgu Motoru (Faz 5): parmak izi/tekrar çalıştırma, kümeleme, KURAL DEĞİŞTİ vs ÇÖZÜLDÜ, kapsam, öncelik."""

from __future__ import annotations

from typing import Any

from pcc.crawl.blobstore import BlobStore
from pcc.findings import coverage, model
from pcc.services import Services
from pcc.timeutil import now_iso

HOST = "ornek.test"

_YAML_V1 = """
schema: pcc.strategy/v1
key: test-bulgu
name: Test Bulgu Stratejisi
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
    detector: {type: text_length, params: {source: title, unit: chars, pass: [10, 65], warn: [5, 80], on_missing: FAIL}}
    recommendation: Title ekleyin.
"""

_YAML_V2_GEVSEK = """
schema: pcc.strategy/v1
key: test-bulgu
name: Test Bulgu Stratejisi
version: 1.1.0
category: seo
description: Test stratejisi (gevşetilmiş eşik)
applies_to:
  page_types: [blog_article]
rules:
  - id: TEST-001
    name: Title uzunluk testi
    category: seo
    severity: high
    risk: A
    detector: {type: text_length, params: {source: title, unit: chars, pass: [1, 65], warn: [1, 80], on_missing: FAIL}}
    recommendation: Title ekleyin.
"""


def _project(svc: Services, name: str = "Örnek") -> int:
    return svc.projects.create({"name": name, "primary_domain": HOST})["id"]


def _activate_v1(svc: Services) -> None:
    svc.strategies.import_text(_YAML_V1, "yaml")
    svc.strategies.activate("test-bulgu", "1.0.0")


def _add_page(svc: Services, project_id: int, path: str, title: str, *, page_type: str = "blog_article") -> int:
    blobs = BlobStore(svc.paths.blobs)
    html = f'<!doctype html><html lang="tr"><head><title>{title}</title></head><body><h1>{title}</h1></body></html>'
    html_key = blobs.put("html", html.encode())
    url = f"https://{HOST}{path}"
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at,"
            " last_checked_at, last_status) VALUES (?, ?, ?, ?, 'ok', ?, ?, ?, 200)",
            (project_id, url, path, page_type, now, now, now))
        page_id = int(cur.lastrowid)
        cur2 = c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
            " valid, fields_json, hashes_json, html_blob, extractor_version)"
            " VALUES (?, ?, 200, ?, 'text/html', ?, 10, 1, '{}', '{}', ?, 'test')",
            (page_id, now, url, len(html), html_key))
        snap_id = int(cur2.lastrowid)
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap_id, page_id))
    return page_id


def _retitle(svc: Services, page_id: int, title: str) -> None:
    row = svc.db.one("SELECT url FROM pages WHERE id=?", (page_id,))
    blobs = BlobStore(svc.paths.blobs)
    html = f'<!doctype html><html lang="tr"><head><title>{title}</title></head><body><h1>{title}</h1></body></html>'
    html_key = blobs.put("html", html.encode())
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
            " valid, fields_json, hashes_json, html_blob, extractor_version)"
            " VALUES (?, ?, 200, ?, 'text/html', ?, 10, 1, '{}', '{}', ?, 'test')",
            (page_id, now, row["url"], len(html), html_key))
        snap_id = int(cur.lastrowid)
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap_id, page_id))


def _findings(svc: Services, project_id: int) -> list[dict[str, Any]]:
    return svc.db.query("SELECT * FROM findings WHERE project_id=?", (project_id,))


def test_rerun_does_not_duplicate_finding(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")  # 4 karakter → FAIL

    svc.findings.run_project(pid)
    rows = _findings(svc, pid)
    assert len(rows) == 1
    assert rows[0]["status"] == "open"
    assert rows[0]["rule_key"] == "TEST-001"

    svc.findings.run_project(pid)  # tekrar çalıştırma
    rows = _findings(svc, pid)
    assert len(rows) == 1, "aynı bulgu tekrar oluşmamalı"


def test_cluster_groups_many_failures(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    for i in range(5):
        _add_page(svc, pid, f"/blog/{i}", "Az")

    svc.findings.run_project(pid)
    clusters = svc.findings.clusters(project_id=pid)
    assert len(clusters) == 1
    assert clusters[0]["count"] == 5


def test_resolved_when_rule_unchanged(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    page_id = _add_page(svc, pid, "/blog/a", "Kısa")

    svc.findings.run_project(pid)
    rows = _findings(svc, pid)
    assert rows[0]["status"] == "open"

    _retitle(svc, page_id, "Bu Artık Yeterince Uzun Bir Başlık Oldu")
    svc.findings.run_project(pid)
    rows = _findings(svc, pid)
    assert rows[0]["status"] == "resolved"
    assert rows[0]["resolved_at"] is not None


def test_rule_changed_is_not_resolved(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")

    svc.findings.run_project(pid)
    rows = _findings(svc, pid)
    assert rows[0]["status"] == "open"
    old_hash = rows[0]["definition_hash"]

    svc.strategies.import_text(_YAML_V2_GEVSEK, "yaml")
    svc.strategies.activate("test-bulgu", "1.1.0")
    svc.findings.run_project(pid)
    rows = _findings(svc, pid)
    assert rows[0]["status"] == "rule_changed", "kural gevşeyip geçmesi 'düzeltildi' sayılmamalı"
    assert rows[0]["definition_hash"] != old_hash


def test_reopened_after_closed(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    page_id = _add_page(svc, pid, "/blog/a", "Kısa")
    svc.findings.run_project(pid)
    rows = _findings(svc, pid)
    svc.findings.transition(rows[0]["id"], "ignored", note_tr="Elle yok sayıldı")

    svc.findings.run_project(pid)  # hâlâ FAIL, henüz yeniden açılmamalı (durum değişmedi, zaten FAIL önceden de oldu)
    rows = _findings(svc, pid)
    assert rows[0]["status"] == "reopened"

    _retitle(svc, page_id, "Bu Artık Yeterince Uzun Bir Başlık Oldu")
    svc.findings.run_project(pid)
    rows = _findings(svc, pid)
    assert rows[0]["status"] == "resolved"


def test_invalid_transition_rejected(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")
    svc.findings.run_project(pid)
    finding_id = _findings(svc, pid)[0]["id"]
    try:
        svc.findings.transition(finding_id, "resolved")  # open → resolved elle geçiş yok (motor otomatik yapar)
        raised = False
    except Exception:
        raised = True
    assert raised


def test_not_checked_without_strategy_run(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")
    # run_project hiç çağrılmadı → hâlâ KONTROL EDİLMEDİ olmalı
    cov = coverage.project_coverage(svc, pid)
    assert cov["not_checked_total"] == 1

    svc.findings.run_project(pid)
    cov = coverage.project_coverage(svc, pid)
    assert cov["not_checked_total"] == 0


def test_outdated_after_new_active_version(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")
    svc.findings.run_project(pid)
    cov = coverage.project_coverage(svc, pid)
    assert cov["outdated_total"] == 0

    svc.strategies.import_text(_YAML_V2_GEVSEK, "yaml")
    svc.strategies.activate("test-bulgu", "1.1.0")
    cov = coverage.project_coverage(svc, pid)
    assert cov["outdated_total"] == 1, "aktif sürüm değişti; eski sürümle kontrol edilen sayfa ESKİ sayılmalı"


def test_priority_prefers_critical_and_easy_risk(svc: Services) -> None:
    prio_a = model.priority(severity="critical", risk="A", reliability="reliable", in_gsc=True)
    prio_c = model.priority(severity="low", risk="C", reliability="unreliable", in_gsc=False)
    assert prio_a["score"] > prio_c["score"]


def test_manual_transition_requires_note_for_ignored(svc: Services) -> None:
    pid = _project(svc)
    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")
    svc.findings.run_project(pid)
    finding_id = _findings(svc, pid)[0]["id"]
    try:
        svc.findings.transition(finding_id, "ignored")
        raised = False
    except Exception:
        raised = True
    assert raised


def test_today_counts_all_open_and_lists_only_critical_high(svc: Services) -> None:
    pid = _project(svc)
    bos = svc.findings.today(limit=1)
    assert bos["rules_ran"] is False, "kural hiç çalışmadıysa 'bulgu yok' denmez"
    assert bos["findings"] == [] and bos["critical_count"] == 0 and bos["high_count"] == 0

    _activate_v1(svc)
    svc.strategies.add_assignment("test-bulgu", project_id=pid)
    for i in range(3):
        _add_page(svc, pid, f"/blog/{i}", "Az")  # high önemde FAIL
    svc.findings.run_project(pid)
    with svc.db.tx() as c:
        c.execute("UPDATE findings SET severity='medium' WHERE id=(SELECT min(id) FROM findings)")

    t = svc.findings.today(limit=1)
    assert t["rules_ran"] is True
    assert t["high_count"] == 2, "sayı listedeki ilk N bulguyla sınırlı olmamalı"
    assert [f["severity"] for f in t["findings"]] == ["high"], "orta önemli bulgu Bugün listesine girmez"
