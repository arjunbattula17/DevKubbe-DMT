# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Taşıma paketi uç noktaları: yerel veriyi merkezi sunucuya aktarmak için dışa aktarma ve indirme.
İçe alma güvenlik gereği yalnızca sunucuda komut satırından yapılır (pcc-core transfer import <paket>)."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from pcc.services import Services
from pcc.transfer import TransferError, export_package, read_manifest

router = APIRouter(prefix="/api")
_NAME = re.compile(r"^pcc-tasima-[0-9-]+\.zip$")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


@router.post("/transfer/export")
def export(request: Request) -> dict[str, Any]:
    return export_package(svc_of(request))


@router.get("/transfer/exports/{name}")
def download(request: Request, name: str) -> FileResponse:
    if not _NAME.match(name):
        raise TransferError("Geçersiz paket adı")
    path = svc_of(request).paths.exports / name
    if not path.is_file():
        raise TransferError("Paket bulunamadı")
    read_manifest(path)
    return FileResponse(path, media_type="application/zip", filename=name)
