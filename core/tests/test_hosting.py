# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 83: web hosting / reseller hosting bağlantıları (cPanel, WHM, Plesk, DirectAdmin). Gerçek panele çıkılmaz
(httpx2.MockTransport); panel yanıtları belgelenmiş biçimlerdir. Anahtar yanıtta/denetimde görünmez, yalnız GET
gider."""

from __future__ import annotations

import base64
import json
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from pcc.hosting import HostingError, clean_url
from pcc.server_guard import permitted
from pcc.services import Services

SECRET = "gizli-anahtar-" + "x" * 24


class FakePanel:
    """Panel türüne göre yanıt veren, gelen istekleri kaydeden sahte hosting paneli."""

    def __init__(self, kind: str, *, user: str = "kullanici", secret: str = SECRET) -> None:
        self.kind, self.user, self.secret = kind, user, secret
        self.requests: list[httpx2.Request] = []

    def __call__(self, r: httpx2.Request) -> httpx2.Response:
        self.requests.append(r)
        auth = r.headers.get("authorization", "")
        if self.kind == "whm" and r.url.path == "/json-api/listaccts":
            if auth != f"whm {self.user}:{self.secret}":
                return httpx2.Response(403, json={"metadata": {"result": 0, "reason": "Access denied"}})
            return httpx2.Response(200, json={"metadata": {"result": 1}, "data": {"acct": [
                {"domain": "Ornek.com", "user": "ornek"}, {"domain": "ikinci.net", "user": "ikinci"},
                {"domain": "ornek.com", "user": "kopya"}, {"domain": "gecersiz alan", "user": "x"}]}})
        if self.kind == "cpanel" and r.url.path == "/execute/DomainInfo/list_domains":
            if auth != f"cpanel {self.user}:{self.secret}":
                return httpx2.Response(401, json={"status": 0, "errors": ["Access denied"]})
            return httpx2.Response(200, json={"status": 1, "data": {
                "main_domain": "ornek.com", "addon_domains": ["ek.org"], "parked_domains": ["park.net"],
                "sub_domains": ["blog.ornek.com"]}})
        if self.kind == "plesk" and r.url.path == "/api/v2/domains":
            if r.headers.get("x-api-key") != self.secret:
                return httpx2.Response(401, json={"code": 1013})
            return httpx2.Response(200, json=[{"id": 1, "name": "ornek.com"}, {"id": 2, "name": "plesk-site.com"}])
        if self.kind == "plesk" and r.url.path == "/api/v2/server":
            return httpx2.Response(200, json={"panel_version": "18.0.62"})
        if self.kind == "directadmin" and r.url.path == "/CMD_API_SHOW_DOMAINS":
            expected = "Basic " + base64.b64encode(f"{self.user}:{self.secret}".encode()).decode()
            if auth != expected:
                return httpx2.Response(200, text="<html>error=1&text=Login+failed</html>")
            return httpx2.Response(200, text="list[]=ornek.com&list[]=da-site.com")
        return httpx2.Response(404, json={})


def connect(svc: Services, kind: str, name: str = "Hosting", *, base: str = "panel.ornek.com",
            user: str | None = "kullanici") -> FakePanel:
    panel = FakePanel(kind, user=user or "")
    svc.hosting.transport = httpx2.MockTransport(panel)
    svc.hosting.add(name, kind, base, user, SECRET)
    return panel


def test_clean_url_rules() -> None:
    assert clean_url("whm", "panel.ornek.com") == "https://panel.ornek.com:2087"
    assert clean_url("cpanel", "https://Panel.Ornek.com/") == "https://panel.ornek.com:2083"
    assert clean_url("plesk", "https://p.ornek.com:9999") == "https://p.ornek.com:9999"
    assert clean_url("directadmin", "127.0.0.1") == "https://127.0.0.1:2222"
    assert clean_url("plesk", "http://localhost:8443") == "http://localhost:8443"
    for bad in ("http://panel.ornek.com", "https://panel.ornek.com/yol", "https://u@x.com", "", "https://a b"):
        with pytest.raises(HostingError):
            clean_url("whm", bad)
    with pytest.raises(HostingError, match="türü"):
        clean_url("ftp", "x.com")


@pytest.mark.parametrize(("kind", "user", "expected"), [
    ("whm", "root", {"ornek.com", "ikinci.net"}),  # büyük/küçük harf ve kopya tekilleşir, geçersiz atılır
    ("cpanel", "ornek", {"ornek.com", "ek.org", "park.net"}),  # alt alan adı proje sayılmaz
    ("plesk", None, {"ornek.com", "plesk-site.com"}),
    ("directadmin", "ornek", {"ornek.com", "da-site.com"}),
])
def test_each_panel_lists_domains_read_only(svc: Services, kind: str, user: str | None, expected: set[str]) -> None:
    panel = connect(svc, kind, user=user)
    got = svc.hosting.domains("Hosting")
    assert {d["domain"] for d in got["domains"]} == expected
    assert all(r.method == "GET" for r in panel.requests)  # panele yalnız okuma
    if kind == "plesk":
        assert got["version"] == "18.0.62"
    conn = svc.hosting.list()[0]
    assert conn["kind"] == kind and conn["usable"] and SECRET not in json.dumps(conn)


def test_wrong_credentials_are_refused_and_not_saved(svc: Services) -> None:
    for kind, user in (("whm", "root"), ("cpanel", "u"), ("plesk", None), ("directadmin", "u")):
        svc.hosting.transport = httpx2.MockTransport(FakePanel(kind, user=user or "", secret="baska"))
        with pytest.raises(HostingError, match=r"kabul edilmedi|reddetti|yetki|giriş anahtarı"):
            svc.hosting.add("Yanlis", kind, "panel.ornek.com", user, SECRET)
    assert svc.hosting.list() == []


def test_secret_never_in_audit_or_responses(svc: Services) -> None:
    connect(svc, "whm", user="root")
    rows = svc.db.query("SELECT summary_tr, details_json FROM audit_logs WHERE action LIKE 'hosting.%'")
    assert rows and SECRET not in json.dumps(rows)
    assert SECRET not in json.dumps(svc.credentials.list())


def test_validation_rules(svc: Services) -> None:
    svc.hosting.transport = httpx2.MockTransport(FakePanel("whm", user="root"))
    with pytest.raises(HostingError, match="Kullanıcı adı"):
        svc.hosting.add("A", "whm", "panel.ornek.com", "", SECRET)
    with pytest.raises(HostingError, match="anahtarı geçersiz"):
        svc.hosting.add("A", "whm", "panel.ornek.com", "root", "iki kelime")
    with pytest.raises(HostingError, match="boş"):
        svc.hosting.add("  ", "whm", "panel.ornek.com", "root", SECRET)
    connect(svc, "plesk", "Ikili", user=None)
    with pytest.raises(HostingError, match="zaten var"):
        svc.hosting.add("Ikili", "plesk", "panel.ornek.com", None, SECRET)


def test_redirect_and_unreachable_panel_reported(svc: Services) -> None:
    svc.hosting.transport = httpx2.MockTransport(lambda r: httpx2.Response(302, headers={"location": "https://x"}))
    with pytest.raises(HostingError, match="yönlendiriyor"):
        svc.hosting.test("plesk", "panel.ornek.com", None, SECRET)

    def boom(r: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("yok")

    svc.hosting.transport = httpx2.MockTransport(boom)
    with pytest.raises(HostingError, match="ulaşılamadı"):
        svc.hosting.test("plesk", "panel.ornek.com", None, SECRET)
    svc.hosting.transport = httpx2.MockTransport(lambda r: httpx2.Response(200, text="<html>merhaba</html>"))
    with pytest.raises(HostingError, match="biçiminde değil"):
        svc.hosting.test("whm", "panel.ornek.com", "root", SECRET)


def test_domains_match_existing_projects_and_add_project(svc: Services) -> None:
    svc.projects.create({"name": "Ornek", "slug": "ornek", "primary_domain": "www.ornek.com"})
    connect(svc, "plesk", user=None)
    rows = {d["domain"]: d for d in svc.hosting.domains("Hosting")["domains"]}
    assert rows["ornek.com"]["project"]["name"] == "Ornek"  # www. farkı yok sayılır
    assert rows["plesk-site.com"]["project"] is None
    out = svc.hosting.add_project("Hosting", "plesk-site.com")
    assert out["crawl_started"] and svc.projects.get(out["project_id"])["primary_domain"] == "plesk-site.com"
    job = svc.db.one("SELECT kind, project_id FROM jobs WHERE id=?", (out["job_id"],))
    assert job["kind"] == "crawl.project" and job["project_id"] == out["project_id"]
    with pytest.raises(HostingError, match="zaten"):
        svc.hosting.add_project("Hosting", "plesk-site.com")
    with pytest.raises(HostingError, match="listesinde yok"):
        svc.hosting.add_project("Hosting", "baskasi.com")  # panelde olmayan alan adı eklenmez


def test_remove_and_missing(svc: Services) -> None:
    connect(svc, "plesk", user=None)
    assert svc.hosting.remove("Hosting") == {"ok": True}
    assert svc.hosting.list() == []
    with pytest.raises(HostingError, match="bulunamadı"):
        svc.hosting.remove("Hosting")
    with pytest.raises(HostingError, match="bulunamadı"):
        svc.hosting.domains("Hosting")


def test_api_and_roles(svc: Services, client: TestClient) -> None:
    svc.hosting.transport = httpx2.MockTransport(FakePanel("plesk", user=""))
    body: dict[str, Any] = {"name": "Panelim", "kind": "plesk", "base_url": "panel.ornek.com", "token": SECRET}
    r = client.post("/api/hosting/test", json={k: v for k, v in body.items() if k != "name"})
    assert r.status_code == 200 and r.json()["domain_count"] == 2
    r = client.post("/api/hosting", json=body)
    assert r.status_code == 201 and SECRET not in r.text
    assert client.get("/api/hosting").json()[0]["name"] == "Panelim"
    d = client.get("/api/hosting/Panelim/domains").json()
    assert {x["domain"] for x in d["domains"]} == {"ornek.com", "plesk-site.com"}
    assert client.post("/api/hosting/Panelim/add-project", json={"domain": "plesk-site.com"}).status_code == 201
    assert client.post("/api/hosting", json={**body, "token": "kisa kisa"}).status_code == 400
    assert client.delete("/api/hosting/Panelim").status_code == 200
    # Sunucuda okuma da dahil yalnız yönetici (reseller listesi başkalarının alan adlarıdır).
    for role in ("editor", "viewer"):
        assert not permitted(role, "GET", "/api/hosting") and not permitted(role, "GET", "/api/hosting/x/domains")
        assert not permitted(role, "POST", "/api/hosting")
    assert permitted("admin", "GET", "/api/hosting")
