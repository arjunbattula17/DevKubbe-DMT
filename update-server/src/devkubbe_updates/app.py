# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""DevKubbe güncelleme sunucusu.

Herkese açık (giriş yok, çerez yok, kullanıcı kaydı yok):
- `GET /`                                    indirme sayfası
- `GET /indir`                               son sürümün kurulum paketini indirir
- `GET /latest.json`, `GET /api/updates/latest`  son sürüm bilgisi
- `GET /api/updates/tauri/{target}/{arch}/{current}`  uygulama içi güncelleme (Tauri güncelleyicisi)
- `GET /files/{ad}`                          paket dosyası
- `GET /saglik`                              sağlık denetimi

Yayın (gizli yayın anahtarıyla, `Authorization: Bearer <UPDATE_PUBLISH_TOKEN>`):
- `PUT  /api/publish/upload/{ad}`            paketi yükler (ham gövde)
- `POST /api/publish`                        yüklenen paketi yayınlar (`latest.json` atomik yazılır)

Kimlik/gizlilik: hiçbir istek kaydedilmez (erişim logu kapalıdır), istemci adresi saklanmaz. Başarısız anahtar
denemeleri yalnız bellekte, adres başına sayılır (kısa süreli; yeniden başlatınca silinir).
"""

from __future__ import annotations

import contextlib
import errno
import hmac
import os
import time
from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from devkubbe_updates import __version__
from devkubbe_updates.page import render_page
from devkubbe_updates.store import Store, UpdateError

FAIL_LIMIT = 10
FAIL_WINDOW = 15 * 60


class PublishBody(BaseModel):
    version: str = Field(min_length=1, max_length=40)
    file: str = Field(min_length=1, max_length=160)
    signature: str = Field(min_length=1, max_length=4096)
    sha256: str = Field(min_length=64, max_length=64)
    notes: str = Field(default="", max_length=2000)


def _secret(name: str) -> str:
    """Anahtar ortam değişkeninden ya da `<AD>_FILE` ile dosyadan (Docker secret)."""
    file = os.environ.get(f"{name}_FILE", "").strip()
    if file:
        with contextlib.suppress(OSError):
            return Path(file).read_text(encoding="utf-8").strip()
    return os.environ.get(name, "").strip()


def _disk_error(exc: OSError) -> HTTPException:
    if exc.errno == errno.ENOSPC:
        return HTTPException(507, "Sunucuda yer kalmadı: paket diske yazılamadı. Yer açıp yeniden gönderin.")
    return HTTPException(507, f"Paket sunucu diskine yazılamadı: {exc.strerror or exc}")


def create_app(data_dir: Path | None = None, *, token: str | None = None, public_url: str | None = None) -> FastAPI:
    folder = data_dir or Path(os.environ.get("UPDATE_DATA_DIR", "/srv/updates"))
    publish_token = _secret("UPDATE_PUBLISH_TOKEN") if token is None else token
    base_url = (os.environ.get("UPDATE_PUBLIC_URL", "") if public_url is None else public_url).strip().rstrip("/")
    store = Store(folder)
    fails: dict[str, list[float]] = {}

    app = FastAPI(title="DevKubbe güncelleme sunucusu", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url=None)
    # Masaüstü uygulamasının arayüzü (tauri.localhost) son sürüm bilgisini doğrudan okuyabilsin; yalnız GET, çerez yok.
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "HEAD"], allow_credentials=False,
                       max_age=3600)

    @app.middleware("http")
    async def headers(request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Robots-Tag", "noarchive")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith(("/api/", "/latest.json", "/saglik")):
            response.headers["Cache-Control"] = "no-store"
        return response

    def public_base(request: Request) -> str:
        return base_url or str(request.base_url).rstrip("/")

    def client_key(request: Request) -> str:
        return request.client.host if request.client else "?"

    def require_token(request: Request) -> None:
        if not publish_token:
            raise HTTPException(503, "Yayın kapalı: sunucuda UPDATE_PUBLISH_TOKEN tanımlı değil")
        key, now = client_key(request), time.monotonic()
        recent = [t for t in fails.get(key, []) if now - t < FAIL_WINDOW]
        if len(recent) >= FAIL_LIMIT:
            fails[key] = recent
            raise HTTPException(429, "Çok fazla başarısız deneme; biraz sonra yeniden deneyin")
        given = request.headers.get("authorization", "")
        scheme, _, value = given.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(value.strip().encode(), publish_token.encode()):
            recent.append(now)
            fails[key] = recent
            raise HTTPException(401, "Yayın anahtarı geçersiz")
        fails.pop(key, None)

    @app.get("/saglik")
    def health() -> dict[str, Any]:
        return {"ok": True, "version": __version__}

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        return HTMLResponse(render_page(store.latest(), public_base(request)))

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots() -> str:
        # İndirme sayfası aranabilir kalır; paket ve uç noktaları taranmaz.
        return "User-agent: *\nDisallow: /api/\nDisallow: /files/\n"

    @app.get("/api/updates/latest")
    @app.get("/latest.json")
    def latest() -> dict[str, Any]:
        info = store.latest()
        # Yayınlanmamışsa istemci "güncelleme yok" der; hata değil.
        return {"min_client_version": "0.0.0", **info}

    @app.get("/indir")
    def download_latest() -> Response:
        info = store.latest()
        if not info.get("available"):
            raise HTTPException(404, str(info.get("reason_tr")))
        path = store.file(info["file"])
        return FileResponse(path, filename=path.name, media_type="application/octet-stream")

    @app.get("/files/{name}")
    def files(name: str) -> FileResponse:
        try:
            path = store.file(name)
        except UpdateError as exc:
            raise HTTPException(404, str(exc)) from exc
        return FileResponse(path, filename=path.name, media_type="application/octet-stream")

    @app.get("/api/updates/tauri/{target}/{arch}/{current}")
    def tauri_manifest(request: Request, target: str, arch: str, current: str) -> Any:
        if target != "windows" or arch != "x86_64":
            return Response(status_code=204)
        manifest = store.tauri_manifest(current, public_base(request))
        return manifest if manifest is not None else Response(status_code=204)

    @app.put("/api/publish/upload/{name}")
    async def upload(request: Request, name: str) -> dict[str, Any]:
        require_token(request)
        try:
            up = store.begin_upload(name)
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
            up.abort()

    @app.post("/api/publish")
    def publish(request: Request, body: PublishBody) -> dict[str, Any]:
        require_token(request)
        try:
            return store.publish(version=body.version, file=body.file, signature=body.signature,
                                 sha256=body.sha256, notes=body.notes)
        except UpdateError as exc:
            raise HTTPException(400, str(exc)) from exc
        except OSError as exc:
            raise _disk_error(exc) from exc

    return app
