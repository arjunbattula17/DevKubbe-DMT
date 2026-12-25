# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu kipi: giriş + 2FA, oturumlar, roller, CSRF, ajan akışı, taşıma paketi, AES kutusu, web arayüzü, CLI."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from conftest import make_fake_gsc_db, wait_for
from pcc import __version__, cli, compat
from pcc.__main__ import main
from pcc.app import create_app
from pcc.auth import totp_code, totp_step
from pcc.credentials import CredentialError
from pcc.crypto import AesGcmBox, CryptoError, decode_key, generate_key
from pcc.paths import AppPaths
from pcc.proclock import DataDirLock
from pcc.server_guard import SESSION_COOKIE, permitted
from pcc.services import RuntimeConfig, Services
from pcc.transfer import TransferError, apply_pending_import, export_package, record_import, stage_import

SERVER_URL = "https://pcc.ornek.test"
KEY = bytes(range(32))
PASSWORD = "Uzun-ve-Guclu-Parola-2026"
CSRF = {"X-PCC-Request": "1"}


@pytest.fixture(autouse=True)
def _turkish_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """Komut satırı Türkçe metinlerle denenir; dil seçimi ve İngilizcesi test_cli_lang.py'de."""
    monkeypatch.setenv("PCC_LANG", "tr")


def server_services(paths: AppPaths, *, web_dir: Path | None = None, key: bytes = KEY,
                    browser: bool = True) -> Services:
    s = Services(paths, RuntimeConfig(boot_id="sunucu000001", token="kullanilmayan-0123456789", mode="server",
                                      public_url=SERVER_URL, secret_key=key,
                                      web_dir=str(web_dir) if web_dir else None, browser_access=browser))
    s.init_storage()
    return s


@pytest.fixture
def ssvc(tmp_path: Path) -> Iterator[Services]:
    paths = AppPaths(tmp_path / "sunucu-veri")
    paths.ensure()
    s = server_services(paths)
    yield s
    s.stop_background()
    s.db.close_all()


@pytest.fixture
def sapp(ssvc: Services):
    return create_app(ssvc, start_background=False)


@pytest.fixture
def web(sapp) -> Iterator[TestClient]:
    with TestClient(sapp, base_url=SERVER_URL) as c:
        yield c


def add_user(svc: Services, name: str, role: str = "admin", **kw) -> dict:
    return svc.auth.create_user(name, PASSWORD, role=role, actor="test", **kw)


def rewind_totp(svc: Services, username: str) -> None:
    """Testlerde aynı 30 sn içinde birden çok giriş: kullanılmış adım kaydını geri al."""
    with svc.db.tx() as c:
        c.execute("UPDATE users SET totp_last_step=? WHERE username=?", (totp_step() - 2, username))


def enroll(c: TestClient, username: str, *, client: str = "browser") -> dict:
    r = c.post("/api/auth/login", json={"username": username, "password": PASSWORD, "client": client})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stage"] == "enroll"
    headers = dict(CSRF) if client == "browser" else {"Authorization": f"Bearer {body['token']}"}
    r = c.post("/api/auth/2fa/setup", headers=headers)
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    assert r.json()["qr_svg"].startswith("<?xml") or "<svg" in r.json()["qr_svg"]
    r = c.post("/api/auth/2fa/confirm", json={"code": totp_code(secret)}, headers=headers)
    assert r.status_code == 200, r.text
    return {"secret": secret, "recovery": r.json()["recovery_codes"], "headers": headers}


def login_full(c: TestClient, svc: Services, username: str, secret: str, *, client: str = "browser") -> dict:
    rewind_totp(svc, username)
    r = c.post("/api/auth/login", json={"username": username, "password": PASSWORD, "client": client})
    assert r.status_code == 200, r.text
    assert r.json()["stage"] == "totp"
    r = c.post("/api/auth/login/totp", json={"challenge": r.json()["challenge"], "code": totp_code(secret)})
    assert r.status_code == 200, r.text
    return r.json()


# --- giriş, 2FA, oturum -------------------------------------------------------------------------------------
def test_api_requires_login_and_status_is_public(web: TestClient) -> None:
    r = web.get("/api/auth/status")
    assert r.status_code == 200
    assert r.json() == {"mode": "server", "version": r.json()["version"], "login_required": True, "setup_done": False,
                        "min_client_version": compat.MIN_CLIENT_VERSION}
    assert web.get("/api/health/live").status_code == 200
    r = web.get("/api/projects")
    assert r.status_code == 401
    assert r.json()["detail"] == "Oturum açmanız gerekiyor"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-frame-options"] == "DENY"


def test_host_and_origin_are_checked(web: TestClient) -> None:
    assert web.get("/api/auth/status", headers={"Host": "kotu.ornek"}).status_code == 421
    assert web.get("/api/auth/status", headers={"Origin": "https://kotu.ornek"}).status_code == 403
    ok = web.get("/api/auth/status", headers={"Origin": SERVER_URL})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == SERVER_URL
    assert web.get("/api/auth/status", headers={"Origin": "http://tauri.localhost"}).status_code == 200
    pre = web.options("/api/projects", headers={"Origin": "http://tauri.localhost",
                                                "Access-Control-Request-Method": "POST"})
    assert pre.status_code == 204
    # İzinli kökene verilen ret yanıtı CORS başlığı taşır (masaüstü uygulaması 401'i okuyup giriş ekranına döner)
    denied = web.get("/api/auth/me", headers={"Origin": "http://tauri.localhost"})
    assert denied.status_code == 401
    assert denied.headers["access-control-allow-origin"] == "http://tauri.localhost"
    assert "access-control-allow-origin" not in web.get("/api/auth/me").headers
    # Konteyner içi sağlık kontrolü localhost ile gelir
    assert web.get("/api/health/live", headers={"Host": "127.0.0.1:8080"}).status_code == 200
    assert web.get("/api/health/live").headers["strict-transport-security"].startswith("max-age=")


def test_browser_enroll_flow_sets_httponly_cookie_and_gates_api(web: TestClient, ssvc: Services) -> None:
    add_user(ssvc, "yonetici")
    r = web.post("/api/auth/login", json={"username": "yonetici", "password": PASSWORD})
    assert r.status_code == 200
    assert "token" not in r.json()  # tarayıcıya belirteç gövdede verilmez
    set_cookie = r.headers["set-cookie"]
    assert SESSION_COOKIE in set_cookie and "HttpOnly" in set_cookie and "Secure" in set_cookie
    assert "samesite=strict" in set_cookie.lower()
    r = web.get("/api/projects")
    assert r.status_code == 403 and "2FA" in r.json()["detail"]
    assert web.get("/api/auth/me").json()["scope"] == "enroll"
    secret = web.post("/api/auth/2fa/setup", headers=CSRF).json()["secret"]
    bad = web.post("/api/auth/2fa/confirm", json={"code": "000000"}, headers=CSRF)
    assert bad.status_code == 400 and "doğrulanamadı" in bad.json()["detail"]
    r = web.post("/api/auth/2fa/confirm", json={"code": totp_code(secret)}, headers=CSRF)
    codes = r.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    assert web.get("/api/projects").status_code == 200
    me = web.get("/api/auth/me").json()
    assert me["scope"] == "full" and me["totp_enabled"] and me["recovery_codes_left"] == 10
    # Kurulu 2FA oturumdan yeniden kurulamaz (2FA'yı kapatıp hesabı parolaya düşürme yolu yok)
    again = web.post("/api/auth/2fa/setup", headers=CSRF)
    assert again.status_code == 400 and "zaten kurulu" in again.json()["detail"]
    assert ssvc.db.scalar("SELECT totp_enabled FROM users WHERE username='yonetici'") == 1
    # Kurtarma kodları ve 2FA anahtarı düz metin saklanmaz
    row = ssvc.db.one("SELECT totp_secret_blob FROM users WHERE username='yonetici'")
    assert secret.encode() not in row["totp_secret_blob"]
    stored = {r["code_hash"] for r in ssvc.db.query("SELECT code_hash FROM recovery_codes")}
    assert not stored & set(codes)


def test_cookie_mutations_need_csrf_header_bearer_does_not(web: TestClient, ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    r = web.post("/api/projects", json={"name": "Örnek Seyahat"})
    assert r.status_code == 403 and "CSRF" in r.json()["detail"]
    assert web.post("/api/projects", json={"name": "Örnek Seyahat"}, headers=CSRF).status_code == 201
    add_user(ssvc, "yonetici2")
    with TestClient(sapp, base_url=SERVER_URL) as desktop:
        enrolled = enroll(desktop, "yonetici2", client="desktop")
        assert not desktop.cookies  # masaüstü istemcisine çerez verilmez
        r = desktop.post("/api/projects", json={"name": "Örnek Umre"}, headers=enrolled["headers"])
        assert r.status_code == 201  # Bearer: çerez yok, CSRF başlığı gerekmez


def test_totp_login_rejects_wrong_and_replayed_codes(web: TestClient, ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    secret = enroll(web, "yonetici")["secret"]
    web.post("/api/auth/logout", headers=CSRF)
    assert web.get("/api/projects").status_code == 401
    rewind_totp(ssvc, "yonetici")
    ch = web.post("/api/auth/login", json={"username": "yonetici", "password": PASSWORD}).json()
    assert ch["stage"] == "totp" and "token" not in ch
    wrong = web.post("/api/auth/login/totp", json={"challenge": ch["challenge"], "code": "123456"})
    assert wrong.status_code == 401 and wrong.json()["detail"] == "Kullanıcı adı, parola ya da kod hatalı"
    code = totp_code(secret)
    assert web.post("/api/auth/login/totp", json={"challenge": ch["challenge"], "code": code}).status_code == 200
    assert web.get("/api/projects").status_code == 200
    # Aynı kod ikinci kez kullanılamaz (tekrar oynatma)
    with TestClient(sapp, base_url=SERVER_URL) as other:
        ch2 = other.post("/api/auth/login", json={"username": "yonetici", "password": PASSWORD}).json()
        r = other.post("/api/auth/login/totp", json={"challenge": ch2["challenge"], "code": code})
        assert r.status_code == 401


def test_recovery_code_login_is_single_use_and_notifies(web: TestClient, ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    codes = enroll(web, "yonetici")["recovery"]
    with TestClient(sapp, base_url=SERVER_URL) as other:
        ch = other.post("/api/auth/login", json={"username": "yonetici", "password": PASSWORD}).json()
        r = other.post("/api/auth/login/totp", json={"challenge": ch["challenge"], "code": codes[0].upper()})
        assert r.status_code == 200 and r.json()["recovery_codes_left"] == 9
        ch = other.post("/api/auth/login", json={"username": "yonetici", "password": PASSWORD}).json()
        again = other.post("/api/auth/login/totp", json={"challenge": ch["challenge"], "code": codes[0]})
        assert again.status_code == 401
    note = ssvc.db.one("SELECT title_tr, severity FROM notifications WHERE kind='auth.recovery_used'")
    assert note and note["severity"] == "warning"


def test_login_rate_limit(web: TestClient, ssvc: Services) -> None:
    add_user(ssvc, "yonetici")
    for _ in range(5):
        r = web.post("/api/auth/login", json={"username": "yonetici", "password": "yanlis-parola-123"})
        assert r.status_code == 401
    r = web.post("/api/auth/login", json={"username": "yonetici", "password": PASSWORD})
    assert r.status_code == 429
    assert r.headers["retry-after"] == "900"
    assert "15 dakika" in r.json()["detail"]
    # Bilinmeyen kullanıcı da aynı genel hata (hesap var/yok sızdırılmaz)
    r = web.post("/api/auth/login", json={"username": "yok-boyle-biri", "password": "yanlis-parola-123"})
    assert r.status_code == 401 and r.json()["detail"] == "Kullanıcı adı, parola ya da kod hatalı"
    denied = ssvc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='auth.login' AND result='denied'")
    assert denied >= 6


def test_roles_and_permissions(ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    add_user(ssvc, "duzenleyici", role="editor")
    add_user(ssvc, "izleyici", role="viewer")
    clients = {}
    for name in ("yonetici", "duzenleyici", "izleyici"):
        c = TestClient(sapp, base_url=SERVER_URL)
        c.__enter__()
        enroll(c, name)
        clients[name] = c
    try:
        a, e, v = clients["yonetici"], clients["duzenleyici"], clients["izleyici"]
        assert v.get("/api/projects").status_code == 200
        r = v.post("/api/projects", json={"name": "X"}, headers=CSRF)
        assert r.status_code == 403 and r.json()["detail"] == "Bu işlem için yetkiniz yok"
        # Proje ekleme/ayar yöneticide (adresler sunucunun nereye istek atacağını belirler)
        assert e.post("/api/projects", json={"name": "Örnek Seyahat"}, headers=CSRF).status_code == 403
        assert a.post("/api/projects", json={"name": "Örnek Seyahat"}, headers=CSRF).status_code == 201
        assert e.post("/api/projects/1/crawl", json={}, headers=CSRF).status_code != 403
        assert e.patch("/api/settings", json={"changes": {}}, headers=CSRF).status_code == 403
        assert e.get("/api/users").status_code == 403
        assert v.get("/api/users").status_code == 403
        assert a.get("/api/users").status_code == 200
        assert len(a.get("/api/users").json()) == 3
        # Kendi oturumu/parolası her rolde açık
        assert v.get("/api/auth/sessions").status_code == 200
        # Denetim kaydında aktör kullanıcı adıdır
        actor = ssvc.db.scalar("SELECT actor FROM audit_logs WHERE action='project.create' ORDER BY id DESC LIMIT 1")
        assert actor == "yonetici"
    finally:
        for c in clients.values():
            c.__exit__(None, None, None)


def test_editor_is_default_deny() -> None:
    """Güvenlik denetimi 2026-10-21: düzenleyici yalnız açıkça izin verilen yolları değiştirir."""
    # okuması da yalnız yöneticide
    for path in ("/api/backups", "/api/transfer/exports/x.zip", "/api/credentials", "/api/agents/list"):
        assert not permitted("editor", "GET", path) and not permitted("viewer", "GET", path), path
        assert permitted("admin", "GET", path)
    # yönetici işi: Coolify (anahtar sızdırma), gönderimler, ajan belirteci, iş kuyruğu iptali, kural laboratuvarı
    for path in ("/api/coolify/servers/1", "/api/coolify/test", "/api/indexing/batches", "/api/projects",
                 "/api/projects/1", "/api/projects/1/hosts", "/api/projects/1/connections", "/api/agents/register",
                 "/api/rule-lab/run", "/api/backups", "/api/transfer/export", "/api/jobs/5/cancel",
                 "/api/tasks/3/approve", "/api/projects/1/indexing/inspect", "/api/projects/1/geo/log-import",
                 "/api/gsc/sitemap-submissions/2/submit", "/api/discovery/apply", "/api/yeni-uc-nokta"):
        assert not permitted("editor", "POST", path), path
        assert not permitted("editor", "PATCH", path), path
        assert permitted("admin", "POST", path)
    # düzenleyicinin günlük işi
    for path in ("/api/projects/1/crawl", "/api/tasks/3/transition", "/api/findings/9/create-task",
                 "/api/calendar/items", "/api/notifications/read", "/api/projects/1/indexing/reasons/solve",
                 "/api/strategies/import", "/api/jobs"):
        assert permitted("editor", "POST", path), path
        assert not permitted("viewer", "POST", path), path


def test_editor_cannot_start_admin_jobs(ssvc: Services, sapp) -> None:
    add_user(ssvc, "duzenleyici", role="editor")
    with TestClient(sapp, base_url=SERVER_URL) as c:
        info = enroll(c, "duzenleyici", client="desktop")
        h = info["headers"]
        for kind in ("crawl.nightly", "backup.create", "gsc.refresh", "indexing.google_report"):
            r = c.post("/api/jobs", json={"kind": kind, "payload": {}}, headers=h)
            assert r.status_code in (400, 403), (kind, r.text)
            assert r.status_code == 403 or "elle başlatılamaz" in r.json()["detail"]


def test_coolify_token_never_sent_to_changed_url(ssvc: Services) -> None:
    from pcc.coolify import CoolifyError

    ssvc.credentials.put("coolify:1", "coolify_token", "gizli-coolify-anahtari", {})
    with ssvc.db.tx() as c:
        c.execute("INSERT INTO coolify_servers(id, name, base_url, credential_label, enabled, created_at, updated_at)"
                  " VALUES (1, 'H1', 'https://coolify.ornek.test', 'coolify:1', 1, '2026-10-21', '2026-10-21')")
    sent = []
    ssvc.coolify.test = lambda url, token: sent.append((url, token)) or {"version": "4", "app_count": 0}
    with pytest.raises(CoolifyError, match="anahtarını da"):
        ssvc.coolify.update_server(1, base_url="https://saldirgan.ornek")
    assert sent == []


def test_transfer_package_has_no_password_hashes(ssvc: Services) -> None:
    add_user(ssvc, "yonetici")
    info = export_package(ssvc)
    with zipfile.ZipFile(info["path"]) as z:
        raw = z.read("pcc.db")
    db = Path(info["path"]).with_suffix(".kontrol.db")
    db.write_bytes(raw)
    conn = sqlite3.connect(db)
    try:
        row = conn.execute("SELECT password_hash, totp_secret_blob, must_change_password FROM users").fetchone()
    finally:
        conn.close()
    db.unlink()
    assert row == ("!", None, 1)


def test_totp_failures_are_not_reset_by_correct_password(ssvc: Services) -> None:
    from pcc.auth import TOTP_FAIL_LIMIT, AuthError, RateLimited

    add_user(ssvc, "yonetici")
    secret = "JBSWY3DPEHPK3PXP"
    with ssvc.db.tx() as c:
        c.execute("UPDATE users SET totp_secret_blob=?, totp_enabled=1 WHERE username='yonetici'",
                  (ssvc.auth._seal_totp(1, secret),))
    for i in range(TOTP_FAIL_LIMIT):
        ch = ssvc.auth.login("yonetici", PASSWORD, kind="desktop", ip=f"203.0.113.{i}")  # her denemede yeni IP
        with pytest.raises(AuthError):
            ssvc.auth.login_second_factor(ch["challenge"], "000000", ip=f"203.0.113.{i}")
    ch = ssvc.auth.login("yonetici", PASSWORD, kind="desktop", ip="198.51.100.7")
    with pytest.raises(RateLimited):
        ssvc.auth.login_second_factor(ch["challenge"], totp_code(secret), ip="198.51.100.7")
    kinds = [r["kind"] for r in ssvc.notifications.list()]
    assert "auth.totp_failed" in kinds


def test_ipv6_rate_limit_key_is_per_64() -> None:
    from pcc.auth import ip_key

    assert ip_key("2001:db8:1:2:aaaa::1") == ip_key("2001:db8:1:2:bbbb::9")
    assert ip_key("2001:db8:1:3::1") != ip_key("2001:db8:1:2::1")
    assert ip_key("::ffff:203.0.113.5") == ip_key("203.0.113.5") == "ip:203.0.113.5"


def test_egress_blocks_internal_addresses() -> None:
    import socket as _socket

    from pcc import egress

    egress.enable(egress.parse_allow("10.9.0.0/16"))
    try:
        for ip in ("169.254.169.254", "127.0.0.1", "10.0.0.5", "172.17.0.1", "100.64.0.1", "::1"):
            assert egress.blocked(ip), ip
        assert not egress.blocked("10.9.1.2")  # izin listesi
        assert not egress.blocked("8.8.8.8")
        s = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        try:
            with pytest.raises(egress.EgressBlocked):
                s.connect(("169.254.169.254", 80))
        finally:
            s.close()
    finally:
        egress.disable()
    with pytest.raises(ValueError, match="PCC_EGRESS_ALLOW"):
        egress.parse_allow("kotu-deger")


def test_restore_revokes_sessions_and_agents(tmp_path: Path) -> None:
    from pcc.backup import _revoke_access

    db = tmp_path / "pcc.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE user_sessions(id INTEGER PRIMARY KEY, revoked_at TEXT)")
        c.execute("INSERT INTO user_sessions(id) VALUES (1)")
    _revoke_access(db)  # 'agents' tablosu yok: eski yedek, hata vermez
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT revoked_at FROM user_sessions").fetchone()[0] is not None


def test_admin_created_user_must_change_password(web: TestClient, ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    r = web.post("/api/users", json={"username": "ayse", "password": "Gecici-Parola-2026!", "role": "editor"},
                 headers=CSRF)
    assert r.status_code == 201 and r.json()["must_change_password"]
    with TestClient(sapp, base_url=SERVER_URL) as c:
        r = c.post("/api/auth/login", json={"username": "ayse", "password": "Gecici-Parola-2026!"})
        assert r.json()["stage"] == "enroll"
        secret = c.post("/api/auth/2fa/setup", headers=CSRF).json()["secret"]
        assert c.post("/api/auth/2fa/confirm", json={"code": totp_code(secret)}, headers=CSRF).status_code == 200
        r = c.get("/api/projects")
        assert r.status_code == 403 and "parolanızı değiştirin" in r.json()["detail"]
        assert c.get("/api/auth/me").json()["must_change_password"]
        weak = c.post("/api/auth/password", json={"current": "Gecici-Parola-2026!", "new": "kisa"}, headers=CSRF)
        assert weak.status_code == 400 and "8 karakter" in weak.json()["detail"]
        ok = c.post("/api/auth/password", json={"current": "Gecici-Parola-2026!", "new": "Yepyeni-Sifre-Degeri-77"},
                    headers=CSRF)
        assert ok.status_code == 200
        assert c.get("/api/projects").status_code == 200


def test_sessions_list_revoke_logout_and_disable(web: TestClient, ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    secret = enroll(web, "yonetici")["secret"]
    with TestClient(sapp, base_url=SERVER_URL) as laptop:
        session = login_full(laptop, ssvc, "yonetici", secret, client="desktop")
        assert session["token"].startswith("pcs_")
        bearer = {"Authorization": f"Bearer {session['token']}"}
        assert laptop.get("/api/projects", headers=bearer).status_code == 200
        sessions = web.get("/api/auth/sessions").json()
        assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
        other = next(s for s in sessions if not s["current"])
        assert web.delete(f"/api/auth/sessions/{other['id']}", headers=CSRF).status_code == 200
        assert laptop.get("/api/projects", headers=bearer).status_code == 401
    # Son yönetici devre dışı bırakılamaz
    uid = ssvc.auth.find_user("yonetici")["id"]
    r = web.patch(f"/api/users/{uid}", json={"disabled": True}, headers=CSRF)
    assert r.status_code == 400 and "Son etkin yönetici" in r.json()["detail"]
    assert web.post("/api/auth/logout", headers=CSRF).status_code == 200
    assert web.get("/api/projects").status_code == 401


def test_change_password_revokes_other_sessions(web: TestClient, ssvc: Services, sapp) -> None:
    add_user(ssvc, "yonetici")
    secret = enroll(web, "yonetici")["secret"]
    with TestClient(sapp, base_url=SERVER_URL) as laptop:
        token = login_full(laptop, ssvc, "yonetici", secret, client="desktop")["token"]
        r = web.post("/api/auth/password", json={"current": PASSWORD, "new": "Bambaska-Parola-2027"}, headers=CSRF)
        assert r.status_code == 200
        assert laptop.get("/api/projects", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        assert web.get("/api/projects").status_code == 200


def test_server_mode_blocks_local_only_operations(web: TestClient, ssvc: Services) -> None:
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    r = web.post("/api/discovery/scan", headers=CSRF)
    assert r.status_code == 400 and "yerel bilgisayarda" in r.json()["detail"]
    r = web.post("/api/system/shutdown", headers=CSRF)
    assert r.status_code == 400 and "uzaktan kapatılamaz" in r.json()["detail"]
    assert web.get("/api/agent-client").status_code == 400
    checks = {c["key"]: c for c in web.get("/api/health").json()["checks"]}
    assert checks["agents"]["status"] == "warning"
    assert checks["claude_cli"]["status"] == "not_configured"
    assert "legacy_gsc" not in checks  # eski araç bu sunucuda hiç kullanılmamış


def test_desktop_mode_has_no_accounts(client: TestClient) -> None:
    r = client.get("/api/auth/status")
    assert r.json()["mode"] == "desktop" and not r.json()["login_required"]
    r = client.post("/api/auth/login", json={"username": "x", "password": "y"})
    assert r.status_code == 400 and "yalnızca DevKubbe sunucusunda" in r.json()["detail"]


# --- yerel ajan ---------------------------------------------------------------------------------------------
def test_agent_protocol_legacy_snapshot(web: TestClient, ssvc: Services, sapp, tmp_path: Path) -> None:
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    reg = web.post("/api/agents/register", json={"name": "Masaüstü", "capabilities": ["legacy-gsc"]},
                   headers=CSRF)
    assert reg.status_code == 201
    token = reg.json()["token"]
    assert token.startswith("agt_")
    agent = {"Authorization": f"Bearer {token}"}
    # Eski veriyi sağlayabilen ajan var ama kopya henüz gelmedi: Sistem Sağlığı ajanı beklediğini söyler.
    checks = {c["key"]: c for c in web.get("/api/health").json()["checks"]}
    assert checks["legacy_gsc"]["status"] == "warning" and "yerel ajan" in checks["legacy_gsc"]["detail_tr"]
    job_id = web.post("/api/legacy/gsc/snapshot", headers=CSRF).json()["job_id"]
    job = ssvc.queue.get(job_id)
    assert job["agent_capability"] == "legacy-gsc"
    # Sunucunun kendi işçisi bu işi almaz (veri yalnızca masaüstünde)
    assert ssvc.queue.claim("sunucu000001", exclude_kinds=set(), busy_resources=set()) is None
    with TestClient(sapp, base_url=SERVER_URL) as a:
        assert a.post("/api/projects", headers=agent).status_code == 401  # ajan belirteci kullanıcı yerine geçmez
        assert web.post("/api/agent/heartbeat", json={}).status_code == 401  # kullanıcı oturumu ajan yerine geçmez
        assert a.post("/api/agent/heartbeat", json={"capabilities": ["legacy-gsc"], "version": __version__},
                      headers=agent).status_code == 200
        assert a.post("/api/agent/claim", json={"capabilities": ["baska"]}, headers=agent).status_code == 204
        claimed = a.post("/api/agent/claim", json={"capabilities": ["legacy-gsc"]}, headers=agent).json()
        assert claimed["id"] == job_id and claimed["kind"] == "legacy.gsc_snapshot"
        src = make_fake_gsc_db(tmp_path / "gsc.db", urls=6)
        snap = tmp_path / "kopya.db"
        counts = ssvc.legacy.capture(src, snap)
        r = a.post(f"/api/agent/jobs/{job_id}/progress", json={"progress": 0.3, "text": "x"}, headers=agent)
        assert r.json() == {"cancel": False}
        r = a.post(f"/api/agent/jobs/{job_id}/legacy-gsc", content=snap.read_bytes(),
                   headers={**agent, "Content-Type": "application/octet-stream",
                            "X-PCC-Source-Counts": json.dumps(counts)})
        assert r.status_code == 200, r.text
        # Bitmiş işe tekrar yazılamaz
        again = a.post(f"/api/agent/jobs/{job_id}/progress", json={"progress": 1}, headers=agent)
        assert again.status_code == 403
    assert ssvc.queue.get(job_id)["status"] == "completed"
    latest = ssvc.legacy.status()["latest"]
    assert latest["source_path"] == "yerel ajan: Masaüstü"
    assert Path(latest["snapshot_path"]).parent == ssvc.paths.legacy
    listed = web.get("/api/agents/list").json()
    assert listed[0]["online"] and listed[0]["version"] == __version__
    assert web.post(f"/api/agents/revoke/{listed[0]['id']}", headers=CSRF).status_code == 200
    with TestClient(sapp, base_url=SERVER_URL) as a:
        assert a.post("/api/agent/heartbeat", json={}, headers=agent).status_code == 401


def test_agent_client_end_to_end(web: TestClient, ssvc: Services, sapp, svc: Services, tmp_path: Path) -> None:
    """Masaüstü çekirdeğinin gerçek ajan döngüsü sunucuya bağlanır, işi alır, eski gsc.db kopyasını gönderir."""
    add_user(ssvc, "yonetici")
    enroll(web, "yonetici")
    token = web.post("/api/agents/register", json={"name": "Ofis PC", "capabilities": ["legacy-gsc"]},
                     headers=CSRF).json()["token"]
    job_id = web.post("/api/legacy/gsc/snapshot", headers=CSRF).json()["job_id"]
    svc.settings.update({"legacy.gsc_db_path": str(make_fake_gsc_db(tmp_path / "gsc.db", urls=4))})
    assert "legacy-gsc" in svc.agent_client.capabilities()

    def client() -> TestClient:
        return TestClient(sapp, base_url=SERVER_URL, headers={"Authorization": f"Bearer {svc.agent_client._token()}"})

    svc.agent_client._client = client  # type: ignore[method-assign]
    status = svc.agent_client.configure(SERVER_URL, token)
    try:
        assert status["configured"]
        assert wait_for(lambda: ssvc.queue.get(job_id)["status"] == "completed", timeout=30)
        assert wait_for(lambda: svc.agent_client.state["jobs_done"] == 1, timeout=10)
    finally:
        svc.agent_client.stop()
    assert ssvc.legacy.status()["history_rows"] == 4
    assert not list(svc.paths.cache.glob("ajan-gsc-*.db"))  # geçici kopya silindi
    # Belirteç düz metin saklanmaz ve durum yanıtında görünmez
    assert token not in json.dumps(svc.agent_client.status())
    blob = svc.db.scalar("SELECT secret_blob FROM credentials WHERE label='pcc-ajan-belirteci'")
    assert token.encode() not in blob
    off = svc.agent_client.disable()
    assert not off["configured"]


def test_agent_client_rejects_bad_server_urls(svc: Services) -> None:
    from pcc.agent_client import AgentClientError, validate_server_url

    assert validate_server_url("https://pcc.ornek.com/") == "https://pcc.ornek.com"
    assert validate_server_url("http://localhost:8080") == "http://localhost:8080"
    for bad in ("http://pcc.ornek.com", "ftp://x", "https://pcc.ornek.com/yol", "pcc.ornek.com"):
        with pytest.raises(AgentClientError):
            validate_server_url(bad)
    with pytest.raises(AgentClientError, match="agt_"):
        svc.agent_client.configure("https://pcc.ornek.com", "pcs_yanlis_belirtec_123")


# --- şifreleme ve kimlik bilgileri --------------------------------------------------------------------------
def test_aes_box_binds_context_and_key() -> None:
    box = AesGcmBox(KEY)
    blob = box.seal(b"gizli-deger", context="credential:a")
    assert box.open(blob, context="credential:a") == b"gizli-deger"
    assert b"gizli-deger" not in blob
    assert box.seal(b"gizli-deger", context="credential:a") != blob  # her seferinde yeni nonce
    with pytest.raises(CryptoError):
        box.open(blob, context="credential:b")
    with pytest.raises(CryptoError, match="başka bir sunucu anahtarıyla"):
        AesGcmBox(bytes(32)).open(blob, context="credential:a")
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(CryptoError):
        box.open(tampered, context="credential:a")
    assert box.keyed_hash("abcde-fghjk") == AesGcmBox(KEY).keyed_hash("abcde-fghjk")
    assert box.keyed_hash("abcde-fghjk") != AesGcmBox(bytes(32)).keyed_hash("abcde-fghjk")
    with pytest.raises(CryptoError):
        AesGcmBox(b"kisa")


def test_credentials_in_server_mode(ssvc: Services) -> None:
    ssvc.credentials.put("gsc-oauth", "oauth", "cok-gizli-yenileme-belirteci")
    row = ssvc.db.one("SELECT secret_blob, protection FROM credentials WHERE label='gsc-oauth'")
    assert row["protection"] == "aesgcm-v1"
    assert b"cok-gizli" not in row["secret_blob"]
    assert ssvc.credentials.get_secret("gsc-oauth") == "cok-gizli-yenileme-belirteci"
    listed = ssvc.credentials.list()
    assert listed[0]["usable"] and "secret" not in json.dumps(listed)
    # Masaüstünden (DPAPI) gelmiş bir kayıt sunucuda çözülemez: açık mesajla yeniden girilmesi istenir
    with ssvc.db.tx() as c:
        c.execute("UPDATE credentials SET protection='dpapi' WHERE label='gsc-oauth'")
    with pytest.raises(CredentialError, match="yeniden"):
        ssvc.credentials.get_secret("gsc-oauth")


def test_server_requires_secret_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PCC_SECRET_KEY", raising=False)
    monkeypatch.delenv("PCC_SECRET_KEY_FILE", raising=False)
    paths = AppPaths(tmp_path / "v")
    with pytest.raises(CryptoError, match="PCC_SECRET_KEY"):
        Services(paths, RuntimeConfig(boot_id="b", token="t" * 20, mode="server"))
    key_file = tmp_path / "anahtar.txt"
    key_file.write_text(generate_key(), encoding="ascii")
    monkeypatch.setenv("PCC_SECRET_KEY_FILE", str(key_file))
    s = Services(paths, RuntimeConfig(boot_id="b", token="t" * 20, mode="server"))
    assert isinstance(s.secret_box, AesGcmBox)


# --- web arayüzü --------------------------------------------------------------------------------------------
def test_static_ui_is_served_with_csp(tmp_path: Path) -> None:
    web_dir = tmp_path / "web"
    (web_dir / "assets").mkdir(parents=True)
    (web_dir / "index.html").write_text("<!doctype html><title>DevKubbe</title><div id=root></div>", encoding="utf-8")
    (web_dir / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    paths = AppPaths(tmp_path / "v")
    paths.ensure()
    s = server_services(paths, web_dir=web_dir)
    try:
        with TestClient(create_app(s, start_background=False), base_url=SERVER_URL) as c:
            r = c.get("/")
            assert r.status_code == 200 and "<title>DevKubbe</title>" in r.text
            csp = r.headers["content-security-policy"]
            assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "script-src 'self'" in csp
            assert c.get("/assets/app.js").status_code == 200
            assert c.get("/api/projects").status_code == 401  # API statik dosyaların arkasında kalmaz
            assert c.get("/", headers={"Host": "kotu.ornek"}).status_code == 421
    finally:
        s.db.close_all()


def test_browser_access_off_allows_only_desktop_and_blocks_indexing(tmp_path: Path) -> None:
    """Varsayılan sunucu: web arayüzü yok, tarayıcı girişi/çerez/kendi kökeni reddedilir; masaüstü (Bearer +
    Tauri kökeni) çalışır; her yanıt arama motoruna kapalıdır."""
    web_dir = tmp_path / "web"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<!doctype html><title>DevKubbe</title>", encoding="utf-8")
    paths = AppPaths(tmp_path / "v")
    paths.ensure()
    s = server_services(paths, web_dir=web_dir, browser=False)
    add_user(s, "yonetici")
    try:
        with TestClient(create_app(s, start_background=False), base_url=SERVER_URL) as c:
            assert c.get("/").status_code == 404  # web_dir verilse bile arayüz sunulmaz
            r = c.get("/robots.txt")
            assert r.status_code == 200 and r.text == "User-agent: *\nDisallow: /\n"
            for resp in (r, c.get("/"), c.get("/api/projects"), c.get("/api/health/live")):
                assert "noindex" in resp.headers["x-robots-tag"]
            r = c.post("/api/auth/login", json={"username": "yonetici", "password": PASSWORD, "client": "browser"})
            assert r.status_code == 400 and "masaüstü" in r.json()["detail"]
            assert SESSION_COOKIE not in r.cookies
            # Kendi alan adından gelen tarayıcı isteği köken olarak kabul edilmez
            r = c.get("/api/auth/status", headers={"Origin": SERVER_URL})
            assert r.status_code == 403
            # Masaüstü uygulaması: Tauri kökeni + Bearer
            tauri = {"Origin": "http://tauri.localhost"}
            info = enroll(c, "yonetici", client="desktop")
            token = info["headers"]["Authorization"]
            r = c.get("/api/projects", headers={**tauri, "Authorization": token})
            assert r.status_code == 200
            assert r.headers["access-control-allow-origin"] == "http://tauri.localhost"
            # Aynı belirteç çerezle gönderilirse okunmaz
            c.cookies.set(SESSION_COOKIE, token.removeprefix("Bearer "))
            assert c.get("/api/projects").status_code == 401
    finally:
        s.db.close_all()


# --- taşıma paketi ------------------------------------------------------------------------------------------
def _desktop_with_data(svc: Services, tmp_path: Path) -> None:
    svc.projects.create({"name": "Örnek Seyahat", "primary_domain": "www.ornekseyahat.com"})
    svc.credentials.put("gsc-oauth", "oauth", "masaustu-gizli-deger")
    svc.settings.update({"legacy.gsc_db_path": str(make_fake_gsc_db(tmp_path / "gsc.db", urls=5))})
    svc.legacy.snapshot()
    svc.legacy.snapshot()
    svc.backups.create("manual")


def test_transfer_roundtrip_desktop_to_server(svc: Services, tmp_path: Path) -> None:
    _desktop_with_data(svc, tmp_path)
    info = export_package(svc)
    package = Path(info["path"])
    with zipfile.ZipFile(package) as z:
        names = set(z.namelist())
        manifest = json.loads(z.read("manifest.json"))
        assert "pcc.db" in names and any(n.startswith("legacy/gsc-") for n in names)
        with z.open("pcc.db") as fh:
            raw = fh.read()
    assert b"masaustu-gizli-deger" not in raw
    assert manifest["format"] == "pcc-tasima/v1" and manifest["counts"]["projects"] == 1
    assert "credentials" in manifest["excluded"]

    target = AppPaths(tmp_path / "sunucu")
    target.ensure()
    staged = stage_import(target, package)
    assert staged["integrity"] == "ok"
    assert not target.db.exists()  # hazırlık çalışan veritabanına dokunmaz
    result = apply_pending_import(target)
    assert result and result["ok"], result
    s = server_services(target)
    try:
        record_import(s, result)
        assert [p["name"] for p in s.projects.list()] == ["Örnek Seyahat"]
        assert s.db.scalar("SELECT count(*) FROM credentials") == 0
        latest = s.legacy.status()["latest"]
        assert Path(latest["snapshot_path"]).is_file()
        assert Path(latest["snapshot_path"]).parent == target.legacy
        assert s.db.scalar("SELECT count(*) FROM legacy_imports WHERE removed_at IS NULL") == 1
        assert s.db.scalar("SELECT count(*) FROM backups WHERE removed_at IS NULL") == 0
        assert s.audit.verify_chain()["ok"]
        assert s.db.scalar("SELECT count(*) FROM audit_logs WHERE action='transfer.import' AND result='ok'") == 1
        assert s.legacy.properties()  # eski GSC verisi sunucuda okunabiliyor
    finally:
        s.db.close_all()
    assert not target.import_marker.exists() and not target.import_staging.exists()


def test_transfer_refuses_non_empty_target_and_bad_packages(svc: Services, ssvc: Services, tmp_path: Path) -> None:
    _desktop_with_data(svc, tmp_path)
    package = Path(export_package(svc)["path"])
    ssvc.auth.create_user("yonetici", PASSWORD, role="admin")
    with pytest.raises(TransferError, match="boş bir DevKubbe"):
        stage_import(ssvc.paths, package)
    target = AppPaths(tmp_path / "bos")
    target.ensure()
    # Kurcalanmış veritabanı özeti
    bad = tmp_path / "kurcalanmis.zip"
    with zipfile.ZipFile(package) as src, zipfile.ZipFile(bad, "w") as dst:
        for item in src.infolist():
            data = src.read(item)
            if item.filename == "manifest.json":
                m = json.loads(data)
                m["db_sha256"] = "0" * 64
                data = json.dumps(m).encode()
            dst.writestr(item, data)
    with pytest.raises(TransferError, match="özeti uyuşmuyor"):
        stage_import(target, bad)
    # Beklenmeyen dosya
    extra = tmp_path / "fazla.zip"
    with zipfile.ZipFile(package) as src, zipfile.ZipFile(extra, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item))
        dst.writestr("../kotu.txt", "x")
    with pytest.raises(TransferError, match="beklenmeyen"):
        stage_import(target, extra)
    # Daha yeni bir sürümün şeması
    newer = tmp_path / "yeni.zip"
    work = tmp_path / "yeni.db"
    with zipfile.ZipFile(package) as src:
        work.write_bytes(src.read("pcc.db"))
        m = json.loads(src.read("manifest.json"))
        legacy = [n for n in src.namelist() if n.startswith("legacy/")]
        legacy_data = {n: src.read(n) for n in legacy}
    with sqlite3.connect(work) as c:
        c.execute("INSERT INTO schema_migrations VALUES (99, '0099_gelecek.sql', 'x', '2027-01-01T00:00:00Z')")
    m["db_sha256"] = hashlib.sha256(work.read_bytes()).hexdigest()
    with zipfile.ZipFile(newer, "w") as dst:
        dst.writestr("manifest.json", json.dumps(m))
        dst.write(work, "pcc.db")
        for n, data in legacy_data.items():
            dst.writestr(n, data)
    with pytest.raises(TransferError, match="daha yeni bir DevKubbe"):
        stage_import(target, newer)
    assert not target.import_marker.exists() and not target.import_staging.exists()
    assert not target.db.exists()


def test_transfer_import_cli_stages_while_core_runs(svc: Services, tmp_path: Path,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    _desktop_with_data(svc, tmp_path)
    package = Path(export_package(svc)["path"])
    target = AppPaths(tmp_path / "hedef")
    target.ensure()
    lock = DataDirLock(target.core_lock)
    assert lock.acquire()  # "çalışan çekirdek"
    try:
        assert not DataDirLock(target.core_lock).acquire()
        code = main(["--data-dir", str(target.root), "transfer", "import", str(package)])
        out = capsys.readouterr().out
        assert code == 0 and "yeniden başlatıldığında uygulanacak" in out
        assert target.import_marker.exists() and not target.db.exists()
    finally:
        lock.release()
    result = apply_pending_import(target)  # çekirdek açılışında olduğu gibi
    assert result and result["ok"]
    with sqlite3.connect(target.db) as c:
        assert c.execute("SELECT count(*) FROM projects").fetchone()[0] == 1


def test_transfer_import_cli_applies_when_core_stopped(svc: Services, tmp_path: Path,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    _desktop_with_data(svc, tmp_path)
    package = Path(export_package(svc)["path"])
    target = AppPaths(tmp_path / "hedef")
    code = main(["--data-dir", str(target.root), "transfer", "import", str(package)])
    out = capsys.readouterr().out
    assert code == 0 and "içe alındı" in out
    with sqlite3.connect(target.db) as c:
        assert c.execute("SELECT count(*) FROM projects").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM audit_logs WHERE action='transfer.import'").fetchone()[0] == 1
    # İkinci kez: hedef artık dolu, hiçbir şey ezilmez
    code = main(["--data-dir", str(target.root), "transfer", "import", str(package)])
    assert code == 1 and "boş bir DevKubbe" in capsys.readouterr().err


# --- komut satırı ve ayarlar --------------------------------------------------------------------------------
def _cli(monkeypatch: pytest.MonkeyPatch, data: Path, *argv: str, password: str | None = None) -> int:
    monkeypatch.setenv("PCC_SECRET_KEY", base64.b64encode(KEY).decode())
    if password is not None:
        monkeypatch.setenv("PCC_NEW_PASSWORD", password)
    return main(["--mode", "server", "--data-dir", str(data), *argv])


def test_cli_user_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                           capsys: pytest.CaptureFixture[str]) -> None:
    data = tmp_path / "sunucu"
    assert _cli(monkeypatch, data, "user", "list") == 0
    assert "Henüz kullanıcı yok" in capsys.readouterr().out
    assert _cli(monkeypatch, data, "user", "add", "murat", "--role", "admin", password=PASSWORD) == 0
    assert "Kullanıcı oluşturuldu: murat (Yönetici)" in capsys.readouterr().out
    assert _cli(monkeypatch, data, "user", "add", "zayif", password="123") == 1
    assert "8 karakter" in capsys.readouterr().err
    assert _cli(monkeypatch, data, "user", "list") == 0
    out = capsys.readouterr().out
    assert "murat" in out and "Yönetici" in out and "kapalı" in out
    assert _cli(monkeypatch, data, "user", "disable", "murat") == 1
    assert "Son etkin yönetici" in capsys.readouterr().err
    assert _cli(monkeypatch, data, "user", "reset-password", "murat") == 0
    assert "Geçici parola" in capsys.readouterr().out
    assert _cli(monkeypatch, data, "user", "reset-2fa", "yok-boyle") == 1
    assert "bulunamadı" in capsys.readouterr().err
    # Masaüstü kipinde hesap yoktur
    monkeypatch.setenv("PCC_NEW_PASSWORD", PASSWORD)
    assert main(["--mode", "desktop", "--data-dir", str(data), "user", "list"]) == 1
    assert "yalnızca sunucu kipinde" in capsys.readouterr().err
    # Denetim kaydı: komut satırı aktörüyle
    with sqlite3.connect(Path(data) / "data" / "pcc.db") as c:
        actors = {r[0] for r in c.execute("SELECT actor FROM audit_logs WHERE action LIKE 'user.%'")}
    assert actors == {"komut-satiri"}


def test_cli_secret_key_and_missing_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["secret-key"]) == 0
    captured = capsys.readouterr()
    assert len(decode_key(captured.out.strip())) == 32
    assert "PCC_SECRET_KEY" in captured.err
    monkeypatch.delenv("PCC_SECRET_KEY", raising=False)
    monkeypatch.delenv("PCC_SECRET_KEY_FILE", raising=False)
    assert main(["--mode", "server", "--data-dir", str(tmp_path / "v"), "user", "list"]) == 1
    assert "PCC_SECRET_KEY" in capsys.readouterr().err


def test_server_settings_from_environment() -> None:
    args = SimpleNamespace(host=None, port=None)
    s = cli.server_settings(args, {})
    assert (s.host, s.port, s.public_url, s.forwarded_allow_ips) == ("0.0.0.0", 8080, None, "127.0.0.1")
    s = cli.server_settings(args, {"PCC_PUBLIC_URL": "https://pcc.ornek.com/", "PCC_PORT": "9000",
                                   "PCC_ALLOWED_ORIGINS": "https://panel.ornek.com, http://localhost:1420",
                                   "PCC_ALLOWED_HOSTS": "pcc-core,PCC.ic", "PCC_WEB_DIR": "/app/web",
                                   "PCC_FORWARDED_ALLOW_IPS": "10.0.0.0/8"})
    assert s.public_url == "https://pcc.ornek.com" and s.port == 9000
    assert s.origins == {"https://panel.ornek.com", "http://localhost:1420"}
    assert s.hosts == {"pcc-core", "pcc.ic"} and s.web_dir == "/app/web" and s.forwarded_allow_ips == "10.0.0.0/8"
    for env, message in (({"PCC_PUBLIC_URL": "http://pcc.ornek.com"}, "https://"),
                         ({"PCC_PORT": "abc"}, "sayı"), ({"PCC_PORT": "70000"}, "1–65535"),
                         ({"PCC_ALLOWED_ORIGINS": "pcc.ornek.com"}, "geçerli bir kaynak"),
                         ({"PCC_ALLOWED_HOSTS": "kotu/host"}, "geçerli bir alan adı")):
        with pytest.raises(ValueError, match=message):
            cli.server_settings(args, env)


def test_serve_rejects_bad_config_before_touching_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PCC_PUBLIC_URL", "http://pcc.ornek.com")
    assert main(["--mode", "server", "--data-dir", str(tmp_path / "v")]) == 2
    assert "PCC_PUBLIC_URL" in capsys.readouterr().err
    assert not (tmp_path / "v").exists()
    assert main(["--data-dir", str(tmp_path / "m"), "--host", "0.0.0.0"]) == 2
    assert "127.0.0.1" in capsys.readouterr().err


def test_data_dir_lock_is_exclusive(tmp_path: Path) -> None:
    path = tmp_path / "veri" / "cekirdek.lock"
    first, second = DataDirLock(path), DataDirLock(path)
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


def test_tokens_are_masked_in_logs() -> None:
    from pcc.logsetup import redact

    text = redact("oturum pcs_AbCdEfGhIjKlMnOpQrStUv12 ajan agt_ZYXWVUTSRQPONMLKJIHGF")
    assert "AbCdEf" not in text and "ZYXWVU" not in text
    assert "pcs_***" in text and "agt_***" in text


def test_desktop_core_refuses_second_instance_on_same_data(tmp_path: Path,
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    paths = AppPaths(tmp_path / "v")
    paths.ensure()
    lock = DataDirLock(paths.core_lock)
    assert lock.acquire()
    try:
        assert main(["--data-dir", str(paths.root), "--print-openapi"]) == 3
        assert "başka bir DevKubbe çekirdeği" in capsys.readouterr().err
    finally:
        lock.release()
