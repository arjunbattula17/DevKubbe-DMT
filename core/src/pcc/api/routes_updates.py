# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 46/52: masaüstü güncellemesi. Okuma herkese (oturumla); yükleme ve yayın yalnız yöneticiye (server_guard
varsayılanı: GET dışı istekler yöneticinin). Tauri güncelleyicisi `/tauri/...` adresini sorar."""

from __future__ import annotations

import contextlib
import errno
from typing import Any

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from pcc.services import Services
from pcc.updates import UpdateError
from pcc.updates_public import PublicUpdateError, send_to_server

router = APIRouter(prefix="/api/updates")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class PublishBody(BaseModel):
    version: str = Field(min_length=1, max_length=40)
    file: str = Field(min_length=1, max_length=160)
    signature: str = Field(min_length=1, max_length=4096)
    sha256: str = Field(min_length=64, max_length=64)
    notes: str = Field(default="", max_length=2000)


@router.get("/latest")
def latest(request: Request) -> dict[str, Any]:
    return svc_of(request).updates.latest()


@router.get("/tauri/{target}/{arch}/{current}")
def tauri_manifest(request: Request, target: str, arch: str, current: str) -> Any:
    svc = svc_of(request)
    if target != "windows" or arch != "x86_64":
        return Response(status_code=204)
    manifest = svc.updates.tauri_manifest(current, svc.cfg.public_url or str(request.base_url))
    return manifest if manifest is not None else Response(status_code=204)


@router.get("/files/{name}")
def download(request: Request, name: str) -> FileResponse:
    try:
        path = svc_of(request).updates.file_for_download(name)
    except UpdateError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


def _disk_error(exc: OSError) -> HTTPException:
    """Disk hatası Türkçe 507 olarak döner. Yakalanmazsa 500 en dış katmandan CORS başlığı olmadan çıkar ve masaüstü
    uygulaması yalnız "Failed to fetch" görür (0.7.48 gönderiminde yaşandı)."""
    if exc.errno == errno.ENOSPC:
        return HTTPException(507, "Sunucuda yer kalmadı: paket diske yazılamadı. Sunucuda yer açıp yeniden gönderin.")
    return HTTPException(507, f"Paket sunucu diskine yazılamadı: {exc.strerror or exc}")


@router.put("/upload/{name}")
async def upload(request: Request, name: str) -> dict[str, Any]:
    """Gövde ham paket baytlarıdır; diske parça parça yazılır (bellekte tutulmaz)."""
    try:
        up = svc_of(request).updates.begin_upload(name)
    except UpdateError as exc:
        raise HTTPException(400, str(exc)) from exc
    except OSError as exc:
        raise _disk_error(exc) from exc
    try:
        async for chunk in request.stream():
            if chunk:
                await anyio.to_thread.run_sync(up.write, chunk)
        return await anyio.to_thread.run_sync(up.finish)
    except UpdateError as exc:
        raise HTTPException(400, str(exc)) from exc
    except OSError as exc:
        raise _disk_error(exc) from exc
    finally:
        with contextlib.suppress(OSError):
            up.abort()


@router.post("/publish")
def publish(request: Request, body: PublishBody) -> dict[str, Any]:
    try:
        return svc_of(request).updates.publish(version=body.version, file=body.file, signature=body.signature,
                                               sha256=body.sha256, notes=body.notes)
    except UpdateError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/outbox")
def outbox(request: Request) -> dict[str, Any]:
    return svc_of(request).updates.outbox()


@router.get("/outbox/files/{name}")
def outbox_file(request: Request, name: str) -> FileResponse:
    try:
        path = svc_of(request).updates.outbox_file(name)
    except UpdateError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


# --- Faz 83: herkese açık güncelleme sunucusuna yayın (yalnız masaüstü çekirdeği; bkz. pcc/updates_public.py) ---------

class PublicConnectBody(BaseModel):
    url: str = Field(min_length=8, max_length=300)
    # Yalnız yazılır, hiçbir yanıtta dönmez.
    token: str = Field(min_length=1, max_length=300)


class PublicPublishBody(BaseModel):
    confirm: bool = False


def _public(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except PublicUpdateError as exc:
        raise HTTPException(400, str(exc)) from exc
    except UpdateError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/public")
def public_status(request: Request) -> dict[str, Any]:
    return svc_of(request).updates_public.status()


@router.put("/public")
def public_connect(request: Request, body: PublicConnectBody) -> dict[str, Any]:
    return _public(svc_of(request).updates_public.save, body.url, body.token)


@router.delete("/public")
def public_disconnect(request: Request) -> dict[str, Any]:
    return _public(svc_of(request).updates_public.clear)


class ServerSendBody(BaseModel):
    """Yalnız masaüstü çekirdeği: bağlı DevKubbe sunucusunun adresi ve oturum belirteci (saklanmaz, dönmez)."""
    server_url: str = Field(min_length=8, max_length=300)
    token: str = Field(min_length=1, max_length=512)


@router.post("/outbox/send")
def outbox_send(request: Request, body: ServerSendBody) -> dict[str, Any]:
    svc = svc_of(request)
    return _public(send_to_server, svc.updates_public, body.server_url, body.token)


@router.post("/public/publish")
def public_publish(request: Request, body: PublicPublishBody) -> dict[str, Any]:
    return _public(svc_of(request).updates_public.publish, confirm=body.confirm)
