# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console API istemcileri.

Faz 19'dan itibaren gerçek bağlantı var: Google hesabı bağlıysa (bkz. `pcc.indexing.google_auth`)
`RealGscClient` kullanılır, değilse `DisabledGscClient` her çağrıda açık bir hata verir (sahte veri üretmez).
Gerçek istemci googleapiclient yerine doğrudan REST çağırır (paket boyutu, keşif belgesi indirmesi yok):
- searchAnalytics.query  POST /webmasters/v3/sites/{site}/searchAnalytics/query (sayfalı)
- urlInspection          POST /v1/urlInspection/index:inspect (languageCode tr-TR)
- sitemaps.list / submit GET / PUT /webmasters/v3/sites/{site}/sitemaps[/{feedpath}]
- sites.list             GET /webmasters/v3/sites

Google `searchAppearance` boyutunu başka hiçbir boyutla (tarih dahil) birlikte gruplamaz (HTTP 400). Günlük
kırılım için önce tek başına gruplanıp türler alınır, sonra her tür `filters` ile süzülüp tarihe göre istenir.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import quote

MAX_ROWS_PER_PAGE = 25000
MAX_ROWS_TOTAL = 200_000
API_ROOT = "https://searchconsole.googleapis.com"


class GscError(RuntimeError):
    pass


class GscQuotaError(GscError):
    """Google kota/hız sınırı (HTTP 429 ya da 403 rateLimitExceeded/quotaExceeded)."""


class GscAuthError(GscError):
    """Yetki sorunu: oturum geçersiz ya da bu mülke erişim yok."""


class GscClient(Protocol):
    """gsc-panel/gsc.py'deki analitik/kirilim/url_denetle/sitemap_listesi ile aynı şekil.

    `filters`: {"dimension", "operator", "expression"} sözlükleri (hepsi birlikte, VE ile uygulanır)."""

    def analytics(self, property_: str, start: str, end: str, dimensions: list[str], *,
                  row_limit: int = MAX_ROWS_PER_PAGE,
                  filters: list[dict[str, str]] | None = None) -> list[dict[str, Any]]: ...

    def inspect_url(self, property_: str, url: str) -> dict[str, Any]: ...

    def list_sitemaps(self, property_: str) -> list[dict[str, Any]]: ...

    def submit_sitemap(self, property_: str, sitemap_url: str) -> None: ...

    def list_sites(self) -> list[dict[str, Any]]: ...


class DisabledGscClient:
    """Google hesabı bağlı değilken varsayılan istemci: her çağrı açık bir hata verir (sahte veri üretmez)."""

    def _refuse(self) -> None:
        raise GscError("Google hesabı bağlı değil (İndeksleme → Bağlantılar → Google'a giriş yapın)")

    def analytics(self, property_: str, start: str, end: str, dimensions: list[str], *,
                  row_limit: int = MAX_ROWS_PER_PAGE,
                  filters: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
        self._refuse()
        return []

    def inspect_url(self, property_: str, url: str) -> dict[str, Any]:
        self._refuse()
        return {}

    def list_sitemaps(self, property_: str) -> list[dict[str, Any]]:
        self._refuse()
        return []

    def submit_sitemap(self, property_: str, sitemap_url: str) -> None:
        self._refuse()

    def list_sites(self) -> list[dict[str, Any]]:
        self._refuse()
        return []


class FakeGscClient:
    """Test ve arayüz geliştirmesi için deterministik sahte veri; gerçek ağ çağrısı yapmaz.

    `rows` anahtarı dimension listesinin "," ile birleşimidir (ör. "date,page", "date,query"); süzgeçli istekte
    "|boyut=değer" eklenir (ör. "date|searchAppearance=PRODUCT_SNIPPETS").
    `inspections`: url → indexStatusResult (yoksa PASS döner).
    Google'ın kuralı burada da uygulanır: searchAppearance başka bir boyutla gruplanırsa hata verir."""

    def __init__(self, rows: dict[str, list[dict[str, Any]]] | None = None,
                 sitemaps: list[dict[str, Any]] | None = None,
                 inspections: dict[str, dict[str, Any]] | None = None,
                 sites: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or {}
        self.sitemaps = sitemaps or []
        self.inspections = inspections or {}
        self.sites = sites or []
        self.submitted: list[str] = []
        self.inspected: list[str] = []

    def analytics(self, property_: str, start: str, end: str, dimensions: list[str], *,
                  row_limit: int = MAX_ROWS_PER_PAGE,
                  filters: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
        if "searchAppearance" in dimensions and len(dimensions) > 1:
            raise GscError("Search Console hata döndürdü (HTTP 400): Cannot group by search appearance dimension "
                           "together with another dimension.")
        key = ",".join(dimensions)
        if filters:
            key += "|" + ";".join(f"{f['dimension']}={f['expression']}" for f in filters)
        return list(self.rows.get(key, []))[:row_limit]

    def inspect_url(self, property_: str, url: str) -> dict[str, Any]:
        self.inspected.append(url)
        if url in self.inspections:
            return {"inspectionResult": {"indexStatusResult": dict(self.inspections[url])}}
        digest = hashlib.sha256(f"{property_}|{url}".encode()).hexdigest()
        return {"inspectionResult": {"indexStatusResult": {"verdict": "PASS",
                                                           "coverageState": "Submitted and indexed"}},
                "fingerprint": digest}

    def list_sitemaps(self, property_: str) -> list[dict[str, Any]]:
        return list(self.sitemaps)

    def submit_sitemap(self, property_: str, sitemap_url: str) -> None:
        self.submitted.append(sitemap_url)

    def list_sites(self) -> list[dict[str, Any]]:
        return list(self.sites)


def _flatten(rows: list[dict[str, Any]], dimensions: list[str]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        d = dict(zip(dimensions, r.get("keys") or [], strict=False))
        d.update({"clicks": r.get("clicks", 0), "impressions": r.get("impressions", 0),
                  "ctr": r.get("ctr", 0.0), "position": r.get("position", 0.0)})
        out.append(d)
    return out


class RealGscClient:
    """Gerçek Search Console REST istemcisi. `token` erişim belirtecini verir; `invalidate` 401'de çağrılır."""

    def __init__(self, token: Callable[[], str], *, invalidate: Callable[[], None] | None = None,
                 transport: Any = None, timeout: float = 60.0, sleep: Callable[[float], None] = time.sleep) -> None:
        import httpx2

        self._token = token
        self._invalidate = invalidate or (lambda: None)
        self._sleep = sleep
        self._http = httpx2.Client(base_url=API_ROOT, transport=transport,
                                   timeout=httpx2.Timeout(timeout, connect=10.0),
                                   headers={"User-Agent": "PCC/1.0 (Search Console)"})

    def close(self) -> None:
        self._http.close()

    def _call(self, method: str, path: str, *, json_body: Any = None) -> Any:
        last: Exception | None = None
        refreshed = False
        for attempt in range(4):
            try:
                tok = self._token()
            except Exception as exc:
                raise GscAuthError(str(exc)) from exc
            try:
                r = self._http.request(method, path, json=json_body, headers={"Authorization": f"Bearer {tok}"})
            except Exception as exc:
                last = exc
                if attempt < 2:
                    self._sleep(2.0 * (attempt + 1))
                    continue
                raise GscError(f"Search Console'a ulaşılamadı ({type(exc).__name__})") from exc
            if r.status_code == 401 and not refreshed:
                refreshed = True
                self._invalidate()
                continue
            if r.status_code >= 500 and attempt < 2:
                self._sleep(2.0 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise _error_for(r)
            if not r.content:
                return {}
            try:
                return r.json()
            except ValueError as exc:
                raise GscError("Search Console yanıtı okunamadı (JSON değil)") from exc
        raise GscError(f"Search Console isteği başarısız ({type(last).__name__ if last else 'yetki'})")

    @staticmethod
    def _site(property_: str) -> str:
        return quote(property_, safe="")

    def analytics(self, property_: str, start: str, end: str, dimensions: list[str], *,
                  row_limit: int = MAX_ROWS_PER_PAGE,
                  filters: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
        page = max(1, min(row_limit, MAX_ROWS_PER_PAGE))
        out: list[dict[str, Any]] = []
        start_row = 0
        body: dict[str, Any] = {"startDate": start, "endDate": end, "dimensions": dimensions}
        if filters:
            body["dimensionFilterGroups"] = [{"groupType": "and", "filters": filters}]
        while start_row < MAX_ROWS_TOTAL:
            data = self._call("POST", f"/webmasters/v3/sites/{self._site(property_)}/searchAnalytics/query",
                              json_body={**body, "rowLimit": page, "startRow": start_row})
            rows = (data or {}).get("rows") or []
            out += _flatten(rows, dimensions)
            if len(rows) < page:
                break
            start_row += page
        return out

    def inspect_url(self, property_: str, url: str) -> dict[str, Any]:
        return self._call("POST", "/v1/urlInspection/index:inspect",
                          json_body={"inspectionUrl": url, "siteUrl": property_, "languageCode": "tr-TR"}) or {}

    def list_sitemaps(self, property_: str) -> list[dict[str, Any]]:
        data = self._call("GET", f"/webmasters/v3/sites/{self._site(property_)}/sitemaps")
        return list((data or {}).get("sitemap") or [])

    def submit_sitemap(self, property_: str, sitemap_url: str) -> None:
        self._call("PUT", f"/webmasters/v3/sites/{self._site(property_)}/sitemaps/{quote(sitemap_url, safe='')}")

    def list_sites(self) -> list[dict[str, Any]]:
        data = self._call("GET", "/webmasters/v3/sites")
        return [s for s in (data or {}).get("siteEntry") or [] if s.get("permissionLevel") != "siteUnverifiedUser"]


def _error_for(r: Any) -> GscError:
    try:
        err = (r.json() or {}).get("error") or {}
    except ValueError:
        err = {}
    message = str(err.get("message") or f"HTTP {r.status_code}")[:300]
    reasons = {str(e.get("reason")) for e in err.get("errors") or [] if isinstance(e, dict)}
    status = str(err.get("status") or "")
    if r.status_code == 429 or reasons & {"rateLimitExceeded", "quotaExceeded", "userRateLimitExceeded"} \
            or status == "RESOURCE_EXHAUSTED":
        return GscQuotaError(f"Google kota sınırı: {message}")
    if r.status_code == 401:
        return GscAuthError("Google oturumu geçersiz; yeniden giriş yapın")
    if r.status_code == 403 and ("insufficient authentication scopes" in message.lower()
                                 or "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in reasons):
        return GscAuthError("Google girişinde Search Console izni verilmemiş; İndeksleme → Bağlantılar'dan yeniden "
                            "bağlanıp izin kutusunu işaretleyin")
    if r.status_code == 403:
        return GscAuthError(f"Bu mülke erişim yetkisi yok ya da izin eksik: {message}")
    if r.status_code == 404:
        return GscError(f"Search Console kaydı bulunamadı: {message}")
    return GscError(f"Search Console hata döndürdü (HTTP {r.status_code}): {message}")
