# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Terminal (yalnız masaüstü çekirdeği): oturumlar, araç kataloğu ve canlı çıktı akışı (SSE).
Sunucuda her uç nokta Türkçe 400 döner ve `server_guard` yalnız yöneticiye açar."""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from pcc.services import Services
from pcc.terminal.service import TerminalError
from pcc.terminal.speech import MAX_AUDIO_BYTES, MAX_SECONDS

router = APIRouter(prefix="/api/terminal")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


class OpenIn(BaseModel):
    tool: str = Field(min_length=1, max_length=120)
    project_id: int | None = None
    cwd: str | None = Field(default=None, max_length=1000)
    title: str | None = Field(default=None, max_length=60)
    cols: int = Field(default=120, ge=10, le=500)
    rows: int = Field(default=30, ge=3, le=200)


class InputIn(BaseModel):
    data: str = Field(max_length=300_000)


class ResizeIn(BaseModel):
    cols: int = Field(ge=10, le=500)
    rows: int = Field(ge=3, le=200)


class RenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=60)


class AgentIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    command: str = Field(min_length=1, max_length=400)


@router.get("/tools")
def tools(request: Request) -> dict[str, Any]:
    return svc_of(request).terminal.tools()


@router.post("/agents", status_code=201)
def add_agent(request: Request, body: AgentIn) -> dict[str, Any]:
    return svc_of(request).terminal.add_agent(body.label, body.command)


@router.delete("/agents/{label}")
def remove_agent(request: Request, label: str) -> dict[str, Any]:
    return svc_of(request).terminal.remove_agent(label)


@router.get("/sessions")
def sessions(request: Request) -> dict[str, Any]:
    return {"sessions": svc_of(request).terminal.list()}


@router.post("/sessions", status_code=201)
def open_session(request: Request, body: OpenIn) -> dict[str, Any]:
    return svc_of(request).terminal.open(body.tool, project_id=body.project_id, cwd=body.cwd, title=body.title,
                                         cols=body.cols, rows=body.rows)


@router.get("/sessions/{session_id}")
def get_session(request: Request, session_id: str) -> dict[str, Any]:
    return svc_of(request).terminal.get(session_id)


@router.patch("/sessions/{session_id}")
def rename_session(request: Request, session_id: str, body: RenameIn) -> dict[str, Any]:
    return svc_of(request).terminal.rename(session_id, body.title)


@router.delete("/sessions/{session_id}")
def close_session(request: Request, session_id: str, remove: bool = False) -> dict[str, Any]:
    return svc_of(request).terminal.close(session_id, remove=remove)


@router.post("/sessions/{session_id}/input")
def send_input(request: Request, session_id: str, body: InputIn) -> dict[str, Any]:
    svc_of(request).terminal.send(session_id, body.data)
    return {"ok": True}


@router.post("/sessions/{session_id}/resize")
def resize(request: Request, session_id: str, body: ResizeIn) -> dict[str, Any]:
    svc_of(request).terminal.resize(session_id, body.cols, body.rows)
    return {"ok": True}


@router.post("/sessions/{session_id}/restart", status_code=201)
def restart(request: Request, session_id: str) -> dict[str, Any]:
    return svc_of(request).terminal.restart(session_id)


@router.get("/sessions/{session_id}/stream")
async def stream(request: Request, session_id: str, offset: int = Query(default=0, ge=0)) -> StreamingResponse:
    """Çıktı akışı: `data: {"o": konum, "d": base64}`; ilk parça istenen konumdan farklı başlarsa (tampon döndü)
    `"r": true` gelir ve arayüz ekranı temizleyip baştan yazar. Süreç bitip çıktı tükenince `event: exit`."""
    terminal = svc_of(request).terminal
    s = terminal.session(session_id)

    async def gen():
        ev = terminal.subscribe(s)
        pos, first = offset, True
        try:
            yield "retry: 2000\n\n"
            while not await request.is_disconnected():
                ev.clear()
                data, start, nxt = s.read_from(pos)
                if data:
                    payload: dict[str, Any] = {"o": start, "d": base64.b64encode(data).decode("ascii")}
                    if first and start != pos:
                        payload["r"] = True
                    first = False
                    pos = nxt
                    yield f"data: {json.dumps(payload)}\n\n"
                    continue
                first = False
                if s.state == "exited" and pos >= s.total:
                    yield f"event: exit\ndata: {json.dumps({'exit_code': s.exit_code})}\n\n"
                    return
                try:
                    await asyncio.wait_for(ev.wait(), timeout=15)
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            terminal.unsubscribe(s, ev)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


# --- sesle yazma (yerel Whisper) ---------------------------------------------------------------------------------
class SpeechInstallIn(BaseModel):
    confirm: bool = False
    model: str = Field(default="turbo", max_length=16)


@router.get("/speech")
def speech_status(request: Request) -> dict[str, Any]:
    return svc_of(request).terminal.speech.status()


@router.post("/speech/install", status_code=202)
def speech_install(request: Request, body: SpeechInstallIn) -> dict[str, Any]:
    """Modeli indirir (turbo ~1,6 GB, small ~486 MB); onay penceresinden gelir (`confirm: true`)."""
    if not body.confirm:
        raise TerminalError("İndirme için onay gerekli")
    return svc_of(request).terminal.speech.install(body.model)


@router.post("/speech/warm")
def speech_warm(request: Request) -> dict[str, Any]:
    return svc_of(request).terminal.speech.warm()


@router.post("/speech/transcribe")
async def speech_transcribe(request: Request, lang: str = Query(default="tr", max_length=5)) -> dict[str, Any]:
    """Gövde: 16 kHz tek kanal 16 bit WAV (arayüz tarayıcıda dönüştürür). Ses diske/loga yazılmaz."""
    speech = svc_of(request).terminal.speech
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_AUDIO_BYTES:
            raise TerminalError(f"Kayıt çok uzun; en çok {MAX_SECONDS} saniye konuşabilirsiniz")
    return await asyncio.to_thread(speech.transcribe, bytes(data), lang)

