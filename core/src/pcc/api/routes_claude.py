# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Claude/Terminal entegrasyonu uç noktaları: görev paketi önizleme, onay kuyruğu, kill switch.

Bu fazda gerçek klonlama/CLI çağrısı YAPILMAZ; sadece paket üretimi (önizleme) ve onay akışı var.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.claude.fix_service import ClaudeFixError
from pcc.claude.service import AutomationDisabled, ClaudeError
from pcc.projects import ProjectNotFound
from pcc.services import Services
from pcc.tasks.service import TaskNotFound

router = APIRouter(prefix="/api/claude")


class ReviewFixRunRequest(BaseModel):
    approve: bool
    note_tr: str | None = Field(None, max_length=2000)


class RevertFixRunRequest(BaseModel):
    confirm: bool


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class CalendarRunAllRequest(BaseModel):
    project_id: int | None = None  # None = görünen tüm projeler
    waiting: bool = False  # Faz 78: yalnız "senin işin" maddelerini yeniden dene


class CalendarAutoRequest(BaseModel):
    enabled: bool | None = None
    at: str | None = Field(default=None, max_length=5)


class KillSwitchRequest(BaseModel):
    enabled: bool


class DecideApprovalRequest(BaseModel):
    decision: str = Field(..., description="approved | rejected")
    note_tr: str | None = Field(None, max_length=2000)


@router.get("/kill-switch")
def kill_switch_get(request: Request) -> dict[str, Any]:
    s = svc_of(request)
    return {"automation_kill_switch": not s.claude.automation_enabled()}


@router.put("/kill-switch")
def kill_switch_put(request: Request, body: KillSwitchRequest) -> dict[str, Any]:
    return svc_of(request).claude.set_kill_switch(body.enabled)


@router.post("/tasks/{task_id}/package")
def create_package(request: Request, task_id: int) -> dict[str, Any]:
    s = svc_of(request)
    try:
        task = s.tasks.detail(task_id)
    except TaskNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    repo_path = None
    try:
        project = s.projects.get(task["project_id"])
        repo_path = project.get("repo_path") or None
    except ProjectNotFound:
        repo_path = None
    try:
        return s.claude.create_package(task_id, repo_path=repo_path)
    except AutomationDisabled as exc:
        raise HTTPException(403, str(exc)) from exc
    except ClaudeError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/packages/{package_id}")
def get_package(request: Request, package_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).claude.get_package(package_id)
    except ClaudeError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/approvals")
def list_approvals(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).claude.list_pending()


@router.post("/approvals/{approval_id}/decide")
def decide_approval(request: Request, approval_id: int, body: DecideApprovalRequest) -> dict[str, Any]:
    s = svc_of(request)
    try:
        return s.claude.decide(approval_id, body.decision, note_tr=body.note_tr)
    except ClaudeError as exc:
        raise HTTPException(400, str(exc)) from exc


# ==== Faz 36: "Sorunu çöz" ile başlatılan Claude düzeltme çalışmaları ==========================================

@router.get("/projects/{project_id}/fix-runs")
def list_fix_runs(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).claude_fix.list_runs(project_id)


@router.get("/fix-runs/{run_id}")
def get_fix_run(request: Request, run_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).claude_fix.get_run(run_id)
    except ClaudeFixError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/projects/{project_id}/fix-runs")
def start_fix_run(request: Request, project_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).claude_fix.start(project_id)
    except ClaudeFixError as exc:
        raise HTTPException(404, str(exc)) from exc


# ==== Faz 50: Yayın Merkezi'nde başarısız deploy için "Sorunu çöz" ============================================

@router.post("/apps/{app_id}/deploy-fix-runs")
def start_deploy_fix_run(request: Request, app_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).claude_fix.start_deploy_fix(app_id)
    except ClaudeFixError as exc:
        raise HTTPException(404, str(exc)) from exc


# ==== Faz 51/51b: Kontrol Takvimi'nde "Görevi yap" ve "Zamanı gelen tüm görevleri yap" ==========================

@router.post("/calendar/run-all")
def start_calendar_run_all(request: Request, body: CalendarRunAllRequest) -> dict[str, Any]:
    return svc_of(request).claude_fix.start_calendar_all(project_id=body.project_id, waiting=body.waiting)


# Faz 98: zamanı gelen görevleri her gün kendiliğinden başlatma. Değiştirme yalnız yönetici (EDITOR_WRITE'ta yok):
# sunucuda Claude oturumları açan kişinin bilgisayarında açılır.
@router.get("/calendar/auto")
def calendar_auto(request: Request) -> dict[str, Any]:
    return svc_of(request).claude_fix.calendar_auto()


@router.post("/calendar/auto")
def set_calendar_auto(request: Request, body: CalendarAutoRequest) -> dict[str, Any]:
    try:
        return svc_of(request).claude_fix.set_calendar_auto(enabled=body.enabled, at=body.at)
    except ClaudeFixError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/calendar-items/{item_id}/fix-runs")
def start_calendar_fix_run(request: Request, item_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).claude_fix.start_calendar(item_id)
    except ClaudeFixError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/fix-runs/{run_id}/review")
def review_fix_run(request: Request, run_id: int, body: ReviewFixRunRequest) -> dict[str, Any]:
    try:
        return svc_of(request).claude_fix.review(run_id, body.approve, note_tr=body.note_tr)
    except ClaudeFixError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/fix-runs/{run_id}/revert")
def revert_fix_run(request: Request, run_id: int, body: RevertFixRunRequest) -> dict[str, Any]:
    try:
        return svc_of(request).claude_fix.revert(run_id, confirm=body.confirm)
    except ClaudeFixError as exc:
        raise HTTPException(400, str(exc)) from exc
