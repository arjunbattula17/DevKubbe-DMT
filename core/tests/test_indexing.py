# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 19: İndeksleme ve sitemap — OAuth, Search Console/Bing/Yandex istemcileri, gsc-panel'den aktarma, aday
seçimi, onaylı gönderim partileri ve API. Hiçbir test gerçek ağa çıkmaz (httpx2.MockTransport, FakeRequester)."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import time
import urllib.request
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

from conftest import make_fake_gsc_db, wait_for
from pcc.gsc.client import DisabledGscClient, FakeGscClient, GscAuthError, GscQuotaError, RealGscClient
from pcc.indexing.bing import BingClient, BingError, iso_date
from pcc.indexing.chrome import BOX_JS, RESULT_JS, FakeRequester
from pcc.indexing.google_auth import TOKEN_URI, GoogleAuthError, parse_client_secret
from pcc.indexing.service import IndexingError
from pcc.indexing.yandex import YandexClient, YandexError, clean_token, host_name
from pcc.server_guard import permitted
from pcc.services import Services
from pcc.settings import SettingsError
from pcc.timeutil import iso, now_iso, pacific_date, parse_iso, utcnow

PROPERTY = "sc-domain:ornek.com"
CLIENT_SECRET = json.dumps({"installed": {"client_id": "123-abc.apps.googleusercontent.com",
                                          "client_secret": "GOCSPX-gizli-istemci-0001", "project_id": "pcc-test"}})
ACCESS = "ya29.erisim-belirteci-0001"
REFRESH = "1//yenile-belirteci-0001"
BING_KEY = "0123456789abcdef0123456789abcdef"
BING_KEY_2 = "fedcba9876543210fedcba9876543210"
YANDEX_TOKEN = "y0_AgAAAAAyandexbelirteci0001"
SECRETS = ("GOCSPX-gizli-istemci-0001", ACCESS, REFRESH, BING_KEY, BING_KEY_2, YANDEX_TOKEN)

Handler = Callable[[httpx2.Request], httpx2.Response]


def make_project(svc: Services, *, domain: str = "ornek.com", prop: str | None = PROPERTY) -> int:
    connections = [{"kind": "gsc", "config": {"property": prop}}] if prop else []
    return svc.projects.create({"name": domain, "primary_domain": domain, "connections": connections})["id"]


def add_page(svc: Services, pid: int, url: str, *, in_sitemap: int = 1, state: str = "ok",
             first_seen: str | None = None) -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO pages(project_id, url, path, sources_json, in_sitemap, in_gsc, first_seen_at,"
                  " last_seen_at, state) VALUES (?, ?, ?, '[]', ?, 0, ?, ?, ?)",
                  (pid, url, urlsplit(url).path, in_sitemap, first_seen or now, now, state))


def connect_google(svc: Services) -> None:
    svc.indexing.google.set_client_secret(CLIENT_SECRET)
    svc.indexing.google._store_token({"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
                                      "scope": "https://www.googleapis.com/auth/webmasters openid email"})


def use_transport(svc: Services, handler: Handler) -> list[httpx2.Request]:
    seen: list[httpx2.Request] = []

    def wrapped(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return handler(request)

    t = httpx2.MockTransport(wrapped)
    svc.indexing.transport = t
    svc.indexing.google.transport = t
    svc.indexing._drop_gsc_client()
    return seen


def id_token(email: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).rstrip(b"=").decode()
    return f"eyJhbGciOiJub25lIn0.{body}.imza"


def fake_legacy(tmp_path: Path, svc: Services, rows: list[dict[str, Any]], *, panel_used: int | None = None,
                motor: list[tuple[str, str, str, int, str | None]] | None = None) -> None:
    """gsc-panel'in gsc.db'sinin küçük kopyası; PCC onu yalnız salt-okunur kopyalar (svc.legacy.snapshot)."""
    src = make_fake_gsc_db(tmp_path / "gsc.db", urls=0)
    c = sqlite3.connect(src)
    c.execute("ALTER TABLE urller ADD COLUMN istek_tarihi TEXT")
    for r in rows:
        cols = ["site", *r.keys()]
        c.execute(f"INSERT INTO urller({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                  (PROPERTY, *r.values()))
    if panel_used is not None:
        c.execute("INSERT INTO onbellek(anahtar, veri, zaman) VALUES (?, ?, ?)",
                  (f"kota:dizine_ekle:{pacific_date()}", json.dumps(panel_used), now_iso()))
    if motor is not None:
        c.execute("CREATE TABLE motor_url(motor TEXT, site TEXT, url TEXT, aramada INTEGER, istek_tarihi TEXT)")
        c.executemany("INSERT INTO motor_url VALUES (?, ?, ?, ?, ?)", motor)
    c.commit()
    c.close()
    svc.settings.update({"legacy.gsc_db_path": str(src)})
    svc.legacy.snapshot()


def not_indexed(url: str, **extra: Any) -> dict[str, Any]:
    return {"url": url, "kaynak": "sitemap", "aktif": 1, "karar": "NEUTRAL",
            "kapsam": "Keşfedildi - şu anda dizine eklenmemiş", "son_denetim": "2026-10-14T10:00:00", **extra}


# --- OAuth ---------------------------------------------------------------------------------------------------


def test_client_secret_only_installed_type() -> None:
    assert parse_client_secret(CLIENT_SECRET)["project_id"] == "pcc-test"
    with pytest.raises(GoogleAuthError, match="web"):
        parse_client_secret(json.dumps({"web": {"client_id": "x", "client_secret": "y"}}))
    with pytest.raises(GoogleAuthError, match="hizmet hesabı"):
        parse_client_secret(json.dumps({"type": "service_account"}))
    with pytest.raises(GoogleAuthError):
        parse_client_secret("{bozuk")


def test_token_refresh_uses_refresh_token_and_keeps_it(svc: Services) -> None:
    connect_google(svc)
    g = svc.indexing.google

    def handler(request: httpx2.Request) -> httpx2.Response:
        form = parse_qs(request.content.decode())
        assert str(request.url) == TOKEN_URI
        assert form["grant_type"] == ["refresh_token"] and form["refresh_token"] == [REFRESH]
        return httpx2.Response(200, json={"access_token": "ya29.yeni-0002", "expires_in": 3600})

    seen = use_transport(svc, handler)
    g.invalidate()
    assert g.access_token() == "ya29.yeni-0002"
    assert len(seen) == 1
    stored = json.loads(svc.credentials.get_secret("google-oauth-token"))
    assert stored["refresh_token"] == REFRESH  # Google yenilemede yeni refresh_token göndermez; eskisi korunur
    st = g.status()
    assert st["connected"] and st["can_submit_sitemaps"]
    assert not any(s in json.dumps(st) for s in SECRETS)


def test_token_refresh_invalid_grant_message(svc: Services) -> None:
    connect_google(svc)
    use_transport(svc, lambda r: httpx2.Response(400, json={"error": "invalid_grant"}))
    svc.indexing.google.invalidate()
    with pytest.raises(GoogleAuthError, match="yeniden giriş"):
        svc.indexing.google.access_token()


def test_loopback_login_flow_exchanges_code_with_pkce(svc: Services) -> None:
    svc.indexing.google.set_client_secret(CLIENT_SECRET)
    opened: list[str] = []
    svc.indexing.google.open_browser = opened.append
    forms: list[dict[str, list[str]]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        forms.append(parse_qs(request.content.decode()))
        return httpx2.Response(200, json={"access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
                                          "scope": "https://www.googleapis.com/auth/webmasters openid email",
                                          "id_token": id_token("kisi@ornek.com")})

    use_transport(svc, handler)
    login = svc.indexing.google.start_login(timeout=10)
    assert login["state"] == "waiting" and opened
    q = parse_qs(urlsplit(opened[0]).query)
    assert q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"]
    assert "webmasters" in q["scope"][0] and "webmasters.readonly" not in q["scope"][0]
    redirect = q["redirect_uri"][0]
    assert redirect.startswith("http://127.0.0.1:")
    with urllib.request.urlopen(f"{redirect}?code=kod-123&state={q['state'][0]}", timeout=5) as r:
        assert r.status == 200
    assert wait_for(lambda: svc.indexing.google.status()["login"]["state"] == "done", 5)
    assert forms[0]["grant_type"] == ["authorization_code"] and forms[0]["code"] == ["kod-123"]
    assert forms[0]["code_verifier"][0]
    st = svc.indexing.google.status()
    assert st["connected"] and st["email"] == "kisi@ornek.com"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='google.login'") == 1


def test_login_rejects_wrong_state(svc: Services) -> None:
    svc.indexing.google.set_client_secret(CLIENT_SECRET)
    opened: list[str] = []
    svc.indexing.google.open_browser = opened.append
    use_transport(svc, lambda r: httpx2.Response(500))
    svc.indexing.google.start_login(timeout=10)
    redirect = parse_qs(urlsplit(opened[0]).query)["redirect_uri"][0]
    with urllib.request.urlopen(f"{redirect}?code=kod&state=sahte", timeout=5):
        pass
    assert wait_for(lambda: svc.indexing.google.status()["login"]["state"] == "error", 5)
    assert "state" in svc.indexing.google.status()["login"]["error_tr"]
    assert not svc.indexing.google.connected()


def test_login_refuses_token_without_search_console_scope(svc: Services) -> None:
    svc.indexing.google.set_client_secret(CLIENT_SECRET)
    opened: list[str] = []
    svc.indexing.google.open_browser = opened.append
    use_transport(svc, lambda r: httpx2.Response(200, json={
        "access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
        "scope": "https://www.googleapis.com/auth/userinfo.email openid", "id_token": id_token("kisi@ornek.com")}))
    svc.indexing.google.start_login(timeout=10)
    q = parse_qs(urlsplit(opened[0]).query)
    with urllib.request.urlopen(f"{q['redirect_uri'][0]}?code=kod&state={q['state'][0]}", timeout=5):
        pass
    assert wait_for(lambda: svc.indexing.google.status()["login"]["state"] == "error", 5)
    assert "Search Console izni" in svc.indexing.google.status()["login"]["error_tr"]
    assert not svc.indexing.google.connected()


def test_gsc_client_disabled_until_login(svc: Services) -> None:
    assert isinstance(svc.indexing.gsc_client(), DisabledGscClient)
    connect_google(svc)
    assert isinstance(svc.indexing.gsc_client(), RealGscClient)
    svc.indexing.google_logout()
    assert isinstance(svc.indexing.gsc_client(), DisabledGscClient)


# --- Search Console REST --------------------------------------------------------------------------------------


def test_real_gsc_client_pages_and_flattens() -> None:
    calls: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        calls.append(body)
        assert request.headers["Authorization"] == "Bearer t"
        n = 2 if body["startRow"] == 0 else 1
        return httpx2.Response(200, json={"rows": [{"keys": ["2026-10-01", f"/s{body['startRow']}-{i}"],
                                                    "clicks": 1, "impressions": 10} for i in range(n)]})

    c = RealGscClient(lambda: "t", transport=httpx2.MockTransport(handler), sleep=lambda s: None)
    rows = c.analytics(PROPERTY, "2026-10-01", "2026-10-02", ["date", "page"], row_limit=2)
    assert len(rows) == 3 and [b["startRow"] for b in calls] == [0, 2]
    assert rows[0] == {"date": "2026-10-01", "page": "/s0-0", "clicks": 1, "impressions": 10, "ctr": 0.0,
                       "position": 0.0}


def test_real_gsc_client_sends_filters_as_one_and_group() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json={"rows": [{"keys": ["2026-10-01"], "clicks": 2, "impressions": 30}]})

    c = RealGscClient(lambda: "t", transport=httpx2.MockTransport(handler), sleep=lambda s: None)
    flt = [{"dimension": "searchAppearance", "operator": "equals", "expression": "PRODUCT_SNIPPETS"}]
    rows = c.analytics(PROPERTY, "2026-10-01", "2026-10-02", ["date"], filters=flt)
    assert bodies[0]["dimensionFilterGroups"] == [{"groupType": "and", "filters": flt}]
    assert bodies[0]["dimensions"] == ["date"] and rows[0]["date"] == "2026-10-01"
    c.analytics(PROPERTY, "2026-10-01", "2026-10-02", ["date"])
    assert "dimensionFilterGroups" not in bodies[1]


def test_real_gsc_client_refreshes_once_on_401_and_maps_errors() -> None:
    state = {"n": 0, "invalidated": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        state["n"] += 1
        if state["n"] == 1:
            return httpx2.Response(401, json={"error": {"message": "expired"}})
        if "sitemaps" in request.url.path:
            return httpx2.Response(429, json={"error": {"message": "çok", "errors": [{"reason": "rateLimitExceeded"}]}})
        return httpx2.Response(200, json={"siteEntry": [
            {"siteUrl": PROPERTY, "permissionLevel": "siteOwner"},
            {"siteUrl": "https://baska.com/", "permissionLevel": "siteUnverifiedUser"}]})

    c = RealGscClient(lambda: "t", invalidate=lambda: state.__setitem__("invalidated", 1),
                      transport=httpx2.MockTransport(handler), sleep=lambda s: None)
    assert [s["siteUrl"] for s in c.list_sites()] == [PROPERTY]
    assert state["invalidated"] == 1
    with pytest.raises(GscQuotaError):
        c.list_sitemaps(PROPERTY)
    c2 = RealGscClient(lambda: "t", transport=httpx2.MockTransport(lambda r: httpx2.Response(403, json={})),
                       sleep=lambda s: None)
    with pytest.raises(GscAuthError):
        c2.inspect_url(PROPERTY, "https://ornek.com/a")


def test_google_sync_matches_domain_property_without_connection(svc: Services) -> None:
    pid = make_project(svc, domain="kurban.com", prop=None)
    fake = FakeGscClient(sites=[{"siteUrl": "sc-domain:kurban.com"}, {"siteUrl": "sc-domain:baska.com"}],
                         sitemaps=[{"path": "https://kurban.com/sitemap.xml", "contents": []}])
    svc.indexing._gsc_real = fake  # type: ignore[assignment]
    connect_google(svc)
    svc.indexing._gsc_real = fake  # type: ignore[assignment]
    out = svc.indexing.sync_google()
    assert out["sites"] == 2 and out["projects"] == 1 and not out["errors"]
    assert svc.indexing._property(pid) == "sc-domain:kurban.com"
    assert svc.db.scalar("SELECT count(*) FROM engine_sitemaps WHERE engine='google' AND project_id=?", (pid,)) == 1


def test_sitemap_submission_approve_puts_to_google(svc: Services) -> None:
    pid = make_project(svc)
    fake = FakeGscClient()
    svc.gsc.client = fake
    req = svc.gsc.request_sitemap_submission(pid, "https://ornek.com/sitemap.xml")
    done = svc.gsc.decide_sitemap_submission(req["id"], True, decided_by="kullanici")
    assert done["status"] == "submitted" and done["submitted_at"]
    assert fake.submitted == ["https://ornek.com/sitemap.xml"]


def test_sitemap_submission_error_keeps_approved_and_retries(client, svc: Services) -> None:
    pid = make_project(svc)
    req = svc.gsc.request_sitemap_submission(pid, "https://ornek.com/sitemap.xml")
    failed = svc.gsc.decide_sitemap_submission(req["id"], True, decided_by="kullanici")
    assert failed["status"] == "approved" and "Google hesabı bağlı değil" in failed["error_tr"]
    svc.gsc.client = FakeGscClient()
    r = client.post(f"/api/gsc/sitemap-submissions/{req['id']}/submit")
    assert r.status_code == 200 and r.json()["status"] == "submitted" and r.json()["error_tr"] is None


# --- Bing ve Yandex istemcileri -----------------------------------------------------------------------------


def test_bing_dates_and_client() -> None:
    assert iso_date("/Date(1760000000000-0700)/") == "2025-10-09"
    assert iso_date("/Date(-11644473600000)/") is None   # 1601: "hiç"
    batches: list[int] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.params["apikey"] == BING_KEY
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "GetUrlSubmissionQuota":
            return httpx2.Response(200, json={"d": {"DailyQuota": 7, "MonthlyQuota": 100}})
        if name == "SubmitUrlBatch":
            batches.append(len(json.loads(request.content)["urlList"]))
            return httpx2.Response(200, json={"d": None})
        return httpx2.Response(400, json={"ErrorCode": 14, "Message": "NotAuthorized"})

    with BingClient(BING_KEY, transport=httpx2.MockTransport(handler), sleep=lambda s: None) as b:
        assert b.quota("https://ornek.com/") == (7, 100)
        b.submit("https://ornek.com/", [f"https://ornek.com/{i}" for i in range(501)])
        with pytest.raises(BingError) as exc:
            b.feeds("https://ornek.com/")
        assert exc.value.auth and not exc.value.quota
    assert batches == [500, 1]


def test_yandex_token_and_client() -> None:
    assert clean_token(f"#access_token={YANDEX_TOKEN}&token_type=bearer") == YANDEX_TOKEN
    with pytest.raises(YandexError):
        clean_token("kısa")
    assert host_name("https:ornek.com:443") == "ornek.com"

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.headers["Authorization"] == f"OAuth {YANDEX_TOKEN}"
        if request.url.path == "/v4/user":
            return httpx2.Response(200, json={"user_id": 42})
        if request.url.path.endswith("/recrawl/queue"):
            return httpx2.Response(409, json={"error_code": "URL_ALREADY_ADDED", "error_message": "var"})
        return httpx2.Response(200, json={"daily_quota": 30, "quota_remainder": 29})

    with YandexClient(YANDEX_TOKEN, transport=httpx2.MockTransport(handler), sleep=lambda s: None) as y:
        assert y.recrawl_quota("https:ornek.com:443") == (30, 29)
        assert y.user_id == 42
        with pytest.raises(YandexError) as exc:
            y.recrawl("https:ornek.com:443", "https://ornek.com/a")
        assert exc.value.already_added


def test_chrome_scripts_have_no_unfilled_placeholders() -> None:
    assert "__NO_ACCESS__" not in BOX_JS and "erişiminiz yok" in BOX_JS
    assert "__URL__" in RESULT_JS  # çağrı anında json.dumps(url) ile doldurulur


# --- gsc-panel'den aktarma ----------------------------------------------------------------------------------


def test_import_gsc_panel_is_idempotent_and_never_returns_secrets(client, svc: Services, tmp_path: Path) -> None:
    src = tmp_path / "gsc-panel-veri"
    src.mkdir()
    (src / "client_secret.json").write_text(CLIENT_SECRET, encoding="utf-8")
    (src / "bing.json").write_text(json.dumps({"anahtarlar": [BING_KEY, BING_KEY_2, "kisa"],
                                               "api_anahtari": BING_KEY}), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in src.iterdir()}
    svc.settings.update({"indexing.gsc_panel_dir": str(src)})

    r = client.post("/api/indexing/import/gsc-panel")
    assert r.status_code == 200
    body = r.json()
    assert body["client_secret"] == "imported" and body["bing_added"] == 2 and body["bing_invalid"] == 1
    assert body["yandex"] == "missing"
    again = client.post("/api/indexing/import/gsc-panel").json()
    assert again["client_secret"] == "unchanged" and again["bing_added"] == 0 and again["bing_existing"] == 2
    assert svc.indexing.bing_labels() == ["bing:1", "bing:2"]
    # gsc-panel dosyalarına dokunulmadı
    assert {p.name: p.read_bytes() for p in src.iterdir()} == before

    status = client.get("/api/indexing/status")
    assert status.status_code == 200
    text = status.text
    assert not any(s in text for s in SECRETS)
    assert status.json()["google"]["client_configured"] is True
    assert status.json()["google"]["connected"] is False
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='indexing.import_gsc_panel'") == 2


def test_bing_key_add_tests_against_api_and_dedupes(svc: Services) -> None:
    use_transport(svc, lambda r: httpx2.Response(200, json={"d": [{"Url": "https://ornek.com/", "IsVerified": True}]}))
    assert svc.indexing.add_bing_key(BING_KEY)["verified_sites"] == 1
    assert svc.indexing.add_bing_key(BING_KEY)["added"] is False
    with pytest.raises(IndexingError):
        svc.indexing.add_bing_key("geçersiz anahtar")
    use_transport(svc, lambda r: httpx2.Response(400, json={"ErrorCode": 3, "Message": "InvalidApiKey"}))
    with pytest.raises(IndexingError, match="kabul etmedi"):
        svc.indexing.add_bing_key(BING_KEY_2)
    assert svc.indexing.bing_labels() == ["bing:1"]


def test_chrome_defaults_to_gsc_panel_profile(svc: Services, tmp_path: Path) -> None:
    svc.settings.update({"indexing.gsc_panel_dir": str(tmp_path)})
    assert svc.settings.get("indexing.chrome_port") == 9333
    assert svc.indexing.chrome_profile_dir() == tmp_path / "chrome"
    # 0.8.5 (kurulum varsayılanları): profil adı kişiye özel değer değil, varsayılan boş = Chrome'un "Default" profili;
    # gsc-panel'in "Profile" profili Ayarlar'dan ya da kurulum profilinden (profile.yaml) verilir.
    assert svc.indexing.chrome_profile_name() == ""
    with pytest.raises(SettingsError):
        svc.settings.update({"indexing.chrome_port": 80})


def test_chrome_refuses_while_gsc_panel_busy(svc: Services, tmp_path: Path) -> None:
    svc.settings.update({"indexing.gsc_panel_dir": str(tmp_path)})
    lock = tmp_path / "is.lock"
    lock.write_text("1")
    with pytest.raises(IndexingError, match="gsc-panel"):
        svc.indexing._gsc_panel_busy()
    old = time.time() - 20 * 60
    os.utime(lock, (old, old))
    svc.indexing._gsc_panel_busy()


def test_server_guard_admin_only_connections() -> None:
    for path in ("/api/indexing/google/login", "/api/indexing/bing/keys", "/api/indexing/yandex/token",
                 "/api/indexing/import/gsc-panel", "/api/indexing/chrome/open"):
        assert not permitted("editor", "POST", path), path
        assert permitted("admin", "POST", path)
    # Arama motorlarına gönderim yöneticinin hesabıyla yapılır: düzenleyici parti açamaz/onaylayamaz (2026-10-21)
    assert not permitted("editor", "POST", "/api/indexing/batches")
    assert not permitted("editor", "POST", "/api/indexing/batches/3/decide")
    assert permitted("viewer", "GET", "/api/indexing/status")
    assert not permitted("viewer", "POST", "/api/indexing/batches")


# --- URL Denetimi ve aday seçimi -----------------------------------------------------------------------------


def test_legacy_inspections_imported_and_pcc_result_kept(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc)
    fake_legacy(tmp_path, svc, [not_indexed("https://ornek.com/a"), not_indexed("https://ornek.com/b"),
                                {"url": "https://baska.com/x", "kaynak": "sitemap", "karar": "PASS"}])
    assert svc.indexing.sync_legacy_inspections(pid) == 2
    svc.indexing.store_inspection(pid, PROPERTY, "https://ornek.com/a", {"inspectionResult": {"indexStatusResult": {
        "verdict": "PASS", "coverageState": "Gönderildi ve dizine eklendi"}}})
    svc.indexing.sync_legacy_inspections(pid)
    rows = {r["url"]: r for r in svc.indexing.list_inspections(pid)}
    assert rows["https://ornek.com/a"]["source"] == "pcc" and rows["https://ornek.com/a"]["verdict"] == "PASS"
    b = rows["https://ornek.com/b"]
    assert b["source"] == "gsc-panel" and b["legacy_in_sitemap"] == 1
    assert b["inspected_at"] == "2026-10-14T07:00:00.000Z"  # TR saati → UTC


def test_legacy_inspections_accept_www_and_subdomain_variants(svc: Services, tmp_path: Path) -> None:
    """Faz 30: aramadan bulunan www'li/www'siz, http ve alt alan adlı adresler de aktarılır (alan adı mülkü bütün alt
    alan adlarını kapsar); başka bir projenin alan adı ve mülk dışı alan adı aktarılmaz."""
    pid = make_project(svc)
    make_project(svc, domain="blog.ornek.com", prop=None)
    found = {"kaynak": "arama", "aktif": 1, "karar": "PASS", "son_denetim": "2026-10-14T10:00:00"}
    fake_legacy(tmp_path, svc, [
        not_indexed("https://ornek.com/a"),
        {"url": "https://www.ornek.com/b", **found},
        {"url": "http://ornek.com/c", **found},
        {"url": "https://www5.ornek.com/d", **found},
        {"url": "https://blog.ornek.com/e", **found},   # başka projenin alan adı
        {"url": "https://baskaornek.com/f", **found},   # mülkün alan adı değil
    ])
    assert svc.indexing.sync_legacy_inspections(pid) == 4
    assert {r["url"] for r in svc.indexing.list_inspections(pid)} == {
        "https://ornek.com/a", "https://www.ornek.com/b", "http://ornek.com/c", "https://www5.ornek.com/d"}


def test_inspect_urls_stores_results_and_history(svc: Services) -> None:
    pid = make_project(svc)
    for u in ("a", "b", "c"):
        add_page(svc, pid, f"https://ornek.com/{u}")
    connect_google(svc)
    fake = FakeGscClient(inspections={"https://ornek.com/b": {"verdict": "NEUTRAL",
                                                              "coverageState": "Tarandı - şu anda dizine eklenmemiş"}})
    svc.indexing.gsc_client = lambda: fake  # type: ignore[method-assign]
    out = svc.indexing.inspect_urls(pid)
    assert out["inspected"] == 3 and out["indexed"] == 2 and out["not_indexed"] == 1
    summary = svc.indexing.inspection_summary(pid)
    assert summary["sitemap_never_inspected"] == 0 and summary["indexed"] == 2
    # Faz 55: tüm kayıtlar ve resmî sayı (sitemap'teki sayfalar · URL Denetimi) ayrı döner.
    assert summary["inspected"] == 3
    official = summary["sitemap"]
    assert (official["total"], official["inspected"], official["indexed"], official["source"]) == (3, 3, 2, "pcc")
    # aynı sonuç ikinci kez geçmişe yazılmaz
    svc.indexing.inspect_urls(pid, ["https://ornek.com/a"])
    assert svc.db.scalar("SELECT count(*) FROM url_inspections WHERE url='https://ornek.com/a'") == 1
    with pytest.raises(IndexingError, match="alan adlarına"):
        svc.indexing.inspect_urls(pid, ["https://baska.com/x"])
    tri = {c["kind"]: c for c in svc.sitemaps.triangulation(pid)["categories"]}
    assert tri["sitemap_not_indexed"]["count"] == 1 and tri["sitemap_not_gsc"]["count"] == 0


def test_inspect_requires_google(svc: Services) -> None:
    pid = make_project(svc)
    with pytest.raises(IndexingError, match="Google hesabı bağlı değil"):
        svc.indexing.inspect_urls(pid)


def test_google_candidates_rules(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc)
    fake_legacy(tmp_path, svc, [
        not_indexed("https://ornek.com/yeni", yeni=1),
        not_indexed("https://ornek.com/eski"),
        not_indexed("https://ornek.com/etiket/umre"),
        not_indexed("https://ornek.com/istendi", istek_tarihi=now_iso()[:19]),       # gsc-panel yakında istedi
        not_indexed("https://ornek.com/engelli", robots="DISALLOWED"),
        not_indexed("https://ornek.com/hatali", kapsam="Sunucu hatası (5xx)"),
        not_indexed("https://ornek.com/sitemapte-degil", kaynak="gsc"),
        {"url": "https://ornek.com/dizinde", "kaynak": "sitemap", "karar": "PASS", "kapsam": "Dizinde",
         "son_denetim": "2026-10-14T10:00:00"},
    ])
    svc.indexing.sync_legacy_inspections(pid)
    urls = [r["url"] for r in svc.indexing.google_candidates(pid, 20)]
    assert urls == ["https://ornek.com/yeni", "https://ornek.com/eski", "https://ornek.com/etiket/umre"]


# --- gönderim partileri ---------------------------------------------------------------------------------------


def test_google_batch_requires_approval_and_shares_quota(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc)
    fake_legacy(tmp_path, svc, [not_indexed(f"https://ornek.com/s{i}") for i in range(12)], panel_used=8)
    q = svc.indexing.google_quota()
    assert q["gsc_panel_used"] == 8 and q["remaining"] == 3

    batch = svc.indexing.prepare_batch("google", project_ids=[pid])
    assert batch["status"] == "pending_approval" and batch["target"] == 3
    assert len(batch["items"]) == 12   # hedef + yedek adaylar
    with pytest.raises(IndexingError):
        svc.indexing.send_batch(batch["id"])  # onaysız gönderim yok

    fake = FakeRequester(results={"https://ornek.com/s0": "dizinde"})
    svc.indexing.requester = fake
    decided = svc.indexing.decide_batch(batch["id"], True)
    assert decided["status"] == "approved" and decided["job_id"]
    done = svc.indexing.send_batch(batch["id"])
    assert done["status"] == "done" and done["sent_count"] == 3
    results = [it["result"] for it in done["items"]]
    assert results[:4] == ["dizinde", "gonderildi", "gonderildi", "gonderildi"]
    assert set(results[4:]) == {"atlandi"}
    assert svc.indexing.google_quota()["remaining"] == 0
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='indexing.batch_done'") == 1
    # yakında istenen adresler yeni partiye girmez; kalan adaylarla yeni parti hazırlanabilir
    nxt = svc.indexing.prepare_batch("google", project_ids=[pid])
    sent = {it["url"] for it in done["items"] if it["result"] == "gonderildi"}
    assert not sent & {it["url"] for it in nxt["items"]}
    assert any("hakkı dolu" in w for w in nxt["summary"]["warnings"])
    rejected = svc.indexing.decide_batch(nxt["id"], False, note_tr="sonra")
    assert rejected["status"] == "rejected"
    with pytest.raises(IndexingError, match="karara bağlanmış"):
        svc.indexing.decide_batch(nxt["id"], True)


def test_google_batch_notifications_say_why_and_skip_no_ops(svc: Services, tmp_path: Path) -> None:
    """Gönderemeyen otomatik parti (Chrome'da "URL denetimi sonucu gelmedi") her 1,5 saatte "0 adres gönderildi"
    bildirimi açmıyordu nedensiz; artık günde tek uyarı nedeniyle. Hiçbir şey denenmeyen parti bildirim açmaz."""
    pid = make_project(svc)
    fake_legacy(tmp_path, svc, [not_indexed(f"https://ornek.com/s{i}") for i in range(12)])
    svc.indexing.requester = FakeRequester(default="hata")
    for _ in range(2):
        batch = svc.indexing.prepare_batch("google", project_ids=[pid])
        svc.indexing.decide_batch(batch["id"], True)
        assert svc.indexing.send_batch(batch["id"])["sent_count"] == 0
    notes = svc.db.query("SELECT title_tr, severity, body_tr FROM notifications WHERE kind='indexing.batch_done'")
    assert len(notes) == 1 and notes[0]["severity"] == "warning"
    assert "gönderilemedi (3 adres hata verdi)" in notes[0]["title_tr"] and "yeniden denenir" in notes[0]["body_tr"]
    svc.indexing.requester = FakeRequester(default="dizinde")
    batch = svc.indexing.prepare_batch("google", project_ids=[pid])
    svc.indexing.decide_batch(batch["id"], True)
    svc.indexing.send_batch(batch["id"])
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='indexing.batch_done'") == 1


def test_google_batch_not_logged_in_fails_with_hint(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc)
    fake_legacy(tmp_path, svc, [not_indexed("https://ornek.com/a")])
    batch = svc.indexing.prepare_batch("google", project_ids=[pid])
    svc.indexing.requester = FakeRequester(logged_in=False)
    svc.indexing.decide_batch(batch["id"], True)
    out = svc.indexing.send_batch(batch["id"])
    assert out["status"] == "failed" and "Chrome'u aç" in out["error_tr"]
    assert svc.indexing.google_quota()["pcc_used"] == 0


def test_google_batch_round_robin_across_projects(svc: Services, tmp_path: Path) -> None:
    p1 = make_project(svc)
    p2 = make_project(svc, domain="deneme.com", prop="sc-domain:deneme.com")
    fake_legacy(tmp_path, svc, [not_indexed(f"https://ornek.com/a{i}", yeni=1) for i in range(3)])
    for i in range(3):
        svc.indexing.store_inspection(p2, "sc-domain:deneme.com", f"https://deneme.com/b{i}", {"inspectionResult": {
            "indexStatusResult": {"verdict": "NEUTRAL", "coverageState": "URL, Google tarafından bilinmiyor"}}})
        add_page(svc, p2, f"https://deneme.com/b{i}")
    batch = svc.indexing.prepare_batch("google", limit=4)
    assert batch["project_id"] is None
    assert [it["project_id"] for it in batch["items"]] in ([p1, p2, p1, p2], [p2, p1, p2, p1])


# --- Google günlük düzeni (Faz 63) -----------------------------------------------------------------------------


def _site_with_candidates(svc: Services, domain: str, n: int, *,
                          coverage: str = "URL, Google tarafından bilinmiyor") -> tuple[int, str, list[str]]:
    prop = f"sc-domain:{domain}"
    pid = make_project(svc, domain=domain, prop=prop)
    urls = [f"https://{domain}/k{i:02d}" for i in range(n)]
    for u in urls:
        svc.indexing.store_inspection(pid, prop, u, {"inspectionResult": {"indexStatusResult": {
            "verdict": "NEUTRAL", "coverageState": coverage}}})
        add_page(svc, pid, u)
    return pid, prop, urls


def _age_batch(svc: Services, batch_id: int, minutes: int) -> None:
    with svc.db.tx() as c:
        c.execute("UPDATE index_batches SET finished_at=? WHERE id=?",
                  (iso(utcnow() - timedelta(minutes=minutes)), batch_id))


def test_google_quota_fixed_daily_limit(svc: Services) -> None:
    """Faz 49 deneyinin ölçümü: hak hesap başına günde ~11 — deney yok, sabit sınır."""
    q = svc.indexing.google_quota()
    assert q["limit"] == 11 and q["remaining"] == 11
    assert "probe" not in q and q["history"] == [] and q["kota_at"] is None
    assert q["next_attempt"]["kind"] == "send"


def test_google_kota_on_one_property_stops_whole_batch(svc: Services) -> None:
    """Hak Google hesabı başına: bir mülkte "kota" gelince diğer mülkler de dolu — parti orada durur."""
    _site_with_candidates(svc, "bir.com", 3)
    _site_with_candidates(svc, "iki.com", 3)
    batch = svc.indexing.prepare_batch("google", limit=6)
    kota_url = batch["items"][2]["url"]
    svc.indexing.requester = fake = FakeRequester(results={kota_url: "kota"})
    svc.indexing.decide_batch(batch["id"], True)
    done = svc.indexing.send_batch(batch["id"])
    assert done["sent_count"] == 2 and len(fake.calls) == 3
    assert [it["result"] for it in done["items"]][3:] == ["atlandi"] * 3
    assert svc.indexing.google_quota()["kota_at"] is not None


def test_google_daily_tick_sends_then_waits_after_kota(svc: Services) -> None:
    _site_with_candidates(svc, "ornek.com", 15)
    first = svc.indexing.google_daily_tick()
    assert "batch_id" in first
    items = svc.indexing.get_batch(first["batch_id"])["items"]
    svc.indexing.requester = FakeRequester(results={items[5]["url"]: "kota"})
    assert svc.indexing.google_daily_tick() == {"skipped_tr": "Önceki Google gönderimi hâlâ sürüyor"}
    done = svc.indexing.send_batch(first["batch_id"])
    assert done["sent_count"] == 5
    nxt = svc.indexing.google_quota()["next_attempt"]
    assert nxt["kind"] == "retry"
    assert parse_iso(nxt["at"]) - parse_iso(done["finished_at"]) == timedelta(minutes=180)
    assert "kota dedi" in svc.indexing.google_daily_tick()["skipped_tr"]
    _age_batch(svc, first["batch_id"], 181)       # 3 saat geçti: yeniden sorulur
    again = svc.indexing.google_daily_tick()
    assert "batch_id" in again
    assert svc.indexing.get_batch(again["batch_id"])["target"] == 6


def test_google_daily_tick_stops_when_daily_limit_reached(svc: Services) -> None:
    _site_with_candidates(svc, "ornek.com", 3)
    svc.indexing._ledger_add("google", "google", pacific_date(), 11)
    q = svc.indexing.google_quota()
    assert q["remaining"] == 0 and q["next_attempt"]["kind"] == "full"
    assert "hakkı doldu" in svc.indexing.google_daily_tick()["skipped_tr"]


def test_google_failed_urls_leave_the_queue_for_a_while(svc: Services) -> None:
    """4–5 Kasım 2026: aynı üç adres her partinin başında "URL denetimi sonucu gelmedi" verip gönderimi
    durduruyordu. Hata veren adres birkaç gün sıraya girmez; kotasız biten partiden sonra 1 saat beklenir."""
    pid, _prop, urls = _site_with_candidates(svc, "ornek.com", 6)
    out = svc.indexing.google_daily_tick()
    failed = [it["url"] for it in svc.indexing.get_batch(out["batch_id"])["items"][:3]]
    svc.indexing.requester = FakeRequester(results={u: "hata" for u in failed})
    done = svc.indexing.send_batch(out["batch_id"])
    assert done["sent_count"] == 0                  # üç ardışık hata: parti durur
    nxt = svc.indexing.google_quota()["next_attempt"]
    assert nxt["kind"] == "wait"
    assert parse_iso(nxt["at"]) - parse_iso(done["finished_at"]) == timedelta(minutes=60)
    left = {r["url"] for r in svc.indexing.google_candidates(pid, 20)}
    assert left == set(urls) - set(failed)
    _age_batch(svc, out["batch_id"], 61)
    again = svc.indexing.google_daily_tick()
    assert {it["url"] for it in svc.indexing.get_batch(again["batch_id"])["items"]} == left


def test_google_candidates_skip_crawled_not_indexed(svc: Services) -> None:
    """"Tarandı - şu anda dizine eklenmemiş": istek bunu çözmez, günlük hakkı harcamaz (içerik görevi açılır)."""
    pid, _p, _crawled = _site_with_candidates(svc, "ornek.com", 2, coverage="Tarandı - şu anda dizine eklenmemiş")
    svc.indexing.store_inspection(pid, "sc-domain:ornek.com", "https://ornek.com/kesif", {"inspectionResult": {
        "indexStatusResult": {"verdict": "NEUTRAL", "coverageState": "Keşfedildi - şu anda dizine eklenmemiş"}}})
    add_page(svc, pid, "https://ornek.com/kesif")
    urls = [r["url"] for r in svc.indexing.google_candidates(pid, 20)]
    assert urls == ["https://ornek.com/kesif"]


def test_google_candidates_recovered_pages_first(svc: Services) -> None:
    """Google'ın eski 404/noindex/5xx kaydı duran sayfa, yalnız sonradan açık ve noindex'siz görüldüyse, başa girer."""
    pid = make_project(svc)
    kapsam = {"acildi": ("Bulunamadı (404)", "INDEXING_ALLOWED"),
              "noindex-kalkti": ("'noindex' etiketi tarafından hariç tutuldu", "BLOCKED_BY_META_TAG"),
              "sunucu": ("Sunucu hatası (5xx)", "INDEXING_ALLOWED"),
              "noindex-duruyor": ("'noindex' etiketi tarafından hariç tutuldu", "BLOCKED_BY_META_TAG"),
              "eski-kontrol": ("Bulunamadı (404)", "INDEXING_ALLOWED"),
              "hala-yok": ("Bulunamadı (404)", "INDEXING_ALLOWED"),
              "olculmedi": ("Bulunamadı (404)", "INDEXING_ALLOWED"),
              "haritada-degil": ("Bulunamadı (404)", "INDEXING_ALLOWED"),
              "kesif": ("Keşfedildi - şu anda dizine eklenmemiş", "INDEXING_ALLOWED")}
    for ad, (coverage, indexing) in kapsam.items():
        url = f"https://ornek.com/{ad}"
        add_page(svc, pid, url, in_sitemap=int(ad != "haritada-degil"), state="removed" if ad == "hala-yok" else "ok")
        svc.indexing.store_inspection(pid, "sc-domain:ornek.com", url, {"inspectionResult": {"indexStatusResult": {
            "verdict": "NEUTRAL", "coverageState": coverage, "indexingState": indexing,
            "lastCrawlTime": "2026-12-01T10:00:00Z"}}})
        checked = "2026-11-20T03:00:00+00:00" if ad == "eski-kontrol" else "2026-12-20T03:00:00+00:00"
        with svc.db.tx() as c:
            page = c.execute("SELECT id FROM pages WHERE project_id=? AND url=?", (pid, url)).fetchone()[0]
            c.execute("UPDATE pages SET last_status=?, last_checked_at=? WHERE id=?",
                      (404 if ad == "hala-yok" else 200, checked, page))
            if ad != "olculmedi":
                robots = "noindex, follow" if ad == "noindex-duruyor" else "index, follow"
                snap = c.execute("INSERT INTO page_snapshots(page_id, fetched_at, status, fields_json,"
                                 " extractor_version) VALUES (?, ?, 200, ?, 'test')",
                                 (page, checked, json.dumps({"robots": robots}))).lastrowid
                c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap, page))
    urls = [r["url"].rsplit("/", 1)[1] for r in svc.indexing.google_candidates(pid, 20)]
    assert set(urls[:3]) == {"acildi", "noindex-kalkti", "sunucu"} and urls[3:] == ["kesif"]


def test_google_daily_tick_respects_auto_approve(svc: Services) -> None:
    from types import SimpleNamespace

    from pcc.indexing.service import google_quota_tick_job

    _site_with_candidates(svc, "ornek.com", 2)
    svc.settings.update({"indexing.auto_approve": False})
    assert google_quota_tick_job(SimpleNamespace(svc=svc)) == {"skipped_tr": "Otomatik onay ayarlardan kapalı"}


def test_google_daily_tick_ignores_long_abandoned_pending_batch(svc: Services) -> None:
    """Onaylanmayı/reddedilmeyi unutulmuş eski bir parti otomatik gönderimi sonsuza dek durdurmamalı."""
    _site_with_candidates(svc, "ornek.com", 2)
    with svc.db.tx() as c:
        c.execute("INSERT INTO index_batches(engine, status, created_at, created_by, url_count)"
                  " VALUES ('google', 'pending_approval', '2000-01-01T00:00:00.000Z', 'kullanici', 20)")
    assert "batch_id" in svc.indexing.google_daily_tick()


def test_google_daily_tick_closes_batch_whose_job_was_interrupted(svc: Services) -> None:
    """5 Kasım 2026: sunucu yeniden başlarken gönderim işi "yarıda kaldı", parti 'running' kaldı; Google gönderimi
    beş gün "Önceki Google gönderimi hâlâ sürüyor" diye durdu. İşi bitmiş parti kapatılır, gönderim sürer."""
    _site_with_candidates(svc, "ornek.com", 4)
    first = svc.indexing.google_daily_tick()
    stuck = svc.indexing.get_batch(first["batch_id"])
    with svc.db.tx() as c:
        c.execute("UPDATE index_batches SET status='running' WHERE id=?", (stuck["id"],))
        c.execute("UPDATE jobs SET status='interrupted', error='Uygulama kapandığı için yarıda kaldı' WHERE id=?",
                  (stuck["job_id"],))
    assert svc.indexing.google_quota()["next_attempt"]["kind"] != "running"
    again = svc.indexing.google_daily_tick()
    closed = svc.indexing.get_batch(stuck["id"])
    assert closed["status"] == "failed" and "yarıda kaldı" in closed["error_tr"]
    assert {it["result"] for it in closed["items"]} == {"atlandi"}
    assert "sıradaki deneme" in again["skipped_tr"]           # kotasız biten parti gibi 1 saat beklenir
    _age_batch(svc, stuck["id"], 61)
    again = svc.indexing.google_daily_tick()
    assert "batch_id" in again and again["batch_id"] != stuck["id"]
    assert svc.indexing.close_orphan_batches() == 0          # kuyruktaki yeni partiye dokunulmaz


def test_google_quota_history_marks_kota_days(svc: Services) -> None:
    _site_with_candidates(svc, "ornek.com", 4)
    out = svc.indexing.google_daily_tick()
    items = svc.indexing.get_batch(out["batch_id"])["items"]
    svc.indexing.requester = FakeRequester(results={items[2]["url"]: "kota"})
    svc.indexing.send_batch(out["batch_id"])
    assert svc.indexing.google_quota()["history"] == [{"day": pacific_date(), "sent": 2, "kota": True}]


def test_chrome_launch_disables_background_throttling(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Simge durumunda/kilitli ekranda Search Console sayfası donmasın diye yavaşlatma bayrakları verilir."""
    from pcc.indexing import chrome

    seen: dict[str, Any] = {}
    monkeypatch.setattr(chrome, "chrome_path", lambda: "chrome.exe")
    monkeypatch.setattr(chrome, "reachable", lambda port: True)
    monkeypatch.setattr(chrome.subprocess, "Popen", lambda args, **kw: seen.update(args=args))
    chrome.launch(9333, tmp_path / "profil")
    assert "--disable-backgrounding-occluded-windows" in seen["args"]
    assert any(a.startswith("--disable-features=") and "CalculateNativeWinOcclusion" in a for a in seen["args"])
    assert seen["args"][-1] == "about:blank"


def bing_handler(state: dict[str, Any]) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "GetUserSites":
            return httpx2.Response(200, json={"d": [{"Url": "https://ornek.com/", "IsVerified": True}]})
        if name == "GetFeeds":
            return httpx2.Response(200, json={"d": [{"Url": "https://ornek.com/sitemap.xml", "Status": "Success",
                                                     "Submitted": "/Date(1760000000000)/",
                                                     "LastCrawled": "/Date(-62135596800000)/", "UrlCount": 4}]})
        if name == "GetCrawlStats":
            return httpx2.Response(200, json={"d": [{"Date": "/Date(1760000000000)/", "InIndex": 3,
                                                     "CrawledPages": 5}]})
        if name == "GetUrlSubmissionQuota":
            return httpx2.Response(200, json={"d": {"DailyQuota": state.get("daily", 2), "MonthlyQuota": 50}})
        if name == "GetPageStats":
            return httpx2.Response(200, json={"d": [{"Query": "https://ornek.com/aramada", "Impressions": 4}]})
        if name == "GetRankAndTrafficStats":
            return httpx2.Response(200, json={"d": [
                {"Date": "/Date(1760000000000)/", "Clicks": 3, "Impressions": 40},
                {"Date": "/Date(1760086400000)/", "Clicks": 5, "Impressions": 60}]})
        if name == "GetQueryStats":
            return httpx2.Response(200, json={"d": [{"Date": "/Date(1760086400000)/", "Query": "ornek", "Clicks": 5,
                                                     "Impressions": 60, "AvgImpressionPosition": 4.5}]})
        if name == "SubmitUrlBatch":
            state.setdefault("submitted", []).extend(json.loads(request.content)["urlList"])
            return httpx2.Response(200, json={"d": None})
        return httpx2.Response(404)
    return handler


def test_bing_sync_and_batch(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc)
    for u in ("aramada", "a", "b", "c", "panelde"):
        add_page(svc, pid, f"https://ornek.com/{u}")
    fake_legacy(tmp_path, svc, [], motor=[("bing", "https://ornek.com/", "https://ornek.com/panelde", 0,
                                           now_iso()[:19])])
    state: dict[str, Any] = {"daily": 2}
    use_transport(svc, bing_handler(state))
    svc.indexing.add_bing_key(BING_KEY, test=False)
    out = svc.indexing.sync_engines(engines=["bing"])
    assert out["bing"]["sites"] == 1 and out["bing"]["projects"] == 1 and not out["bing"]["errors"]
    sm = svc.db.one("SELECT * FROM engine_sitemaps WHERE project_id=? AND engine='bing'", (pid,))
    assert sm["path"] == "https://ornek.com/sitemap.xml" and sm["last_downloaded"] is None
    assert svc.db.scalar("SELECT in_index FROM engine_index_stats WHERE project_id=? AND engine='bing'", (pid,)) == 3
    # Faz 29: projenin asıl Bing sitesinin günlük trafiği Trafik sayfası için saklanır.
    traffic = svc.db.query("SELECT site, clicks, impressions, source FROM engine_traffic_daily WHERE project_id=?"
                           " AND engine='bing' ORDER BY date", (pid,))
    assert [(t["clicks"], t["impressions"]) for t in traffic] == [(3, 40), (5, 60)]
    assert {t["site"] for t in traffic} == {"https://ornek.com/"} and {t["source"] for t in traffic} == {"pcc"}

    with pytest.raises(IndexingError, match="tek proje"):
        svc.indexing.prepare_batch("bing")
    batch = svc.indexing.prepare_batch("bing", project_ids=[pid])
    urls = [it["url"] for it in batch["items"]]
    assert "https://ornek.com/aramada" not in urls and "https://ornek.com/panelde" not in urls
    assert batch["target"] == 2
    svc.indexing.decide_batch(batch["id"], True)
    done = svc.indexing.send_batch(batch["id"])
    assert done["status"] == "done" and done["sent_count"] == 2 and len(state["submitted"]) == 2
    assert svc.indexing.quota()["engines"][0]["pcc_used_today"] == 2


def test_bing_batch_quota_error_marks_items(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/a")
    state: dict[str, Any] = {"daily": 5}
    handler = bing_handler(state)

    def throttled(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("SubmitUrlBatch"):
            return httpx2.Response(400, json={"ErrorCode": 4, "Message": "ThrottleUser"})
        return handler(request)

    use_transport(svc, throttled)
    svc.indexing.add_bing_key(BING_KEY, test=False)
    svc.indexing.sync_engines(engines=["bing"])
    batch = svc.indexing.prepare_batch("bing", project_ids=[pid])
    svc.indexing.decide_batch(batch["id"], True)
    done = svc.indexing.send_batch(batch["id"])
    assert done["items"][0]["result"] == "kota" and done["status"] == "done"


def test_yandex_sync_and_batch(svc: Services) -> None:
    pid = make_project(svc)
    for u in ("a", "b", "c"):
        add_page(svc, pid, f"https://ornek.com/{u}")
    host = "https:ornek.com:443"
    queued: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        p = request.url.path
        if p == "/v4/user":
            return httpx2.Response(200, json={"user_id": 7})
        if p == "/v4/user/7/hosts":
            return httpx2.Response(200, json={"hosts": [{"host_id": host, "verified": True}]})
        if p.endswith("/summary"):
            return httpx2.Response(200, json={"searchable_pages_count": 10, "excluded_pages_count": 2, "sqi": 5})
        if p.endswith("/sitemaps"):
            return httpx2.Response(200, json={"sitemaps": [{"sitemap_id": "x", "sitemap_url":
                                                            "https://ornek.com/sitemap.xml", "urls_count": 3}]})
        if p.endswith("/recrawl/quota"):
            return httpx2.Response(200, json={"daily_quota": 20, "quota_remainder": 20})
        if p.endswith("/recrawl/queue"):
            url = json.loads(request.content)["url"]
            if url.endswith("/b"):
                return httpx2.Response(409, json={"error_code": "URL_ALREADY_ADDED"})
            queued.append(url)
            return httpx2.Response(202, json={"quota_remainder": 19})
        return httpx2.Response(404)

    use_transport(svc, handler)
    assert svc.indexing.set_yandex_token(f"#access_token={YANDEX_TOKEN}")["user_id"] == 7
    out = svc.indexing.sync_engines(engines=["yandex"])
    assert out["yandex"]["projects"] == 1
    assert svc.db.scalar("SELECT excluded FROM engine_index_stats WHERE project_id=? AND engine='yandex'",
                         (pid,)) == 2
    batch = svc.indexing.prepare_batch("yandex", project_ids=[pid])
    svc.indexing.decide_batch(batch["id"], True)
    done = svc.indexing.send_batch(batch["id"])
    by_url = {it["url"]: it["result"] for it in done["items"]}
    assert by_url == {"https://ornek.com/a": "gonderildi", "https://ornek.com/b": "kuyrukta",
                      "https://ornek.com/c": "gonderildi"}
    assert len(queued) == 2


# --- API ve sağlık ---------------------------------------------------------------------------------------------


def test_api_batch_flow_and_inspect_guard(client, svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc)
    fake_legacy(tmp_path, svc, [not_indexed("https://ornek.com/a")])
    r = client.post(f"/api/projects/{pid}/indexing/inspect", json={})
    assert r.status_code == 400 and "Google" in r.text

    r = client.get(f"/api/projects/{pid}/indexing")
    assert r.status_code == 200 and r.json()["inspection"]["not_indexed"] == 1

    r = client.post("/api/indexing/batches", json={"engine": "google", "project_ids": [pid]})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    assert client.get("/api/indexing/batches").json()[0]["id"] == bid
    r = client.post(f"/api/indexing/batches/{bid}/decide", json={"approve": True})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    job = svc.db.one("SELECT kind, status FROM jobs WHERE id=?", (r.json()["job_id"],))
    assert job["kind"] == "indexing.send"
    r = client.post(f"/api/indexing/batches/{bid}/decide", json={"approve": True})
    assert r.status_code == 400

    r = client.post("/api/indexing/batches", json={"engine": "baidu"})
    assert r.status_code == 422
    r = client.post("/api/indexing/engines/sync", json={"engines": ["bing"]})
    assert r.status_code == 200 and r.json()["created"] is True
    assert client.get("/api/indexing/quota").json()["google"]["limit"] == 11


def test_health_indexing_check_turns_ok_with_connection(svc: Services) -> None:
    by_key = {c["key"]: c for c in svc.health.report()["checks"]}
    assert by_key["indexing"]["status"] == "not_configured" and by_key["gsc"]["status"] == "not_configured"
    connect_google(svc)
    by_key = {c["key"]: c for c in svc.health.report()["checks"]}
    assert by_key["gsc"]["status"] == "ok" and by_key["indexing"]["status"] == "ok"


# --- Faz 26: motor dizin düşüşü + tam otomatik dizine ekleme --------------------------------------------------


def test_engine_index_drop_notifies_when_ratio_and_count_thresholds_met(svc: Services) -> None:
    """Motor dizin sayısı günden güne >=%10 VE >=5 sayfa düşerse bildirim; önceki ölçüm yoksa (ilk kayıt) ya da
    düşüş eşiğin altındaysa bildirim üretilmez (kural 6: ölçülmemişken/az düşüşte alarm yok)."""
    pid = make_project(svc)
    svc.indexing._store_stats(pid, "bing", [("2026-02-01", 100, 0, {})])
    assert svc.notifications.list() == []  # önceki ölçüm yok: düşüş hesaplanamaz
    svc.indexing._store_stats(pid, "bing", [("2026-02-02", 85, 0, {})])  # %15, 15 sayfa düşüş: eşik üstü
    notes = svc.notifications.list()
    assert len(notes) == 1 and notes[0]["kind"] == "indexing.engine_index_drop"
    svc.indexing._store_stats(pid, "bing", [("2026-02-03", 84, 0, {})])  # yalnızca 1 sayfa düşüş: eşik altı
    assert len(svc.notifications.list()) == 1  # yeni bildirim yok


def test_auto_index_job_google_succeeds_engine_errors_are_caught(svc: Services, tmp_path: Path) -> None:
    """Tam otomatik akış (Faz 26): Google partisi hazırlanıp hemen onaylanır (gönderimin kendisi ayrı
    `indexing.send` işine devam eder, burada test edilmez — bkz. decide_batch). Doğrulanmış ama hiç aday
    adresi olmayan Bing sitesi `IndexingError` ile atlanır; bu, Google'ın başarısını etkilemez."""
    from types import SimpleNamespace

    from pcc.indexing.service import auto_index_job

    make_project(svc)
    fake_legacy(tmp_path, svc, [not_indexed("https://ornek.com/yeni", yeni=1)])
    bing_pid = make_project(svc, domain="bossite.com", prop=None)  # GSC'siz: legacy senkronu bunu etkilemez
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_sites(engine, site, project_id, verified) VALUES"
                  " ('bing', 'https://bossite.com', ?, 1)", (bing_pid,))
    ctx = SimpleNamespace(svc=svc, log=lambda *a, **k: None)
    result = auto_index_job(ctx)
    assert len(result["prepared"]) == 1 and result["prepared"][0]["engine"] == "google"
    assert result["skipped"] == [{"engine": "bing", "project_id": bing_pid,
                                  "skipped_tr": "Gönderilecek uygun adres bulunamadı"}]
    batch = svc.indexing.get_batch(result["prepared"][0]["batch_id"])
    assert batch["status"] == "approved"


def test_auto_index_job_respects_auto_approve_setting(svc: Services) -> None:
    from types import SimpleNamespace

    from pcc.indexing.service import auto_index_job

    svc.settings.update({"indexing.auto_approve": False})
    assert auto_index_job(SimpleNamespace(svc=svc)) == {"skipped_tr": "Otomatik onay ayarlardan kapalı"}
