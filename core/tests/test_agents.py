# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 44/45: ajan yetenekleri ve çağrı merkezi. Sunucu ve "kişinin bilgisayarı" (masaüstü çekirdeği) aynı
süreçte TestClient ile konuşur; gerçek Claude, tarayıcı, Chrome ya da GitHub kullanılmaz (sahte çalıştırıcılar,
geçici git depoları)."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import wait_for
from pcc.agents import caps
from pcc.agents.hub import AgentCallCancelled, AgentCallError, AgentHub, AgentUnavailable
from pcc.auth import AgentInfo
from pcc.claude.runner import FakeClaudeRunner
from pcc.indexing.chrome import FakeRequester
from pcc.services import Services
from pcc.uitest import runner as uitest_runner
from test_claude_fix import open_code_task
from test_indexing import PROPERTY, make_project
from test_server import CSRF, SERVER_URL, add_user, enroll, sapp, ssvc, web  # noqa: F401 — pytest fikstürleri


def _git(path: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(path), *args], check=True, stdin=subprocess.DEVNULL, capture_output=True)
    return out.stdout.decode().strip()


def make_clone(tmp_path: Path, name: str = "depo") -> tuple[Path, Path]:
    """Çıplak uzak depo + ana dalda, upstream'i ayarlı çalışma kopyası."""
    origin = tmp_path / f"{name}-origin.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(origin)], check=True, stdin=subprocess.DEVNULL,
                   capture_output=True)
    work = tmp_path / name
    work.mkdir()
    _git(work, "init", "-b", "main")
    _git(work, "config", "user.email", "deniz@ornek.com")
    _git(work, "config", "user.name", "Deniz")
    (work / "dosya.txt").write_text("ilk\n", encoding="utf-8")
    _git(work, "add", ".")
    _git(work, "commit", "-m", "ilk")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-u", "origin", "main")
    return work, origin


# ==== yetenekler ===============================================================================================
def test_caps_effective_is_reported_and_granted() -> None:
    assert caps.effective(["repo:ornekseyahat", "claude", "chrome-gsc"], ["repo:*", "claude"]) == [
        "claude", "repo:ornekseyahat"]
    assert caps.effective(["repo:ornekseyahat"], ["repo:ornekumre"]) == []
    assert caps.clean(["repo:../x", "repo:Büyük", "bilinmeyen", "uitest"]) == ["uitest"]
    assert caps.label_tr("repo:ornekseyahat") == "ornekseyahat deposu"


# ==== çağrı merkezi (birim) =======================================================================================
def _agent(aid: int, user_id: int, granted: tuple[str, ...]) -> AgentInfo:
    return AgentInfo(aid, f"PC-{aid}", user_id, f"kisi{user_id}", granted)


def test_hub_unavailable_then_call_roundtrip(ssvc: Services) -> None:  # noqa: F811
    hub: AgentHub = ssvc.hub
    uid = add_user(ssvc, "deniz", role="editor")["id"]
    with pytest.raises(AgentUnavailable, match="çevrimiçi değil"):
        hub.call("ping", needs=(caps.CLAUDE,), user_id=uid)

    agent = _agent(1, uid, (caps.CLAUDE,))
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO agents(id, name, user_id, token_hash, capabilities_json, created_at)"
                  " VALUES (1, 'PC-1', ?, 'x', '[\"claude\"]', '2026-10-21T00:00:00.000Z')", (uid,))
    hub.touch(agent, reported=[caps.CLAUDE])
    assert hub.can_serve((caps.CLAUDE,), user_id=uid)
    assert not hub.can_serve((caps.UITEST,), user_id=uid)
    assert "UI testi" in hub.missing_tr((caps.UITEST,), user_id=uid)

    seen: list[dict] = []

    def agent_side() -> None:
        call = hub.next_call(agent, wait=5)
        assert call is not None and call["method"] == "ping"
        hub.post_events(1, call["id"], [{"type": "progress", "text": "yarı"}])
        hub.complete(1, call["id"], {"pong": True})

    t = threading.Thread(target=agent_side)
    t.start()
    out = hub.call("ping", {"x": 1}, needs=(caps.CLAUDE,), user_id=uid, on_event=seen.append, timeout=10)
    t.join()
    assert out == {"pong": True}
    assert seen == [{"type": "progress", "text": "yarı"}]
    # bildirilen yetenekler sunucuda saklanır (ajan çevrimdışıyken de görünür)
    assert ssvc.db.scalar("SELECT reported_json FROM agents WHERE id=1") == '["claude"]'


def test_hub_admin_only_call_skips_editor_agent(ssvc: Services) -> None:  # noqa: F811
    """Güvenlik denetimi 2026-11: sunucuya ait, projeler arası veri taşıyan çağrı (Gündem Radarı claude.ask)
    kendine `claude` yeteneği veren düzenleyicinin ajanına gitmez."""
    hub: AgentHub = ssvc.hub
    editor = add_user(ssvc, "deniz", role="editor")["id"]
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO agents(id, name, user_id, token_hash, capabilities_json, created_at)"
                  " VALUES (7, 'PC-7', ?, 'z', '[\"claude\"]', '2026-10-21T00:00:00.000Z')", (editor,))
    hub.touch(_agent(7, editor, (caps.CLAUDE,)), reported=[caps.CLAUDE])
    assert hub.can_serve((caps.CLAUDE,))
    assert not hub.can_serve((caps.CLAUDE,), admin_only=True)
    with pytest.raises(AgentUnavailable, match="yönetici ajanı"):
        hub.call("claude.ask", needs=(caps.CLAUDE,), admin_only=True, claim_wait=1)
    assert hub.next_call(_agent(7, editor, (caps.CLAUDE,)), wait=0) is None

    admin = add_user(ssvc, "murat", role="admin")["id"]
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO agents(id, name, user_id, token_hash, capabilities_json, created_at)"
                  " VALUES (8, 'PC-8', ?, 'w', '[\"claude\"]', '2026-10-21T00:00:00.000Z')", (admin,))
    hub.touch(_agent(8, admin, (caps.CLAUDE,)), reported=[caps.CLAUDE])
    assert hub.can_serve((caps.CLAUDE,), admin_only=True)


def test_hub_failure_and_cancel(ssvc: Services) -> None:  # noqa: F811
    hub: AgentHub = ssvc.hub
    uid = add_user(ssvc, "deniz", role="editor")["id"]
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO agents(id, name, user_id, token_hash, capabilities_json, created_at)"
                  " VALUES (2, 'PC-2', ?, 'y', '[\"uitest\"]', '2026-10-21T00:00:00.000Z')", (uid,))
    agent = _agent(2, uid, (caps.UITEST,))
    hub.touch(agent, reported=[caps.UITEST])

    def failing() -> None:
        call = hub.next_call(agent, wait=5)
        hub.fail(2, call["id"], "Tarayıcı açılamadı")

    t = threading.Thread(target=failing)
    t.start()
    with pytest.raises(AgentCallError, match="Tarayıcı açılamadı"):
        hub.call("uitest.check", needs=(caps.UITEST,), timeout=10)
    t.join()

    cancel = threading.Event()

    def cancelled_agent() -> None:
        call = hub.next_call(agent, wait=5)
        cancel.set()
        for _ in range(50):
            if hub.post_events(2, call["id"], [])["cancel"]:
                hub.fail(2, call["id"], "Kullanıcı iptal etti")
                return
            time.sleep(0.1)

    t = threading.Thread(target=cancelled_agent)
    t.start()
    with pytest.raises(AgentCallCancelled):
        hub.call("uitest.check", needs=(caps.UITEST,), timeout=10, check_cancel=cancel.is_set)
    t.join()


def test_hub_repo_caps_follow_project_membership(ssvc: Services) -> None:  # noqa: F811
    hub: AgentHub = ssvc.hub
    pid = make_project(ssvc)
    slug = ssvc.projects.get(pid)["slug"]
    uid = add_user(ssvc, "deniz", role="editor")["id"]
    with ssvc.db.tx() as c:
        c.execute("UPDATE users SET all_projects=0 WHERE id=?", (uid,))
        c.execute("INSERT INTO agents(id, name, user_id, token_hash, capabilities_json, created_at)"
                  " VALUES (3, 'PC-3', ?, 'z', '[\"repo:*\"]', '2026-10-21T00:00:00.000Z')", (uid,))
    agent = _agent(3, uid, (caps.REPO_ANY,))
    hub.touch(agent, reported=[caps.repo_cap(slug)])
    assert not hub.can_serve((caps.repo_cap(slug),), user_id=uid)  # üye değil: deposu olsa da işi almaz
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO project_members(project_id, user_id, added_at) VALUES (?, ?, ?)",
                  (pid, uid, "2026-10-21T00:00:00.000Z"))
    hub.refresh()
    assert hub.can_serve((caps.repo_cap(slug),), user_id=uid)


def test_worker_gate_keeps_job_waiting_for_agent(ssvc: Services) -> None:  # noqa: F811
    pid = make_project(ssvc)
    job_id, _ = ssvc.queue.enqueue("uitest.run", project_id=pid, payload={"project_id": pid})
    got = ssvc.queue.claim("sunucu000001", exclude_kinds=set(), busy_resources=set(), gate=ssvc.worker._agent_gate)
    assert got is None
    job = ssvc.queue.get(job_id)
    assert job["status"] == "queued"
    assert job["progress_text"].startswith("Ajan bekleniyor") and "UI testi" in job["progress_text"]
    assert job["error"] is None


# ==== uçtan uca: sunucu + Deniz'in bilgisayarı ======================================================================
@pytest.fixture
def team(web: TestClient, ssvc: Services, sapp, svc: Services, tmp_path: Path,  # noqa: F811
         monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    """Yönetici + düzenleyici Deniz; Deniz kendi bilgisayarını (masaüstü çekirdeği `svc`) bağlar."""
    monkeypatch.setattr(uitest_runner, "real_ui_test_enabled", lambda: False)
    svc.agent_executor.claude_available = lambda: False
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    add_user(ssvc, "deniz", role="editor")
    deniz = TestClient(sapp, base_url=SERVER_URL)
    enroll(deniz, "deniz")
    pid = make_project(ssvc)
    slug = ssvc.projects.get(pid)["slug"]
    r = deniz.post("/api/auth/agents", json={"name": "Deniz'in dizüstü", "capabilities": [
        "repo:*", "claude", "uitest", "chrome-gsc"]}, headers=CSRF)
    assert r.status_code == 201, r.text
    reg = r.json()
    assert reg["capabilities"] == ["claude", "repo:*", "uitest"]  # Google işi yalnız yöneticinin kararı

    def client() -> TestClient:
        return TestClient(sapp, base_url=SERVER_URL,
                          headers={"Authorization": f"Bearer {svc.agent_client._token()}"})

    svc.agent_client._client = client  # type: ignore[method-assign]
    work, origin = make_clone(tmp_path)
    svc.agent_client.map_repo(slug, str(work))
    svc.agent_client.configure(SERVER_URL, reg["token"])
    assert wait_for(lambda: ssvc.hub.can_serve((caps.repo_cap(slug),)), timeout=15)
    try:
        yield {"deniz": deniz, "admin": web, "pid": pid, "slug": slug, "work": work, "origin": origin,
               "agent_id": reg["agent_id"], "client": client}
    finally:
        svc.agent_client.stop()
        deniz.close()


def test_scheduler_pauses_while_connected(team: dict, svc: Services) -> None:
    assert svc.scheduler.paused()
    assert svc.scheduler.run_due() == []
    assert svc.agent_client.status()["scheduler_paused"] is True


def test_release_center_through_own_agent(team: dict, ssvc: Services, svc: Services) -> None:  # noqa: F811
    deniz, work = team["deniz"], team["work"]
    body = deniz.get("/api/localrepo/pending").json()
    assert body["mode"] == "agent"
    row = next(r for r in body["repos"] if r["project_id"] == team["pid"])
    assert row["agent_name"] == "Deniz'in dizüstü" and row["branch"] == "main" and row["dirty_count"] == 0
    assert "path" in row  # yol ajanın bilgisayarındaki değerdir; sunucuya kaydedilmez
    assert ssvc.db.scalar("SELECT local_repo_path FROM projects WHERE id=?", (team["pid"],)) in (None, "")

    (work / "dosya.txt").write_text("ilk\nikinci\n", encoding="utf-8")
    r = deniz.post(f"/api/localrepo/{team['pid']}/commit-push", json={"confirm": True, "message": "Deneme"},
                  headers=CSRF)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] and out["committed"] and out["pushed"], out
    assert _git(team["origin"], "log", "-1", "--format=%an %s") == "Deniz Deneme"  # Deniz'in git kimliği
    audit = ssvc.db.one("SELECT actor, details_json FROM audit_logs WHERE action='localrepo.commit_push'"
                        " ORDER BY id DESC LIMIT 1")
    assert audit["actor"] == "deniz" and "dizüstü" in audit["details_json"]
    # yönetici bu projeyi kendi bilgisayarında tanıtmadı: onda "tanımsız" görünür
    admin_view = team["admin"].get("/api/localrepo/pending").json()
    assert any(u["project_id"] == team["pid"] for u in admin_view["unconfigured"])


def test_ui_test_runs_on_agent_browser(team: dict, ssvc: Services, svc: Services,  # noqa: F811
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    fake = uitest_runner.FakeUiTestRunner()
    monkeypatch.setattr(uitest_runner, "real_ui_test_enabled", lambda: True)
    monkeypatch.setattr(uitest_runner, "default_runner", lambda *a, **k: fake)
    svc.agent_client._caps = (0.0, [])
    assert wait_for(lambda: ssvc.hub.can_serve((caps.UITEST,)), timeout=40)
    out = ssvc.uitest.run(team["pid"], urls=["https://ornek.com/"])
    assert out["checked"] > 0 and out["ok"] == out["checked"]
    assert {c[0] for c in fake.calls} == {"https://ornek.com/"}
    assert ssvc.uitest.engine_enabled()


def test_chrome_report_reads_on_admin_granted_agent(team: dict, ssvc: Services, svc: Services) -> None:  # noqa: F811
    for s in (ssvc, svc):  # Chrome okuması deneysel ayarla açılır (varsayılan kapalı)
        s.settings.update({"experimental.chrome_automation": True})
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: {"indekste": 120, "disinda": 30, "guncelleme": "21.10.2026", "nedenler": [], "gecmis": []}})
    svc.agent_client._caps = (0.0, [])
    time.sleep(0.5)
    assert not ssvc.hub.can_serve((caps.CHROME_GSC,))  # bildirdi ama yetki verilmedi
    r = team["admin"].put(f"/api/agents/{team['agent_id']}/capabilities",
                          json={"capabilities": ["repo:*", "uitest", "chrome-gsc"]}, headers=CSRF)
    assert r.status_code == 200, r.text
    r = team["deniz"].put(f"/api/agents/{team['agent_id']}/capabilities", json={"capabilities": ["chrome-gsc"]},
                         headers=CSRF)
    assert r.status_code == 403  # düzenleyici yetki veremez
    assert wait_for(lambda: ssvc.hub.can_serve((caps.CHROME_GSC,)), timeout=40)
    out = ssvc.indexing.read_google_reports([team["pid"]])
    assert out == {"read": [team["pid"]], "errors": []}
    assert ssvc.db.scalar("SELECT in_index FROM engine_index_stats WHERE project_id=? AND engine='google'",
                          (team["pid"],)) == 120


def test_play_console_reads_on_admin_granted_agent(team: dict, ssvc: Services, svc: Services) -> None:  # noqa: F811
    """Faz 48b: Play Console okuması sunucuda "chrome-gsc" yetkili ajana gider; sonuç, bildirim ve denetim kaydı
    sunucuda yazılır. Ajanın kendi okuyucusu taklittir (gerçek Chrome yok)."""
    from pcc.appstore.console import LOGIN_MSG, FakePlayConsoleReader

    for s in (ssvc, svc):  # Chrome okuması deneysel ayarla açılır (varsayılan kapalı)
        s.settings.update({"experimental.chrome_automation": True})
    listing = ssvc.appstore.add(team["pid"], "android", "com.ornek.umre", "Umre")
    svc.indexing.requester = FakeRequester()  # ajan "chrome-gsc" bildirsin
    svc.appstore.console.reader = FakePlayConsoleReader({"com.ornek.umre": {
        "hesap": 0, "developer_id": "555", "app_id": "497", "link_source": "list", "app_status": "in_review",
        "app_status_text": "İncelemede",
        "publishing": {"measured": True, "in_review": ["Üretim · 1.0 (1)"], "ready": [], "not_sent": [],
                       "rejected": []},
        "policy": {"measured": True, "issues": [{"key": "veri guvenligi", "title": "Veri güvenliği",
                                                 "status_code": "action_required", "status_text": "İşlem gerekli",
                                                 "severity": "warning", "deadline": "2026-11-15",
                                                 "deadline_text": "15 Kas 2026", "detail": None}]}}})
    svc.agent_client._caps = (0.0, [])
    team["admin"].put(f"/api/agents/{team['agent_id']}/capabilities",
                      json={"capabilities": ["repo:*", "uitest", "chrome-gsc"]}, headers=CSRF)
    assert wait_for(lambda: ssvc.hub.can_serve((caps.CHROME_GSC,)), timeout=40)
    assert ssvc.registry.get("appstore.console").agent_needs(ssvc, {}, None).needs == (caps.CHROME_GSC,)
    out = ssvc.appstore.console.read_all()
    assert out == {"apps": 1, "read": 1, "failed": 0, "issues_new": 1}
    c = ssvc.appstore.views.detail(listing["id"])["console"]
    assert c["status_code"] == "in_review" and c["active_issues"] == 1
    assert ssvc.db.scalar("SELECT count(*) FROM notifications WHERE kind='appstore.policy'") == 1
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='agent.playconsole.read'") == 1
    # ajanda giriş yoksa sunucuda Türkçe ileti; iş çökmez
    svc.appstore.console.reader = FakePlayConsoleReader(logged_in=False)
    assert ssvc.appstore.console.read_all()["error_tr"] == LOGIN_MSG
    # düzenleyici Play Console okumasını başlatamaz (dış hesap / ortak Chrome)
    assert team["deniz"].post("/api/apps/console/read", json={}, headers=CSRF).status_code == 403


def test_blog_refresh_and_publish_on_server(team: dict, ssvc: Services, svc: Services,  # noqa: F811
                                            tmp_path: Path) -> None:
    """Faz 67: sunucuda Blog Merkezi yenilenir ve yayına alır. Kaynak ana dalın kopyasıdır; dosya isteyenin
    bilgisayarında ajanla değişir, kopya push'a kadar taslak kalır ve yazı "push bekliyor" görünür."""
    from pcc.crawl import gitsnapshot
    from test_blog_sources import _kurban_repo

    pid, deniz = team["pid"], team["deniz"]
    snap = _kurban_repo(tmp_path / "kopya")
    (snap / gitsnapshot.MARKER).write_text("{}", encoding="utf-8")
    _kurban_repo(team["work"])
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO repo_mirrors(project_id, remote_url, default_branch, mirror_path, head_sha,"
                  " snapshot_sha, snapshot_path, snapshot_at) VALUES (?,?,?,?,?,?,?,?)",
                  (pid, "https://github.com/ornek/site.git", "main", str(tmp_path / "ayna.git"), "abc", "abc",
                   str(snap), "2020-01-01T00:00:00.000Z"))
    r = deniz.post("/api/blog/refresh-all", headers=CSRF)
    assert r.status_code == 200, r.text
    body = deniz.get(f"/api/blog/{pid}/posts").json()
    assert body["source"]["adapter"] == "ts_post_files" and body["source"]["can_publish"] is True
    assert deniz.post(f"/api/blog/{pid}/refresh", headers=CSRF).status_code == 200
    # yönetici bu projeyi kendi bilgisayarında bağlamadı: onun için yayına alma kapalı
    assert team["admin"].get(f"/api/blog/{pid}/posts").json()["source"]["can_publish"] is False
    target = team["work"] / "src" / "data" / "blog" / "posts" / "aile.ts"
    pre = deniz.post(f"/api/blog/{pid}/publish", json={"slugs": ["aile"]}, headers=CSRF).json()
    assert pre["applied"] is False and pre["publishable"] == ["aile"]
    assert b"draft: true" in target.read_bytes()                     # önizleme dosyaya dokunmaz
    r = deniz.post(f"/api/blog/{pid}/publish", json={"slugs": ["aile"], "confirm": True}, headers=CSRF)
    assert r.status_code == 200 and r.json()["applied"] is True, r.text
    assert b"draft: true" not in target.read_bytes()
    assert b"draft: true" in (snap / "src" / "data" / "blog" / "posts" / "aile.ts").read_bytes()
    aile = next(p for p in deniz.get(f"/api/blog/{pid}/posts").json()["posts"] if p["slug"] == "aile")
    assert aile["status"] == "draft" and aile["state"] == "push_pending" and "push_pending" in aile["flags"]
    audit = ssvc.db.one("SELECT actor, summary_tr FROM audit_logs WHERE action='blog.publish' ORDER BY id DESC")
    assert audit["actor"] == "deniz" and "dizüstü" in audit["summary_tr"]


def test_blog_image_and_strategy_on_server(team: dict, ssvc: Services, svc: Services,  # noqa: F811
                                           tmp_path: Path) -> None:
    """Faz 70: sunucuda görsel gerekli denetimi kopyadaki nesne kimlikleriyle yapılır; görsel ve makale stratejisi
    isteyenin bilgisayarındaki çalışma kopyasına ajanla yazılır. Kopya push'a kadar eskiyi gösterir."""
    import base64
    import json

    from pcc.blog import strategy
    from pcc.crawl import gitsnapshot
    from test_blog_sources import _kurban_repo
    from test_blog_strategy import full_text

    pid, deniz = team["pid"], team["deniz"]
    snap = _kurban_repo(tmp_path / "kopya")
    (snap / gitsnapshot.MARKER).write_text("{}", encoding="utf-8")
    (snap / gitsnapshot.BLOBS).write_text(json.dumps({"src/assets/blog/adina-bagis.jpg": "aa",
                                                      "src/assets/blog/aile.jpg": "aa"}), encoding="utf-8")
    _kurban_repo(team["work"])
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO repo_mirrors(project_id, remote_url, default_branch, mirror_path, head_sha,"
                  " snapshot_sha, snapshot_path, snapshot_at) VALUES (?,?,?,?,?,?,?,?)",
                  (pid, "https://github.com/ornek/site.git", "main", str(tmp_path / "ayna.git"), "abc", "abc",
                   str(snap), "2020-01-01T00:00:00.000Z"))
    assert deniz.post(f"/api/blog/{pid}/refresh", headers=CSRF).status_code == 200
    aile = next(p for p in deniz.get(f"/api/blog/{pid}/posts").json()["posts"] if p["slug"] == "aile")
    assert aile["image"]["state"] == "gerekli" and aile["image"]["reason"] == "ayni_icerik"
    jpg = b"\xff\xd8\xff\xe0" + b"yeni" * 30
    r = deniz.post(f"/api/blog/{pid}/posts/aile/image", json={"data": base64.b64encode(jpg).decode()}, headers=CSRF)
    assert r.status_code == 200, r.text
    assert r.json()["agent_name"].startswith("Deniz'in dizüstü")
    assert (team["work"] / "src" / "assets" / "blog" / "aile.jpg").read_bytes() == jpg
    assert (snap / "src" / "assets" / "blog" / "aile.jpg").read_bytes() != jpg     # kopyaya yazılmaz
    aile = next(p for p in deniz.get(f"/api/blog/{pid}/posts").json()["posts"] if p["slug"] == "aile")
    assert aile["image"]["state"] == "eklendi"                                    # push bekliyor
    # Makale stratejisi: kopyada yok; Deniz kaydeder, kopya aynı içeriği gösterince bekleyen kayıt kalkar.
    row = next(x for x in deniz.get("/api/blog-strategies").json() if x["project_id"] == pid)
    assert row["state"] == "yok" and row["source"] == "kopya" and row["can_edit"] is True
    admin_row = next(x for x in team["admin"].get("/api/blog-strategies").json() if x["project_id"] == pid)
    assert admin_row["can_edit"] is False          # yönetici bu projeyi kendi bilgisayarında bağlamadı
    r = deniz.put(f"/api/blog-strategies/{pid}", json={"content": full_text()}, headers=CSRF)
    assert r.status_code == 200, r.text
    assert (team["work"] / strategy.FILENAME).read_text(encoding="utf-8") == strategy.validate(full_text())
    row = next(x for x in deniz.get("/api/blog-strategies").json() if x["project_id"] == pid)
    assert row["state"] == "tam" and row["pending"] is True and row["pending_by"] == "deniz"
    (snap / strategy.FILENAME).write_text(strategy.validate(full_text()), encoding="utf-8")
    row = next(x for x in deniz.get("/api/blog-strategies").json() if x["project_id"] == pid)
    assert row["state"] == "tam" and row["pending"] is False


def test_claude_fix_runs_on_starters_agent(team: dict, ssvc: Services, svc: Services) -> None:  # noqa: F811
    svc.agent_executor.claude_available = lambda: True
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "duzeltildi\n"})
    svc.agent_client._caps = (0.0, [])
    assert wait_for(lambda: ssvc.hub.can_serve((caps.CLAUDE,)), timeout=40)
    open_code_task(ssvc, team["pid"])
    r = team["deniz"].post(f"/api/claude/projects/{team['pid']}/fix-runs", headers=CSRF)
    assert r.status_code == 200, r.text
    run_id = r.json()["run_id"]
    assert run_id, r.json()
    payload = ssvc.queue.get(ssvc.db.scalar("SELECT job_id FROM claude_fix_runs WHERE id=?", (run_id,)))["payload"]
    assert payload["user_id"] == ssvc.db.scalar("SELECT id FROM users WHERE username='deniz'")
    assert ssvc.claude_fix.run_job(run_id)["status"] == "tamam"
    run = ssvc.claude_fix.get_run(run_id)
    assert run["agent_name"].startswith("Deniz'in dizüstü") and run["started_by"] == "deniz"
    assert [f["path"] for f in run["changed_files"]] == ["dosya.txt"]
    assert "duzeltildi" in run["diff_text"]
    # yönetici geri alamaz (dosyalar Deniz'in bilgisayarında); Deniz geri alır, yama sunucuda da saklanır
    r = team["admin"].post(f"/api/claude/fix-runs/{run_id}/revert", json={"confirm": True}, headers=CSRF)
    assert r.status_code == 400 and "sahibi" in r.json()["detail"]
    r = team["deniz"].post(f"/api/claude/fix-runs/{run_id}/revert", json={"confirm": True}, headers=CSRF)
    assert r.status_code == 200, r.text
    assert r.json()["reverted"] == ["dosya.txt"]
    assert (team["work"] / "dosya.txt").read_text(encoding="utf-8") == "ilk\n"
    assert "duzeltildi" in (ssvc.paths.data / "claude-runs" / f"{run_id}.patch").read_text(encoding="utf-8")


def test_claude_fix_refuses_dirty_team_copy(team: dict, ssvc: Services, svc: Services) -> None:  # noqa: F811
    svc.agent_executor.claude_available = lambda: True
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "x\n"})
    svc.agent_client._caps = (0.0, [])
    assert wait_for(lambda: ssvc.hub.can_serve((caps.CLAUDE,)), timeout=40)
    (team["work"] / "yarim.txt").write_text("commit edilmedi\n", encoding="utf-8")
    task_id = open_code_task(ssvc, team["pid"])
    run_id = team["deniz"].post(f"/api/claude/projects/{team['pid']}/fix-runs", headers=CSRF).json()["run_id"]
    out = ssvc.claude_fix.run_job(run_id)
    assert out["status"] == "hata" and "commit edilmemiş" in out["error_tr"]
    assert ssvc.db.scalar("SELECT status FROM tasks WHERE id=?", (task_id,)) != "failed"


def test_team_agents_list_hides_secrets(team: dict, ssvc: Services) -> None:  # noqa: F811
    rows = team["deniz"].get("/api/team/agents").json()
    me = next(r for r in rows if r["id"] == team["agent_id"])
    assert me["online"] and me["username"] == "deniz"
    assert "token_hash" not in me and "path" not in str(me)
    assert team["deniz"].get("/api/agents/list").status_code == 403
    r = team["deniz"].delete(f"/api/auth/agents/{team['agent_id']}", headers=CSRF)
    assert r.status_code == 200
    assert ssvc.db.scalar("SELECT revoked_at FROM agents WHERE id=?", (team["agent_id"],))


# ==== Faz 45: Google girişi sunucuda, tarayıcı yöneticinin bilgisayarında ========================================
@pytest.fixture
def admin_agent(web: TestClient, ssvc: Services, sapp, svc: Services) -> Iterator[dict]:  # noqa: F811
    svc.agent_executor.claude_available = lambda: False
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    reg = web.post("/api/auth/agents", json={"name": "Ofis", "capabilities": ["repo:*"]}, headers=CSRF).json()
    svc.agent_client._client = lambda: TestClient(  # type: ignore[method-assign]
        sapp, base_url=SERVER_URL, headers={"Authorization": f"Bearer {svc.agent_client._token()}"})
    svc.agent_client.configure(SERVER_URL, reg["token"])
    uid = ssvc.db.scalar("SELECT id FROM users WHERE username='yonetici'")
    assert wait_for(lambda: ssvc.hub.can_serve((), user_id=uid), timeout=15)
    try:
        yield {"admin": web}
    finally:
        svc.agent_client.stop()


def test_google_login_on_server_uses_admins_browser(admin_agent: dict, ssvc: Services, svc: Services) -> None:  # noqa: F811
    import json as _json
    import urllib.request
    from urllib.parse import parse_qs, urlsplit

    import httpx2

    from test_indexing import ACCESS, CLIENT_SECRET, REFRESH, id_token

    ssvc.indexing.google.set_client_secret(CLIENT_SECRET)
    forms: list[dict[str, list[str]]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        forms.append(parse_qs(request.content.decode()))
        return httpx2.Response(200, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
                                          "scope": "https://www.googleapis.com/auth/webmasters openid email",
                                          "id_token": id_token("yonetici@ornek.com")})

    ssvc.indexing.google.transport = httpx2.MockTransport(handler)
    opened: list[str] = []
    svc.indexing.google.open_browser = opened.append
    r = admin_agent["admin"].post("/api/indexing/google/login", headers=CSRF)
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "waiting" and r.json()["where"] == "agent"
    assert wait_for(lambda: bool(opened), timeout=20)
    q = parse_qs(urlsplit(opened[0]).query)
    assert "client_secret" not in opened[0] and q["code_challenge_method"] == ["S256"]
    redirect = q["redirect_uri"][0]
    assert redirect.startswith("http://127.0.0.1:")
    # sunucu durumu adresi ve bilgisayarı gösterir
    assert wait_for(lambda: (ssvc.indexing.google.status()["login"].get("auth_url") or "").startswith(
        "https://accounts.google.com/"), timeout=10)
    with urllib.request.urlopen(f"{redirect}?code=kod-9&state={q['state'][0]}", timeout=5) as resp:
        assert resp.status == 200
    assert wait_for(lambda: ssvc.indexing.google.status()["login"]["state"] == "done", timeout=20)
    form = forms[0]
    assert form["code"] == ["kod-9"] and form["redirect_uri"] == [redirect] and form["code_verifier"][0]
    assert form["client_secret"] == ["GOCSPX-gizli-istemci-0001"]
    st = ssvc.indexing.google.status()
    assert st["connected"] and st["email"] == "yonetici@ornek.com"
    assert not svc.indexing.google.connected()  # belirteç yöneticinin bilgisayarına yazılmaz
    row = ssvc.db.one("SELECT actor, details_json FROM audit_logs WHERE action='google.login'")
    assert row["actor"] == "yonetici" and _json.loads(row["details_json"])["agent"] == "Ofis"


def test_google_login_on_server_without_agent_explains(web: TestClient, ssvc: Services) -> None:  # noqa: F811
    from test_indexing import CLIENT_SECRET

    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    ssvc.indexing.google.set_client_secret(CLIENT_SECRET)
    r = web.post("/api/indexing/google/login", headers=CSRF)
    assert r.status_code == 400 and "Yerel ajan" in r.json()["detail"]
