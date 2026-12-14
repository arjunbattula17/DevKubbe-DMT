# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bing Webmaster Tools API istemcisi (JSON, API anahtarı ile) — gsc-panel/bing.py'nin taşınmış hâli.

Anahtar Bing hesabına aittir ve o hesaptaki bütün doğrulanmış sitelerde geçerlidir; siteler birden çok hesaba
dağılmış olabilir. Her anahtar kimlik deposunda `bing:<n>` etiketiyle şifreli durur; site → anahtar eşleşmesi
`engine_sites` tablosunda tutulur. Bing "hiç" anlamında 1601/0001 tarihleri gönderir (bkz. `iso_date`).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

ROOT = "https://ssl.bing.com/webmaster/api.svc/json/"
BATCH = 500                    # SubmitUrlBatch tek istekte en fazla
QUOTA_CODES = {4, 5}           # ThrottleUser, ThrottleHost
AUTH_CODES = {3, 6, 13, 14}    # InvalidApiKey, …, NotAllowed, NotAuthorized
KEY_PATTERN = re.compile(r"[A-Za-z0-9]{16,64}")
_DATE = re.compile(r"/Date\((-?\d+)([+-]\d{4})?\)/")


class BingError(RuntimeError):
    def __init__(self, message: str, code: int | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.code, self.status = code, status

    @property
    def quota(self) -> bool:
        return self.code in QUOTA_CODES or "quota" in str(self).lower()

    @property
    def auth(self) -> bool:
        return self.code in AUTH_CODES or self.status in (401, 403)


def valid_key(key: str) -> bool:
    return bool(KEY_PATTERN.fullmatch(key or ""))


def parse_date(value: str | None) -> date | None:
    """'/Date(1316156400000-0700)/' → 2011-09-16 (sunucunun kendi saat dilimindeki gün)."""
    m = _DATE.search(value or "")
    if not m:
        return None
    # fromtimestamp Windows'ta 1970 öncesini çeviremez; Bing "hiç" için 1601/0001 tarihleri gönderir.
    at = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=int(m.group(1)))
    if m.group(2):
        sign = 1 if m.group(2)[0] == "+" else -1
        at += sign * timedelta(hours=int(m.group(2)[1:3]), minutes=int(m.group(2)[3:5]))
    return at.date()


def iso_date(value: str | None) -> str | None:
    d = parse_date(value)
    if not d or d.year < 2000:
        return None
    return d.isoformat()


class BingClient:
    def __init__(self, key: str, *, transport: Any = None, timeout: float = 60.0,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        import httpx2

        self.key = key
        self._sleep = sleep
        self._http = httpx2.Client(base_url=ROOT, transport=transport, timeout=httpx2.Timeout(timeout, connect=10.0),
                                   headers={"Content-Type": "application/json; charset=utf-8",
                                            "User-Agent": "PCC/1.0 (Bing Webmaster)"})

    def __enter__(self) -> BingClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self._http.close()

    def _call(self, method: str, body: Any = None, **params: Any) -> Any:
        query = {"apikey": self.key, **params}
        for attempt in range(3):
            try:
                if body is None:
                    r = self._http.get(method, params=query)
                else:
                    r = self._http.post(method, params=query, json=body)
            except Exception as exc:
                if attempt == 2:
                    raise BingError(f"Bing'e ulaşılamadı ({type(exc).__name__})") from exc
                self._sleep(2.0 * (attempt + 1))
                continue
            if r.status_code >= 500 and attempt < 2:
                self._sleep(2.0 * (attempt + 1))
                continue
            try:
                data = r.json() if r.content else {}
            except ValueError:
                data = {}
            if r.status_code >= 400:
                detail = data if isinstance(data, dict) else {}
                raise BingError(str(detail.get("Message") or f"HTTP {r.status_code}")[:300],
                                detail.get("ErrorCode"), r.status_code)
            return data.get("d") if isinstance(data, dict) else None
        raise BingError("Bing isteği başarısız")

    def user_sites(self) -> list[dict[str, Any]]:
        return list(self._call("GetUserSites") or [])

    def feeds(self, site: str) -> list[dict[str, Any]]:
        return list(self._call("GetFeeds", siteUrl=site) or [])

    def crawl_stats(self, site: str) -> list[dict[str, Any]]:
        rows = [{**r, "date": iso_date(r.get("Date"))} for r in self._call("GetCrawlStats", siteUrl=site) or []]
        return sorted((r for r in rows if r["date"]), key=lambda r: r["date"])

    def quota(self, site: str) -> tuple[int, int]:
        """(günlük, aylık) kalan URL gönderme hakkı."""
        r = self._call("GetUrlSubmissionQuota", siteUrl=site) or {}
        return int(r.get("DailyQuota") or 0), int(r.get("MonthlyQuota") or 0)

    def page_stats(self, site: str) -> list[dict[str, Any]]:
        return list(self._call("GetPageStats", siteUrl=site) or [])

    def query_stats(self, site: str) -> list[dict[str, Any]]:
        """Haftalık sorgu istatistikleri (her satır tarihiyle biten bir hafta; son ~6 ay)."""
        return list(self._call("GetQueryStats", siteUrl=site) or [])

    def traffic(self, site: str) -> list[tuple[str, int, int]]:
        """Günlük (tarih, tıklama, gösterim) — GetRankAndTrafficStats (son ~6 ay). Bing günlük pozisyon vermez.
        Aynı güne düşen birden çok satır toplanır (gsc-panel `bing.trafik` ile aynı)."""
        days: dict[str, tuple[int, int]] = {}
        for r in self._call("GetRankAndTrafficStats", siteUrl=site) or []:
            d = iso_date(r.get("Date"))
            if d:
                clicks, impressions = days.get(d, (0, 0))
                days[d] = (clicks + int(r.get("Clicks") or 0), impressions + int(r.get("Impressions") or 0))
        return sorted((d, c, i) for d, (c, i) in days.items())

    def submit_feed(self, site: str, feed_url: str) -> None:
        """Sitemap'i (feed) Bing'e bildirir. Bilerek RemoveFeed yok: PCC motorlardan sitemap silmez."""
        self._call("SubmitFeed", body={"siteUrl": site, "feedUrl": feed_url})

    def submit(self, site: str, urls: list[str]) -> None:
        for i in range(0, len(urls), BATCH):
            self._call("SubmitUrlBatch", body={"siteUrl": site, "urlList": urls[i:i + BATCH]})
