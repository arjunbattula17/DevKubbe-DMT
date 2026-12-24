# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 83: Kurulum sayfası. Klasör seçme/inceleme/ekleme yalnız masaüstü çekirdeğinde çalışır (sunucuda Türkçe 400).
Sunucuda değiştirme yöneticiye açıktır (server_guard varsayılanı); okuma herkese.

Yapay zekâ ile kurulum (`/api/setup/assistant/*`): okuma dahil yalnız yönetici (ADMIN_ONLY). Yardımcı bu uçlara
erişmez; plan okunup doğrulanır, yalnız kullanıcının ayrı `apply` isteğiyle uygulanır (`pcc/setup_assistant.py`)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, model_validator

from pcc.services import Services
from pcc.setup_assistant import MAX_PLAN_CHARS

router = APIRouter(prefix="/api/setup")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class FolderIn(BaseModel):
    path: str = Field(min_length=3, max_length=1000)


class AddProjectIn(FolderIn):
    name: str | None = Field(default=None, max_length=120)
    domain: str | None = Field(default=None, max_length=253)


Lang = Literal["tr", "en"]


class AssistantStartIn(BaseModel):
    tool: str = Field(min_length=1, max_length=40)
    lang: Lang | None = None
    cols: int = Field(default=120, ge=20, le=500)
    rows: int = Field(default=30, ge=5, le=200)


class PlanTextIn(BaseModel):
    text: str = Field(max_length=MAX_PLAN_CHARS)


class PlanApplyIn(BaseModel):
    source: Literal["file", "text"]
    digest: str = Field(min_length=64, max_length=64)
    text: str | None = Field(default=None, max_length=MAX_PLAN_CHARS)

    @model_validator(mode="after")
    def _text_only_with_text_source(self) -> PlanApplyIn:
        if (self.source == "text") != (self.text is not None):
            raise ValueError("yapıştırılan plan için metin gerekli; dosyadaki plan için metin gönderilmez")
        return self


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


# --- yapay zekâ ile kurulum ------------------------------------------------------------------------------------
@router.get("/assistant")
def assistant_status(request: Request) -> dict[str, Any]:
    return svc_of(request).setup_assistant.status()


@router.get("/assistant/prompt")
def assistant_prompt(request: Request, lang: Annotated[Lang | None, Query()] = None) -> dict[str, Any]:
    return svc_of(request).setup_assistant.prompt(lang)


@router.post("/assistant/sessions", status_code=201)
def assistant_start(request: Request, body: AssistantStartIn) -> dict[str, Any]:
    return svc_of(request).setup_assistant.start(body.tool, lang=body.lang, cols=body.cols, rows=body.rows)


@router.get("/assistant/plan")
def assistant_plan(request: Request) -> dict[str, Any]:
    return svc_of(request).setup_assistant.read_plan()


@router.post("/assistant/plan/check")
def assistant_plan_check(request: Request, body: PlanTextIn) -> dict[str, Any]:
    return svc_of(request).setup_assistant.check_text(body.text)


@router.post("/assistant/apply")
def assistant_apply(request: Request, body: PlanApplyIn) -> dict[str, Any]:
    return svc_of(request).setup_assistant.apply(source=body.source, digest=body.digest, text=body.text)
