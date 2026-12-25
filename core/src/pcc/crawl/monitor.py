# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sürekli izleme: ana sayfa erişilebilirliği (uptime), TLS sertifikası ve açıkta kalmış dosyalar.

- Uptime: her proje için ana sayfaya tek GET (gövde okunmaz); art arda 3 başarısız kontrol → kritik alarm,
  ilk başarılı kontrolde alarm kapanır. 30 günden eski kayıtlar silinir.
- TLS: günde bir; sertifika bitişine 14 günden az → uyarı, 7 günden az ya da bitmiş → kritik.
- Açık dosyalar (gece taramasında): /.env ve /.git/HEAD. İçerik ASLA saklanmaz; yalnızca durum kodu, boyut ve
  SHA-256 kaydedilir. Tek sayfa uygulamalarının her adrese döndürdüğü HTML "açık" sayılmaz.
"""

from __future__ import annotations

import hashlib
import logging
import re
import socket
import ssl
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.crawl.alerts import SiteAlerts
from pcc.crawl.fetcher import USER_AGENT, CrawlFetcher
from pcc.crawl.polite import server_key, shared_budgets
from pcc.timeutil import iso, now_iso, utcnow

if TYPE_CHECKING:
    from pcc.crawl.runner import ProjectRun
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.crawl.monitor")
FAILS_TO_ALERT = 3
UPTIME_RETENTION_DAYS = 30
_ENV_LINE = re.compile(r"^\s*[A-Z][A-Z0-9_]{2,}\s*=", re.M)
_GIT_HEAD = re.compile(rb"^(ref: refs/|[0-9a-f]{40}\s*$)")


def _active_projects(svc: Services) -> list[dict[str, Any]]:
    return svc.db.query("SELECT id, name, primary_domain, server_ref FROM projects WHERE status='active'"
                        " AND primary_domain IS NOT NULL ORDER BY id")


def uptime_client() -> Any:
    import httpx2

    return httpx2.Client(timeout=httpx2.Timeout(15.0, connect=8.0), follow_redirects=True,
                         headers={"User-Agent": USER_AGENT})


def uptime_job(ctx: JobContext) -> dict[str, Any]:
    svc = ctx.svc
    alerts = SiteAlerts(svc)
    results = {}
    budgets = shared_budgets(svc.settings)
    with uptime_client() as client:
        for p in _active_projects(svc):
            url = f"https://{p['primary_domain']}/"
            status, error = None, None
            with budgets.slot(server_key(p)):   # aynı sunucudaki siteler art arda sorulmaz; bekleme süreye girmez
                t0 = time.monotonic()
                try:
                    with client.stream("GET", url) as r:
                        status = r.status_code
                except Exception as exc:
                    error = f"ulaşılamadı: {type(exc).__name__}"
                elapsed = int((time.monotonic() - t0) * 1000)
            ok = status is not None and status < 500
            with svc.db.tx() as c:
                c.execute("INSERT INTO uptime_checks(project_id, checked_at, url, status, ok, elapsed_ms, error)"
                          " VALUES (?, ?, ?, ?, ?, ?, ?)", (p["id"], now_iso(), url, status, 1 if ok else 0,
                                                           elapsed, error))
            recent = svc.db.query("SELECT ok FROM uptime_checks WHERE project_id=? ORDER BY id DESC LIMIT ?",
                                  (p["id"], FAILS_TO_ALERT))
            if ok:
                alerts.resolve(p["id"], "uptime_down")
            elif len(recent) == FAILS_TO_ALERT and not any(r["ok"] for r in recent):
                alerts.open(p["id"], "uptime_down", "critical", "Site erişilemiyor",
                            detail_tr=f"Ana sayfa art arda {FAILS_TO_ALERT} kontrolde yanıt vermedi "
                                      f"(son: {status or error}).", details={"url": url})
            results[p["name"]] = {"status": status, "ok": ok, "ms": elapsed}
    with svc.db.tx() as c:
        c.execute("DELETE FROM uptime_checks WHERE checked_at < ?",
                  (iso(utcnow() - timedelta(days=UPTIME_RETENTION_DAYS)),))
    return {"checked": len(results), "down": sum(1 for r in results.values() if not r["ok"])}


def cert_not_after(host: str, *, timeout: float = 10.0) -> tuple[datetime | None, str | None, str | None]:
    """(bitiş, yayımlayan, hata). Doğrulama başarısızsa hata metni döner."""
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((host, 443), timeout=timeout) as sock, \
                ctx.wrap_socket(sock, server_hostname=host) as tls:
            cert = tls.getpeercert()
    except ssl.SSLCertVerificationError as exc:
        return None, None, f"sertifika doğrulanamadı: {exc.verify_message}"
    except (OSError, ssl.SSLError) as exc:
        return None, None, f"TLS bağlantısı kurulamadı: {type(exc).__name__}"
    not_after = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), UTC)
    issuer = ", ".join(v for part in cert.get("issuer", ()) for k, v in part if k in ("organizationName",
                                                                                      "commonName"))
    return not_after, issuer or None, None


def tls_job(ctx: JobContext) -> dict[str, Any]:
    svc = ctx.svc
    alerts = SiteAlerts(svc)
    checked = 0
    budgets = shared_budgets(svc.settings)
    for p in _active_projects(svc):
        host = p["primary_domain"]
        with budgets.slot(server_key(p)):
            not_after, issuer, error = cert_not_after(host)
        with svc.db.tx() as c:
            c.execute("INSERT INTO tls_status(project_id, host, checked_at, not_after, issuer, error)"
                      " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, host) DO UPDATE SET"
                      " checked_at=excluded.checked_at, not_after=excluded.not_after, issuer=excluded.issuer,"
                      " error=excluded.error", (p["id"], host, now_iso(), iso(not_after) if not_after else None,
                                                issuer, error))
        checked += 1
        if error:
            alerts.open(p["id"], "tls_error", "error", "SSL sertifikası doğrulanamadı", target=host, detail_tr=error)
            continue
        alerts.resolve(p["id"], "tls_error", host)
        days = (not_after - utcnow()).days if not_after else None
        if days is not None and days < 14:
            severity = "critical" if days < 7 else "warning"
            title = "SSL sertifikasının süresi doldu" if days < 0 else f"SSL sertifikası {days} gün içinde bitiyor"
            alerts.open(p["id"], "tls_expiry", severity, title, target=host,
                        detail_tr=f"Bitiş: {not_after:%d.%m.%Y}" + (f" · {issuer}" if issuer else ""))
        else:
            alerts.resolve(p["id"], "tls_expiry", host)
    return {"checked": checked}


def looks_exposed(path: str, status: int, content_type: str | None, body: bytes) -> bool:
    if status != 200 or not body or (content_type and "html" in content_type):
        return False
    if path == "/.git/HEAD":
        return bool(_GIT_HEAD.match(body[:100]))
    text = body[:4096].decode("utf-8", errors="ignore")
    return len(_ENV_LINE.findall(text)) >= 2 and "<html" not in text.lower()


def check_exposed(svc: Services, p: ProjectRun, fetcher: CrawlFetcher, stop: threading.Event) -> None:
    """/.env ve /.git/HEAD herkese açık mı? İçerik saklanmaz, yalnızca durum/boyut/özet."""
    alerts = SiteAlerts(svc)
    base = p.home_url.rstrip("/")
    host = urlsplit(base).hostname or ""
    for path in ("/.env", "/.git/HEAD"):
        res = fetcher.get(base + path, server_key=p.server_key, stop=stop, follow_hosts=frozenset(), accept="*/*",
                          want_body="any", max_bytes=4096, follow=False)
        if res.stopped:
            return
        if looks_exposed(path, res.status, res.content_type, res.body):
            alerts.open(p.id, "exposed_file", "critical", f"Gizli dosya herkese açık: {path}", target=host + path,
                        detail_tr="Dosya internetten indirilebiliyor; içeriği DevKubbe tarafından saklanmadı. Sunucuda "
                                  "erişimi hemen kapatın ve içindeki anahtarları değiştirin.",
                        details={"status": res.status, "bytes": len(res.body),
                                 "sha256": hashlib.sha256(res.body).hexdigest()})
        elif res.status:
            alerts.resolve(p.id, "exposed_file", host + path)
