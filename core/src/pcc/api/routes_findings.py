# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgu uç noktaları: tarama tetikleme, liste/filtre, kümeler, durum geçişleri, Bugün/Genel Bakış/Kontrol
Kuyruğu, Sayfa Zekâsı v1."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from pcc.findings.model import STATUSES, InvalidTransition
from pcc.findings.service import FindingNotFound, FindingsError
from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class ScanRequest(BaseModel):
    page_ids: list[int] | None = None


class TransitionRequest(BaseModel):
    status: str = Field(..., description="Hedef bulgu durumu")
    note_tr: str | None = Field(None, max_length=2000)


@router.post("/projects/{project_id}/findings/scan")
def scan(request: Request, project_id: int, body: ScanRequest) -> dict[str, Any]:
    svc = svc_of(request)
    if svc.db.one("SELECT 1 FROM projects WHERE id=?", (project_id,)) is None:
        raise HTTPException(404, "Proje bulunamadı")
    return svc.findings.run_project(project_id, page_ids=body.page_ids, trigger="manual")


@router.get("/findings")
def list_findings(request: Request, project_id: int | None = None, status: str | None = None,
                  severity: str | None = None, rule_key: str | None = None, cluster_key: str | None = None,
                  page_id: int | None = None, page_type: str | None = None, exclude_page_type: str | None = None,
                  include_duplicates: bool = False,
                  limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    """Açık bulgular. Eşdeğeri Blog Makale kuralı aynı sayfada açık olan Genel SEO bulgusu varsayılan olarak
    listelenmez (`findings/duplicates.py`); `include_duplicates=true` ile görülür."""
    if status is not None and status not in STATUSES:
        raise HTTPException(400, "Geçersiz durum")
    return svc_of(request).findings.list(project_id=project_id, status=status, severity=severity,
                                         rule_key=rule_key, cluster_key=cluster_key, page_id=page_id,
                                         page_type=page_type, exclude_page_type=exclude_page_type,
                                         include_duplicates=include_duplicates, limit=limit)


@router.get("/findings/clusters")
def list_clusters(request: Request, project_id: int | None = None, page_type: str | None = None,
                  exclude_page_type: str | None = None, include_duplicates: bool = False) -> list[dict[str, Any]]:
    return svc_of(request).findings.clusters(project_id=project_id, page_type=page_type,
                                             exclude_page_type=exclude_page_type,
                                             include_duplicates=include_duplicates)


@router.get("/findings/summary")
def findings_summary(request: Request, project_id: int | None = None, page_type: str | None = None,
                     exclude_page_type: str | None = None, include_duplicates: bool = False) -> dict[str, Any]:
    return svc_of(request).findings.summary(project_id=project_id, page_type=page_type,
                                            exclude_page_type=exclude_page_type,
                                            include_duplicates=include_duplicates)


@router.get("/findings/{finding_id}")
def finding_detail(request: Request, finding_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).findings.detail(finding_id)
    except FindingNotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/findings/{finding_id}/transition")
def finding_transition(request: Request, finding_id: int, body: TransitionRequest) -> dict[str, Any]:
    try:
        return svc_of(request).findings.transition(finding_id, body.status, note_tr=body.note_tr)
    except FindingNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except (InvalidTransition, FindingsError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/dashboard/overview")
def overview(request: Request) -> dict[str, Any]:
    return svc_of(request).findings.overview()


@router.get("/readiness")
def readiness(request: Request, project_id: int | None = None) -> dict[str, Any]:
    return svc_of(request).findings.readiness(project_id)


@router.get("/dashboard/today")
def today(request: Request, limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    return svc_of(request).findings.today(limit=limit)


@router.get("/dashboard/queue")
def queue(request: Request) -> dict[str, Any]:
    return svc_of(request).findings.queue()


@router.get("/pages/{page_id}/intelligence")
def page_intelligence(request: Request, page_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).findings.page_intelligence(page_id)
    except FindingNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
