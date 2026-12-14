# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kural Motoru uç noktaları: kural kütüphanesi, öz-testler, motor durumu/dedektör kataloğu ve Kural Laboratuvarı."""

from __future__ import annotations

from typing import Any, Literal

import httpx2
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from pcc.rules import fixtures
from pcc.services import Services
from pcc.strategy.service import StrategyNotFound

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class LabRequest(BaseModel):
    source: Literal["url", "html", "fixture"]
    url: str | None = Field(None, max_length=2000)
    html: str | None = Field(None, max_length=5_000_000)
    fixture: str | None = Field(None, max_length=80)
    page_url: str | None = Field(None, max_length=2000)
    project_id: int | None = None
    page_type: str | None = Field(None, max_length=60)
    strategy_key: str | None = Field(None, max_length=60)
    strategy_version: str | None = Field(None, max_length=20)
    rule_version_id: int | None = None
    rule_text: str | None = Field(None, max_length=200_000)
    rule_format: Literal["yaml", "json"] = "yaml"
    network: bool = True


@router.get("/rules")
def rules(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).rules.library()


@router.get("/rules/{rule_key}")
def rule_detail(request: Request, rule_key: str) -> dict[str, Any]:
    return svc_of(request).rules.detail(rule_key)


@router.get("/rules/{rule_key}/drafts")
def rule_drafts(request: Request, rule_key: str) -> list[dict[str, Any]]:
    return svc_of(request).rules.drafts(rule_key)


@router.post("/rules/{rule_key}/versions/{rule_version_id}/selftest")
def rule_selftest(request: Request, rule_key: str, rule_version_id: int) -> dict[str, Any]:
    return svc_of(request).rules.selftest_version(rule_key, rule_version_id)


@router.get("/rule-engine")
def engine(request: Request) -> dict[str, Any]:
    return svc_of(request).rules.engine()


@router.post("/rule-engine/suite")
def engine_suite(request: Request) -> dict[str, Any]:
    return svc_of(request).rules.engine(refresh=True)


@router.get("/rule-engine/fixtures/{name}")
def fixture(name: str) -> dict[str, Any]:
    try:
        return {**fixtures.info(name), "html": fixtures.load(name)}
    except KeyError as exc:
        raise StrategyNotFound(str(exc)) from exc


@router.get("/rule-engine/ai/models")
def ai_models(request: Request) -> dict[str, Any]:
    """Yerel Ollama'daki modeller (Ayarlar'daki model seçimi için). Ollama yoksa kullanılabilir değil."""
    endpoint = str(svc_of(request).settings.get("rules.ai.endpoint")).rstrip("/")
    try:
        r = httpx2.get(f"{endpoint}/api/tags", timeout=3.0)
        r.raise_for_status()
        models = [{"name": m.get("name"), "size_gb": round((m.get("size") or 0) / 1e9, 1),
                   "parameters": (m.get("details") or {}).get("parameter_size")} for m in r.json().get("models", [])]
        return {"available": True, "endpoint": endpoint, "models": models}
    except Exception as exc:
        return {"available": False, "endpoint": endpoint, "models": [],
                "error": f"Ollama'ya ulaşılamadı ({type(exc).__name__})"}


@router.post("/rule-lab/run")
def lab_run(request: Request, body: LabRequest) -> dict[str, Any]:
    svc = svc_of(request)
    # Sunucuda iç ağ adresi istenirse açık hata (bağlantı ayrıca pcc.egress ile her durumda engellenir)
    return svc.lab.run(**body.model_dump(), allow_private_url=not svc.cfg.server)
