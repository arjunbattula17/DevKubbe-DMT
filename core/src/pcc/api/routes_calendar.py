# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Takvimi: proje dosyalarındaki (.claude/takvim.json) ve PCC'de eklenen ileri tarihli işler."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.agenda.service import AgendaError
from pcc.services import Services
from pcc.team.access import can_see

router = APIRouter(prefix="/api")
NOT_MEMBER = "Proje bulunamadı ya da bu projenin üyesi değilsiniz"


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except AgendaError as exc:
        raise HTTPException(400, str(exc)) from exc


class ItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    kind: Literal["olcum", "uygulama", "kontrol", "hatirlatma"] = "kontrol"
    project_id: int | None = None
    due_date: str | None = None
    deadline: str | None = None
    condition: str | None = Field(default=None, max_length=2000)


class StatusIn(BaseModel):
    status: Literal["yapildi", "iptal", "bekliyor"]
    note: str | None = Field(default=None, max_length=2000)


class ModeIn(BaseModel):
    mode: Literal["kod", "kontrol", "panel", "yok"] | None = None  # None = tahmine dön


class PostponeIn(BaseModel):
    due_date: str
    note: str | None = Field(default=None, max_length=2000)


@router.get("/calendar/items")
def calendar_items(request: Request, project_id: int | None = None,
                   status: Literal["all", "open", "closed"] = "all", date_from: str | None = None,
                   date_to: str | None = None) -> dict[str, Any]:
    return svc_of(request).agenda.list(project_id=project_id, status=status, date_from=date_from, date_to=date_to)


@router.get("/calendar/summary")
def calendar_summary(request: Request) -> dict[str, Any]:
    return svc_of(request).agenda.summary()


@router.post("/calendar/items")
def calendar_create(request: Request, body: ItemIn) -> dict[str, Any]:
    svc = svc_of(request)
    if not can_see(svc.db, body.project_id):  # Faz 42: proje üyeliği
        raise HTTPException(404, NOT_MEMBER)
    return _run(svc.agenda.create, body.model_dump())


@router.post("/calendar/items/{item_id}/status")
def calendar_status(request: Request, item_id: int, body: StatusIn) -> dict[str, Any]:
    return _run(svc_of(request).agenda.set_status, item_id, body.status, note=body.note)


@router.post("/calendar/items/{item_id}/postpone")
def calendar_postpone(request: Request, item_id: int, body: PostponeIn) -> dict[str, Any]:
    return _run(svc_of(request).agenda.postpone, item_id, body.due_date, note=body.note)


@router.post("/calendar/items/{item_id}/mode")
def calendar_mode(request: Request, item_id: int, body: ModeIn) -> dict[str, Any]:
    return _run(svc_of(request).agenda.set_mode, item_id, body.mode)


@router.post("/calendar/rescan")
def calendar_rescan(request: Request) -> dict[str, Any]:
    # Sunucuda dosyalar GitHub ana dalının kopyasından okunur (Faz 43); kopya git izlemesiyle güncellenir.
    svc = svc_of(request)
    res = svc.agenda.sync_all()
    res["claude_results"] = svc.agenda.apply_recent_claude_runs()  # Faz 77: 15 dk'lık taramayı beklemesin
    res["reminders"] = svc.agenda.remind()
    svc.audit.record("calendar.rescan", f"Kontrol takvimi yeniden tarandı ({res['projects']} proje,"
                     f" {res['items']} madde)", actor_type="user", actor="kullanici", details=res)
    return res
