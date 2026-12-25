# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ekran görüntüleri için örnek tarama verisi (gerçek ağ YOK): testlerdeki sahte site iki kez taranır (temel çizgi +
değişiklikler); alarm, erişilebilirlik, SSL ve git izleme kayıtları eklenir. İzleme planları kapatılır ki örnek
çekirdek gerçek adreslere (.test alan adları hiçbir zaman çözülmez) istek denemesin.

Kullanım: core\\.venv\\Scripts\\python.exe scripts\\e2e\\tarama_ornek.py <boş-veri-klasörü>
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core" / "tests"))

from test_crawl_run import BASE, HOST, Site, article, crawl, make_project  # noqa: E402 — sahte site düzeneği

from pcc.crawl.alerts import SiteAlerts  # noqa: E402
from pcc.paths import AppPaths  # noqa: E402
from pcc.services import RuntimeConfig, Services  # noqa: E402
from pcc.timeutil import iso, utcnow  # noqa: E402


def main(target: Path) -> None:
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"Klasör boş değil: {target}")
    paths = AppPaths(target)
    paths.ensure()
    svc = Services(paths, RuntimeConfig(boot_id="ornek0000001", token="ornek", dev=True, port=0))
    svc.init_storage()
    pid = make_project(svc)
    svc.projects.create({"name": "Henüz Taranmamış Site", "primary_domain": "www.bekleyen.test",
                         "server_ref": "10.0.0.2"})
    crawl(svc, Site(), pid)
    site = Site(build="b2")
    html = {"content-type": "text/html; charset=utf-8"}
    site.pages["/blog/a"] = (200, html, article("Umre Rehberi 2027", "Umre için hazırlık adımları " * 20,
                                                build="b2").encode())
    site.pages["/blog/b"] = (404, html, b"yok")
    site.pages["/blog/c"] = (200, html, article("Vize", "Vize işlemleri " * 24 + "Yeni kural eklendi.",
                                                build="b2").encode())
    crawl(svc, site, pid)

    now = utcnow()
    expires = now + timedelta(days=12, hours=3)   # uyarı metni ile sertifika kaydı aynı tarihi göstersin
    SiteAlerts(svc).open(pid, "tls_expiry", "warning", "SSL sertifikası 12 gün içinde bitiyor", target=HOST,
                         detail_tr=f"Bitiş: {expires:%d.%m.%Y} · Let's Encrypt")
    with svc.db.tx() as c:
        for i in range(24):
            at = now - timedelta(minutes=5 * i)
            ok = i != 7
            c.execute("INSERT INTO uptime_checks(project_id, checked_at, url, status, ok, elapsed_ms, error)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?)", (pid, iso(at), f"{BASE}/", 200 if ok else 503, 1 if ok else 0,
                                                        310 + (i * 17) % 90, None))
        c.execute("INSERT INTO tls_status(project_id, host, checked_at, not_after, issuer, error) VALUES"
                  " (?, ?, ?, ?, ?, NULL)", (pid, HOST, iso(now), iso(expires),
                                             "Let's Encrypt, R11"))
        c.execute("INSERT INTO project_connections(project_id, kind, config_json, created_at, updated_at)"
                  " VALUES (?, 'repo', ?, ?, ?) ON CONFLICT DO NOTHING",
                  (pid, json.dumps({"path": "C:/ornek/repo", "remote_url": "https://github.com/ornek/site.git",
                                    "default_branch": "main"}), iso(now), iso(now)))
        c.execute("INSERT INTO repo_mirrors(project_id, remote_url, default_branch, mirror_path, head_sha,"
                  " last_fetch_at, last_error, quiet_until) VALUES (?, ?, 'main', ?, ?, ?, NULL, ?)",
                  (pid, "https://github.com/ornek/site.git", str(paths.root / "git" / "ornek.git"),
                   "4f2a9c1e0b7d", iso(now - timedelta(minutes=3)), iso(now + timedelta(minutes=14))))
        c.execute("INSERT INTO repo_commits(project_id, sha, parent_sha, committed_at, author, subject, files_json,"
                  " detected_at, recheck_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (pid, "4f2a9c1e0b7d", "9b1c", iso(now - timedelta(minutes=6)), "Örnek Geliştirici",
                   "Umre rehberi 2027 güncellendi", json.dumps(["blogs/umre-rehberi.md"]), iso(now),
                   json.dumps({"urls": 1, "reason_tr": "içerik dosyası: umre-rehberi", "job_id": None})))
    svc.scheduler.ensure_defaults()
    with svc.db.tx() as c:   # örnek çekirdek dışarıya istek göndermesin
        c.execute("UPDATE schedules SET enabled=0 WHERE key IN ('monitor.uptime', 'monitor.tls', 'git.watch',"
                  " 'legacy.gsc_snapshot')")
    svc.db.close_all()
    print(f"Örnek tarama verisi hazır: {target} (proje {pid})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
