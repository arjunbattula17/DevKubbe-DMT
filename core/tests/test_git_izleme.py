# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 43 — sunucuda git izleme: push'u kişiye bağlama (GitHub push hesabı > commit e-postası), PCC-<id> ile görev
bağlantısı ve otomatik YAYINDA, takvim/blog kaynağının ana dalın salt-okunur kopyasından okunması, belirtecin
komut satırına ve API yanıtına hiç çıkmaması. Ağa çıkılmaz: uzak depo yerel klasördür, GitHub API'si yamalanır."""
# ruff: noqa: F811  (test_server fikstürleri parametre olarak yeniden adlandırılır)

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
from fastapi.testclient import TestClient

from pcc.crawl import github, gitsnapshot, gitwatch
from pcc.services import Services
from pcc.timeutil import parse_iso
from test_server import CSRF, add_user, enroll, sapp, ssvc, web  # noqa: F401  (fikstürler)

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git kurulu değil")
REMOTE = "https://example.invalid/site.git"
TOKEN = "github_pat_" + "A1b2C3d4E5" * 6
SEEN_ENV: list[dict[str, str]] = []   # git çağrılarına verilen ek ortamlar (local_remote)


def _git(cwd: Path, *args: str, email: str = "t@t", name: str = "Test") -> None:
    subprocess.run(["git", "-C", str(cwd), "-c", f"user.email={email}", "-c", f"user.name={name}", *args],
                   check=True, capture_output=True, stdin=subprocess.DEVNULL)


def _ctx(svc: Services) -> SimpleNamespace:
    return SimpleNamespace(svc=svc, payload={}, check_cancel=lambda: None, progress=lambda *a, **k: None)


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    o = tmp_path / "origin"
    (o / ".claude").mkdir(parents=True)
    _git(o, "init", "-q", "-b", "main")
    (o / ".claude" / "takvim.json").write_text(json.dumps({"surum": 1, "proje": "site", "isler": [{
        "id": "2026-10-25-olcum", "baslik": "Ölçümü kontrol et", "aciklama": "a", "tur": "olcum",
        "tarih": "2026-10-25", "durum": "bekliyor", "eklendi": "2026-10-21", "kapandi": None, "sonuc": None}]},
        ensure_ascii=False), encoding="utf-8")
    (o / "blogs").mkdir()
    (o / "blogs" / "umre-rehberi.md").write_text(
        "---\ntitle: Umre Rehberi\npublished: true\nimage: /img/umre.webp\n---\n# Umre\nMetin.\n", encoding="utf-8")
    (o / "public" / "img").mkdir(parents=True)
    (o / "public" / "img" / "umre.webp").write_bytes(b"RIFF\x00\x00WEBP" * 50)
    _git(o, "add", ".")
    _git(o, "commit", "-q", "-m", "ilk")
    return o


@pytest.fixture
def local_remote(origin: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Uzak adres yerel klasöre çevrilir (üretimde file:// kapalı); verilen ek ortam kaydedilir."""
    SEEN_ENV.clear()

    def run(args: list[str], *, timeout: int = 180, env: dict[str, str] | None = None):
        SEEN_ENV.append(dict(env or {}))
        args = [str(origin) if a == REMOTE else a for a in args]
        out = subprocess.run(["git", *args], capture_output=True, check=False, stdin=subprocess.DEVNULL)
        return out.returncode, out.stdout, out.stderr.decode(errors="replace").strip()

    def text(args: list[str], *, timeout: int = 180, env: dict[str, str] | None = None):
        code, out, err = run(args, timeout=timeout, env=env)
        return code, out.decode(errors="replace").strip(), err

    monkeypatch.setattr(gitwatch, "git", text)
    monkeypatch.setattr(gitwatch, "git_bytes", run)
    return origin


def _project(svc: Services) -> int:
    return int(svc.projects.create({"name": "Site", "primary_domain": "site.test", "connections": [
        {"kind": "repo", "config": {"remote_url": REMOTE, "default_branch": "main"}}]})["id"])


def _in_progress(svc: Services, pid: int, key: str = "k1") -> int:
    task = svc.tasks.create_direct(pid, cluster_key=key, title_tr="Başlık düzelt", description_tr="a",
                                   category="seo", risk="A", action_channel="manual")
    for st in ("reviewed", "planned", "in_progress"):
        svc.tasks.transition(task["id"], st)
    return int(task["id"])


def test_task_codes() -> None:
    assert gitwatch.task_codes("PCC-12: başlık\n\nAyrıca pcc-7 ve PCC-12 tekrar") == [12, 7]
    assert gitwatch.task_codes("XPCC-3 ABC-PCC-4 PCC-") == []


def test_push_is_attributed_and_task_deployed(ssvc: Services, local_remote: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    deniz = add_user(ssvc, "deniz", role="editor")
    ssvc.auth.update_user(deniz["id"], github_login="DenizAktas1", git_emails=["Deniz@Ornek.test"], actor="test")
    murat = add_user(ssvc, "murat")
    ssvc.auth.update_user(murat["id"], git_emails=["murat@ornek.test"], actor="test")
    pid = _project(ssvc)
    other = int(ssvc.projects.create({"name": "Başka", "primary_domain": "baska.test"})["id"])
    tid = _in_progress(ssvc, pid)
    foreign = _in_progress(ssvc, other, "k2")

    assert gitwatch.watch_job(_ctx(ssvc))["Site"] == "ilk kopya alındı"
    o = local_remote
    (o / "blogs" / "umre-rehberi.md").write_text("---\ntitle: Umre Rehberi 2027\npublished: true\n---\nYeni\n",
                                                 encoding="utf-8")
    _git(o, "commit", "-q", "-am", f"PCC-{tid}: başlık düzeltildi", "-m", f"PCC-{foreign} de anılıyor",
         email="deniz@ornek.test", name="Deniz")
    (o / "notlar.txt").write_text("x", encoding="utf-8")
    _git(o, "add", ".")
    _git(o, "commit", "-q", "-m", "not eklendi", email="yabanci@ornek.test", name="Yabancı")
    (o / "notlar.txt").write_text("y", encoding="utf-8")
    _git(o, "commit", "-q", "-am", "not güncellendi", email="deniz@ornek.test", name="Deniz")
    head = subprocess.run(["git", "-C", str(o), "rev-parse", "HEAD"], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout.strip()
    # GitHub, son commit'i Murat hesabının push ettiğini söylüyor (e-posta Deniz'i gösterse de hesap öncelikli)
    monkeypatch.setattr(gitwatch, "_push_activity",
                        lambda remote, branch, tok: [{"before": None, "after": head, "login": "murat-gh"}])
    ssvc.auth.update_user(murat["id"], github_login="murat-gh", actor="test")

    res = gitwatch.watch_job(_ctx(ssvc))["Site"]
    assert res["commits"] == 3 and res["tasks"] == 1
    rows = {r["subject"]: r for r in ssvc.db.query("SELECT * FROM repo_commits WHERE project_id=?", (pid,))}
    first = rows[f"PCC-{tid}: başlık düzeltildi"]
    assert first["user_id"] == deniz["id"] and first["attribution"] == "email"
    assert first["author_email"] == "deniz@ornek.test" and json.loads(first["task_ids_json"]) == [tid, foreign]
    assert rows["not eklendi"]["user_id"] is None and rows["not eklendi"]["attribution"] is None
    last = rows["not güncellendi"]
    assert last["user_id"] == murat["id"] and last["attribution"] == "github" and last["pusher_login"] == "murat-gh"

    # Görev: SÜRÜYOR → TAMAMLANDI → YAYINDA, Deniz adına; başka projenin görevi bağlanmaz.
    d = ssvc.tasks.detail(tid)
    assert d["status"] == "deployed" and [c["sha"] for c in d["commits"]] == [first["sha"]]
    assert [(h["to_status"], h["actor"]) for h in d["history"]][-2:] == [("done", "deniz"), ("deployed", "deniz")]
    assert ssvc.tasks.detail(foreign)["status"] == "in_progress" and not ssvc.tasks.detail(foreign)["commits"]
    # İlk canlı doğrulama deploy bitmeden başlamaz.
    mirror = ssvc.db.one("SELECT quiet_until FROM repo_mirrors WHERE project_id=?", (pid,))
    verify = ssvc.db.one("SELECT run_after FROM jobs WHERE kind='task.verify'")
    assert parse_iso(verify["run_after"]) >= parse_iso(mirror["quiet_until"])

    # Ekip akışı: kişi başına bir kayıt; tanınmayan yazar sistem kaydı, uydurma kişi yok.
    audits = ssvc.db.query("SELECT actor_type, actor, summary_tr FROM audit_logs WHERE action='repo.push' ORDER BY id")
    by_actor = {a["actor"]: a for a in audits}
    assert set(by_actor) == {"deniz", "murat", "git-izleme"}
    assert by_actor["deniz"]["actor_type"] == "user" and f"PCC-{tid}" in by_actor["deniz"]["summary_tr"]
    assert by_actor["git-izleme"]["actor_type"] == "system"
    assert "Yabancı (tanınmayan yazar)" in by_actor["git-izleme"]["summary_tr"]
    note = ssvc.db.one("SELECT body_tr FROM notifications WHERE kind='repo.push'")
    assert "deniz" in note["body_tr"] and "Yabancı (tanınmayan yazar)" in note["body_tr"]
    assert f"PCC-{tid} (yayına alındı)" in note["body_tr"]


def test_server_reads_calendar_and_blog_from_main_branch(ssvc: Services, local_remote: Path) -> None:
    pid = _project(ssvc)
    gitwatch.watch_job(_ctx(ssvc))
    mirror = ssvc.db.one("SELECT * FROM repo_mirrors WHERE project_id=?", (pid,))
    assert mirror["snapshot_error"] is None and mirror["snapshot_sha"] == mirror["head_sha"]
    snap = Path(mirror["snapshot_path"])
    assert (snap / ".claude" / "takvim.json").read_text(encoding="utf-8").startswith("{")
    img = snap / "public" / "img" / "umre.webp"
    assert img.is_file() and img.stat().st_size == 0           # görsel indirilmez, yalnız yer tutucu

    res = ssvc.agenda.sync_all()
    assert res == {"projects": 1, "items": 1, "errors": 0}
    item = ssvc.db.one("SELECT title, in_file FROM calendar_items WHERE project_id=?", (pid,))
    assert item["title"] == "Ölçümü kontrol et" and item["in_file"] == 1

    src = ssvc.blog.source(pid)
    assert src["adapter"] == "frontmatter_md"
    ssvc.blog.scan(pid)
    post = ssvc.db.one("SELECT slug, title, status FROM blog_posts WHERE project_id=?", (pid,))
    assert post["title"] == "Umre Rehberi" and post["status"] == "published"
    assert ssvc.blog.posts(pid)["source"]["can_publish"] is False   # bağlı ajan yok: yayına alma kapalı

    # Yeni push: kopya yeniden kurulur; aynı commit'te yeniden kurulmaz.
    o = local_remote
    (o / ".claude" / "takvim.json").write_text('{"surum": 1, "proje": "site", "isler": []}', encoding="utf-8")
    _git(o, "commit", "-q", "-am", "takvim boşaldı")
    gitwatch.watch_job(_ctx(ssvc))
    ssvc.agenda.sync_all()
    assert ssvc.db.one("SELECT in_file FROM calendar_items WHERE project_id=?", (pid,))["in_file"] == 0
    before = (snap / gitsnapshot.MARKER).stat().st_mtime_ns
    gitwatch.watch_job(_ctx(ssvc))
    assert (snap / gitsnapshot.MARKER).stat().st_mtime_ns == before


def test_snapshot_skips_work_dirs_and_stale_copy_is_not_ok(ssvc: Services, local_remote: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """2026-11-22: scratch/_cache yüzünden sınır aşılınca kopya hiç alınmıyor, takvim eski hâliyle "okundu"
    görünüyordu."""
    o = local_remote
    for d in ("scratch/veri", "ornekajans/_cache"):
        (o / d).mkdir(parents=True)
        for n in range(5):
            (o / d / f"{n}.json").write_text("{}", encoding="utf-8")
    _git(o, "add", ".")
    _git(o, "commit", "-q", "-m", "artıklar")
    monkeypatch.setattr(gitsnapshot, "MAX_TEXT_FILES", 6)  # artıklar sayılsaydı sınır aşılırdı
    pid = _project(ssvc)
    gitwatch.watch_job(_ctx(ssvc))
    mirror = ssvc.db.one("SELECT * FROM repo_mirrors WHERE project_id=?", (pid,))
    assert mirror["snapshot_error"] is None
    snap = Path(mirror["snapshot_path"])
    assert not (snap / "scratch").exists() and not (snap / "ornekajans").exists()
    assert (snap / ".claude" / "takvim.json").is_file()

    # Kopya yenilenemiyorsa takvim kaynağı "okundu" değil hata görünür; maddelere dokunulmaz.
    ssvc.agenda.sync_all()
    with ssvc.db.tx() as c:
        c.execute("UPDATE repo_mirrors SET snapshot_error='Depoda çok fazla metin dosyası var' WHERE project_id=?",
                  (pid,))
    res = ssvc.agenda.sync_all()
    assert res["errors"] == 1
    src = ssvc.db.one("SELECT status, errors_json FROM calendar_sources WHERE project_id=?", (pid,))
    assert src["status"] == "error" and "güncellenemiyor" in src["errors_json"]
    assert ssvc.db.one("SELECT in_file FROM calendar_items WHERE project_id=?", (pid,))["in_file"] == 1


def test_desktop_does_not_build_snapshot(svc: Services, local_remote: Path) -> None:
    pid = _project(svc)
    gitwatch.watch_job(_ctx(svc))
    assert svc.db.one("SELECT snapshot_sha FROM repo_mirrors WHERE project_id=?", (pid,))["snapshot_sha"] is None


def test_snapshot_rejects_unsafe_paths() -> None:
    from pathlib import PurePosixPath

    assert gitsnapshot.safe_rel("blogs/a.md") == PurePosixPath("blogs/a.md")
    for bad in ("../x.md", "/etc/passwd", "C:/x.md", "a/../../b", "a\\..\\b", ""):
        assert gitsnapshot.safe_rel(bad) is None
    assert not gitsnapshot.is_text(PurePosixPath("node_modules/x/readme.md"))
    assert not gitsnapshot.is_text(PurePosixPath("pnpm-lock.yaml"))


def test_token_goes_only_to_github_via_env(ssvc: Services, local_remote: Path) -> None:
    env = github.git_env(TOKEN)
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraheader"
    assert TOKEN not in json.dumps(env)                        # base64 başlık; düz belirteç yok
    assert github.repo_of("https://github.com/Murat/site.git") == ("Murat", "site")
    assert github.repo_of(REMOTE) is None and github.repo_of("git@github.com:a/b.git") is None
    ssvc.credentials.put(github.LABEL, github.KIND, TOKEN)
    _project(ssvc)
    gitwatch.watch_job(_ctx(ssvc))
    # GitHub dışı adres: belirteç hiçbir git çağrısına verilmez
    assert SEEN_ENV and all("GIT_CONFIG_VALUE_0" not in e for e in SEEN_ENV)


def test_push_activity_parsing() -> None:
    sha = "a" * 40

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert request.url.path == "/repos/murat/site/activity"
        return httpx2.Response(200, json=[
            {"activity_type": "push", "before": "b" * 40, "after": sha, "actor": {"login": "DenizAktas1"},
             "timestamp": "2026-10-21T10:00:00Z"},
            {"activity_type": "branch_creation", "after": "c" * 40, "actor": {"login": "x"}},
            {"activity_type": "push", "before": "0" * 39, "after": "zz", "actor": {"login": "y"}},
        ])

    out = github.push_activity(TOKEN, "murat", "site", "main", transport=httpx2.MockTransport(handler))
    assert out == [{"before": "b" * 40, "after": sha, "login": "DenizAktas1", "at": "2026-10-21T10:00:00Z",
                    "kind": "push"}]
    with pytest.raises(github.GitHubError, match="401"):
        github.check_token(TOKEN, transport=httpx2.MockTransport(lambda r: httpx2.Response(401)))


def test_github_token_api_never_returns_secret(web: TestClient, ssvc: Services,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    monkeypatch.setattr(github, "check_token", lambda tok, transport=None: {"limit": 5000, "remaining": 4999})
    assert web.get("/api/git/github").json()["configured"] is False
    r = web.put("/api/git/github", json={"token": "gecersiz-belirtec-123456789"}, headers=CSRF)
    assert r.status_code == 400 and "GitHub belirteci" in r.json()["detail"]
    r = web.put("/api/git/github", json={"token": TOKEN}, headers=CSRF)
    assert r.status_code == 200 and r.json()["configured"] is True and TOKEN not in r.text
    assert TOKEN not in web.get("/api/git/github").text and github.token(ssvc) == TOKEN
    assert ssvc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='github.token_set'") == 1
    assert web.delete("/api/git/github", headers=CSRF).json()["configured"] is False


def test_editor_cannot_set_github_token(ssvc: Services) -> None:
    from pcc.server_guard import permitted

    assert not permitted("editor", "PUT", "/api/git/github")
    assert not permitted("editor", "DELETE", "/api/git/github")
    assert permitted("viewer", "GET", "/api/git/github")
