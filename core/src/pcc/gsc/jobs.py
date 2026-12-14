# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console senkronizasyon işleri."""

from __future__ import annotations

import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

from pcc.gsc import quota as gsc_quota
from pcc.gsc.service import GscServiceError
from pcc.i18n import tr_day
from pcc.indexing.service import IndexingError
from pcc.timeutil import TR_TZ, pacific_date

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

GSC_PANEL_ACTIVE_HOURS = 26     # gsc-panel'in veritabanı bu süre içinde değiştiyse hâlâ her gün çalışıyor sayılır


def sync_job(ctx: JobContext) -> dict[str, Any]:
    project_id = int(ctx.payload["project_id"])
    days = int(ctx.payload.get("days", 28))
    return ctx.svc.gsc.sync_project(project_id, ctx=ctx, days=days)


def sync_all_job(ctx: JobContext) -> dict[str, Any]:
    """Faz 26: her gün tüm GSC-bağlı projelerde senkron + (GSC bağlantısından bağımsız olarak) tüm aktif
    projelerde sitemap sağlık kontrolü. Tek projenin hatası (bağlantı/kota/ağ) diğerlerini durdurmaz —
    `GscServiceError` proje başına yakalanır.

    Faz 29: elle bağlanmamış ama Google hesabında eşleşen mülkler de senkronlanır (`property_for`); ilk senkronda
    uzun dönem geçmişi bir kez çekilir; ardından veri gelişi, dizin geçmişi ve yeni site uyarıları işlenir."""
    svc = ctx.svc
    synced: list[int] = []
    failed: list[dict[str, Any]] = []
    projects = svc.projects.list()
    for p in projects:
        prop = svc.indexing.property_for(p["id"])
        if not prop:
            continue
        try:
            svc.gsc.backfill_project(p["id"])
            svc.gsc.sync_project(p["id"], ctx=ctx)
            synced.append(p["id"])
            svc.indexing._site_error("google", prop, None)
        except GscServiceError as exc:
            failed.append({"project_id": p["id"], "error_tr": str(exc)})
            svc.indexing._site_error("google", prop, str(exc))
            ctx.log(f"{p['name']}: {exc}", "warning")
    if failed and not synced and getattr(ctx, "retries_left", False):
        # Hiçbir projede senkron yapılamadı (ağ, Google 5xx, oturum): iş birkaç dakika sonra yeniden dener
        # (JobSpec.retry_base_s). Salt-okunur; dizine ekleme/URL Denetimi hakkı harcamaz. Son denemede sonuç döner.
        raise GscServiceError(f"Hiçbir projede senkron yapılamadı ({failed[0]['error_tr']}); yeniden denenecek")
    for p in projects:
        svc.sitemaps.notify_health(p["id"])
    if synced:
        svc.gsc.detect_arrivals(["google"])
    svc.gsc.snapshot_index_history()
    svc.gsc.notify_site_warnings()
    return {"synced": synced, "failed": failed}


def refresh_job(ctx: JobContext) -> dict[str, Any]:
    """Faz 29 — saatlik: motorlara yeni günün verisi geldi mi (bkz. Gsc.refresh)."""
    return ctx.svc.gsc.refresh(ctx, force=bool((getattr(ctx, "payload", None) or {}).get("force")))


def gsc_panel_active_since(svc: Services) -> str | None:
    """gsc-panel hâlâ her gün çalışıyorsa (veritabanına son GSC_PANEL_ACTIVE_HOURS saatte yazılmışsa) son yazma anı
    ('16 Ekim 22:41'); devreden çıkmışsa ya da bu makinede yoksa None.

    Faz 30: Windows açılışında artık başlamıyorsa (kısayolu yedeğe taşındı) yalnız son yazdığı Google kota gününde
    (Pasifik takvim günü) etkin sayılır: o gün kotanın bir kısmını harcamış olabilir. Ertesi kota gününde PCC
    devralır; bir gün daha beklemez."""
    last = svc.legacy.last_write()
    if last is None or time.time() - last > GSC_PANEL_ACTIVE_HOURS * 3600:
        return None
    at = datetime.fromtimestamp(last, TR_TZ)
    if not svc.legacy.autostarts() and pacific_date(at) != pacific_date():
        return None
    return f"{tr_day(at.date().isoformat())} {at:%H:%M}"


def inspect_all_job(ctx: JobContext) -> dict[str, Any]:
    """Faz 29 — günlük otomatik URL Denetimi (gsc-panel `denetim_gunluk_limit` karşılığı): görünen her projede
    hiç denetlenmemiş → dizinde olmayan → en eski sonuçlar sırasıyla, mülk başına günlük sınır kadar. Google
    kotası (mülk başına 2.000/gün, dakikada 600) `gsc.quota` defteriyle korunur.

    gsc-panel de aynı mülklerde günde 1.500'e kadar denetim yapar ve PCC onun harcadığını göremez. Paralel çalışma
    döneminde ikisi kotayı bölüşüp birbirine hata aldırmasın diye zamanlanmış çalışma gsc-panel hâlâ çalışıyorsa
    atlanır; sonuçları zaten eski aracın kopyasıyla PCC'ye geliyor. gsc-panel devreden çıkınca PCC kendiliğinden
    devralır. Elle başlatılan çalışma (`payload.manual`) her durumda çalışır."""
    svc = ctx.svc
    limit = int(svc.settings.get("indexing.inspect_daily_limit"))
    if limit <= 0:
        return {"skipped_tr": "Günlük URL Denetimi ayarlardan kapalı"}
    manual = bool((getattr(ctx, "payload", None) or {}).get("manual"))
    if not manual and (since := gsc_panel_active_since(svc)):
        if not svc.legacy.autostarts():
            return {"skipped_tr": f"gsc-panel bugünkü Google kotasından harcamış olabilir (son etkinlik {since}); "
                                  "DevKubbe'nin günlük denetimi kota yenilenince, yarın kendiliğinden başlar"}
        return {"skipped_tr": f"gsc-panel kendi günlük URL Denetimini sürdürüyor (son etkinlik {since}); Google "
                              "kotası bölüşülmesin diye DevKubbe'ninki gsc-panel devreden çıkınca başlar"}
    if not svc.indexing.google.connected():
        return {"skipped_tr": "Google hesabı bağlı değil"}
    projects = [{**p, "property": prop} for p in svc.projects.list() if (prop := svc.indexing.property_for(p["id"]))]
    out: dict[str, Any] = {"projects": [], "inspected": 0, "newly_indexed": 0, "dropped": 0, "errors": []}
    for i, p in enumerate(projects):
        ctx.check_cancel()
        ctx.progress(i / max(1, len(projects)), f"URL Denetimi: {p['name']}", force=True)
        # Gün içinde elle de denetlendiyse yalnız kalan hak kullanılır (gsc-panel `kalan_denetim`).
        used = gsc_quota.DAILY_LIMIT - gsc_quota.remaining(svc.db, p["property"])["daily_remaining"]
        n = max(0, min(limit, gsc_quota.DAILY_LIMIT) - used)
        if n == 0:
            continue
        try:
            res = svc.indexing.inspect_urls(p["id"], limit=n)
        except IndexingError as exc:
            out["errors"].append({"project_id": p["id"], "error_tr": str(exc)})
            ctx.log(f"{p['name']}: {exc}", "warning")
            continue
        out["projects"].append(p["id"])
        for k in ("inspected", "newly_indexed", "dropped"):
            out[k] += int(res.get(k) or 0)
        if res.get("stopped_tr"):
            ctx.log(f"{p['name']}: {res['stopped_tr']}", "warning")
    svc.gsc.snapshot_index_history()
    svc.gsc.notify_site_warnings()
    return out
