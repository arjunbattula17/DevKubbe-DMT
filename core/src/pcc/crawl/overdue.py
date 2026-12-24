# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gecikmiş tam tarama uyarısı.

Tam tarama yalnız gece penceresinde çalışır; bilgisayar o saatte kapalıysa ya da gece taraması ayarlardan
kapatıldıysa gece atlanır. Son tam tarama `OVERDUE_HOURS` saatten eskiyse kullanıcı bilgilendirilir; neden ayara
göre yazılır (bilgisayar kapalı / ayar kapalı). Hiç taranmamış
kurulum gecikmiş değil, ölçülmemiştir. PCC kendiliğinden gündüz taraması BAŞLATMAZ:
"Tüm siteleri şimdi tara" yine kullanıcı onayı ister (`/api/crawl/nightly/run`, `{confirm: true}`).
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from pcc.timeutil import iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.db.database import Database
    from pcc.jobs.context import JobContext

OVERDUE_HOURS = 36   # gece taraması bir gece kaçtıysa ertesi gün öğleden sonra haber verilir


def crawl_freshness(db: Database, *, nightly_enabled: bool = True) -> dict[str, Any]:
    """Son tamamlanan tam taramanın zamanı ve gecikme durumu. Aktif proje yoksa ya da hiç tam
    tarama yapılmadıysa gecikme sayılmaz: `last_full_at` ve `age_hours` None döner (ölçülmedi, kural 6).

    `nightly_enabled` (ayar `crawl.enabled`) olduğu gibi döner: arayüz gecikmenin nedenini buna göre yazar.

    Sayfa taramış "durduruldu" koşusu da tam tarama sayılır: tek sunucunun devre kesicisi ya da gece yeniden
    başlatma bütün koşuyu "stopped" yapar, diğer siteler taranmış olur. Sayılmadığında taramalar her gece çalışırken
    "Son tam tarama 12 gün önce · bilgisayar kapalıysa…" uyarısı açılıyordu (2026-11-10, sunucu kipi). Durma nedeni
    koşunun kendisinde ve sağlık kontrolünde ayrıca görünür."""
    last = db.scalar(
        "SELECT max(finished_at) FROM crawl_runs WHERE kind IN ('nightly', 'full') AND finished_at IS NOT NULL"
        " AND (status IN ('completed', 'partial')"
        " OR (status='stopped' AND coalesce(json_extract(stats_json, '$.pages_done'), 0) > 0))")
    active = int(db.scalar("SELECT count(*) FROM projects WHERE status='active'") or 0)
    age_h = (utcnow() - parse_iso(last)).total_seconds() / 3600 if last else None
    overdue = active > 0 and age_h is not None and age_h > OVERDUE_HOURS
    return {"last_full_at": last, "age_hours": None if age_h is None else round(age_h, 1),
            "overdue": overdue, "overdue_hours": OVERDUE_HOURS, "nightly_enabled": nightly_enabled}


def check_job(ctx: JobContext) -> dict[str, Any]:
    """Zamanlanmış kontrol: gecikme varsa günde en çok bir bildirim. Tarama başlatmaz."""
    svc = ctx.svc
    nightly = bool(svc.settings.get("crawl.enabled"))
    info = crawl_freshness(svc.db, nightly_enabled=nightly)
    if not info["overdue"]:
        return {"overdue": False}
    days = int(info["age_hours"] // 24)
    svc.notifications.create(
        "crawl.overdue", f"Son tam tarama {days} gün önce yapıldı", severity="warning",
        body_tr=("Gece penceresinde bilgisayar kapalıysa gece taraması atlanır." if nightly else
                 "Gece taraması ayarlardan kapalı; tam tarama yalnız elle başlatılınca yapılır"
                 " (Ayarlar > Tarama ve izleme).")
        + " Genel Bakış'tan \"Tüm siteleri şimdi tara\" ile onaylayarak başlatabilirsiniz.",
        dedupe_key="crawl.overdue", dedupe_hours=23.5)
    return {"overdue": True, "last_full_at": info["last_full_at"]}


def stale_since(days: int) -> str:
    """`days` gün öncesinin ISO zamanı (haftalık GEO/güvenlik taramaları için)."""
    return iso(utcnow() - timedelta(days=days))
