# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GEO uç noktaları: AI tarayıcı erişimi, llms.txt, Q&A/yazar-tarih/varlık tutarlılığı, AI bot log
kaynağı + içe aktarma, AI Görünürlüğü ayarları. Gerçek Cloudflare/AI API çağrısı yoktur (bkz. pcc.geo.*)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from pcc.geo.aivisibility import AiVisibilityError
from pcc.geo.service import GeoServiceError
from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.get("/projects/{project_id}/geo/latest")
def geo_latest(request: Request, project_id: int) -> dict[str, Any]:
    result = svc_of(request).geo.latest(project_id)
    if result is None:
        return {"available": False, "reason_tr": "Henüz tarama yapılmadı"}
    return {"available": True, **result}


@router.get("/projects/{project_id}/geo/history")
def geo_history(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).geo.history(project_id)


@router.post("/projects/{project_id}/geo/scan", status_code=202)
def geo_scan(request: Request, project_id: int) -> dict[str, Any]:
    s = svc_of(request)
    job_id, created = s.queue.enqueue("geo.scan", payload={"project_id": project_id},
                                      project_id=project_id, dedupe_key=f"geo.scan:{project_id}")
    return {"job_id": job_id, "created": created}


@router.get("/projects/{project_id}/geo/log-source")
def geo_log_source_get(request: Request, project_id: int) -> dict[str, Any]:
    row = svc_of(request).geo.get_log_source(project_id)
    return row or {"source_kind": None}


@router.put("/projects/{project_id}/geo/log-source")
def geo_log_source_set(request: Request, project_id: int, body: dict[str, Any]) -> dict[str, Any]:
    try:
        return svc_of(request).geo.set_log_source(project_id, body["source_kind"], body.get("config"))
    except GeoServiceError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/projects/{project_id}/geo/log-import")
def geo_log_import(request: Request, project_id: int, body: dict[str, Any]) -> dict[str, Any]:
    try:
        return svc_of(request).geo.import_log_file(project_id, body["content"])
    except GeoServiceError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/projects/{project_id}/geo/log-summary")
def geo_log_summary(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).geo.log_summary(project_id)


@router.get("/projects/{project_id}/geo/ai-visibility")
def geo_ai_visibility_get(request: Request, project_id: int) -> dict[str, Any]:
    row = svc_of(request).geo.get_ai_visibility_config(project_id)
    return row or {"providers": [], "sample_count": 3, "budget_limit_usd": 0}


@router.put("/projects/{project_id}/geo/ai-visibility")
def geo_ai_visibility_set(request: Request, project_id: int, body: dict[str, Any]) -> dict[str, Any]:
    return svc_of(request).geo.set_ai_visibility_config(
        project_id, body.get("providers", []), int(body.get("sample_count", 3)),
        float(body.get("budget_limit_usd", 0)))


@router.post("/projects/{project_id}/geo/ai-visibility/run")
def geo_ai_visibility_run(request: Request, project_id: int) -> dict[str, Any]:
    try:
        svc_of(request).geo.run_ai_visibility(project_id)
    except AiVisibilityError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {}
