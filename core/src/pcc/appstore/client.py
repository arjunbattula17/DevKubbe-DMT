# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Google Play ve App Store'un halka açık (kimlik gerektirmeyen) uçlarından tekil uygulama bilgisi çeker.

- Play: mağaza sayfasının gömülü JSON-LD'si (schema.org SoftwareApplication) — ad, puan, yorum sayısı, fiyat.
  Sürüm/son güncelleme/indirme sayısı Play'in herkese açık sayfasında güvenilir biçimde yoktur (iç veri blokları
  sürümden sürüme değişir); bu alanlar burada hep NULL döner — uydurulmaz (kural 6). Faz 48'de Play Console
  (Developer Reporting API) bağlanınca bu alanlar resmi kaynaktan dolacak.
- App Store: Apple'ın resmi, kimlik gerektirmeyen iTunes Lookup API'si — ad, sürüm, son güncelleme tarihi, puan,
  yorum sayısı, fiyat güvenilir biçimde gelir.
- Her iki uçta da yalnızca GET atılır, dürüst bir User-Agent kullanılır, istek gövdesi kaydedilmez.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pcc.crawl.fetcher import USER_AGENT

_LD_JSON = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _parse_play_ld_json(html: str) -> dict[str, Any] | None:
    for m in _LD_JSON.finditer(html):
        try:
            obj = json.loads(m.group(1))
        except ValueError:
            continue
        if obj.get("@type") != "SoftwareApplication":
            continue
        rating = obj.get("aggregateRating") or {}
        offers = obj.get("offers")
        if isinstance(offers, list):
            offer = offers[0] if offers else {}
        elif isinstance(offers, dict):
            offer = offers
        else:
            offer = {}
        return {
            "name": obj.get("name"),
            "rating": _as_float(rating.get("ratingValue")),
            "rating_count": _as_int(rating.get("ratingCount")),
            "price": _as_float(offer.get("price")),
            "currency": offer.get("priceCurrency"),
            "version": None,
            "last_updated": None,
        }
    return None


def fetch_play(store_id: str, client: Any) -> dict[str, Any]:
    url = f"https://play.google.com/store/apps/details?id={store_id}&hl=tr&gl=TR"
    try:
        r = client.get(url, headers={"User-Agent": USER_AGENT})
    except Exception as exc:  # ağ hatası: "ölçülemedi", "kaldırıldı" denilemez
        return {"published": None, "store_url": url, "error": f"ulaşılamadı: {type(exc).__name__}"}
    if r.status_code == 404:
        return {"published": False, "store_url": url, "error": None}
    if r.status_code != 200:
        return {"published": None, "store_url": url, "error": f"beklenmeyen durum: {r.status_code}"}
    data = _parse_play_ld_json(r.text)
    if data is None:
        return {"published": True, "store_url": url,
                "error": "sayfa bulundu ama ayrıntılar ayrıştırılamadı (Play biçimi değişmiş olabilir)"}
    return {"published": True, "store_url": url, "error": None, **data}


def fetch_appstore(store_id: str, client: Any) -> dict[str, Any]:
    param = "id" if store_id.isdigit() else "bundleId"
    url = f"https://itunes.apple.com/lookup?{param}={store_id}&country=tr"
    fallback_url = f"https://apps.apple.com/tr/app/id{store_id}" if store_id.isdigit() else None
    try:
        r = client.get(url, headers={"User-Agent": USER_AGENT})
    except Exception as exc:
        return {"published": None, "store_url": fallback_url, "error": f"ulaşılamadı: {type(exc).__name__}"}
    if r.status_code != 200:
        return {"published": None, "store_url": fallback_url, "error": f"beklenmeyen durum: {r.status_code}"}
    try:
        data = r.json()
    except ValueError:
        return {"published": None, "store_url": fallback_url, "error": "yanıt ayrıştırılamadı"}
    if not data.get("resultCount"):
        return {"published": False, "store_url": fallback_url, "error": None}
    res = data["results"][0]
    count = _as_int(res.get("userRatingCount"))
    return {
        "published": True,
        "store_url": res.get("trackViewUrl") or fallback_url,
        "error": None,
        "name": res.get("trackName"),
        "version": res.get("version"),
        "last_updated": res.get("currentVersionReleaseDate"),
        # Puansız uygulamada Apple ortalamayı 0 verir; bu ölçülmüş "0 puan" değildir (kural 6).
        "rating": _as_float(res.get("averageUserRating")) if count else None,
        "rating_count": count,
        "price": _as_float(res.get("price")),
        "currency": res.get("currency"),
    }


def fetch_listing(platform: str, store_id: str, client: Any) -> dict[str, Any]:
    if platform == "android":
        return fetch_play(store_id, client)
    if platform == "ios":
        return fetch_appstore(store_id, client)
    raise ValueError(f"bilinmeyen platform: {platform}")
