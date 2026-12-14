# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yerel ajan istemcisi (masaüstü çekirdeğinde çalışır).

Merkezi PCC sunucusu bazı işleri yapamaz, çünkü kaynak yalnızca bu bilgisayardadır: proje çalışma kopyaları,
Claude CLI, UI testi tarayıcısı, Search Console'a giriş yapılmış Chrome profili, eski widget'ın gsc.db'si.
- Sunucu adresi ayarlarda, ajan belirteci kimlik bilgisi deposunda (DPAPI) durur; belirteç günlüklerde görünmez.
- Ajan sunucuya yalnızca giden istek yapar (bu bilgisayarda dışarıdan erişilen bir port açılmaz).
- Faz 44: ajan `/api/agent/next` uzun yoklamasıyla çağrı alır (bkz. agents/hub.py), çağrıyı küçük bir iş
  havuzunda yürütür (uzun bir Claude çalışması depo durumu sorgusunu bekletmez), uzun çağrıda 30 sn'de bir nabız
  gönderir. Bildirdiği yetenekler (bkz. agents/caps.py) her yoklamada güncellenir; yetkiyi sunucu verir.
- Bağlıyken bu bilgisayarın zamanlanmış işleri durur (tarama/senkron sunucuda; bkz. Scheduler.paused).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc import __version__
from pcc.credentials import CredentialError
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.agent")
TOKEN_LABEL = "pcc-ajan-belirteci"  # noqa: S105 — kimlik bilgisi etiketi, gizli değer değil
HEARTBEAT_EVERY = 30.0
POLL_WAIT = 25.0
ERROR_WAIT = 30.0
OUTDATED_WAIT = 300.0  # eski sürüm: sunucu güncellenene/uygulama güncellenene dek seyrek dene
BEAT_EVERY = 30.0
POOL_SIZE = 4
CAPS_TTL = 20.0


def _detail(resp: Any) -> str | None:
    try:
        detail = resp.json().get("detail")
    except Exception:
        return None
    return str(detail)[:300] if isinstance(detail, str) else None


class AgentClientError(ValueError):
    pass


def validate_server_url(url: str) -> str:
    url = url.strip().rstrip("/")
    parts = urlsplit(url)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if parts.scheme not in ("https", "http") or not parts.hostname or (parts.scheme == "http" and not local):
        raise AgentClientError("Sunucu adresi https:// ile başlamalı (yerel deneme için http://localhost olabilir)")
    if parts.path not in ("", "/") or parts.query:
        raise AgentClientError("Sunucu adresi yalnızca alan adı olmalı (ör. https://pcc.ornek.com)")
    return f"{parts.scheme}://{parts.netloc}"


class _Reporter:
    """Çağrı sürerken olayları ve nabzı sunucuya iletir; sunucu iptal isterse `cancelled()` True olur."""

    def __init__(self, client: Any, call_id: int, title: str) -> None:
        self.client = client
        self.call_id = call_id
        self.title = title
        self._cancel = False
        self._lock = threading.Lock()
        self.last_post = time.monotonic()

    def event(self, evt: dict[str, Any]) -> None:
        self._post([evt])

    def beat(self) -> None:
        if time.monotonic() - self.last_post >= BEAT_EVERY:
            self._post([])

    def _post(self, events: list[dict[str, Any]]) -> None:
        with self._lock:
            try:
                r = self.client.post(f"/api/agent/calls/{self.call_id}/events", json={"events": events})
                if (r.status_code == 200 and r.json().get("cancel")) or r.status_code in (403, 404):
                    self._cancel = True
            except Exception:
                log.debug("Ajan olayı gönderilemedi", exc_info=True)
            self.last_post = time.monotonic()

    def cancelled(self) -> bool:
        return self._cancel


class AgentClient:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._pool: ThreadPoolExecutor | None = None
        self._active: dict[int, _Reporter] = {}
        self._active_lock = threading.Lock()
        self._caps: tuple[float, list[str]] = (0.0, [])
        self.state: dict[str, Any] = {"running": False, "last_heartbeat": None, "last_error": None, "jobs_done": 0,
                                      "last_job": None, "calls_done": 0, "calls_failed": 0, "last_call": None,
                                      "active_calls": [], "server_version": None}

    # --- yapılandırma ---
    def capabilities(self, *, fresh: bool = False) -> list[str]:
        at, caps = self._caps
        if fresh or time.monotonic() - at > CAPS_TTL:
            caps = self.svc.agent_executor.capabilities()
            self._caps = (time.monotonic(), caps)
        return list(caps)

    def server_url(self) -> str:
        return str(self.svc.settings.get("agent.server_url") or "")

    def _token(self) -> str | None:
        try:
            return self.svc.credentials.get_secret(TOKEN_LABEL)
        except CredentialError:
            return None

    def configured(self) -> bool:
        return bool(self.server_url() and self._token())

    def status(self) -> dict[str, Any]:
        repos = {s: str(p) for s, p in self.svc.localrepo.agent_repos().items()}
        return {"configured": self.configured(), "server_url": self.server_url() or None,
                "capabilities": self.capabilities(fresh=True), "repos": repos,
                "repo_paths": dict(self.svc.settings.get("agent.repo_paths") or {}),
                "scheduler_paused": self.svc.scheduler.paused(), **self.state}

    def configure(self, server_url: str, token: str) -> dict[str, Any]:
        url = validate_server_url(server_url)
        if not token.startswith("agt_"):
            raise AgentClientError("Ajan belirteci geçersiz (sunucudan alınan 'agt_' ile başlayan belirteç)")
        self.svc.credentials.put(TOKEN_LABEL, "token", token, {"sunucu": url})
        self.svc.settings.update({"agent.server_url": url})
        self.svc.audit.record("agent_client.configure", f"Bu bilgisayar yerel ajan olarak bağlandı: {url}",
                              actor_type="user", actor="kullanici", entity_type="agent_client", entity_id=url)
        self.stop()
        self.start_if_configured()
        return self.status()

    def disable(self) -> dict[str, Any]:
        self.stop()
        self.svc.credentials.delete(TOKEN_LABEL)
        self.svc.settings.update({"agent.server_url": ""})
        self.svc.audit.record("agent_client.disable", "Yerel ajan kapatıldı", actor_type="user", actor="kullanici",
                              entity_type="agent_client")
        return self.status()

    def map_repo(self, slug: str, path: str | None) -> dict[str, Any]:
        """Bu bilgisayardaki klasörü sunucudaki projeye bağlar (yalnız bu bilgisayarın ayarında)."""
        out = self.svc.localrepo.map_agent_repo(slug, path)
        self._caps = (0.0, [])
        return out

    # --- döngü ---
    def start_if_configured(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if not self.configured():
            return
        self._stop.clear()
        self._pool = ThreadPoolExecutor(max_workers=POOL_SIZE, thread_name_prefix="pcc-ajan-is")
        self._thread = threading.Thread(target=self._loop, name="pcc-ajan", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=POLL_WAIT + 10)
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        self.svc.agent_executor.close_all()
        self.state["running"] = False

    def _client(self):
        import httpx2

        token = self._token() or ""
        return httpx2.Client(base_url=self.server_url(), timeout=httpx2.Timeout(POLL_WAIT + 35.0, connect=10.0),
                             headers={"Authorization": f"Bearer {token}", "User-Agent": f"PCC-Ajan/{__version__}"})

    def _free(self) -> bool:
        with self._active_lock:
            return len(self._active) < POOL_SIZE

    def _loop(self) -> None:
        self.state["running"] = True
        next_heartbeat = 0.0
        try:
            with self._client() as client:
                while not self._stop.is_set():
                    try:
                        caps = self.capabilities()
                        if time.monotonic() >= next_heartbeat:
                            r = client.post("/api/agent/heartbeat", json={"capabilities": caps,
                                                                          "version": __version__})
                            r.raise_for_status()
                            self.state["last_heartbeat"] = now_iso()
                            self.state["server_version"] = r.json().get("server_version")
                            self.state["last_error"] = None
                            self.state["outdated"] = False
                            next_heartbeat = time.monotonic() + HEARTBEAT_EVERY
                            if "legacy-gsc" in caps:
                                self._claim_legacy(client)
                        for rep in self._snapshot():
                            rep.beat()
                        if not self._free():
                            self._stop.wait(1.0)
                            continue
                        r = client.post("/api/agent/next", json={"capabilities": caps, "version": __version__,
                                                                 "wait": POLL_WAIT})
                        r.raise_for_status()
                        self.state["last_error"] = None
                        if r.status_code == 204 or not r.content:
                            continue
                        self._submit(r.json())
                    except Exception as exc:
                        resp = getattr(exc, "response", None)
                        status = getattr(resp, "status_code", None)
                        self.state["last_error"] = (f"Sunucu yanıtı {status}" if status
                                                    else f"Sunucuya ulaşılamadı ({type(exc).__name__})")
                        self.state["outdated"] = status == 426
                        if status == 426:  # sürüm el sıkışması (Faz 46): sunucunun Türkçe açıklaması gösterilir
                            self.state["last_error"] = _detail(resp) or self.state["last_error"]
                        log.warning("Ajan döngüsü: %s", self.state["last_error"])
                        if status == 401:  # belirteç kapatılmış: boşuna deneme
                            break
                        self._stop.wait(OUTDATED_WAIT if status == 426 else ERROR_WAIT)
        finally:
            self.state["running"] = False

    def _snapshot(self) -> list[_Reporter]:
        with self._active_lock:
            return list(self._active.values())

    def _submit(self, call: dict[str, Any]) -> None:
        assert self._pool is not None
        call_id = int(call["id"])
        client = self._client()
        rep = _Reporter(client, call_id, str(call.get("title_tr") or call.get("method")))
        with self._active_lock:
            self._active[call_id] = rep
            self.state["active_calls"] = [c.title for c in self._active.values()]
        self._pool.submit(self._run_call, client, rep, call)

    def _run_call(self, client: Any, rep: _Reporter, call: dict[str, Any]) -> None:
        call_id, method = int(call["id"]), str(call["method"])
        self.state["last_call"] = {"id": call_id, "method": method, "title": call.get("title_tr"),
                                   "started_at": now_iso()}
        try:
            with client:
                try:
                    result = self.svc.agent_executor.execute(method, dict(call.get("args") or {}), rep)
                except Exception as exc:
                    from pcc.agents.executor import AgentMethodError

                    msg = str(exc) if isinstance(exc, AgentMethodError) else f"{type(exc).__name__}: {exc}"
                    log.warning("Ajan çağrısı başarısız: %s #%s: %s", method, call_id, msg[:300])
                    self.state["calls_failed"] += 1
                    self.state["last_call"]["result"] = "error"
                    client.post(f"/api/agent/calls/{call_id}/fail", json={"error": msg[:2000]})
                    return
                if method.startswith("repo.") and method not in ("repo.pending", "repo.commit_detail"):
                    self._caps = (0.0, [])  # klasör bağı ya da depo değişti: yetenekler hemen yeniden bildirilsin
                r = client.post(f"/api/agent/calls/{call_id}/complete",
                                json={"result": result, "capabilities": self.capabilities()})
                if r.status_code >= 400:
                    log.warning("Ajan sonucu kabul edilmedi: %s #%s (%s)", method, call_id, r.status_code)
                self.state["calls_done"] += 1
                self.state["last_call"]["result"] = "ok"
        except Exception:
            log.warning("Ajan çağrısının sonucu sunucuya iletilemedi: %s #%s", method, call_id, exc_info=True)
        finally:
            with self._active_lock:
                self._active.pop(call_id, None)
                self.state["active_calls"] = [c.title for c in self._active.values()]

    # --- eski GSC verisi (Faz S iş akışı) ---
    def _claim_legacy(self, client: Any) -> None:
        r = client.post("/api/agent/claim", json={"capabilities": ["legacy-gsc"]})
        r.raise_for_status()
        if r.status_code == 204 or not r.content:
            return
        self._run(client, r.json())

    def _run(self, client: Any, job: dict[str, Any]) -> None:
        job_id = int(job["id"])
        self.state["last_job"] = {"id": job_id, "kind": job["kind"], "started_at": now_iso()}
        try:
            if job["agent_capability"] == "legacy-gsc":
                result = self._legacy_gsc(client, job_id)
            else:
                raise AgentClientError(f"Bu ajan '{job['agent_capability']}' yeteneğine sahip değil")
            self.state["jobs_done"] += 1
            self.state["last_job"]["result"] = "ok"
            log.info("Ajan işi tamamlandı: #%s %s", job_id, json.dumps(result, ensure_ascii=False)[:300])
        except Exception as exc:
            self.state["last_job"]["result"] = "error"
            log.exception("Ajan işi başarısız: #%s", job_id)
            try:
                client.post(f"/api/agent/jobs/{job_id}/fail", json={"error": f"{type(exc).__name__}: {exc}"[:1000]})
            except Exception:
                log.warning("Ajan hatası sunucuya bildirilemedi", exc_info=True)

    def _legacy_gsc(self, client: Any, job_id: int) -> dict[str, Any]:
        """Eski gsc.db'nin salt-okunur kopyası burada alınır, sunucuya gönderilir; doğrulama sunucuda yapılır."""
        tmp = self.svc.paths.cache / f"ajan-gsc-{job_id}.db"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        try:
            client.post(f"/api/agent/jobs/{job_id}/progress", json={"progress": 0.1, "text": "Yerel kopya alınıyor"})
            counts = self.svc.legacy.capture(self.svc.legacy.source_path(), tmp)
            client.post(f"/api/agent/jobs/{job_id}/progress", json={"progress": 0.4, "text": "Sunucuya gönderiliyor"})
            with tmp.open("rb") as fh:
                r = client.post(f"/api/agent/jobs/{job_id}/legacy-gsc", content=fh.read(),
                                headers={"Content-Type": "application/octet-stream",
                                         "X-PCC-Source-Counts": json.dumps(counts)})
            r.raise_for_status()
            return r.json()
        finally:
            tmp.unlink(missing_ok=True)
