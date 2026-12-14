# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İş işleyicilerine verilen bağlam: ilerleme bildirimi, log, iptal kontrolü."""

from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING, Any

from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.jobs")


class JobCancelled(Exception):
    """İş, kullanıcı isteğiyle iptal edildi."""


class JobContext:
    def __init__(self, svc: Services, job: dict[str, Any]) -> None:
        self.svc = svc
        self.job_id: int = job["id"]
        self.kind: str = job["kind"]
        self.project_id: int | None = job["project_id"]
        self.payload: dict[str, Any] = json.loads(job["payload_json"] or "{}")
        self.attempt: int = job["attempts"]
        self.max_attempts: int = int(job.get("max_attempts") or 1)
        self._last_progress = 0.0

    def log(self, message: str, level: str = "info", data: dict[str, Any] | None = None) -> None:
        with self.svc.db.tx() as c:
            c.execute(
                "INSERT INTO job_logs(job_id, ts, level, message, data_json) VALUES (?, ?, ?, ?, ?)",
                (self.job_id, now_iso(), level, message,
                 json.dumps(data, ensure_ascii=False) if data is not None else None),
            )
        getattr(log, level if level != "debug" else "debug")(
            message, extra={"job_id": self.job_id, "kind": self.kind}
        )

    def progress(self, fraction: float | None, text: str | None = None, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_progress < 0.5:
            return
        self._last_progress = now
        frac = None if fraction is None else max(0.0, min(1.0, fraction))
        with self.svc.db.tx() as c:
            c.execute("UPDATE jobs SET progress=?, progress_text=? WHERE id=?", (frac, text, self.job_id))
        self.svc.bus.publish("job.progress", {"id": self.job_id, "progress": frac, "progress_text": text})

    @property
    def retries_left(self) -> bool:
        """Bu deneme başarısız sayılırsa iş kuyruğa yeniden girer mi? (son denemede sonuç olduğu gibi döner)"""
        return self.attempt < self.max_attempts

    def cancelled(self) -> bool:
        return bool(self.svc.db.scalar("SELECT cancel_requested FROM jobs WHERE id=?", (self.job_id,)))

    def check_cancel(self) -> None:
        if self.cancelled():
            raise JobCancelled()
