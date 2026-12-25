# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Security servisi: taşıma/başlık/cookie/CORS/TLS pasif problama, açıkta kalan dosya taraması,
repo bağımlılık/gizli anahtar taraması (bkz. pcc.secaudit.repoaudit — bu sürümde her zaman
'kontrol edilmedi'). Aktif saldırı/kaba kuvvet/yük testi YOK; her prob tek seferlik ve salt-okunur, aynı sunucuya
en az 1 saniye arayla gider (bkz. pcc.crawl.polite.shared_budgets).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.claude.clone import clone_root
from pcc.crawl.polite import server_key, shared_budgets
from pcc.secaudit.model import (
    ADMIN_PANEL_PATHS,
    EXPOSED_FILE_PATHS,
    PROBE_ORIGIN,
    RATE_LIMIT_HEADERS,
    SECURITY_HEADERS,
)
from pcc.secaudit.probe import (
    HttpFetcher,
    LiveHttpFetcher,
    LiveTlsProbe,
    PoliteHttpFetcher,
    PoliteTlsProbe,
    TlsProbe,
)
from pcc.secaudit.repoaudit import RepoAuditError, audit_dependencies, scan_secrets
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

_ALL_HEADERS = SECURITY_HEADERS + RATE_LIMIT_HEADERS  # rate limit başlıkları da pasif olarak okunur


class SecurityServiceError(ValueError):
    pass


def default_http_fetcher(trusted_hosts: set[str]) -> HttpFetcher:
    # httpx2: paketlenmiş çekirdekte yalnız bu var (eski `httpx` adı GEO/güvenlik taramalarını düşürüyordu).
    import httpx2

    return LiveHttpFetcher(httpx2.Client(follow_redirects=False, timeout=httpx2.Timeout(10.0, connect=8.0)),
                           trusted_hosts=trusted_hosts)


def default_tls_probe(trusted_hosts: set[str]) -> TlsProbe:
    return LiveTlsProbe(trusted_hosts=trusted_hosts)


class Security:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    def _hosts(self, project_id: int) -> list[str]:
        p = self.svc.projects.get(project_id)
        return [h["host"] for h in p["hosts"]]

    # --- tarama --------------------------------------------------------------------------------
    def scan(self, project_id: int, *, ctx: JobContext | None = None, http: HttpFetcher | None = None,
             tls: TlsProbe | None = None) -> dict[str, Any]:
        project = self.svc.projects.get(project_id)
        hosts = self._hosts(project_id)
        if not hosts:
            raise SecurityServiceError("Projede tanımlı host yok; önce bir alan adı ekleyin")
        trusted = set(hosts)
        # Verilen istemci (testler) olduğu gibi kullanılır; gerçek problar sunucu bütçesinden geçer.
        budgets, key = shared_budgets(self.svc.settings), server_key(project, hosts)
        http = http or PoliteHttpFetcher(default_http_fetcher(trusted), budgets, key)
        tls = tls or PoliteTlsProbe(default_tls_probe(trusted), budgets, key)
        now = now_iso()
        with self.db.tx() as c:
            scan_id = c.execute(
                "INSERT INTO security_scans(project_id, started_at, status) VALUES (?, ?, 'running')",
                (project_id, now)).lastrowid
        try:
            for i, host in enumerate(hosts):
                if ctx is not None:
                    ctx.check_cancel()
                    ctx.progress((i + 1) / max(len(hosts), 1), host)
                self._probe_headers_cookies_cors(scan_id, project_id, host, http)
                self._probe_tls(scan_id, project_id, host, tls)
                self._probe_exposed(scan_id, project_id, host, http)
            self._repo_audit(scan_id, project_id)
            with self.db.tx() as c:
                c.execute("UPDATE security_scans SET status='done', finished_at=? WHERE id=?",
                         (now_iso(), scan_id))
        except Exception as exc:
            with self.db.tx() as c:
                c.execute("UPDATE security_scans SET status='failed', finished_at=?, note_tr=? WHERE id=?",
                         (now_iso(), str(exc), scan_id))
            raise
        self.svc.audit.record("security.scan", f"Güvenlik taraması tamamlandı: {', '.join(hosts)}",
                              actor_type="system", actor="security", project_id=project_id,
                              entity_type="security_scan", entity_id=scan_id)
        return self.get_scan(scan_id)

    def _probe_headers_cookies_cors(self, scan_id: int, project_id: int, host: str, http: HttpFetcher) -> None:
        now = now_iso()
        url = f"https://{host}/"
        resp = http.get(url)
        with self.db.tx() as c:
            for header in _ALL_HEADERS:
                present = header in resp.headers
                c.execute(
                    "INSERT INTO security_header_results(scan_id, project_id, host, header, present, value,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (scan_id, project_id, host, header, int(present), resp.headers.get(header), now))
            for name, flags in _parse_set_cookie(resp.headers.get("set-cookie", "")):
                c.execute(
                    "INSERT INTO security_cookie_results(scan_id, project_id, host, cookie_name, secure,"
                    " http_only, same_site, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (scan_id, project_id, host, name, int(flags["secure"]), int(flags["http_only"]),
                     flags["same_site"], now))
        cors = http.get(url, headers={"Origin": PROBE_ORIGIN})
        acao = cors.headers.get("access-control-allow-origin")
        reflected = acao == PROBE_ORIGIN or acao == "*"
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO security_cors_results(scan_id, project_id, host, probe_origin, reflected,"
                " allow_credentials, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (scan_id, project_id, host, PROBE_ORIGIN, int(reflected),
                 int(cors.headers.get("access-control-allow-credentials", "").lower() == "true"), now))

    def _probe_tls(self, scan_id: int, project_id: int, host: str, tls: TlsProbe) -> None:
        info = tls.probe(host)
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO security_tls_results(scan_id, project_id, host, reachable, not_after,"
                " days_remaining, issuer, chain_length, error_tr, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (scan_id, project_id, host, int(info.reachable), info.not_after, info.days_remaining,
                 info.issuer, info.chain_length, info.error_tr, now_iso()))

    def _probe_exposed(self, scan_id: int, project_id: int, host: str, http: HttpFetcher) -> None:
        now = now_iso()
        targets: list[tuple[str, str]] = [(f"https://{host}{p}", p) for p in EXPOSED_FILE_PATHS]
        targets += [(f"https://{host}{p}", p) for p in ADMIN_PANEL_PATHS if not p.startswith(":")]
        targets += [(f"http://{host}{p}/", p) for p in ADMIN_PANEL_PATHS if p.startswith(":")]
        # Önce istekler, sonra tek yazma işlemi: bütçe beklenirken veritabanının yazma kilidi tutulmaz.
        responses = [(path, http.get(url)) for url, path in targets]
        with self.db.tx() as c:
            for path, resp in responses:
                kind = "panel" if path in ADMIN_PANEL_PATHS else "dosya"
                exposed = resp.status == 200
                c.execute(
                    "INSERT INTO security_exposed_results(scan_id, project_id, host, path, kind, status,"
                    " size_bytes, content_hash, exposed, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (scan_id, project_id, host, path, kind, resp.status, resp.size, resp.content_hash,
                     int(exposed), now))

    def _repo_audit(self, scan_id: int, project_id: int) -> None:
        p = self.svc.projects.get(project_id)
        repo_root = clone_root() / p["slug"]
        now = now_iso()
        try:
            findings = scan_secrets(Path(repo_root))
        except RepoAuditError:
            findings = []  # klon yok (her zaman böyle, REAL_CLONING_ENABLED=False) — hiçbir dosya okunmadı
        with self.db.tx() as c:
            for f in findings:
                c.execute(
                    "INSERT INTO security_secret_findings(scan_id, project_id, file_path, line_no, pattern_kind,"
                    " masked, value_hash, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (scan_id, project_id, f.file_path, f.line_no, f.pattern_kind, f.masked, f.value_hash, now))
            dep = audit_dependencies(Path(repo_root))
            c.execute(
                "INSERT INTO security_dependency_results(scan_id, project_id, ecosystem, checked, low, moderate,"
                " high, critical, reason_tr, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (scan_id, project_id, dep["ecosystem"], int(dep.get("checked", False)), dep.get("low", 0),
                 dep.get("moderate", 0), dep.get("high", 0), dep.get("critical", 0), dep.get("reason_tr"), now))

    # --- okuma -----------------------------------------------------------------------------------
    def get_scan(self, scan_id: int) -> dict[str, Any]:
        scan = self.db.one("SELECT * FROM security_scans WHERE id=?", (scan_id,))
        if scan is None:
            raise SecurityServiceError(f"Tarama bulunamadı: {scan_id}")
        scan["headers"] = self.db.query(
            "SELECT host, header, present, value FROM security_header_results WHERE scan_id=? ORDER BY host, header",
            (scan_id,))
        scan["cookies"] = self.db.query(
            "SELECT host, cookie_name, secure, http_only, same_site FROM security_cookie_results WHERE scan_id=?"
            " ORDER BY host, cookie_name", (scan_id,))
        scan["cors"] = self.db.query(
            "SELECT host, probe_origin, reflected, allow_credentials FROM security_cors_results WHERE scan_id=?"
            " ORDER BY host", (scan_id,))
        scan["tls"] = self.db.query(
            "SELECT host, reachable, not_after, days_remaining, issuer, chain_length, error_tr"
            " FROM security_tls_results WHERE scan_id=? ORDER BY host", (scan_id,))
        scan["exposed"] = self.db.query(
            "SELECT host, path, kind, status, size_bytes, content_hash, exposed FROM security_exposed_results"
            " WHERE scan_id=? ORDER BY host, path", (scan_id,))
        scan["secrets"] = self.db.query(
            "SELECT file_path, line_no, pattern_kind, masked, value_hash FROM security_secret_findings"
            " WHERE scan_id=? ORDER BY file_path, line_no", (scan_id,))
        scan["dependencies"] = self.db.query(
            "SELECT ecosystem, checked, low, moderate, high, critical, reason_tr FROM security_dependency_results"
            " WHERE scan_id=?", (scan_id,))
        return scan

    def latest(self, project_id: int) -> dict[str, Any] | None:
        self.svc.projects.get(project_id)
        row = self.db.one(
            "SELECT id FROM security_scans WHERE project_id=? AND status='done' ORDER BY started_at DESC LIMIT 1",
            (project_id,))
        return self.get_scan(row["id"]) if row else None

    def history(self, project_id: int, limit: int = 50) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        return self.db.query(
            "SELECT id, started_at, finished_at, status, note_tr FROM security_scans WHERE project_id=?"
            " ORDER BY started_at DESC LIMIT ?", (project_id, limit))


def _parse_set_cookie(raw: str) -> list[tuple[str, dict[str, Any]]]:
    """Tek bir Set-Cookie değerini ayrıştırır (httpx birden fazla cookie'yi virgülle birleştirebilir;
    test/gerçek ortamda genelde tek tanımlı çerez beklenir, bu basit ayrıştırma yeterlidir)."""
    if not raw:
        return []
    out: list[tuple[str, dict[str, Any]]] = []
    for part in raw.split(", "):
        bits = [b.strip() for b in part.split(";")]
        if not bits or "=" not in bits[0]:
            continue
        name = bits[0].split("=", 1)[0]
        lower = {b.lower() for b in bits[1:]}
        same_site = next((b.split("=", 1)[1] for b in bits[1:] if b.lower().startswith("samesite=")), None)
        out.append((name, {"secure": "secure" in lower, "http_only": "httponly" in lower, "same_site": same_site}))
    return out
