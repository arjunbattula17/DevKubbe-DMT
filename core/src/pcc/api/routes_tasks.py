# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görev uç noktaları: bulgu/küme→görev, liste/pano, geçişler, risk C onayı."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from pcc.services import Services
from pcc.tasks.model import ACTION_CHANNELS, STATUSES, ApprovalRequired, InvalidTransition
from pcc.tasks.service import TaskNotFound, TasksError
from pcc.verification.service import VerificationError

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class CreateFromFindingRequest(BaseModel):
    action_channel: str
    title_tr: str | None = Field(None, max_length=500)
    assignee: str | None = None


class CreateFromClusterRequest(BaseModel):
    project_id: int
    action_channel: str
    title_tr: str | None = Field(None, max_length=500)
    assignee: str | None = None


class TransitionRequest(BaseModel):
    status: str = Field(..., description="Hedef görev durumu")
    note_tr: str | None = Field(None, max_length=2000)


class ApproveRequest(BaseModel):
    note_tr: str = Field(..., min_length=1, max_length=2000)


def _check_channel(action_channel: str) -> None:
    if action_channel not in ACTION_CHANNELS:
        raise HTTPException(400, f"Geçersiz aksiyon kanalı: {action_channel}")


@router.get("/findings/clusters/{cluster_key}/task-preview")
def cluster_task_preview(request: Request, cluster_key: str, project_id: int) -> dict[str, Any]:
    return svc_of(request).tasks.preview_cluster(cluster_key, project_id)


@router.post("/findings/clusters/{cluster_key}/create-task")
def cluster_create_task(request: Request, cluster_key: str, body: CreateFromClusterRequest) -> dict[str, Any]:
    _check_channel(body.action_channel)
    try:
        return svc_of(request).tasks.create_from_cluster(
            cluster_key, body.project_id, action_channel=body.action_channel,
            title_tr=body.title_tr, assignee=body.assignee)
    except TasksError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/findings/{finding_id}/create-task")
def finding_create_task(request: Request, finding_id: int, body: CreateFromFindingRequest) -> dict[str, Any]:
    _check_channel(body.action_channel)
    try:
        return svc_of(request).tasks.create_from_finding(
            finding_id, action_channel=body.action_channel, title_tr=body.title_tr, assignee=body.assignee)
    except TasksError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/tasks")
def list_tasks(request: Request, project_id: int | None = None, status: str | None = None,
               category: str | None = None, severity: str | None = None, risk: str | None = None,
               action_channel: str | None = None, assignee: str | None = None, date_from: str | None = None,
               date_to: str | None = None, assignee_user_id: int | None = None, unassigned: bool = False,
               limit: int = Query(300, ge=1, le=1000)) -> list[dict[str, Any]]:
    if status is not None and status not in STATUSES:
        raise HTTPException(400, "Geçersiz durum")
    return svc_of(request).tasks.list(project_id=project_id, status=status, category=category, severity=severity,
                                      risk=risk, action_channel=action_channel, assignee=assignee,
                                      date_from=date_from, date_to=date_to, assignee_user_id=assignee_user_id,
                                      unassigned=unassigned, limit=limit)


@router.get("/tasks/board")
def task_board(request: Request, project_id: int | None = None, assignee_user_id: int | None = None,
               unassigned: bool = False) -> dict[str, Any]:
    return svc_of(request).tasks.board(project_id=project_id, assignee_user_id=assignee_user_id,
                                       unassigned=unassigned)


@router.get("/tasks/{task_id}")
def task_detail(request: Request, task_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).tasks.detail(task_id)
    except TaskNotFound as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/tasks/{task_id}/approve")
def task_approve(request: Request, task_id: int, body: ApproveRequest) -> dict[str, Any]:
    try:
        return svc_of(request).tasks.approve(task_id, note_tr=body.note_tr)
    except TaskNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except TasksError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/tasks/{task_id}/verify")
def task_verify_now(request: Request, task_id: int) -> dict[str, Any]:
    """Doğrulama Motoru'nu elle tetikler (ör. 'kanıt yok' durumunda kullanıcı 'şimdi tekrar dene' der)."""
    svc = svc_of(request)
    try:
        svc.verification.retrigger(task_id)
    except VerificationError as exc:
        raise HTTPException(404, str(exc)) from exc
    return svc.tasks.detail(task_id)


@router.post("/tasks/{task_id}/transition")
def task_transition(request: Request, task_id: int, body: TransitionRequest) -> dict[str, Any]:
    try:
        return svc_of(request).tasks.transition(task_id, body.status, note_tr=body.note_tr)
    except TaskNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except ApprovalRequired as exc:
        raise HTTPException(403, str(exc)) from exc
    except (InvalidTransition, TasksError) as exc:
        raise HTTPException(400, str(exc)) from exc
