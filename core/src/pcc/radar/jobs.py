# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı işleri (Faz 69): `radar.fetch` (saatlik toplama), `radar.evaluate` (Claude puanlaması, günlük +
resmî duyuruda hemen), `radar.digest` (sabah raporu), `radar.translate` (Faz 69d: yabancı başlıkların yerel Qwen
ile çevirisi, okumadan hemen sonra)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


def fetch_job(ctx: JobContext) -> dict[str, Any]:
    source_id = ctx.payload.get("source_id")
    if not source_id and not ctx.payload.get("manual"):
        # Zamanlanmış okuma: radar kapalıysa ya da radarı açık proje yoksa kaynaklara hiç istek atılmaz.
        if not ctx.svc.settings.get("radar.enabled"):
            return {"summary_tr": "Gündem Radarı kapalı", "skipped_tr": "Gündem Radarı ayarlardan kapalı"}
        if not ctx.svc.db.scalar("SELECT 1 FROM radar_project_settings WHERE enabled=1 LIMIT 1"):
            return {"summary_tr": "Radarı açık proje yok", "skipped_tr": "Gündem Radarı hiçbir projede açık değil"}
    return ctx.svc.radar.fetch_all(ctx, source_id=int(source_id) if source_id else None)


def evaluate_job(ctx: JobContext) -> dict[str, Any]:
    return ctx.svc.radar.evaluate(ctx, hot=bool(ctx.payload.get("hot")))


def digest_job(ctx: JobContext) -> dict[str, Any]:
    return ctx.svc.radar.digest(ctx)


def translate_job(ctx: JobContext) -> dict[str, Any]:
    return ctx.svc.radar.translate_titles(ctx)
