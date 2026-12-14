# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görev Motoru (Faz 6): geçiş tablosu, risk C onayı, toplu önizleme/onay, bulgu→görev bağı."""

from __future__ import annotations

import pytest

from pcc.crawl.blobstore import BlobStore
from pcc.services import Services
from pcc.tasks import model
from pcc.tasks.service import TasksError
from pcc.timeutil import now_iso

HOST = "ornek.test"

_YAML = """
schema: pcc.strategy/v1
key: test-gorev
name: Test Görev Stratejisi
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
    risk: {risk}
    detector:
      {{type: text_length, params: {{source: title, unit: chars, pass: [10, 65], warn: [5, 80], on_missing: FAIL}}}}
    recommendation: Title ekleyin.
"""


def _project(svc: Services, name: str = "Örnek") -> int:
    return svc.projects.create({"name": name, "primary_domain": HOST})["id"]


def _activate(svc: Services, risk: str = "A") -> None:
    svc.strategies.import_text(_YAML.format(risk=risk), "yaml")
    svc.strategies.activate("test-gorev", "1.0.0")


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


def _one_finding(svc: Services, project_id: int, risk: str = "A") -> dict:
    _activate(svc, risk)
    svc.strategies.add_assignment("test-gorev", project_id=project_id)
    _add_page(svc, project_id, "/blog/a", "Kısa")  # 4 karakter → FAIL
    svc.findings.run_project(project_id)
    rows = svc.db.query("SELECT * FROM findings WHERE project_id=?", (project_id,))
    assert len(rows) == 1
    return rows[0]


def _many_findings(svc: Services, project_id: int, n: int, risk: str = "A") -> list[dict]:
    """Aynı kuraldan n sayfa hatası üretir — hepsi aynı kümeye (cluster_key) düşmeli."""
    _activate(svc, risk)
    svc.strategies.add_assignment("test-gorev", project_id=project_id)
    for i in range(n):
        _add_page(svc, project_id, f"/blog/{i}", "Kısa")
    svc.findings.run_project(project_id)
    return svc.db.query("SELECT * FROM findings WHERE project_id=?", (project_id,))


# --- geçiş tablosu ----------------------------------------------------------------------------------

def test_valid_transition_chain(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="A")
    task = svc.tasks.create_from_finding(f["id"], action_channel="manual")
    assert task["status"] == "new"
    task = svc.tasks.transition(task["id"], "reviewed")
    task = svc.tasks.transition(task["id"], "planned")
    task = svc.tasks.transition(task["id"], "in_progress")  # risk A, onay gerekmez
    task = svc.tasks.transition(task["id"], "done")
    assert task["status"] == "done"
    assert task["started_at"] is not None


def test_invalid_transition_rejected(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="A")
    task = svc.tasks.create_from_finding(f["id"], action_channel="manual")
    with pytest.raises(model.InvalidTransition):
        svc.tasks.transition(task["id"], "completed")  # new -> completed doğrudan geçersiz
    with pytest.raises(model.InvalidTransition):
        svc.tasks.transition(task["id"], "verified")


def test_completed_is_terminal(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="A")
    task = svc.tasks.create_from_finding(f["id"], action_channel="manual")
    for status in ("reviewed", "planned", "in_progress", "done", "deployed", "verifying", "verified", "completed"):
        task = svc.tasks.transition(task["id"], status)
    assert task["status"] == "completed"
    with pytest.raises(model.InvalidTransition):
        svc.tasks.transition(task["id"], "new")


# --- risk C onayı -------------------------------------------------------------------------------------

def test_risk_c_cannot_start_without_approval(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="C")
    task = svc.tasks.create_from_finding(f["id"], action_channel="code_change")
    assert task["risk"] == "C"
    task = svc.tasks.transition(task["id"], "reviewed")
    task = svc.tasks.transition(task["id"], "planned")
    with pytest.raises(model.ApprovalRequired):
        svc.tasks.transition(task["id"], "in_progress")
    # Onaylanınca başlayabilir.
    svc.tasks.approve(task["id"], note_tr="Kullanıcı onayladı: düşük trafikli sayfa, güvenli.")
    task = svc.tasks.transition(task["id"], "in_progress")
    assert task["status"] == "in_progress"


def test_approve_requires_note(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="C")
    task = svc.tasks.create_from_finding(f["id"], action_channel="code_change")
    with pytest.raises(TasksError):
        svc.tasks.approve(task["id"], note_tr="")


def test_risk_a_task_does_not_need_approval(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="A")
    task = svc.tasks.create_from_finding(f["id"], action_channel="manual")
    task = svc.tasks.transition(task["id"], "reviewed")
    task = svc.tasks.transition(task["id"], "planned")
    task = svc.tasks.transition(task["id"], "in_progress")  # onaysız geçer
    assert task["status"] == "in_progress"


# --- toplu görev (kümeden) ----------------------------------------------------------------------------

def test_cluster_preview_and_bulk_task(svc: Services) -> None:
    pid = _project(svc)
    findings = _many_findings(svc, pid, 5, risk="A")
    cluster_key = findings[0]["cluster_key"]
    assert all(f["cluster_key"] == cluster_key for f in findings)  # 900 aynı hata → 1 küme senaryosunun küçüğü
    preview = svc.tasks.preview_cluster(cluster_key, pid)
    assert preview["finding_count"] == 5
    assert preview["page_count"] == 5
    task = svc.tasks.create_from_cluster(cluster_key, pid, action_channel="content_change")
    assert task["finding_count"] == 5
    assert len(task["findings"]) == 5
    # Bağlanan bulgular artık GÖREVDE; tekrar önizleme boş çıkar (hepsi göreve bağlandı).
    preview2 = svc.tasks.preview_cluster(cluster_key, pid)
    assert preview2["finding_count"] == 0
    rows = svc.db.query("SELECT status, task_id FROM findings WHERE project_id=?", (pid,))
    assert all(r["status"] == "in_task" and r["task_id"] == task["id"] for r in rows)


def test_cluster_preview_empty_rejects_task_creation(svc: Services) -> None:
    pid = _project(svc)
    with pytest.raises(TasksError):
        svc.tasks.create_from_cluster("yok-boyle-bir-kume", pid, action_channel="manual")


def test_finding_already_in_task_cannot_be_reassigned(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="A")
    svc.tasks.create_from_finding(f["id"], action_channel="manual")
    with pytest.raises(TasksError):
        svc.tasks.create_from_finding(f["id"], action_channel="manual")


# --- görev başarısız olunca bulgu yeniden açılır -------------------------------------------------------

def test_failed_task_reopens_finding(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="A")
    task = svc.tasks.create_from_finding(f["id"], action_channel="manual")
    task = svc.tasks.transition(task["id"], "reviewed")
    task = svc.tasks.transition(task["id"], "planned")
    task = svc.tasks.transition(task["id"], "in_progress")
    task = svc.tasks.transition(task["id"], "failed")
    assert task["status"] == "failed"
    row = svc.db.one("SELECT status, task_id FROM findings WHERE id=?", (f["id"],))
    assert row["status"] == "open" and row["task_id"] is None


# --- liste / pano ---------------------------------------------------------------------------------------

def test_board_has_five_columns(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="A")
    svc.tasks.create_from_finding(f["id"], action_channel="manual")
    board = svc.tasks.board(project_id=pid)
    assert len(board["columns"]) == 5
    assert sum(c["count"] for c in board["columns"]) == 1


def test_list_filters_by_status_and_risk(svc: Services) -> None:
    pid = _project(svc)
    f = _one_finding(svc, pid, risk="B")
    svc.tasks.create_from_finding(f["id"], action_channel="manual")
    assert len(svc.tasks.list(project_id=pid, status="new")) == 1
    assert len(svc.tasks.list(project_id=pid, status="done")) == 0
    assert len(svc.tasks.list(project_id=pid, risk="B")) == 1
    assert len(svc.tasks.list(project_id=pid, risk="C")) == 0
