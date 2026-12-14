# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yakalanmamış hata CORS başlıklı JSON 500 döner (2026-11-19).

Sunucuda süreç sınırı dolunca (zombi git) iş parçacığı açılamadı; FastAPI'nin genel 500'ü koruma katmanının dışında
üretildiği için CORS başlığı taşımıyordu ve masaüstü uygulaması "DevKubbe sunucusuna ulaşılamadı" gösteriyordu.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest

from pcc.crawl import gitwatch
from pcc.security import UNEXPECTED_TR, LocalGuard
from pcc.server_guard import ServerGuard

ORIGIN = "http://tauri.localhost"


def _scope(path: str, *, origin: str | None = ORIGIN, host: str = "pcc.example", auth: str = "") -> dict:
    headers = [(b"host", host.encode())]
    if origin:
        headers.append((b"origin", origin.encode()))
    if auth:
        headers.append((b"authorization", auth.encode()))
    return {"type": "http", "method": "GET", "path": path, "headers": headers, "query_string": b""}


def _run(guard, scope: dict) -> list[dict]:
    sent: list[dict] = []

    async def receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        sent.append(message)

    anyio.run(guard, scope, receive, send)
    return sent


def _start(sent: list[dict]) -> tuple[int, dict[bytes, bytes], dict]:
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], dict(start["headers"]), json.loads(body)


async def _boom(scope, receive, send) -> None:
    raise RuntimeError("can't start new thread")


async def _boom_after_start(scope, receive, send) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    raise RuntimeError("akış ortasında")


def _server_guard(app, svc=None) -> ServerGuard:
    return ServerGuard(app, svc=svc, allowed_hosts=frozenset({"pcc.example"}), allowed_origins=frozenset(),
                       hsts=True, cookies=False)


def test_sunucu_uc_nokta_hatasi_cors_li_500() -> None:
    status, headers, body = _start(_run(_server_guard(_boom), _scope("/api/health/live")))
    assert status == 500
    assert headers[b"access-control-allow-origin"] == ORIGIN.encode()
    assert body == {"detail": UNEXPECTED_TR}
    assert headers[b"x-robots-tag"].startswith(b"noindex")


def test_sunucu_koruma_katmani_hatasi_da_cors_li_500() -> None:
    def authenticate(_token):
        raise RuntimeError("can't start new thread")

    svc = SimpleNamespace(auth=SimpleNamespace(authenticate=authenticate))
    sent = _run(_server_guard(_boom, svc), _scope("/api/projects", auth="Bearer x"))
    status, headers, _ = _start(sent)
    assert status == 500
    assert headers[b"access-control-allow-origin"] == ORIGIN.encode()


def test_sunucu_izinsiz_kokene_cors_basligi_yok() -> None:
    status, headers, _ = _start(_run(_server_guard(_boom), _scope("/api/health/live", origin=None)))
    assert status == 500
    assert b"access-control-allow-origin" not in headers


def test_yanit_basladiktan_sonraki_hata_yeniden_firlatilir() -> None:
    with pytest.raises(RuntimeError):
        _run(_server_guard(_boom_after_start), _scope("/api/health/live"))
    guard = LocalGuard(_boom_after_start, token="t", allowed_hosts=lambda: {"127.0.0.1:1"})
    with pytest.raises(RuntimeError):
        _run(guard, _scope("/api/x", host="127.0.0.1:1", auth="Bearer t"))


def test_yerel_cekirdek_hatasi_cors_li_500() -> None:
    guard = LocalGuard(_boom, token="t", allowed_hosts=lambda: {"127.0.0.1:1"})
    status, headers, body = _start(_run(guard, _scope("/api/x", host="127.0.0.1:1", auth="Bearer t")))
    assert status == 500
    assert headers[b"access-control-allow-origin"] == ORIGIN.encode()
    assert body == {"detail": UNEXPECTED_TR}


def test_git_arka_plana_ayrilmaz(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def fake_run(cmd, **_kw):
        seen.append(cmd)
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(gitwatch.subprocess, "run", fake_run)
    gitwatch.git(["status"])
    assert "gc.autoDetach=false" in seen[0] and "maintenance.autoDetach=false" in seen[0]


def test_imaj_tini_ile_baslar() -> None:
    path = Path(__file__).resolve().parents[2] / "Dockerfile"
    if not path.is_file():
        pytest.skip("depo kökü bu ortamda yok (Linux test imajına yalnız core/ kopyalanır)")
    dockerfile = path.read_text(encoding="utf-8")
    assert 'ENTRYPOINT ["/usr/bin/tini", "--", "pcc-core"]' in dockerfile
    assert " tini " in dockerfile.split("FROM ${PYTHON_IMAGE} AS runtime", 1)[1]
