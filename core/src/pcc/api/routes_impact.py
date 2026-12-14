# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Etki ölçümü uç noktaları: önce/sonra pencere, site-geneli kontrol grubu, takvim notları.
Yeni dış ağ isteği yoktur — zaten ingest edilmiş GSC verisi + görev tamamlanma tarihi üzerinde SQL."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from pcc.impact.service import ImpactError
from pcc.services import Services
from pcc.team.access import can_see

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.get("/projects/{project_id}/impact/measurable-tasks")
def measurable_tasks(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).impact.measurable_tasks(project_id)


@router.get("/impact/tasks/{task_id}/measure")
def measure_task(request: Request, task_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    row = svc.db.one("SELECT project_id FROM tasks WHERE id=?", (task_id,))
    if row is not None and not can_see(svc.db, row["project_id"]):  # Faz 42: proje üyeliği
        raise HTTPException(404, "Görev bulunamadı")
    try:
        return svc_of(request).impact.measure_task(task_id)
    except ImpactError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/projects/{project_id}/impact/calendar")
def calendar_notes(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).impact.calendar_notes(project_id)


class CalendarNoteCreate(BaseModel):
    project_id: int | None = None
    kind: str
    date_start: str
    date_end: str | None = None
    title_tr: str
    note_tr: str | None = None


@router.post("/impact/calendar")
def add_calendar_note(request: Request, body: CalendarNoteCreate) -> dict[str, Any]:
    if not can_see(svc_of(request).db, body.project_id):  # Faz 42: proje üyeliği
        raise HTTPException(404, "Proje bulunamadı ya da bu projenin üyesi değilsiniz")
    try:
        return svc_of(request).impact.add_calendar_note(
            body.project_id, kind=body.kind, date_start=body.date_start, date_end=body.date_end,
            title_tr=body.title_tr, note_tr=body.note_tr)
    except ImpactError as e:
        raise HTTPException(400, str(e)) from e
