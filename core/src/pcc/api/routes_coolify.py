# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Coolify deploy takibi: sunucu (adres + token) yönetimi, anlık eşitleme ve genel görünüm. Token API'den
asla geri döndürülmez."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from pcc.coolify import CoolifyError
from pcc.services import Services

router = APIRouter(prefix="/api")


class CoolifyServerIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    base_url: str = Field(min_length=8, max_length=300)
    token: str = Field(min_length=10, max_length=500)


class CoolifyServerPatch(BaseModel):
    base_url: str | None = Field(default=None, max_length=300)
    token: str | None = Field(default=None, min_length=10, max_length=500)
    enabled: bool | None = None


class CoolifyTestIn(BaseModel):
    base_url: str = Field(min_length=8, max_length=300)
    token: str = Field(min_length=10, max_length=500)


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.get("/coolify/overview")
def coolify_overview(request: Request) -> dict[str, Any]:
    from pcc.team.access import visible_projects
    svc = svc_of(request)
    out = svc.coolify.overview()
    allowed = visible_projects(svc.db)
    if allowed is not None:  # Faz 42: yalnız görünen projelere bağlı uygulamalar
        out["apps"] = [a for a in out["apps"] if a["project_id"] in allowed]
    return out


@router.post("/coolify/test")
def coolify_test(request: Request, body: CoolifyTestIn) -> dict[str, Any]:
    return svc_of(request).coolify.test(body.base_url, body.token)


@router.post("/coolify/servers", status_code=201)
def coolify_add_server(request: Request, body: CoolifyServerIn) -> dict[str, Any]:
    return svc_of(request).coolify.add_server(body.name, body.base_url, body.token)


@router.patch("/coolify/servers/{server_id}")
def coolify_update_server(request: Request, server_id: int, body: CoolifyServerPatch) -> dict[str, Any]:
    return svc_of(request).coolify.update_server(server_id, base_url=body.base_url, token=body.token,
                                                 enabled=body.enabled)


@router.post("/coolify/sync")
def coolify_sync(request: Request) -> dict[str, Any]:
    return svc_of(request).coolify.sync()


class AppLinkIn(BaseModel):
    mode: Literal["manual", "ignored", "auto"]
    project_id: int | None = None


@router.post("/coolify/apps/{app_id}/link")
def coolify_link_app(request: Request, app_id: int, body: AppLinkIn) -> dict[str, Any]:
    return svc_of(request).coolify.link_app(app_id, mode=body.mode, project_id=body.project_id)


class RedeployIn(BaseModel):
    confirm: bool = False
    force: bool = False


@router.post("/coolify/apps/{app_id}/redeploy")
def coolify_redeploy(request: Request, app_id: int, body: RedeployIn) -> dict[str, Any]:
    """Faz 60: Coolify'da yeniden dağıtım. Dış etkili; yalnız açık onayla (confirm=true), yalnız yönetici."""
    if not body.confirm:
        raise CoolifyError("Yeniden dağıtım için onay gerekir")
    return svc_of(request).coolify.redeploy(app_id, force=body.force)


@router.post("/coolify/apps/{app_id}/create-project", status_code=201)
def coolify_create_project(request: Request, app_id: int) -> dict[str, Any]:
    return svc_of(request).coolify.create_project_from_app(app_id)
