# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ekip iş akışı uç noktaları (Faz 42): üyeler, etkinlik akışı, atama/üstlenme, yorumlar, proje üyeliği."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from pcc.services import Services
from pcc.team.service import TeamError

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except TeamError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


class AssignRequest(BaseModel):
    user_id: int | None = None


class ClaimRequest(BaseModel):
    force: bool = False


class CommentRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=5000)


class ProjectAccessRequest(BaseModel):
    all_projects: bool
    project_ids: list[int] = Field(default_factory=list, max_length=500)


@router.get("/team/members")
def team_members(request: Request, project_id: int | None = None) -> list[dict[str, Any]]:
    return svc_of(request).team.members(project_id)


@router.get("/team/activity")
def team_activity(request: Request, project_id: int | None = None, actor: str | None = Query(None, max_length=80),
                  include_system: bool = False, before_id: int | None = None,
                  limit: int = Query(100, ge=1, le=300)) -> dict[str, Any]:
    return svc_of(request).team.activity(project_id=project_id, actor=actor, include_system=include_system,
                                         before_id=before_id, limit=limit)


@router.post("/tasks/{task_id}/assign")
def task_assign(request: Request, task_id: int, body: AssignRequest) -> dict[str, Any]:
    return _run(svc_of(request).team.assign, task_id, body.user_id)


@router.post("/tasks/{task_id}/claim")
def task_claim(request: Request, task_id: int, body: ClaimRequest) -> dict[str, Any]:
    return _run(svc_of(request).team.claim, task_id, force=body.force)


@router.post("/tasks/{task_id}/release")
def task_release(request: Request, task_id: int) -> dict[str, Any]:
    return _run(svc_of(request).team.release, task_id)


@router.get("/tasks/{task_id}/comments")
def task_comments(request: Request, task_id: int) -> list[dict[str, Any]]:
    return _run(svc_of(request).team.comments, task_id)


@router.post("/tasks/{task_id}/comments", status_code=201)
def task_comment_add(request: Request, task_id: int, body: CommentRequest) -> dict[str, Any]:
    return _run(svc_of(request).team.add_comment, task_id, body.body)


@router.patch("/task-comments/{comment_id}")
def task_comment_edit(request: Request, comment_id: int, body: CommentRequest) -> dict[str, Any]:
    return _run(svc_of(request).team.edit_comment, comment_id, body.body)


@router.delete("/task-comments/{comment_id}")
def task_comment_delete(request: Request, comment_id: int) -> dict[str, Any]:
    return _run(svc_of(request).team.delete_comment, comment_id)


@router.get("/users/{user_id}/projects")
def user_projects(request: Request, user_id: int) -> dict[str, Any]:
    return _run(svc_of(request).team.project_access, user_id)


@router.put("/users/{user_id}/projects")
def user_projects_set(request: Request, user_id: int, body: ProjectAccessRequest) -> dict[str, Any]:
    return _run(svc_of(request).team.set_project_access, user_id, all_projects=body.all_projects,
                project_ids=body.project_ids)
