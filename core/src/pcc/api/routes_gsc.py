# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console uç noktaları: senkronizasyon, fırsatlar, karşılaştırma, kota, sitemap onay akışı ve (Faz 29)
Trafik sayfası — çok motorlu özet, site ayrıntısı, kırılımlar, dizin özeti, olaylar, veri gelişleri."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from pcc.context import resolve_actor
from pcc.gsc import analysis, panel
from pcc.gsc.model import OPPORTUNITY_STATUSES
from pcc.gsc.service import GscServiceError
from pcc.services import Services

router = APIRouter(prefix="/api")

ENGINE_OR_ALL = "^(all|google|bing|yandex)$"
ENGINE_ONLY = "^(google|bing|yandex)$"
DIMENSION = "^(query|page)$"
COMPARE = "^(prev|yoy)$"


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class SyncRequest(BaseModel):
    days: int = Field(28, ge=7, le=480)


class OpportunityTransition(BaseModel):
    status: str


class SitemapSubmissionRequest(BaseModel):
    sitemap_url: str = Field(min_length=1)


class SitemapDecisionRequest(BaseModel):
    approve: bool
    note_tr: str | None = Field(None, max_length=2000)


@router.post("/projects/{project_id}/gsc/sync")
def sync(request: Request, project_id: int, body: SyncRequest) -> dict[str, Any]:
    svc = svc_of(request)
    if svc.db.one("SELECT 1 FROM projects WHERE id=?", (project_id,)) is None:
        raise HTTPException(404, "Proje bulunamadı")
    job_id, created = svc.queue.enqueue("gsc.sync", project_id=project_id, payload={"project_id": project_id,
                                        "days": body.days}, dedupe_key=f"gsc.sync:{project_id}")
    return {"job_id": job_id, "created": created}


@router.get("/projects/{project_id}/gsc/opportunities")
def opportunities(request: Request, project_id: int, status: str | None = "open",
                  kind: str | None = None, limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    if status is not None and status not in OPPORTUNITY_STATUSES:
        raise HTTPException(400, "Geçersiz durum")
    return svc_of(request).gsc.list_opportunities(project_id, status=status, kind=kind, limit=limit)


@router.post("/gsc/opportunities/{opportunity_id}/transition")
def transition_opportunity(request: Request, opportunity_id: int, body: OpportunityTransition) -> dict[str, Any]:
    return svc_of(request).gsc.transition_opportunity(opportunity_id, body.status)


@router.get("/projects/{project_id}/gsc/comparison")
def comparison(request: Request, project_id: int, days: int = Query(28, ge=7, le=480)) -> dict[str, Any]:
    return svc_of(request).gsc.comparison(project_id, days=days)


@router.get("/projects/{project_id}/gsc/quota")
def quota_status(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).gsc.quota_status(project_id)


@router.get("/projects/{project_id}/gsc/sitemap-submissions")
def sitemap_submissions(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).gsc.list_sitemap_submissions(project_id)


@router.post("/projects/{project_id}/gsc/sitemap-submissions")
def request_sitemap_submission(request: Request, project_id: int, body: SitemapSubmissionRequest) -> dict[str, Any]:
    return svc_of(request).gsc.request_sitemap_submission(project_id, body.sitemap_url)


@router.post("/gsc/sitemap-submissions/{submission_id}/decide")
def decide_sitemap_submission(request: Request, submission_id: int, body: SitemapDecisionRequest) -> dict[str, Any]:
    svc = svc_of(request)
    actor = resolve_actor("kullanici")
    try:
        return svc.gsc.decide_sitemap_submission(submission_id, body.approve, decided_by=actor,
                                                 note_tr=body.note_tr)
    except GscServiceError as exc:
        raise HTTPException(400, str(exc)) from exc


# --- Faz 29: Trafik sayfası --------------------------------------------------------------------------------------
@router.get("/gsc/panel")
def traffic_overview(request: Request, days: int = Query(28, ge=7, le=480),
                     engine: str = Query("all", pattern=ENGINE_OR_ALL)) -> dict[str, Any]:
    return panel.overview(svc_of(request), days=days, engine=engine)


@router.get("/gsc/panel/{project_id}")
def traffic_site(request: Request, project_id: int, days: int = Query(28, ge=7, le=480),
                 engine: str = Query("all", pattern=ENGINE_OR_ALL),
        compare: str = Query("prev", pattern=COMPARE)) -> dict[str, Any]:
    return panel.site_detail(svc_of(request), project_id, days=days, engine=engine, compare=compare)


@router.get("/gsc/panel/{project_id}/top")
def traffic_top(request: Request, project_id: int, dimension: str = Query("query", pattern=DIMENSION),
                days: int = Query(28, ge=7, le=480),
                engine: str = Query("all", pattern=ENGINE_OR_ALL),
        compare: str = Query("prev", pattern=COMPARE)) -> dict[str, Any]:
    return panel.top(svc_of(request), project_id, dimension=dimension, days=days, engine=engine, compare=compare)


@router.get("/gsc/panel/{project_id}/changes")
def traffic_changes(request: Request, project_id: int, dimension: str = Query("query", pattern=DIMENSION),
                    scope: str = Query("period", pattern="^(day|period)$"), days: int = Query(28, ge=7, le=480),
                    engine: str = Query("all", pattern=ENGINE_OR_ALL),
        compare: str = Query("prev", pattern=COMPARE)) -> dict[str, Any]:
    return panel.changes(svc_of(request), project_id, dimension=dimension, scope=scope, days=days, engine=engine,
                         compare=compare)


@router.get("/gsc/panel/{project_id}/cannibalization")
def traffic_cannibalization(request: Request, project_id: int,
                            days: int = Query(28, ge=7, le=480)) -> dict[str, Any]:
    return panel.cannibalization(svc_of(request), project_id, days=days)


@router.get("/gsc/panel/{project_id}/groups")
def traffic_groups(request: Request, project_id: int, days: int = Query(28, ge=7, le=480),
                   engine: str = Query("all", pattern=ENGINE_OR_ALL),
        compare: str = Query("prev", pattern=COMPARE)) -> dict[str, Any]:
    return panel.page_groups(svc_of(request), project_id, days=days, engine=engine, compare=compare)


@router.get("/gsc/panel/{project_id}/segments")
def traffic_segments(request: Request, project_id: int, days: int = Query(28, ge=7, le=480),
                     engine: str = Query("all", pattern=ENGINE_OR_ALL)) -> dict[str, Any]:
    return analysis.segments(svc_of(request), project_id, days=days, engine=engine)


@router.get("/gsc/panel/{project_id}/issues")
def traffic_issues(request: Request, project_id: int, days: int = Query(28, ge=7, le=480),
                   engine: str = Query("all", pattern=ENGINE_OR_ALL)) -> dict[str, Any]:
    return analysis.issues(svc_of(request), project_id, days=days, engine=engine)


@router.get("/gsc/panel/{project_id}/timeline")
def traffic_timeline(request: Request, project_id: int, days: int = Query(28, ge=7, le=480)) -> dict[str, Any]:
    return analysis.timeline(svc_of(request), project_id, days=days)


@router.get("/gsc/countries")
def traffic_countries(request: Request, days: int = Query(28, ge=7, le=480),
                      engine: str = Query("all", pattern=ENGINE_OR_ALL)) -> dict[str, Any]:
    from pcc.team.access import visible_projects
    svc = svc_of(request)
    return analysis.countries(svc, days=days, engine=engine, allowed=visible_projects(svc.db))


@router.get("/gsc/index")
def traffic_index(request: Request, engine: str = Query("all", pattern=ENGINE_OR_ALL)) -> dict[str, Any]:
    return panel.index_overview(svc_of(request), engine=engine)


@router.get("/gsc/events")
def traffic_events(request: Request, engine: str | None = Query(None, pattern=ENGINE_ONLY),
                   limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    return panel.events(svc_of(request), engine=engine, limit=limit)


@router.get("/gsc/arrivals")
def traffic_arrivals(request: Request, engine: str | None = Query(None, pattern=ENGINE_ONLY),
                     limit: int = Query(60, ge=1, le=500)) -> dict[str, Any]:
    return panel.arrivals(svc_of(request), engine=engine, limit=limit)


def _enqueue_all(svc: Services, jobs: list[tuple[str, dict[str, Any] | None, str, str]], action: str,
                 summary_tr: str) -> dict[str, Any]:
    out = []
    for kind, payload, dedupe_key, title in jobs:
        job_id, created = svc.queue.enqueue(kind, payload=payload, dedupe_key=dedupe_key, title_tr=title)
        out.append({"kind": kind, "job_id": job_id, "created": created})
    svc.audit.record(action, summary_tr, actor_type="user", actor="kullanici", risk="B",
                     details={"jobs": [j["job_id"] for j in out]})
    return {"jobs": out, "queued": sum(j["created"] for j in out)}


@router.post("/gsc/refresh", status_code=202)
def traffic_refresh(request: Request) -> dict[str, Any]:
    """"Verileri yenile" (gsc-panel'deki düğme): bütün projelerde Search Console tam senkronu + Bing/Yandex
    eşitlemesi. Dedupe anahtarları günlük planlarla aynıdır; zaten kuyruktaysa ikinci kez eklenmez."""
    return _enqueue_all(svc_of(request), [
        ("gsc.sync_all", None, "schedule:gsc.sync_all", "Search Console senkronizasyonu (tüm projeler, elle)"),
        ("indexing.engine_sync", None, "schedule:indexing.sync_engines_all",
         "Arama motoru eşitlemesi (tüm projeler, elle)"),
    ], "gsc.traffic_refresh", "Trafik: veriler elle yenilendi")


@router.post("/gsc/inspect-all", status_code=202)
def traffic_inspect_all(request: Request) -> dict[str, Any]:
    """"İndeks taraması" (gsc-panel `Denetle`): günlük URL Denetimini beklemeden başlatır (kalan günlük hakla).
    Elle başlatıldığı için gsc-panel hâlâ çalışıyor olsa da çalışır (bkz. inspect_all_job)."""
    return _enqueue_all(svc_of(request), [
        ("gsc.inspect_all", {"manual": True}, "schedule:gsc.inspect_all", "URL Denetimi (tüm projeler, elle)"),
    ], "gsc.traffic_inspect_all", "Trafik: URL Denetimi elle başlatıldı")


@router.post("/gsc/index-now", status_code=202)
def traffic_index_now(request: Request) -> dict[str, Any]:
    """"Eksik sayfaları dizine ekle" (gsc-panel Dizin sekmesi): günlük otomatik dizine eklemeyi şimdi çalıştırır;
    düğmeye basmak onay sayılır (otomatik onay kapalı olsa da)."""
    return _enqueue_all(svc_of(request), [
        ("indexing.auto_index", {"manual": True}, "schedule:indexing.auto_index",
         "Dizine ekleme (tüm projeler, elle)"),
    ], "gsc.traffic_index_now", "Trafik: eksik sayfaları dizine ekleme elle başlatıldı")


class GoogleReportRunBody(BaseModel):
    project_id: int | None = None


@router.post("/gsc/google-report/run", status_code=202)
def traffic_google_report_run(request: Request, body: GoogleReportRunBody | None = None) -> dict[str, Any]:
    """"Raporu şimdi oku" (site ayrıntısı): Search Console "Sayfa dizine ekleme" raporunu PCC'nin Chrome
    profiliyle, günlük planı beklemeden okur (Faz 34). `project_id` verilmezse görünen tüm projeler okunur."""
    pid = (body or GoogleReportRunBody()).project_id
    return _enqueue_all(svc_of(request), [
        ("indexing.google_report", {"manual": True, "project_ids": [pid] if pid else None},
         f"indexing.google_report:{pid or 'hepsi'}", "Search Console raporu okuma (elle)"),
    ], "gsc.traffic_google_report_run", "Trafik: Search Console raporu elle okundu")
