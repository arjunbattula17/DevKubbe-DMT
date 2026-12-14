# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulama Mağazası işleri.

- `appstore.check` (Faz 47): halka açık Play/App Store uçları, günlük.
- `appstore.sync` (Faz 48): bağlı mağaza hesaplarından resmi veri. payload: `listing_id` (yoksa tümü),
  `sections` (yoksa tüm bölümler; 2 saatlik plan yalnız `["status"]` ister).
- `appstore.console` (Faz 48b): Play Console'dan inceleme/ret ve politika durumu (Chrome, salt-okunur). payload:
  `listing_ids` (yoksa tüm Android uygulamaları), `manual` (ayar kapalıyken de çalışır).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


def check_job(ctx: JobContext) -> dict[str, Any]:
    listing_id = ctx.payload.get("listing_id")
    if listing_id:
        return ctx.svc.appstore.check_one(int(listing_id))
    return ctx.svc.appstore.check_due(ctx=ctx)


def sync_job(ctx: JobContext) -> dict[str, Any]:
    raw = ctx.payload.get("sections")
    sections = tuple(str(s) for s in raw) if isinstance(raw, list) and raw else None
    listing_id = ctx.payload.get("listing_id")
    if listing_id:
        return ctx.svc.appstore.sync.sync_listing(int(listing_id), sections=sections)
    return ctx.svc.appstore.sync.sync_all(ctx=ctx, sections=sections)


def console_job(ctx: JobContext) -> dict[str, Any]:
    manual = bool(ctx.payload.get("manual"))
    if not manual and not ctx.svc.settings.get("appstore.console_enabled"):
        return {"skipped_tr": "Play Console okuma ayarlardan kapalı"}
    raw = ctx.payload.get("listing_ids")
    ids = [int(x) for x in raw] if isinstance(raw, list) and raw else None
    return ctx.svc.appstore.console.read_all(ids, ctx=ctx)
