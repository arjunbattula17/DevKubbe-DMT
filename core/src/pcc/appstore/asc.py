# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""App Store Connect API istemcisi (Faz 48) — yalnız okuma.

Kimlik: ekip API anahtarı (Issuer ID + Key ID + `.p8`). Belirteç 20 dakikadan kısa ömürlü ES256 JWT'dir; her
istemci örneği kendi belirtecini üretir, hiçbir yere yazılmaz. Okunanlar: uygulamalar, App Store sürümleri ve
durumları, inceleme gönderimleri, derlemeler, müşteri yorumları (yanıtlarıyla), günlük satış özeti (indirme/
güncelleme/yeniden indirme), Analytics Reports (görüntülenme, sayfa ziyareti).

Tek yazma benzeri çağrı `create_analytics_request`'tir: Apple'dan raporu üretmeye başlamasını ister; uygulamada ya
da mağazada hiçbir şeyi değiştirmez ve yalnız kullanıcı arayüzde açıkça başlattığında çağrılır.
"""

from __future__ import annotations

import csv
import gzip
import io
import time
from typing import Any
from urllib.parse import urlsplit

from pcc.appstore.jwt import sign_es256
from pcc.logsetup import register_secret

API = "https://api.appstoreconnect.apple.com"
_UA = "PCC/1.0 (App Store Connect okuma)"

# Satış raporu "Product Type Identifier" → metrik (yalnız uygulamanın kendisi; uygulama içi satın alma sayılmaz).
SALES_TYPES = {
    "installs": {"1", "1F", "1T", "1E", "1EP", "1EU", "F1"},
    "updates": {"7", "7F", "7T", "F7"},
    "redownloads": {"3", "3F", "3T", "F3"},
}

# Analytics "App Store Discovery and Engagement" olayları → metrik adı. Diğer olaylar `asc_event.<ad>` olarak durur.
ANALYTICS_EVENTS = {"impression": "impressions", "page view": "page_views", "tap": "taps"}
ENGAGEMENT_REPORT = "App Store Discovery and Engagement Standard"


class AscError(RuntimeError):
    def __init__(self, message_tr: str, status: int | None = None) -> None:
        super().__init__(message_tr)
        self.status = status


def _error_tr(status: int, body: Any) -> str:
    detail = ""
    if isinstance(body, dict):
        errs = body.get("errors") or []
        if errs and isinstance(errs[0], dict):
            detail = str(errs[0].get("detail") or errs[0].get("title") or "")[:200]
    if status == 401:
        return ("Apple anahtarı reddetti: Issuer ID, Key ID ve .p8 dosyası birbiriyle eşleşmiyor ya da anahtar "
                "iptal edilmiş")
    if status == 403:
        return f"Anahtarın bu veriye yetkisi yok (App Store Connect'te anahtarın rolünü kontrol edin) {detail}".strip()
    if status == 429:
        return "Apple istek sınırına ulaşıldı; bir sonraki eşitlemede yeniden denenecek"
    if status == 404:
        return f"Apple'da bulunamadı {detail}".strip()
    return f"App Store Connect hatası (HTTP {status}) {detail}".strip()


def _app(app_id: str) -> str:
    if not str(app_id).isdigit():
        raise AscError("App Store Connect uygulama kimliği sayısal olmalı")
    return str(app_id)


class AscClient:
    def __init__(self, *, issuer_id: str, key_id: str, private_key: str, transport: Any = None) -> None:
        self.issuer_id = issuer_id
        self.key_id = key_id
        self._pem = private_key
        self._token: str | None = None
        self._token_exp = 0.0
        import httpx2

        self._http = httpx2.Client(transport=transport, timeout=httpx2.Timeout(60.0, connect=15.0),
                                   headers={"User-Agent": _UA}, follow_redirects=False)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> AscClient:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def token(self) -> str:
        now = time.time()
        if self._token is None or now > self._token_exp - 60:
            exp = int(now) + 15 * 60
            self._token = sign_es256(self._pem, {"kid": self.key_id},
                                     {"iss": self.issuer_id, "iat": int(now), "exp": exp,
                                      "aud": "appstoreconnect-v1"})
            register_secret(self._token)
            self._token_exp = exp
        return self._token

    # --- temel istek ------------------------------------------------------------------------------
    def _request(self, method: str, url: str, *, params: dict[str, Any] | None = None,
                 json_body: Any = None) -> Any:
        if not url.startswith(API + "/"):
            raise AscError("Beklenmeyen App Store Connect adresi")
        try:
            r = self._http.request(method, url, params=params, json=json_body,
                                   headers={"Authorization": f"Bearer {self.token()}"})
        except Exception as exc:
            raise AscError(f"App Store Connect'e ulaşılamadı ({type(exc).__name__})") from exc
        return r

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        r = self._request("GET", path if path.startswith("http") else API + path, params=params)
        body = _json(r)
        if r.status_code >= 400:
            raise AscError(_error_tr(r.status_code, body), r.status_code)
        return body if isinstance(body, dict) else {}

    def get_all(self, path: str, params: dict[str, Any] | None = None, *, max_pages: int = 10,
                stop: Any = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """JSON:API sayfalaması (`links.next`). Dönüş: (data, included). `stop(page_data)` True dönerse durur."""
        data: list[dict[str, Any]] = []
        included: list[dict[str, Any]] = []
        body = self.get_json(path, params)
        for _ in range(max_pages):
            page = body.get("data") or []
            data.extend(page)
            included.extend(body.get("included") or [])
            nxt = (body.get("links") or {}).get("next")
            if not nxt or (stop is not None and stop(page)):
                break
            parts = urlsplit(nxt)
            if f"{parts.scheme}://{parts.netloc}" != API:
                break
            body = self.get_json(nxt)
        return data, included

    # --- uygulamalar / durum ------------------------------------------------------------------------
    def apps(self) -> list[dict[str, Any]]:
        data, _ = self.get_all("/v1/apps", {"limit": 200, "fields[apps]": "name,bundleId,sku,primaryLocale"})
        return [{"remote_id": d["id"], "name": d["attributes"].get("name"),
                 "store_id": d["attributes"].get("bundleId"), "sku": d["attributes"].get("sku")} for d in data]

    def find_app(self, bundle_id: str) -> dict[str, Any] | None:
        data, _ = self.get_all("/v1/apps", {"filter[bundleId]": bundle_id, "fields[apps]": "name,bundleId,sku"},
                               max_pages=1)
        for d in data:
            if d["attributes"].get("bundleId") == bundle_id:
                return {"remote_id": d["id"], "name": d["attributes"].get("name"), "store_id": bundle_id}
        return None

    def versions(self, app_id: str) -> list[dict[str, Any]]:
        data, _ = self.get_all(f"/v1/apps/{_app(app_id)}/appStoreVersions", {
            "limit": 20, "fields[appStoreVersions]":
                "platform,versionString,appStoreState,appVersionState,createdDate,releaseType,earliestReleaseDate",
        }, max_pages=1)
        out = []
        for d in data:
            a = d.get("attributes") or {}
            out.append({"external_key": d["id"], "version": a.get("versionString"), "track": a.get("platform"),
                        "state": a.get("appStoreState") or a.get("appVersionState"),
                        "state_at": a.get("createdDate"), "raw": a})
        return out

    def submissions(self, app_id: str) -> list[dict[str, Any]]:
        data, _ = self.get_all("/v1/reviewSubmissions", {
            "filter[app]": _app(app_id), "limit": 20, "fields[reviewSubmissions]": "platform,submittedDate,state",
        }, max_pages=1)
        return [{"external_key": d["id"], "version": None, "track": (d.get("attributes") or {}).get("platform"),
                 "state": (d.get("attributes") or {}).get("state"),
                 "state_at": (d.get("attributes") or {}).get("submittedDate"), "raw": d.get("attributes") or {}}
                for d in data]

    def builds(self, app_id: str) -> list[dict[str, Any]]:
        data, _ = self.get_all("/v1/builds", {
            "filter[app]": _app(app_id), "sort": "-uploadedDate", "limit": 10,
            "fields[builds]": "version,uploadedDate,processingState,expired",
        }, max_pages=1)
        return [{"external_key": d["id"], "version": (d.get("attributes") or {}).get("version"), "track": None,
                 "state": (d.get("attributes") or {}).get("processingState"),
                 "state_at": (d.get("attributes") or {}).get("uploadedDate"), "raw": d.get("attributes") or {}}
                for d in data]

    # --- yorumlar -------------------------------------------------------------------------------------
    def reviews(self, app_id: str, *, known: set[str] | None = None, max_pages: int = 10) -> list[dict[str, Any]]:
        """En yeniden eskiye. `known` verilirse tamamı bilinen bir sayfada durur (artımlı eşitleme)."""
        known = known or set()

        def stop(page: list[dict[str, Any]]) -> bool:
            return bool(page) and all(d["id"] in known for d in page)

        data, included = self.get_all(f"/v1/apps/{_app(app_id)}/customerReviews", {
            "sort": "-createdDate", "limit": 200, "include": "response",
            "fields[customerReviewResponses]": "responseBody,lastModifiedDate,state",
        }, max_pages=max_pages, stop=stop)
        responses = {i["id"]: i.get("attributes") or {} for i in included if i.get("type") == "customerReviewResponses"}
        out = []
        for d in data:
            a = d.get("attributes") or {}
            rel = (((d.get("relationships") or {}).get("response") or {}).get("data") or {})
            resp = responses.get(rel.get("id")) if rel else None
            out.append({"review_id": d["id"], "rating": a.get("rating"), "title": a.get("title"), "body": a.get("body"),
                        "author": a.get("reviewerNickname"), "territory": a.get("territory"), "language": None,
                        "app_version": None, "device": None, "created_at": a.get("createdDate"),
                        "reply_body": (resp or {}).get("responseBody"),
                        "reply_at": (resp or {}).get("lastModifiedDate")})
        return out

    # --- satış raporu (indirme) ------------------------------------------------------------------------
    def sales_day(self, vendor_number: str, day: str) -> dict[str, dict[str, float]] | None:
        """Günlük SUMMARY satış raporu → {apple_id: {installs, updates, redownloads}}.
        Apple "o gün satış yok" derse {} (ölçüldü, sıfır); rapor henüz yoksa None (ölçülmedi)."""
        r = self._request("GET", API + "/v1/salesReports", params={
            "filter[frequency]": "DAILY", "filter[reportType]": "SALES", "filter[reportSubType]": "SUMMARY",
            "filter[vendorNumber]": vendor_number, "filter[reportDate]": day, "filter[version]": "1_1",
        })
        if r.status_code == 404:
            detail = _error_tr(404, _json(r)).lower()
            if "no sales" in detail:
                return {}
            return None
        if r.status_code >= 400:
            raise AscError(_error_tr(r.status_code, _json(r)), r.status_code)
        return parse_sales_tsv(_gunzip(r.content))

    # --- Analytics Reports -----------------------------------------------------------------------------
    def analytics_requests(self, app_id: str) -> list[dict[str, Any]]:
        data, _ = self.get_all(f"/v1/apps/{_app(app_id)}/analyticsReportRequests", {"limit": 50}, max_pages=1)
        return [{"id": d["id"], **(d.get("attributes") or {})} for d in data]

    def create_analytics_request(self, app_id: str) -> str:
        body = {"data": {"type": "analyticsReportRequests", "attributes": {"accessType": "ONGOING"},
                         "relationships": {"app": {"data": {"type": "apps", "id": _app(app_id)}}}}}
        r = self._request("POST", API + "/v1/analyticsReportRequests", json_body=body)
        data = _json(r)
        if r.status_code >= 400:
            raise AscError(_error_tr(r.status_code, data), r.status_code)
        return str(data["data"]["id"])

    def analytics_daily(self, request_id: str, remote_id: str, *, done: set[str],
                        max_instances: int = 30) -> tuple[dict[tuple[str, str], float], list[str]]:
        """Henüz işlenmemiş (done dışında) günlük rapor parçalarını indirip (gün, metrik) → toplam döndürür.
        İkinci değer: bu çağrıda işlenen parça kimlikleri."""
        reports, _ = self.get_all(f"/v1/analyticsReportRequests/{request_id}/reports",
                                  {"filter[category]": "APP_STORE_ENGAGEMENT", "limit": 50}, max_pages=2)
        report = next((r for r in reports if (r.get("attributes") or {}).get("name") == ENGAGEMENT_REPORT), None)
        if report is None:
            return {}, []
        instances, _ = self.get_all(f"/v1/analyticsReports/{report['id']}/instances",
                                    {"filter[granularity]": "DAILY", "limit": 200}, max_pages=2)
        todo = [i for i in instances if i["id"] not in done][:max_instances]
        totals: dict[tuple[str, str], float] = {}
        processed: list[str] = []
        for inst in todo:
            segments, _ = self.get_all(f"/v1/analyticsReportInstances/{inst['id']}/segments", {"limit": 50},
                                       max_pages=2)
            for seg in segments:
                url = (seg.get("attributes") or {}).get("url")
                if not url or not str(url).startswith("https://"):
                    continue
                # İmzalı indirme adresi: Apple belirteci GÖNDERİLMEZ (başka sunucu).
                try:
                    r = self._http.get(url)
                except Exception as exc:
                    raise AscError(f"Analitik rapor parçası indirilemedi ({type(exc).__name__})") from exc
                if r.status_code >= 400:
                    raise AscError(f"Analitik rapor parçası indirilemedi (HTTP {r.status_code})", r.status_code)
                for key, value in parse_engagement_csv(_gunzip(r.content), remote_id).items():
                    totals[key] = totals.get(key, 0.0) + value
            processed.append(inst["id"])
        return totals, processed


def _json(r: Any) -> Any:
    try:
        return r.json()
    except ValueError:
        return {}


def _gunzip(content: bytes) -> str:
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    return content.decode("utf-8-sig", errors="replace")


def parse_sales_tsv(text: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    for row in reader:
        apple_id = (row.get("Apple Identifier") or "").strip()
        ptype = (row.get("Product Type Identifier") or "").strip()
        try:
            units = float(row.get("Units") or 0)
        except ValueError:
            continue
        for metric, types in SALES_TYPES.items():
            if ptype in types:
                bucket = out.setdefault(apple_id, {"installs": 0.0, "updates": 0.0, "redownloads": 0.0})
                bucket[metric] += units
    return out


def parse_engagement_csv(text: str, remote_id: str) -> dict[tuple[str, str], float]:
    first = text.split("\n", 1)[0]
    reader = csv.DictReader(io.StringIO(text), delimiter="\t" if "\t" in first else ",")
    out: dict[tuple[str, str], float] = {}
    for row in reader:
        app = (row.get("App Apple Identifier") or "").strip()
        if app and app != remote_id:
            continue
        day = (row.get("Date") or "").strip()[:10]
        event = (row.get("Event") or "").strip().lower()
        try:
            count = float(row.get("Counts") or 0)
        except ValueError:
            continue
        if not day or not event:
            continue
        metric = ANALYTICS_EVENTS.get(event, "asc_event." + "_".join(event.split()))
        out[(day, metric)] = out.get((day, metric), 0.0) + count
    return out
