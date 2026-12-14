# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulama Mağazası İzleme (Faz 47): ekleme/silme, halka açık kaynak ayrıştırma (sahte istemci, ağa
çıkılmaz), yayından kalkma alarmı."""

from __future__ import annotations

from typing import Any

import pytest

from pcc.appstore.service import AppStoreError
from pcc.services import Services


class _FakeResponse:
    def __init__(self, status_code: int, *, text: str = "", json_body: Any = None) -> None:
        self.status_code = status_code
        self.text = text
        self._json = json_body

    def json(self) -> Any:
        if self._json is None:
            raise ValueError("json yok")
        return self._json


class _FakeClient:
    def __init__(self, responses: dict[str, _FakeResponse]) -> None:
        self.responses = responses
        self.closed = False

    def get(self, url: str, headers: dict[str, str] | None = None) -> _FakeResponse:
        for prefix, resp in self.responses.items():
            if url.startswith(prefix):
                return resp
        raise AssertionError(f"beklenmeyen adres: {url}")

    def close(self) -> None:
        self.closed = True


_PLAY_HTML = (
    '<html><body><script type="application/ld+json" nonce="x">'
    '{"@context":"https://schema.org","@type":"SoftwareApplication","name":"Örnek Uygulama",'
    '"aggregateRating":{"@type":"AggregateRating","ratingValue":"4.5","ratingCount":"1200"},'
    '"offers":[{"@type":"Offer","price":"0","priceCurrency":"TRY"}]}</script></body></html>'
)

_ITUNES_JSON = {
    "resultCount": 1,
    "results": [{
        "trackName": "Örnek Uygulama", "version": "2.1.0", "currentVersionReleaseDate": "2026-10-01T00:00:00Z",
        "averageUserRating": 4.6, "userRatingCount": 300, "price": 0.0, "currency": "TRY",
        "trackViewUrl": "https://apps.apple.com/tr/app/ornek/id123456789",
    }],
}


def test_add_ve_liste(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    listing = svc.appstore.add(p["id"], "android", "com.ornek.uygulama", label="Örnek")
    assert listing["platform"] == "android"
    assert listing["last"] is None
    rows = svc.appstore.list_for_project(p["id"])
    assert len(rows) == 1


def test_gecersiz_platform_reddedilir(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    with pytest.raises(AppStoreError):
        svc.appstore.add(p["id"], "windows", "x")


def test_check_one_play_json_ld(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    listing = svc.appstore.add(p["id"], "android", "com.ornek.uygulama")
    client = _FakeClient({"https://play.google.com/store/apps/details": _FakeResponse(200, text=_PLAY_HTML)})
    result = svc.appstore.check_one(listing["id"], client=client)
    assert result["last"]["published"] is True
    assert result["last"]["name"] == "Örnek Uygulama"
    assert result["last"]["rating"] == 4.5
    # Play'in halka açık sayfasında sürüm/son güncelleme güvenilir çıkmaz; uydurulmaz (kural 6).
    assert result["last"]["version"] is None
    assert result["last"]["last_updated"] is None
    assert not client.closed  # dışarıdan verilen istemci check_one tarafından kapatılmaz


def test_check_one_appstore_lookup(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.uygulama")
    client = _FakeClient({"https://itunes.apple.com/lookup": _FakeResponse(200, json_body=_ITUNES_JSON)})
    result = svc.appstore.check_one(listing["id"], client=client)
    assert result["last"]["published"] is True
    assert result["last"]["version"] == "2.1.0"
    assert result["last"]["last_updated"] == "2026-10-01T00:00:00Z"


def test_puansiz_ios_uygulama_sifir_puan_gostermez() -> None:
    from pcc.appstore.client import fetch_appstore

    body = {"resultCount": 1, "results": [{**_ITUNES_JSON["results"][0], "averageUserRating": 0,
                                           "userRatingCount": 0}]}
    out = fetch_appstore("com.ornek.uygulama",
                         _FakeClient({"https://itunes.apple.com/lookup": _FakeResponse(200, json_body=body)}))
    assert out["rating"] is None
    assert out["rating_count"] == 0


def test_check_one_bulunamadi_alarm_acar(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    listing = svc.appstore.add(p["id"], "android", "com.yok.uygulama")
    client = _FakeClient({"https://play.google.com/store/apps/details": _FakeResponse(404)})
    result = svc.appstore.check_one(listing["id"], client=client)
    assert result["last"]["published"] is False
    alerts = svc.db.query("SELECT * FROM site_alerts WHERE project_id=? AND kind='appstore_removed'", (p["id"],))
    assert len(alerts) == 1
    assert alerts[0]["resolved_at"] is None


def test_check_one_bulundu_once_acik_alarmi_kapatir(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    listing = svc.appstore.add(p["id"], "android", "com.ornek.uygulama")
    svc.appstore.check_one(listing["id"], client=_FakeClient(
        {"https://play.google.com/store/apps/details": _FakeResponse(404)}))
    svc.appstore.check_one(listing["id"], client=_FakeClient(
        {"https://play.google.com/store/apps/details": _FakeResponse(200, text=_PLAY_HTML)}))
    alerts = svc.db.query("SELECT * FROM site_alerts WHERE project_id=? AND kind='appstore_removed'", (p["id"],))
    assert all(a["resolved_at"] is not None for a in alerts)


def _hesap(svc: Services, platform: str) -> int:
    with svc.db.tx() as c:
        cur = c.execute("INSERT INTO app_store_accounts(platform, label, credential_label, meta_json, created_at,"
                        " updated_at) VALUES (?, 'H', 'x', '{}', '2026-10-26', '2026-10-26')", (platform,))
        return int(cur.lastrowid)


def test_resmi_hesapli_hic_yayinlanmamis_uygulama_kalkmis_sayilmaz(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    acc = _hesap(svc, "android")
    listing = svc.appstore.add(p["id"], "android", "com.kapali.test", account_id=acc)
    not_found = _FakeClient({"https://play.google.com/store/apps/details": _FakeResponse(404)})
    assert svc.appstore.check_one(listing["id"], client=not_found)["last"]["published"] is False
    assert not svc.db.query("SELECT * FROM site_alerts WHERE kind='appstore_removed' AND resolved_at IS NULL")
    # Bir kez yayında görüldükten sonra kaybolursa yine kritik alarm açılır.
    svc.appstore.check_one(listing["id"], client=_FakeClient(
        {"https://play.google.com/store/apps/details": _FakeResponse(200, text=_PLAY_HTML)}))
    svc.appstore.check_one(listing["id"], client=not_found)
    assert len(svc.db.query("SELECT * FROM site_alerts WHERE kind='appstore_removed' AND resolved_at IS NULL")) == 1

def test_check_due_birden_fazla_kayit(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    android = svc.appstore.add(p["id"], "android", "com.ornek.a")
    ios = svc.appstore.add(p["id"], "ios", "com.ornek.b")
    client = _FakeClient({
        "https://play.google.com/store/apps/details": _FakeResponse(200, text=_PLAY_HTML),
        "https://itunes.apple.com/lookup": _FakeResponse(200, json_body=_ITUNES_JSON),
    })
    result = svc.appstore.check_due(client=client)
    assert result == {"checked": 2, "removed": 0, "failed": 0}
    rows = {r["id"]: r for r in svc.appstore.list_for_project(p["id"])}
    assert rows[android["id"]]["last"]["published"] is True
    assert rows[ios["id"]]["last"]["published"] is True


def test_remove(svc: Services) -> None:
    p = svc.projects.create({"name": "Test"})
    listing = svc.appstore.add(p["id"], "android", "com.ornek.uygulama")
    svc.appstore.remove(listing["id"])
    assert svc.appstore.list_for_project(p["id"]) == []


def test_analitik_hazirlaniyor_hata_sayilmaz(svc: Services) -> None:
    from pcc.appstore.sync import PREPARING

    p = svc.projects.create({"name": "Test"})
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.uygulama", account_id=_hesap(svc, "ios"))
    svc.appstore.sync._set_state(listing["id"], "analytics", ok=False, error=PREPARING)
    svc.appstore.sync._set_state(listing["id"], "installs", ok=False, error="Vendor Number girilmemiş")
    app = next(a for a in svc.appstore.views.list_apps() if a["id"] == listing["id"])
    assert app["sync"]["failing"] == ["installs"]
