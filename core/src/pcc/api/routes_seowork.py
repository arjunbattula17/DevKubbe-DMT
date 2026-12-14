# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""SEO Çalışmaları (Faz 56): çalışma notları ve hangi projede yapıldığının çizelgesi."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.projects import ProjectNotFound
from pcc.seowork import model
from pcc.seowork.service import SeoWorkError, SeoWorkNotFound
from pcc.services import Services

router = APIRouter(prefix="/api")

Category = Literal["backlink", "teknik", "icerik", "yapisal_veri", "hiz", "yerel", "geo", "diger"]


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except (SeoWorkNotFound, ProjectNotFound) as exc:
        raise HTTPException(404, str(exc)) from exc
    except SeoWorkError as exc:
        raise HTTPException(400, str(exc)) from exc


class WorkIn(BaseModel):
    title: str = Field(min_length=1, max_length=model.TITLE_MAX)
    category: Category = "diger"
    description: str | None = Field(default=None, max_length=model.DESCRIPTION_MAX)
    reference: str | None = Field(default=None, max_length=model.REFERENCE_MAX)


class WorkPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=model.TITLE_MAX)
    category: Category | None = None
    description: str | None = Field(default=None, max_length=model.DESCRIPTION_MAX)
    reference: str | None = Field(default=None, max_length=model.REFERENCE_MAX)


class ArchiveIn(BaseModel):
    archived: bool


class CellIn(BaseModel):
    status: Literal["yapilmadi", "planlandi", "suruyor", "yapildi", "gerekmez"]
    work_date: str | None = Field(default=None, max_length=10)
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)
    evidence: str | None = Field(default=None, max_length=model.EVIDENCE_MAX)


class LinkIn(BaseModel):
    url: str = Field(min_length=1, max_length=model.URL_MAX)
    platform: str | None = Field(default=None, max_length=model.LINK_TEXT_MAX)
    kind: Literal["yazi", "profil", "baglanti_sayfasi", "belge", "tanitim", "forum", "dizin", "diger"] = "yazi"
    title: str | None = Field(default=None, max_length=model.LINK_TEXT_MAX)
    target_url: str | None = Field(default=None, max_length=model.URL_MAX)
    anchor: str | None = Field(default=None, max_length=model.LINK_TEXT_MAX)
    rel: Literal["takipli", "takipsiz", "bilinmiyor"] = "bilinmiyor"
    status: Literal["yayinda", "dogrulandi", "sorunlu", "kaldirildi"] = "yayinda"
    published_on: str | None = Field(default=None, max_length=10)
    verified_on: str | None = Field(default=None, max_length=10)
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)


class ImportIn(BaseModel):
    text: str = Field(max_length=model.IMPORT_MAX)
    confirm: bool = False


@router.get("/seo-works")
def seo_works(request: Request, include_archived: bool = False) -> dict[str, Any]:
    return svc_of(request).seowork.board(include_archived=include_archived)


@router.post("/seo-works")
def seo_work_create(request: Request, body: WorkIn) -> dict[str, Any]:
    return _run(svc_of(request).seowork.create, body.model_dump())


@router.get("/seo-works/{work_id}")
def seo_work_detail(request: Request, work_id: int) -> dict[str, Any]:
    return _run(svc_of(request).seowork.detail, work_id)


@router.post("/seo-works/{work_id}")
def seo_work_update(request: Request, work_id: int, body: WorkPatch) -> dict[str, Any]:
    # Yalnız gönderilen alanlar değişir; boş metin alanı temizler (title boş olamaz).
    return _run(svc_of(request).seowork.update, work_id, body.model_dump(exclude_unset=True))


@router.post("/seo-works/{work_id}/archive")
def seo_work_archive(request: Request, work_id: int, body: ArchiveIn) -> dict[str, Any]:
    return _run(svc_of(request).seowork.set_archived, work_id, body.archived)


@router.post("/seo-works/{work_id}/projects/{project_id}")
def seo_work_cell(request: Request, work_id: int, project_id: int, body: CellIn) -> dict[str, Any]:
    return _run(svc_of(request).seowork.set_cell, work_id, project_id, body.model_dump())


@router.post("/seo-works/{work_id}/projects/{project_id}/links")
def seo_work_link_add(request: Request, work_id: int, project_id: int, body: LinkIn) -> dict[str, Any]:
    return _run(svc_of(request).seowork.add_link, work_id, project_id, body.model_dump())


@router.post("/seo-works/{work_id}/links/{link_id}")
def seo_work_link_update(request: Request, work_id: int, link_id: int, body: LinkIn) -> dict[str, Any]:
    # Yayın yeri silinmez (kural 2): kalkan bağlantı "kaldırıldı" durumuna alınır.
    return _run(svc_of(request).seowork.update_link, work_id, link_id, body.model_dump())


@router.post("/seo-works/{work_id}/projects/{project_id}/links/import")
def seo_work_link_import(request: Request, work_id: int, project_id: int, body: ImportIn) -> dict[str, Any]:
    return _run(svc_of(request).seowork.import_links, work_id, project_id, body.text, confirm=body.confirm)


@router.get("/projects/{project_id}/seo-works")
def project_seo_works(request: Request, project_id: int) -> list[dict[str, Any]]:
    return _run(svc_of(request).seowork.for_project, project_id)
