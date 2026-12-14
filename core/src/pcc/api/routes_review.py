# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Kuyruğu (Faz 64): tasarım/işlev bakımından incelenecek sayfalar (`pcc.review.service`)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.claude.fix_service import ClaudeFixError
from pcc.projects import ProjectNotFound
from pcc.review import model
from pcc.review.service import ReviewError, ReviewNotFound
from pcc.services import Services

router = APIRouter(prefix="/api/review")

Status = Literal["bekliyor", "inceleniyor", "tamam", "sorunlu", "atlandi"]
CellState = Literal["bekliyor", "tamam", "sorun"]
BulkAction = Literal["atla", "tamam", "bekliyor", "uitest", "inspect"]
AutoMode = Literal["kapali", "yeni", "tasarim", "onemli"]


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except (ReviewNotFound, ProjectNotFound) as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ReviewError, ClaudeFixError) as exc:
        raise HTTPException(400, str(exc)) from exc


class AddIn(BaseModel):
    project_id: int | None = None
    url: str | None = Field(default=None, max_length=2000)
    page_id: int | None = None
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)


class StatusIn(BaseModel):
    status: Status
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)


class CellsIn(BaseModel):
    cells: dict[str, CellState] = Field(min_length=1, max_length=len(model.CELL_KEYS))


class NoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)


class BulkIn(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=model.BULK_MAX)
    action: BulkAction
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)


class InspectIn(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=model.BULK_MAX)


class SettingsIn(BaseModel):
    auto_mode: AutoMode


class TemplateCompleteIn(BaseModel):
    project_id: int
    key: str = Field(min_length=2, max_length=2000)
    confirm: bool = False


@router.get("/summary")
def review_summary(request: Request) -> dict[str, Any]:
    return svc_of(request).review.summary()


@router.get("/count")
def review_count(request: Request) -> dict[str, int]:
    return svc_of(request).review.count()


@router.get("/items")
def review_items(request: Request, project_id: int | None = None, status: str | None = None,
                 source: str | None = None, page_id: int | None = None, q: str | None = None, limit: int = 500,
                 offset: int = 0) -> dict[str, Any]:
    return _run(svc_of(request).review.list, project_id=project_id, status=status, source=source or None,
                page_id=page_id, q=(q or "")[:200] or None, limit=limit, offset=offset)


@router.get("/items/{item_id}")
def review_item(request: Request, item_id: int) -> dict[str, Any]:
    return _run(svc_of(request).review.get, item_id)


@router.post("/items")
def review_add(request: Request, body: AddIn) -> dict[str, Any]:
    return _run(svc_of(request).review.add, body.project_id, url=body.url, page_id=body.page_id, note=body.note)


@router.post("/items/{item_id}/status")
def review_status(request: Request, item_id: int, body: StatusIn) -> dict[str, Any]:
    return _run(svc_of(request).review.set_status, item_id, body.status, note=body.note)


@router.post("/items/{item_id}/cells")
def review_cells(request: Request, item_id: int, body: CellsIn) -> dict[str, Any]:
    return _run(svc_of(request).review.set_cells, item_id, dict(body.cells))


@router.post("/items/{item_id}/note")
def review_note(request: Request, item_id: int, body: NoteIn) -> dict[str, Any]:
    return _run(svc_of(request).review.set_note, item_id, body.note)


@router.post("/items/{item_id}/uitest")
def review_uitest(request: Request, item_id: int) -> dict[str, Any]:
    return _run(svc_of(request).review.run_uitest, [item_id])


@router.post("/bulk")
def review_bulk(request: Request, body: BulkIn) -> dict[str, Any]:
    review = svc_of(request).review
    if body.action == "uitest":
        return _run(review.run_uitest, body.item_ids)
    if body.action == "inspect":
        return _run(review.inspect, body.item_ids)
    status = "atlandi" if body.action == "atla" else body.action
    return _run(review.bulk_status, body.item_ids, status, note=body.note)


@router.post("/inspect")
def review_inspect(request: Request, body: InspectIn) -> dict[str, Any]:
    return _run(svc_of(request).review.inspect, body.item_ids)


@router.post("/templates/complete")
def review_template_complete(request: Request, body: TemplateCompleteIn) -> dict[str, Any]:
    """Şablon grubunu tamamla (Faz 74): `confirm=false` önizleme, `confirm=true` kapatır."""
    return _run(svc_of(request).review.complete_template, body.project_id, body.key, confirm=body.confirm)


@router.get("/settings")
def review_settings(request: Request) -> dict[str, Any]:
    return svc_of(request).review.settings()


@router.post("/settings/{project_id}")
def review_set_settings(request: Request, project_id: int, body: SettingsIn) -> dict[str, Any]:
    return _run(svc_of(request).review.set_auto_mode, project_id, body.auto_mode)
