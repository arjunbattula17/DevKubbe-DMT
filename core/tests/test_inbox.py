# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gelen Mesajlar (Faz 59): site gelen kutusu adresinden çekme, sayfalama, ilk eşitleme, hata iletileri, durum/not,
üyelik süzgeci, API ve sunucu yetkileri. Gerçek siteye istek atılmaz (httpx2.MockTransport)."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from pcc.inbox import model
from pcc.inbox import service as inbox_service
from pcc.server_guard import permitted
from pcc.services import Services
from pcc.team import access
from pcc.timeutil import iso, utcnow

TOKEN = "a" * 40


def _project(svc: Services, name: str, domain: str) -> int:
    return svc.projects.create({"name": name, "primary_domain": domain})["id"]


def _ago(**kw: float) -> str:
    return iso(utcnow() - timedelta(**kw))


class FakeSite:
    """Sözleşmeye uyan sahte site: `since >=`, `limit`, sıralama ve has_more."""

    def __init__(self, items: list[dict[str, Any]] | None = None, *, status: int = 200, body: Any = None) -> None:
        self.items = items or []
        self.status = status
        self.body = body
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx2.Response(self.status, headers={"location": "https://www.alfa.test/api/devkubbe/inbox"})
        if self.body is not None:
            return httpx2.Response(200, content=self.body if isinstance(self.body, bytes) else
                                   json.dumps(self.body).encode())
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx2.Response(401, json={"error": "unauthorized"})
        since = request.url.params.get("since")
        limit = int(request.url.params.get("limit", "200"))
        rows = sorted((x for x in self.items if not since or x["created_at"] >= since),
                      key=lambda x: (x["created_at"], x["id"]))
        return httpx2.Response(200, json={"version": 1, "items": rows[:limit], "has_more": len(rows) > limit})


def _msg(i: int, created: str, **kw: Any) -> dict[str, Any]:
    return {"id": f"iletisim:{i}", "kind": "iletisim", "form": "İletişim formu", "name": f"Kişi {i}",
            "email": f"k{i}@example.com", "phone": "0555", "subject": f"Konu {i}", "message": "Merhaba",
            "page": "/iletisim", "created_at": created, **kw}


def _connect(svc: Services, site: FakeSite, pid: int) -> None:
    svc.inbox.transport = httpx2.MockTransport(site)
    svc.inbox.connect(pid, endpoint_url=None, token=TOKEN)


def test_normalize_kirpar_ve_gecersizi_atlar() -> None:
    row = model.normalize({"id": "x:1", "kind": "BILINMEYEN", "name": "A" * 500, "message": "çok\x00satır",
                           "created_at": "2026-11-05T12:30:00.123456+03:00",
                           "extra": {"Kişi sayısı": 4, "KVKK": True, "liste": [1], "": "boş"}})
    assert row is not None
    assert row["kind"] == "diger" and len(row["name"]) == model.LIMITS["name"]
    assert row["body"] == "çoksatır"
    assert row["received_at"] == "2026-11-05T09:30:00.123Z"  # UTC, milisaniyeye aşağı yuvarlanır
    assert json.loads(row["extra_json"]) == {"Kişi sayısı": "4", "KVKK": "Evet"}
    assert model.normalize({"id": "x", "created_at": "dün"}) is None
    assert model.normalize({"created_at": "2026-11-05T00:00:00Z"}) is None
    assert model.normalize("metin") is None


def test_ilk_esitleme_eskileri_okundu_sayar_bildirim_yok(svc: Services) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    site = FakeSite([_msg(1, _ago(days=30)), _msg(2, _ago(hours=2))])
    _connect(svc, site, pid)
    r = svc.inbox.poll_one(pid)
    assert r["inserted"] == 2 and r["new"] == 1 and r["error_tr"] is None
    assert site.requests[0].url.path == "/api/devkubbe/inbox"
    assert site.requests[0].url.host == "alfa.test" and "since" not in site.requests[0].url.params
    rows = {m["remote_id"]: m for m in svc.inbox.list()["items"]}
    assert rows["iletisim:1"]["status"] == "okundu" and rows["iletisim:2"]["status"] == "yeni"
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='inbox.new'") == 0
    # İkinci çekme: imleçle (since) istenir, tekrar eden kayıt eklenmez, yeni kayıt bildirim üretir.
    site.items.append(_msg(3, _ago(minutes=1), name="Yeni Kişi", subject="Umre fiyatı"))
    r = svc.inbox.poll_one(pid)
    assert r["inserted"] == 1 and r["new"] == 1
    assert site.requests[-1].url.params.get("since")
    note = svc.db.one("SELECT title_tr, body_tr FROM notifications WHERE kind='inbox.new'")
    assert note == {"title_tr": "Alfa: 1 yeni mesaj", "body_tr": "Yeni Kişi — Umre fiyatı"}
    assert svc.db.scalar("SELECT count(*) FROM inbox_messages") == 3


def test_sayfalama_has_more(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model, "PAGE_LIMIT", 2)
    pid = _project(svc, "Alfa", "alfa.test")
    site = FakeSite([_msg(i, _ago(minutes=100 - i)) for i in range(7)])
    _connect(svc, site, pid)
    r = svc.inbox.poll_one(pid)
    assert r["inserted"] == 7 and r["error_tr"] is None
    assert [q.url.params["limit"] for q in site.requests] == ["2"] * len(site.requests)
    assert len(site.requests) == 6  # since >= son kayıt: her sayfada bir kayıt tekrar gelir ve atlanır


def test_site_durumu_guncellenir_ama_dekubbe_durumu_korunur(svc: Services) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    created = _ago(hours=1)
    site = FakeSite([_msg(1, created, site_status="yeni")])
    _connect(svc, site, pid)
    svc.inbox.poll_one(pid)
    mid = svc.inbox.list()["items"][0]["id"]
    svc.inbox.set_status(mid, "yanitlandi", note="Arandı", set_note=True)
    site.items[0]["site_status"] = "okundu"
    svc.inbox.poll_one(pid)
    m = svc.inbox.get(mid)
    assert m["site_status"] == "okundu" and m["status"] == "yanitlandi" and m["note"] == "Arandı"
    # Siteden kaybolan kayıt silinmez
    site.items.clear()
    svc.inbox.poll_one(pid)
    assert svc.inbox.get(mid)["remote_id"] == "iletisim:1"



def test_gunun_ilk_cekmesi_bastan_gec_gorunen_kaydi_yakalar(svc: Services) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    site = FakeSite([_msg(1, _ago(hours=5)), _msg(2, _ago(hours=1))])
    _connect(svc, site, pid)
    assert svc.inbox.poll_one(pid)["full"] is False  # ilk eşitleme zaten baştan
    cursor = svc.db.scalar("SELECT cursor FROM inbox_sources WHERE project_id=?", (pid,))
    # Taslakken görünmeyen başvuru sonradan gönderildi: tarihi imleçten eski.
    site.items.append(_msg(3, _ago(hours=3), kind="basvuru", name="Geç Gelen"))
    r = svc.inbox.poll_one(pid)
    assert r["full"] is False and r["inserted"] == 0  # aynı gün: imleçle, kaçar
    assert site.requests[-1].url.params.get("since") == cursor
    with svc.db.tx() as c:
        c.execute("UPDATE inbox_sources SET last_run_at=? WHERE project_id=?", (_ago(days=1, hours=1), pid))
    r = svc.inbox.poll_one(pid)
    assert r["full"] is True and r["inserted"] == 1 and r["new"] == 1
    assert "since" not in site.requests[-1].url.params
    assert svc.db.scalar("SELECT cursor FROM inbox_sources WHERE project_id=?", (pid,)) == cursor
    late = next(m for m in svc.inbox.list()["items"] if m["remote_id"] == "iletisim:3")
    assert late["status"] == "yeni" and late["name"] == "Geç Gelen"
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='inbox.new'") == 1
    assert svc.inbox.poll_one(pid)["full"] is False

@pytest.mark.parametrize(("status", "body", "expected"), [
    (404, None, "404"),
    (401, None, "401"),
    (403, None, "Cloudflare"),
    (301, None, "yönlendiriyor"),
    (500, None, "HTTP 500"),
    (200, b"<html>bot</html>", "JSON değil"),
    (200, {"version": 2, "items": []}, "sürümü"),
    (200, {"version": 1}, "items"),
])
def test_hata_iletileri_turkce_ve_bildirim(svc: Services, status: int, body: Any, expected: str) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    _connect(svc, FakeSite(status=status, body=body), pid)
    r = svc.inbox.poll_one(pid)
    assert expected in r["error_tr"]
    src = svc.inbox.overview()["projects"][0]
    assert src["last_error"] == r["error_tr"] and src["last_ok_at"] is None
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='inbox.error'") == 1
    svc.inbox.poll_one(pid)  # süren hata yeniden bildirilmez
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='inbox.error'") == 1


def test_kisa_kesinti_bildirilmez_suren_hata_gunde_bir(svc: Services) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    site = FakeSite([_msg(1, _ago(hours=1))])
    svc.inbox.transport = httpx2.MockTransport(site)
    svc.inbox.connect(pid, endpoint_url=None, token=TOKEN)

    def count() -> int:
        return svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='inbox.error'")

    def last_ok(**kw: float) -> None:
        with svc.db.tx() as c:
            c.execute("UPDATE inbox_sources SET last_ok_at=? WHERE project_id=?", (_ago(**kw), pid))

    svc.inbox.poll_one(pid)
    site.status = 502  # dağıtım sırasında kısa kesinti
    svc.inbox.poll_one(pid)
    svc.inbox.poll_one(pid)
    assert count() == 0
    site.status = 200
    svc.inbox.poll_one(pid)
    last_ok(hours=5)  # DevKubbe kapalıydı: ilk hata tek başına yetmez
    site.status = 502
    svc.inbox.poll_one(pid)
    assert count() == 0
    svc.inbox.poll_one(pid)
    svc.inbox.poll_one(pid)
    assert count() == 1
    with svc.db.tx() as c:
        c.execute("UPDATE notifications SET ts=? WHERE kind='inbox.error'", (_ago(hours=25),))
    svc.inbox.poll_one(pid)
    assert count() == 2


def test_yanlis_anahtar_401(svc: Services) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    site = FakeSite([_msg(1, _ago(hours=1))])
    svc.inbox.transport = httpx2.MockTransport(site)
    svc.inbox.connect(pid, endpoint_url=None, token="b" * 40)
    assert svc.inbox.test(pid) == {"ok": False, "message_tr": svc.inbox.poll_one(pid)["error_tr"]}
    svc.inbox.connect(pid, endpoint_url=None, token=TOKEN)
    assert svc.inbox.test(pid)["ok"] is True


def test_baglanti_dogrulama_ve_anahtar_gizli(svc: Services) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    with pytest.raises(inbox_service.InboxError, match="İlk bağlantıda anahtar"):
        svc.inbox.connect(pid, endpoint_url=None, token=None)
    with pytest.raises(inbox_service.InboxError, match="karakter"):
        svc.inbox.connect(pid, endpoint_url=None, token="kisa")
    with pytest.raises(inbox_service.InboxError, match="https"):
        svc.inbox.connect(pid, endpoint_url="http://alfa.test/api/devkubbe/inbox", token=TOKEN)
    src = svc.inbox.connect(pid, endpoint_url="https://api.alfa.test/api/devkubbe/inbox", token=TOKEN)
    assert src["endpoint_url"] == "https://api.alfa.test/api/devkubbe/inbox" and src["enabled"] is True
    assert TOKEN not in json.dumps(svc.inbox.overview())
    assert svc.credentials.get_secret("inbox:alfa") == TOKEN
    # Anahtarsız güncelleme mevcut anahtarı korur; kapatma mesajları silmez
    src = svc.inbox.connect(pid, endpoint_url=None, token=None, enabled=False)
    assert src["enabled"] is False and svc.credentials.get_secret("inbox:alfa") == TOKEN
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='inbox.connect'") == 2


def test_arama_suzgec_ve_toplu_okundu(svc: Services) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    b = _project(svc, "Beta", "beta.test")
    _connect(svc, FakeSite([_msg(1, _ago(hours=3), name="İsmail Işık"),
                            _msg(2, _ago(hours=2), kind="talep", subject="Tur teklifi")]), a)
    svc.inbox.poll_one(a)
    _connect(svc, FakeSite([_msg(9, _ago(hours=1), extra={"Kişi sayısı": "4"})]), b)
    svc.inbox.poll_one(b)
    assert svc.inbox.list()["total"] == 3
    assert [m["remote_id"] for m in svc.inbox.list(q="ismail ışık")["items"]] == ["iletisim:1"]
    assert svc.inbox.list(q="KİŞİ SAYISI")["total"] == 1  # extra alanları da aranır
    assert svc.inbox.list(kind="talep")["items"][0]["kind_tr"] == model.KIND_TR["talep"]
    assert svc.inbox.list(project_id=b)["total"] == 1
    assert svc.inbox.overview()["counts"]["new"] == 3
    assert svc.inbox.mark_all_read(project_id=a) == {"updated": 2}
    assert svc.inbox.list(status="yeni")["total"] == 1
    assert svc.inbox.list(status="acik")["total"] == 3
    assert svc.inbox.overview()["counts"]["by_status"] == {**dict.fromkeys(model.STATUSES, 0), "yeni": 1, "okundu": 2}


def test_kurban_turu_yalniz_boyle_mesaj_varsa_suzgecte(svc: Services) -> None:
    a = _project(svc, "Örnek", "ornek.com")
    _connect(svc, FakeSite([_msg(1, _ago(hours=1))]), a)
    svc.inbox.poll_one(a)
    assert "kurban" not in [k["key"] for k in svc.inbox.overview()["kinds"]]
    with svc.db.tx() as c:
        c.execute("UPDATE inbox_messages SET kind='kurban'")
    assert "kurban" in [k["key"] for k in svc.inbox.overview()["kinds"]]


def test_uyelik_suzgeci(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _project(svc, "Alfa", "alfa.test")
    b = _project(svc, "Beta", "beta.test")
    _connect(svc, FakeSite([_msg(1, _ago(hours=1))]), a)
    svc.inbox.poll_one(a)
    _connect(svc, FakeSite([_msg(2, _ago(hours=1))]), b)
    svc.inbox.poll_one(b)
    hidden = svc.inbox.list(project_id=b)["items"][0]["id"]
    only_a = frozenset({a})
    monkeypatch.setattr(inbox_service, "visible_projects", lambda db: only_a)
    monkeypatch.setattr(access, "visible_projects", lambda db: only_a)
    assert [p["id"] for p in svc.inbox.overview()["projects"]] == [a]
    assert {m["project_id"] for m in svc.inbox.list()["items"]} == {a}
    assert svc.inbox.overview()["counts"]["total"] == 1
    with pytest.raises(inbox_service.InboxNotFound):
        svc.inbox.get(hidden)
    with pytest.raises(inbox_service.InboxNotFound):
        svc.inbox.set_status(hidden, "okundu")


def test_api(client: TestClient, svc: Services) -> None:
    pid = _project(svc, "Alfa", "alfa.test")
    svc.inbox.transport = httpx2.MockTransport(FakeSite([_msg(1, _ago(hours=1))]))
    r = client.post(f"/api/inbox/sources/{pid}", json={"token": TOKEN})
    assert r.status_code == 200 and "token" not in r.json()
    assert client.post(f"/api/inbox/sources/{pid}", json={"token": "kisa"}).status_code == 400
    assert client.post(f"/api/inbox/sources/{pid}/test").json()["ok"] is True
    assert client.post("/api/inbox/poll", json={"project_id": pid}).status_code == 202
    svc.inbox.poll_one(pid)
    msgs = client.get("/api/inbox/messages").json()
    assert msgs["total"] == 1
    mid = msgs["items"][0]["id"]
    r = client.post(f"/api/inbox/messages/{mid}", json={"status": "kapandi", "note": "Satış oldu"})
    assert r.status_code == 200 and r.json()["status_tr"] == "Kapandı" and r.json()["note"] == "Satış oldu"
    # Not gönderilmezse korunur
    assert client.post(f"/api/inbox/messages/{mid}", json={"status": "okundu"}).json()["note"] == "Satış oldu"
    assert client.post(f"/api/inbox/messages/{mid}", json={"status": "bilinmez"}).status_code == 422
    assert client.get("/api/inbox/messages/999").status_code == 404
    assert client.get("/api/inbox").json()["counts"]["total"] == 1
    assert client.post("/api/inbox/mark-read", json={}).json() == {"updated": 0}


def test_poll_isi_ve_zamanlama(svc: Services) -> None:
    assert svc.registry.has("inbox.poll")
    svc.scheduler.ensure_defaults()
    row = svc.db.one("SELECT job_kind, interval_s FROM schedules WHERE key='inbox.poll'")
    assert row == {"job_kind": "inbox.poll", "interval_s": 600}
    assert svc.inbox.poll_all()["projects"] == 0  # bağlı proje yoksa boş geçer


def test_sunucu_yetkileri() -> None:
    for path in ("/api/inbox/messages/3", "/api/inbox/mark-read", "/api/inbox/poll"):
        assert permitted("editor", "POST", path), path
        assert not permitted("viewer", "POST", path), path
    for path in ("/api/inbox/sources/3", "/api/inbox/sources/3/test"):
        assert not permitted("editor", "POST", path), path
        assert permitted("admin", "POST", path), path
    assert permitted("viewer", "GET", "/api/inbox/messages")
