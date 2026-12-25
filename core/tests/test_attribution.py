# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 41: kimlik ve atıf — kim yaptı (iş başlatan, onay/karar alanları, kişiye özel bildirim, git kimliği)."""

# ruff: noqa: F811  (test_server fikstürleri parametre olarak yeniden adlandırılır)
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from pcc.auth import AuthInputError
from pcc.context import current_user, job_actor, resolve_actor
from pcc.jobs.registry import JobSpec
from pcc.services import Services
from test_server import CSRF, SERVER_URL, add_user, enroll, sapp, ssvc  # noqa: F401  (fikstürler)


def _as(username: str, user_id: int = 99):
    return current_user.set(SimpleNamespace(username=username, user_id=user_id))


def test_resolve_actor_outside_request_keeps_placeholder() -> None:
    assert resolve_actor("kullanici") == "kullanici"
    assert resolve_actor("bulgu-motoru") == "bulgu-motoru"
    token = job_actor.set("deniz")
    try:
        assert resolve_actor("kullanici") == "deniz"
        assert resolve_actor("pcc") == "pcc"  # sistem adları değişmez
    finally:
        job_actor.reset(token)


def test_job_carries_requester_into_actions(ssvc: Services) -> None:
    seen: dict = {}

    def handler(ctx):
        seen["actor"] = resolve_actor("kullanici")
        ctx.svc.audit.record("test.sistem", "Sistem işlemi")
        ctx.svc.audit.record("test.kullanici", "Kullanıcı işlemi", actor_type="user", actor="kullanici")
        return {}

    ssvc.registry.register(JobSpec(kind="test.atif", title_tr="Atıf denemesi", handler=handler))
    token = _as("deniz")
    try:
        job_id, _ = ssvc.queue.enqueue("test.atif")
    finally:
        current_user.reset(token)
    assert ssvc.queue.summary(job_id)["created_by"] == "deniz"
    job = ssvc.db.one("SELECT * FROM jobs WHERE id=?", (job_id,))
    ssvc.worker._run(job)
    assert ssvc.queue.summary(job_id)["status"] == "completed"
    assert seen["actor"] == "deniz"
    details = json.loads(ssvc.db.scalar("SELECT details_json FROM audit_logs WHERE action='test.sistem'"))
    assert details["baslatan"] == "deniz"
    assert ssvc.db.scalar("SELECT actor FROM audit_logs WHERE action='test.kullanici'") == "deniz"
    assert job_actor.get() is None  # iş bitince bağlam temizlenir


def test_decisions_record_real_user(ssvc: Services) -> None:
    pid = ssvc.projects.create({"name": "Örnek Seyahat", "production_url": "https://ornekseyahat.example"})["id"]
    token = _as("deniz")
    try:
        task = ssvc.tasks.create_direct(pid, cluster_key="k1", title_tr="Deneme", description_tr="a",
                                        category="seo", risk="C", action_channel="manual")
        ssvc.tasks.approve(task["id"], note_tr="uygun")
        ssvc.tasks.transition(task["id"], "reviewed")
    finally:
        current_user.reset(token)
    d = ssvc.tasks.detail(task["id"])
    assert d["created_by"] == "deniz" and d["approved_by"] == "deniz"
    actors = {r["actor"] for r in ssvc.db.query("SELECT actor FROM task_history WHERE task_id=?", (task["id"],))}
    assert actors == {"deniz"}


def test_notification_read_state_is_per_user(ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    add_user(ssvc, "deniz", role="editor")
    nid = ssvc.notifications.create("job.failed", "Deneme bildirimi", severity="error")
    with TestClient(sapp, base_url=SERVER_URL) as a, TestClient(sapp, base_url=SERVER_URL) as e:
        enroll(a, "yonetici")
        enroll(e, "deniz")
        before = e.get("/api/notifications").json()["unread"]
        assert a.post("/api/notifications/read", json={"ids": [nid]}, headers=CSRF).json()["marked"] == 1
        assert a.get("/api/notifications").json()["unread"] == before - 1
        assert e.get("/api/notifications").json()["unread"] == before  # Deniz için hâlâ okunmadı
        item = next(i for i in e.get("/api/notifications").json()["items"] if i["id"] == nid)
        assert item["read_at"] is None
        assert e.post("/api/notifications/read", json={}, headers=CSRF).status_code == 200
        assert e.get("/api/notifications").json()["unread"] == 0
    # genel okundu alanı değişmez (masaüstü kipine geçişte bozulmasın)
    assert ssvc.db.scalar("SELECT read_at FROM notifications WHERE id=?", (nid,)) is None


def test_git_identity_is_admin_managed_and_unique(ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    deniz = add_user(ssvc, "deniz", role="editor")
    with TestClient(sapp, base_url=SERVER_URL) as a, TestClient(sapp, base_url=SERVER_URL) as e:
        enroll(a, "yonetici")
        enroll(e, "deniz")
        body = {"github_login": "@DenizOrnek1",
                "git_emails": ["Deniz@Example.com ", "1234+DenizOrnek1@users.noreply.github.com"]}
        # kendi git kimliğini bile düzenleyici değiştiremez (commit'leri başkasının adına bağlayamasın)
        assert e.patch(f"/api/users/{deniz['id']}", json=body, headers=CSRF).status_code == 403
        r = a.patch(f"/api/users/{deniz['id']}", json=body, headers=CSRF)
        assert r.status_code == 200, r.text
        assert r.json()["github_login"] == "DenizOrnek1"
        assert r.json()["git_emails"] == ["1234+denizornek1@users.noreply.github.com", "deniz@example.com"]
        me = a.get("/api/auth/me").json()
        r = a.patch(f"/api/users/{me['id']}", json={"github_login": "denizornek1"}, headers=CSRF)
        assert r.status_code == 400 and "başka bir kullanıcıya bağlı" in r.json()["detail"]
        r = a.patch(f"/api/users/{me['id']}", json={"git_emails": ["deniz@example.com"]}, headers=CSRF)
        assert r.status_code == 400 and "deniz" in r.json()["detail"]
    assert ssvc.auth.find_by_git(email="DENIZ@example.com")["username"] == "deniz"
    assert ssvc.auth.find_by_git(login="denizornek1")["username"] == "deniz"
    assert ssvc.auth.find_by_git(email="yok@example.com") is None
    for bad in ({"github_login": "-kotu"}, {"git_emails": ["eposta-degil"]}):
        with pytest.raises(AuthInputError):
            ssvc.auth.update_user(deniz["id"], actor="test", **bad)
    # boş değer bağlantıyı kaldırır
    assert ssvc.auth.update_user(deniz["id"], github_login="", git_emails=[], actor="test")["github_login"] is None
