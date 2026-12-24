# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 83: Kurulum sayfası çekirdeği — klasörden proje ekleme, inceleme, durum ve sunucu kipi sınırı."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pcc.projects import ProjectError
from pcc.services import Services
from pcc.setup import SetupError


def make_site(tmp_path: Path, name: str = "site-a", *, git: bool = False, domain: str = "ornek-site.com") -> Path:
    folder = tmp_path / name
    (folder / "src").mkdir(parents=True)
    (folder / "src" / "sayfa.html").write_text(
        f'<html><head><link rel="canonical" href="https://www.{domain}/x"></head>'
        f'<body><a href="https://{domain}/iletisim">İletişim</a></body></html>', encoding="utf-8")
    if git:
        subprocess.run(["git", "init", "-q", str(folder)], check=True, stdin=subprocess.DEVNULL)
    return folder


def test_inspect_folder_finds_domain_candidates(svc: Services, tmp_path: Path) -> None:
    folder = make_site(tmp_path)
    info = svc.setup.inspect_folder(str(folder))
    assert info["folder"] == "site-a" and info["name"] == "Site a" and info["is_git"] is False
    hosts = [d["host"] for d in info["domains"]]
    assert "ornek-site.com" in hosts or "www.ornek-site.com" in hosts
    assert info["suggested_domain"] in hosts
    with pytest.raises(SetupError, match="tam yol"):
        svc.setup.inspect_folder("goreli/yol")
    with pytest.raises(SetupError, match="bulunamadı"):
        svc.setup.inspect_folder(str(tmp_path / "yok"))


def test_add_project_with_domain_queues_first_crawl(svc: Services, tmp_path: Path) -> None:
    folder = make_site(tmp_path, git=True)
    out = svc.setup.add_project(str(folder), name="Örnek Site", domain="https://www.Ornek-Site.com/")
    assert out["crawl_started"] and out["job_id"] and out["git"] is True and out["notes_tr"] == []
    p = svc.projects.get(out["project_id"])
    assert p["primary_domain"] == "www.ornek-site.com"
    assert any(c["kind"] == "repo" for c in p["connections"])
    job = svc.db.one("SELECT kind, project_id FROM jobs WHERE id=?", (out["job_id"],))
    assert job["kind"] == "crawl.project" and job["project_id"] == out["project_id"]
    assert svc.db.one("SELECT 1 FROM audit_logs WHERE action='setup.add_project'")


def test_add_project_without_domain_or_git_explains_limits(svc: Services, tmp_path: Path) -> None:
    out = svc.setup.add_project(str(make_site(tmp_path)))
    assert out["crawl_started"] is False and out["job_id"] is None and out["git"] is False
    assert len(out["notes_tr"]) == 2 and "Alan adı" in out["notes_tr"][0] and "git" in out["notes_tr"][1]
    assert svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='crawl.project'") == 0


def test_add_project_refuses_duplicates(svc: Services, tmp_path: Path) -> None:
    a = make_site(tmp_path, "a", git=True)
    svc.setup.add_project(str(a), domain="ornek-site.com")
    with pytest.raises(SetupError, match="zaten"):
        svc.setup.add_project(str(make_site(tmp_path, "b")), domain="ornek-site.com")  # aynı alan adı
    with pytest.raises(SetupError, match="klasör zaten"):
        svc.setup.add_project(str(a), domain="baska-site.com")  # aynı klasör
    with pytest.raises(ProjectError, match="Geçersiz alan adı"):
        svc.setup.add_project(str(make_site(tmp_path, "c")), domain="gecersiz alan")


def test_slug_collision_gets_suffix(svc: Services, tmp_path: Path) -> None:
    one = svc.setup.add_project(str(make_site(tmp_path, "x1")), name="Site")
    two = svc.setup.add_project(str(make_site(tmp_path, "x2")), name="Site")
    assert one["slug"] == "site" and two["slug"] == "site-2"


def test_status_measures_analysis_and_never_assumes(svc: Services, tmp_path: Path) -> None:
    assert svc.setup.status()["projects"] == []
    out = svc.setup.add_project(str(make_site(tmp_path, git=True)), domain="ornek-site.com")
    row = svc.setup.status()["projects"][0]
    assert row["id"] == out["project_id"] and row["analysis"] == "not_crawled" and row["pages"] == 0
    assert row["last_crawl_at"] is None and row["repo"] is True
    nodomain = svc.setup.add_project(str(make_site(tmp_path, "nd")))
    by_id = {p["id"]: p for p in svc.setup.status()["projects"]}
    assert by_id[nodomain["project_id"]]["analysis"] == "no_domain"
    # Bitmiş tarama kaydı: "done"; başarısız: "failed"; sürüyor: "running"
    for status, expected in (("running", "running"), ("failed", "failed"), ("completed", "done")):
        with svc.db.tx() as c:
            c.execute("INSERT INTO crawl_runs(kind, status, project_ids_json, started_at, finished_at)"
                      " VALUES ('full', ?, ?, '2026-11-26T10:00:00+03:00', '2026-11-26T10:05:00+03:00')",
                      (status, f"[{out['project_id']}]"))
        assert {p["id"]: p for p in svc.setup.status()["projects"]}[out["project_id"]]["analysis"] == expected
    assert set(svc.setup.status()["tools"]) == {"claude", "git", "ollama", "chrome"}


def test_pick_folder_returns_path_or_none(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(cmd)
        assert kw["stdin"] == subprocess.DEVNULL  # çekirdeğin stdin'i miras alınmaz (kural)
        return subprocess.CompletedProcess(cmd, 0, "C:\\projeler\\Şehir\r\n".encode(), b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert svc.setup.pick_folder() == {"path": "C:\\projeler\\Şehir"}
    assert "-EncodedCommand" in calls[0] and "-STA" in calls[0]
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, b"", b""))
    assert svc.setup.pick_folder() == {"path": None}  # iptal
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, b"", b"x"))
    with pytest.raises(SetupError, match="açılamadı"):
        svc.setup.pick_folder()


def test_status_reports_which_pages_have_data(svc: Services, tmp_path: Path) -> None:
    assert not any(svc.setup.status()["has"].values())
    pid = svc.setup.add_project(str(make_site(tmp_path)), domain="ornek-site.com")["project_id"]
    assert not any(svc.setup.status()["has"].values())
    # Search Console olmadan yalnız IndexNow ile gönderim yapan kişinin geçmişi de sayılır.
    cols = {r["name"]: r for r in svc.db.query("PRAGMA table_info(indexnow_submissions)")}
    need = [n for n, r in cols.items() if r["notnull"] and r["dflt_value"] is None and not r["pk"]]
    values = [pid if n == "project_id" else "1" for n in need]
    with svc.db.tx() as c:
        c.execute("PRAGMA ignore_check_constraints=1")
        c.execute(f"INSERT INTO indexnow_submissions({','.join(need)}) VALUES ({','.join('?' * len(need))})", values)
    has = svc.setup.status()["has"]
    assert has["indexing"] is True and has["blog"] is False


def test_server_mode_refuses_local_folder_work(svc: Services, tmp_path: Path) -> None:
    svc.cfg.mode = "server"
    for call in (lambda: svc.setup.pick_folder(), lambda: svc.setup.inspect_folder(str(tmp_path)),
                 lambda: svc.setup.add_project(str(tmp_path))):
        with pytest.raises(SetupError, match="masaüstü"):
            call()
    assert svc.setup.status()["desktop"] is False
    assert svc.setup.status()["tools"] == {}  # sunucudaki araçlar kullanıcının bilgisayarını yansıtmaz


def test_api(client: TestClient, tmp_path: Path) -> None:
    folder = make_site(tmp_path, git=True)
    r = client.post("/api/setup/inspect-folder", json={"path": str(folder)})
    assert r.status_code == 200 and r.json()["is_git"] is True
    r = client.post("/api/setup/add-project", json={"path": str(folder), "name": "Örnek", "domain": "ornek-site.com"})
    assert r.status_code == 201 and r.json()["crawl_started"] is True
    r = client.post("/api/setup/add-project", json={"path": str(folder), "domain": "baska.com"})
    assert r.status_code == 400 and "zaten" in r.json()["detail"]
    st = client.get("/api/setup/status").json()
    assert st["desktop"] is True and len(st["projects"]) == 1 and "rules" in st


def test_server_roles_for_new_endpoints() -> None:
    """Sunucuda okuma herkese, değiştirme yalnız yöneticiye (varsayılan kural); düzenleyiciye açılmaz."""
    from pcc.server_guard import permitted

    for path in ("/api/setup/status", "/api/updates/public"):
        assert permitted("viewer", "GET", path) and permitted("editor", "GET", path)
    for method, path in (("POST", "/api/setup/add-project"), ("POST", "/api/setup/pick-folder"),
                         ("PUT", "/api/updates/public"), ("DELETE", "/api/updates/public"),
                         ("POST", "/api/updates/public/publish")):
        assert permitted("admin", method, path)
        assert not permitted("editor", method, path) and not permitted("viewer", method, path)


def test_chrome_kurulum_klasorunde_aranir(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """Chrome PATH'te olmaz; kurulum klasöründe bulunuyorsa "yok" denmez."""
    from pcc.indexing import chrome

    monkeypatch.setattr("pcc.setup.shutil.which", lambda _exe: None)
    monkeypatch.setattr(chrome, "chrome_path", lambda: "C:/Program Files/Google/Chrome/Application/chrome.exe")
    assert svc.setup.tools()["chrome"] == {"found": True} and svc.setup.tools()["git"] == {"found": False}
    monkeypatch.setattr(chrome, "chrome_path", lambda: None)
    assert svc.setup.tools()["chrome"] == {"found": False}
