# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI Testleri uç noktaları: yapılandırma, çalıştırma geçmişi, ekran görüntüsü (çalıştırma iş kuyruğundadır:
`uitest.run`; gerçek tarayıcı kurulu Edge/Chrome, bkz. pcc.uitest.browser)."""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from pcc.services import Services
from pcc.uitest.coverage import UiCoverageError
from pcc.uitest.service import UiTestServiceError

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class UiTestConfigBody(BaseModel):
    dark_mode_method: str
    dark_mode_selector: str | None = None
    devices: list[str] | None = None


@router.get("/projects/{project_id}/uitest/config")
def uitest_get_config(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).uitest.get_config(project_id)


@router.put("/projects/{project_id}/uitest/config")
def uitest_set_config(request: Request, project_id: int, body: UiTestConfigBody) -> dict[str, Any]:
    try:
        return svc_of(request).uitest.set_config(
            project_id, dark_mode_method=body.dark_mode_method,
            dark_mode_selector=body.dark_mode_selector, devices=body.devices)
    except UiTestServiceError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/projects/{project_id}/uitest/latest")
def uitest_latest(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).uitest.latest(project_id)


@router.get("/projects/{project_id}/uitest/runs")
def uitest_list_runs(request: Request, project_id: int, limit: int = 20) -> dict[str, Any]:
    return svc_of(request).uitest.list_runs(project_id, limit=limit)


@router.get("/projects/{project_id}/uitest/results/{result_id}/screenshot")
def uitest_screenshot(request: Request, project_id: int, result_id: int) -> dict[str, Any]:
    """JSON içinde base64 (istemci yalnız yetkili JSON isteği yapar; bkz. görsel önizlemesi)."""
    data = svc_of(request).uitest.screenshot(project_id, result_id)
    if data is None:
        raise HTTPException(404, "Bu sonucun ekran görüntüsü yok")
    return {"content_type": "image/jpeg", "data_base64": base64.b64encode(data).decode("ascii")}


@router.get("/projects/{project_id}/uitest/runs/{run_id}")
def uitest_run_results(request: Request, project_id: int, run_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).uitest.run_results(project_id, run_id)
    except UiTestServiceError as exc:
        raise HTTPException(404, str(exc)) from exc


# --- UI kapsamı (Faz 28) --------------------------------------------------------------------------------------
class UiCoverageApproveBody(BaseModel):
    urls: list[str]
    note: str | None = None
    accept_issues: bool = False


class UiCoverageUrlsBody(BaseModel):
    urls: list[str]


class ConfirmBody(BaseModel):
    confirm: bool = False


@router.get("/projects/{project_id}/uitest/coverage")
def uitest_coverage_summary(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).uicoverage.summary(project_id)


@router.get("/projects/{project_id}/uitest/coverage/pages")
def uitest_coverage_pages(request: Request, project_id: int, state: str | None = None, q: str | None = None,
                          limit: int = 50, offset: int = 0) -> dict[str, Any]:
    return svc_of(request).uicoverage.pages(project_id, state=state, q=q, limit=limit, offset=offset)


@router.get("/projects/{project_id}/uitest/coverage/events")
def uitest_coverage_events(request: Request, project_id: int, url: str | None = None) -> dict[str, Any]:
    return {"events": svc_of(request).uicoverage.events(project_id, url)}


@router.post("/projects/{project_id}/uitest/coverage/approve")
def uitest_coverage_approve(request: Request, project_id: int, body: UiCoverageApproveBody) -> dict[str, Any]:
    try:
        return svc_of(request).uicoverage.approve(project_id, body.urls, body.note, accept_issues=body.accept_issues)
    except UiCoverageError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/projects/{project_id}/uitest/coverage/unapprove")
def uitest_coverage_unapprove(request: Request, project_id: int, body: UiCoverageUrlsBody) -> dict[str, Any]:
    try:
        return svc_of(request).uicoverage.unapprove(project_id, body.urls)
    except UiCoverageError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/projects/{project_id}/uitest/coverage/retest")
def uitest_coverage_retest(request: Request, project_id: int, body: UiCoverageUrlsBody) -> dict[str, Any]:
    svc = svc_of(request)
    svc.projects.get(project_id)
    if not body.urls:
        raise HTTPException(400, "Adres yok")
    job_id, _ = svc.queue.enqueue("uitest.run", project_id=project_id,
                                  payload={"project_id": project_id, "urls": body.urls},
                                  title_tr=f"UI testi: {len(body.urls)} sayfa")
    return {"job_id": job_id}


@router.post("/projects/{project_id}/uitest/coverage/run")
def uitest_coverage_run(request: Request, project_id: int, body: ConfirmBody) -> dict[str, Any]:
    if not body.confirm:
        raise HTTPException(400, "Onay gerekli")
    svc = svc_of(request)
    svc.projects.get(project_id)
    job_id, _ = svc.queue.enqueue("uitest.coverage", project_id=project_id, payload={"project_id": project_id},
                                  dedupe_key=f"uitest.coverage:{project_id}", title_tr="UI kapsamını çıkar")
    return {"job_id": job_id}
