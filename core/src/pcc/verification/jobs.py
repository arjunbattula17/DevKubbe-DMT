# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görev doğrulama işi: iş kuyruğundan çağrılır, bir doğrulama denemesini çalıştırır."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


def verify_job(ctx: JobContext) -> dict[str, Any]:
    task_id = int(ctx.payload["task_id"])
    return ctx.svc.verification.run_attempt(task_id)
