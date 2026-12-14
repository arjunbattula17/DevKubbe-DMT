# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İndeksleme uç noktaları (Faz 19): bağlantılar, kota, motor eşitlemesi, URL Denetimi, onaylı gönderim partileri.

Gizli değerler (OAuth istemcisi, belirteçler, API anahtarları) yalnızca yazılır; hiçbir yanıtta geri dönmez.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from pcc.indexing.activity import activity, sites_overview
from pcc.indexing.reasons_activity import recent_activity
from pcc.indexing.reasons_service import ReasonsError
from pcc.services import Services

router = APIRouter(prefix="/api")

SITEMAP_REFRESH_PRIORITY = 50  # varsayılan 100; küçük sayı önce çalışır

Engine = Literal["google", "bing", "yandex"]


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _project(svc: Services, project_id: int) -> None:
    if svc.db.one("SELECT 1 FROM projects WHERE id=?", (project_id,)) is None:
        raise HTTPException(404, "Proje bulunamadı")


class ClientSecretBody(BaseModel):
    text: str = Field(min_length=10, max_length=20_000)


class BingKeyBody(BaseModel):
    key: str = Field(min_length=1, max_length=200)


class YandexTokenBody(BaseModel):
    token: str = Field(min_length=1, max_length=2000)


class EngineSyncBody(BaseModel):
    project_id: int | None = None
    engines: list[Engine] | None = None


class InspectBody(BaseModel):
    urls: list[str] | None = Field(None, max_length=2000)
    limit: int = Field(200, ge=1, le=2000)


class PrepareBody(BaseModel):
    engine: Engine
    project_ids: list[int] | None = None
    limit: int | None = Field(None, ge=1, le=500)


class DecideBody(BaseModel):
    approve: bool
    note_tr: str | None = Field(None, max_length=2000)


class SolveBody(BaseModel):
    reason_ids: list[int] | None = Field(None, max_length=500)


class ValidateProposeBody(BaseModel):
    reason_ids: list[int] = Field(min_length=1, max_length=500)


class ValidateDecideBody(BaseModel):
    approve: bool
    note_tr: str | None = Field(None, max_length=2000)


# --- durum ve bağlantılar -------------------------------------------------------------------------------------
@router.get("/indexing/status")
def status(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.status()


@router.get("/indexing/quota")
def quota(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.quota()


@router.post("/indexing/import/gsc-panel")
def import_gsc_panel(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.import_gsc_panel()


@router.post("/indexing/google/client-secret")
def google_client_secret(request: Request, body: ClientSecretBody) -> dict[str, Any]:
    return svc_of(request).indexing.google.set_client_secret(body.text)


@router.post("/indexing/google/login")
def google_login(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.google.start_login()


@router.post("/indexing/google/logout")
def google_logout(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.google_logout()


@router.post("/indexing/chrome/open")
def chrome_open(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.chrome_open()


@router.post("/indexing/chrome/check")
def chrome_check(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.chrome_check()


@router.post("/indexing/bing/keys")
def add_bing_key(request: Request, body: BingKeyBody) -> dict[str, Any]:
    return svc_of(request).indexing.add_bing_key(body.key)


@router.delete("/indexing/bing/keys/{label}")
def remove_bing_key(request: Request, label: str) -> dict[str, Any]:
    return svc_of(request).indexing.remove_bing_key(label)


@router.post("/indexing/yandex/token")
def set_yandex_token(request: Request, body: YandexTokenBody) -> dict[str, Any]:
    return svc_of(request).indexing.set_yandex_token(body.token)


@router.delete("/indexing/yandex/token")
def remove_yandex_token(request: Request) -> dict[str, Any]:
    return svc_of(request).indexing.remove_yandex_token()


@router.post("/indexing/engines/sync")
def engines_sync(request: Request, body: EngineSyncBody) -> dict[str, Any]:
    svc = svc_of(request)
    if body.project_id is not None:
        _project(svc, body.project_id)
    job_id, created = svc.queue.enqueue(
        "indexing.engine_sync", project_id=body.project_id,
        payload={"project_id": body.project_id, "engines": body.engines},
        dedupe_key=f"indexing.engine_sync:{body.project_id or 'hepsi'}")
    return {"job_id": job_id, "created": created}


# --- proje ----------------------------------------------------------------------------------------------------
@router.get("/projects/{project_id}/indexing")
def project_overview(request: Request, project_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    _project(svc, project_id)
    return svc.indexing.project_overview(project_id)


@router.get("/projects/{project_id}/indexing/inspections")
def inspections(request: Request, project_id: int, verdict: Literal["PASS", "NOT_PASS"] | None = None,
                q: str | None = Query(None, max_length=200),
                limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    svc = svc_of(request)
    _project(svc, project_id)
    return svc.indexing.list_inspections(project_id, verdict=verdict, q=q, limit=limit)


@router.post("/projects/{project_id}/indexing/inspect")
def inspect(request: Request, project_id: int, body: InspectBody) -> dict[str, Any]:
    svc = svc_of(request)
    _project(svc, project_id)
    if not svc.indexing.google.connected():
        raise HTTPException(400, "Google hesabı bağlı değil (İndeksleme → Bağlantılar → Google'a giriş yapın)")
    svc.indexing._require_property(project_id)
    job_id, created = svc.queue.enqueue(
        "gsc.inspect", project_id=project_id,
        payload={"project_id": project_id, "urls": body.urls, "limit": body.limit},
        dedupe_key=f"gsc.inspect:{project_id}")
    return {"job_id": job_id, "created": created}


# --- gönderim partileri ---------------------------------------------------------------------------------------
@router.post("/indexing/batches")
def prepare_batch(request: Request, body: PrepareBody) -> dict[str, Any]:
    return svc_of(request).indexing.prepare_batch(body.engine, project_ids=body.project_ids, limit=body.limit)


@router.get("/indexing/batches")
def list_batches(request: Request, engine: Engine | None = None, project_id: int | None = None,
                 limit: int = Query(50, ge=1, le=200)) -> list[dict[str, Any]]:
    return svc_of(request).indexing.list_batches(engine=engine, project_id=project_id, limit=limit)


@router.get("/indexing/batches/{batch_id}")
def get_batch(request: Request, batch_id: int) -> dict[str, Any]:
    return svc_of(request).indexing.get_batch(batch_id)


@router.post("/indexing/batches/{batch_id}/decide")
def decide_batch(request: Request, batch_id: int, body: DecideBody) -> dict[str, Any]:
    return svc_of(request).indexing.decide_batch(batch_id, body.approve, note_tr=body.note_tr)


# --- GSC dizine ekleme nedenleri (Faz 35) ----------------------------------------------------------------------
@router.get("/projects/{project_id}/indexing/reasons")
def reasons_list(request: Request, project_id: int) -> list[dict[str, Any]]:
    svc = svc_of(request)
    _project(svc, project_id)
    return svc.db.query(
        "SELECT * FROM gsc_index_reasons WHERE project_id=? ORDER BY in_report DESC, page_count DESC",
        (project_id,))


@router.get("/indexing/reasons/{reason_id}/urls")
def reason_urls(request: Request, reason_id: int, present: bool | None = None,
                limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0)) -> list[dict[str, Any]]:
    svc = svc_of(request)
    if svc.db.one("SELECT 1 FROM gsc_index_reasons WHERE id=?", (reason_id,)) is None:
        raise HTTPException(404, "Neden bulunamadı")
    where = "WHERE reason_id=?" + (" AND present=1" if present else " AND present=0" if present is False else "")
    return svc.db.query(f"SELECT * FROM gsc_index_reason_urls {where} ORDER BY id LIMIT ? OFFSET ?",  # noqa: S608
                        (reason_id, limit, offset))


@router.post("/projects/{project_id}/indexing/reasons/solve")
def reasons_solve(request: Request, project_id: int, body: SolveBody) -> dict[str, Any]:
    svc = svc_of(request)
    _project(svc, project_id)
    try:
        return svc.gsc_reasons.solve(project_id, body.reason_ids)
    except ReasonsError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/projects/{project_id}/indexing/reasons/validate")
def reasons_validate_propose(request: Request, project_id: int, body: ValidateProposeBody) -> dict[str, Any]:
    svc = svc_of(request)
    _project(svc, project_id)
    try:
        return svc.gsc_reasons.propose_validation(project_id, body.reason_ids)
    except ReasonsError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/indexing/fix-actions/{action_id}/decide")
def reasons_validate_decide(request: Request, action_id: int, body: ValidateDecideBody) -> dict[str, Any]:
    try:
        return svc_of(request).gsc_reasons.decide_validation(action_id, body.approve, note_tr=body.note_tr)
    except ReasonsError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/projects/{project_id}/indexing/fix-actions")
def reasons_fix_actions(request: Request, project_id: int,
                        limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    svc = svc_of(request)
    _project(svc, project_id)
    return svc.db.query(
        "SELECT * FROM gsc_fix_actions WHERE project_id=? ORDER BY id DESC LIMIT ?", (project_id, limit))


@router.get("/projects/{project_id}/indexing/recent-activity")
def reasons_recent_activity(request: Request, project_id: int,
                            limit: int = Query(30, ge=1, le=200)) -> dict[str, Any]:
    """Dizin sekmesi "Son işlemler" (Faz 40): rapor okuma, "Sorunu çöz", "Düzeltmeyi uygula" ve sitemap
    gönderim tıklamaları tek kronolojik listede; `last` her türün en son tıklamasını verir."""
    svc = svc_of(request)
    _project(svc, project_id)
    return recent_activity(svc, project_id, limit=limit)


@router.post("/gsc/sitemap-submissions/{submission_id}/submit")
def retry_sitemap_submission(request: Request, submission_id: int) -> dict[str, Any]:
    """Onaylanıp gönderilemeyen (hata almış) Google sitemap isteğini yeniden gönderir."""
    return svc_of(request).gsc.submit_sitemap(submission_id)


# --- Sitemap Merkezi ------------------------------------------------------------------------------------------
class SitemapSubmitBody(BaseModel):
    project_id: int | None = None          # boş = tüm siteler
    engines: list[Engine] | None = None
    force: bool = False
    urls: list[str] | None = Field(None, max_length=200)


class SitemapRefreshBody(BaseModel):
    project_id: int | None = None


@router.get("/indexing/sitemaps/overview")
def sitemaps_overview(request: Request) -> dict[str, Any]:
    return svc_of(request).sitemap_center.overview()


@router.get("/projects/{project_id}/sitemap-comparison")
def sitemap_comparison(request: Request, project_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    _project(svc, project_id)
    return svc.sitemap_center.comparison(project_id)


@router.post("/indexing/sitemaps/submit/preview")
def sitemap_submit_preview(request: Request, body: SitemapSubmitBody) -> dict[str, Any]:
    svc = svc_of(request)
    if body.project_id is not None:
        _project(svc, body.project_id)
    return svc.sitemap_center.plan([body.project_id] if body.project_id else None, body.engines, force=body.force,
                                   urls=body.urls)


@router.post("/indexing/sitemaps/submit")
def sitemap_submit(request: Request, body: SitemapSubmitBody) -> dict[str, Any]:
    svc = svc_of(request)
    if body.project_id is not None:
        _project(svc, body.project_id)
    return svc.sitemap_center.start_submit([body.project_id] if body.project_id else None, body.engines,
                                           force=body.force, urls=body.urls)


@router.get("/indexing/sitemaps/runs")
def sitemap_runs(request: Request, project_id: int | None = None,
                 limit: int = Query(20, ge=1, le=100)) -> list[dict[str, Any]]:
    return svc_of(request).sitemap_center.list_runs(project_id=project_id, limit=limit)


@router.get("/indexing/sitemaps/runs/{run_id}")
def sitemap_run(request: Request, run_id: int) -> dict[str, Any]:
    return svc_of(request).sitemap_center.get_run(run_id)


@router.post("/indexing/sitemaps/refresh")
def sitemap_refresh(request: Request, body: SitemapRefreshBody) -> dict[str, Any]:
    """Yalnızca robots.txt ve sitemap'leri yeniden okur (sayfa taramaz; tarayıcı nezaket bütçesiyle)."""
    svc = svc_of(request)
    if body.project_id is not None:
        _project(svc, body.project_id)
    # Hafif iş (yalnız robots.txt + sitemap): tarayıcıyı paylaştığı uzun sayfa kontrollerinin (ör. Blog Merkezi)
    # arkasında saatlerce beklemesin diye öne alınır; çalışan işi kesmez, sıradakilerin önüne geçer.
    job_id, created = svc.queue.enqueue(
        "crawl.sitemaps", project_id=body.project_id, payload={"project_id": body.project_id},
        dedupe_key=f"crawl.sitemaps:{body.project_id or 'hepsi'}", priority=SITEMAP_REFRESH_PRIORITY)
    if not created:
        with svc.db.tx() as c:
            c.execute("UPDATE jobs SET priority=MIN(priority, ?) WHERE id=? AND status IN ('queued','retrying')",
                      (SITEMAP_REFRESH_PRIORITY, job_id))
    svc.audit.record("indexing.sitemap_refresh", "Sitemap'leri yeniden okuma başlatıldı", actor_type="user",
                     actor="kullanici", project_id=body.project_id, risk="A")
    return {"job_id": job_id, "created": created}


# --- Etkinlik paneli ------------------------------------------------------------------------------------------
@router.get("/indexing/activity")
def indexing_activity(request: Request, project_id: int | None = None,
                      limit: int = Query(15, ge=1, le=50)) -> dict[str, Any]:
    """Şu an yapılan / sıradaki (neden beklediğiyle) / yeni biten indeksleme işleri."""
    return activity(svc_of(request), project_id=project_id, limit=limit)


@router.get("/indexing/sites")
def indexing_sites(request: Request) -> list[dict[str, Any]]:
    """Genel Bakış matrisi: proje başına dizin sayıları, açık partiler, son etkinlik."""
    return sites_overview(svc_of(request))
