# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tarayıcı işleri: gece taraması (pencere içinde), elle proje taraması, sayfa kontrolü (ör. deploy sonrası)."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from pcc.crawl.overdue import stale_since
from pcc.crawl.runner import CrawlRun
from pcc.i18n import tr_int
from pcc.timeutil import iso, tr_window, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext


def _queue_findings_scan(ctx: JobContext, project_id: int, *, page_ids: list[int] | None = None) -> None:
    """Tarama bitince bulgu motorunu (Faz 5) tetikler; ağ kullanmaz, kuyrukta birikmez (dedupe)."""
    ctx.svc.queue.enqueue("findings.scan", payload={"project_id": project_id, "page_ids": page_ids, "trigger": "crawl"},
                         project_id=project_id, dedupe_key=f"findings.scan:{project_id}",
                         title_tr="Bulgu taraması (tarama sonrası)")


def _queue_images_fetch(ctx: JobContext, project_id: int, title_tr: str = "Görsel indirme (tarama sonrası)") -> bool:
    """Tarama bitince Görsel Merkezi'nin (Faz 10) ölçü/biçim çıkarımını tetikler; ayrı sunucu bütçesi kullanır."""
    _, created = ctx.svc.queue.enqueue("images.fetch", payload={"project_id": project_id}, project_id=project_id,
                                       dedupe_key=f"images.fetch:{project_id}", title_tr=title_tr)
    return created


WEEKLY_SCANS = (("geo.scan", "geo_scans", "GEO taraması (haftalık)"),
                ("security.scan", "security_scans", "Güvenlik taraması (haftalık)"))


def _queue_weekly_scans(ctx: JobContext, project_id: int) -> int:
    """GEO ve pasif güvenlik taramaları haftada bir kuyruğa girer (birkaç istek): gece taramasının ardından ve
    gece taraması kaçsa da `crawl.catchup` ile. Alan adı olmayan proje (ör. yalnız repo: PCC'nin kendisi)
    atlanır; yoksa her gece başarısız iş açılırdı. Kuyruğa yeni giren iş sayısını döner."""
    if not ctx.svc.projects.get(project_id)["hosts"]:
        return 0
    since = stale_since(7)
    queued = 0
    for kind, table, title in WEEKLY_SCANS:
        if not ctx.svc.registry.has(kind):
            continue
        recent = ctx.svc.db.scalar(
            f"SELECT 1 FROM {table} WHERE project_id=? AND status='done' AND started_at>=? LIMIT 1",  # noqa: S608
            (project_id, since))
        if not recent:
            _, created = ctx.svc.queue.enqueue(kind, payload={"project_id": project_id}, project_id=project_id,
                                               dedupe_key=f"{kind}:{project_id}", title_tr=title)
            queued += int(created)
    return queued


IMAGES_DAILY_HOURS = 20   # son görsel indirmesi bundan yeniyse (gece taraması sonrası koştuysa) gündüz yeniden koşmaz


def catchup_job(ctx: JobContext) -> dict[str, Any]:
    """Gece taramasından bağımsız hafif güncel tutma (6 saatte bir; ağ isteği bu işte yok, yalnız kuyruğa alır):
    - görsel indirme günde bir: son `images.fetch` IMAGES_DAILY_HOURS saatten eskiyse ve vadesi gelen görsel varsa
      (bkz. Images.has_due — değişmemiş görseller her gün yeniden indirilmez);
    - GEO ve güvenlik taraması haftada bir (son başarılı tarama 7 günden eskiyse).
    Tam tarama BAŞLATMAZ: o yalnız gece penceresinde ya da kullanıcı onayıyla çalışır (kaçırılan gece taraması
    `crawl.overdue_check` bildirimiyle haber verilir)."""
    svc = ctx.svc
    since = iso(utcnow() - timedelta(hours=IMAGES_DAILY_HOURS))
    images = weekly = 0
    for r in svc.db.query("SELECT id FROM projects WHERE status='active' ORDER BY id"):
        pid = int(r["id"])
        if not svc.projects.get(pid)["hosts"]:
            continue
        if svc.registry.has("images.fetch") and svc.images.has_due(pid):
            recent = svc.db.scalar(
                "SELECT 1 FROM jobs WHERE kind='images.fetch' AND project_id=? AND (status IN ('queued','running',"
                "'retrying') OR (status='completed' AND finished_at>=?)) LIMIT 1", (pid, since))
            if not recent and _queue_images_fetch(ctx, pid, "Görsel indirme (günlük)"):
                images += 1
        weekly += _queue_weekly_scans(ctx, pid)
    return {"images": images, "weekly": weekly}


def nightly_job(ctx: JobContext) -> dict[str, Any]:
    svc = ctx.svc
    s = svc.settings
    force = bool(ctx.payload.get("force"))
    if not s.get("crawl.enabled") and not force:
        return {"skipped_tr": "Gece taraması ayarlardan kapalı"}
    window = tr_window(str(s.get("crawl.window_start")), str(s.get("crawl.window_end")))
    if window is None and not force:
        # Bilgisayar 02:00'de kapalıydı ve sonra açıldı: gündüz tam tarama yapılmaz, sonraki gece çalışır.
        return {"skipped_tr": "Gece penceresi dışında; bir sonraki gece çalışacak"}
    ids = [r["id"] for r in svc.db.query("SELECT id FROM projects WHERE status='active' ORDER BY id")]
    result = CrawlRun(svc, kind="nightly", project_ids=ids, job=ctx, deadline=window[1] if window else None,
                      reason_tr="Gece taraması" if window else "Gece taraması (elle başlatıldı)", force=force).run()
    stats = [p["stats"] for p in result["projects"].values()]
    important = sum(st.get("important_changes", 0) for st in stats)
    open_alerts = int(svc.db.scalar("SELECT count(*) FROM site_alerts WHERE resolved_at IS NULL") or 0)
    svc.notifications.create(
        "crawl.nightly", f"Gece taraması: {tr_int(result['pages_done'])} sayfa · {tr_int(important)} önemli değişiklik",
        severity="warning" if open_alerts else "info",
        body_tr=f"{tr_int(open_alerts)} açık site alarmı" + (" · pencere bitti, kalan sayfalar sonraki gece"
                                                    if result.get("status") == "partial" else ""))
    new_stale = changed_stale = 0
    for pid in ids:
        _queue_findings_scan(ctx, pid)
        _queue_images_fetch(ctx, pid)
        _queue_weekly_scans(ctx, pid)
        svc.uicoverage.sync_inventory(pid)
        counts = svc.uicoverage.sync_from_crawl(pid, result["run_id"])
        svc.review.sync_from_crawl(pid, result["run_id"])
        new_stale += counts["new"]
        changed_stale += counts["changed"]
    if new_stale or changed_stale:
        svc.notifications.create(
            "uitest.stale", f"UI kontrolü: {tr_int(new_stale)} yeni sayfa, {tr_int(changed_stale)} değişen sayfa",
            severity="info", body_tr="Kapsam listesinde \"Yeniden kontrol gerekli\" olarak işaretlendi")
    if svc.registry.has("uitest.coverage.night"):
        svc.queue.enqueue("uitest.coverage.night", dedupe_key="uitest.coverage.night",
                         title_tr="UI kapsamı (gece, tüm projeler)")
    return {"run_id": result["run_id"], "status": result["status"], "pages": result["pages_done"],
            "important_changes": important}


def project_job(ctx: JobContext) -> dict[str, Any]:
    pid = int(ctx.payload["project_id"])
    result = CrawlRun(ctx.svc, kind="full", project_ids=[pid], job=ctx, reason_tr="Elle başlatılan proje taraması",
                      force=True).run()
    st = result["projects"].get(str(pid), {}).get("stats", {})
    _queue_findings_scan(ctx, pid)
    _queue_images_fetch(ctx, pid)
    ctx.svc.uicoverage.sync_inventory(pid)
    ctx.svc.uicoverage.sync_from_crawl(pid, result["run_id"])
    ctx.svc.review.sync_from_crawl(pid, result["run_id"])
    return {"run_id": result["run_id"], "status": result["status"], "pages": result["pages_done"],
            "important_changes": st.get("important_changes", 0)}


def sitemaps_job(ctx: JobContext) -> dict[str, Any]:
    """Yalnızca robots.txt ve sitemap'leri yeniden okur (sayfa taramaz); Sitemap Merkezi'nin "yeniden oku" düğmesi."""
    pids = [int(ctx.payload["project_id"])] if ctx.payload.get("project_id") else [
        int(r["id"]) for r in ctx.svc.db.query("SELECT id FROM projects WHERE status='active' ORDER BY id")]
    result = CrawlRun(ctx.svc, kind="recheck", project_ids=pids, job=ctx, sitemaps_only=True,
                      reason_tr=str(ctx.payload.get("reason_tr") or "Sitemap'leri yeniden oku")).run()
    out: dict[str, Any] = {"run_id": result["run_id"], "status": result["status"], "projects": len(pids)}
    # Atlanan site (ör. push sonrası deploy sessiz penceresi) iş sonucunda görünür: "okundu" sanılmasın.
    skipped = [{"project_id": int(k), "name": v["name"], "reason_tr": v["stopped_reason"]}
               for k, v in result["projects"].items() if v.get("stopped_reason")]
    if skipped:
        out["skipped"] = skipped
        if len(skipped) == len(result["projects"]):
            out["skipped_tr"] = skipped[0]["reason_tr"] if len(skipped) == 1 else (
                f"{len(skipped)} sitenin sitemap'i okunmadı: {skipped[0]['reason_tr']}")
    return out


def pages_job(ctx: JobContext) -> dict[str, Any]:
    pid = int(ctx.payload["project_id"])
    urls = [str(u) for u in (ctx.payload.get("urls") or [])][:2000]
    result = CrawlRun(ctx.svc, kind="pages", project_ids=[pid], urls={pid: urls}, job=ctx,
                      reason_tr=str(ctx.payload.get("reason_tr") or "Sayfa kontrolü")).run()
    st = result["projects"].get(str(pid), {}).get("stats", {})
    if urls:
        marks = ",".join("?" * len(urls))
        page_ids = [r["id"] for r in
                   ctx.svc.db.query(f"SELECT id FROM pages WHERE project_id=? AND url IN ({marks})",  # noqa: S608
                                    (pid, *urls))]
        _queue_findings_scan(ctx, pid, page_ids=page_ids or None)
    ctx.svc.uicoverage.sync_from_crawl(pid, result["run_id"])
    ctx.svc.review.sync_from_crawl(pid, result["run_id"])
    return {"run_id": result["run_id"], "status": result["status"], "pages": result["pages_done"],
            "important_changes": st.get("important_changes", 0)}
