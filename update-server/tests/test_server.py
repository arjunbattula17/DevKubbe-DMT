# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Güncelleme sunucusu testleri: herkese açık okuma, anahtarlı yayın, güvenlik sınırları."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from devkubbe_updates.app import create_app

TOKEN = "deneme-yayin-anahtari"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PUBLIC = "https://indir.ornek.com"


def sig(version: str) -> str:
    text = (f"untrusted comment: deneme\nRUQ=\ntrusted comment: timestamp:1\tfile:x.exe\tversion:{version}\nQQ==\n")
    return base64.b64encode(text.encode()).decode()


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path / "veri", token=TOKEN, public_url=PUBLIC))


def put(client: TestClient, name: str, data: bytes, headers: dict[str, str] | None = AUTH):
    return client.put(f"/api/publish/upload/{name}", content=data, headers=headers)


def release(client: TestClient, version: str, data: bytes = b"MZ-paket", notes: str = "Not") -> dict:
    name = f"DevKubbe-Setup-{version}.exe"
    r = put(client, name, data)
    assert r.status_code == 200, r.text
    body = {"version": version, "file": name, "signature": sig(version), "sha256": r.json()["sha256"], "notes": notes}
    r = client.post("/api/publish", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_server_says_nothing_published(client: TestClient) -> None:
    info = client.get("/api/updates/latest").json()
    assert info["available"] is False and "yayınlanmış" in info["reason_tr"]
    assert client.get("/api/updates/tauri/windows/x86_64/0.7.49").status_code == 204
    assert client.get("/indir").status_code == 404
    page = client.get("/")
    assert page.status_code == 200 and "Henüz yayınlanmış" in page.text


def test_publish_then_public_download_and_manifest(client: TestClient) -> None:
    data = b"MZ" + b"x" * 5000
    info = release(client, "0.8.0", data, notes="İlk herkese açık sürüm")
    assert info["available"] and info["version"] == "0.8.0" and info["size"] == len(data)
    assert info["sha256"] == hashlib.sha256(data).hexdigest()

    # Giriş istemeden okunur ve indirilir.
    assert client.get("/latest.json").json()["version"] == "0.8.0"
    assert client.get("/indir").content == data
    assert client.get("/files/DevKubbe-Setup-0.8.0.exe").content == data
    page = client.get("/").text
    assert "DevKubbe 0.8.0 indir" in page and "İlk herkese açık sürüm" in page and f"{PUBLIC}/indir" in page

    m = client.get("/api/updates/tauri/windows/x86_64/0.7.49")
    assert m.status_code == 200
    body = m.json()
    assert body["version"] == "0.8.0" and body["url"] == f"{PUBLIC}/files/DevKubbe-Setup-0.8.0.exe"
    assert body["signature"] == sig("0.8.0")
    # Güncel ya da daha yeni sürümde güncelleme yok; başka platform da yok.
    assert client.get("/api/updates/tauri/windows/x86_64/0.8.0").status_code == 204
    assert client.get("/api/updates/tauri/windows/x86_64/0.9.0").status_code == 204
    assert client.get("/api/updates/tauri/linux/x86_64/0.7.0").status_code == 204


def test_public_responses_carry_no_cookies_or_user_data(client: TestClient) -> None:
    release(client, "0.8.0")
    for path in ("/", "/latest.json", "/indir", "/api/updates/tauri/windows/x86_64/0.1.0"):
        r = client.get(path)
        assert "set-cookie" not in r.headers
    assert client.get("/latest.json").headers["cache-control"] == "no-store"
    assert client.get("/", headers={"Origin": "http://tauri.localhost"}).headers["access-control-allow-origin"] == "*"


def test_publish_requires_token(client: TestClient) -> None:
    assert put(client, "DevKubbe-Setup-0.8.0.exe", b"x", headers=None).status_code == 401
    assert put(client, "DevKubbe-Setup-0.8.0.exe", b"x", headers={"Authorization": "Bearer yanlis"}).status_code == 401
    assert client.post("/api/publish", json={"version": "0.8.0", "file": "a.exe", "signature": sig("0.8.0"),
                                              "sha256": "0" * 64}).status_code == 401


def test_publish_disabled_without_token(tmp_path: Path) -> None:
    c = TestClient(create_app(tmp_path / "veri", token="", public_url=PUBLIC))
    r = c.put("/api/publish/upload/a.exe", content=b"x", headers={"Authorization": "Bearer "})
    assert r.status_code == 503


def test_repeated_wrong_tokens_are_throttled(client: TestClient) -> None:
    codes = [put(client, "a.exe", b"x", headers={"Authorization": "Bearer yanlis"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]
    # Sınırdayken doğru anahtar da bekler (kaba kuvvet denemesine kapı kapanır).
    assert put(client, "a.exe", b"x").status_code == 429


def test_publish_checks(client: TestClient) -> None:
    name = "DevKubbe-Setup-0.8.0.exe"
    sha = put(client, name, b"MZ-paket").json()["sha256"]

    def post(**over: str) -> int:
        body = {"version": "0.8.0", "file": name, "signature": sig("0.8.0"), "sha256": sha, **over}
        return client.post("/api/publish", json=body, headers=AUTH).status_code

    assert post(sha256="a" * 64) == 400                      # özet tutmuyor
    assert post(signature=sig("0.9.0")) == 400               # imzadaki sürüm farklı
    assert post(signature="bozuk!") == 400                   # imza biçimi
    assert post(file="yok.exe") == 400                       # dosya yok
    assert post(version="abc", signature=sig("abc")) == 400  # sürüm geçersiz
    assert post() == 200
    assert put(client, "DevKubbe-Setup-0.7.0.exe", b"eski").status_code == 200
    older = client.post("/api/publish", json={"version": "0.7.0", "file": "DevKubbe-Setup-0.7.0.exe",
                                              "signature": sig("0.7.0"),
                                              "sha256": hashlib.sha256(b"eski").hexdigest()}, headers=AUTH)
    assert older.status_code == 400 and "daha yeni" in older.json()["detail"]


def test_upload_name_and_size_rules(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    for bad in ("latest.json", "paket.zip", ".gizli.exe"):
        assert put(client, bad, b"x").status_code in (400, 404, 405)
    assert put(client, "bos.exe", b"").status_code == 400
    monkeypatch.setattr("devkubbe_updates.store.MAX_PACKAGE", 10)
    assert put(client, "buyuk.exe", b"x" * 11).status_code == 400


def test_files_endpoint_rejects_traversal_and_symlinks(client: TestClient, tmp_path: Path) -> None:
    release(client, "0.8.0")
    for bad in ("..%2Fsecret", "latest.json", "yok.exe", ".latest.json.upd-tmp"):
        assert client.get(f"/files/{bad}").status_code == 404
    folder = tmp_path / "veri"
    secret = tmp_path / "gizli.exe"
    secret.write_bytes(b"gizli")
    link = folder / "baglanti.exe"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("sembolik bağlantı oluşturulamadı")
    assert client.get("/files/baglanti.exe").status_code == 404


def test_old_packages_are_pruned_but_current_stays(client: TestClient, tmp_path: Path) -> None:
    import os
    import time

    folder = tmp_path / "veri"
    for i, v in enumerate(["0.8.0", "0.8.1", "0.8.2", "0.8.3", "0.8.4"]):
        release(client, v)
        p = folder / f"DevKubbe-Setup-{v}.exe"
        os.utime(p, (time.time() + i, time.time() + i))
    names = sorted(p.name for p in folder.glob("*.exe"))
    assert len(names) == 3 and "DevKubbe-Setup-0.8.4.exe" in names
    assert client.get("/indir").status_code == 200


def test_unsigned_release_is_not_offered_to_updater(tmp_path: Path) -> None:
    folder = tmp_path / "veri"
    folder.mkdir()
    (folder / "DevKubbe-Setup-0.8.0.exe").write_bytes(b"MZ")
    (folder / "latest.json").write_text('{"version":"0.8.0","file":"DevKubbe-Setup-0.8.0.exe"}', encoding="utf-8")
    c = TestClient(create_app(folder, token=TOKEN, public_url=PUBLIC))
    assert c.get("/api/updates/tauri/windows/x86_64/0.7.0").status_code == 204
    assert c.get("/latest.json").json()["available"] is True


def test_broken_latest_json_reports_reason(tmp_path: Path) -> None:
    folder = tmp_path / "veri"
    folder.mkdir()
    (folder / "latest.json").write_text("{bozuk", encoding="utf-8")
    c = TestClient(create_app(folder, token=TOKEN, public_url=PUBLIC))
    info = c.get("/latest.json").json()
    assert info["available"] is False and "okunamadı" in info["reason_tr"]
    assert c.get("/").status_code == 200


def test_page_escapes_notes(client: TestClient) -> None:
    release(client, "0.8.0", notes="<script>alert(1)</script>")
    page = client.get("/").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
