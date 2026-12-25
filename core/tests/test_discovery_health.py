# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje keşfi (salt-okunur git taraması + eşleştirme), sağlık raporu ve Türkçe dil yardımcısı."""

import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import make_fake_gsc_db
from pcc.discovery import apply_suggestions, build_suggestions, inspect_repo
from pcc.i18n import locative, tr_dec
from pcc.paths import AppPaths
from pcc.services import RuntimeConfig, Services

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git kurulu değil (keşif masaüstü özelliğidir)")


def _git_repo(path: Path, files: dict[str, str]) -> Path:
    path.mkdir(parents=True)
    for name, content in files.items():
        f = path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content, encoding="utf-8")
    run = lambda *a: subprocess.run(["git", "-C", str(path), *a], check=True, capture_output=True)  # noqa: E731
    run("init", "-q", "-b", "main")
    run("-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    run("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "ilk")
    return path


@needs_git
def test_repo_incelemesi_salt_okunur(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path / "ornek-site", {
        "package.json": '{"dependencies": {"next": "^16.2.0"}}',
        "src/config.ts": 'export const URL = "https://www.ornek.com"; // https://github.com/x',
        "blogs/a.md": "# A https://www.ornek.com/blog/a", "blogs/b.md": "x",
    })
    (repo / "kirli.txt").write_text("commit edilmedi", encoding="utf-8")
    index_before = (repo / ".git" / "index").read_bytes()
    info = inspect_repo(repo)
    assert (repo / ".git" / "index").read_bytes() == index_before, "keşif git indeksine yazmamalı"
    assert info["stack"] == "Next.js 16.2.0" and info["dirty"] == 1 and info["branch"] == "main"
    assert dict(info["top_hosts"]).get("www.ornek.com") == 2
    assert "github.com" not in dict(info["top_hosts"])
    assert info["content_hints"] == {"blog_md": 2}


@needs_git
def test_eslestirme_partner_baglantilarina_aldanmaz(svc: Services, tmp_path: Path) -> None:
    root = tmp_path / "projeler"
    # Bir sitenin içeriği başka siteye çok bağlantı verse de o sitenin reposu sayılmamalı.
    _git_repo(root / "anasite", {"a.ts": "https://www.ornek.com " * 50 + "https://deneme.com.tr " * 20})
    _git_repo(root / "deneme", {"c.ts": "https://deneme.com.tr " * 3})
    _git_repo(root / "alakasiz", {"x.ts": "https://baska.org"})
    src = make_fake_gsc_db(tmp_path / "gsc.db")
    import sqlite3

    c = sqlite3.connect(src)
    c.execute("UPDATE siteler SET site='sc-domain:deneme.com.tr' WHERE site='https://www.deneme.com.tr/'")
    c.commit()
    c.close()
    svc.settings.update({"legacy.gsc_db_path": str(src), "discovery.roots": [str(root)]})
    svc.legacy.snapshot()

    r = build_suggestions(svc)
    by_prop = {s["gsc_property"]: s for s in r["suggestions"]}
    assert by_prop["sc-domain:ornek.com"]["repo"]["folder"] == "anasite"
    assert by_prop["sc-domain:ornek.com"]["primary_domain"] == "www.ornek.com"
    assert by_prop["sc-domain:deneme.com.tr"]["repo"]["folder"] == "deneme"
    assert [u["folder"] for u in r["unmatched_repos"]] == ["alakasiz"]

    out = apply_suggestions(svc, [{
        "name": "Örnek", "slug": "ornek", "primary_domain": "www.ornek.com",
        "gsc_property": "sc-domain:ornek.com", "repo": by_prop["sc-domain:ornek.com"]["repo"],
    }])
    assert out["created"][0]["slug"] == "ornek" and out["skipped"] == []
    again = apply_suggestions(svc, [{"name": "Örnek", "slug": "ornek"}])
    assert again["created"] == [] and "zaten var" in again["skipped"][0]["reason"]
    kinds = sorted(c["kind"] for c in svc.projects.get(out["created"][0]["id"])["connections"])
    assert kinds == ["gsc", "repo"]


def test_saglik_raporu_bekleyen_motorlar_yesil_degil(running: Services) -> None:
    import time

    time.sleep(0.3)
    report = running.health.report()
    by_key = {c["key"]: c for c in report["checks"]}
    assert by_key["database"]["status"] == "ok"
    assert by_key["worker"]["status"] == "ok" and by_key["scheduler"]["status"] == "ok"
    for key in ("gsc", "claude"):
        assert by_key[key]["status"] == "not_configured", key
    assert "Google" in by_key["gsc"]["detail_tr"]
    assert by_key["indexing"]["status"] == "not_configured"
    # Tarayıcı Faz 4'ten beri gerçek; henüz tarama yoksa yeşil değil, "yapılandırılmadı" ve sonraki gece saati.
    assert by_key["crawler"]["status"] == "not_configured"
    assert by_key["crawler"]["detail_tr"].startswith("Henüz tarama yapılmadı · sonraki gece taraması")
    assert by_key["site_alerts"]["status"] == "not_configured"
    # Kural motoru Faz 3'ten beri gerçek: kendi örnek paketini çalıştırıp sonucunu bildirir.
    assert by_key["rules"]["status"] == "ok"
    assert "örnek testleri" in by_key["rules"]["detail_tr"] and "aktif strateji yok" in by_key["rules"]["detail_tr"]


def test_turkce_bulunma_eki() -> None:
    expected = {1: "'de", 2: "'de", 3: "'te", 4: "'te", 5: "'te", 6: "'da", 7: "'de", 8: "'de", 9: "'da",
                10: "'da", 11: "'de", 14: "'te", 16: "'da", 18: "'de", 20: "'de", 30: "'da", 40: "'ta",
                50: "'de", 60: "'ta", 70: "'te", 80: "'de", 90: "'da", 100: "'de", 0: "'da"}
    for n, ek in expected.items():
        assert locative(n) == ek, n
    assert tr_dec(71.62) == "71,6" and tr_dec(1234.5) == "1.234,5" and tr_dec(3, 2) == "3,00"


def test_saglik_kapali_plan_yesil_gosterilmez(svc: Services) -> None:
    """Zamanlanmış yedek planı elle kapatıldıysa son yedek taze olsa da Yedekleme yeşil görünmez."""
    svc.scheduler.ensure_defaults()
    svc.backups.create(kind="manual")
    with svc.db.tx() as c:
        c.execute("UPDATE schedules SET enabled=0 WHERE key='backup.scheduled'")
    by_key = {c["key"]: c for c in svc.health.report()["checks"]}
    assert by_key["backup"]["status"] == "warning"
    assert "kapalı plan: Zamanlanmış veritabanı yedeği" in by_key["backup"]["detail_tr"]
    assert by_key["crawler"]["label_tr"] == "Tarayıcı"


def test_yeni_kurulum_saglikli_acilir(paths: AppPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hiçbir ayara dokunulmamış yeni kurulum "uyarı" göstermez: varsayılanı kapalı plan "elle kapatıldı" sayılmaz, ilk
    yedek sırası gelmeden eksik sayılmaz. İlk yedek alınamadıysa uyarı yine çıkar."""
    import time
    from types import SimpleNamespace

    from pcc.timeutil import now_iso

    monkeypatch.setattr("pcc.health.shutil.disk_usage", lambda _p: SimpleNamespace(free=100 * 1024**3))
    s = Services(paths, RuntimeConfig(boot_id="testboot0003", token="t" * 24, dev=False, port=18767))
    s.init_storage()
    try:
        s.scheduler.ensure_defaults()
        s.worker.last_tick = s.scheduler.last_tick = time.time()
        off = {r["key"] for r in s.scheduler.list() if not r["enabled"]}
        assert "appstore.console" in off and all(r["setting_key"] for r in s.scheduler.list() if not r["enabled"])
        report = s.health.report()
        assert [c["key"] for c in report["checks"] if c["status"] in ("warning", "error")] == []
        assert report["overall"] == "ok"
        backup = next(c for c in report["checks"] if c["key"] == "backup")
        assert backup["status"] == "not_configured"  # ölçülmedi: yeşil değil
        with s.db.tx() as c:
            c.execute("UPDATE schedules SET last_run_at=? WHERE key='backup.scheduled'", (now_iso(),))
        report = s.health.report()
        assert next(c for c in report["checks"] if c["key"] == "backup")["status"] == "warning"
        assert report["overall"] == "warning"
    finally:
        s.db.close_all()


def test_saglik_yeni_denetimler_olculmeyeni_yesil_gostermez(svc: Services) -> None:
    """Faz 64: son 24 saatin işleri, Coolify, GitHub ve Search Console okuyucusu; veri yoksa yeşil değil."""
    from pcc.timeutil import in_seconds, now_iso

    svc.scheduler.ensure_defaults()
    by_key = {c["key"]: c for c in svc.health.report()["checks"]}
    for key in ("jobs_recent", "coolify", "github", "gsc_reader"):
        assert by_key[key]["status"] == "not_configured", key
    assert "agent_link" not in by_key  # bu bilgisayar ekip sunucusuna bağlı değil

    job_id, _ = svc.queue.enqueue("system.ping")
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status='failed', finished_at=?, title_tr='Deneme işi' WHERE id=?",
                  (in_seconds(-60), job_id))
        c.execute("INSERT INTO coolify_servers(name, base_url, credential_label, enabled, last_ok_at, last_error,"
                  " created_at, updated_at) VALUES ('ana', 'https://c.example.com', 'coolify.ana', 1, ?, NULL, ?, ?)",
                  (now, now, now))
    by_key = {c["key"]: c for c in svc.health.report()["checks"]}
    assert by_key["jobs_recent"]["status"] == "warning" and "Deneme işi" in by_key["jobs_recent"]["detail_tr"]
    assert by_key["jobs_recent"]["failed"] == 1
    assert by_key["coolify"]["status"] == "ok" and "1 sunucu" in by_key["coolify"]["detail_tr"]

    with svc.db.tx() as c:
        c.execute("UPDATE coolify_servers SET last_error='401 yetkisiz'")
    coolify = next(c for c in svc.health.report()["checks"] if c["key"] == "coolify")
    assert coolify["status"] == "warning" and "401 yetkisiz" in coolify["detail_tr"]
