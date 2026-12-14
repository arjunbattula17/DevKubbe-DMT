# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80 — Büyüme Deneyleri uç noktaları (Trafik > Büyüme Deneyleri). Okuma herkese; değiştirme yalnız yöneticiye
(Claude oturumu açar ve proje deposuna yazar — `server_guard.py` EDITOR_WRITE'a eklenmez)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.claude.fix_service import ClaudeFixError
from pcc.growth.service import GrowthError
from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except (GrowthError, ClaudeFixError) as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/growth/overview")
def overview(request: Request, project_id: int | None = None) -> dict[str, Any]:
    return _run(svc_of(request).growth.overview, project_id)


@router.get("/growth/experiments")
def experiments(request: Request, project_id: int | None = None) -> list[dict[str, Any]]:
    return _run(svc_of(request).growth.list_experiments, project_id)


@router.get("/growth/experiments/{experiment_id}")
def experiment(request: Request, experiment_id: int) -> dict[str, Any]:
    try:
        return svc_of(request).growth.get(experiment_id)
    except GrowthError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/projects/{project_id}/growth/candidates")
def candidates(request: Request, project_id: int) -> dict[str, Any]:
    return _run(svc_of(request).growth.candidates, project_id)


@router.get("/projects/{project_id}/growth/settings")
def settings(request: Request, project_id: int) -> dict[str, Any]:
    return _run(svc_of(request).growth.settings, project_id)


class SettingsBody(BaseModel):
    autopilot: bool | None = None
    max_active: int | None = Field(default=None, ge=1, le=20)
    actions: list[str] | None = Field(default=None, max_length=5)


@router.post("/projects/{project_id}/growth/settings")
def update_settings(request: Request, project_id: int, body: SettingsBody) -> dict[str, Any]:
    return _run(svc_of(request).growth.update_settings, project_id, autopilot=body.autopilot,
                max_active=body.max_active, actions=body.actions)


@router.get("/growth/settings")
def all_settings(request: Request) -> list[dict[str, Any]]:
    return _run(svc_of(request).growth.all_settings)


class BulkBody(BaseModel):
    autopilot: bool
    project_ids: list[int] | None = Field(default=None, max_length=200)


@router.post("/growth/settings/bulk")
def bulk_settings(request: Request, body: BulkBody) -> list[dict[str, Any]]:
    return _run(svc_of(request).growth.bulk_autopilot, body.autopilot, project_ids=body.project_ids)


class StartBody(BaseModel):
    page_key: str = Field(min_length=1, max_length=500)
    action: str = Field(min_length=1, max_length=20)
    agent_id: int | None = None


@router.post("/projects/{project_id}/growth/experiments")
def start(request: Request, project_id: int, body: StartBody) -> dict[str, Any]:
    return _run(svc_of(request).growth.start, project_id, body.page_key, body.action, agent_id=body.agent_id)


class NoteBody(BaseModel):
    note_tr: str | None = Field(default=None, max_length=1000)


class LiveBody(BaseModel):
    live_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class RevertBody(BaseModel):
    use_claude: bool = False


@router.post("/growth/experiments/{experiment_id}/approve")
def approve(request: Request, experiment_id: int) -> dict[str, Any]:
    return _run(svc_of(request).growth.approve, experiment_id)


@router.post("/growth/experiments/{experiment_id}/reject")
def reject(request: Request, experiment_id: int, body: NoteBody) -> dict[str, Any]:
    return _run(svc_of(request).growth.reject, experiment_id, note_tr=body.note_tr)


@router.post("/growth/experiments/{experiment_id}/cancel")
def cancel(request: Request, experiment_id: int) -> dict[str, Any]:
    return _run(svc_of(request).growth.cancel, experiment_id)


@router.post("/growth/experiments/{experiment_id}/live")
def mark_live(request: Request, experiment_id: int, body: LiveBody) -> dict[str, Any]:
    return _run(svc_of(request).growth.mark_live, experiment_id, live_date=body.live_date)


@router.post("/growth/experiments/{experiment_id}/close")
def close(request: Request, experiment_id: int) -> dict[str, Any]:
    return _run(svc_of(request).growth.close, experiment_id)


@router.post("/growth/experiments/{experiment_id}/revert")
def revert(request: Request, experiment_id: int, body: RevertBody) -> dict[str, Any]:
    return _run(svc_of(request).growth.request_revert, experiment_id, use_claude=body.use_claude)


@router.post("/growth/cycle")
def run_cycle(request: Request) -> dict[str, Any]:
    svc = svc_of(request)
    job_id, created = svc.queue.enqueue("growth.cycle", payload={}, dedupe_key="growth.cycle",
                                        title_tr="Büyüme Deneyleri: günlük tur")
    svc.audit.record("growth.cycle", "Büyüme Deneyleri turu elle başlatıldı", actor_type="user", actor="kullanici",
                     details={"job_id": job_id})
    return {"job_id": job_id, "created": created}
