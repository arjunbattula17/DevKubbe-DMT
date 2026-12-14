# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""HTTP uç noktaları. Tümü /api altında ve LocalGuard (token + Host + Origin) arkasındadır."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from pcc.api.schemas import (
    BackupCreate,
    CredentialIn,
    DiscoveryApply,
    HostIn,
    JobCreate,
    NotificationRuleIn,
    NotificationsRead,
    ProjectCreate,
    ProjectUpdate,
    RestoreRequest,
    ScheduleUpdate,
    SettingsPatch,
)
from pcc.context import current_user
from pcc.db.migrate import current_version
from pcc.discovery import apply_suggestions
from pcc.health import engine_flags
from pcc.jobs.scheduler import SCHEDULE_SETTING_KEYS
from pcc.legacy_gsc import LegacyError
from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


# --- sistem ------------------------------------------------------------------------------------
@router.get("/health/live")
def live(request: Request) -> dict[str, Any]:
    s = svc_of(request)
    return {"ok": True, "boot_id": s.cfg.boot_id, "version": s.cfg.version}


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    return svc_of(request).health.report()


@router.get("/system/info")
def system_info(request: Request) -> dict[str, Any]:
    s = svc_of(request)
    return {
        "version": s.cfg.version, "boot_id": s.cfg.boot_id, "started_at": s.cfg.started_at, "pid": os.getpid(),
        "dev": s.cfg.dev, "data_root": str(s.paths.root), "db_path": str(s.paths.db),
        "backups_dir": str(s.paths.backups), "logs_dir": str(s.paths.logs),
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        "schema_version": current_version(s.db), "online": s.net.online,
        "engines": {**engine_flags(), "uitest": s.uitest.engine_enabled()},
    }


@router.post("/system/shutdown")
def shutdown(request: Request) -> dict[str, Any]:
    s = svc_of(request)
    if s.cfg.server:
        raise HTTPException(400, "Sunucu kipinde çekirdek uzaktan kapatılamaz (sunucuyu barındırma panelinden yönetin)")
    s.request_exit(0)
    return {"ok": True}


@router.get("/events")
async def events(request: Request) -> StreamingResponse:
    s = svc_of(request)
    user = current_user.get()  # sunucu kipi: oturum her 15 sn'de bir yeniden denetlenir
    from pcc.team.access import visible_projects

    allowed = visible_projects(s.db)  # Faz 42: üyesi olunmayan projenin ve başkasına giden bildirimi gönderilmez

    def hidden(ev: dict[str, Any]) -> bool:
        if user is None or ev.get("type") != "notification.created":
            return False
        data = ev.get("data") or {}
        target = data.get("target_user_id")
        if target is not None and target != user.user_id:
            return True
        return allowed is not None and data.get("project_id") is not None and data["project_id"] not in allowed

    async def stream():
        q = s.bus.open()
        try:
            yield "retry: 3000\n\n"
            hello = {"type": "hello", "data": {"boot_id": s.cfg.boot_id, "online": s.net.online,
                                               "unread": s.notifications.unread_count()}}
            yield f"event: hello\ndata: {json.dumps(hello, ensure_ascii=False)}\n\n"
            while not await request.is_disconnected():
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except TimeoutError:
                    if user is not None and not await asyncio.to_thread(s.auth.session_active, user.session_id):
                        break  # oturum kapatıldı ya da kullanıcı devre dışı: akış kesilir, yeniden bağlanınca 401
                    yield ": ping\n\n"
                    continue
                if hidden(ev):
                    continue
                yield f"event: {ev['type']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
        finally:
            s.bus.close(q)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


# --- projeler ----------------------------------------------------------------------------------
@router.get("/projects")
def projects_list(request: Request, include_archived: bool = False) -> list[dict[str, Any]]:
    return svc_of(request).projects.list(include_archived=include_archived)


@router.get("/project-logos")
def project_logos(request: Request) -> list[dict[str, Any]]:
    """Projelerin kendi deposunda bulunan logoları (ana sayfa çekirdeği); yalnız görünür projeler."""
    from pcc.team.access import visible_projects

    s = svc_of(request)
    return s.logos.list(visible_projects(s.db))


@router.post("/projects", status_code=201)
def projects_create(request: Request, body: ProjectCreate) -> dict[str, Any]:
    return svc_of(request).projects.create(body.model_dump())


@router.get("/projects/{project_id}")
def projects_get(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).projects.get(project_id)


@router.patch("/projects/{project_id}")
def projects_update(request: Request, project_id: int, body: ProjectUpdate) -> dict[str, Any]:
    return svc_of(request).projects.update(project_id, body.model_dump(exclude_unset=True))


@router.post("/projects/{project_id}/hosts")
def projects_add_host(request: Request, project_id: int, body: HostIn) -> dict[str, Any]:
    return svc_of(request).projects.add_host(project_id, body.host, body.role)


@router.delete("/projects/{project_id}/hosts/{host_id}")
def projects_remove_host(request: Request, project_id: int, host_id: int) -> dict[str, Any]:
    return svc_of(request).projects.remove_host(project_id, host_id)


@router.put("/projects/{project_id}/connections")
def projects_upsert_connection(request: Request, project_id: int, body: dict[str, Any]) -> dict[str, Any]:
    from pcc.api.schemas import ConnectionIn

    conn = ConnectionIn.model_validate(body)
    return svc_of(request).projects.upsert_connection(project_id, conn.kind, conn.config, conn.name)


@router.delete("/projects/{project_id}/connections/{connection_id}")
def projects_remove_connection(request: Request, project_id: int, connection_id: int) -> dict[str, Any]:
    return svc_of(request).projects.remove_connection(project_id, connection_id)


@router.get("/projects/{project_id}/gsc-legacy")
def projects_gsc_legacy(request: Request, project_id: int, days: int = Query(28, ge=7, le=480)) -> dict[str, Any]:
    s = svc_of(request)
    p = s.projects.get(project_id)
    prop = next((c["config"].get("property") for c in p["connections"] if c["kind"] == "gsc"), None)
    if not prop:
        return {"available": False, "reason_tr": "Bu projeye bağlı bir GSC mülkü yok"}
    try:
        return {"available": True, **s.legacy.site_summary(prop, days)}
    except LegacyError as exc:
        return {"available": False, "reason_tr": str(exc)}


@router.get("/tags")
def tags(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).projects.all_tags()


# --- keşif -------------------------------------------------------------------------------------
@router.post("/discovery/scan", status_code=202)
def discovery_scan(request: Request) -> dict[str, Any]:
    if svc_of(request).cfg.server:
        # Keşif bu bilgisayardaki repo klasörlerini tarar; sunucuda bu klasörler yok.
        raise HTTPException(400, "Proje keşfi yerel bilgisayarda çalışır; sunucuda projeleri elle ekleyin ya da "
                           "masaüstünde keşfedip taşıma paketiyle aktarın")
    job_id, created = svc_of(request).queue.enqueue("discovery.scan", dedupe_key="discovery.scan")
    return {"job_id": job_id, "created": created}


@router.post("/discovery/apply")
def discovery_apply(request: Request, body: DiscoveryApply) -> dict[str, Any]:
    if svc_of(request).cfg.server:
        raise HTTPException(400, "Proje keşfi yerel bilgisayarda çalışır; sunucuda projeleri elle ekleyin")
    items = [i.model_dump() for i in body.items]
    return apply_suggestions(svc_of(request), items)


# --- işler ve planlar ----------------------------------------------------------------------------
@router.get("/jobs")
def jobs_list(request: Request, status: str | None = None, kind: str | None = None,
              project_id: int | None = None, limit: int = Query(100, ge=1, le=500)) -> list[dict[str, Any]]:
    from pcc.team.access import visible_projects
    s = svc_of(request)
    # Faz 42: üyesi olunmayan projenin işleri gösterilmez (projesiz işler görünür)
    return s.queue.list(status=status, kind=kind, project_id=project_id, limit=limit, allowed=visible_projects(s.db))


@router.get("/jobs/counts")
def jobs_counts(request: Request) -> dict[str, int]:
    return svc_of(request).queue.counts()


@router.get("/jobs/recent")
def jobs_recent(request: Request, hours: int = Query(24, ge=1, le=24 * 30)) -> dict[str, int]:
    """Arka Plan İşleri özeti: çalışan/kuyruktaki işler ve son `hours` saatte biten işlerin sayısı."""
    return svc_of(request).queue.recent(hours)


@router.get("/jobs/kinds")
def jobs_kinds(request: Request) -> list[dict[str, Any]]:
    return [{"kind": s.kind, "title_tr": s.title_tr, "manual": s.manual, "requires_network": s.requires_network}
            for s in svc_of(request).registry.all()]


# Sunucuda düzenleyicinin /api/jobs ile başlatabileceği işler (tek projeyi etkileyen, dış hesap kullanmayan).
EDITOR_JOB_KINDS = frozenset({"performance.measure", "uitest.run"})


@router.post("/jobs", status_code=202)
def jobs_create(request: Request, body: JobCreate) -> dict[str, Any]:
    s = svc_of(request)
    if not s.registry.has(body.kind) or not s.registry.get(body.kind).manual:
        raise HTTPException(400, "Bu iş türü elle başlatılamaz")
    user = current_user.get()
    if user is not None and user.role != "admin" and body.kind not in EDITOR_JOB_KINDS:
        # Tüm siteleri tarama, Google/GSC işleri, yedek gibi işler kendi korumalı uç noktalarından geçer
        raise HTTPException(403, "Bu işlem için yetkiniz yok")
    from pcc.team.access import can_see
    payload_pid = (body.payload or {}).get("project_id")
    try:
        payload_pid = None if payload_pid is None else int(payload_pid)
    except (TypeError, ValueError):
        raise HTTPException(400, "Geçersiz proje kimliği") from None
    if not can_see(s.db, body.project_id) or not can_see(s.db, payload_pid):  # Faz 42: proje üyeliği
        raise HTTPException(404, "Proje bulunamadı ya da bu projenin üyesi değilsiniz")
    job_id, created = s.queue.enqueue(body.kind, payload=body.payload, project_id=body.project_id,
                                      dedupe_key=f"manual:{body.kind}:{body.project_id}")
    s.audit.record("job.manual", f"İş elle başlatıldı: {s.registry.get(body.kind).title_tr}",
                   actor_type="user", actor="kullanici", entity_type="job", entity_id=job_id,
                   project_id=body.project_id, details={"kind": body.kind})
    return {"job_id": job_id, "created": created}


@router.get("/jobs/{job_id}")
def jobs_get(request: Request, job_id: int) -> dict[str, Any]:
    from pcc.team.access import can_see
    s = svc_of(request)
    job = s.queue.get(job_id)
    if job is None or not can_see(s.db, job["project_id"]):  # Faz 42: proje üyeliği
        raise HTTPException(404, "İş bulunamadı")
    return job


@router.get("/jobs/{job_id}/logs")
def jobs_logs(request: Request, job_id: int) -> list[dict[str, Any]]:
    from pcc.team.access import can_see
    s = svc_of(request)
    row = s.db.one("SELECT project_id FROM jobs WHERE id=?", (job_id,))
    if row is not None and not can_see(s.db, row["project_id"]):  # Faz 42: proje üyeliği
        raise HTTPException(404, "İş bulunamadı")
    return s.queue.logs(job_id)


@router.post("/jobs/{job_id}/cancel")
def jobs_cancel(request: Request, job_id: int) -> dict[str, Any]:
    status = svc_of(request).queue.request_cancel(job_id)
    if status is None:
        raise HTTPException(404, "İş bulunamadı")
    return {"status": status}


@router.get("/schedules")
def schedules_list(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).scheduler.list()


@router.patch("/schedules/{schedule_id}")
def schedules_update(request: Request, schedule_id: int, body: ScheduleUpdate) -> list[dict[str, Any]]:
    s = svc_of(request)
    s.scheduler.update(schedule_id, enabled=body.enabled, interval_s=body.interval_s)
    s.audit.record("schedule.update", "Plan güncellendi", actor_type="user", actor="kullanici",
                   entity_type="schedule", entity_id=schedule_id, details=body.model_dump(exclude_unset=True))
    return s.scheduler.list()


@router.post("/schedules/{schedule_id}/run", status_code=202)
def schedules_run(request: Request, schedule_id: int) -> dict[str, Any]:
    job_id = svc_of(request).scheduler.run_now(schedule_id)
    if job_id is None:
        raise HTTPException(404, "Plan bulunamadı")
    return {"job_id": job_id}


# --- ayarlar, denetim, kimlik bilgileri ------------------------------------------------------------
@router.get("/settings")
def settings_get(request: Request) -> dict[str, Any]:
    return svc_of(request).settings.all()


@router.patch("/settings")
def settings_patch(request: Request, body: SettingsPatch) -> dict[str, Any]:
    s = svc_of(request)
    clean = s.settings.update(body.changes)
    if any(k in clean for k in SCHEDULE_SETTING_KEYS):
        s.scheduler.ensure_defaults()
    s.audit.record("settings.update", "Ayarlar güncellendi", actor_type="user", actor="kullanici",
                   details={"degisiklik": clean})
    return s.settings.all()


@router.get("/audit")
def audit_list(request: Request, limit: int = Query(100, ge=1, le=500), before_id: int | None = None,
               project_id: int | None = None, action: str | None = None,
               actor: str | None = Query(None, max_length=200), actor_type: str | None = Query(None, max_length=20),
               result: str | None = Query(None, max_length=20), risk: str | None = Query(None, max_length=1),
               since: str | None = Query(None, max_length=40), until: str | None = Query(None, max_length=40),
               q: str | None = Query(None, max_length=200)) -> list[dict[str, Any]]:
    """Süzgeçler birlikte uygulanır; `since`/`until` UTC ISO zaman (until hariç), `q` özet/işlem kodunda arar."""
    from pcc.team.access import visible_projects
    s = svc_of(request)
    kw = {"project_id": project_id, "action_prefix": action, "actor": actor, "actor_type": actor_type,
          "result": result, "risk": risk, "since": since, "until": until, "text": q}
    user = current_user.get()
    if user is None or user.role == "admin":
        return s.audit.list(limit=limit, before_id=before_id, **kw)
    # Yönetici olmayan: üyesi olunmayan projelerin kayıtları ve başkalarının oturum (auth.*) kayıtları gizlenir.
    allowed = visible_projects(s.db)

    def visible(r: dict[str, Any]) -> bool:
        if r["project_id"] is not None and allowed is not None and r["project_id"] not in allowed:
            return False
        return not (str(r["action"]).startswith("auth.") and r["actor"] != user.username)

    out: list[dict[str, Any]] = []
    cursor = before_id
    for _ in range(20):  # en çok 10.000 kayıt taranır; sayfalama son döndürülen kimlikle sürer
        batch = s.audit.list(limit=500, before_id=cursor, **kw)
        out.extend(r for r in batch if visible(r))
        if len(out) >= limit or len(batch) < 500:
            break
        cursor = batch[-1]["id"]
    return out[:limit]


@router.get("/audit/actors")
def audit_actors(request: Request) -> list[dict[str, Any]]:
    """Denetim kaydındaki kişi/bileşenler (süzgeç seçenekleri), en çok kaydı olan önce."""
    return svc_of(request).audit.actors()


@router.get("/audit/verify")
def audit_verify(request: Request) -> dict[str, Any]:
    return svc_of(request).audit.verify_chain()


@router.get("/credentials")
def credentials_list(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).credentials.list()


@router.put("/credentials/{label}")
def credentials_put(request: Request, label: str, body: CredentialIn) -> dict[str, Any]:
    s = svc_of(request)
    info = s.credentials.put(label, body.kind, body.secret, body.meta)
    s.audit.record("credential.put", f"Kimlik bilgisi kaydedildi: {label}", actor_type="user", actor="kullanici",
                   entity_type="credential", entity_id=label, details={"kind": body.kind})
    return info


@router.delete("/credentials/{label}")
def credentials_delete(request: Request, label: str) -> dict[str, Any]:
    s = svc_of(request)
    if not s.credentials.delete(label):
        raise HTTPException(404, "Kimlik bilgisi bulunamadı")
    s.audit.record("credential.delete", f"Kimlik bilgisi silindi: {label}", actor_type="user", actor="kullanici",
                   entity_type="credential", entity_id=label)
    return {"ok": True}


@router.post("/credentials/{label}/test")
def credentials_test(request: Request, label: str) -> dict[str, Any]:
    return {"ok": svc_of(request).credentials.test(label)}


# --- yedekler ----------------------------------------------------------------------------------
@router.get("/backups")
def backups_list(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).backups.list()


@router.post("/backups", status_code=201)
def backups_create(request: Request, body: BackupCreate) -> dict[str, Any]:
    return svc_of(request).backups.create("manual", body.note)


@router.post("/backups/{backup_id}/verify")
def backups_verify(request: Request, backup_id: int) -> dict[str, Any]:
    """Yedeği geçici dosyaya açıp dener (çalışan veritabanına dokunmaz); sonuç yedeğin satırına yazılır."""
    return svc_of(request).backups.verify(backup_id, by_user=True)


@router.post("/backups/{backup_id}/restore")
def backups_restore(request: Request, backup_id: int, body: RestoreRequest) -> dict[str, Any]:
    s = svc_of(request)
    result = s.backups.request_restore(backup_id, body.confirmation)
    if body.restart:
        s.request_exit(75)  # kabuk çekirdeği yeniden başlatır; geri yükleme açılışta uygulanır
    return {**result, "restarting": body.restart}


# --- bildirimler, arama, legacy -----------------------------------------------------------------
@router.get("/notifications")
def notifications_list(request: Request, limit: int = Query(100, ge=1, le=500),
                       unread_only: bool = False) -> dict[str, Any]:
    s = svc_of(request)
    return {"items": s.notifications.list(limit=limit, unread_only=unread_only),
            "unread": s.notifications.unread_count()}


@router.post("/notifications/read")
def notifications_read(request: Request, body: NotificationsRead) -> dict[str, Any]:
    s = svc_of(request)
    return {"marked": s.notifications.mark_read(body.ids), "unread": s.notifications.unread_count()}


@router.get("/notifications/rules")
def notification_rules_list(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).notifications.rules()


@router.put("/notifications/rules/{kind}")
def notification_rules_set(request: Request, kind: str, body: NotificationRuleIn) -> dict[str, Any]:
    s = svc_of(request)
    rule = s.notifications.set_rule(kind, enabled=body.enabled, toast_enabled=body.toast_enabled)
    s.audit.record("notifications.rule", f"Bildirim kuralı güncellendi: {kind}", actor_type="user", actor="kullanici",
                   entity_type="notification_rule", entity_id=kind,
                   details={"enabled": body.enabled, "toast_enabled": body.toast_enabled})
    return rule


@router.post("/telegram/test")
def telegram_test(request: Request) -> dict[str, Any]:
    from pcc.telegram import TelegramError, send_test

    s = svc_of(request)
    try:
        send_test(s)
    except TelegramError as exc:
        return {"ok": False, "message_tr": str(exc)}
    return {"ok": True}


@router.get("/search")
def search(request: Request, q: str = Query(min_length=1, max_length=200)) -> list[dict[str, Any]]:
    from pcc.team.access import visible_projects
    s = svc_of(request)
    return s.search.search(q, allowed=visible_projects(s.db))  # Faz 42: üyesi olunmayan projeler çıkar


@router.get("/legacy/gsc")
def legacy_status(request: Request) -> dict[str, Any]:
    return svc_of(request).legacy.status()


@router.post("/legacy/gsc/snapshot", status_code=202)
def legacy_snapshot(request: Request) -> dict[str, Any]:
    job_id, created = svc_of(request).queue.enqueue("legacy.gsc_snapshot", dedupe_key="schedule:legacy.gsc_snapshot")
    return {"job_id": job_id, "created": created}


@router.get("/legacy/gsc/properties")
def legacy_properties(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).legacy.properties()
