# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 48: resmi mağaza hesapları — sahte App Store Connect / Google sunucusu (httpx2.MockTransport), ağa çıkılmaz."""

from __future__ import annotations

import base64
import gzip
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx2
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from pcc.appstore.accounts import AccountError
from pcc.appstore.asc import parse_engagement_csv, parse_sales_tsv
from pcc.appstore.jwt import sign_es256, sign_rs256
from pcc.appstore.play import _error_tr as play_error_tr
from pcc.appstore.play import decode_report, normalize_bucket, parse_installs_csv, parse_store_csv
from pcc.server_guard import permitted as _allowed
from pcc.services import Services

ISSUER = "57246542-96fe-1a63-e053-0824d011072a"


def _ec_pem() -> tuple[str, Any]:
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    return pem, key.public_key()


def _rsa_pem() -> tuple[str, Any]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    return pem, key.public_key()


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# --- JWT ---------------------------------------------------------------------------------------------------
def test_es256_imzasi_dogrulanir() -> None:
    pem, pub = _ec_pem()
    token = sign_es256(pem, {"kid": "ABCDEFGHIJ"}, {"iss": ISSUER, "aud": "appstoreconnect-v1"})
    h, c, s = token.split(".")
    assert json.loads(_b64d(h)) == {"kid": "ABCDEFGHIJ", "alg": "ES256", "typ": "JWT"}
    raw = _b64d(s)
    assert len(raw) == 64  # JWS: DER değil r‖s
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    pub.verify(der, f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256()))


def test_rs256_imzasi_dogrulanir() -> None:
    pem, pub = _rsa_pem()
    token = sign_rs256(pem, {}, {"iss": "x@y.iam.gserviceaccount.com"})
    h, c, s = token.split(".")
    pub.verify(_b64d(s), f"{h}.{c}".encode(), padding.PKCS1v15(), hashes.SHA256())


# --- ayrıştırıcılar --------------------------------------------------------------------------------------------
def test_satis_raporu_yalniz_uygulama_turleri_sayilir() -> None:
    tsv = ("Provider\tSKU\tProduct Type Identifier\tUnits\tApple Identifier\n"
           "APPLE\ta\t1F\t5\t111\nAPPLE\ta\t1T\t2\t111\nAPPLE\ta\t7\t9\t111\nAPPLE\ta\t3F\t1\t111\n"
           "APPLE\ta\tIA1\t50\t111\nAPPLE\tb\t1\t4\t222\n")
    out = parse_sales_tsv(tsv)
    assert out["111"] == {"installs": 7.0, "updates": 9.0, "redownloads": 1.0}
    assert out["222"]["installs"] == 4.0


def test_analitik_csv_uygulamaya_gore_suzulur() -> None:
    text = ("Date\tApp Name\tApp Apple Identifier\tEvent\tCounts\n"
            "2026-10-20\tX\t111\tImpression\t100\n2026-10-20\tX\t111\tImpression\t20\n"
            "2026-10-20\tX\t111\tPage view\t7\n2026-10-20\tY\t222\tImpression\t999\n")
    out = parse_engagement_csv(text, "111")
    assert out == {("2026-10-20", "impressions"): 120.0, ("2026-10-20", "page_views"): 7.0}


def test_play_utf16_kurulum_ve_magaza_dosyasi() -> None:
    csv_text = ("Date,Package Name,Daily Device Installs,Daily User Installs,Daily User Uninstalls,"
                "Active Device Installs\n2026-10-01,com.a.b,5,4,1,300\n2026-10-02,com.a.b,0,0,NA,301\n")
    text = decode_report(b"\xff\xfe" + csv_text.encode("utf-16-le"))
    out = parse_installs_csv(text)
    assert out[("2026-10-01", "installs")] == 4.0   # kullanıcı kurulumu cihaz kurulumuna tercih edilir
    assert out[("2026-10-02", "installs")] == 0.0   # dosyadaki 0 gerçek sıfırdır
    assert ("2026-10-02", "uninstalls") not in out  # NA ölçülmedi, 0 yazılmaz
    store = parse_store_csv("Date,Package name,Country / region,Store listing acquisitions,Store listing visitors,"
                            "Store listing conversion rate\n2026-10-01,com.a.b,TR,3,40,7.5%\n"
                            "2026-10-01,com.a.b,DE,1,10,10%\n")
    assert store[("2026-10-01", "store_visitors")] == 50.0
    assert store[("2026-10-01", "store_acquisitions")] == 4.0


def test_kova_adi_normallesir() -> None:
    assert normalize_bucket("gs://pubsite_prod_rev_01234567890123456789/") == "pubsite_prod_rev_01234567890123456789"
    assert normalize_bucket("") is None
    with pytest.raises(Exception):  # noqa: B017
        normalize_bucket("https://evil/../x y")


# --- sahte sunucu --------------------------------------------------------------------------------------------
class FakeStores:
    """App Store Connect + Google uçlarının küçük, durumlu taklidi."""

    def __init__(self) -> None:
        self.ios_version_state = "WAITING_FOR_REVIEW"
        self.ios_reviews: list[dict[str, Any]] = [self._ios_review("r1", 5, "Harika")]
        self.play_reviews: list[dict[str, Any]] = [self._play_review("p1", 4, "Güzel")]
        self.play_status = "inProgress"
        self.calls: list[tuple[str, str]] = []
        self.sales_days: dict[str, str] = {}
        self.no_sales: set[str] = set()
        self.old_day_status = 404
        self.play_files: dict[str, str] = {}

    @staticmethod
    def _ios_review(rid: str, rating: int, body: str) -> dict[str, Any]:
        return {"type": "customerReviews", "id": rid, "attributes": {
            "rating": rating, "title": "Başlık", "body": body, "reviewerNickname": "ali", "territory": "TUR",
            "createdDate": "2026-10-20T10:00:00-07:00"}}

    @staticmethod
    def _play_review(rid: str, stars: int, text: str) -> dict[str, Any]:
        return {"reviewId": rid, "authorName": "Ayşe", "comments": [{"userComment": {
            "text": text, "starRating": stars, "lastModified": {"seconds": "1760900000"}, "reviewerLanguage": "tr",
            "appVersionName": "1.2.0", "device": "a52"}}]}

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        path = request.url.path
        self.calls.append((request.method, path))
        if request.url.host == "api.appstoreconnect.apple.com":
            assert request.headers["Authorization"].startswith("Bearer ")
            return self._asc(request, path)
        if url.startswith("https://oauth2.googleapis.com/token"):
            form = parse_qs(request.content.decode())
            assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
            return httpx2.Response(200, json={"access_token": "ya29.sahte-belirtec", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer ya29.sahte-belirtec"
        return self._google(request, path)

    def _asc(self, request: httpx2.Request, path: str) -> httpx2.Response:
        q = parse_qs(urlsplit(str(request.url)).query)
        if path == "/v1/apps":
            return httpx2.Response(200, json={"data": [{"type": "apps", "id": "111", "attributes": {
                "name": "Umre Rehberi", "bundleId": "com.ornek.umre", "sku": "UMRE"}}], "links": {}})
        if path == "/v1/apps/111/appStoreVersions":
            return httpx2.Response(200, json={"data": [{"type": "appStoreVersions", "id": "v2", "attributes": {
                "platform": "IOS", "versionString": "2.0", "appStoreState": self.ios_version_state,
                "createdDate": "2026-10-20T08:00:00Z"}}, {"type": "appStoreVersions", "id": "v1", "attributes": {
                "platform": "IOS", "versionString": "1.0", "appStoreState": "READY_FOR_SALE",
                "createdDate": "2026-09-01T08:00:00Z"}}]})
        if path == "/v1/reviewSubmissions":
            return httpx2.Response(200, json={"data": []})
        if path == "/v1/builds":
            return httpx2.Response(200, json={"data": [{"type": "builds", "id": "b1", "attributes": {
                "version": "45", "uploadedDate": "2026-10-19T08:00:00Z", "processingState": "VALID"}}]})
        if path == "/v1/apps/111/customerReviews":
            return httpx2.Response(200, json={"data": self.ios_reviews, "included": [], "links": {}})
        if path == "/v1/salesReports":
            day = q["filter[reportDate]"][0]
            if day in self.sales_days:
                tsv = ("Provider\tProduct Type Identifier\tUnits\tApple Identifier\n"
                       f"APPLE\t1F\t{self.sales_days[day]}\t111\n")
                return httpx2.Response(200, content=gzip.compress(tsv.encode()))
            if day in self.no_sales:
                detail = "There were no sales for the date specified."
                return httpx2.Response(404, json={"errors": [{"detail": detail}]})
            old = (datetime.now(UTC).date() - timedelta(days=30)).isoformat()
            status = self.old_day_status if day < old else 404
            return httpx2.Response(status, json={"errors": [{"detail": "Report is not available yet."}]})
        if path == "/v1/apps/111/analyticsReportRequests":
            return httpx2.Response(200, json={"data": []})
        return httpx2.Response(404, json={"errors": [{"detail": f"yok: {path}"}]})

    def _google(self, request: httpx2.Request, path: str) -> httpx2.Response:
        if path == "/v1beta1/apps:search":
            return httpx2.Response(200, json={"apps": [{"packageName": "com.ornek.umre", "displayName": "Umre"}]})
        base = "/androidpublisher/v3/applications/com.ornek.umre"
        if path == f"{base}/edits" and request.method == "POST":
            return httpx2.Response(200, json={"id": "edit123"})
        if path == f"{base}/edits/edit123/tracks":
            return httpx2.Response(200, json={"tracks": [
                {"track": "production", "releases": [{"name": "1.2.0", "versionCodes": ["12"],
                                                      "status": self.play_status, "userFraction": 0.2},
                                                     # kademeli yayın sürerken eski sürüm de üretimde kalır
                                                     {"name": "1.1.0", "versionCodes": ["11"], "status": "completed"}]},
                {"track": "internal", "releases": [{"name": "1.3.0", "versionCodes": ["13"], "status": "completed"}]},
            ]})
        if path == f"{base}/edits/edit123" and request.method == "DELETE":
            return httpx2.Response(204)
        if path.endswith(":commit"):
            raise AssertionError("PCC hiçbir edit'i commit etmemeli")
        if path == f"{base}/reviews":
            return httpx2.Response(200, json={"reviews": self.play_reviews})
        if path.endswith("RateMetricSet"):
            return httpx2.Response(200, json={"freshnessInfo": {"freshnesses": [
                {"aggregationPeriod": "DAILY", "latestEndTime": {"year": 2026, "month": 10, "day": 21}}]}})
        if path.endswith("crashRateMetricSet:query"):
            return httpx2.Response(200, json={"rows": [{"startTime": {"year": 2026, "month": 10, "day": 20},
                                                        "metrics": [{"metric": "userPerceivedCrashRate",
                                                                     "decimalValue": {"value": "0.02"}}]}]})
        if path.endswith("anrRateMetricSet:query"):
            return httpx2.Response(200, json={"rows": []})
        if path == "/storage/v1/b/pubsite_prod_rev_123/o" and request.method == "GET" and "alt" not in str(request.url):
            prefix = parse_qs(urlsplit(str(request.url)).query)["prefix"][0]
            return httpx2.Response(200, json={"items": [{"name": n} for n in self.play_files if n.startswith(prefix)]})
        name = unquote(path).removeprefix("/storage/v1/b/pubsite_prod_rev_123/o/")
        if name in self.play_files:
            return httpx2.Response(200, content=self.play_files[name].encode())
        return httpx2.Response(404, json={"error": {"message": f"yok: {path}"}})


@pytest.fixture
def fake(svc: Services) -> FakeStores:
    f = FakeStores()
    svc.appstore.accounts.transport = httpx2.MockTransport(f.handler)
    return f


def _ios_account(svc: Services, vendor: str | None = "85012345") -> dict[str, Any]:
    pem, _ = _ec_pem()
    return svc.appstore.accounts.add_ios(label="Apple", issuer_id=ISSUER, key_id="ABCDEFGHIJ", private_key=pem,
                                         vendor_number=vendor)


def _android_account(svc: Services) -> dict[str, Any]:
    pem, _ = _rsa_pem()
    sa = json.dumps({"type": "service_account", "client_email": "pcc@proje.iam.gserviceaccount.com",
                     "private_key": pem, "project_id": "proje", "token_uri": "https://oauth2.googleapis.com/token"})
    return svc.appstore.accounts.add_android(label="Google", service_account_json=sa, bucket="gs://pubsite_prod_rev_123")


# --- hesaplar ------------------------------------------------------------------------------------------------
def test_hesap_gizli_degeri_dondurmez(svc: Services, fake: FakeStores) -> None:
    acc = _ios_account(svc)
    blob = json.dumps(svc.appstore.accounts.list())
    assert "PRIVATE KEY" not in blob and "credential_label" not in blob
    assert acc["meta"]["key_id"] == "ABCDEFGHIJ"
    assert svc.appstore.accounts.test(acc["id"]) == {"ok": True, "error": None, "app_count": 1}


def test_hatali_girisler_turkce_reddedilir(svc: Services) -> None:
    pem, _ = _ec_pem()
    with pytest.raises(AccountError, match="Issuer ID"):
        svc.appstore.accounts.add_ios(label="", issuer_id="x", key_id="ABCDEFGHIJ", private_key=pem, vendor_number=None)
    rsa_pem, _ = _rsa_pem()
    with pytest.raises(AccountError, match="App Store Connect anahtarı değil"):
        svc.appstore.accounts.add_ios(label="", issuer_id=ISSUER, key_id="ABCDEFGHIJ", private_key=rsa_pem,
                                      vendor_number=None)
    bad = json.dumps({"type": "service_account", "client_email": "a@b", "private_key": rsa_pem,
                      "token_uri": "https://kotu.example/token"})
    with pytest.raises(AccountError, match="token_uri"):
        svc.appstore.accounts.add_android(label="", service_account_json=bad, bucket=None)


def test_hesap_silinince_uygulama_ve_veri_kalir(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _ios_account(svc)
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(listing["id"], sections=("reviews",))
    svc.appstore.accounts.remove(acc["id"])
    row = svc.db.one("SELECT account_id FROM app_store_listings WHERE id=?", (listing["id"],))
    assert row["account_id"] is None
    assert svc.db.scalar("SELECT count(*) FROM app_store_reviews WHERE listing_id=?", (listing["id"],)) == 1


# --- iOS eşitleme ----------------------------------------------------------------------------------------------
def test_ios_durum_gecmisi_ve_ret_bildirimi(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _ios_account(svc)
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(listing["id"], sections=("status",))
    # İlk eşitlemede geçmişin tamamı bildirim üretmez.
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='appstore.status'") == 0
    d = svc.appstore.views.detail(listing["id"])
    assert d["remote_id"] == "111"
    assert d["status"]["version"] == "2.0" and d["status"]["tone"] == "wait"

    fake.ios_version_state = "IN_REVIEW"
    svc.appstore.sync.sync_listing(listing["id"], sections=("status",))
    fake.ios_version_state = "REJECTED"
    svc.appstore.sync.sync_listing(listing["id"], sections=("status",))
    notes = svc.db.query("SELECT title_tr, severity FROM notifications WHERE kind='appstore.status' ORDER BY id")
    assert [n["severity"] for n in notes] == ["info", "error"]
    assert "Reddedildi" in notes[-1]["title_tr"]
    alert = svc.db.one("SELECT * FROM site_alerts WHERE kind='appstore_rejected' AND resolved_at IS NULL")
    assert alert is not None
    d = svc.appstore.views.detail(listing["id"])
    states = [e["to_state"] for e in d["events"] if e["kind"] == "version" and e["version"] == "2.0"]
    assert states == ["REJECTED", "IN_REVIEW", "WAITING_FOR_REVIEW"]

    fake.ios_version_state = "READY_FOR_SALE"
    svc.appstore.sync.sync_listing(listing["id"], sections=("status",))
    assert svc.db.one("SELECT * FROM site_alerts WHERE kind='appstore_rejected' AND resolved_at IS NULL") is None


def test_ios_yorumlar_birikir_ve_dusuk_puan_uyarir(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _ios_account(svc)
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(listing["id"], sections=("reviews",))
    fake.ios_reviews = [fake._ios_review("r2", 1, "Açılmıyor"), *fake.ios_reviews]
    svc.appstore.sync.sync_listing(listing["id"], sections=("reviews",))
    out = svc.appstore.views.reviews(listing["id"])
    assert out["total"] == 2 and out["by_rating"]["1"] == 1
    note = svc.db.one("SELECT severity, body_tr FROM notifications WHERE kind='appstore.review'")
    assert note["severity"] == "warning" and note["body_tr"] == "Başlık"
    assert svc.appstore.views.reviews(listing["id"], q="açılm")["total"] == 1


def test_ios_satis_raporu_olculmeyen_gun_sifir_sayilmaz(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _ios_account(svc)
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.umre", account_id=acc["id"])
    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    two = (datetime.now(UTC).date() - timedelta(days=2)).isoformat()
    three = (datetime.now(UTC).date() - timedelta(days=3)).isoformat()
    fake.sales_days = {two: "12"}
    fake.no_sales = {three}
    res = svc.appstore.sync.sync_listing(listing["id"], sections=("installs",))
    assert res["sections"]["installs"]["written"] == 6
    m = svc.appstore.views.metrics(listing["id"], days=7)
    idx = m["dates"].index(two)
    assert m["series"]["installs"][idx] == 12.0
    assert m["series"]["installs"][m["dates"].index(yesterday)] is None  # rapor henüz yok → ölçülmedi
    assert m["series"]["installs"][m["dates"].index(three)] == 0.0  # Apple "satış yok" dedi → gerçek sıfır
    summary = svc.appstore.views.list_apps()[0]
    assert summary["installs_7d"] == {"total": 12.0, "days_measured": 2}


def test_ios_ilk_eslemede_eski_gunler_bir_kez_doldurulur(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _ios_account(svc)
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.umre", account_id=acc["id"])
    assert svc.appstore.views.list_apps()[0]["installs_total"] is None  # ölçülmedi, 0 değil
    today = datetime.now(UTC).date()
    two, old = ((today - timedelta(days=d)).isoformat() for d in (2, 200))
    fake.sales_days = {two: "12", old: "30"}
    fake.old_day_status = 400  # Apple çok eski günü reddederse bölüm hataya düşmez
    svc.appstore.sync.sync_listing(listing["id"], sections=("installs",))
    app = svc.appstore.views.list_apps()[0]
    assert app["installs_total"] == {"total": 42.0, "days_measured": 2, "since": old}
    assert app["installs_7d"] == {"total": 12.0, "days_measured": 1}
    assert app["sync"]["failing"] == []
    # ikinci eşitleme yalnız son 30 günün eksiklerini sorar
    fake.calls.clear()
    svc.appstore.sync.sync_listing(listing["id"], sections=("installs",))
    assert sum(path == "/v1/salesReports" for _, path in fake.calls) == 29


def test_genel_bakis_yalniz_gorulebilen_projeyi_gosterir(svc: Services, fake: FakeStores,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    mine, other = (svc.projects.create({"name": n})["id"] for n in ("Umre", "Kurye"))
    acc = _ios_account(svc)
    hidden = svc.appstore.add(other, "ios", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(hidden["id"], sections=("status", "reviews"))
    full = svc.appstore.views.overview()
    assert full["events"] and full["reviews"] and "ios" in full["installs"]
    monkeypatch.setattr("pcc.appstore.views.visible_projects", lambda _db: frozenset({mine}))
    out = svc.appstore.views.overview()
    assert (out["installs"], out["events"], out["reviews"]) == ({}, [], [])


def test_ios_vendor_yoksa_bolum_atlanir(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _ios_account(svc, vendor=None)
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.umre", account_id=acc["id"])
    res = svc.appstore.sync.sync_listing(listing["id"], sections=("installs", "analytics"))
    assert "Vendor Number" in res["sections"]["installs"]["skipped"]
    d = svc.appstore.views.detail(listing["id"])
    assert d["analytics_not_started"] is True
    assert d["installs_7d"] is None  # ölçülmedi, 0 değil


# --- Android eşitleme ------------------------------------------------------------------------------------------
def test_android_parcalar_edit_acilir_okunur_silinir(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _android_account(svc)
    listing = svc.appstore.add(p["id"], "android", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(listing["id"], sections=("status",))
    methods = [m for m, path in fake.calls if "/edits" in path]
    assert methods == ["POST", "GET", "DELETE"]
    d = svc.appstore.views.detail(listing["id"])
    assert d["status"]["track"] == "production" and d["status"]["state_tr"] == "Kademeli yayında"
    assert d["status"]["user_fraction"] == 0.2
    assert d["status"]["version"] == "1.2.0"  # tarih yok: en yüksek sürüm kodu gösterilir, eski 1.1.0 değil
    fake.play_status = "halted"
    svc.appstore.sync.sync_listing(listing["id"], sections=("status",))
    assert svc.db.one("SELECT * FROM site_alerts WHERE kind='appstore_rejected' AND resolved_at IS NULL")


def test_android_yorum_7_gun_disina_cikinca_silinmez(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _android_account(svc)
    listing = svc.appstore.add(p["id"], "android", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(listing["id"], sections=("reviews",))
    fake.play_reviews = [fake._play_review("p2", 2, "Yavaş")]
    svc.appstore.sync.sync_listing(listing["id"], sections=("reviews",))
    assert svc.appstore.views.reviews(listing["id"])["total"] == 2


def test_android_ilk_eslemede_butun_aylar_okunur(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _android_account(svc)
    listing = svc.appstore.add(p["id"], "android", "com.ornek.umre", account_id=acc["id"])
    today = datetime.now(UTC).date()
    old_name = "stats/installs/installs_com.ornek.umre_202501_overview.csv"
    new_name = f"stats/installs/installs_com.ornek.umre_{today:%Y%m}_overview.csv"
    fake.play_files = {old_name: "Date,Daily User Installs\n2025-01-05,40\n",
                       new_name: f"Date,Daily User Installs\n{today.isoformat()},2\n"}
    svc.appstore.sync.sync_listing(listing["id"], sections=("installs",))
    app = svc.appstore.views.list_apps()[0]
    assert app["installs_total"] == {"total": 42.0, "days_measured": 2, "since": "2025-01-05"}
    fake.calls.clear()
    svc.appstore.sync.sync_listing(listing["id"], sections=("installs",))
    assert not any("202501" in path for _, path in fake.calls)  # eski aylar yeniden indirilmez


def test_android_kararlilik_esigi_alarm_acar(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _android_account(svc)
    listing = svc.appstore.add(p["id"], "android", "com.ornek.umre", account_id=acc["id"])
    res = svc.appstore.sync.sync_listing(listing["id"], sections=("vitals", "installs"))
    assert res["sections"]["vitals"]["latest_day"] == "2026-10-20"
    assert svc.db.one("SELECT * FROM site_alerts WHERE kind='appstore_vitals' AND resolved_at IS NULL")
    assert res["sections"]["installs"] == {"written": 0}


def test_hesapsiz_uygulama_atlanir(svc: Services) -> None:
    p = svc.projects.create({"name": "Umre"})
    listing = svc.appstore.add(p["id"], "android", "com.ornek.umre")
    assert svc.appstore.sync.sync_listing(listing["id"])["skipped"] == "Hesap bağlı değil"
    assert svc.appstore.views.list_apps()[0]["sync"] is None


def test_kaldirma_arsivler_veri_korunur(svc: Services, fake: FakeStores) -> None:
    p = svc.projects.create({"name": "Umre"})
    acc = _android_account(svc)
    listing = svc.appstore.add(p["id"], "android", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(listing["id"], sections=("reviews",))
    svc.appstore.remove(listing["id"])
    assert svc.appstore.views.list_apps() == []
    assert svc.db.scalar("SELECT count(*) FROM app_store_reviews") == 1
    again = svc.appstore.add(p["id"], "android", "com.ornek.umre")
    assert again["id"] == listing["id"]


# --- pano özeti -----------------------------------------------------------------------------------------------
def _installs(svc: Services, listing_id: int, values: dict[int, float]) -> None:
    today = datetime.now(UTC).date()
    svc.appstore.sync._write_metrics(
        listing_id, {((today - timedelta(days=n)).isoformat(), "installs"): v for n, v in values.items()}, "play_stats")


def test_haftalik_degisim_yalniz_iki_tam_haftada(svc: Services) -> None:
    p = svc.projects.create({"name": "Umre"})
    a = svc.appstore.add(p["id"], "android", "com.ornek.umre")["id"]
    app = svc.appstore.views.list_apps()[0]
    assert app["installs_change"] is None and app["installs_trend"] is None  # ölçülmedi, 0 değil
    assert app["active_devices"] is None and app["vitals"] is None
    # rapor 3 gün geriden geliyor: pencere bugüne değil son ölçülen güne bağlı
    _installs(svc, a, {n: 1.0 for n in range(10, 16)})
    _installs(svc, a, {n: 2.0 for n in range(3, 10)})
    assert svc.appstore.views.list_apps()[0]["installs_change"] is None  # önceki haftanın bir günü eksik
    _installs(svc, a, {16: 1.0})
    app = svc.appstore.views.list_apps()[0]
    until = (datetime.now(UTC).date() - timedelta(days=3)).isoformat()
    assert app["installs_change"] == {"current": 14.0, "previous": 7.0, "until": until}
    assert len(app["installs_trend"]) == 30
    assert app["installs_trend"][-3:] == [2.0, None, None]


def test_pano_ozeti_gec_gelen_raporu_dusus_gostermez(svc: Services, client: Any) -> None:
    p = svc.projects.create({"name": "Umre"})
    a = svc.appstore.add(p["id"], "android", "com.ornek.bir")["id"]
    b = svc.appstore.add(p["id"], "android", "com.ornek.iki")["id"]
    svc.appstore.add(p["id"], "ios", "123456789")
    _installs(svc, a, {1: 5.0, 2: 5.0, 3: 5.0})
    _installs(svc, b, {3: 7.0, 4: 7.0})
    r = client.get("/api/apps/overview?days=7")
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["dates"]) == 7
    assert d["installs"]["android"]["values"] == [None, None, None, 7.0, 12.0, None, None]
    assert d["installs"]["android"]["total"] == 19.0
    assert d["installs"]["ios"] == {"values": [None] * 7, "total": None, "until": None, "apps_measured": 0, "apps": 1}
    assert d["events"] == [] and d["reviews"] == []


def test_pano_ozeti_olay_yorum_ve_yanitsiz_dusuk_puan(svc: Services, fake: FakeStores) -> None:
    assert svc.appstore.views.overview()["installs"] == {}
    p = svc.projects.create({"name": "Umre"})
    acc = _ios_account(svc)
    listing = svc.appstore.add(p["id"], "ios", "com.ornek.umre", account_id=acc["id"])
    svc.appstore.sync.sync_listing(listing["id"], sections=("status", "reviews"))
    now = datetime.now(UTC).isoformat()
    with svc.db.tx() as c:
        c.execute("UPDATE app_store_reviews SET rating=1, reply_body=NULL, created_at=?, body=?", (now, "k" * 400))
    out = svc.appstore.views.overview()
    assert out["events"] and out["events"][0]["listing_id"] == listing["id"]
    assert out["events"][0]["to_tr"]["state_tr"]
    review = out["reviews"][0]
    assert review["answered"] is False and review["rating"] == 1 and len(review["body"]) == 281
    assert svc.appstore.views.list_apps()[0]["reviews"]["low_unanswered"] == 1
    with svc.db.tx() as c:
        c.execute("UPDATE app_store_reviews SET reply_body='Teşekkürler'")
    assert svc.appstore.views.list_apps()[0]["reviews"]["low_unanswered"] == 0
    assert svc.appstore.views.overview()["reviews"][0]["answered"] is True


# --- API ve sunucu rolleri -------------------------------------------------------------------------------------
def test_api_hesap_ve_uygulama(svc: Services, fake: FakeStores, client: Any) -> None:
    pem, _ = _ec_pem()
    r = client.post("/api/appstore/accounts/ios", json={"label": "Apple", "issuer_id": ISSUER, "key_id": "ABCDEFGHIJ",
                                                        "private_key": pem, "vendor_number": "85012345"})
    assert r.status_code == 201, r.text
    assert "PRIVATE" not in r.text
    acc_id = r.json()["id"]
    r = client.get(f"/api/appstore/accounts/{acc_id}/remote-apps")
    assert r.json()[0]["store_id"] == "com.ornek.umre"
    p = svc.projects.create({"name": "Umre"})
    r = client.post("/api/apps", json={"project_id": p["id"], "platform": "ios", "store_id": "com.ornek.umre",
                                       "account_id": acc_id})
    assert r.status_code == 201, r.text
    lid = r.json()["id"]
    assert client.get(f"/api/apps/{lid}").status_code == 200
    assert client.get(f"/api/apps/{lid}/metrics?days=30").json()["dates"]
    assert client.get(f"/api/apps/{lid}/reviews").json()["total"] == 0
    assert client.post(f"/api/apps/{lid}/sync", json={}).status_code == 202
    bad = client.post("/api/appstore/accounts/ios", json={"issuer_id": "x", "key_id": "y", "private_key": "z"})
    assert bad.status_code == 400


def test_sunucu_rol_tablosu() -> None:
    assert not _allowed("editor", "POST", "/api/appstore/accounts/ios")
    assert not _allowed("editor", "GET", "/api/appstore/accounts")
    assert _allowed("editor", "POST", "/api/apps/5/sync")
    assert _allowed("editor", "POST", "/api/apps")
    assert not _allowed("editor", "PATCH", "/api/apps/5")
    assert not _allowed("editor", "POST", "/api/apps/5/analytics/start")
    assert not _allowed("viewer", "POST", "/api/apps/5/sync")
    assert _allowed("viewer", "GET", "/api/apps/5")
    assert _allowed("viewer", "GET", "/api/apps/overview")


def test_play_403_turkish_only() -> None:
    body = {"error": {"message": "x@y.iam.gserviceaccount.com does not have storage.objects.list access"}}
    bucket = play_error_tr(403, body, storage=True)
    assert "Rapor kovas" in bucket and "24 saat" in bucket and "does not" not in bucket
    other = play_error_tr(403, body)
    assert "Play Console" in other and "does not" not in other
