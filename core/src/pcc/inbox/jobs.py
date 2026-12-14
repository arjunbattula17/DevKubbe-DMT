# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gelen Mesajlar işi (`inbox.poll`, Faz 59): 10 dakikada bir tüm bağlı projeler; payload'da project_id varsa tek."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


def poll_job(ctx: JobContext) -> dict[str, Any]:
    project_id = ctx.payload.get("project_id")
    if project_id:
        r = ctx.svc.inbox.poll_one(int(project_id))
        return {**r, "summary_tr": f"{r['project']}: {r['new']} yeni mesaj"
                + (f" (hata: {r['error_tr']})" if r.get("error_tr") else "")}
    return ctx.svc.inbox.poll_all(ctx)
