# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Performans uç noktaları: temsilci sayfa seçimi, özet, geçmiş (gerçek PSI/CrUX çağrısı bu sürümde kapalı;
bkz. pcc.performance.client.REAL_PSI_ENABLED)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.get("/projects/{project_id}/performance/summary")
def performance_summary(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).performance.summary(project_id)


@router.get("/projects/{project_id}/performance/history")
def performance_history(request: Request, project_id: int, url: str | None = None,
                        device: str | None = None, limit: int = 200) -> dict[str, Any]:
    return svc_of(request).performance.history(project_id, url=url, device=device, limit=limit)
