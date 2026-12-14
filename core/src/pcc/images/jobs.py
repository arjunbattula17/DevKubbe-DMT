# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görsel indirme işi: Görsel Merkezi'nin ölçü/biçim/bayt/hash çıkarımı, taramadan ayrı iş olarak çalışır."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


DEFAULT_LIMIT = 200   # gece taraması sonrası, proje başına
MANUAL_LIMIT = 500    # "Tüm görselleri indir" (kullanıcı onaylı), proje başına


def fetch_job(ctx: JobContext) -> dict[str, Any]:
    project_id = int(ctx.payload["project_id"])
    # Hız bütçesi aynı (sunucu başına 2 eşzamanlı, 1 sn aralık); sınır yalnız bir işin süresini belirler.
    limit = int(ctx.payload.get("limit", DEFAULT_LIMIT))
    return ctx.svc.images.fetch_due(project_id, ctx=ctx, limit=limit)
