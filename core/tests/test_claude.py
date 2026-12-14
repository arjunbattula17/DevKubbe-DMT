# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 14 — Claude/Terminal entegrasyonu: politika, görev paketi, onay kuyruğu, kill switch."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.claude import clone, policy
from pcc.claude.package import build_task_package, read_project_guidance
from pcc.claude.service import AutomationDisabled, ClaudeError
from pcc.crawl.blobstore import BlobStore
from pcc.services import Services
from pcc.timeutil import now_iso, utcnow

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


def _one_task(svc: Services, risk: str = "A") -> dict:
    pid = _project(svc)
    _activate(svc, risk)
    svc.strategies.add_assignment("test-gorev", project_id=pid)
    _add_page(svc, pid, "/blog/a", "Kısa")
    svc.findings.run_project(pid)
    f = svc.db.query("SELECT * FROM findings WHERE project_id=?", (pid,))[0]
    return svc.tasks.create_from_finding(f["id"], action_channel="manual")


# --- policy.py: komut/yol/ortam/diff saf fonksiyonları -------------------------------------------------

@pytest.mark.parametrize("command", [
    "DROP TABLE tasks;", "git push origin main", "git  push", "git reset --hard HEAD~1",
    "git filter-branch --force", "docker compose up -d", "ssh user@host", "coolify deploy",
    "rm -rf /var/www", "echo ok && git push",
])
def test_forbidden_commands_rejected(command: str) -> None:
    decision = policy.is_command_allowed(command)
    assert decision.allowed is False
    assert decision.rule is not None


@pytest.mark.parametrize("command", ["git status", "git diff --stat", "pytest -q", "ruff check .", "ls -la"])
def test_safe_commands_allowed(command: str) -> None:
    assert policy.is_command_allowed(command).allowed is True
    assert policy.requires_approval(command) is False


def test_unknown_command_requires_approval() -> None:
    decision = policy.is_command_allowed("npm run build")
    assert decision.allowed is True
    assert policy.requires_approval("npm run build") is True


def test_empty_command_rejected() -> None:
    assert policy.is_command_allowed("").allowed is False
    assert policy.is_command_allowed("   ").allowed is False


def test_path_outside_clone_rejected(tmp_path: Path) -> None:
    root = tmp_path / "klonlar" / "proje"
    root.mkdir(parents=True)
    assert policy.is_path_allowed("src/main.py", root).allowed is True
    assert policy.is_path_allowed("../../secrets.txt", root).allowed is False
    assert policy.is_path_allowed(str(tmp_path / "disari.txt"), root).allowed is False


def test_sensitive_filenames_rejected(tmp_path: Path) -> None:
    root = tmp_path / "klonlar" / "proje"
    root.mkdir(parents=True)
    assert policy.is_path_allowed(".env", root).allowed is False
    assert policy.is_path_allowed("config/id_rsa", root).allowed is False


def test_stripped_environment_removes_secrets() -> None:
    env = {"PATH": "/usr/bin", "GITHUB_TOKEN": "x", "DATABASE_URL": "postgres://...", "HOME": "/home/u"}
    cleaned = policy.stripped_environment(env)
    assert cleaned == {"PATH": "/usr/bin", "HOME": "/home/u"}


def test_scan_diff_empty_rejected() -> None:
    assert policy.scan_diff([], allowed_glob_patterns=()).allowed is False


def test_scan_diff_too_many_files_rejected() -> None:
    files = [f"src/f{i}.py" for i in range(30)]
    result = policy.scan_diff(files, allowed_glob_patterns=("src/*.py",), max_files=25)
    assert result.allowed is False
    assert result.file_count == 30


def test_scan_diff_sensitive_file_rejected() -> None:
    result = policy.scan_diff(["src/a.py", "migrations/0010_x.sql"], allowed_glob_patterns=())
    assert result.allowed is False
    assert "migrations/0010_x.sql" in result.sensitive_files


def test_scan_diff_outside_allowed_glob_rejected() -> None:
    result = policy.scan_diff(["src/a.py", "docs/other.md"], allowed_glob_patterns=("src/*.py",))
    assert result.allowed is False


def test_scan_diff_allowed() -> None:
    result = policy.scan_diff(["src/a.py", "src/b.py"], allowed_glob_patterns=("src/*.py",))
    assert result.allowed is True
    assert result.file_count == 2


def test_risk_for_action() -> None:
    assert policy.risk_for_action("main_merge") == "C"
    assert policy.risk_for_action("branch_push") == "B"
    assert policy.risk_for_action("command") == "A"


# --- clone.py --------------------------------------------------------------------------------------

def test_clone_plan_never_enables_real_cloning() -> None:
    plan = clone.clone_plan("ornek", 42, "Başlıkta Türkçe Karakter Var!")
    assert plan["real_cloning_enabled"] is False
    assert Path(plan["clone_path"]) == clone.clone_root() / "ornek"
    assert plan["branch_name"].startswith("pcc/T-42-")


def test_is_within_clone(tmp_path: Path) -> None:
    root = tmp_path / "klonlar"
    root.mkdir()
    inside = root / "proje" / "a.py"
    inside.parent.mkdir(parents=True)
    inside.write_text("x", encoding="utf-8")
    assert clone.is_within_clone(inside, root) is True
    assert clone.is_within_clone(tmp_path / "disari.py", root) is False


# --- package.py ------------------------------------------------------------------------------------

def test_read_project_guidance_missing_returns_none(tmp_path: Path) -> None:
    assert read_project_guidance(None) is None
    assert read_project_guidance(tmp_path / "yok") is None


def test_read_project_guidance_reads_claude_md(tmp_path: Path) -> None:
    (tmp_path / "CLAUDE.md").write_text("Kurallar burada", encoding="utf-8")
    assert read_project_guidance(tmp_path) == "Kurallar burada"


def test_build_task_package_includes_security_policy(svc: Services) -> None:
    task = _one_task(svc)
    package = build_task_package(svc.tasks.detail(task["id"]))
    assert len(package["security_policy_tr"]) == 18
    assert package["task"]["id"] == task["id"]
    assert package["project_guidance_tr"] is None


# --- service.py: kill switch -------------------------------------------------------------------------

def test_kill_switch_blocks_package_creation(svc: Services) -> None:
    task = _one_task(svc)
    svc.claude.set_kill_switch(True)
    assert svc.claude.automation_enabled() is False
    with pytest.raises(AutomationDisabled):
        svc.claude.create_package(task["id"])


def test_kill_switch_default_off(svc: Services) -> None:
    assert svc.claude.automation_enabled() is True


# --- service.py: görev paketi ----------------------------------------------------------------------

def test_create_and_get_package(svc: Services) -> None:
    task = _one_task(svc)
    result = svc.claude.create_package(task["id"])
    assert result["package"]["task"]["id"] == task["id"]
    fetched = svc.claude.get_package(result["id"])
    assert fetched["task_id"] == task["id"]
    assert fetched["package"]["task"]["id"] == task["id"]


def test_get_missing_package_raises(svc: Services) -> None:
    with pytest.raises(ClaudeError):
        svc.claude.get_package(999)


# --- service.py: onay kuyruğu -----------------------------------------------------------------------

def test_request_and_approve(svc: Services) -> None:
    task = _one_task(svc)
    approval = svc.claude.request_approval(task["id"], "branch_push", "Dal gönderimi")
    assert approval["risk"] == "B"
    assert approval["decision"] is None
    decided = svc.claude.decide(approval["id"], "approved", note_tr="tamam")
    assert decided["decision"] == "approved"
    assert decided["decided_by"] == "kullanici"


def test_risk_c_approval_requires_note(svc: Services) -> None:
    task = _one_task(svc)
    approval = svc.claude.request_approval(task["id"], "main_merge", "Main'e birleştirme")
    assert approval["risk"] == "C"
    with pytest.raises(ClaudeError):
        svc.claude.decide(approval["id"], "approved", note_tr="   ")
    decided = svc.claude.decide(approval["id"], "approved", note_tr="İnceledim, uygun")
    assert decided["decision"] == "approved"


def test_decide_twice_raises(svc: Services) -> None:
    task = _one_task(svc)
    approval = svc.claude.request_approval(task["id"], "command", "Komut")
    svc.claude.decide(approval["id"], "rejected")
    with pytest.raises(ClaudeError):
        svc.claude.decide(approval["id"], "approved")


def test_invalid_kind_raises(svc: Services) -> None:
    task = _one_task(svc)
    with pytest.raises(ClaudeError):
        svc.claude.request_approval(task["id"], "bilinmeyen", "x")


def test_list_pending_excludes_decided(svc: Services) -> None:
    task = _one_task(svc)
    a1 = svc.claude.request_approval(task["id"], "command", "birinci")
    svc.claude.request_approval(task["id"], "command", "ikinci")
    svc.claude.decide(a1["id"], "approved")
    pending = svc.claude.list_pending()
    assert len(pending) == 1
    assert pending[0]["summary_tr"] == "ikinci"


def test_approval_expires_after_timeout(svc: Services) -> None:
    task = _one_task(svc)
    t0 = utcnow()
    approval = svc.claude.request_approval(task["id"], "command", "x", now=t0)
    # Varsayılan zaman aşımı 10 dakika; 11 dakika sonra karar verilmeye çalışılırsa süresi dolmuş sayılır.
    later = t0 + timedelta(minutes=11)
    decided = svc.claude.decide(approval["id"], "approved", now=later)
    assert decided["decision"] == "expired"


def test_expire_overdue_sweeps_pending(svc: Services) -> None:
    task = _one_task(svc)
    t0 = utcnow()
    svc.claude.request_approval(task["id"], "command", "eski", now=t0)
    svc.claude.request_approval(task["id"], "command", "yeni", now=t0 + timedelta(minutes=9))
    later = t0 + timedelta(minutes=11)
    expired = svc.claude.expire_overdue(now=later)
    assert len(expired) == 1
    assert expired[0]["summary_tr"] == "eski"
    pending = svc.claude.list_pending()
    assert len(pending) == 1
    assert pending[0]["summary_tr"] == "yeni"


def test_approval_timeout_is_configurable(svc: Services) -> None:
    svc.settings.update({"claude.approval_timeout_minutes": 1})
    task = _one_task(svc)
    t0 = utcnow()
    approval = svc.claude.request_approval(task["id"], "command", "x", now=t0)
    decided = svc.claude.decide(approval["id"], "approved", now=t0 + timedelta(minutes=2))
    assert decided["decision"] == "expired"


# --- API uç noktaları --------------------------------------------------------------------------------

def test_api_kill_switch_toggle(client: TestClient) -> None:
    r = client.get("/api/claude/kill-switch")
    assert r.status_code == 200 and r.json() == {"automation_kill_switch": False}
    r = client.put("/api/claude/kill-switch", json={"enabled": True})
    assert r.status_code == 200 and r.json() == {"automation_kill_switch": True}
    r = client.get("/api/claude/kill-switch")
    assert r.json() == {"automation_kill_switch": True}


def test_api_create_package_blocked_by_kill_switch(client: TestClient, svc: Services) -> None:
    task = _one_task(svc)
    client.put("/api/claude/kill-switch", json={"enabled": True})
    r = client.post(f"/api/claude/tasks/{task['id']}/package")
    assert r.status_code == 403


def test_api_create_and_fetch_package(client: TestClient, svc: Services) -> None:
    task = _one_task(svc)
    r = client.post(f"/api/claude/tasks/{task['id']}/package")
    assert r.status_code == 200
    package_id = r.json()["id"]
    r2 = client.get(f"/api/claude/packages/{package_id}")
    assert r2.status_code == 200
    assert r2.json()["task_id"] == task["id"]


def test_api_create_package_missing_task_404(client: TestClient) -> None:
    r = client.post("/api/claude/tasks/999/package")
    assert r.status_code == 404


def test_api_approvals_list_and_decide(client: TestClient, svc: Services) -> None:
    task = _one_task(svc)
    approval = svc.claude.request_approval(task["id"], "command", "test onayı")
    r = client.get("/api/claude/approvals")
    assert r.status_code == 200
    assert any(a["id"] == approval["id"] for a in r.json())
    r2 = client.post(f"/api/claude/approvals/{approval['id']}/decide", json={"decision": "approved"})
    assert r2.status_code == 200
    assert r2.json()["decision"] == "approved"
    r3 = client.get("/api/claude/approvals")
    assert all(a["id"] != approval["id"] for a in r3.json())
