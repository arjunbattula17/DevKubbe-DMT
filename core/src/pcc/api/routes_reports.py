# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Raporlar uç noktaları: proje bazlı CSV/JSON/Excel/PDF rapor üretimi (bkz. pcc.reports.service)."""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from pcc.reports.service import ReportsError
from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.post("/projects/{project_id}/report")
def generate_report(request: Request, project_id: int, format: str = Query(...)) -> dict[str, Any]:
    try:
        result = svc_of(request).reports.generate(project_id, format)
    except ReportsError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"content_type": result["content_type"], "filename": result["filename"],
           "data_base64": base64.b64encode(result["data"]).decode("ascii")}
