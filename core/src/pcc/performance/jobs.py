# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Performans ölçüm işi: temsilci sayfalar için PSI/CrUX ölçümü (bu sürümde kapalı; bkz. pcc.performance.client)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


def measure_job(ctx: JobContext) -> dict[str, Any]:
    project_id = int(ctx.payload["project_id"])
    return ctx.svc.performance.measure_due(project_id, ctx=ctx)
