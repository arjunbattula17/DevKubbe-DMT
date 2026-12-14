# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Security (pasif) uç noktaları: başlık/çerez/CORS/TLS/açıkta-kalan-dosya özeti ve geçmiş.
Aktif saldırı/kaba kuvvet/yük testi yoktur (bkz. pcc.secaudit.service)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.get("/projects/{project_id}/security/latest")
def security_latest(request: Request, project_id: int) -> dict[str, Any]:
    result = svc_of(request).security.latest(project_id)
    if result is None:
        return {"available": False, "reason_tr": "Henüz tarama yapılmadı"}
    return {"available": True, **result}


@router.get("/projects/{project_id}/security/history")
def security_history(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).security.history(project_id)


@router.post("/projects/{project_id}/security/scan", status_code=202)
def security_scan(request: Request, project_id: int) -> dict[str, Any]:
    s = svc_of(request)
    job_id, created = s.queue.enqueue("security.scan", payload={"project_id": project_id},
                                      project_id=project_id, dedupe_key=f"security.scan:{project_id}")
    return {"job_id": job_id, "created": created}
