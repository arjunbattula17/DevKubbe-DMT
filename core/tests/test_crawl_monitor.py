# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sürekli izleme ve git izleme: uptime alarmı, TLS bitişi, açık dosya algılama (içerik saklanmaz),
değişen dosya → sayfa eşlemesi ve PCC'nin kendi git kopyasıyla deploy algılama."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

from pcc.crawl import gitwatch, monitor
from pcc.crawl.alerts import SiteAlerts
from pcc.crawl.gitwatch import affected_urls
from pcc.crawl.monitor import looks_exposed
from pcc.services import Services
from pcc.timeutil import parse_iso, utcnow


def project(svc: Services, domain: str = "www.ornek.test", **extra) -> int:
    return int(svc.projects.create({"name": "Örnek", "primary_domain": domain, **extra})["id"])


def ctx(svc: Services) -> SimpleNamespace:
    return SimpleNamespace(svc=svc, payload={}, check_cancel=lambda: None, progress=lambda *a, **k: None)


# --- açık dosyalar ------------------------------------------------------------------------------------------
def test_exposed_file_detection_without_storing_content() -> None:
    env = b"DATABASE_URL=postgres://u:p@h/db\nSECRET_KEY=abc\n"
    assert looks_exposed("/.env", 200, "text/plain", env)
    assert not looks_exposed("/.env", 200, "text/html", b"<html>SPA</html>")      # her adrese dönen tek sayfa
    assert not looks_exposed("/.env", 404, "text/plain", env)
    assert not looks_exposed("/.env", 200, "text/plain", b"# yalnizca yorum\n")
    assert looks_exposed("/.git/HEAD", 200, "text/plain", b"ref: refs/heads/main\n")
    assert looks_exposed("/.git/HEAD", 200, None, b"a" * 40 + b"\n")
    assert not looks_exposed("/.git/HEAD", 200, "text/plain", b"Not Found")


# --- uptime ve TLS ------------------------------------------------------------------------------------------
def test_uptime_alert_after_three_failures_and_recovery(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = project(svc)
    state = {"status": 503}
    monkeypatch.setattr(monitor, "uptime_client", lambda: httpx2.Client(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(state["status"]))))
    for _ in range(2):
        monitor.uptime_job(ctx(svc))
    assert not SiteAlerts(svc).list(project_id=pid)          # 2 hata: henüz alarm yok
    monitor.uptime_job(ctx(svc))
    alerts = SiteAlerts(svc).list(project_id=pid)
    assert alerts[0]["kind"] == "uptime_down" and alerts[0]["severity"] == "critical"
    state["status"] = 200
    monitor.uptime_job(ctx(svc))
    assert not SiteAlerts(svc).list(project_id=pid)
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='site.alert.resolved'") == 1
    assert svc.db.scalar("SELECT count(*) FROM uptime_checks WHERE project_id=?", (pid,)) == 4


def test_tls_expiry_alerts(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = project(svc)
    expiry = {"days": 5}
    monkeypatch.setattr(monitor, "cert_not_after",
                        lambda host: (utcnow() + timedelta(days=expiry["days"], hours=1), "Let's Encrypt", None))
    monitor.tls_job(ctx(svc))
    alert = SiteAlerts(svc).list(project_id=pid)[0]
    assert alert["kind"] == "tls_expiry" and alert["severity"] == "critical" and "5 gün" in alert["title_tr"]
    expiry["days"] = 60
    monitor.tls_job(ctx(svc))
    assert not SiteAlerts(svc).list(project_id=pid)
    monkeypatch.setattr(monitor, "cert_not_after", lambda host: (None, None, "sertifika doğrulanamadı: x"))
    monitor.tls_job(ctx(svc))
    assert SiteAlerts(svc).list(project_id=pid)[0]["kind"] == "tls_error"
    assert svc.db.one("SELECT error FROM tls_status WHERE project_id=?", (pid,))["error"].startswith("sertifika")


# --- değişen dosya → sayfa eşlemesi ------------------------------------------------------------------------
PAGES = [{"url": f"https://o.test{p}", "path": p, "state": s} for p, s in (
    ("/", "ok"), ("/blog/umre-rehberi", "ok"), ("/blog/hac-rehberi", "ok"), ("/turlar/ramazan", "ok"),
    ("/blog/eski", "removed"), ("/iletisim", "ok"))]


def test_affected_urls_mapping() -> None:
    urls, reason, is_global = affected_urls(PAGES, ["ornekseyahat-web/blogs/umre-rehberi.md"])
    assert urls == ["https://o.test/blog/umre-rehberi"] and "umre-rehberi" in reason and not is_global
    urls, reason, is_global = affected_urls(PAGES, ["src/app/(site)/blog/[slug]/page.tsx"])
    assert urls == ["https://o.test/blog/hac-rehberi", "https://o.test/blog/umre-rehberi"]   # kaldırılan hariç
    assert "rota /blog" in reason and not is_global
    urls, reason, is_global = affected_urls(PAGES, ["src/components/Header.tsx"])
    assert len(urls) == 5 and "genel dosya" in reason and "temsilci" not in reason and is_global
    urls, reason, is_global = affected_urls(PAGES, ["README.md", "scripts/x.py"])
    assert urls == [] and reason == "eşleşen sayfa bulunamadı" and not is_global


# --- git izleme (yerel test deposu) ---------------------------------------------------------------------------
pytestmark_git = pytest.mark.skipif(shutil.which("git") is None, reason="git kurulu değil")


def _run(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=Test", *args], check=True,
                   capture_output=True)


@pytestmark_git
def test_git_watch_detects_push_and_schedules_recheck(svc: Services, tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    origin = tmp_path / "origin"
    origin.mkdir()
    _run(origin, "init", "-q", "-b", "main")
    (origin / "blogs").mkdir()
    (origin / "blogs" / "umre-rehberi.md").write_text("# Umre", encoding="utf-8")
    _run(origin, "add", ".")
    _run(origin, "commit", "-q", "-m", "ilk")
    pid = project(svc, "o.test", connections=[{"kind": "repo", "config": {
        "path": str(origin), "remote_url": "https://example.invalid/o.git", "default_branch": "main"}}])
    for p in PAGES:
        svc.db.conn().execute("INSERT INTO pages(project_id, url, path, state, first_seen_at, last_seen_at)"
                              " VALUES (?, ?, ?, ?, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
                              (pid, p["url"], p["path"], p["state"]))
    # Test deposu yerel klasör: üretimde file:// protokolü kapalı; burada yalnızca uzak adres yerel klasöre çevrilir.
    real_git = gitwatch.git

    def local_git(args: list[str], *, timeout: int = 180, env: dict[str, str] | None = None):
        args = [str(origin) if a == "https://example.invalid/o.git" else a for a in args]
        out = subprocess.run(["git", *args], capture_output=True, check=False)
        return out.returncode, out.stdout.decode().strip(), out.stderr.decode().strip()

    monkeypatch.setattr(gitwatch, "git", local_git)
    first = gitwatch.watch_job(ctx(svc))
    assert first["Örnek"] == "ilk kopya alındı"
    mirror = svc.db.one("SELECT * FROM repo_mirrors WHERE project_id=?", (pid,))
    assert mirror["head_sha"] and Path(mirror["mirror_path"]).is_dir() and mirror["last_error"] is None
    assert not (Path(mirror["mirror_path"]) / "blogs").exists()       # bare kopya: çalışma dosyası yok
    # push: içerik dosyası değişti
    (origin / "blogs" / "umre-rehberi.md").write_text("# Umre 2027", encoding="utf-8")
    _run(origin, "commit", "-q", "-am", "Umre rehberi güncellendi")
    second = gitwatch.watch_job(ctx(svc))
    assert second["Örnek"] == {"commits": 1, "files": 1, "recheck": 1}
    commit = svc.db.one("SELECT * FROM repo_commits WHERE project_id=?", (pid,))
    assert commit["subject"] == "Umre rehberi güncellendi" and json.loads(commit["files_json"]) == [
        "blogs/umre-rehberi.md"]
    mirror = svc.db.one("SELECT * FROM repo_mirrors WHERE project_id=?", (pid,))
    assert parse_iso(mirror["quiet_until"]) > utcnow()                  # deploy sürüyor: tarama bekler
    job = svc.db.one("SELECT * FROM jobs WHERE kind='crawl.pages'")
    payload = json.loads(job["payload_json"])
    assert payload["urls"] == ["https://o.test/blog/umre-rehberi"]
    assert parse_iso(job["run_after"]) >= parse_iso(mirror["quiet_until"]) - timedelta(seconds=1)
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='repo.push'") == 1
    monkeypatch.setattr(gitwatch, "git", real_git)


def test_git_errors_are_turkish() -> None:
    assert "kimlik bilgisi" in gitwatch._error_tr("fatal: Authentication failed for 'https://github.com/x'")
    assert "ulaşılamadı" in gitwatch._error_tr("fatal: unable to access 'https://github.com/': Could not resolve host")
    assert gitwatch._error_tr("fatal: repository 'x' not found").startswith("Depo bulunamadı")


def test_daytime_recheck_is_capped() -> None:
    """Deploy sonrası kontrol gündüz çalışır: büyük sitede genel dosya değişikliği tüm sayfaları istemez."""
    many = [{"url": f"https://o.test/blog/y{i}", "path": f"/blog/y{i}", "state": "ok", "page_type": "blog_article",
             "inlinks": i} for i in range(500)]
    many += [{"url": "https://o.test/", "path": "/", "state": "ok", "page_type": "home", "inlinks": 3},
             {"url": "https://o.test/turlar", "path": "/turlar", "state": "ok", "page_type": "other", "inlinks": 1}]
    urls, reason, is_global = affected_urls(many, ["src/lib/api.ts"])
    assert len(urls) == gitwatch.MAX_RECHECK_GLOBAL and "temsilci" in reason and "gece" in reason and is_global
    assert urls[0] == "https://o.test/" and "https://o.test/turlar" in urls      # ana sayfa + her tipten biri
    assert "https://o.test/blog/y499" in urls                                    # en çok bağlantı alan
    urls, reason, is_global = affected_urls(many, ["src/app/blog/[slug]/page.tsx"])
    assert len(urls) == gitwatch.MAX_RECHECK and "gece" in reason and not is_global
