# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görsel Merkezi uç noktaları: envanter, filtreler ve yerel önizleme (indirme gerçek ama yalnızca
izlenen projenin kendi herkese açık görsellerine; bkz. pcc.images.service)."""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from pcc.images.jobs import MANUAL_LIMIT
from pcc.images.service import ImagesServiceError
from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.get("/projects/{project_id}/images/summary")
def images_summary(request: Request, project_id: int) -> dict[str, Any]:
    return svc_of(request).images.summary(project_id)


@router.post("/projects/{project_id}/images/fetch", status_code=202)
def images_fetch(request: Request, project_id: int) -> dict[str, Any]:
    """Projenin görsellerini şimdi indirir (elle). Yalnızca projenin kendi herkese açık görselleri, tarama
    bütçesiyle (sunucu başına 2 eşzamanlı istek, en az 1 sn aralık)."""
    svc = svc_of(request)
    p = svc.db.one("SELECT id, name FROM projects WHERE id=? AND status!='archived'", (project_id,))
    if p is None:
        raise HTTPException(404, "Proje bulunamadı")
    job_id, created = svc.queue.enqueue("images.fetch", payload={"project_id": project_id, "limit": MANUAL_LIMIT},
                                        project_id=project_id, dedupe_key=f"images.fetch:{project_id}",
                                        title_tr=f"{p['name']}: Görsel indirme (elle)")
    svc.audit.record("images.fetch", f"{p['name']}: görsel indirme başlatıldı", actor_type="user", actor="kullanici",
                     project_id=project_id, risk="B", details={"job_id": job_id, "created": created})
    return {"job_id": job_id, "created": created}


@router.get("/projects/{project_id}/images")
def images_list(request: Request, project_id: int, filter: str | None = None, limit: int = 100) -> dict[str, Any]:
    try:
        return svc_of(request).images.list(project_id, filter_kind=filter, limit=limit)
    except ImagesServiceError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/projects/{project_id}/images/{image_id}/preview")
def image_preview(request: Request, project_id: int, image_id: int) -> dict[str, Any]:
    """JSON içinde base64: istemci yalnızca JSON API istemcisi kullanır (yetkili istek başlığı gerekir,
    çıplak <img src> ile çalışmaz — bkz. apps/desktop/src/api/client.ts)."""
    svc = svc_of(request)
    data = svc.images.preview_bytes(project_id, image_id)
    if data is None:
        raise HTTPException(404, "Önizleme yok (henüz indirilmedi ya da büyük boyut nedeniyle saklanmadı)")
    row = svc.db.one("SELECT format FROM images WHERE id=? AND project_id=?", (image_id, project_id))
    fmt = (row or {}).get("format") or "octet-stream"
    return {"content_type": f"image/{fmt}" if fmt != "octet-stream" else "application/octet-stream",
           "data_base64": base64.b64encode(data).decode("ascii")}
