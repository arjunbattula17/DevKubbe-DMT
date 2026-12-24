# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yerel repo: bekleyen değişiklik listesi ve onaylı commit + push (geçici klasörde sahte uzak repo ile)."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.projects import ProjectError
from pcc.services import Services


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    remote = tmp_path / "uzak.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
    work = tmp_path / "calisma"
    subprocess.run(["git", "clone", str(remote), str(work)], check=True, capture_output=True)
    _git(work, "config", "user.email", "test@example.com")
    _git(work, "config", "user.name", "Test")
    _git(work, "checkout", "-b", "main")
    (work / "a.txt").write_text("1", encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "ilk")
    _git(work, "push", "-u", "origin", "main")
    return work


def _project(svc: Services, path: Path | None = None) -> int:
    pid = svc.projects.create({"name": "Deneme Site"})["id"]
    if path is not None:
        svc.projects.update(pid, {"local_repo_path": str(path)})
    return pid


def test_yol_git_deposu_olmali(svc: Services, tmp_path: Path) -> None:
    pid = _project(svc)
    with pytest.raises(ProjectError, match="git deposu"):
        svc.projects.update(pid, {"local_repo_path": str(tmp_path)})


def test_temiz_repo_bekleyen_yok(svc: Services, repo: Path) -> None:
    _project(svc, repo)
    (row,) = svc.localrepo.pending()
    assert row["branch"] == "main" and row["upstream"] == "origin/main"
    assert row["pending"] is False and row["dirty_count"] == 0 and row["ahead"] == 0


def test_repo_baglantisindaki_yol_kullanilir(svc: Services, repo: Path) -> None:
    svc.projects.create({"name": "Bagli Site", "connections": [{"kind": "repo", "config": {"path": str(repo)}}]})
    svc.projects.create({"name": "Yolsuz Site"})
    assert [r["name"] for r in svc.localrepo.pending()] == ["Bagli Site"]
    assert [r["name"] for r in svc.localrepo.unconfigured()] == ["Yolsuz Site"]


def test_commit_ve_push(client: TestClient, svc: Services, repo: Path) -> None:
    pid = _project(svc, repo)
    (repo / "b.txt").write_text("yeni", encoding="utf-8")
    _git(repo, "commit", "--allow-empty", "-m", "yerel")
    data = client.get("/api/localrepo/pending").json()
    (row,) = data["repos"]
    assert row["pending"] and row["dirty_count"] == 1 and row["ahead"] == 1

    r = client.post(f"/api/localrepo/{pid}/commit-push", json={})
    assert r.status_code == 400, "onaysız push reddedilmeli"

    r = client.post(f"/api/localrepo/{pid}/commit-push", json={"confirm": True}).json()
    assert r["ok"] and r["committed"] and r["pushed"]
    assert _git(repo, "log", "-1", "--format=%s", "origin/main") == "DevKubbe: otomatik commit"
    assert client.get("/api/localrepo/pending").json()["repos"][0]["pending"] is False
    audit = svc.db.query("SELECT action, result FROM audit_logs WHERE action='localrepo.commit_push'")
    assert audit == [{"action": "localrepo.commit_push", "result": "ok"}]


def test_toplu_push_yalniz_bekleyenler(client: TestClient, svc: Services, repo: Path) -> None:
    _project(svc, repo)
    assert client.post("/api/localrepo/commit-push-all", json={"confirm": True}).json() == []
    (repo / "c.txt").write_text("x", encoding="utf-8")
    (res,) = client.post("/api/localrepo/commit-push-all", json={"confirm": True, "message": "toplu"}).json()
    assert res["ok"] and res["pushed"]
    assert _git(repo, "log", "-1", "--format=%s", "origin/main") == "toplu"


def _remote_commit(tmp_path: Path, name: str, content: str) -> None:
    """Başka biri uzak depoya push etmiş gibi."""
    other = tmp_path / "baska"
    if not other.exists():
        subprocess.run(["git", "clone", str(tmp_path / "uzak.git"), str(other)], check=True, capture_output=True)
    _git(other, "pull")
    (other / name).write_text(content, encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "-c", "user.email=a@b.c", "-c", "user.name=A", "commit", "-m", f"uzakta {name}")
    _git(other, "push")


def test_ekrana_giriste_fetch_baskasinin_degisikligini_gosterir(svc: Services, repo: Path, tmp_path: Path) -> None:
    _project(svc, repo)
    _remote_commit(tmp_path, "u.txt", "u")
    assert svc.localrepo.pending()[0]["behind"] == 0, "fetch olmadan uzak değişiklik bilinmez"
    (row,) = svc.localrepo.pending(fetch=True)
    assert row["behind"] == 1 and row["fetched"] and row["fetch_error"] is None
    assert not (repo / "u.txt").exists(), "fetch çalışma kopyasına dokunmamalı"


def test_pull(client: TestClient, svc: Services, repo: Path, tmp_path: Path) -> None:
    pid = _project(svc, repo)
    _remote_commit(tmp_path, "u.txt", "u")
    (repo / "yerel.txt").write_text("commit edilmemiş", encoding="utf-8")
    assert client.post(f"/api/localrepo/{pid}/pull", json={}).status_code == 400
    r = client.post(f"/api/localrepo/{pid}/pull", json={"confirm": True}).json()
    assert r["ok"] and r["pulled"] and r["count"] == 1
    assert (repo / "u.txt").read_text(encoding="utf-8") == "u"
    assert _git(repo, "status", "--porcelain") == "?? yerel.txt", "commit edilmemiş dosya korunmalı"
    assert client.post("/api/localrepo/pull-all", json={"confirm": True}).json() == []


def test_uzak_onde_ise_once_pull_sonra_push(svc: Services, repo: Path, tmp_path: Path) -> None:
    pid = _project(svc, repo)
    _remote_commit(tmp_path, "u.txt", "u")
    (repo / "d.txt").write_text("x", encoding="utf-8")
    r = svc.localrepo.commit_push(pid)
    assert r["ok"] and r["committed"] and r["pulled"] and r["pushed"]
    assert _git(repo, "rev-parse", "HEAD") == _git(repo, "rev-parse", "origin/main")
    assert {"u.txt", "d.txt"} <= {p.name for p in repo.iterdir()}


def test_cakismada_pull_geri_alinir(svc: Services, repo: Path, tmp_path: Path) -> None:
    pid = _project(svc, repo)
    _remote_commit(tmp_path, "a.txt", "uzak")
    (repo / "a.txt").write_text("yerel", encoding="utf-8")
    _git(repo, "commit", "-am", "yerel a")
    before = _git(repo, "rev-parse", "HEAD")
    r = svc.localrepo.commit_push(pid)
    assert not r["ok"] and "Çakışma" in r["error"] and not r["pushed"]
    assert _git(repo, "rev-parse", "HEAD") == before
    assert _git(repo, "status", "--porcelain") == ""
    assert (repo / "a.txt").read_text(encoding="utf-8") == "yerel"


def test_listeden_cikar_ve_geri_ekle(client: TestClient, svc: Services, repo: Path) -> None:
    pid = _project(svc, repo)
    assert client.post(f"/api/localrepo/{pid}/visibility", json={"hidden": True}).status_code == 200
    data = client.get("/api/localrepo/pending").json()
    assert data["repos"] == [] and data["hidden"] == [{"project_id": pid, "name": "Deneme Site"}]
    assert svc.projects.get(pid)["name"] == "Deneme Site", "proje silinmemeli"
    client.post(f"/api/localrepo/{pid}/visibility", json={"hidden": False})
    assert [r["project_id"] for r in client.get("/api/localrepo/pending").json()["repos"]] == [pid]
    actions = [r["action"] for r in svc.db.query("SELECT action FROM audit_logs WHERE action='localrepo.visibility'")]
    assert len(actions) == 2


def test_klasor_ekle_yeni_proje_ve_var_olan(client: TestClient, svc: Services, repo: Path, tmp_path: Path) -> None:
    r = client.post("/api/localrepo/add-folder", json={"path": str(repo), "name": "Yeni Site"})
    assert r.status_code == 200, r.text
    (row,) = svc.localrepo.pending()
    assert row["name"] == "Yeni Site" and row["path"] == str(repo)
    conn = svc.projects.get(r.json()["project_id"])["connections"][0]
    assert conn["kind"] == "repo" and conn["config"]["remote_url"].endswith("uzak.git")

    other = svc.projects.create({"name": "Eski Site"})["id"]
    svc.localrepo.set_hidden(other, True)
    client.post("/api/localrepo/add-folder", json={"path": str(repo), "project_id": other})
    assert {x["name"] for x in svc.localrepo.pending()} == {"Yeni Site", "Eski Site"}, "eklenen gizliyse görünür olur"
    bad = client.post("/api/localrepo/add-folder", json={"path": str(tmp_path)})
    assert bad.status_code == 400 and "git deposu" in bad.text


def test_commit_ayrintisi(client: TestClient, svc: Services, repo: Path) -> None:
    pid = _project(svc, repo)
    (repo / "b.txt").write_text("x\ny\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "Başlık satırı\n\nUzun açıklama ikinci paragraf")
    sha = _git(repo, "rev-parse", "HEAD")
    d = client.get(f"/api/localrepo/{pid}/commit/{sha[:7]}").json()
    assert d["found"] and d["sha"] == sha and d["author"] == "Test" and d["author_email"] == "test@example.com"
    assert d["message"] == "Başlık satırı\n\nUzun açıklama ikinci paragraf"
    assert d["files"] == [{"path": "b.txt", "added": 2, "deleted": 0}]
    missing = client.get(f"/api/localrepo/{pid}/commit/deadbeef").json()
    assert missing["found"] is False and missing["reason"]
    assert client.get(f"/api/localrepo/{pid}/commit/HEAD;rm").status_code == 400


def test_pull_kaydedilmemis_dosya_cakisirsa_cekmez(svc: Services, repo: Path, tmp_path: Path) -> None:
    pid = _project(svc, repo)
    _remote_commit(tmp_path, "a.txt", "uzak")
    (repo / "a.txt").write_text("yerel", encoding="utf-8")
    r = svc.localrepo.pull(pid)
    assert not r["ok"] and "a.txt" in r["error"] and not r["pulled"]
    assert (repo / "a.txt").read_text(encoding="utf-8") == "yerel", "kullanıcının değişikliği yerinde kalmalı"
    assert _git(repo, "stash", "list") == "" and _git(repo, "status", "--porcelain") == "M a.txt"
    # Önerilen yol: commit + push → rebase çakışır → geri alınır, yerel commit korunur.
    r = svc.localrepo.commit_push(pid)
    assert not r["ok"] and "Çakışma" in r["error"] and not r["pushed"]
    assert (repo / "a.txt").read_text(encoding="utf-8") == "yerel" and _git(repo, "status", "--porcelain") == ""


def test_klasor_incele_varsayilan_dal_ve_git_izleme_baglantisi(repo: Path) -> None:
    """Git izleme https adres + varsayılan dal ister; klasör tanıtılırken dal da okunur (yalnız https'te yazılır)."""
    from pcc.localrepo import _repo_conn, inspect_folder

    info = inspect_folder(repo)
    assert info["default_branch"] == "main" and info["folder_name"] == "calisma"
    assert "default_branch" not in _repo_conn(info)["config"]           # yerel yol uzak adres: git izleme yok
    https = {**info, "remote_url": "https://github.com/ornek/pcc.git"}
    assert _repo_conn(https, path="C:/x")["config"] == {
        "path": "C:/x", "remote_url": "https://github.com/ornek/pcc.git", "default_branch": "main"}


def test_commitsiz_yeni_depo_sorun_sayilmaz(svc: Services, tmp_path: Path) -> None:
    """`git init` sonrası hiç commit yokken dal adı doğru okunur, depo hatalı ya da bekleyen iş gibi görünmez."""
    from pcc.discovery import inspect_repo

    work = tmp_path / "yeni"
    subprocess.run(["git", "init", "-b", "main", str(work)], check=True, capture_output=True, stdin=subprocess.DEVNULL)
    (work / "a.txt").write_text("1", encoding="utf-8")
    pid = _project(svc, work)
    (row,) = svc.localrepo.pending(fetch=True)
    assert row["branch"] == "main" and row["no_commits"] is True
    assert row["error"] is None and row["fetch_error"] is None and row["pending"] is False
    assert inspect_repo(work)["branch"] == "main"
    out = svc.localrepo.commit_push_at({"id": pid, "slug": "x", "name": "x", "local_repo_path": str(work)}, message="m")
    assert out["ok"] is False and "henüz commit yok" in out["error"]


def test_bos_uzak_depodan_klonlanan_depoya_ilk_commit_gonderilir(svc: Services, tmp_path: Path) -> None:
    remote, work = tmp_path / "uzak.git", tmp_path / "klon"
    for args in (["init", "--bare", "-b", "main", str(remote)], ["clone", str(remote), str(work)]):
        subprocess.run(["git", *args], check=True, capture_output=True, stdin=subprocess.DEVNULL)
    _git(work, "config", "user.email", "test@example.com")
    _git(work, "config", "user.name", "Test")
    (work / "a.txt").write_text("1", encoding="utf-8")
    pid = _project(svc, work)
    (row,) = svc.localrepo.pending()
    assert row["branch"] == "main" and row["no_commits"] is True and row["upstream"] == "origin/main"
    assert row["pending"] is True and row["error"] is None
    out = svc.localrepo.commit_push_at({"id": pid, "slug": "x", "name": "x", "local_repo_path": str(work)}, message="m")
    assert out["ok"] is True and out["pushed"] is True
    (row,) = svc.localrepo.pending()
    assert row["no_commits"] is False and row["pending"] is False
