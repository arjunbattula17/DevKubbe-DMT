# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gelen Mesajlar (Faz 59): projelerin sitelerindeki iletişim/talep formlarından gelen kayıtlar."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.inbox import model
from pcc.inbox.service import InboxError, InboxNotFound
from pcc.projects import ProjectNotFound
from pcc.services import Services

router = APIRouter(prefix="/api")

Status = Literal["yeni", "okundu", "yanitlandi", "kapandi", "spam"]


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except (InboxNotFound, ProjectNotFound) as exc:
        raise HTTPException(404, str(exc)) from exc
    except InboxError as exc:
        raise HTTPException(400, str(exc)) from exc


class StatusIn(BaseModel):
    status: Status
    # Gönderilmezse not değişmez; boş metin notu temizler.
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)


class MarkReadIn(BaseModel):
    project_id: int | None = None


class SourceIn(BaseModel):
    endpoint_url: str | None = Field(default=None, max_length=500)
    # Anahtar yalnız yazılır, hiçbir yanıtta geri dönmez; gönderilmezse mevcut anahtar korunur.
    token: str | None = Field(default=None, max_length=model.TOKEN_MAX)
    enabled: bool | None = None


class PollIn(BaseModel):
    project_id: int | None = None


@router.get("/inbox")
def inbox_overview(request: Request) -> dict[str, Any]:
    return svc_of(request).inbox.overview()


@router.get("/inbox/messages")
def inbox_messages(request: Request, project_id: int | None = None, status: str | None = None,
                   kind: str | None = None, q: str | None = None, limit: int = 100,
                   offset: int = 0) -> dict[str, Any]:
    return _run(svc_of(request).inbox.list, project_id=project_id, status=status, kind=kind,
                q=(q or "")[:200] or None, limit=limit, offset=offset)


@router.get("/inbox/messages/{message_id}")
def inbox_message(request: Request, message_id: int) -> dict[str, Any]:
    return _run(svc_of(request).inbox.get, message_id)


@router.post("/inbox/messages/{message_id}")
def inbox_message_status(request: Request, message_id: int, body: StatusIn) -> dict[str, Any]:
    sent = body.model_dump(exclude_unset=True)
    return _run(svc_of(request).inbox.set_status, message_id, body.status, note=body.note,
                set_note="note" in sent)


@router.post("/inbox/mark-read")
def inbox_mark_read(request: Request, body: MarkReadIn) -> dict[str, Any]:
    return _run(svc_of(request).inbox.mark_all_read, project_id=body.project_id)


@router.post("/inbox/sources/{project_id}")
def inbox_source(request: Request, project_id: int, body: SourceIn) -> dict[str, Any]:
    return _run(svc_of(request).inbox.connect, project_id, endpoint_url=body.endpoint_url, token=body.token,
                enabled=body.enabled)


@router.post("/inbox/sources/{project_id}/test")
def inbox_source_test(request: Request, project_id: int) -> dict[str, Any]:
    return _run(svc_of(request).inbox.test, project_id)


@router.post("/inbox/poll", status_code=202)
def inbox_poll(request: Request, body: PollIn) -> dict[str, Any]:
    svc = svc_of(request)
    if body.project_id is not None:
        project = _run(svc.inbox._project, body.project_id)
        if not svc.db.scalar("SELECT 1 FROM inbox_sources WHERE project_id=?", (body.project_id,)):
            raise HTTPException(400, "Bu proje bağlı değil")
        title = f"Gelen Mesajlar: {project['name']} şimdi çek"
    else:
        title = "Gelen Mesajlar: tüm projeleri şimdi çek"
    job_id, created = svc.queue.enqueue("inbox.poll", payload={"project_id": body.project_id},
                                        project_id=body.project_id, title_tr=title,
                                        dedupe_key=f"inbox.poll:{body.project_id or 'all'}")
    svc.audit.record("inbox.poll", title, actor_type="user", actor="kullanici", project_id=body.project_id,
                     details={"job_id": job_id})
    return {"job_id": job_id, "created": created}
