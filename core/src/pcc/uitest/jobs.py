# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI test işleri: cihaz × tema matrisi çalıştırma ve UI kapsamı (Faz 28, bkz. pcc.uitest.coverage)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from pcc.i18n import tr_int
from pcc.timeutil import tr_window, utcnow
from pcc.uitest.coverage import MANUAL_BATCH, NIGHT_BATCH_PER_PROJECT

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext

log = logging.getLogger("pcc.uitest")


def run_job(ctx: JobContext) -> dict[str, Any]:
    project_id = int(ctx.payload["project_id"])
    urls = ctx.payload.get("urls") or None
    return ctx.svc.uitest.run(project_id, urls=urls, ctx=ctx)


def coverage_job(ctx: JobContext) -> dict[str, Any]:
    """"Kapsamı çıkar": öncelikli küme (yeniden gerekli + doğrudan + örnek); şablonun kalanı gece işine kalır."""
    svc = ctx.svc
    project_id = int(ctx.payload["project_id"])
    svc.uicoverage.sync_inventory(project_id)
    urls = svc.uicoverage.next_batch(project_id, night=False, limit=MANUAL_BATCH)
    if not urls:
        return {"project_id": project_id, "pages": 0}
    return svc.uitest.run(project_id, urls=urls, ctx=ctx)


def coverage_night_job(ctx: JobContext) -> dict[str, Any]:
    """Gece penceresi bitene kadar projeler dönüşümlü: her turda proje başına küçük bir küme test edilir.
    Pencere dolarsa durur; kalan sayfalar bir sonraki gecenin aynı işinde (durum veritabanında kalıcı) sürer."""
    svc = ctx.svc
    s = svc.settings
    window = tr_window(str(s.get("crawl.window_start")), str(s.get("crawl.window_end")))
    ids = [r["id"] for r in svc.db.query("SELECT id FROM projects WHERE status='active' ORDER BY id")]
    tested = fail = 0
    for pid in ids:
        ctx.check_cancel()
        if window is not None and utcnow() >= window[1]:
            break
        urls = svc.uicoverage.next_batch(pid, night=True, limit=NIGHT_BATCH_PER_PROJECT)
        if not urls:
            continue
        try:
            result = svc.uitest.run(pid, urls=urls, ctx=ctx)
            tested += result.get("checked", 0)
            fail += result.get("fail", 0)
        except Exception:
            log.exception("Gece UI kontrolü başarısız: proje %s", pid)
    svc.notifications.create(
        "uitest.night", f"Gece UI kontrolü: {tr_int(tested)} bileşim test edildi",
        severity="warning" if fail else "info", body_tr=f"{tr_int(fail)} sorunlu bileşim bulundu")
    return {"tested": tested, "fail": fail}
