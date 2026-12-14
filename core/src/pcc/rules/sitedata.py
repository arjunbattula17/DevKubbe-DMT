# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kural bağlamının site verisi: tarayıcının ve diğer merkezlerin veritabanına zaten yazdığı ölçümler.

Bulgu taraması bir projede binlerce sayfayı değerlendirir. Site verisi (robots.txt, sitemap adresleri, görsel
ölçümleri, Search Console sayfa toplamları, hreflang karşılıklılığı için sayfa durumları) tarama başına BİR KEZ ve
yalnızca kuralların gerektirdiği kadar yüklenir; her sayfanın bağlamına aynı değişmez nesneler verilir (sayfa
başına sorgu yoktur). Bu modül ağa çıkmaz: veri yoksa alan boş kalır ve ilgili dedektör ATLANDI döner.

Kaynaklar:
- robots      : robots_snapshots — her alan adının son kaydı (tarayıcı yalnız değişince yeni satır yazar)
- sitemap     : en az bir sitemap başarıyla okunduysa sitemap'te görülen sayfalar (pages.in_sitemap; Sitemap
                Merkezi ile aynı kaynak). Hiç okunmadıysa None ("bilinmiyor", "yok" değil).
- images      : Görsel Merkezi'nin indirip ölçtüğü görseller (images.last_fetched_at dolu olanlar)
- gsc         : projeye bağlı Search Console mülkünün gsc_page_daily satırları; son veri gününde biten dönemler
- peers       : sayfaların son durumu ve son anlık görüntüdeki hreflang listesi (page_snapshots.fields_json)

Strateji testleri ve motor paketi aynı alanları basit bir sözlükten kurar (`from_case`, testlerdeki `site:`).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from pcc.rules.model import Context, GscData, GscMetrics, GscWindow, ImageProps, PeerPage, RobotsTxt
from pcc.rules.params import GscMetricThresholdParams, image_format
from pcc.rules.urls import normalize

if TYPE_CHECKING:
    from pcc.db.database import Database

_DEFAULT_GSC_DAYS = int(GscMetricThresholdParams.model_fields["days"].default)
_ROBOTS_DETECTORS = frozenset({"indexable", "robots_ai_access"})
CASE_KEYS = ("robots", "sitemap", "images", "gsc", "peers")


@dataclass(frozen=True, slots=True)
class Needs:
    """Kuralların gerektirdiği site verisi (gerekmeyen veri yüklenmez)."""

    robots: bool = False
    sitemap: bool = False
    images: bool = False
    hreflang: bool = False
    gsc_days: frozenset[int] = frozenset()

    @property
    def any(self) -> bool:
        return self.robots or self.sitemap or self.images or self.hreflang or bool(self.gsc_days)


def _walk(spec: Any, out: list[dict[str, Any]]) -> None:
    if not isinstance(spec, dict):
        return
    out.append(spec)
    params = spec.get("params")
    if spec.get("type") == "composite" and isinstance(params, dict):
        for child in (params.get("all") or []) + (params.get("any") or []):
            _walk(child, out)


def needs_for(rules: Iterable[Mapping[str, Any]]) -> Needs:
    specs: list[dict[str, Any]] = []
    for rule in rules:
        if rule.get("enabled", True) is not False:
            _walk(rule.get("detector"), specs)
    types = {s.get("type") for s in specs}
    days: set[int] = set()
    for s in specs:
        if s.get("type") == "gsc_metric_threshold":
            d = (s.get("params") or {}).get("days", _DEFAULT_GSC_DAYS)
            if isinstance(d, int) and not isinstance(d, bool) and 1 <= d <= 480:
                days.add(d)
    # indexable `intentional_noindex` (Faz 53) noindex sayfanın sitemap'te olup olmadığına bakar
    sitemap = "in_sitemap" in types or any(
        s.get("type") == "indexable" and isinstance(s.get("params"), dict)
        and s["params"].get("intentional_noindex") is True for s in specs)
    return Needs(robots=bool(types & _ROBOTS_DETECTORS), sitemap=sitemap,
                 images="image_props" in types, hreflang="hreflang_valid" in types, gsc_days=frozenset(days))


@dataclass(slots=True)
class SiteData:
    robots: dict[str, RobotsTxt] = field(default_factory=dict)
    sitemap_urls: frozenset[str] | None = None
    images: dict[str, ImageProps] | None = None
    gsc: GscData | None = None
    peers: dict[str, PeerPage] | None = None

    def apply(self, ctx: Context) -> Context:
        """Bağlama yazar (nesneler paylaşılır, kopyalanmaz: sayfa başına maliyet yok)."""
        ctx.robots = self.robots
        ctx.sitemap_urls = self.sitemap_urls
        ctx.images = self.images
        ctx.gsc = self.gsc
        ctx.hreflang_peers = self.peers
        return ctx


# --- veritabanından ---------------------------------------------------------------------------------------
def load(db: Database, project_id: int, needs: Needs) -> SiteData:
    site = SiteData()
    if needs.robots:
        site.robots = load_robots(db, project_id)
    if needs.sitemap:
        site.sitemap_urls = load_sitemap_urls(db, project_id)
    if needs.images:
        site.images = load_images(db, project_id)
    if needs.gsc_days:
        site.gsc = load_gsc(db, project_id, needs.gsc_days)
    if needs.hreflang:
        site.peers = load_peers(db, project_id)
    return site


def load_robots(db: Database, project_id: int) -> dict[str, RobotsTxt]:
    rows = db.query(
        "SELECT host, status, body, fetched_at FROM robots_snapshots WHERE id IN"
        " (SELECT max(id) FROM robots_snapshots WHERE project_id=? GROUP BY lower(host))", (project_id,))
    return {str(r["host"]).lower(): RobotsTxt(int(r["status"]), r["body"], None, r["fetched_at"])
            for r in rows if r["host"]}


def load_sitemap_urls(db: Database, project_id: int) -> frozenset[str] | None:
    read = db.scalar("SELECT 1 FROM sitemaps WHERE project_id=? AND kind IS NOT NULL AND status BETWEEN 200 AND 299"
                     " LIMIT 1", (project_id,))
    if not read:
        return None
    return frozenset(r["url"] for r in db.query("SELECT url FROM pages WHERE project_id=? AND in_sitemap=1",
                                                (project_id,)))


def load_images(db: Database, project_id: int) -> dict[str, ImageProps] | None:
    rows = db.query("SELECT url, format, width, height, bytes, last_status FROM images"
                    " WHERE project_id=? AND last_fetched_at IS NOT NULL", (project_id,))
    if not rows:
        return None
    return {r["url"]: ImageProps(image_format(r["format"]), r["width"], r["height"], r["bytes"], r["last_status"])
            for r in rows}


def _merge_pages(rows: Iterable[Mapping[str, Any]]) -> dict[str, GscMetrics]:
    acc: dict[str, list[float]] = {}
    for r in rows:
        a = acc.setdefault(normalize(str(r["page"])), [0, 0, 0.0])
        a[0] += int(r["clicks"] or 0)
        a[1] += int(r["impressions"] or 0)
        a[2] += float(r["weighted"] or 0.0)
    return {k: GscMetrics(int(c), int(i), (w / i) if i else None) for k, (c, i, w) in acc.items()}


def load_gsc(db: Database, project_id: int, days: Iterable[int]) -> GscData | None:
    prop = db.scalar("SELECT json_extract(config_json, '$.property') FROM project_connections"
                     " WHERE project_id=? AND kind='gsc' LIMIT 1", (project_id,))
    if not prop:
        return None
    span = db.one("SELECT min(date) AS first, max(date) AS last FROM gsc_page_daily WHERE project_id=? AND property=?",
                  (project_id, prop))
    if not span or not span["last"]:
        return None
    last = date.fromisoformat(span["last"])
    windows: dict[int, GscWindow] = {}
    for d in sorted(set(days)):
        start = (last - timedelta(days=d - 1)).isoformat()
        rows = db.query(
            "SELECT page, sum(clicks) AS clicks, sum(impressions) AS impressions,"
            " sum(position * impressions) AS weighted FROM gsc_page_daily"
            " WHERE project_id=? AND property=? AND date BETWEEN ? AND ? GROUP BY page",
            (project_id, prop, start, span["last"]))
        windows[d] = GscWindow(d, start, span["last"], _merge_pages(rows))
    return GscData(str(prop), span["first"], span["last"], windows)


def _pairs(value: Any) -> tuple[tuple[str, str], ...] | None:
    """hreflang listesi → ((kod, adres), …); okunamazsa None (bilinmiyor)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if isinstance(value, Mapping):
        value = list(value.items())
    if not isinstance(value, list | tuple):
        return None
    out: list[tuple[str, str]] = []
    for item in value:
        if not isinstance(item, list | tuple) or len(item) != 2:
            return None
        out.append((str(item[0]).strip().lower(), str(item[1]).strip()))
    return tuple(out)


def load_peers(db: Database, project_id: int) -> dict[str, PeerPage]:
    """Projedeki sayfaların durumu (tek sorgu). Hata/engel/dışlanmış ya da anlık görüntüsü olmayan sayfa
    bilinmiyor sayılır ve listeye girmez."""
    rows = db.query(
        "SELECT p.url, p.state, p.last_status,"
        " CASE WHEN p.state = 'ok' AND s.id IS NOT NULL THEN json_type(s.fields_json, '$.hreflang') END AS kind,"
        " CASE WHEN p.state = 'ok' AND s.id IS NOT NULL THEN json_extract(s.fields_json, '$.hreflang') END AS hl"
        " FROM pages p LEFT JOIN page_snapshots s ON s.id = p.current_snapshot_id WHERE p.project_id=?",
        (project_id,))
    peers: dict[str, PeerPage] = {}
    for r in rows:
        state = r["state"]
        if state == "ok":
            pairs = _pairs(r["hl"]) if r["kind"] == "array" else None
            if pairs is not None:
                peers[r["url"]] = PeerPage("ok", r["last_status"], pairs)
        elif state in ("redirect", "removed"):
            peers[r["url"]] = PeerPage(state, r["last_status"])
    return peers


# --- test örneklerinden (strateji testleri ve motor paketi) ----------------------------------------------------
def _mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"site.{where} nesne (anahtar: değer) olmalı")
    return value


def _int(value: Any, where: str, *, optional: bool = True) -> int | None:
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"site.{where} tam sayı olmalı")
    return value


def _url(value: Any, where: str) -> str:
    text = str(value).strip()
    if not text.lower().startswith(("http://", "https://")):
        raise ValueError(f"site.{where}: tam adres olmalı (https://… ile başlamalı): {text[:80]}")
    return text


def _iso_date(value: Any, where: str) -> str:
    text = value.isoformat() if isinstance(value, date) else str(value)
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"site.{where} tarih olmalı (YYYY-AA-GG): {text}") from exc
    return text


def _case_robots(value: Any) -> dict[str, RobotsTxt]:
    out: dict[str, RobotsTxt] = {}
    for host, spec in _mapping(value, "robots").items():
        if isinstance(spec, str):
            spec = {"status": 200, "body": spec}
        spec = _mapping(spec, f"robots.{host}")
        status = _int(spec.get("status", 200), f"robots.{host}.status", optional=False)
        body = spec.get("body")
        out[str(host).strip().lower()] = RobotsTxt(int(status or 0), None if body is None else str(body))
    return out


def _case_images(value: Any) -> dict[str, ImageProps]:
    out: dict[str, ImageProps] = {}
    for url, spec in _mapping(value, "images").items():
        spec = _mapping(spec, f"images.{url}")
        out[normalize(_url(url, "images"))] = ImageProps(
            image_format(spec.get("format")), _int(spec.get("width"), "images.width"),
            _int(spec.get("height"), "images.height"), _int(spec.get("bytes"), "images.bytes"),
            _int(spec.get("status", 200), "images.status"))
    return out


def _case_gsc(value: Any) -> GscData:
    spec = _mapping(value, "gsc")
    last = _iso_date(spec.get("last_date"), "gsc.last_date")
    first = _iso_date(spec.get("first_date", last), "gsc.first_date")
    windows: dict[int, GscWindow] = {}
    for raw_days, pages in _mapping(spec.get("windows") or {}, "gsc.windows").items():
        try:
            d = int(raw_days)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"site.gsc.windows: gün sayısı tam sayı olmalı: {raw_days}") from exc
        start = (date.fromisoformat(last) - timedelta(days=d - 1)).isoformat()
        metrics: dict[str, GscMetrics] = {}
        for url, m in _mapping(pages or {}, f"gsc.windows.{d}").items():
            m = _mapping(m, f"gsc.windows.{d}.{url}")
            impressions = int(_int(m.get("impressions", 0), "gsc.impressions") or 0)
            position = m.get("position")
            if position is not None and (isinstance(position, bool) or not isinstance(position, int | float)):
                raise ValueError("site.gsc.position sayı olmalı")
            metrics[normalize(_url(url, "gsc"))] = GscMetrics(
                int(_int(m.get("clicks", 0), "gsc.clicks") or 0), impressions,
                float(position) if position is not None and impressions else None)
        windows[d] = GscWindow(d, start, last, metrics)
    return GscData(str(spec.get("property") or "sc-domain:ornek.com"), first, last, windows)


def _peer_state(status: int | None) -> str:
    if status is not None and 200 <= status < 300:
        return "ok"
    if status is not None and 300 <= status < 400:
        return "redirect"
    if status is not None and 400 <= status < 500:
        return "removed"
    raise ValueError("site.peers: durum 2xx, 3xx ya da 4xx olmalı (diğerleri 'bilinmiyor' sayılır; listeye "
                     "yazmayın)")


def _case_peers(value: Any) -> dict[str, PeerPage]:
    out: dict[str, PeerPage] = {}
    for url, spec in _mapping(value, "peers").items():
        spec = _mapping(spec, f"peers.{url}")
        status = _int(spec.get("status", 200), "peers.status")
        state = str(spec.get("state") or _peer_state(status))
        if state not in ("ok", "redirect", "removed"):
            raise ValueError(f"site.peers.state geçersiz: '{state}' (ok, redirect, removed)")
        pairs = _pairs(spec.get("hreflang") or [])
        if pairs is None:
            raise ValueError("site.peers.hreflang {dil: adres} ya da [[dil, adres], …] olmalı")
        out[normalize(_url(url, "peers"))] = PeerPage(state, status, pairs)
    return out


def from_case(site: Mapping[str, Any] | None) -> SiteData:
    """Test örneğindeki 'site' alanı → SiteData. Biçim hatası Türkçe ValueError verir.

    robots : {alan-adı: robots.txt metni} ya da {alan-adı: {status, body}}
    sitemap: [adres, …] (sitemap okundu; listede olmayan sayfa sitemap'te yok)
    images : {görsel-adresi: {format, width, height, bytes, status}}
    gsc    : {last_date, first_date, property?, windows: {28: {sayfa-adresi: {clicks, impressions, position}}}}
    peers  : {sayfa-adresi: {status, hreflang: {dil: adres}}}
    """
    if not site:
        return SiteData()
    unknown = [k for k in site if k not in CASE_KEYS]
    if unknown:
        raise ValueError(f"site: bilinmeyen alan '{unknown[0]}' (izin verilenler: {', '.join(CASE_KEYS)})")
    out = SiteData()
    if site.get("robots") is not None:
        out.robots = _case_robots(site["robots"])
    if site.get("sitemap") is not None:
        if not isinstance(site["sitemap"], list):
            raise ValueError("site.sitemap adres listesi olmalı")
        out.sitemap_urls = frozenset(normalize(_url(u, "sitemap")) for u in site["sitemap"])
    if site.get("images") is not None:
        out.images = _case_images(site["images"])
    if site.get("gsc") is not None:
        out.gsc = _case_gsc(site["gsc"])
    if site.get("peers") is not None:
        out.peers = _case_peers(site["peers"])
    return out
