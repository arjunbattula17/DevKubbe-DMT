# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Toplu push deploy sırası: aynı sunucudaki projeler öncekinin deploy'u bitince push edilir (git'e ve Coolify'a
çıkılmaz: push sahte, deploy kayıtları elle yazılır)."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pcc import deployqueue
from pcc.deployqueue import DeployQueue
from pcc.services import Services
from pcc.timeutil import now_iso


def _until(cond: Callable[[], bool], timeout: float = 5.0) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("koşul zamanında sağlanmadı")


@pytest.fixture
def dq(svc: Services, monkeypatch: pytest.MonkeyPatch) -> Iterator[DeployQueue]:
    q = DeployQueue(svc, poll=0.01)
    svc.deploy_queue = q
    monkeypatch.setattr(deployqueue, "APPEAR_SECONDS", 2.0)
    monkeypatch.setattr(deployqueue, "DEPLOY_SECONDS", 3.0)
    yield q
    q.stop()


@pytest.fixture
def pushes(svc: Services, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Sahte push: sıra ve zaman kaydedilir."""
    done: list[int] = []

    def fake(project_id: int, *, message: str, actor: str = "kullanici") -> dict[str, Any]:
        done.append(project_id)
        return {"project_id": project_id, "ok": True, "committed": True, "pushed": True}

    monkeypatch.setattr(svc.localrepo, "commit_push", fake)
    return done


def _server(svc: Services, name: str, host: str) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        return int(c.execute("INSERT INTO coolify_servers(name, base_url, credential_label, synced_once, created_at,"
                             " updated_at) VALUES (?, ?, ?, 1, ?, ?)",
                             (name, f"https://{host}:8000", f"coolify:{name}", now, now)).lastrowid)


def _project(svc: Services, name: str, *, server_id: int | None = None, server_ref: str | None = None) -> int:
    pid = int(svc.projects.create({"name": name, "slug": f"site-{name.lower()}", "server_ref": server_ref})["id"])
    if server_id is not None:
        now = now_iso()
        with svc.db.tx() as c:
            c.execute("INSERT INTO coolify_apps(server_id, uuid, name, project_id, first_seen_at, last_seen_at)"
                      " VALUES (?, ?, ?, ?, ?, ?)", (server_id, f"uuid-{pid}", name, pid, now, now))
    return pid


def _deploy(svc: Services, pid: int, status: str, uuid: str | None = None) -> str:
    uuid = uuid or f"dep-{pid}-{time.monotonic_ns()}"
    app_id = svc.db.scalar("SELECT id FROM coolify_apps WHERE project_id=?", (pid,))
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO coolify_deployments(app_id, deployment_uuid, status, first_seen_at, updated_at)"
                  " VALUES (?, ?, ?, ?, ?) ON CONFLICT(deployment_uuid) DO UPDATE SET status=excluded.status",
                  (app_id, uuid, status, now, now))
    return uuid


def _stage(dq: DeployQueue) -> str | None:
    snap = dq.snapshot()
    return (snap[0]["current"] or {}).get("stage") if snap else None


def _rows(svc: Services, *pids: int) -> list[dict[str, Any]]:
    return [{"project_id": p, "name": svc.db.scalar("SELECT name FROM projects WHERE id=?", (p,))} for p in pids]


def test_ayni_sunucu_sirayla_farkli_sunucu_hemen(svc: Services, dq: DeployQueue, pushes: list[int]) -> None:
    s1, s2 = _server(svc, "bir", "10.0.0.1"), _server(svc, "iki", "10.0.0.2")
    a, b, c = _project(svc, "A", server_id=s1), _project(svc, "B", server_id=s1), _project(svc, "C", server_id=s1)
    d = _project(svc, "D", server_id=s2)
    e = _project(svc, "E")  # sunucusu bilinmiyor: eskisi gibi hemen

    res = dq.run_all(_rows(svc, a, b, c, d, e), message="m", actor="kullanici")

    assert [r["project_id"] for r in res] == [a, b, c, d, e]  # sonuç listesi istek sırasında
    assert pushes == [a, d, e]
    queued = {r["project_id"]: r for r in res if r.get("queued")}
    assert set(queued) == {b, c}
    assert queued[b]["position"] == 1 and queued[c]["position"] == 2 and queued[b]["server"] == "bir"
    snap = dq.snapshot()
    assert [t["label"] for t in snap] == ["bir"]
    assert [i["name"] for i in snap[0]["items"]] == ["B", "C"]

    # A'nın deploy'u görünür, sürer: B beklemede
    dep = _deploy(svc, a, "in_progress")
    time.sleep(0.1)
    assert pushes == [a, d, e]
    _until(lambda: _stage(dq) == "deploy")
    _deploy(svc, a, "finished", dep)
    _until(lambda: pushes == [a, d, e, b])
    time.sleep(0.1)
    assert pushes == [a, d, e, b]  # C, B'nin deploy'unu bekler
    dep_b = _deploy(svc, b, "queued")
    _deploy(svc, b, "failed", dep_b)  # başarısız deploy da "bitti" sayılır
    _until(lambda: pushes == [a, d, e, b, c])
    _deploy(svc, c, "finished")
    _until(lambda: not dq.snapshot())
    note = svc.db.one("SELECT severity, body_tr FROM notifications WHERE kind='localrepo.queue_done'")
    assert note["severity"] == "success" and "B, C" in note["body_tr"]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='localrepo.deploy_queue'") == 1


def test_server_ref_ayni_sunucuyu_birlestirir(svc: Services, dq: DeployQueue, pushes: list[int]) -> None:
    s1 = _server(svc, "bir", "10.0.0.1")
    a = _project(svc, "A", server_id=s1)
    b = _project(svc, "B", server_ref="10.0.0.1")  # Coolify'da yok, ama aynı sunucu
    c = _project(svc, "C", server_ref="baska.sunucu")
    keys = dq.keys([a, b, c])
    assert keys[a] == keys[b] == ("10.0.0.1", "bir")
    assert keys[c] == ("baska.sunucu", "baska.sunucu")


def test_sunucuda_deploy_suruyorsa_ilki_de_bekler(svc: Services, dq: DeployQueue, pushes: list[int]) -> None:
    s1 = _server(svc, "bir", "10.0.0.1")
    x, a = _project(svc, "X", server_id=s1), _project(svc, "A", server_id=s1)
    dep = _deploy(svc, x, "in_progress")  # elle yapılmış başka bir push'un deploy'u

    res = dq.run_all(_rows(svc, a), message="m", actor="kullanici")
    assert res[0]["queued"] and pushes == []
    _until(lambda: _stage(dq) == "busy")
    assert dq.snapshot()[0]["current"]["name"] == "X"
    _deploy(svc, x, "finished", dep)
    _until(lambda: pushes == [a])


def test_deploy_gorunmezse_sure_sonunda_devam(svc: Services, dq: DeployQueue, pushes: list[int],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deployqueue, "APPEAR_SECONDS", 0.2)
    s1 = _server(svc, "bir", "10.0.0.1")
    a, b = _project(svc, "A", server_id=s1), _project(svc, "B", server_id=s1)
    dq.run_all(_rows(svc, a, b), message="m", actor="kullanici")
    _until(lambda: pushes == [a, b])


def test_deploy_bitmezse_sira_durur(svc: Services, dq: DeployQueue, pushes: list[int],
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deployqueue, "DEPLOY_SECONDS", 0.3)
    s1 = _server(svc, "bir", "10.0.0.1")
    a, b = _project(svc, "A", server_id=s1), _project(svc, "B", server_id=s1)
    dq.run_all(_rows(svc, a, b), message="m", actor="kullanici")
    _deploy(svc, a, "in_progress")
    _until(lambda: not dq.snapshot())
    assert pushes == [a]  # B push edilmedi
    note = svc.db.one("SELECT severity, body_tr FROM notifications WHERE kind='localrepo.queue_stopped'")
    assert note["severity"] == "warning" and "B" in note["body_tr"]
    assert svc.db.scalar("SELECT result FROM audit_logs WHERE action='localrepo.deploy_queue_stop'") == "error"


def test_basarisiz_push_bildirim_ve_sira_surer(svc: Services, dq: DeployQueue, monkeypatch: pytest.MonkeyPatch,
                                               client: TestClient) -> None:
    s1 = _server(svc, "bir", "10.0.0.1")
    a, b, c = (_project(svc, n, server_id=s1) for n in "ABC")
    done: list[int] = []

    def fake(project_id: int, *, message: str, actor: str = "kullanici") -> dict[str, Any]:
        done.append(project_id)
        if project_id == b:
            return {"project_id": b, "ok": False, "pushed": False, "error": "push başarısız: ağ"}
        return {"project_id": project_id, "ok": True, "pushed": True}

    monkeypatch.setattr(svc.localrepo, "commit_push", fake)
    monkeypatch.setattr(deployqueue, "APPEAR_SECONDS", 0.1)
    dq.run_all(_rows(svc, a, b, c), message="m", actor="kullanici")
    _until(lambda: done == [a, b, c])
    _until(lambda: not dq.snapshot())
    assert svc.db.scalar("SELECT body_tr FROM notifications WHERE kind='localrepo.push_failed'") == \
        "push başarısız: ağ"
    assert svc.db.scalar("SELECT severity FROM notifications WHERE kind='localrepo.queue_done'") == "warning"


def test_api_sira_ve_iptal(svc: Services, dq: DeployQueue, pushes: list[int], client: TestClient) -> None:
    s1 = _server(svc, "bir", "10.0.0.1")
    a, b, c = (_project(svc, n, server_id=s1) for n in "ABC")
    dq.run_all(_rows(svc, a, b, c), message="m", actor="kullanici")
    body = client.get("/api/localrepo/queue").json()
    assert [i["name"] for i in body["trains"][0]["items"]] == ["B", "C"]
    r = client.post("/api/localrepo/queue/cancel", headers={"X-PCC-Request": "1"})
    assert r.status_code == 200 and r.json()["removed"] == ["B", "C"]
    _deploy(svc, a, "finished")
    _until(lambda: not dq.snapshot())
    assert pushes == [a]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='localrepo.deploy_queue_cancel'") == 1


# ==== kalıcılık: DevKubbe/sunucu yeniden başlarsa sıra kaldığı yerden sürer (2026-11-22) ===========================
def test_yeniden_baslamada_sira_surer(svc: Services, dq: DeployQueue, pushes: list[int],
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deployqueue, "RESUME_DELAY", 0.0)
    s1 = _server(svc, "bir", "10.0.0.1")
    a, b, c = (_project(svc, n, server_id=s1) for n in "ABC")
    dq.run_all(_rows(svc, a, b, c), message="m", actor="kullanici")
    dep = _deploy(svc, a, "in_progress")
    _until(lambda: _stage(dq) == "deploy")
    dq.stop()  # ör. pcc push'u sunucuyu yeniden dağıttı
    assert pushes == [a]
    assert svc.db.scalar("SELECT value FROM app_meta WHERE key=?", (deployqueue.STATE_KEY,))

    fresh = DeployQueue(svc, poll=0.01)
    svc.deploy_queue = fresh
    try:
        assert fresh.resume() == 2
        assert [i["name"] for i in fresh.snapshot()[0]["items"]] == ["B", "C"]
        time.sleep(0.1)
        assert pushes == [a]  # A'nın deploy'u hâlâ sürüyor
        _deploy(svc, a, "finished", dep)
        _until(lambda: pushes == [a, b])
        _deploy(svc, b, "finished")
        _until(lambda: pushes == [a, b, c])
        _deploy(svc, c, "finished")
        _until(lambda: not fresh.snapshot())
        assert svc.db.scalar("SELECT value FROM app_meta WHERE key=?", (deployqueue.STATE_KEY,)) is None
        assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='localrepo.deploy_queue_resume'") == 1
    finally:
        fresh.stop()


def _state(svc: Services, items: list[dict[str, Any]], saved_at: str | None = None) -> None:
    import json

    value = json.dumps({"saved_at": saved_at or now_iso(),
                        "trains": [{"key": "10.0.0.1", "label": "bir", "user_id": None, "after": None,
                                    "items": items}]})
    with svc.db.tx() as c:
        c.execute("INSERT INTO app_meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (deployqueue.STATE_KEY, value))


def _item(svc: Services, pid: int) -> dict[str, Any]:
    return {"project_id": pid, "name": svc.db.scalar("SELECT name FROM projects WHERE id=?", (pid,)), "message": "m",
            "actor": "kullanici", "user_id": None, "user_name": None, "queued_at": now_iso()}


def test_yarida_kalan_push_yeniden_denenir(svc: Services, dq: DeployQueue, pushes: list[int],
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deployqueue, "RESUME_DELAY", 0.0)
    s1 = _server(svc, "bir", "10.0.0.1")
    b = _project(svc, "B", server_id=s1)
    _state(svc, [_item(svc, b)])
    assert dq.resume() == 1
    _until(lambda: pushes == [b])


def test_eski_sira_surdurulmez(svc: Services, dq: DeployQueue, pushes: list[int]) -> None:
    from pcc.timeutil import iso, utcnow

    s1 = _server(svc, "bir", "10.0.0.1")
    b = _project(svc, "B", server_id=s1)
    _state(svc, [_item(svc, b)], saved_at=iso(utcnow() - deployqueue.RESUME_MAX - deployqueue.timedelta(minutes=1)))
    assert dq.resume() == 0
    assert pushes == [] and not dq.snapshot()
    assert svc.db.scalar("SELECT value FROM app_meta WHERE key=?", (deployqueue.STATE_KEY,)) is None
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='localrepo.deploy_queue_expired'") == 1


def test_ajan_yoksa_push_yeniden_denenir(svc: Services, dq: DeployQueue, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deployqueue, "RESUME_DELAY", 0.0)
    monkeypatch.setattr(deployqueue, "AGENT_RETRY_EVERY", 0.01)
    s1 = _server(svc, "bir", "10.0.0.1")
    b = _project(svc, "B", server_id=s1)
    calls: list[int] = []

    def fake(project_id: int, *, message: str, actor: str = "kullanici") -> dict[str, Any]:
        calls.append(project_id)
        if len(calls) < 3:
            return {"project_id": project_id, "ok": False, "pushed": False, "agent_unavailable": True,
                    "error": "Ajan yok"}
        return {"project_id": project_id, "ok": True, "pushed": True}

    monkeypatch.setattr(svc.localrepo, "commit_push", fake)
    _state(svc, [_item(svc, b)])
    dq.resume()
    _until(lambda: len(calls) == 3)
    _until(lambda: not dq.snapshot())
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='localrepo.push_failed'") == 0
