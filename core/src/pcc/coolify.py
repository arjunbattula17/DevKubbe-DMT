# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Coolify deploy takibi — okuma (GET). Tek istisna (Faz 60): kullanıcının onayladığı "Yeniden dağıt"
(`Coolify.redeploy`, Coolify'ın Redeploy düğmesi); bunun dışında Coolify'da hiçbir şey değiştirilmez/tetiklenmez.

- Sunucu başına adres + API token (credentials: "coolify:<ad>", DPAPI). Token "read" yetkili olmalı; yeniden
  dağıtım için ayrıca "deploy" yetkisi gerekir (yoksa Coolify 403 döner, izleme etkilenmez).
- İzleyici iş parçacığı: her FULL_INTERVAL'da tam eşitleme (uygulamalar + son deploy'lar); push sonrası ya da
  deploy sürerken "sıcak" uygulamalar FAST_INTERVAL'da yalnız deploy listesiyle izlenir.
- Bildirim: deploy başarısız (error, log kuyruğuyla), deploy tamamlandı (success), uygulama durdu/sağlıksız
  (warning) ve düzeldi, sunucuya ulaşılamıyor (warning). İlk eşitlemedeki geçmiş kayıtlar bildirilmez.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import UTC, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.timeutil import in_seconds, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.coolify")

FULL_INTERVAL = 120.0
FAST_INTERVAL = 15.0
HOT_SECONDS = 15 * 60
FINAL = ("finished", "failed", "cancelled-by-user")
ACTIVE = ("queued", "in_progress")
STALE_NOTIFY = timedelta(minutes=30)
USER_AGENT = "PCC/1.0 (Coolify izleme; salt-okunur)"


class CoolifyError(RuntimeError):
    pass


def normalize_repo(value: str | None) -> str | None:
    """'https://github.com/A/b.git', 'git@github.com:A/b.git', 'A/b' → 'a/b'."""
    if not value:
        return None
    v = value.strip().lower()
    v = re.sub(r"^[a-z+]+://", "", v)
    v = re.sub(r"^[^@/]+@", "", v)
    v = v.replace(":", "/")
    parts = [p for p in v.split("/") if p]
    if len(parts) >= 3 and "." in parts[0]:
        parts = parts[1:]
    if len(parts) < 2:
        return None
    return f"{parts[0]}/{parts[1].removesuffix('.git')}"


def fqdn_hosts(fqdn: str | None) -> list[str]:
    hosts: list[str] = []
    for part in (fqdn or "").split(","):
        h = re.sub(r"^[a-z]+://", "", part.strip().lower()).split("/")[0].split(":")[0]
        if h and h not in hosts:
            hosts.append(h)
    return hosts


def _bare(host: str) -> str:
    return host.removeprefix("www.")


def is_bad_status(status: str | None) -> bool:
    s = (status or "").lower()
    return s.startswith(("exited", "restarting", "degraded")) or "unhealthy" in s


_TRAILER = re.compile(r"\s*(?:co-authored-by|signed-off-by|reviewed-by):.*$", re.I | re.S)


def commit_subject(message: str | None, limit: int = 120) -> str:
    """Commit iletisinin konu satırı. Coolify bazı iletileri satır sonları silinmiş verir; o zaman
    "Co-Authored-By:" gibi ekler konuya yapışıyordu. Uzun konu "…" ile kısaltılır."""
    lines = (message or "").strip().splitlines()
    subject = _TRAILER.sub("", lines[0]).strip() if lines else ""
    return subject if len(subject) <= limit else subject[: limit - 1].rstrip() + "…"


def log_tail(raw: Any, lines: int = 12, *, include_hidden: bool = False) -> str | None:
    """Coolify deploy günlüğü (JSON dizi: {output, hidden, type}) → son satırlar.

    `include_hidden=False` (bildirim/kart için kısa özet): Coolify'da arayüzde katlanmış ("hidden")
    adımlar atlanır, görünen yalnızca buildkit'in genel "failed to solve" özetidir. Gerçek npm/derleme
    hatası genelde tam da bu katlanmış adımların içindedir (Faz 50c, bir sitedeki ilk canlı denemede
    görüldü: saklanan 12 satır yalnızca genel Docker hatasını içeriyordu, Claude asıl hatayı bulmak için
    depoda build'i yeniden çalıştırmak zorunda kaldı). "Sorunu çöz" prompt'u için `include_hidden=True`
    + daha büyük `lines` kullanılır.
    """
    if not raw:
        return None
    try:
        entries = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        return str(raw)[-1500:]
    out: list[str] = []
    for e in entries if isinstance(entries, list) else []:
        if not isinstance(e, dict) or (e.get("hidden") and not include_hidden):
            continue
        for ln in str(e.get("output") or "").splitlines():
            if ln.strip():
                out.append(ln.rstrip()[:300])
    return "\n".join(out[-lines:]) or None


class CoolifyClient:
    def __init__(self, base_url: str, token: str, *, transport: Any = None, timeout: float = 20.0) -> None:
        import httpx2

        self.base = base_url.rstrip("/")
        self._http = httpx2.Client(base_url=self.base + "/api/v1", transport=transport,
                                   timeout=httpx2.Timeout(timeout, connect=8.0),
                                   headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                            "User-Agent": USER_AGENT})

    def __enter__(self) -> CoolifyClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self._http.close()

    def _get(self, path: str, params: dict[str, Any] | None = None, *, forbidden: str | None = None) -> Any:
        return self._call("GET", path, params=params, forbidden=forbidden)

    def _call(self, method: str, path: str, *, params: dict[str, Any] | None = None,
              json: dict[str, Any] | None = None, forbidden: str | None = None) -> Any:
        try:
            r = self._http.request(method, path, params=params, json=json)
        except Exception as exc:
            raise CoolifyError(f"Coolify sunucusuna ulaşılamadı ({type(exc).__name__})") from exc
        if r.status_code == 401:
            raise CoolifyError("Token geçersiz ya da silinmiş (401)")
        if r.status_code == 403:
            raise CoolifyError(forbidden or "Token'ın bu işlem için yetkisi yok ya da API bu IP'ye kapalı (403)")
        if r.status_code >= 400:
            raise CoolifyError(f"Coolify hata döndürdü: HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError:
            if path == "/version":
                return r.text.strip().strip('"')
            raise CoolifyError("Coolify yanıtı okunamadı (JSON değil)") from None

    def version(self) -> str:
        return str(self._get("/version"))

    def applications(self) -> list[dict[str, Any]]:
        data = self._get("/applications")
        if not isinstance(data, list):
            # Boş liste "tüm uygulamalar kalktı" demektir; beklenmeyen yanıt öyle yorumlanmamalı
            raise CoolifyError("Coolify uygulama listesi beklenen biçimde değil")
        return data

    def running_deployments(self) -> list[dict[str, Any]]:
        data = self._get("/deployments")
        return data if isinstance(data, list) else []

    def app_deployments(self, uuid: str, take: int = 5) -> list[dict[str, Any]]:
        data = self._get(f"/deployments/applications/{uuid}", {"skip": 0, "take": take})
        if isinstance(data, dict):
            return list(data.get("deployments") or [])
        return data if isinstance(data, list) else []

    def deploy(self, uuid: str, *, force: bool = False) -> str | None:
        """Uygulamanın dalındaki son commit'i yeniden dağıtır (Coolify API'de `POST /deploy`; 4.7'den beri GET
        405 döner). force=True Docker önbelleği kullanmadan derler. Kuyruğa alınan deploy'un kimliğini döndürür."""
        data = self._call("POST", "/deploy", json={"uuid": uuid, "force": force},
                          forbidden="Token'ın deploy yetkisi yok (403). Coolify'da Keys & Tokens bölümünden 'read' ve"
                                    " 'deploy' yetkili yeni token oluşturup sunucu ayarına girin.")
        items = data.get("deployments") if isinstance(data, dict) else None
        if not isinstance(items, list) or not items:
            raise CoolifyError("Coolify yeniden dağıtımı kabul etmedi (yanıtta deploy yok)")
        first = items[0] if isinstance(items[0], dict) else {}
        return str(first["deployment_uuid"]) if first.get("deployment_uuid") else None


class Coolify:
    def __init__(self, svc: Services, *, transport: Any = None) -> None:
        self.svc = svc
        self.transport = transport  # testlerde httpx2.MockTransport
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hot: dict[int, float] = {}       # app_id → sıcaklık bitiş (monotonic)
        self._last_full = 0.0

    # --- sunucu yapılandırması -------------------------------------------------------------------
    def servers(self) -> list[dict[str, Any]]:
        rows = self.svc.db.query(
            "SELECT s.id, s.name, s.base_url, s.enabled, s.version, s.last_ok_at, s.last_error, s.created_at,"
            " s.updated_at, (SELECT count(*) FROM coolify_apps a WHERE a.server_id=s.id AND a.gone_at IS NULL)"
            " AS app_count FROM coolify_servers s ORDER BY s.name")
        for r in rows:
            r["enabled"] = bool(r["enabled"])
            r["insecure"] = r["base_url"].startswith("http://")
        return rows

    def _client(self, base_url: str, token: str) -> CoolifyClient:
        return CoolifyClient(base_url, token, transport=self.transport)

    @staticmethod
    def _clean_url(base_url: str) -> str:
        url = base_url.strip().rstrip("/").removesuffix("/api/v1").removesuffix("/api")
        if not re.match(r"^https?://[^/\s]+$", url):
            raise CoolifyError("Adres 'http://IP:8000' ya da 'https://coolify.alanadi.com' biçiminde olmalı")
        return url

    def test(self, base_url: str, token: str) -> dict[str, Any]:
        url = self._clean_url(base_url)
        with self._client(url, token.strip()) as c:
            version = c.version()
            apps = c.applications()
        return {"ok": True, "version": version, "app_count": len(apps)}

    def add_server(self, name: str, base_url: str, token: str, *, actor: str = "kullanici") -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise CoolifyError("Sunucu adı boş olamaz")
        url = self._clean_url(base_url)
        if self.svc.db.one("SELECT id FROM coolify_servers WHERE name=?", (name,)):
            raise CoolifyError(f"'{name}' adlı sunucu zaten var")
        probe = self.test(url, token)
        label = f"coolify:{name}"
        self.svc.credentials.put(label, "coolify_token", token.strip(), {"base_url": url})
        now = now_iso()
        with self.svc.db.tx() as c:
            sid = c.execute(
                "INSERT INTO coolify_servers(name, base_url, credential_label, version, last_ok_at, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (name, url, label, probe["version"], now, now, now),
            ).lastrowid
        self.svc.audit.record("coolify.server_add", f"Coolify sunucusu eklendi: {name}", actor_type="user",
                              actor=actor, entity_type="coolify_server", entity_id=sid, risk="B",
                              details={"adres": url, "surum": probe["version"], "uygulama": probe["app_count"]})
        self.kick()
        return next(s for s in self.servers() if s["id"] == sid)

    def update_server(self, server_id: int, *, base_url: str | None = None, token: str | None = None,
                      enabled: bool | None = None, actor: str = "kullanici") -> dict[str, Any]:
        s = self.svc.db.one("SELECT * FROM coolify_servers WHERE id=?", (server_id,))
        if not s:
            raise CoolifyError("Coolify sunucusu bulunamadı")
        url = self._clean_url(base_url) if base_url else s["base_url"]
        changes: dict[str, Any] = {}
        if url != s["base_url"] and not (token and token.strip()):
            # Kayıtlı anahtar yeni (doğrulanmamış) bir adrese asla gönderilmez: adres değişiyorsa anahtar da girilir
            raise CoolifyError("Sunucu adresi değişiyorsa API anahtarını da yeniden girin")
        if base_url or token:
            secret = token.strip() if token else self.svc.credentials.get_secret(s["credential_label"])
            probe = self.test(url, secret)
            if token:
                self.svc.credentials.put(s["credential_label"], "coolify_token", secret, {"base_url": url})
                changes["token"] = "yenilendi"  # noqa: S105 - denetim notu, sır değil
            changes["version"] = probe["version"]
        if url != s["base_url"]:
            changes["adres"] = url
        if enabled is not None and bool(s["enabled"]) != enabled:
            changes["etkin"] = enabled
        with self.svc.db.tx() as c:
            c.execute("UPDATE coolify_servers SET base_url=?, enabled=?, version=coalesce(?, version),"
                      " last_error=CASE WHEN ? THEN NULL ELSE last_error END, updated_at=? WHERE id=?",
                      (url, int(enabled if enabled is not None else s["enabled"]), changes.get("version"),
                       1 if "version" in changes else 0, now_iso(), server_id))
        if changes:
            self.svc.audit.record("coolify.server_update", f"Coolify sunucusu güncellendi: {s['name']}",
                                  actor_type="user", actor=actor, entity_type="coolify_server",
                                  entity_id=server_id, risk="B", details=changes)
        self.kick()
        return next(x for x in self.servers() if x["id"] == server_id)

    # --- eşitleme -----------------------------------------------------------------------------
    def _project_index(self) -> tuple[dict[str, int], dict[str, int]]:
        by_host: dict[str, int] = {}
        for r in self.svc.db.query("SELECT h.host, h.project_id FROM project_hosts h JOIN projects p"
                                   " ON p.id=h.project_id WHERE p.status != 'archived'"):
            by_host.setdefault(_bare(r["host"]), r["project_id"])
        by_repo: dict[str, int] = {}
        for r in self.svc.db.query("SELECT c.project_id, json_extract(c.config_json, '$.remote_url') AS url"
                                   " FROM project_connections c JOIN projects p ON p.id=c.project_id"
                                   " WHERE c.kind='repo' AND p.status != 'archived'"):
            repo = normalize_repo(r["url"])
            if repo:
                by_repo.setdefault(repo, r["project_id"])
        return by_host, by_repo

    @staticmethod
    def _match(app: dict[str, Any], by_host: dict[str, int], by_repo: dict[str, int]) -> tuple[int | None, str | None]:
        for h in fqdn_hosts(app.get("fqdn")):
            if _bare(h) in by_host:
                return by_host[_bare(h)], f"alan adı: {h}"
        repo = normalize_repo(app.get("git_repository"))
        if repo and repo in by_repo:
            return by_repo[repo], f"repo: {repo}"
        return None, None

    def _upsert_app(self, server_id: int, a: dict[str, Any], idx: tuple[dict[str, int], dict[str, int]],
                    *, initial: bool, active_apps: set[int]) -> int:
        pid, reason = self._match(a, *idx)
        now = now_iso()
        prev = self.svc.db.one("SELECT id, status, project_id FROM coolify_apps WHERE server_id=? AND uuid=?",
                               (server_id, a["uuid"]))
        status = a.get("status")
        with self.svc.db.tx() as c:
            c.execute(
                "INSERT INTO coolify_apps(server_id, uuid, name, fqdn, git_repository, git_branch, status, project_id,"
                " match_reason, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(server_id, uuid) DO UPDATE SET name=excluded.name, fqdn=excluded.fqdn,"
                " git_repository=excluded.git_repository, git_branch=excluded.git_branch, status=excluded.status,"
                # Elle bağlanan / yok sayılan uygulamanın projesi eşitlemede ezilmez.
                " project_id=CASE WHEN coolify_apps.link_mode='auto' THEN excluded.project_id"
                " ELSE coolify_apps.project_id END,"
                " match_reason=CASE WHEN coolify_apps.link_mode='auto' THEN excluded.match_reason"
                " ELSE coolify_apps.match_reason END,"
                " last_seen_at=excluded.last_seen_at, gone_at=NULL",
                (server_id, a["uuid"], str(a.get("name") or a["uuid"]), a.get("fqdn"), a.get("git_repository"),
                 a.get("git_branch"), status, pid, reason, now, now),
            )
        row = self.svc.db.one("SELECT id, project_id FROM coolify_apps WHERE server_id=? AND uuid=?",
                              (server_id, a["uuid"]))
        app_id, pid = int(row["id"]), row["project_id"]
        if prev and not initial and app_id not in active_apps:
            name = self._display_name(app_id)
            was, now_bad = is_bad_status(prev["status"]), is_bad_status(status)
            if now_bad and not was:
                self.svc.notifications.create(
                    "coolify.app_down", f"{name}: uygulama çalışmıyor ({status})", severity="warning",
                    project_id=pid, entity_type="coolify_app", entity_id=app_id,
                    body_tr="Coolify uygulamayı durmuş ya da sağlıksız gösteriyor. Coolify'da kayıtlara bakın.",
                    dedupe_key=f"coolify.app_down:{app_id}", dedupe_hours=2)
            elif was and not now_bad:
                self.svc.notifications.create(
                    "coolify.app_up", f"{name}: uygulama yeniden çalışıyor ({status})", severity="success",
                    project_id=pid, entity_type="coolify_app", entity_id=app_id)
        return app_id

    def _display_name(self, app_id: int) -> str:
        r = self.svc.db.one("SELECT a.name, p.name AS project FROM coolify_apps a LEFT JOIN projects p"
                            " ON p.id=a.project_id WHERE a.id=?", (app_id,))
        if not r:
            return f"#{app_id}"
        short = re.sub(r"[:-][a-z0-9]{20,}$", "", r["name"])
        return f"{r['project']} ({short})" if r["project"] and short.lower() != r["project"].lower() else (
            r["project"] or short)

    def _upsert_deployment(self, app_id: int, base_url: str, d: dict[str, Any], *, initial: bool) -> str | None:
        uuid = d.get("deployment_uuid")
        if not uuid:
            return None
        status = str(d.get("status") or "")
        now = now_iso()
        row = self.svc.db.one("SELECT id, status, notified_status FROM coolify_deployments WHERE deployment_uuid=?",
                              (uuid,))
        tail = log_tail(d.get("logs")) if status == "failed" else None
        url = d.get("deployment_url")
        if url and str(url).startswith("/"):
            url = base_url + str(url)
        commit = d.get("commit")
        with self.svc.db.tx() as c:
            if row is None:
                c.execute(
                    "INSERT INTO coolify_deployments(app_id, deployment_uuid, status, commit_sha, commit_message,"
                    " created_at, finished_at, log_tail, url, first_seen_at, updated_at, notified_status)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (app_id, uuid, status, commit, (d.get("commit_message") or "")[:500] or None, d.get("created_at"),
                     d.get("finished_at"), tail, url, now, now, status if initial else None))
            else:
                # created_at: "Yeniden dağıt"ın açtığı kayıtta boştur, ilk eşitlemede Coolify'ınkiyle dolar.
                c.execute("UPDATE coolify_deployments SET status=?, commit_sha=coalesce(?, commit_sha),"
                          " commit_message=coalesce(?, commit_message), created_at=coalesce(created_at, ?),"
                          " finished_at=coalesce(?, finished_at),"
                          " log_tail=coalesce(?, log_tail), url=coalesce(?, url), updated_at=? WHERE id=?",
                          (status, commit, (d.get("commit_message") or "")[:500] or None, d.get("created_at"),
                           d.get("finished_at"), tail, url, now, row["id"]))
        notified = status if initial else (row["notified_status"] if row else None)
        if not initial and status in ("finished", "failed") and notified != status:
            self._notify_deployment(app_id, uuid, d, status, tail)
            with self.svc.db.tx() as c:
                c.execute("UPDATE coolify_deployments SET notified_status=? WHERE deployment_uuid=?", (status, uuid))
        return status

    def _notify_deployment(self, app_id: int, uuid: str, d: dict[str, Any], status: str, tail: str | None) -> None:
        ended = d.get("finished_at") or d.get("updated_at")
        try:
            when = parse_iso(str(ended).replace(" ", "T")) if ended else None
            if when is not None and when.tzinfo is None:
                when = when.replace(tzinfo=UTC)
            if when is not None and utcnow() - when > STALE_NOTIFY:
                return  # eski kayıt (ör. uygulama sonradan eklendi): bildirim değil, yalnız geçmiş
        except ValueError:
            pass
        app = self.svc.db.one("SELECT project_id FROM coolify_apps WHERE id=?", (app_id,))
        name = self._display_name(app_id)
        sha = str(d.get("commit") or "")[:7]
        msg = commit_subject(d.get("commit_message"))
        what = f"{sha} {msg}".strip() or "commit bilinmiyor"
        if status == "failed":
            body = f"Commit: {what}"
            body += (f"\n\nSon günlük satırları:\n{tail}" if tail
                     else "\n\nAyrıntı için Coolify'da deploy kaydına bakın.")
            self.svc.notifications.create("coolify.deploy_failed", f"{name}: deploy BAŞARISIZ", severity="error",
                                          body_tr=body, project_id=app["project_id"] if app else None,
                                          entity_type="coolify_deployment", entity_id=uuid,
                                          dedupe_key=f"coolify.deploy:{uuid}")
        else:
            self.svc.notifications.create("coolify.deploy_ok", f"{name}: deploy tamamlandı, canlıda",
                                          severity="success", body_tr=f"Commit: {what}",
                                          project_id=app["project_id"] if app else None,
                                          entity_type="coolify_deployment", entity_id=uuid,
                                          dedupe_key=f"coolify.deploy:{uuid}")
            if app and app["project_id"]:
                try:
                    self.after_deploy(int(app["project_id"]), str(d.get("commit") or "") or uuid)
                except Exception:   # zincir yalnız tazeleme içindir; deploy takibi durmaz
                    log.exception("Deploy sonrası tazeleme kuyruğa alınamadı (proje %s)", app["project_id"])

    def after_deploy(self, project_id: int, ref: str) -> dict[str, Any]:
        """Deploy canlıya çıktı (Faz 64): siteye bağlı veriler beklemeden tazelenir.

        - Push sonrası sessiz pencere (`repo_mirrors.quiet_until`) biter; git izlemenin "deploy sonrası kontrol"
          işi (`crawl.pages`, run_after = sessiz pencere sonu) öne alınır. Böyle bir iş yoksa ana sayfa kontrolü
          kuyruğa girer.
        - Ardından sitemap okuma (`crawl.sitemaps`, yalnız bu proje), görsel indirme (yalnız vadesi gelenler) ve
          Blog Merkezi kaynak okuması + canlı kontrolü.
        Tam tarama başlatılmaz; tüm istekler tarama bütçesinden geçer (sunucu başına 2 eşzamanlı, 1 sn aralık)."""
        svc = self.svc
        p = svc.db.one("SELECT id, name, status, primary_domain FROM projects WHERE id=?", (project_id,))
        if not p or p["status"] != "active":
            return {"skipped": "proje etkin değil"}
        now = now_iso()
        with svc.db.tx() as c:
            c.execute("UPDATE repo_mirrors SET quiet_until=? WHERE project_id=? AND quiet_until > ?",
                      (now, project_id, now))
            moved = c.execute("UPDATE jobs SET run_after=? WHERE kind='crawl.pages' AND project_id=?"
                              " AND status='queued' AND dedupe_key LIKE 'recheck:%' AND run_after > ?",
                              (now, project_id, now)).rowcount
        out: dict[str, Any] = {"recheck_moved": moved}
        pending = svc.db.scalar("SELECT 1 FROM jobs WHERE kind='crawl.pages' AND project_id=? AND dedupe_key LIKE"
                                " 'recheck:%' AND status IN ('queued','running','retrying') LIMIT 1", (project_id,))
        if not pending and p["primary_domain"] and svc.registry.has("crawl.pages"):
            svc.queue.enqueue("crawl.pages", project_id=project_id,
                              payload={"project_id": project_id, "urls": [f"https://{p['primary_domain']}/"],
                                       "reason_tr": f"Deploy sonrası kontrol ({ref[:7]})"},
                              dedupe_key=f"recheck:{project_id}:{ref}",
                              title_tr=f"{p['name']}: deploy sonrası ana sayfa kontrolü")
            out["recheck_home"] = True
        if svc.registry.has("crawl.sitemaps"):
            svc.queue.enqueue("crawl.sitemaps", project_id=project_id,
                              payload={"project_id": project_id, "reason_tr": "Deploy sonrası sitemap okuma"},
                              dedupe_key=f"crawl.sitemaps:{project_id}",
                              title_tr=f"{p['name']}: deploy sonrası sitemap okuma")
        if svc.registry.has("images.fetch") and svc.images.has_due(project_id):
            # Sayfa kontrolü yeni görselleri envantere ekledikten sonra (birkaç dakika).
            svc.queue.enqueue("images.fetch", payload={"project_id": project_id}, project_id=project_id,
                              dedupe_key=f"images.fetch:{project_id}", run_after=in_seconds(300),
                              title_tr=f"{p['name']}: görsel indirme (deploy sonrası)")
        try:
            out["blog_live"] = svc.blog.refresh(project_id, actor="otomasyon")["queued"]
        except Exception as exc:   # kaynak klasörü yok / okunamadı: blog adımı atlanır, zincir sürer
            out["blog_error"] = str(exc)
        return out

    def _server_error(self, s: dict[str, Any], err: str) -> None:
        with self.svc.db.tx() as c:
            c.execute("UPDATE coolify_servers SET last_error=?, updated_at=? WHERE id=?", (err, now_iso(), s["id"]))
        if s["last_error"] != err:
            self.svc.notifications.create("coolify.server_error", f"Coolify ({s['name']}): {err}", severity="warning",
                                          body_tr="Deploy durumu bu sunucu için izlenemiyor. Commit & Push & Deploy "
                                                  "ekranındaki Coolify sunucuları bölümünden"
                                                  " adresi/token'ı kontrol edin.",
                                          entity_type="coolify_server", entity_id=s["id"],
                                          dedupe_key=f"coolify.server:{s['id']}", dedupe_hours=6)

    def sync(self, *, fast: bool = False) -> dict[str, Any]:
        """fast=False: tam eşitleme. fast=True: yalnız sıcak uygulamaların deploy'ları + çalışan deploy listesi."""
        with self._lock:
            return self._sync(fast=fast)

    def _sync(self, *, fast: bool) -> dict[str, Any]:
        summary: dict[str, Any] = {}
        idx = self._project_index()
        mono = time.monotonic()
        # `.example` ayrılmış bir uzantıdır, hiçbir zaman çözülmez: örnek veri (scripts/demo_data.py) sorgulanmaz.
        for s in self.svc.db.query("SELECT * FROM coolify_servers WHERE enabled=1 AND base_url NOT LIKE '%.example'"
                                   " ORDER BY id"):
            try:
                token = self.svc.credentials.get_secret(s["credential_label"])
            except Exception as exc:  # şifre çözülemedi / silinmiş
                self._server_error(s, f"Token okunamadı: {exc}")
                summary[s["name"]] = "token yok"
                continue
            initial = not s["synced_once"]
            try:
                with self._client(s["base_url"], token) as client:
                    running = client.running_deployments()
                    active_ids = {a["id"] for a in self.svc.db.query(
                        "SELECT a.id FROM coolify_apps a JOIN coolify_deployments d ON d.app_id=a.id"
                        " WHERE a.server_id=? AND d.status IN ('queued','in_progress')", (s["id"],))}
                    if fast:
                        apps = self.svc.db.query("SELECT id, uuid FROM coolify_apps WHERE server_id=? AND gone_at"
                                                 " IS NULL", (s["id"],))
                        targets = [a for a in apps if self._hot.get(a["id"], 0) > mono or a["id"] in active_ids]
                    else:
                        remote = client.applications()
                        seen: list[int] = []
                        for a in remote:
                            if a.get("uuid"):
                                seen.append(self._upsert_app(s["id"], a, idx, initial=initial,
                                                             active_apps=active_ids))
                        # Sunucuda hiç uygulama kalmadıysa hepsi kalkmıştır ("NOT IN (NULL)" hiçbir satırı seçmez).
                        keep = f" AND id NOT IN ({','.join('?' * len(seen))})" if seen else ""
                        with self.svc.db.tx() as c:
                            c.execute(f"UPDATE coolify_apps SET gone_at=? WHERE server_id=? AND gone_at IS NULL{keep}",  # noqa: S608
                                      (now_iso(), s["id"], *seen))
                        targets = self.svc.db.query("SELECT id, uuid FROM coolify_apps WHERE server_id=? AND"
                                                    " gone_at IS NULL", (s["id"],))
                    # Çalışan deploy kaydı uygulamayı yalnız adıyla verir (application_id iç kimliktir).
                    running_names = {str(r.get("application_name") or "") for r in running}
                    for a in self.svc.db.query("SELECT id, name FROM coolify_apps WHERE server_id=? AND gone_at"
                                               " IS NULL", (s["id"],)):
                        if a["name"] in running_names:
                            self._hot[a["id"]] = max(self._hot.get(a["id"], 0), mono + 120)
                            if fast and all(t["id"] != a["id"] for t in targets):
                                targets.append(a)
                    active = 0
                    for a in targets:
                        for d in client.app_deployments(a["uuid"], take=3 if not fast else 2):
                            st = self._upsert_deployment(a["id"], s["base_url"], d, initial=initial)
                            if st in ACTIVE:
                                active += 1
                                self._hot[a["id"]] = max(self._hot.get(a["id"], 0), mono + 120)
                with self.svc.db.tx() as c:
                    c.execute("UPDATE coolify_servers SET last_ok_at=?, last_error=NULL, synced_once=1, updated_at=?"
                              " WHERE id=?", (now_iso(), now_iso(), s["id"]))
                if s["last_error"]:
                    self.svc.notifications.create("coolify.server_ok", f"Coolify ({s['name']}): bağlantı düzeldi",
                                                  severity="success", entity_type="coolify_server",
                                                  entity_id=s["id"])
                summary[s["name"]] = {"targets": len(targets), "active": active}
            except CoolifyError as exc:
                self._server_error(s, str(exc))
                summary[s["name"]] = str(exc)
        if not fast:
            self._last_full = mono
            moved = self._follow_servers()
            if moved:
                summary["tasinan"] = moved
        self.svc.bus.publish("coolify.updated", {"fast": fast})
        return summary

    def _follow_servers(self) -> list[dict[str, Any]]:
        """Projenin "Sunucu" alanı (`server_ref`, tarama bütçesinin anahtarı) Coolify'daki yerine çekilir.

        Siteler Cloudflare arkasında olduğundan kaynak sunucu DNS'ten anlaşılamaz; Coolify'da projeye bağlı,
        çalışan uygulamalar tek bir sunucudaysa o sunucunun adresi esas alınır. Taşıma sürerken (eski ve yeni
        sunucuda birlikte çalışıyorsa) karar verilmez; eski uygulama durdurulunca/silinince yeni sunucuya geçer.
        Elle yazılmış, hiçbir Coolify sunucusuna karşılık gelmeyen değer korunur."""
        servers = self.svc.db.query("SELECT id, name, base_url, enabled FROM coolify_servers")
        host_of = {s["id"]: (urlsplit(s["base_url"]).hostname or "").lower() for s in servers}
        name_by_host = {host_of[s["id"]]: s["name"] for s in servers}
        apps = self.svc.db.query(
            "SELECT a.project_id, a.server_id, a.status, p.name AS project, p.server_ref FROM coolify_apps a"
            " JOIN coolify_servers s ON s.id=a.server_id JOIN projects p ON p.id=a.project_id"
            " WHERE a.gone_at IS NULL AND s.enabled=1 AND s.synced_once=1 AND a.link_mode != 'ignored'"
            " AND p.status != 'archived'")
        by_project: dict[int, list[dict[str, Any]]] = {}
        for a in apps:
            by_project.setdefault(a["project_id"], []).append(a)
        moved: list[dict[str, Any]] = []
        for pid, rows in by_project.items():
            running = {r["server_id"] for r in rows if not is_bad_status(r["status"])}
            candidates = running or {r["server_id"] for r in rows}
            if len(candidates) != 1:
                continue
            target = host_of.get(next(iter(candidates)), "")
            current = (rows[0]["server_ref"] or "").strip().lower()
            if not target or current == target or (current and current not in name_by_host):
                continue
            with self.svc.db.tx() as c:
                c.execute("UPDATE projects SET server_ref=?, updated_at=? WHERE id=?", (target, now_iso(), pid))
            project = rows[0]["project"]
            old_name = name_by_host.get(current)
            new_name = name_by_host.get(target, target)
            self.svc.audit.record(
                "coolify.project_server", f"{project}: sunucu {old_name or 'boş'} → {new_name} ({target})",
                actor_type="system", actor="coolify-izleme", entity_type="project", entity_id=pid,
                project_id=pid, risk="A", details={"once": current or None, "sonra": target})
            if current:
                self.svc.notifications.create(
                    "coolify.project_moved", f"{project}: {old_name} sunucusundan {new_name} sunucusuna taşındı",
                    severity="info", project_id=pid, entity_type="project", entity_id=pid,
                    body_tr=f"Coolify'da projenin çalışan uygulaması artık yalnız {new_name} ({target}) sunucusunda."
                            " DevKubbe projenin sunucusunu güncelledi: tarama bütçesi ve sunucu bazlı yük izleme yeni"
                            " sunucuya göre yapılır, deploy takibi yeni uygulamadan sürer.",
                    dedupe_key=f"coolify.project_moved:{pid}:{target}")
            moved.append({"project_id": pid, "once": current or None, "sonra": target})
        if moved:
            self.svc.bus.publish("project.updated", {"ids": [m["project_id"] for m in moved]})
        return moved

    # --- izleyici ------------------------------------------------------------------------------
    def kick(self, project_id: int | None = None) -> None:
        """Push sonrası: projenin uygulamaları HOT_SECONDS boyunca sık izlenir; ilk tur hemen."""
        if project_id is not None:
            until = time.monotonic() + HOT_SECONDS
            for r in self.svc.db.query("SELECT id FROM coolify_apps WHERE project_id=? AND gone_at IS NULL",
                                       (project_id,)):
                self._hot[r["id"]] = until
        else:
            self._last_full = 0.0
        self._wake.set()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="pcc-coolify", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)

    def _loop(self) -> None:
        self._stop.wait(5)
        last_fast = 0.0
        while not self._stop.is_set():
            try:
                has_servers = bool(self.svc.db.scalar("SELECT count(*) FROM coolify_servers WHERE enabled=1"))
                mono = time.monotonic()
                # Faz 44: ekip sunucusuna bağlıyken Coolify'ı sunucu izler (bkz. Scheduler.paused).
                if has_servers and self.svc.net.online and not self.svc.scheduler.paused():
                    if mono - self._last_full >= FULL_INTERVAL:
                        self.sync()
                        last_fast = mono
                    elif any(t > mono for t in self._hot.values()) and mono - last_fast >= FAST_INTERVAL:
                        self.sync(fast=True)
                        last_fast = mono
                self._hot = {k: v for k, v in self._hot.items() if v > time.monotonic()}
            except Exception:
                log.exception("Coolify izleme turu başarısız")
            self._wake.wait(FAST_INTERVAL)
            self._wake.clear()

    # --- elle bağlama ---------------------------------------------------------------------------
    def link_app(self, app_id: int, *, mode: str, project_id: int | None = None,
                 actor: str = "kullanici") -> dict[str, Any]:
        """manual: seçilen projeye sabitlenir; ignored: yok sayılır; auto: otomatik eşleşmeye döner.
        Yalnız PCC'deki kaydı değiştirir, Coolify'a hiçbir şey yazılmaz."""
        app = self.svc.db.one("SELECT id, name FROM coolify_apps WHERE id=?", (app_id,))
        if not app:
            raise CoolifyError("Coolify uygulaması bulunamadı")
        project = None
        reason: str | None = None
        if mode == "manual":
            project = self.svc.db.one("SELECT id, name FROM projects WHERE id=?", (project_id,))
            if not project:
                raise CoolifyError("Proje bulunamadı")
            reason = "elle bağlandı"
        elif mode in ("ignored", "auto"):
            project_id = None
            reason = "yok sayıldı" if mode == "ignored" else None
        else:
            raise CoolifyError(f"Geçersiz bağlama türü: {mode}")
        with self.svc.db.tx() as c:
            c.execute("UPDATE coolify_apps SET link_mode=?, project_id=?, match_reason=? WHERE id=?",
                      (mode, project_id, reason, app_id))
            if project_id is not None:
                c.execute("UPDATE projects SET release_hidden=0 WHERE id=?", (project_id,))
        what = {"manual": f"{project['name'] if project else ''} projesine bağlandı", "ignored": "yok sayıldı",
                "auto": "otomatik eşleşmeye döndü"}[mode]
        self.svc.audit.record("coolify.app_link", f"Coolify uygulaması {app['name']}: {what}", actor_type="user",
                              actor=actor, entity_type="coolify_app", entity_id=app_id, project_id=project_id,
                              risk="A", details={"mod": mode, "proje": project_id})
        if mode == "auto":
            self.kick()
        self.svc.bus.publish("coolify.updated", {"app_id": app_id})
        return {"ok": True, "app_id": app_id, "link_mode": mode, "project_id": project_id}

    # --- yeniden dağıtım (Faz 60) ---------------------------------------------------------------
    def redeploy(self, app_id: int, *, force: bool = False, actor: str = "kullanici") -> dict[str, Any]:
        """Kullanıcı onayıyla Coolify'da uygulamanın dalındaki son commit'i yeniden dağıtır (push gerekmez).
        Coolify'a yazılan tek şey budur; sonuç mevcut deploy izlemesiyle (bildirim dahil) takip edilir."""
        app = self.svc.db.one(
            "SELECT a.id, a.uuid, a.name, a.project_id, a.gone_at, s.name AS server_name, s.base_url, s.enabled,"
            " s.credential_label FROM coolify_apps a JOIN coolify_servers s ON s.id=a.server_id WHERE a.id=?",
            (app_id,))
        if not app or app["gone_at"]:
            raise CoolifyError("Coolify uygulaması bulunamadı")
        if not app["enabled"]:
            raise CoolifyError(f"Coolify sunucusu ({app['server_name']}) devre dışı")
        if self.svc.db.scalar("SELECT count(*) FROM coolify_deployments WHERE app_id=? AND status IN"
                              " ('queued','in_progress')", (app_id,)):
            raise CoolifyError("Bu uygulamada süren bir deploy var; bitmesini bekleyin")
        try:
            token = self.svc.credentials.get_secret(app["credential_label"])
        except Exception as exc:
            raise CoolifyError(f"Token okunamadı: {exc}") from exc
        with self._client(app["base_url"], token) as c:
            dep_uuid = c.deploy(app["uuid"], force=force)
        name = self._display_name(app_id)
        if dep_uuid:
            now = now_iso()
            with self.svc.db.tx() as c:
                c.execute("INSERT OR IGNORE INTO coolify_deployments(app_id, deployment_uuid, status, first_seen_at,"
                          " updated_at) VALUES (?, ?, 'queued', ?, ?)", (app_id, dep_uuid, now, now))
        self.svc.audit.record("coolify.redeploy", f"{name}: Coolify'da yeniden dağıtım başlatıldı"
                              + (" (önbelleksiz)" if force else ""), actor_type="user", actor=actor,
                              entity_type="coolify_app", entity_id=app_id, project_id=app["project_id"], risk="B",
                              details={"sunucu": app["server_name"], "deploy": dep_uuid, "onbelleksiz": force})
        self._hot[app_id] = time.monotonic() + HOT_SECONDS
        self._wake.set()
        self.svc.bus.publish("coolify.updated", {"app_id": app_id})
        return {"ok": True, "app_id": app_id, "deployment_uuid": dep_uuid}

    def create_project_from_app(self, app_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        """Eşleşmeyen uygulamadan proje açar (ad uygulamadan, birincil alan adı fqdn'den) ve elle bağlar."""
        app = self.svc.db.one("SELECT id, name, fqdn FROM coolify_apps WHERE id=?", (app_id,))
        if not app:
            raise CoolifyError("Coolify uygulaması bulunamadı")
        short = re.sub(r"[:-][a-z0-9]{20,}$", "", app["name"]).split(":")[0].rsplit("/", 1)[-1].strip("-_ ")
        hosts = fqdn_hosts(app["fqdn"])
        project = self.svc.projects.create({"name": short or app["name"],
                                            "primary_domain": _bare(hosts[0]) if hosts else None}, actor=actor)
        self.link_app(app_id, mode="manual", project_id=project["id"], actor=actor)
        return project

    # --- okuma ---------------------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        apps = self.svc.db.query(
            "SELECT a.id, a.server_id, s.name AS server_name, s.base_url, a.uuid, a.name, a.fqdn, a.git_repository,"
            " a.git_branch, a.status, a.project_id, p.name AS project_name, a.match_reason, a.last_seen_at,"
            " a.link_mode, coalesce(p.release_hidden, 0) AS project_hidden"
            " FROM coolify_apps a JOIN coolify_servers s ON s.id=a.server_id LEFT JOIN projects p ON p.id=a.project_id"
            " WHERE a.gone_at IS NULL AND s.enabled=1 ORDER BY coalesce(p.name, a.name) COLLATE TR, a.name COLLATE TR")
        deps = self.svc.db.query(
            "SELECT * FROM (SELECT d.app_id, d.deployment_uuid, d.status, d.commit_sha, d.commit_message, d.created_at,"
            " d.finished_at, d.log_tail, d.url, row_number() OVER (PARTITION BY d.app_id"
            " ORDER BY coalesce(d.created_at,"
            " d.first_seen_at) DESC, d.id DESC) AS rn FROM coolify_deployments d) WHERE rn <= 5")
        by_app: dict[int, list[dict[str, Any]]] = {}
        for d in deps:
            d.pop("rn")
            by_app.setdefault(d.pop("app_id"), []).append(d)
        for a in apps:
            a["short_name"] = re.sub(r"[:-][a-z0-9]{20,}$", "", a["name"])
            a["repo"] = normalize_repo(a["git_repository"])
            a["url"] = f"{a.pop('base_url')}/project"
            a["bad"] = is_bad_status(a["status"])
            a["deployments"] = by_app.get(a["id"], [])
            a["latest"] = a["deployments"][0] if a["deployments"] else None
            a["active"] = any(d["status"] in ACTIVE for d in a["deployments"])
        return {"servers": self.servers(), "apps": apps}

    def app_with_latest_deployment(self, app_id: int) -> dict[str, Any] | None:
        """Faz 50: "Sorunu çöz" için tek uygulama + son deploy'u. `overview()`'daki sorgunun `WHERE a.id=?`'li
        tekil hâli — tüm uygulamaları çekmeye gerek yok."""
        app = self.svc.db.one(
            "SELECT a.id, a.name, a.project_id, p.name AS project_name, coalesce(p.release_hidden, 0) AS"
            " project_hidden FROM coolify_apps a LEFT JOIN projects p ON p.id=a.project_id WHERE a.id=?",
            (app_id,))
        if app is None:
            return None
        app["short_name"] = re.sub(r"[:-][a-z0-9]{20,}$", "", app["name"])
        app["latest"] = self.svc.db.one(
            "SELECT deployment_uuid, status, commit_sha, commit_message, created_at, finished_at, log_tail"
            " FROM coolify_deployments WHERE app_id=? ORDER BY coalesce(created_at, first_seen_at) DESC,"
            " id DESC LIMIT 1", (app_id,))
        return app

    def live_deploy_log(self, app_id: int, deployment_uuid: str) -> str | None:
        """Faz 50c: "Sorunu çöz" tıklanınca Coolify'dan canlı, daha uzun bir günlük çeker (katlanmış adımlar
        dahil — gerçek npm/derleme hatası genelde oradadır). Saklanan `log_tail` (12 satır, katlanmamış
        adımlar) yalnızca bildirim/kart için; Claude'a gönderilen prompt bunun yerine bu daha ayrıntılı
        kaydı kullanır. Başarısız olursa (sunucuya erişilemiyor, deploy artık listede yok…) None döner,
        çağıran taraf saklanan kısa özete düşer — canlı deneme bunu zorunlu kılmaz, en iyi çaba."""
        row = self.svc.db.one(
            "SELECT a.uuid AS app_uuid, s.base_url, s.credential_label FROM coolify_apps a"
            " JOIN coolify_servers s ON s.id = a.server_id WHERE a.id=?", (app_id,))
        if row is None:
            return None
        try:
            token = self.svc.credentials.get_secret(row["credential_label"])
            with self._client(row["base_url"], token) as c:
                deployments = c.app_deployments(row["app_uuid"], take=10)
        except Exception:
            log.warning("Canlı deploy günlüğü alınamadı (app_id=%s)", app_id, exc_info=True)
            return None
        match = next((d for d in deployments if d.get("deployment_uuid") == deployment_uuid), None)
        if match is None:
            return None
        return log_tail(match.get("logs"), lines=150, include_hidden=True)
