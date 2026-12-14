# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yerel API güvenliği: token, Host, Origin ve CORS kuralları."""

from fastapi.testclient import TestClient

from conftest import PORT, TOKEN


def test_token_zorunlu(client: TestClient) -> None:
    assert client.get("/api/health/live").status_code == 200
    assert client.get("/api/health/live", headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/health/live", headers={"Authorization": "Bearer yanlis"}).status_code == 401
    assert client.get("/api/health/live", headers={"Authorization": f"Basic {TOKEN}"}).status_code == 401


def test_yabanci_host_reddedilir(client: TestClient) -> None:
    r = client.get("/api/health/live", headers={"Host": "kotu.example"})
    assert r.status_code == 421
    assert r.json()["detail"] == "Geçersiz Host başlığı"
    assert client.get("/api/health/live", headers={"Host": f"localhost:{PORT}"}).status_code == 200


def test_origin_kurallari(client: TestClient) -> None:
    assert client.get("/api/health/live", headers={"Origin": "https://kotu.example"}).status_code == 403
    r = client.get("/api/health/live", headers={"Origin": "http://tauri.localhost"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://tauri.localhost"
    # Geliştirme origin'i yalnızca dev kipinde kabul edilir
    assert client.get("/api/health/live", headers={"Origin": "http://127.0.0.1:1420"}).status_code == 403


def test_cors_on_ucus_tokensiz_ama_yalniz_izinli_origin(client: TestClient) -> None:
    r = client.options("/api/projects", headers={"Origin": "http://tauri.localhost", "Authorization": ""})
    assert r.status_code == 204
    assert "authorization" in r.headers["access-control-allow-headers"]
    assert client.options("/api/projects", headers={"Origin": "https://kotu.example"}).status_code == 403


def test_yanitlar_onbelleklenmez(client: TestClient) -> None:
    assert client.get("/api/health/live").headers["cache-control"] == "no-store"


def test_api_disi_yol_tokensiz_ama_host_kontrollu(client: TestClient) -> None:
    # API dışı yol yok (404) ama Host kuralı yine de uygulanır
    assert client.get("/yok", headers={"Authorization": ""}).status_code == 404
    assert client.get("/yok", headers={"Host": "kotu.example"}).status_code == 421
