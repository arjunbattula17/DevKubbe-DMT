# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kalıcı iş kuyruğu (SQLite).

Durumlar: queued → running → completed | failed | retrying → … | cancelled | interrupted
- dedupe_key: aynı anahtarla bekleyen/çalışan bir iş varsa yenisi oluşturulmaz.
- resource_key: aynı kaynağı kullanan işler aynı anda çalışmaz (ör. aynı sunucu, aynı GSC mülkü).
- Sahiplik açılış (boot) kimliğiyle tutulur: süreç kendi işlerini asla "süresi doldu" saymaz;
  önceki açılıştan kalan 'running' işler kurtarma sırasında ele alınır (uyku/uyanmada çift çalışma olmaz).
"""

from __future__ import annotations

import json
import random
import threading
from collections.abc import Callable
from typing import Any

from pcc.context import actor_name
from pcc.db.database import Database
from pcc.events import EventBus
from pcc.jobs.registry import JobRegistry
from pcc.timeutil import in_seconds, now_iso

ACTIVE = ("queued", "running", "retrying")
_PUBLIC_FIELDS = (
    "id", "kind", "title_tr", "project_id", "status", "attempts", "max_attempts", "progress",
    "progress_text", "error", "created_at", "started_at", "finished_at", "run_after", "priority",
    "agent_capability", "agent_id", "created_by",
)
# Faz 44: işi yürüten ajan ve sahibi ("Deniz'in bilgisayarında çalışıyor")
_SELECT_PUBLIC = (", ".join(f"j.{f}" for f in _PUBLIC_FIELDS)
                  + ", a.name AS agent_name, coalesce(u.display_name, u.username) AS agent_user"
                  " FROM jobs j LEFT JOIN agents a ON a.id = j.agent_id LEFT JOIN users u ON u.id = a.user_id")


def backoff_seconds(attempts: int, base_s: float | None = None) -> float:
    base = min(3600.0, (base_s or 30.0) * (2 ** max(0, attempts - 1)))
    return base * random.uniform(0.8, 1.2)  # noqa: S311 — kriptografik değil, yalnızca yayma


class JobQueue:
    def __init__(self, db: Database, bus: EventBus, registry: JobRegistry, *, server_mode: bool = False) -> None:
        self.db = db
        self.server_mode = server_mode
        self.bus = bus
        self.registry = registry
        self.wake_event = threading.Event()

    # --- oluşturma -----------------------------------------------------------------------------
    def enqueue(
        self,
        kind: str,
        *,
        payload: dict[str, Any] | None = None,
        project_id: int | None = None,
        dedupe_key: str | None = None,
        priority: int = 100,
        run_after: str | None = None,
        title_tr: str | None = None,
        schedule_id: int | None = None,
        parent_id: int | None = None,
    ) -> tuple[int, bool]:
        spec = self.registry.get(kind)
        resource = spec.resource.format(project_id=project_id) if spec.resource else None
        capability = spec.agent_capability if self.server_mode else None
        with self.db.tx() as c:
            if dedupe_key:
                row = c.execute(
                    "SELECT id FROM jobs WHERE dedupe_key=? AND status IN ('queued','running','retrying')",
                    (dedupe_key,),
                ).fetchone()
                if row:
                    return int(row[0]), False
            now = now_iso()
            cur = c.execute(
                "INSERT INTO jobs(kind, title_tr, project_id, payload_json, dedupe_key, resource_key, priority,"
                " status, max_attempts, run_after, schedule_id, parent_id, created_at, agent_capability, created_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?)",
                (kind, title_tr or spec.title_tr, project_id, json.dumps(payload or {}, ensure_ascii=False),
                 dedupe_key, resource, priority, spec.max_attempts, run_after or now, schedule_id, parent_id, now,
                 capability, actor_name()),
            )
            job_id = int(cur.lastrowid)
        self.bus.publish("job.created", self.summary(job_id))
        self.wake_event.set()
        return job_id, True

    # --- işçi tarafı -----------------------------------------------------------------------------
    def claim(self, boot_id: str, *, exclude_kinds: set[str], busy_resources: set[str],
              gate: Callable[[dict[str, Any]], str | None] | None = None) -> dict[str, Any] | None:
        """`gate`: sunucu kipinde ajan gerektiren iş için uygun ajan yoksa bekleme gerekçesini döner (Faz 44);
        iş alınmaz, gerekçe ilerleme metnine yazılır ("ajan bekleniyor"), hata sayılmaz."""
        now = now_iso()
        waiting: list[int] = []
        claimed = None
        with self.db.tx() as c:
            candidates = c.execute(
                "SELECT id, kind, resource_key, project_id, payload_json, progress_text FROM jobs"
                " WHERE status IN ('queued','retrying') AND run_after <= ?"
                " AND agent_capability IS NULL ORDER BY priority, id LIMIT 50",
                (now,),
            ).fetchall()
            for cand in candidates:
                if cand["kind"] in exclude_kinds:
                    continue
                if cand["resource_key"] and cand["resource_key"] in busy_resources:
                    continue
                if gate is not None and (why := gate(dict(cand))) is not None:
                    if cand["progress_text"] != why:
                        c.execute("UPDATE jobs SET progress_text=? WHERE id=?", (why[:300], cand["id"]))
                        waiting.append(int(cand["id"]))
                    continue
                row = c.execute(
                    "UPDATE jobs SET status='running', owner_boot=?, attempts=attempts+1, started_at=?,"
                    " heartbeat_at=?, progress=NULL, progress_text=NULL, error=NULL, agent_id=NULL"
                    " WHERE id=? AND status IN ('queued','retrying') RETURNING *",
                    (boot_id, now, now, cand["id"]),
                ).fetchone()
                if row:
                    claimed = dict(row)
                    break
        for job_id in waiting:
            self.bus.publish("job.updated", self.summary(job_id))
        return claimed

    def complete(self, job_id: int, result: dict[str, Any] | None) -> None:
        with self.db.tx() as c:
            c.execute(
                "UPDATE jobs SET status='completed', finished_at=?, progress=1.0, result_json=?, error=NULL WHERE id=?",
                (now_iso(), json.dumps(result, ensure_ascii=False) if result is not None else None, job_id),
            )
        self.bus.publish("job.updated", self.summary(job_id))

    def fail(self, job_id: int, error: str, *, retry: bool) -> str:
        with self.db.tx() as c:
            row = c.execute("SELECT kind, attempts, max_attempts FROM jobs WHERE id=?", (job_id,)).fetchone()
            if retry and row and row["attempts"] < row["max_attempts"]:
                status = "retrying"
                base = self.registry.get(row["kind"]).retry_base_s if self.registry.has(row["kind"]) else None
                c.execute(
                    "UPDATE jobs SET status='retrying', error=?, run_after=?, owner_boot=NULL WHERE id=?",
                    (error[:2000], in_seconds(backoff_seconds(row["attempts"], base)), job_id),
                )
            else:
                status = "failed"
                c.execute(
                    "UPDATE jobs SET status='failed', error=?, finished_at=? WHERE id=?",
                    (error[:2000], now_iso(), job_id),
                )
        self.bus.publish("job.updated", self.summary(job_id))
        return status

    def wait_for_agent(self, job_id: int, why: str) -> None:
        """Ajan gerektiren iş, ajana ulaşamadan durdu: deneme sayılmadan kuyruğa döner (Faz 44)."""
        with self.db.tx() as c:
            c.execute("UPDATE jobs SET status='queued', owner_boot=NULL, agent_id=NULL, attempts=max(0, attempts-1),"
                      " run_after=?, progress=NULL, progress_text=?, error=NULL WHERE id=?",
                      (in_seconds(60), why[:300], job_id))
        self.bus.publish("job.updated", self.summary(job_id))

    def mark_cancelled(self, job_id: int) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE jobs SET status='cancelled', finished_at=? WHERE id=?", (now_iso(), job_id))
        self.bus.publish("job.updated", self.summary(job_id))

    def heartbeat(self, job_ids: list[int]) -> None:
        if not job_ids:
            return
        marks = ",".join("?" * len(job_ids))
        with self.db.tx() as c:
            c.execute(
                f"UPDATE jobs SET heartbeat_at=? WHERE status='running' AND id IN ({marks})",  # noqa: S608
                (now_iso(), *job_ids),
            )

    def recover(self, boot_id: str) -> dict[str, int]:
        """Önceki açılıştan 'running' kalan işleri ele alır."""
        retried = interrupted = 0
        with self.db.tx() as c:
            rows = c.execute(
                "SELECT id, kind, attempts, max_attempts FROM jobs WHERE status='running'"
                " AND coalesce(owner_boot, '') NOT LIKE 'agent:%' AND (owner_boot IS NULL OR owner_boot <> ?)",
                (boot_id,),
            ).fetchall()
            for r in rows:
                idempotent = self.registry.has(r["kind"]) and self.registry.get(r["kind"]).idempotent
                if idempotent and r["attempts"] < r["max_attempts"]:
                    c.execute(
                        "UPDATE jobs SET status='retrying', owner_boot=NULL, run_after=?,"
                        " error='Uygulama kapandığı için yarıda kaldı; yeniden denenecek' WHERE id=?",
                        (in_seconds(backoff_seconds(1)), r["id"]),
                    )
                    retried += 1
                else:
                    c.execute(
                        "UPDATE jobs SET status='interrupted', finished_at=?,"
                        " error='Uygulama kapandığı için yarıda kaldı' WHERE id=?",
                        (now_iso(), r["id"]),
                    )
                    interrupted += 1
                c.execute(
                    "UPDATE crawl_runs SET status='stopped', finished_at=?,"
                    " note_tr='Uygulama kapanmadan tamamlanamadı' WHERE job_id=? AND status='running'",
                    (now_iso(), r["id"]),
                )
            # İşi başka bir yoldan kapanmış (ör. kapanışta 'interrupted' yazılmış) ama tarama kaydı 'running'
            # kalmışsa: kayıt sonsuza dek "çalışıyor" görünmesin.
            c.execute(
                "UPDATE crawl_runs SET status='stopped', finished_at=?, note_tr='Uygulama kapanmadan tamamlanamadı'"
                " WHERE status='running' AND (job_id IS NULL OR job_id NOT IN"
                " (SELECT id FROM jobs WHERE status IN ('running', 'retrying', 'queued')))",
                (now_iso(),),
            )
        return {"retried": retried, "interrupted": interrupted}

    # --- yerel ajan tarafı (sunucu kipi) ----------------------------------------------------------------
    AGENT_STALE_SECONDS = 600

    def claim_for_agent(self, agent_id: int, capabilities: list[str] | tuple[str, ...]) -> dict[str, Any] | None:
        """Ajanın yeteneklerine uyan ilk işi verir. Sessiz kalan ajanın işleri önce kuyruğa geri döner."""
        now = now_iso()
        stale = in_seconds(-self.AGENT_STALE_SECONDS)
        with self.db.tx() as c:
            for r in c.execute("SELECT id, attempts, max_attempts FROM jobs WHERE status='running' AND owner_boot LIKE"
                               " 'agent:%' AND coalesce(heartbeat_at, started_at) < ?", (stale,)).fetchall():
                if r["attempts"] < r["max_attempts"]:
                    c.execute("UPDATE jobs SET status='retrying', owner_boot=NULL, agent_id=NULL, run_after=?,"
                              " error='Ajan yanıt vermedi; iş yeniden kuyruğa alındı' WHERE id=?", (now, r["id"]))
                else:
                    c.execute("UPDATE jobs SET status='failed', finished_at=?, error='Ajan yanıt vermedi' WHERE id=?",
                              (now, r["id"]))
            if not capabilities:
                return None
            marks = ",".join("?" * len(capabilities))
            sql = ("SELECT id FROM jobs WHERE status IN ('queued','retrying') AND run_after <= ?"  # noqa: S608
                   f" AND agent_capability IN ({marks}) ORDER BY priority, id LIMIT 1")  # yalnızca '?' yer tutucuları
            row = c.execute(sql, (now, *capabilities)).fetchone()
            if row is None:
                return None
            claimed = c.execute(
                "UPDATE jobs SET status='running', owner_boot=?, agent_id=?, attempts=attempts+1, started_at=?,"
                " heartbeat_at=?, progress=NULL, progress_text=NULL, error=NULL"
                " WHERE id=? AND status IN ('queued','retrying') RETURNING *",
                (f"agent:{agent_id}", agent_id, now, now, row["id"])).fetchone()
        if claimed is None:
            return None
        self.bus.publish("job.updated", self.summary(int(claimed["id"])))
        job = dict(claimed)
        job["payload"] = json.loads(job.pop("payload_json") or "{}")
        return {k: job[k] for k in ("id", "kind", "title_tr", "payload", "agent_capability", "attempts")}

    def _agent_job(self, job_id: int, agent_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT id, status, agent_id, cancel_requested FROM jobs WHERE id=?", (job_id,))
        if row is None or row["agent_id"] != agent_id or row["status"] != "running":
            raise PermissionError("Bu iş bu ajana ait değil ya da artık çalışmıyor")
        return row

    def agent_progress(self, job_id: int, agent_id: int, progress: float | None, text: str | None) -> bool:
        row = self._agent_job(job_id, agent_id)
        with self.db.tx() as c:
            c.execute("UPDATE jobs SET heartbeat_at=?, progress=?, progress_text=? WHERE id=?",
                      (now_iso(), progress, (text or "")[:300] or None, job_id))
        self.bus.publish("job.updated", self.summary(job_id))
        return bool(row["cancel_requested"])

    def agent_complete(self, job_id: int, agent_id: int, result: dict[str, Any] | None) -> None:
        self._agent_job(job_id, agent_id)
        self.complete(job_id, result)

    def agent_fail(self, job_id: int, agent_id: int, error: str) -> str:
        self._agent_job(job_id, agent_id)
        return self.fail(job_id, error, retry=True)

    # --- kullanıcı tarafı ----------------------------------------------------------------------------
    def request_cancel(self, job_id: int) -> str | None:
        with self.db.tx() as c:
            row = c.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                return None
            status = row["status"]
            if status in ("queued", "retrying"):
                c.execute("UPDATE jobs SET status='cancelled', finished_at=? WHERE id=?", (now_iso(), job_id))
                status = "cancelled"
            elif status == "running":
                c.execute("UPDATE jobs SET cancel_requested=1 WHERE id=?", (job_id,))
                status = "cancelling"
        self.bus.publish("job.updated", self.summary(job_id))
        return status

    def get(self, job_id: int) -> dict[str, Any] | None:
        row = self.db.one("SELECT j.*, a.name AS agent_name, coalesce(u.display_name, u.username) AS agent_user"
                          " FROM jobs j LEFT JOIN agents a ON a.id = j.agent_id LEFT JOIN users u ON u.id = a.user_id"
                          " WHERE j.id=?", (job_id,))
        if row is None:
            return None
        row["payload"] = json.loads(row.pop("payload_json") or "{}")
        result = row.pop("result_json")
        row["result"] = json.loads(result) if result else None
        return row

    def list(self, *, status: str | None = None, kind: str | None = None, project_id: int | None = None,
             limit: int = 100, allowed: frozenset[int] | None = None) -> list[dict[str, Any]]:
        """`allowed` (Faz 42 proje üyeliği): verilirse yalnız bu projelerin ve projesiz işlerin listesi."""
        from pcc.team.access import project_filter

        where, params = [], []
        member, member_ids = project_filter("j.project_id", allowed)
        if member:
            where.append(member)
            params.extend(member_ids)
        if status:
            where.append("j.status = ?")
            params.append(status)
        if kind:
            where.append("j.kind = ?")
            params.append(kind)
        if project_id:
            where.append("j.project_id = ?")
            params.append(project_id)
        sql = f"SELECT {_SELECT_PUBLIC}"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY j.id DESC LIMIT ?"
        params.append(max(1, min(limit, 500)))
        return self.db.query(sql, params)

    def logs(self, job_id: int, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT id, ts, level, message, data_json FROM job_logs WHERE job_id=? ORDER BY id LIMIT ?",
            (job_id, limit),
        )
        for r in rows:
            r["data"] = json.loads(r.pop("data_json")) if r["data_json"] else None
        return rows

    def summary(self, job_id: int) -> dict[str, Any]:
        row = self.db.one(f"SELECT {_SELECT_PUBLIC} WHERE j.id=?", (job_id,))
        return row or {"id": job_id}

    def counts(self) -> dict[str, int]:
        return {r["status"]: r["n"] for r in self.db.query("SELECT status, count(*) AS n FROM jobs GROUP BY status")}

    def recent(self, hours: int = 24) -> dict[str, int]:
        """Arka Plan İşleri özeti: şu an çalışan/kuyruktaki işler ve son `hours` saatte biten işlerin sonuçları."""
        since = in_seconds(-hours * 3600)
        live = self.counts()
        done = {r["status"]: r["n"] for r in self.db.query(
            "SELECT status, count(*) AS n FROM jobs WHERE finished_at >= ? GROUP BY status", (since,))}
        return {"running": live.get("running", 0), "queued": live.get("queued", 0),
                "retrying": live.get("retrying", 0), "failed": done.get("failed", 0),
                "completed": done.get("completed", 0), "cancelled": done.get("cancelled", 0),
                "interrupted": done.get("interrupted", 0), "hours": hours}
