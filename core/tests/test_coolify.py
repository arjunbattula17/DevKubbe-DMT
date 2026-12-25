# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Coolify deploy takibi: sahte Coolify API (httpx2.MockTransport) ile eşleştirme, bildirim ve hata yolları."""

import json
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from pcc.coolify import CoolifyError, commit_subject, fqdn_hosts, is_bad_status, log_tail, normalize_repo
from pcc.services import Services
from pcc.timeutil import now_iso

TOKEN = "1|gizli-coolify-token-abc"


class FakeCoolify:
    def __init__(self) -> None:
        self.token = TOKEN
        self.down = False
        self.calls: list[str] = []
        self.deploy_forbidden = False
        self.deploy_requests: list[tuple[str, str]] = []
        self.apps: list[dict[str, Any]] = [
            {"uuid": "app-ornekgezi", "name": "ornekgezi:master-app-ornekgezi", "fqdn": "https://ornekgezi.com.tr,https://www.ornekgezi.com.tr",
             "git_repository": "ornek-kullanici/ornekgezi", "git_branch": "master", "status": "running:healthy"},
            {"uuid": "app-umre", "name": "ornek-kullanici/ornekumre-main:main-app-umre", "fqdn": None,
             "git_repository": "ornek-kullanici/ornekumre-main", "git_branch": "main", "status": "running:healthy"},
            {"uuid": "app-baska", "name": "ornekbagis", "fqdn": "https://ornekbagis.com",
             "git_repository": "ornek-kullanici/ornekbagis", "git_branch": "main", "status": "running:unknown"},
        ]
        self.deployments: dict[str, list[dict[str, Any]]] = {
            "app-ornekgezi": [self.dep("old1", "failed", "aaaaaaa1", "eski hata", "2026-01-01T10:00:00.000000Z")],
            "app-umre": [], "app-baska": [],
        }

    @staticmethod
    def dep(uuid: str, status: str, commit: str, msg: str, when: str | None = None, logs: Any = None) -> dict[str, Any]:
        when = when or now_iso()
        return {"deployment_uuid": uuid, "status": status, "commit": commit, "commit_message": msg,
                "created_at": when, "updated_at": when,
                "finished_at": when if status in ("finished", "failed") else None,
                "deployment_url": f"/project/p/env/application/x/deployment/{uuid}",
                "logs": logs,
                "application_name": "ornekgezi:master-app-ornekgezi"}

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request.url.path)
        if self.down:
            raise httpx2.ConnectError("bağlantı yok")
        if request.headers.get("Authorization") != f"Bearer {self.token}":
            return httpx2.Response(401, json={"message": "Unauthenticated."})
        path = request.url.path.removeprefix("/api/v1")
        if path == "/version":
            return httpx2.Response(200, text="4.0.0")
        if path == "/applications":
            return httpx2.Response(200, json=self.apps)
        if path == "/deployments":
            return httpx2.Response(200, json=[d for ds in self.deployments.values() for d in ds
                                              if d["status"] in ("queued", "in_progress")])
        if path.startswith("/deployments/applications/"):
            ds = self.deployments.get(path.rsplit("/", 1)[1], [])
            return httpx2.Response(200, json={"count": len(ds), "deployments": ds})
        if path == "/deploy":
            if self.deploy_forbidden:
                return httpx2.Response(403, json={"message": "Missing required permissions: deploy"})
            if request.method != "POST":   # Coolify 4.7: GET /deploy -> 405 "This endpoint has changed to a POST"
                return httpx2.Response(405, json={"message": "This endpoint has changed to a POST request."})
            body = json.loads(request.content)
            uuid = body["uuid"]
            self.deploy_requests.append((uuid, "true" if body["force"] is True else "false"))
            dep = f"yeni-{len(self.deploy_requests)}"
            return httpx2.Response(200, json={"deployments": [
                {"message": "Application deployment queued.", "resource_uuid": uuid, "deployment_uuid": dep}]})
        return httpx2.Response(404)


@pytest.fixture
def fake(svc: Services) -> FakeCoolify:
    f = FakeCoolify()
    svc.coolify.transport = httpx2.MockTransport(f.handler)
    svc.projects.create({"name": "Örnek Gezi", "primary_domain": "ornekgezi.com.tr"})
    svc.projects.create({"name": "Örnek Umre", "primary_domain": "www.ornekumre.com", "connections": [
        {"kind": "repo", "config": {"path": "C:/x", "remote_url": "https://github.com/ornek-kullanici/ornekumre-main.git",
                                    "default_branch": "main"}}]})
    return f


def _notes(svc: Services, kind: str) -> list[dict[str, Any]]:
    return svc.db.query("SELECT title_tr, body_tr, severity FROM notifications WHERE kind=? ORDER BY id", (kind,))


def test_yardimcilar() -> None:
    assert normalize_repo("https://github.com/DenizOrnek1/ornektur.git") == "denizornek1/ornektur"
    assert normalize_repo("git@github.com:ornek-kullanici/ornekgezi.git") == "ornek-kullanici/ornekgezi"
    assert normalize_repo("ornek-kullanici/ornekgezi") == "ornek-kullanici/ornekgezi"
    assert normalize_repo(None) is None
    assert fqdn_hosts("https://a.com,www.a.com,http://a.com:80/x") == ["a.com", "www.a.com"]
    assert is_bad_status("exited:unhealthy") and is_bad_status("running:unhealthy")
    assert not is_bad_status("running:unknown") and not is_bad_status("running:healthy")
    logs = json.dumps([{"output": "npm run build", "hidden": False}, {"output": "gizli", "hidden": True},
                       {"output": "Error: build failed\n  at x", "hidden": False}])
    assert log_tail(logs) == "npm run build\nError: build failed\n  at x"
    assert log_tail(logs, include_hidden=True) == "npm run build\ngizli\nError: build failed\n  at x"
    # Satır sonu silinmiş iletide "Co-Authored-By" eki konuya yapışmaz; uzun konu "…" ile biter
    assert commit_subject("Takvim (.claude/takvim.json)Co-Authored-By: C <n@x>") == "Takvim (.claude/takvim.json)"
    assert commit_subject("Konu\n\nGövde\nSigned-off-by: A") == "Konu"
    assert commit_subject("a" * 130) == "a" * 119 + "…" and commit_subject(None) == ""


def test_yanlis_token_kaydedilmez(svc: Services, fake: FakeCoolify) -> None:
    with pytest.raises(CoolifyError, match="401"):
        svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", "yanlis-token-123")
    assert svc.coolify.servers() == [] and svc.credentials.list() == []


def test_ilk_esitleme_eslestirir_gecmisi_bildirmez(client: TestClient, svc: Services, fake: FakeCoolify) -> None:
    r = client.post("/api/coolify/servers", json={"name": "Hetzner 1", "base_url": "http://1.2.3.4:8000/api/v1/",
                                                  "token": TOKEN})
    assert r.status_code == 201, r.text
    assert TOKEN not in r.text and r.json()["base_url"] == "http://1.2.3.4:8000" and r.json()["insecure"]
    svc.coolify.sync()
    ov = client.get("/api/coolify/overview").json()
    assert TOKEN not in json.dumps(ov)
    by = {a["uuid"]: a for a in ov["apps"]}
    assert by["app-ornekgezi"]["project_name"] == "Örnek Gezi"
    assert by["app-ornekgezi"]["match_reason"].startswith("alan adı")
    assert by["app-umre"]["project_name"] == "Örnek Umre" and by["app-umre"]["match_reason"].startswith("repo")
    assert by["app-baska"]["project_id"] is None
    assert by["app-ornekgezi"]["latest"]["status"] == "failed"
    assert by["app-ornekgezi"]["latest"]["url"].startswith("http://1.2.3.4:8000/project/")
    assert _notes(svc, "coolify.deploy_failed") == [], "ilk eşitlemedeki eski hata bildirilmemeli"


def test_deploy_basarisiz_ve_basarili_bildirim(svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    pid = svc.db.scalar("SELECT id FROM projects WHERE name='Örnek Gezi'")
    fake.deployments["app-ornekgezi"].insert(0, fake.dep("d1", "in_progress", "bbbbbbb2", "yeni özellik"))
    svc.coolify.kick(pid)
    svc.coolify.sync(fast=True)
    assert _notes(svc, "coolify.deploy_failed") == []
    logs = json.dumps([{"output": "Step 5/9 RUN npm run build", "hidden": False},
                       {"output": "Type error: x is not defined", "hidden": False}])
    fake.deployments["app-ornekgezi"][0] = fake.dep("d1", "failed", "bbbbbbb2", "yeni özellik", logs=logs)
    svc.coolify.sync(fast=True)
    svc.coolify.sync()
    (n,) = _notes(svc, "coolify.deploy_failed")
    assert n["severity"] == "error" and "Örnek Gezi" in n["title_tr"] and "BAŞARISIZ" in n["title_tr"]
    assert "bbbbbbb yeni özellik" in n["body_tr"] and "Type error: x is not defined" in n["body_tr"]

    fake.deployments["app-ornekgezi"].insert(0, fake.dep("d2", "finished", "ccccccc3", "düzeltme"))
    svc.coolify.sync()
    svc.coolify.sync()
    (ok,) = _notes(svc, "coolify.deploy_ok")
    assert ok["severity"] == "success" and "canlıda" in ok["title_tr"] and "ccccccc düzeltme" in ok["body_tr"]


def test_canli_deploy_gunlugu_katlanmis_adimlari_da_getirir(svc: Services, fake: FakeCoolify) -> None:
    # Faz 50c: saklanan log_tail (12 satır, katlanmış adımlar hariç) yalnızca genel bir hata gösterebilir;
    # "Sorunu çöz" canlıdan (Coolify API) daha uzun, katlanmış adımlar dahil bir günlük çeker.
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    app_id = svc.db.scalar("SELECT id FROM coolify_apps WHERE uuid='app-ornekgezi'")
    logs = json.dumps([
        {"output": "Step 5/9 RUN npm run build", "hidden": True},
        {"output": "Error: \"x\" rehberinin görseli bulunamadı: public/images/x.webp", "hidden": True},
        {"output": "ERROR: failed to build: failed to solve: process did not complete", "hidden": False},
    ])
    fake.deployments["app-ornekgezi"][0] = fake.dep("old1", "failed", "aaaaaaa1", "eski hata", logs=logs)
    tail = svc.coolify.live_deploy_log(app_id, "old1")
    assert tail is not None and "rehberinin görseli bulunamadı" in tail
    assert svc.coolify.live_deploy_log(app_id, "yok-boyle-bir-deploy") is None
    assert svc.coolify.live_deploy_log(-1, "old1") is None


def test_uygulama_durunca_uyari(svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    fake.apps[0]["status"] = "exited:unhealthy"
    svc.coolify.sync()
    (n,) = _notes(svc, "coolify.app_down")
    assert n["severity"] == "warning" and "exited:unhealthy" in n["title_tr"]
    fake.apps[0]["status"] = "running:healthy"
    svc.coolify.sync()
    assert len(_notes(svc, "coolify.app_up")) == 1


def test_sunucu_hatasi_bir_kez_bildirilir_ve_duzelir(svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    fake.down = True
    svc.coolify.sync()
    svc.coolify.sync()
    (n,) = _notes(svc, "coolify.server_error")
    assert "ulaşılamadı" in n["title_tr"]
    assert svc.coolify.servers()[0]["last_error"]
    fake.down = False
    svc.coolify.sync()
    assert svc.coolify.servers()[0]["last_error"] is None
    assert len(_notes(svc, "coolify.server_ok")) == 1


def test_hizli_tur_yalniz_sicak_uygulamalari_sorar(svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    fake.calls.clear()
    svc.coolify.sync(fast=True)
    assert fake.calls == ["/api/v1/deployments"], "sıcak uygulama yokken yalnız çalışan deploy listesi"
    svc.coolify.kick(svc.db.scalar("SELECT id FROM projects WHERE name='Örnek Gezi'"))
    fake.calls.clear()
    svc.coolify.sync(fast=True)
    assert fake.calls == ["/api/v1/deployments", "/api/v1/deployments/applications/app-ornekgezi"]


def test_token_guncelleme_ve_devre_disi(client: TestClient, svc: Services, fake: FakeCoolify) -> None:
    sid = client.post("/api/coolify/servers", json={"name": "H1", "base_url": "http://1.2.3.4:8000",
                                                    "token": TOKEN}).json()["id"]
    fake.token = "2|yeni-token-xyz-123"
    r = client.patch(f"/api/coolify/servers/{sid}", json={"token": "2|yeni-token-xyz-123"})
    assert r.status_code == 200 and svc.credentials.get_secret("coolify:H1") == "2|yeni-token-xyz-123"
    assert client.patch(f"/api/coolify/servers/{sid}", json={"enabled": False}).json()["enabled"] is False
    fake.calls.clear()
    svc.coolify.sync()
    assert fake.calls == []
    audit = [r["action"] for r in svc.db.query("SELECT action FROM audit_logs WHERE action LIKE 'coolify.%'")]
    assert audit == ["coolify.server_add", "coolify.server_update", "coolify.server_update"]


def test_elle_baglama_esitlemede_korunur(client: TestClient, svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    by = {a["uuid"]: a for a in svc.coolify.overview()["apps"]}
    umre = svc.db.scalar("SELECT id FROM projects WHERE name='Örnek Umre'")
    r = client.post(f"/api/coolify/apps/{by['app-baska']['id']}/link", json={"mode": "manual", "project_id": umre})
    assert r.status_code == 200, r.text
    client.post(f"/api/coolify/apps/{by['app-ornekgezi']['id']}/link", json={"mode": "ignored"})
    svc.coolify.sync()
    by = {a["uuid"]: a for a in svc.coolify.overview()["apps"]}
    assert by["app-baska"]["project_id"] == umre and by["app-baska"]["link_mode"] == "manual"
    assert by["app-ornekgezi"]["project_id"] is None and by["app-ornekgezi"]["link_mode"] == "ignored"
    client.post(f"/api/coolify/apps/{by['app-ornekgezi']['id']}/link", json={"mode": "auto"})
    svc.coolify.sync()
    assert {a["uuid"]: a for a in svc.coolify.overview()["apps"]}["app-ornekgezi"]["project_name"] == "Örnek Gezi"


def test_uygulamadan_proje_olustur(client: TestClient, svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    app_id = {a["uuid"]: a for a in svc.coolify.overview()["apps"]}["app-baska"]["id"]
    r = client.post(f"/api/coolify/apps/{app_id}/create-project")
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "ornekbagis" and r.json()["primary_domain"] == "ornekbagis.com"
    assert {a["uuid"]: a for a in svc.coolify.overview()["apps"]}["app-baska"]["project_name"] == "ornekbagis"


def test_proje_sunucusu_coolify_yerini_izler(svc: Services, fake: FakeCoolify) -> None:
    yeni = FakeCoolify()
    yeni.apps = []
    yeni.deployments = {}
    svc.coolify.transport = httpx2.MockTransport(
        lambda r: (yeni if r.url.host == "5.6.7.8" else fake).handler(r))
    ornekgezi = svc.db.scalar("SELECT id FROM projects WHERE name='Örnek Gezi'")
    umre = svc.db.scalar("SELECT id FROM projects WHERE name='Örnek Umre'")
    ozel = svc.projects.create({"name": "Kurban", "primary_domain": "ornekbagis.com", "server_ref": "ozel-sunucu"})
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.add_server("Hetzner 3", "http://5.6.7.8:8000", TOKEN)
    svc.coolify.sync()

    def ref(pid: int) -> str | None:
        return svc.db.scalar("SELECT server_ref FROM projects WHERE id=?", (pid,))

    # Boş alan doldurulur (bildirim yok, denetim kaydı var); elle yazılmış özel değer korunur
    assert ref(ornekgezi) == "1.2.3.4" and ref(umre) == "1.2.3.4"
    assert svc.db.scalar("SELECT server_ref FROM projects WHERE id=?", (ozel["id"],)) == "ozel-sunucu"
    assert _notes(svc, "coolify.project_moved") == []
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='coolify.project_server'") == 2

    # Taşıma sürüyor: Örnek Gezi iki sunucuda birden çalışıyor → karar verilmez
    yeni.apps = [dict(fake.apps[0], uuid="app-ornekgezi-yeni")]
    yeni.deployments = {"app-ornekgezi-yeni": []}
    svc.coolify.sync()
    assert ref(ornekgezi) == "1.2.3.4"

    # Eski uygulama durdurulunca yeni sunucuya geçer ve bir kez bildirilir
    fake.apps[0]["status"] = "exited:unhealthy"
    svc.coolify.sync()
    svc.coolify.sync()
    assert ref(ornekgezi) == "5.6.7.8" and ref(umre) == "1.2.3.4"
    (n,) = _notes(svc, "coolify.project_moved")
    assert "Hetzner 1" in n["title_tr"] and "Hetzner 3" in n["title_tr"] and "5.6.7.8" in n["body_tr"]

    # Eski uygulama silinse de yeni sunucuda kalır; geri taşınırsa geri döner
    fake.apps.pop(0)
    svc.coolify.sync()
    assert ref(ornekgezi) == "5.6.7.8"
    yeni.apps = []
    fake.apps.insert(0, {"uuid": "app-ornekgezi-2", "name": "ornekgezi", "fqdn": "https://ornekgezi.com.tr",
                         "git_repository": None, "git_branch": "master", "status": "running:healthy"})
    fake.deployments["app-ornekgezi-2"] = []
    svc.coolify.sync()
    assert ref(ornekgezi) == "1.2.3.4" and len(_notes(svc, "coolify.project_moved")) == 2


def test_yeniden_dagitim_onayla_tetiklenir_ve_izlenir(client: TestClient, svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    app_id = {a["uuid"]: a for a in svc.coolify.overview()["apps"]}["app-ornekgezi"]["id"]
    url = f"/api/coolify/apps/{app_id}/redeploy"
    r = client.post(url, json={})
    assert r.status_code == 400 and "onay" in r.json()["detail"] and fake.deploy_requests == []

    r = client.post(url, json={"confirm": True, "force": True})
    assert r.status_code == 200, r.text
    assert r.json()["deployment_uuid"] == "yeni-1" and fake.deploy_requests == [("app-ornekgezi", "true")]
    app = {a["uuid"]: a for a in svc.coolify.overview()["apps"]}["app-ornekgezi"]
    assert app["active"] and app["latest"]["deployment_uuid"] == "yeni-1"
    (audit,) = svc.db.query("SELECT summary_tr, risk FROM audit_logs WHERE action='coolify.redeploy'")
    assert "önbelleksiz" in audit["summary_tr"] and audit["risk"] == "B"
    assert TOKEN not in r.text

    # Süren deploy varken ikinci tıklama Coolify'a gitmez
    r = client.post(url, json={"confirm": True})
    assert r.status_code == 400 and "süren" in r.json()["detail"] and len(fake.deploy_requests) == 1

    # İzleme kaydı Coolify'daki bilgiyle tamamlar; bitince bildirim gelir
    fake.deployments["app-ornekgezi"].insert(0, fake.dep("yeni-1", "finished", "ddddddd4", "son commit"))
    svc.coolify.sync(fast=True)
    (ok,) = _notes(svc, "coolify.deploy_ok")
    assert "ddddddd son commit" in ok["body_tr"]
    row = svc.db.one("SELECT created_at, commit_sha FROM coolify_deployments WHERE deployment_uuid='yeni-1'")
    assert row["created_at"] and row["commit_sha"] == "ddddddd4"


def test_yeniden_dagitim_yetkisiz_token(client: TestClient, svc: Services, fake: FakeCoolify) -> None:
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", TOKEN)
    svc.coolify.sync()
    app_id = {a["uuid"]: a for a in svc.coolify.overview()["apps"]}["app-ornekgezi"]["id"]
    fake.deploy_forbidden = True
    r = client.post(f"/api/coolify/apps/{app_id}/redeploy", json={"confirm": True})
    assert r.status_code == 400 and "deploy yetkisi" in r.json()["detail"]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='coolify.redeploy'") == 0
    assert svc.db.scalar("SELECT last_error FROM coolify_servers") is None, "izleme hatası sayılmaz"
