# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İşçi: kuyruktan iş alır, thread havuzunda çalıştırır, nabız (heartbeat) gönderir.

Ağ gerektiren işler çevrimdışıyken alınmaz; kuyrukta bekler (başarısız sayılmaz).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from pcc.agents.hub import AgentCallCancelled, AgentUnavailable
from pcc.context import current_job, job_actor
from pcc.jobs.context import JobCancelled, JobContext

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.jobs.worker")


class Worker:
    def __init__(self, svc: Services, *, max_workers: int = 4) -> None:
        self.svc = svc
        self.max_workers = max_workers
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="pcc-is")
        self._running: dict[int, str | None] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.last_tick: float = 0.0

    @property
    def running_ids(self) -> list[int]:
        with self._lock:
            return list(self._running)

    def start(self) -> None:
        for target, name in ((self._dispatch_loop, "pcc-is-dagitici"), (self._heartbeat_loop, "pcc-is-nabiz")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self.svc.queue.wake_event.set()
        for t in self._threads:
            t.join(timeout)
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _dispatch_loop(self) -> None:
        queue = self.svc.queue
        while not self._stop.is_set():
            self.last_tick = time.time()
            try:
                self._fill_capacity()
            except Exception:
                log.exception("İş dağıtıcısında hata")
            queue.wake_event.wait(timeout=2.0)
            queue.wake_event.clear()

    def _fill_capacity(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                if len(self._running) >= self.max_workers:
                    return
                busy = {r for r in self._running.values() if r}
            exclude = set() if self.svc.net.online else self.svc.registry.network_kinds()
            job = self.svc.queue.claim(self.svc.cfg.boot_id, exclude_kinds=exclude, busy_resources=busy,
                                       gate=self._agent_gate if self.svc.cfg.server else None)
            if job is None:
                return
            with self._lock:
                self._running[job["id"]] = job["resource_key"]
            self.svc.bus.publish("job.updated", self.svc.queue.summary(job["id"]))
            self._pool.submit(self._run, job)

    def _run(self, job: dict[str, Any]) -> None:
        queue = self.svc.queue
        job_id = job["id"]
        try:
            if not self.svc.registry.has(job["kind"]):
                queue.fail(job_id, f"Bilinmeyen iş türü: {job['kind']}", retry=False)
                return
            spec = self.svc.registry.get(job["kind"])
            ctx = JobContext(self.svc, job)
            actor_token = job_actor.set(job.get("created_by"))
            job_token = current_job.set(ctx)
            try:
                ctx.check_cancel()
                result = spec.handler(ctx)
                queue.complete(job_id, result)
            except (JobCancelled, AgentCallCancelled):
                ctx.log("İş kullanıcı isteğiyle iptal edildi", "warning")
                queue.mark_cancelled(job_id)
            except AgentUnavailable as exc:
                # Faz 44: ajan tam bu sırada çevrimdışı oldu; çağrı ajana hiç ulaşmadı → iş beklemeye döner.
                ctx.log(f"Ajan bekleniyor: {exc}", "warning")
                queue.wait_for_agent(job_id, f"Ajan bekleniyor: {exc}")
            except Exception as exc:
                log.exception("İş başarısız: %s #%s", job["kind"], job_id)
                with suppress(Exception):  # log yazılamasa da iş durumu güncellenmeli
                    ctx.log(f"Hata: {exc}", "error")
                status = queue.fail(job_id, str(exc) or exc.__class__.__name__, retry=spec.idempotent)
                if status == "failed":
                    self.svc.notifications.create(
                        "job.failed", f"İş başarısız: {job['title_tr']}", severity="error",
                        body_tr=str(exc)[:500], project_id=job["project_id"], entity_type="job", entity_id=job_id,
                        dedupe_key=f"job-failed:{job['kind']}:{job['project_id']}",
                    )
            finally:
                current_job.reset(job_token)
                job_actor.reset(actor_token)
        finally:
            with self._lock:
                self._running.pop(job_id, None)
            queue.wake_event.set()

    def _agent_gate(self, cand: dict[str, Any]) -> str | None:
        """Sunucu kipi: işin gerektirdiği ajan çevrimiçi değilse bekleme gerekçesi (iş alınmaz)."""
        reg = self.svc.registry
        if not reg.has(cand["kind"]):
            return None
        spec = reg.get(cand["kind"])
        if spec.agent_needs is None:
            return None
        try:
            need = spec.agent_needs(self.svc, json.loads(cand["payload_json"] or "{}"), cand["project_id"])
        except Exception:
            log.exception("Ajan gereksinimi hesaplanamadı: %s #%s", cand["kind"], cand["id"])
            return None
        hub = self.svc.hub
        if need is None or hub.can_serve(need.needs, user_id=need.user_id, agent_id=need.agent_id):
            return None
        return f"Ajan bekleniyor: {hub.missing_tr(need.needs, user_id=need.user_id, agent_id=need.agent_id)}"

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(10.0):
            try:
                self.svc.queue.heartbeat(self.running_ids)
            except Exception:
                log.exception("Nabız yazılamadı")
