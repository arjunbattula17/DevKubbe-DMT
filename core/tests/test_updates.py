# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 46: sürüm el sıkışması ve sunucudan masaüstü güncellemesi."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc import compat
from pcc.services import Services
from test_server import CSRF, SERVER_URL, add_user, enroll, sapp, ssvc, web  # noqa: F401 — pytest fikstürleri


def test_version_compare() -> None:
    assert compat.version_tuple("0.5.0") == (0, 5, 0)
    assert compat.version_tuple("v0.6.1-beta.2") == (0, 6, 1)
    assert compat.version_tuple(None) == (0,)
    assert compat.older("0.4.9", "0.5.0") and compat.older("0.5", "0.5.0")
    assert not compat.older("0.5.0", "0.5.0") and not compat.older("0.10.0", "0.9.9")
    assert "en az" in compat.outdated_tr("0.1.0")


def test_status_announces_min_client_version(web: TestClient) -> None:  # noqa: F811
    st = web.get("/api/auth/status").json()
    assert st["min_client_version"] == compat.MIN_CLIENT_VERSION


def test_outdated_agent_is_refused_with_turkish_reason(web: TestClient, ssvc: Services, sapp) -> None:  # noqa: F811
    add_user(ssvc, "deniz", role="editor")
    deniz = TestClient(sapp, base_url=SERVER_URL)
    enroll(deniz, "deniz")
    token = deniz.post("/api/auth/agents", json={"name": "Eski PC", "capabilities": ["repo:*"]},
                      headers=CSRF).json()["token"]
    agent = TestClient(sapp, base_url=SERVER_URL, headers={"Authorization": f"Bearer {token}"})
    r = agent.post("/api/agent/heartbeat", json={"capabilities": [], "version": "0.1.0"})
    assert r.status_code == 426 and "güncelleyin" in r.json()["detail"]
    r = agent.post("/api/agent/next", json={"capabilities": [], "version": "0.1.0", "wait": 0})
    assert r.status_code == 426
    r = agent.post("/api/agent/heartbeat", json={"capabilities": [], "version": compat.MIN_CLIENT_VERSION})
    assert r.status_code == 200 and r.json()["min_client_version"] == compat.MIN_CLIENT_VERSION


def _publish(folder: Path, meta: dict | str, files: dict[str, bytes]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    (folder / "latest.json").write_text(meta if isinstance(meta, str) else json.dumps(meta), encoding="utf-8")


def test_updates_latest_and_download(web: TestClient, ssvc: Services, tmp_path: Path,  # noqa: F811
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    add_user(ssvc, "deniz", role="viewer")
    enroll(web, "deniz")
    folder = tmp_path / "guncelleme"
    monkeypatch.setenv("PCC_UPDATES_DIR", str(folder))
    body = web.get("/api/updates/latest").json()
    assert body["available"] is False and "yok" in body["reason_tr"]  # klasör yok: "güncel" denmez

    data = b"MZ-sahte-kurulum"
    _publish(folder, {"version": "0.6.0", "notes": "Yeni: ajanlar", "pub_date": "2026-10-25",
                      "file": "PCC_0.6.0_x64-setup.exe"}, {"PCC_0.6.0_x64-setup.exe": data})
    body = web.get("/api/updates/latest").json()
    assert body["available"] and body["version"] == "0.6.0" and body["size"] == len(data)
    assert body["sha256"] == hashlib.sha256(data).hexdigest()
    r = web.get("/api/updates/files/PCC_0.6.0_x64-setup.exe")
    assert r.status_code == 200 and r.content == data
    assert ssvc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='updates.download'") == 1

    for bad in ("latest.json", "..%2Fpcc.db", "yok.exe"):
        assert web.get(f"/api/updates/files/{bad}").status_code == 404
    _publish(folder, {"version": "0.7.0", "file": "../pcc.db"}, {})
    body = web.get("/api/updates/latest").json()
    assert body["available"] is False and "okunamadı" in body["reason_tr"]
    _publish(folder, "{bozuk", {})
    assert web.get("/api/updates/latest").json()["available"] is False


def test_updates_require_login(sapp) -> None:  # noqa: F811
    anon = TestClient(sapp, base_url=SERVER_URL)
    assert anon.get("/api/updates/latest").status_code == 401


def test_updates_desktop_mode(svc: Services) -> None:
    assert svc.updates.latest()["available"] is False


# --- Faz 52: uygulama içi güncelleme (yükle → yayınla → Tauri güncelleyicisi) ---

def sig_for(version: str) -> str:
    return base64.b64encode(b"untrusted comment: signature from tauri secret key\nRUQfake\n"
                            b"trusted comment: timestamp:1\tfile:PCC.exe\tversion:" + version.encode()
                            + b"\nabc\n").decode()


SIG = sig_for("0.7.0")


def test_admin_uploads_and_publishes_then_tauri_sees_update(web: TestClient, ssvc: Services, sapp,  # noqa: F811
                                                            tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "guncelleme"
    monkeypatch.setenv("PCC_UPDATES_DIR", str(folder))
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    data = b"MZ" + b"x" * 300_000
    digest = hashlib.sha256(data).hexdigest()

    assert web.get("/api/updates/tauri/windows/x86_64/0.6.1").status_code == 204  # yayın yok
    r = web.put("/api/updates/upload/PCC_0.7.0_x64-setup.exe", content=data, headers=CSRF)
    assert r.status_code == 200, r.text
    assert r.json() == {"file": "PCC_0.7.0_x64-setup.exe", "size": len(data), "sha256": digest}
    assert not list(folder.glob("*.pcc-tmp"))
    # yüklenen ama yayınlanmayan paket sunulmaz
    assert web.get("/api/updates/latest").json()["available"] is False

    pub = {"version": "0.7.0", "file": "PCC_0.7.0_x64-setup.exe", "signature": SIG, "sha256": digest,
           "notes": "Yeni: uygulama içi güncelleme"}
    assert web.post("/api/updates/publish", json={**pub, "sha256": "0" * 64}, headers=CSRF).status_code == 400
    assert web.post("/api/updates/publish", json={**pub, "signature": "aW1zYXNpeg=="}, headers=CSRF).status_code == 400
    r = web.post("/api/updates/publish", json={**pub, "signature": sig_for("0.6.0")}, headers=CSRF)
    assert r.status_code == 400 and "İmzadaki sürüm" in r.json()["detail"]  # eski paketin imzası yeni diye sunulamaz
    r = web.post("/api/updates/publish", json=pub, headers=CSRF)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == "0.7.0" and r.json()["signature"] == SIG
    assert ssvc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='updates.publish'") == 1
    note = ssvc.db.one("SELECT * FROM notifications WHERE kind='updates.published'")
    assert note["title_tr"] == "Yeni DevKubbe sürümü yayınlandı: 0.7.0" and note["target_user_id"] is None
    assert note["body_tr"].startswith("Yeni: uygulama içi güncelleme")
    web.post("/api/updates/publish", json=pub, headers=CSRF)  # aynı sürüm yeniden: duyuru tekrar gitmez
    assert ssvc.db.scalar("SELECT count(*) FROM notifications WHERE kind='updates.published'") == 1

    m = web.get("/api/updates/tauri/windows/x86_64/0.6.1")
    assert m.status_code == 200
    body = m.json()
    assert body["version"] == "0.7.0" and body["signature"] == SIG and body["notes"].startswith("Yeni")
    assert body["url"] == f"{SERVER_URL}/api/updates/files/PCC_0.7.0_x64-setup.exe"
    assert body["pub_date"].endswith("Z")
    assert web.get(body["url"].removeprefix(SERVER_URL)).content == data
    for current in ("0.7.0", "0.8.0"):
        assert web.get(f"/api/updates/tauri/windows/x86_64/{current}").status_code == 204
    assert web.get("/api/updates/tauri/darwin/aarch64/0.6.1").status_code == 204

    # daha eski sürüm yayınlanamaz; eski paket silinmez
    web.put("/api/updates/upload/PCC_0.6.9_x64-setup.exe", content=b"MZ-eski", headers=CSRF)
    old = {**pub, "version": "0.6.9", "file": "PCC_0.6.9_x64-setup.exe", "signature": sig_for("0.6.9"),
           "sha256": hashlib.sha256(b"MZ-eski").hexdigest()}
    r = web.post("/api/updates/publish", json=old, headers=CSRF)
    assert r.status_code == 400 and "daha yeni" in r.json()["detail"]
    assert (folder / "PCC_0.7.0_x64-setup.exe").exists()


def test_upload_rules_and_roles(web: TestClient, ssvc: Services, sapp,  # noqa: F811
                                tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PCC_UPDATES_DIR", str(tmp_path / "guncelleme"))
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    for bad in ("latest.json", "paket.zip", ".gizli.exe"):
        assert web.put(f"/api/updates/upload/{bad}", content=b"MZ", headers=CSRF).status_code in (400, 404)
    assert web.put("/api/updates/upload/bos.exe", content=b"", headers=CSRF).status_code == 400

    add_user(ssvc, "deniz", role="editor")
    deniz = TestClient(sapp, base_url=SERVER_URL)
    enroll(deniz, "deniz")
    assert deniz.put("/api/updates/upload/PCC.exe", content=b"MZ", headers=CSRF).status_code == 403
    assert deniz.post("/api/updates/publish", json={}, headers=CSRF).status_code == 403
    assert deniz.get("/api/updates/tauri/windows/x86_64/0.6.1").status_code == 204


def test_upload_disk_error_is_turkish_507(web: TestClient, ssvc: Services, sapp,  # noqa: F811
                                         tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Disk dolu: 500 (CORS'suz, istemcide "Failed to fetch") değil, okunur Türkçe 507; yarım dosya kalmaz."""
    import errno

    from pcc import updates as upd

    folder = tmp_path / "guncelleme"
    monkeypatch.setenv("PCC_UPDATES_DIR", str(folder))
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")

    def full(self: upd.Upload, chunk: bytes) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(upd.Upload, "write", full)
    r = web.put("/api/updates/upload/PCC_0.7.0_x64-setup.exe", content=b"MZ" * 10, headers=CSRF)
    assert r.status_code == 507
    assert "Sunucuda yer kalmadı" in r.json()["detail"]
    assert not list(folder.glob("*.pcc-tmp")) and not (folder / "PCC_0.7.0_x64-setup.exe").exists()


def test_upload_body_limit() -> None:
    from pcc.server_guard import body_limit
    from pcc.updates import MAX_PACKAGE
    assert body_limit("/api/updates/upload/PCC_0.7.0_x64-setup.exe") == MAX_PACKAGE
    assert body_limit("/api/updates/publish") == 4 * 1024 * 1024


def test_outbox_on_desktop(svc: Services) -> None:
    box = svc.updates.outbox_folder()
    assert "yok" in svc.updates.outbox()["reason_tr"]
    box.mkdir(parents=True)
    (box / "PCC_0.7.0_x64-setup.exe").write_bytes(b"MZ-paket")
    (box / "latest.json").write_text(json.dumps({"version": "0.7.0", "file": "PCC_0.7.0_x64-setup.exe"}),
                                     encoding="utf-8")
    assert "imzasız" in svc.updates.outbox()["reason_tr"]  # imzasız paket gönderilmez
    (box / "latest.json").write_text(json.dumps({"version": "0.7.0", "file": "PCC_0.7.0_x64-setup.exe",
                                                 "signature": SIG, "notes": "Not"}), encoding="utf-8")
    info = svc.updates.outbox()
    assert info["available"] and info["signature"] == SIG and info["sha256"] == hashlib.sha256(b"MZ-paket").hexdigest()
    assert svc.updates.outbox_file("PCC_0.7.0_x64-setup.exe").read_bytes() == b"MZ-paket"
    with pytest.raises(ValueError):
        svc.updates.outbox_file("../pcc.db")
    with pytest.raises(ValueError):
        svc.updates.upload("PCC.exe", [b"MZ"])  # masaüstünde yükleme yok
