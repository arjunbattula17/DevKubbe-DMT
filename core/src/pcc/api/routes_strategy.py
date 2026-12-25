# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Strateji Motoru uç noktaları: stratejiler, sürümler, fark, içe/dışa aktarma, atamalar, sayfa tipleri."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from pcc.i18n import translate
from pcc.services import Services
from pcc.strategy.pagetypes import DEFAULT_SLOTS, KNOWN_KEYS
from pcc.strategy.schema import CATEGORIES, DETECTORS, FIX_SCOPES, RISKS, SEVERITIES
from pcc.team.access import visible_projects

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class StrategyText(BaseModel):
    text: str = Field(min_length=1, max_length=500_000)
    format: Literal["yaml", "json"] = "yaml"


class NewVersion(BaseModel):
    from_version: str
    new_version: str


class AssignmentIn(BaseModel):
    strategy_key: str
    project_id: int | None = None
    page_type_key: str | None = None
    url_pattern: str | None = None
    pinned_version: str | None = None
    schedule: Literal["manual", "daily", "weekly"] = "manual"
    enabled: bool = True


class AssignmentPatch(BaseModel):
    enabled: bool | None = None
    schedule: Literal["manual", "daily", "weekly"] | None = None


class PageTypeIn(BaseModel):
    name_tr: str = Field(min_length=1, max_length=80)
    patterns: list[str] = Field(min_length=1)
    exclude: list[str] = Field(default_factory=list)
    slots: dict[str, str] = Field(default_factory=dict)
    priority: int = Field(default=100, ge=0, le=10000)


class UrlIn(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


# --- katalog -------------------------------------------------------------------------------------
@router.get("/strategy-catalog")
def catalog() -> dict[str, Any]:
    return {
        "detectors": [{"type": k, "description_tr": v[0], "phase": v[1]} for k, v in DETECTORS.items()],
        "severities": list(SEVERITIES), "risks": list(RISKS), "categories": list(CATEGORIES),
        "fix_scopes": list(FIX_SCOPES), "page_type_keys": {k: translate(v) for k, v in KNOWN_KEYS.items()},
        "default_slots": DEFAULT_SLOTS,
    }


# --- hızlı kurulum (hazır stratejileri etkinleştir + ata) ---------------------------------------
class QuickSetupBody(BaseModel):
    confirm: bool = False


@router.get("/strategy-setup")
def strategy_setup_status(request: Request) -> dict[str, Any]:
    return svc_of(request).strategies.setup_status()


@router.post("/strategy-setup")
def strategy_quick_setup(request: Request, body: QuickSetupBody) -> dict[str, Any]:
    if not body.confirm:
        raise HTTPException(400, "Hazır stratejiler tüm projelere atanacak; onaylayarak başlatın")
    svc = svc_of(request)
    if visible_projects(svc.db) is not None:  # Faz 42: tüm projeleri etkiler
        raise HTTPException(403, _GLOBAL_DENIED)
    return svc.strategies.quick_setup()


# --- stratejiler ---------------------------------------------------------------------------------
@router.get("/strategies")
def strategies(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).strategies.list()


@router.post("/strategies/validate")
def validate(request: Request, body: StrategyText) -> dict[str, Any]:
    return svc_of(request).strategies.validate_text(body.text, body.format)


@router.post("/strategies/import", status_code=201)
def import_strategy(request: Request, body: StrategyText) -> dict[str, Any]:
    return svc_of(request).strategies.import_text(body.text, body.format)


@router.get("/strategies/{key}")
def strategy(request: Request, key: str) -> dict[str, Any]:
    return svc_of(request).strategies.get(key)


@router.get("/strategies/{key}/versions/{version}")
def strategy_version(request: Request, key: str, version: str) -> dict[str, Any]:
    return svc_of(request).strategies.version(key, version)


@router.put("/strategies/{key}/versions/{version}")
def update_draft(request: Request, key: str, version: str, body: StrategyText) -> dict[str, Any]:
    return svc_of(request).strategies.update_draft(key, version, body.text, body.format)


@router.delete("/strategies/{key}/versions/{version}")
def delete_draft(request: Request, key: str, version: str) -> dict[str, Any]:
    return svc_of(request).strategies.delete_draft(key, version)


@router.post("/strategies/{key}/versions", status_code=201)
def new_version(request: Request, key: str, body: NewVersion) -> dict[str, Any]:
    return svc_of(request).strategies.new_version(key, body.from_version, body.new_version)


@router.post("/strategies/{key}/versions/{version}/activate")
def activate(request: Request, key: str, version: str) -> dict[str, Any]:
    return svc_of(request).strategies.activate(key, version)


@router.post("/strategies/{key}/versions/{version}/retire")
def retire(request: Request, key: str, version: str) -> dict[str, Any]:
    return svc_of(request).strategies.retire(key, version)


@router.post("/strategies/{key}/versions/{version}/selftest")
def selftest_preview(request: Request, key: str, version: str) -> dict[str, Any]:
    """Sürümdeki kuralların testleri (kaydedilmez) — etkinleştirmeden önce gösterilir."""
    svc = svc_of(request)
    return svc.rules.preview(svc.strategies.version(key, version)["document"])


@router.get("/strategies/{key}/export")
def export(request: Request, key: str, version: str, format: Literal["yaml", "json"] = "yaml") -> dict[str, Any]:
    return svc_of(request).strategies.export(key, version, format)


@router.get("/strategies/{key}/diff")
def diff(request: Request, key: str, from_version: str = Query(alias="from"),
         to_version: str = Query(alias="to")) -> dict[str, Any]:
    return svc_of(request).strategies.diff(key, from_version, to_version)


# --- atamalar ------------------------------------------------------------------------------------
@router.get("/strategy-assignments")
def assignments(request: Request, strategy_key: str | None = None,
                project_id: int | None = None) -> list[dict[str, Any]]:
    svc = svc_of(request)
    rows = svc.strategies.assignments(strategy_key=strategy_key, project_id=project_id)
    allowed = visible_projects(svc.db)  # Faz 42: üyesi olunmayan projelerin atamaları gösterilmez
    return rows if allowed is None else [r for r in rows if r["project_id"] is None or r["project_id"] in allowed]


_NOT_MEMBER = "Proje bulunamadı ya da bu projenin üyesi değilsiniz"
_GLOBAL_DENIED = "Tüm projelere uygulanan atamayı yalnız tüm projeleri görebilen kullanıcı değiştirebilir"


def _check_assignment_project(svc: Services, project_id: int | None) -> None:
    """Faz 42: kısıtlı kullanıcı yalnız üyesi olduğu projenin atamasını değiştirir; tüm projelere uygulanan
    (proje kimliksiz) atama görmediği projelerde bulgu üreteceği için ona kapalıdır."""
    allowed = visible_projects(svc.db)
    if allowed is None:
        return
    if project_id is None:
        raise HTTPException(403, _GLOBAL_DENIED)
    if project_id not in allowed:
        raise HTTPException(404, _NOT_MEMBER)


def _assignment_project(svc: Services, assignment_id: int) -> None:
    row = svc.db.one("SELECT project_id FROM strategy_assignments WHERE id=?", (assignment_id,))
    if row is not None:  # yoksa servis "Atama bulunamadı" der
        _check_assignment_project(svc, row["project_id"])


@router.post("/strategy-assignments", status_code=201)
def add_assignment(request: Request, body: AssignmentIn) -> dict[str, Any]:
    svc = svc_of(request)
    _check_assignment_project(svc, body.project_id)
    return svc.strategies.add_assignment(
        body.strategy_key, project_id=body.project_id, page_type_key=body.page_type_key, url_pattern=body.url_pattern,
        pinned_version=body.pinned_version, schedule=body.schedule, enabled=body.enabled)


@router.patch("/strategy-assignments/{assignment_id}")
def update_assignment(request: Request, assignment_id: int, body: AssignmentPatch) -> dict[str, Any]:
    svc = svc_of(request)
    _assignment_project(svc, assignment_id)
    return svc.strategies.update_assignment(assignment_id, enabled=body.enabled, schedule=body.schedule)


@router.delete("/strategy-assignments/{assignment_id}")
def remove_assignment(request: Request, assignment_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    _assignment_project(svc, assignment_id)
    return svc.strategies.remove_assignment(assignment_id)


@router.get("/projects/{project_id}/strategies")
def project_strategies(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).strategies.applicable(project_id)


# --- sayfa tipleri -------------------------------------------------------------------------------
@router.get("/projects/{project_id}/page-types")
def page_types(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).page_types.list(project_id)


@router.put("/projects/{project_id}/page-types/{key}")
def upsert_page_type(request: Request, project_id: int, key: str, body: PageTypeIn) -> list[dict[str, Any]]:
    return svc_of(request).page_types.upsert(
        project_id, key, name_tr=body.name_tr, match={"patterns": body.patterns, "exclude": body.exclude},
        slots=body.slots, priority=body.priority)


@router.delete("/projects/{project_id}/page-types/{key}")
def remove_page_type(request: Request, project_id: int, key: str) -> list[dict[str, Any]]:
    return svc_of(request).page_types.remove(project_id, key)


@router.post("/projects/{project_id}/page-types/classify")
def classify(request: Request, project_id: int, body: UrlIn) -> dict[str, Any]:
    return svc_of(request).page_types.classify(project_id, body.url)
