# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yerel repo: commit/push bekleyen projeler ve kullanıcı tetiklemeli commit + push.

Sunucu kipinde (Faz 44) depolar isteği yapan kişinin bilgisayarındadır; işlemler o kişinin ajanına gönderilir."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.localrepo import DEFAULT_MESSAGE
from pcc.services import Services

router = APIRouter(prefix="/api")


class CommitPushIn(BaseModel):
    confirm: bool = False
    message: str = Field(default=DEFAULT_MESSAGE, min_length=1, max_length=200)


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _require_confirm(body: CommitPushIn) -> None:
    if not body.confirm:
        raise HTTPException(400, "Push için açık onay gerekli (confirm=true)")


@router.get("/localrepo/pending")
def localrepo_pending(request: Request, fetch: bool = False) -> dict[str, Any]:
    return svc_of(request).localrepo.overview(fetch=fetch)


@router.post("/localrepo/{project_id}/pull")
def localrepo_pull(request: Request, project_id: int, body: CommitPushIn) -> dict[str, Any]:
    svc = svc_of(request)
    _require_confirm(body)
    return svc.localrepo.pull(project_id)


@router.post("/localrepo/pull-all")
def localrepo_pull_all(request: Request, body: CommitPushIn) -> list[dict[str, Any]]:
    svc = svc_of(request)
    _require_confirm(body)
    return svc.localrepo.pull_all()


@router.post("/localrepo/{project_id}/commit-push")
def localrepo_commit_push(request: Request, project_id: int, body: CommitPushIn) -> dict[str, Any]:
    svc = svc_of(request)
    _require_confirm(body)
    return svc.localrepo.commit_push(project_id, message=body.message)


@router.post("/localrepo/commit-push-all")
def localrepo_commit_push_all(request: Request, body: CommitPushIn) -> list[dict[str, Any]]:
    svc = svc_of(request)
    _require_confirm(body)
    return svc.localrepo.commit_push_all(message=body.message)


@router.get("/localrepo/queue")
def localrepo_queue(request: Request) -> dict[str, Any]:
    """Toplu push'un deploy sırası: sunucu başına süren push/deploy ve sıradaki projeler."""
    return {"trains": svc_of(request).deploy_queue.snapshot()}


@router.post("/localrepo/queue/cancel")
def localrepo_queue_cancel(request: Request) -> dict[str, Any]:
    return svc_of(request).deploy_queue.cancel()


class VisibilityIn(BaseModel):
    hidden: bool


class AddFolderIn(BaseModel):
    path: str = Field(min_length=3, max_length=500)
    project_id: int | None = None
    name: str | None = Field(default=None, max_length=120)


@router.post("/localrepo/{project_id}/visibility")
def localrepo_visibility(request: Request, project_id: int, body: VisibilityIn) -> dict[str, Any]:
    return svc_of(request).localrepo.set_hidden(project_id, body.hidden)


@router.post("/localrepo/add-folder")
def localrepo_add_folder(request: Request, body: AddFolderIn) -> dict[str, Any]:
    return svc_of(request).localrepo.add_folder(body.path, project_id=body.project_id, name=body.name)


@router.get("/localrepo/{project_id}/commit/{sha}")
def localrepo_commit(request: Request, project_id: int, sha: str) -> dict[str, Any]:
    return svc_of(request).localrepo.commit_detail(project_id, sha)


@router.post("/localrepo/{project_id}/unmap")
def localrepo_unmap(request: Request, project_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    if not svc.cfg.server:
        raise HTTPException(400, "Bu işlem yalnız sunucuya bağlı ekip kipinde kullanılır")
    return svc.localrepo.unmap_agent(project_id)
