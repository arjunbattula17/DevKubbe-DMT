# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 42: ekip iş akışı — atama, süreli üstlenme, yorumlar/@bahsetme, proje üyeliği, etkinlik akışı."""
# ruff: noqa: F811  (test_server fikstürleri parametre olarak yeniden adlandırılır)

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi.testclient import TestClient

from pcc.services import Services
from test_server import CSRF, SERVER_URL, add_user, enroll, sapp, ssvc  # noqa: F401  (fikstürler)


@contextmanager
def team(ssvc: Services, sapp) -> Iterator[dict]:
    """Yönetici (murat), düzenleyici (deniz), izleyici (izci) ve iki proje + birer görev."""
    users = {"murat": add_user(ssvc, "murat", display_name="Murat"),
             "deniz": add_user(ssvc, "deniz", role="editor", display_name="Deniz"),
             "izci": add_user(ssvc, "izci", role="viewer")}
    p1 = ssvc.projects.create({"name": "Örnek Seyahat", "production_url": "https://ornekseyahat.example"})["id"]
    p2 = ssvc.projects.create({"name": "Örnek Gezi", "production_url": "https://ornekgezi.example"})["id"]
    t1 = ssvc.tasks.create_direct(p1, cluster_key="k1", title_tr="Başlık etiketi eksik", description_tr="a",
                                  category="seo", risk="A", action_channel="code_change")["id"]
    t2 = ssvc.tasks.create_direct(p2, cluster_key="k2", title_tr="Örnek Gezi görevi", description_tr="b",
                                  category="seo", risk="A", action_channel="code_change")["id"]
    clients = {}
    for name in users:
        c = TestClient(sapp, base_url=SERVER_URL)
        c.__enter__()
        enroll(c, name)
        clients[name] = c
    try:
        yield {"u": users, "c": clients, "p1": p1, "p2": p2, "t1": t1, "t2": t2}
    finally:
        for c in clients.values():
            c.__exit__(None, None, None)


def _targets(ssvc: Services, kind: str) -> list[int | None]:
    return [r["target_user_id"] for r in ssvc.db.query("SELECT target_user_id FROM notifications WHERE kind=?",
                                                         (kind,))]


def test_assign_claim_release_and_conflict(ssvc: Services, sapp) -> None:
    with team(ssvc, sapp) as t:
        k, o, v = t["c"]["murat"], t["c"]["deniz"], t["c"]["izci"]
        deniz_id = t["u"]["deniz"]["id"]
        # yönetici Deniz'e atar → yalnız Deniz'e bildirim
        r = k.post(f"/api/tasks/{t['t1']}/assign", json={"user_id": deniz_id}, headers=CSRF)
        assert r.status_code == 200, r.text
        assert r.json()["assignee_user_id"] == deniz_id and r.json()["assignee"] == "Deniz"
        assert _targets(ssvc, "task.assigned") == [deniz_id]
        assert k.get("/api/notifications").json()["unread"] == 0  # yöneticiye gitmez
        assert any(i["kind"] == "task.assigned" for i in o.get("/api/notifications").json()["items"])
        # Deniz üstlenir → süreli kilit
        r = o.post(f"/api/tasks/{t['t1']}/claim", json={}, headers=CSRF)
        assert r.status_code == 200 and r.json()["claim_active"] is True
        # yönetici üstlenmek isterse uyarı (409), onaylarsa devralır ve Deniz'e bildirim gider
        r = k.post(f"/api/tasks/{t['t1']}/claim", json={}, headers=CSRF)
        assert r.status_code == 409 and "Deniz bu görev üzerinde çalışıyor" in r.json()["detail"]
        r = k.post(f"/api/tasks/{t['t1']}/claim", json={"force": True}, headers=CSRF)
        assert r.status_code == 200 and r.json()["assignee"] == "Murat"
        assert _targets(ssvc, "task.claim_taken") == [deniz_id]
        # başkası bırakamaz; üstlenen bırakır
        assert o.post(f"/api/tasks/{t['t1']}/release", headers=CSRF).status_code == 403
        r = k.post(f"/api/tasks/{t['t1']}/release", headers=CSRF)
        assert r.status_code == 200 and r.json()["assignee_user_id"] is None
        # izleyici değiştiremez
        assert v.post(f"/api/tasks/{t['t1']}/claim", json={}, headers=CSRF).status_code == 403
        # durum değişikliği atanan kişiye bildirilir
        k.post(f"/api/tasks/{t['t1']}/assign", json={"user_id": deniz_id}, headers=CSRF)
        assert k.post(f"/api/tasks/{t['t1']}/transition", json={"status": "reviewed"},
                      headers=CSRF).status_code == 200
        assert _targets(ssvc, "task.changed") == [deniz_id]
        # bana atananlar süzgeci
        mine = o.get("/api/tasks", params={"assignee_user_id": deniz_id}).json()
        assert [x["id"] for x in mine] == [t["t1"]]
        assert t["t2"] in [x["id"] for x in o.get("/api/tasks", params={"unassigned": True}).json()]
        # denetimde kişi adıyla görünür
        acts = k.get("/api/team/activity", params={"actor": "murat"}).json()["items"]
        assert {"task.assign", "task.claim", "task.release"} <= {a["action"] for a in acts}


def test_comments_mentions_and_soft_delete(ssvc: Services, sapp) -> None:
    with team(ssvc, sapp) as t:
        k, o, v = t["c"]["murat"], t["c"]["deniz"], t["c"]["izci"]
        deniz_id = t["u"]["deniz"]["id"]
        url = f"/api/tasks/{t['t1']}/comments"
        r = k.post(url, json={"body": "@deniz şuna bakar mısın? @yokboyle ve e-posta a@deniz.com sayılmaz"},
                   headers=CSRF)
        assert r.status_code == 201, r.text
        c1 = r.json()
        assert c1["mentions"] == ["deniz"] and c1["author"] == "murat" and c1["mine"] is True
        assert _targets(ssvc, "task.mention") == [deniz_id]
        # Deniz yanıtlar; kendi yorumu için bildirim almaz
        c2 = o.post(url, json={"body": "Baktım, düzelttim"}, headers=CSRF).json()
        assert len(_targets(ssvc, "task.mention")) == 1
        # başkasının yorumunu düzenleyemez/silemez; yönetici silebilir
        assert o.patch(f"/api/task-comments/{c1['id']}", json={"body": "x"}, headers=CSRF).status_code == 403
        assert o.delete(f"/api/task-comments/{c1['id']}", headers=CSRF).status_code == 403
        assert o.patch(f"/api/task-comments/{c2['id']}", json={"body": "Baktım, düzelttim (PCC-1)"},
                       headers=CSRF).json()["edited_at"]
        assert k.delete(f"/api/task-comments/{c2['id']}", headers=CSRF).status_code == 200
        listed = o.get(url).json()
        assert [c["deleted"] for c in listed] == [False, True] and listed[1]["body"] is None
        # satır silinmez (kural 2)
        assert ssvc.db.scalar("SELECT body FROM task_comments WHERE id=?", (c2["id"],)).startswith("Baktım")
        # izleyici yorum yazamaz
        assert v.post(url, json={"body": "merhaba"}, headers=CSRF).status_code == 403
        assert k.get(f"/api/tasks/{t['t1']}").json()["comment_count"] == 1


def test_project_membership_limits_what_editor_sees(ssvc: Services, sapp) -> None:
    with team(ssvc, sapp) as t:
        k, o = t["c"]["murat"], t["c"]["deniz"]
        deniz_id = t["u"]["deniz"]["id"]
        # düzenleyici kendi erişimini değiştiremez
        assert o.put(f"/api/users/{deniz_id}/projects", json={"all_projects": True},
                     headers=CSRF).status_code == 403
        r = k.put(f"/api/users/{deniz_id}/projects", json={"all_projects": False, "project_ids": [t["p1"]]},
                  headers=CSRF)
        assert r.status_code == 200 and r.json()["project_ids"] == [t["p1"]]
        ssvc.notifications.create("job.failed", "Örnek Gezi işi", severity="error", project_id=t["p2"])
        assert [p["id"] for p in o.get("/api/projects").json()] == [t["p1"]]
        assert len(k.get("/api/projects").json()) == 2
        assert o.get(f"/api/projects/{t['p2']}").status_code == 404
        assert o.get("/api/tasks", params={"project_id": t["p2"]}).status_code == 404
        assert [x["id"] for x in o.get("/api/tasks").json()] == [t["t1"]]
        assert o.get(f"/api/tasks/{t['t2']}").status_code == 404
        assert o.post(f"/api/tasks/{t['t2']}/comments", json={"body": "x"}, headers=CSRF).status_code == 404
        assert all(i["project_id"] != t["p2"] for i in o.get("/api/notifications").json()["items"])
        assert all(a["project_id"] != t["p2"] for a in o.get("/api/team/activity",
                                                              params={"include_system": True}).json()["items"])
        # üyesi olmadığı projedeki göreve atanamaz; bahsedilse de bildirim gitmez
        r = k.post(f"/api/tasks/{t['t2']}/assign", json={"user_id": deniz_id}, headers=CSRF)
        assert r.status_code == 400 and "üyesi değil" in r.json()["detail"]
        k.post(f"/api/tasks/{t['t2']}/comments", json={"body": "@deniz"}, headers=CSRF)
        assert _targets(ssvc, "task.mention") == []
        # atama listesi o projeyi görebilenleri verir
        names = {m["username"] for m in k.get("/api/team/members", params={"project_id": t["p2"]}).json()}
        assert names == {"murat", "izci"}
        # boş liste + tüm projeler kapalı reddedilir
        r = k.put(f"/api/users/{deniz_id}/projects", json={"all_projects": False, "project_ids": []}, headers=CSRF)
        assert r.status_code == 400


def test_project_membership_covers_side_endpoints(ssvc: Services, sapp) -> None:
    """Güvenlik denetimi: /api/projects/<id> altında olmayan uç noktalar da proje üyeliğine uyar."""
    from pcc.timeutil import now_iso

    with team(ssvc, sapp) as t:
        k, o = t["c"]["murat"], t["c"]["deniz"]
        p1, p2 = t["p1"], t["p2"]
        r = k.put(f"/api/users/{t['u']['deniz']['id']}/projects", json={"all_projects": False, "project_ids": [p1]},
                  headers=CSRF)
        assert r.status_code == 200
        now = now_iso()
        with ssvc.db.tx() as c:
            page2 = int(c.execute("INSERT INTO pages(project_id, url, path, page_type, state, last_status,"
                                  " first_seen_at, last_seen_at, last_checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                  (p2, "https://ornekgezi.example/a", "/a", "page", "ok", 200, now, now, now)
                                  ).lastrowid or 0)
        # sayfa ayrıntısı ve anlık görüntü
        assert k.get(f"/api/pages/{page2}").status_code == 200
        assert o.get(f"/api/pages/{page2}").status_code == 404
        # işler: liste, ayrıntı, kayıt
        j1, _ = ssvc.queue.enqueue("performance.measure", project_id=p1, payload={"project_id": p1})
        j2, _ = ssvc.queue.enqueue("performance.measure", project_id=p2, payload={"project_id": p2})
        j0, _ = ssvc.queue.enqueue("backup.create", payload={})
        seen = {j["id"] for j in o.get("/api/jobs").json()}
        assert j1 in seen and j0 in seen and j2 not in seen
        assert j2 in {j["id"] for j in k.get("/api/jobs").json()}
        assert o.get(f"/api/jobs/{j2}").status_code == 404
        assert o.get(f"/api/jobs/{j2}/logs").status_code == 404
        assert o.get(f"/api/jobs/{j1}").status_code == 200
        # iş başlatma: üyesi olmadığı proje (gövde ya da payload) reddedilir
        r = o.post("/api/jobs", json={"kind": "performance.measure", "project_id": p2,
                                      "payload": {"project_id": p2}}, headers=CSRF)
        assert r.status_code == 404 and "üyesi değilsiniz" in r.json()["detail"]
        r = o.post("/api/jobs", json={"kind": "performance.measure", "project_id": p1,
                                      "payload": {"project_id": p2}}, headers=CSRF)
        assert r.status_code == 404
        # denetim kaydı: başka projenin ve başkasının oturum kayıtları gizli
        ssvc.audit.record("test.p2", "Örnek Gezi kaydı", project_id=p2)
        ssvc.audit.record("test.p1", "Örnek Seyahat kaydı", project_id=p1)
        rows = o.get("/api/audit").json()
        actions = {a["action"] for a in rows}
        assert "test.p1" in actions and "test.p2" not in actions
        assert all(a["actor"] == "deniz" for a in rows if a["action"].startswith("auth."))
        assert any(a["action"] == "auth.login" and a["actor"] == "deniz" for a in rows)
        admin_rows = k.get("/api/audit").json()
        assert "test.p2" in {a["action"] for a in admin_rows}
        assert any(a["action"].startswith("auth.") and a["actor"] != "murat" for a in admin_rows)
        # arama
        assert {x["project_id"] for x in k.get("/api/search", params={"q": "gezi"}).json()} == {p2}
        assert o.get("/api/search", params={"q": "gezi"}).json() == []
        # Trafik paneli ve olaylar
        assert k.get(f"/api/gsc/panel/{p2}").status_code == 200
        assert o.get(f"/api/gsc/panel/{p2}").status_code == 400
        assert o.get(f"/api/gsc/panel/{p1}").status_code == 200
        ssvc.notifications.create("gsc.data_arrived", "Örnek Gezi verisi", project_id=p2)
        assert any(e["project_id"] == p2 for e in k.get("/api/gsc/events").json())
        assert all(e["project_id"] != p2 for e in o.get("/api/gsc/events").json())
        # Kontrol Takvimi: okuma süzülür, yazma reddedilir
        item2 = ssvc.agenda.create({"title": "Örnek Gezi kontrolü", "project_id": p2, "due_date": "2026-12-01"})["id"]
        item0 = ssvc.agenda.create({"title": "Genel kontrol", "due_date": "2026-12-01"})["id"]
        ids = {i["id"] for i in o.get("/api/calendar/items").json()["items"]}
        assert item0 in ids and item2 not in ids
        assert item2 in {i["id"] for i in k.get("/api/calendar/items").json()["items"]}
        r = o.post("/api/calendar/items", json={"title": "x", "project_id": p2, "due_date": "2026-12-01"},
                   headers=CSRF)
        assert r.status_code == 404 and "üyesi değilsiniz" in r.json()["detail"]
        assert o.post(f"/api/calendar/items/{item2}/status", json={"status": "yapildi"},
                      headers=CSRF).status_code == 400
        assert ssvc.agenda.get(item2)["status"] == "bekliyor"
        assert o.post("/api/calendar/items", json={"title": "y", "project_id": p1, "due_date": "2026-12-01"},
                      headers=CSRF).status_code == 200
        # etki notu ve strateji ataması
        r = o.post("/api/impact/calendar", json={"project_id": p2, "kind": "deploy", "date_start": "2026-11-01",
                                                 "title_tr": "x"}, headers=CSRF)
        assert r.status_code == 404
        r = o.post("/api/strategy-assignments", json={"strategy_key": "yok", "project_id": p2}, headers=CSRF)
        assert r.status_code == 404
        r = o.post("/api/strategy-assignments", json={"strategy_key": "yok"}, headers=CSRF)
        assert r.status_code == 403
        # alarmlar ve uptime
        with ssvc.db.tx() as c:
            c.execute("INSERT INTO uptime_checks(project_id, url, checked_at, status, ok, elapsed_ms)"
                      " VALUES (?,?,?,?,?,?)", (p2, "https://ornekgezi.example/", now, 200, 1, 10))
        assert [s["project_id"] for s in k.get("/api/uptime").json()["summary"]] == [p2]
        assert o.get("/api/uptime").json()["summary"] == []


def test_desktop_mode_comments_work_but_claim_needs_server(client: TestClient, svc: Services) -> None:
    pid = svc.projects.create({"name": "Yerel", "production_url": "https://yerel.example"})["id"]
    tid = svc.tasks.create_direct(pid, cluster_key="k", title_tr="Yerel görev", description_tr="a",
                                  category="seo", risk="A", action_channel="code_change")["id"]
    r = client.post(f"/api/tasks/{tid}/comments", json={"body": "Not: yarın bakılacak"})
    assert r.status_code == 201 and r.json()["author"] == "kullanici" and r.json()["mine"] is True
    assert client.post(f"/api/tasks/{tid}/claim", json={}).status_code == 400
    assert client.get("/api/team/members").json() == []
    assert client.get("/api/tasks").status_code == 200
