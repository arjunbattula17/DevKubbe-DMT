# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgu taraması işi: tarama bitince (ya da elle) ilgili projenin kurallarını yeniden değerlendirir."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


def scan_job(ctx: JobContext) -> dict[str, Any]:
    project_id = int(ctx.payload["project_id"])
    page_ids = ctx.payload.get("page_ids")
    trigger = str(ctx.payload.get("trigger", "manual"))
    return ctx.svc.findings.run_project(project_id, page_ids=page_ids, trigger=trigger)
