# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 83: herkese açık güncelleme sunucusuna yayın. Gerçek sunucuya çıkılmaz (httpx2.MockTransport); anahtar
yanıtta/denetim kaydında görünmez; her yayın onay ister; yalnız masaüstü çekirdeğinde çalışır."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from pcc.services import Services
from pcc.updates_public import PublicUpdateError, clean_url

URL = "https://indir.ornek.com"
TOKEN = "yayin-anahtari-" + "x" * 20
VERSION = "0.8.0"
NAME = f"DevKubbe-Setup-{VERSION}.exe"
DATA = b"MZ-paket-" + b"x" * 3000


def sig(version: str = VERSION) -> str:
    text = f"untrusted comment: d\nRUQ=\ntrusted comment: timestamp:1\tfile:x.exe\tversion:{version}\nQQ==\n"
    return base64.b64encode(text.encode()).decode()


class FakeUpdateServer:
    """Güncelleme sunucusunun yayın uçlarını taklit eder ve gelen istekleri kaydeder."""

    def __init__(self, *, live: dict[str, Any] | None = None, token: str = TOKEN, put_status: int = 200,
                 corrupt: bool = False) -> None:
        self.live = live if live is not None else {"available": False, "reason_tr": "Henüz yayınlanmış yok"}
        self.token = token
        self.put_status = put_status
        self.corrupt = corrupt
        self.requests: list[httpx2.Request] = []
        self.uploaded = b""
        self.published: dict[str, Any] | None = None

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.path == "/api/updates/latest":
            return httpx2.Response(200, json=self.live)
        if request.headers.get("authorization") != f"Bearer {self.token}":
            return httpx2.Response(401, json={"detail": "Yayın anahtarı geçersiz"})
        if request.method == "PUT" and request.url.path.startswith("/api/publish/upload/"):
            if self.put_status != 200:
                return httpx2.Response(self.put_status, json={"detail": "Sunucuda yer kalmadı"})
            self.uploaded = request.read()
            sha = hashlib.sha256(self.uploaded).hexdigest()
            return httpx2.Response(200, json={"file": request.url.path.rsplit("/", 1)[-1],
                                              "sha256": "0" * 64 if self.corrupt else sha})
        if request.method == "POST" and request.url.path == "/api/publish":
            self.published = json.loads(request.read())
            return httpx2.Response(200, json={"available": True, **self.published})
        return httpx2.Response(404, json={"detail": "yok"})

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self)


def put_outbox(svc: Services, *, version: str = VERSION, signed: bool = True, data: bytes = DATA) -> None:
    box: Path = svc.updates.outbox_folder()
    box.mkdir(parents=True, exist_ok=True)
    name = f"DevKubbe-Setup-{version}.exe"
    (box / name).write_bytes(data)
    meta: dict[str, Any] = {"version": version, "file": name, "sha256": hashlib.sha256(data).hexdigest(),
                            "notes": "Not"}
    if signed:
        meta["signature"] = sig(version)
    (box / "latest.json").write_text(json.dumps(meta), encoding="utf-8")


def connect(svc: Services, fake: FakeUpdateServer) -> None:
    svc.updates_public.transport = fake.transport()
    svc.updates_public.save(URL, TOKEN)


def test_clean_url_rules() -> None:
    assert clean_url("https://Indir.Ornek.com/") == "https://indir.ornek.com"
    assert clean_url("http://127.0.0.1:18081") == "http://127.0.0.1:18081"
    for bad in ("http://indir.ornek.com", "https://indir.ornek.com/yol", "indir.ornek.com", "https://u@x.com", ""):
        with pytest.raises(PublicUpdateError):
            clean_url(bad)


def test_save_checks_server_and_never_returns_token(svc: Services) -> None:
    fake = FakeUpdateServer()
    svc.updates_public.transport = fake.transport()
    status = svc.updates_public.save(URL, TOKEN)
    assert status["configured"] and status["url"] == URL and status["live"]["ok"]
    assert TOKEN not in json.dumps(status) and TOKEN not in json.dumps(svc.credentials.list())
    assert TOKEN not in json.dumps(svc.audit.list(limit=50))
    # Adres DevKubbe güncelleme sunucusu değilse kaydedilmez.
    svc.updates_public.transport = httpx2.MockTransport(lambda r: httpx2.Response(200, json={"merhaba": 1}))
    with pytest.raises(PublicUpdateError, match="güncelleme sunucusunu"):
        svc.updates_public.save("https://baska.ornek.com", TOKEN)
    svc.updates_public.transport = httpx2.MockTransport(lambda r: httpx2.Response(500))
    with pytest.raises(PublicUpdateError, match="yanıt vermedi"):
        svc.updates_public.save("https://baska.ornek.com", TOKEN)


def test_publish_requires_confirm_connection_and_package(svc: Services) -> None:
    fake = FakeUpdateServer()
    svc.updates_public.transport = fake.transport()
    with pytest.raises(PublicUpdateError, match="onay"):
        svc.updates_public.publish(confirm=False)
    with pytest.raises(PublicUpdateError, match="adresini ve yayın anahtarını"):
        svc.updates_public.publish(confirm=True)
    connect(svc, fake)
    with pytest.raises(PublicUpdateError, match="yok"):
        svc.updates_public.publish(confirm=True)  # giden kutusu boş
    put_outbox(svc, signed=False)
    with pytest.raises(PublicUpdateError, match="imzasız"):
        svc.updates_public.publish(confirm=True)
    assert fake.uploaded == b"" and fake.published is None


def test_publish_uploads_package_then_publishes(svc: Services) -> None:
    fake = FakeUpdateServer()
    connect(svc, fake)
    put_outbox(svc)
    status = svc.updates_public.publish(confirm=True)
    assert fake.uploaded == DATA
    assert fake.published and fake.published["version"] == VERSION and fake.published["signature"] == sig()
    assert fake.published["sha256"] == hashlib.sha256(DATA).hexdigest() and fake.published["notes"] == "Not"
    assert status["configured"]
    # Anahtar yalnız yayın uçlarına gitti; herkese açık sürüm sorgusuna gitmedi.
    for r in fake.requests:
        if r.url.path == "/api/updates/latest":
            assert "authorization" not in r.headers
        else:
            assert r.headers["authorization"] == f"Bearer {TOKEN}"
    rows = svc.db.query("SELECT summary_tr, details_json FROM audit_logs WHERE action='updates.public_publish'")
    assert rows and TOKEN not in json.dumps(rows)


def test_publish_refuses_older_than_live_and_wrong_token(svc: Services) -> None:
    fake = FakeUpdateServer(live={"available": True, "version": "0.9.0", "sha256": "a" * 64})
    connect(svc, fake)
    put_outbox(svc)
    with pytest.raises(PublicUpdateError, match="daha yeni bir sürüm"):
        svc.updates_public.publish(confirm=True)
    assert fake.uploaded == b""
    bad = FakeUpdateServer(token="baska-anahtar")
    svc.updates_public.transport = bad.transport()
    with pytest.raises(PublicUpdateError, match="Yayın anahtarı kabul edilmedi"):
        svc.updates_public.publish(confirm=True)


def test_publish_detects_tampered_outbox_and_corrupt_upload(svc: Services) -> None:
    fake = FakeUpdateServer()
    connect(svc, fake)
    put_outbox(svc)
    (svc.updates.outbox_folder() / NAME).write_bytes(b"MZ-degistirilmis")
    with pytest.raises(PublicUpdateError, match="tutmuyor"):
        svc.updates_public.publish(confirm=True)
    assert fake.uploaded == b""
    put_outbox(svc)
    corrupt = FakeUpdateServer(corrupt=True)
    svc.updates_public.transport = corrupt.transport()
    with pytest.raises(PublicUpdateError, match="özeti tutmadı"):
        svc.updates_public.publish(confirm=True)
    assert corrupt.published is None


def test_publish_reports_disk_full_from_server(svc: Services) -> None:
    fake = FakeUpdateServer(put_status=507)
    connect(svc, fake)
    put_outbox(svc)
    with pytest.raises(PublicUpdateError, match="yer kalmadı"):
        svc.updates_public.publish(confirm=True)


def test_clear_removes_connection(svc: Services) -> None:
    fake = FakeUpdateServer()
    connect(svc, fake)
    assert svc.updates_public.status()["configured"]
    assert svc.updates_public.clear()["configured"] is False


def test_api_roundtrip_on_desktop(svc: Services, client: TestClient) -> None:
    fake = FakeUpdateServer()
    svc.updates_public.transport = fake.transport()
    assert client.get("/api/updates/public").json()["configured"] is False
    r = client.put("/api/updates/public", json={"url": URL, "token": TOKEN})
    assert r.status_code == 200 and TOKEN not in r.text and r.json()["configured"]
    put_outbox(svc)
    assert client.post("/api/updates/public/publish", json={}).status_code == 400  # onay yok
    r = client.post("/api/updates/public/publish", json={"confirm": True})
    assert r.status_code == 200 and fake.published and fake.published["version"] == VERSION
    assert client.put("/api/updates/public", json={"url": "http://x.com", "token": TOKEN}).status_code == 400
    assert client.delete("/api/updates/public").json()["configured"] is False


def test_server_mode_refuses(svc: Services) -> None:
    svc.cfg.mode = "server"
    assert svc.updates_public.status()["supported"] is False
    with pytest.raises(PublicUpdateError, match="masaüstü"):
        svc.updates_public.save(URL, TOKEN)
    with pytest.raises(PublicUpdateError, match="masaüstü"):
        svc.updates_public.publish(confirm=True)


# --- ana DevKubbe sunucusuna gönderim (yerel çekirdekten, 0.8.4) ------------------------------------------------------
SERVER = "https://pcc.ornek.com"
SESSION = "oturum-belirteci-" + "y" * 20


class FakeMainServer:
    """Ana sunucunun `/api/updates/upload` + `/publish` uçları; `drops` kadar ilk yükleme bağlantı kopmasıyla biter."""

    def __init__(self, *, drops: int = 0, put_status: int = 200) -> None:
        self.drops = drops
        self.put_status = put_status
        self.uploads = 0
        self.uploaded = b""
        self.published: dict[str, Any] | None = None
        self.auth: set[str] = set()

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.auth.add(request.headers.get("authorization", ""))
        if request.headers.get("authorization") != f"Bearer {SESSION}":
            return httpx2.Response(401, json={"detail": "Oturum gerekli"})
        if request.method == "PUT" and request.url.path == f"/api/updates/upload/{NAME}":
            self.uploads += 1
            body = request.read()
            if self.drops > 0:
                self.drops -= 1
                raise httpx2.RemoteProtocolError("bağlantı koptu", request=request)
            if self.put_status != 200:
                return httpx2.Response(self.put_status, json={"detail": "Paket sunucu diskine yazılamadı"})
            self.uploaded = body
            return httpx2.Response(200, json={"sha256": hashlib.sha256(body).hexdigest()})
        if request.method == "POST" and request.url.path == "/api/updates/publish":
            self.published = json.loads(request.read())
            return httpx2.Response(200, json={"ok": True})
        return httpx2.Response(404, json={"detail": "yok"})


def test_send_to_server_retries_dropped_upload_then_publishes(svc: Services) -> None:
    from pcc.updates_public import send_to_server

    put_outbox(svc)
    fake = FakeMainServer(drops=2)
    svc.updates_public.transport = httpx2.MockTransport(fake)
    waits: list[float] = []
    out = send_to_server(svc.updates_public, SERVER + "/", SESSION, sleep=waits.append, delays=(1.0, 2.0, 3.0))
    assert out == {"ok": True, "version": VERSION}
    assert fake.uploads == 3 and waits == [1.0, 2.0]
    assert fake.uploaded == DATA  # her denemede dosya baştan akıtılır
    assert fake.published and fake.published["version"] == VERSION and fake.published["signature"] == sig()
    rows = svc.db.query("SELECT summary_tr, details_json FROM audit_logs WHERE action='updates.server_publish'")
    assert rows and SESSION not in json.dumps([dict(r) for r in rows], ensure_ascii=False)


def test_send_to_server_reports_real_reason(svc: Services) -> None:
    from pcc.updates_public import send_to_server

    put_outbox(svc)
    svc.updates_public.transport = httpx2.MockTransport(FakeMainServer(put_status=507))
    with pytest.raises(PublicUpdateError, match="diskine yazılamadı"):
        send_to_server(svc.updates_public, SERVER, SESSION, sleep=lambda _s: None, delays=(0.0,))
    svc.updates_public.transport = httpx2.MockTransport(FakeMainServer(drops=9))
    with pytest.raises(PublicUpdateError, match=r"bağlantı koptu.*2 deneme"):
        send_to_server(svc.updates_public, SERVER, SESSION, sleep=lambda _s: None, delays=(0.0,))
    svc.updates_public.transport = httpx2.MockTransport(FakeMainServer())
    with pytest.raises(PublicUpdateError, match="yeniden giriş"):
        send_to_server(svc.updates_public, SERVER, "yanlis-belirtec", sleep=lambda _s: None, delays=(0.0,))
    with pytest.raises(PublicUpdateError, match="https"):
        send_to_server(svc.updates_public, "http://pcc.ornek.com", SESSION, sleep=lambda _s: None)


def test_send_endpoint_never_echoes_token(svc: Services, client: TestClient) -> None:
    put_outbox(svc)
    svc.updates_public.transport = httpx2.MockTransport(FakeMainServer(put_status=403))
    r = client.post("/api/updates/outbox/send", json={"server_url": SERVER, "token": SESSION})
    assert r.status_code == 400
    assert SESSION not in r.text
