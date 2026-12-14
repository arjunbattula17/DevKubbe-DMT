# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 83: web hosting / reseller hosting bağlantıları (salt-okunur; bkz. pcc/hosting.py). Sunucuda yalnız yönetici
(`server_guard.ADMIN_ONLY`): reseller listesi başkalarının alan adlarını içerir."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from pcc.services import Services

router = APIRouter(prefix="/api/hosting")

Kind = Literal["cpanel", "whm", "plesk", "directadmin"]


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class TestIn(BaseModel):
    kind: Kind
    base_url: str = Field(min_length=3, max_length=300)
    user: str | None = Field(default=None, max_length=100)
    # Yalnız yazılır, hiçbir yanıtta dönmez.
    token: str = Field(min_length=1, max_length=500)


class AddIn(TestIn):
    name: str = Field(min_length=1, max_length=60)


class AddProjectIn(BaseModel):
    domain: str = Field(min_length=3, max_length=253)


@router.get("")
def hosting_list(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).hosting.list()


@router.post("/test")
def hosting_test(request: Request, body: TestIn) -> dict[str, Any]:
    return svc_of(request).hosting.test(body.kind, body.base_url, body.user, body.token)


@router.post("", status_code=201)
def hosting_add(request: Request, body: AddIn) -> dict[str, Any]:
    return svc_of(request).hosting.add(body.name, body.kind, body.base_url, body.user, body.token)


@router.delete("/{name}")
def hosting_remove(request: Request, name: str) -> dict[str, Any]:
    return svc_of(request).hosting.remove(name)


@router.get("/{name}/domains")
def hosting_domains(request: Request, name: str) -> dict[str, Any]:
    return svc_of(request).hosting.domains(name)


@router.post("/{name}/add-project", status_code=201)
def hosting_add_project(request: Request, name: str, body: AddProjectIn) -> dict[str, Any]:
    return svc_of(request).hosting.add_project(name, body.domain)
