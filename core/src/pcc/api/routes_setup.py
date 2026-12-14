# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 83: Kurulum sayfası. Klasör seçme/inceleme/ekleme yalnız masaüstü çekirdeğinde çalışır (sunucuda Türkçe 400).
Sunucuda değiştirme yöneticiye açıktır (server_guard varsayılanı); okuma herkese."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from pcc.services import Services

router = APIRouter(prefix="/api/setup")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class FolderIn(BaseModel):
    path: str = Field(min_length=3, max_length=1000)


class AddProjectIn(FolderIn):
    name: str | None = Field(default=None, max_length=120)
    domain: str | None = Field(default=None, max_length=253)


@router.get("/status")
def status(request: Request) -> dict[str, Any]:
    return svc_of(request).setup.status()


@router.post("/pick-folder")
def pick_folder(request: Request) -> dict[str, Any]:
    return svc_of(request).setup.pick_folder()


@router.post("/inspect-folder")
def inspect_folder(request: Request, body: FolderIn) -> dict[str, Any]:
    return svc_of(request).setup.inspect_folder(body.path)


@router.post("/add-project", status_code=201)
def add_project(request: Request, body: AddProjectIn) -> dict[str, Any]:
    return svc_of(request).setup.add_project(body.path, name=body.name, domain=body.domain)
