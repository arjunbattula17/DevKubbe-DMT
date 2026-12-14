# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tüm projeler özeti uç noktaları (Görseller, GEO, Performans, Güvenlik, UI Testleri; bkz. pcc.overview)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from pcc import overview
from pcc.images.jobs import MANUAL_LIMIT
from pcc.services import Services

router = APIRouter(prefix="/api")

# Tüm projeler için elle başlatılabilen taramalar: alan → (iş türü, iş başlığı). Hepsi salt-okunur GET'tir.
SCANS: dict[str, tuple[str, str]] = {
    "images": ("images.fetch", "Görsel indirme (tüm projeler, elle)"),
    "geo": ("geo.scan", "GEO taraması (tüm projeler, elle)"),
    "security": ("security.scan", "Güvenlik taraması (tüm projeler, elle)"),
    "uitest": ("uitest.run", "UI testleri (tüm projeler, elle)"),
}


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.get("/overview/{area}")
def overview_area(request: Request, area: str) -> dict[str, Any]:
    builder = overview.BUILDERS.get(area)
    if builder is None:
        raise HTTPException(404, f"Bilinmeyen özet: {area}")
    return builder(svc_of(request))


class ScanAllBody(BaseModel):
    confirm: bool = False


@router.post("/overview/{area}/scan", status_code=202)
def overview_scan_all(request: Request, area: str, body: ScanAllBody) -> dict[str, Any]:
    """Tüm aktif projeler için taramayı kuyruğa ekler. Sitelere istek gönderdiği için onay ister."""
    if area not in SCANS:
        raise HTTPException(404, f"Bu özet için toplu tarama yok: {area}")
    if not body.confirm:
        raise HTTPException(400, "Tüm sitelere istek gönderilecek; onaylayarak başlatın")
    svc = svc_of(request)
    kind, title = SCANS[area]
    if not svc.registry.has(kind):
        raise HTTPException(400, "Bu tarama bu kipte çalışmaz")
    jobs = []
    for p in svc.db.query("SELECT id, name FROM projects WHERE status='active' ORDER BY id"):
        payload: dict[str, Any] = {"project_id": p["id"]}
        if kind == "images.fetch":
            payload["limit"] = MANUAL_LIMIT
        job_id, created = svc.queue.enqueue(kind, payload=payload, project_id=p["id"],
                                            dedupe_key=f"{kind}:{p['id']}", title_tr=f"{p['name']}: {title}")
        jobs.append({"project_id": p["id"], "job_id": job_id, "created": created})
    svc.audit.record(f"overview.{area}.scan_all", f"{title}: {len(jobs)} proje", actor_type="user",
                     actor="kullanici", risk="B", details={"jobs": [j["job_id"] for j in jobs]})
    return {"jobs": jobs, "queued": sum(j["created"] for j in jobs)}
