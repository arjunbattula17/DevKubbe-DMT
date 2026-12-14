# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sitemap/İndeksleme uç noktaları: üçgenleme (dört uyumsuzluk kategorisi) ve IndexNow onay akışı.

Sitemap ağacı ve robots.txt uç noktaları Faz 4'ten beri `/api/projects/{id}/sitemaps` ve
`/api/projects/{id}/robots`'ta (bkz. pcc.api.routes_crawl); GSC sitemap gönderimi Faz 8'ten beri
`/api/projects/{id}/gsc/sitemap-submissions`'ta (bkz. pcc.api.routes_gsc). Burada yalnızca bu fazda
eklenenler var.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.context import resolve_actor
from pcc.services import Services
from pcc.sitemaps.service import SitemapsServiceError

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class IndexNowSubmissionRequest(BaseModel):
    sitemap_id: int | None = None


class IndexNowDecisionRequest(BaseModel):
    approve: bool
    note_tr: str | None = Field(None, max_length=2000)


@router.get("/projects/{project_id}/sitemap-triangulation")
def triangulation(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).sitemaps.triangulation(project_id)


@router.get("/projects/{project_id}/indexnow-submissions")
def indexnow_submissions(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).sitemaps.list_indexnow_submissions(project_id)


@router.post("/projects/{project_id}/indexnow-submissions")
def request_indexnow_submission(request: Request, project_id: int, body: IndexNowSubmissionRequest) -> dict[str, Any]:
    svc = svc_of(request)
    try:
        return svc.sitemaps.request_indexnow_submission(project_id, body.sitemap_id)
    except SitemapsServiceError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/indexnow-submissions/{submission_id}/decide")
def decide_indexnow_submission(request: Request, submission_id: int, body: IndexNowDecisionRequest) -> dict[str, Any]:
    svc = svc_of(request)
    actor = resolve_actor("kullanici")
    try:
        return svc.sitemaps.decide_indexnow_submission(submission_id, body.approve, decided_by=actor,
                                                        note_tr=body.note_tr)
    except SitemapsServiceError as exc:
        raise HTTPException(400, str(exc)) from exc
