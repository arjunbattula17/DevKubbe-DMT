# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Trafik sayfası (Faz 29) — gsc-panel `hesap.py`'nin PCC tablolarındaki karşılığı: çok motorlu (Google/Bing/
Yandex) site özeti, uyarılar, site ayrıntısı, dizin özeti, sorgu/sayfa kırılımları ve veri gelişleri.

Kaynaklar:
- Google günlük site toplamı: `gsc_site_totals` (projenin GÜNCEL mülkü; Search Console API, ~16 ay geriye).
- Bing/Yandex günlük tıklama/gösterim: `engine_traffic_daily` (projenin asıl motor sitesi; günlük pozisyon yok).
- Sitemap'ler `engine_sitemaps`, motorun kendi dizin sayıları `engine_index_stats`, Google URL Denetimi
  `url_inspection_latest` (yalnız etkin adresler: `legacy_active=1`), dizin geçmişi `gsc_index_history`.
- Sitenin sayfa sayısı (Faz 30, "X sayfada Y dizinde"): PCC taramasının sitemap sayfaları (`pages`).
- Sorgu/sayfa kırılımları (iki dönem) canlı istenir ve 6 saat `gsc_breakdown_cache`'te tutulur.

Hesaplar gsc-panel'le birebir aynıdır: dönem, motorların ortak son veri gününde biter (10 günden fazla geride
kalan motor ortak günü geri çekmez); önceki dönem hemen öncesindeki aynı uzunluktur (Faz 88: ya da geçen yılın
aynı haftaları, `compare="yoy"`); pozisyon yalnız pozisyonu
bilinen gösterimlerle ağırlıklıdır (Bing günlük pozisyon vermez). Uyarı eşikleri gsc-panel'in `esikler` değerleri.
Kural 6: ölçülmemiş değer None döner (0 değil) — ör. Bing pozisyonu, hiç denetlenmemiş dizin sayısı.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from pcc.gsc.client import GscError
from pcc.gsc.opportunities import CANNIBAL_MIN_PAGE_IMPRESSIONS, _host_free
from pcc.i18n import tr_dec, tr_int, tr_sort_key
from pcc.indexing.bing import BingError, iso_date
from pcc.rules.urls import normalize
from pcc.timeutil import iso, now_iso, pacific_date, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.db.database import Database
    from pcc.services import Services

ENGINES = ("google", "bing", "yandex")
ENGINE_TR = {"google": "Google", "bing": "Bing", "yandex": "Yandex"}
TOOL_TR = {"google": "Search Console", "bing": "Bing Webmaster", "yandex": "Yandex Webmaster"}
LEVEL_RANK = {"critical": 3, "serious": 2, "warning": 1}
# gsc-panel ayarlar.json `esikler` (kullanıcının gsc-panel'deki değerleri; varsayılandan değiştirilmemişti).
THRESHOLDS = {
    "min_clicks": 20, "clicks_drop_pct": 20, "clicks_critical_pct": 40, "min_impressions": 200,
    "impressions_drop_pct": 25, "position_worse": 3, "not_indexed_pct": 30, "sitemap_stale_days": 14,
    "no_data_days": 7,
}
COMMON_DAY_TOLERANCE = 10       # ortak son günü bundan daha geride kalan motor geri çekmez
CACHE_SECONDS = 6 * 3600        # kırılım önbelleği
BREAKDOWN_ROWS = 25_000         # kırılım isteği sayfa boyu (Search Console en fazla)
CHANGE_ITEMS = 10               # "Değişim nereden geldi?" listelerinde artıran/düşüren sayısı
TOP_ITEMS = 100                 # en çok tıklanan sorgu/sayfa listesi
DIMENSIONS = ("query", "page")
# Faz 88: karşılaştırma dönemi. "yoy" = geçen yılın aynı haftaları (364 gün önce: haftanın günleri denk gelir;
# turizm sitelerinde hafta sonu/hafta içi farkı büyüktür).
COMPARES = ("prev", "yoy")
YOY_DAYS = 364
CANNIBAL_ITEMS = 100            # yamyamlık tablosunda en çok gösterim alan sorgu sayısı
# Sorgunun gösterimlerinden bundan az pay alan sayfa yarışmıyor sayılır: gerçek veride (büyük bir site, 28 gün) 1.020
# "çok sayfalı" sorgunun başını tek sayfanın %99 aldığı sorgular tutuyordu (14.712'ye 117 gösterim).
CANNIBAL_MIN_SHARE = 0.1
GROUP_ITEMS = 60                # sayfa grubu tablosu
SCOPES = ("day", "period")
_FIELDS = ("clicks", "impressions", "ctr", "position")

# proje → motor → gün → (tıklama, gösterim, pozisyon | None)
Daily = dict[int, dict[str, dict[str, tuple[int, int, float | None]]]]
Window = tuple[date, date, date, date]


class PanelError(ValueError):
    pass


class Unsupported(Exception):
    """gsc-panel `motorlar.Desteklenmiyor` karşılığı: motor bu kırılımı vermiyor (hata değil, bilgi)."""


# ==== site / motor eşleşmesi ===================================================================================
def check_engine(engine: str) -> str:
    if engine != "all" and engine not in ENGINES:
        raise PanelError("Geçersiz arama motoru")
    return engine


def _projects(db: Database) -> dict[int, dict[str, Any]]:
    return {r["id"]: r for r in db.query("SELECT id, name, primary_domain FROM projects WHERE status <> 'archived'")}


def _visible(db: Database, by_project: dict[int, Any]) -> dict[int, Any]:
    """Faz 42 proje üyeliği: istekte kişinin göremediği projeler çıkarılır (yönetici/masaüstü/arka plan: hepsi).
    `_projects`/`site_map` süzülmez: arka plan işleri (veri gelişi) tüm projeleri görmeli."""
    from pcc.team.access import visible_projects

    allowed = visible_projects(db)
    return by_project if allowed is None else {pid: v for pid, v in by_project.items() if pid in allowed}


def site_map(svc: Services) -> dict[int, dict[str, str]]:
    """{proje: {motor: site}} — arşivlenmemiş projeler ve motorlardaki karşılıkları (Google: Search Console mülkü,
    Bing/Yandex: projenin asıl sitesi)."""
    primary = {e: svc.indexing.primary_sites(e) for e in ENGINES if e != "google"}
    out: dict[int, dict[str, str]] = {}
    for pid in _projects(svc.db):
        m: dict[str, str] = {}
        prop = svc.indexing.property_for(pid)
        if prop:
            m["google"] = prop
        for e, sites in primary.items():
            if pid in sites:
                m[e] = sites[pid]
        if m:
            out[pid] = m
    return out


def _selection(svc: Services, engine: str) -> tuple[list[str], list[str], dict[int, dict[str, str]],
                                                    dict[int, dict[str, Any]]]:
    """(seçili motorlar, bağlı motorlar, seçili motorlarla {proje: {motor: site}}, projeler)."""
    check_engine(engine)
    projects = _visible(svc.db, _projects(svc.db))
    full = _visible(svc.db, site_map(svc))
    available = [e for e in ENGINES if any(e in m for m in full.values())]
    selected = available if engine == "all" else [e for e in available if e == engine]
    sm = {pid: {e: s for e, s in m.items() if e in selected} for pid, m in full.items()}
    return selected, available, {pid: m for pid, m in sm.items() if m}, projects


# ==== günlük veri ===============================================================================================
def _load_daily(db: Database, sm: dict[int, dict[str, str]], engines: list[str]) -> Daily:
    data: Daily = defaultdict(lambda: defaultdict(dict))
    if "google" in engines:
        for r in db.query("SELECT project_id, property, date, clicks, impressions, position FROM gsc_site_totals"):
            if sm.get(r["project_id"], {}).get("google") == r["property"]:
                imp = int(r["impressions"] or 0)
                data[r["project_id"]]["google"][r["date"]] = (
                    int(r["clicks"] or 0), imp, float(r["position"]) if imp and r["position"] else None)
    others = [e for e in engines if e != "google"]
    if others:
        marks = ",".join("?" * len(others))
        for r in db.query("SELECT project_id, engine, site, date, clicks, impressions FROM engine_traffic_daily"  # noqa: S608
                          f" WHERE engine IN ({marks})", tuple(others)):
            if sm.get(r["project_id"], {}).get(r["engine"]) == r["site"]:
                data[r["project_id"]][r["engine"]][r["date"]] = (int(r["clicks"] or 0), int(r["impressions"] or 0),
                                                                 None)
    return data


def _engine_lasts(data: Daily, engines: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in data.values():
        for e, days in m.items():
            if e in engines and days:
                last = max(days)
                if last > out.get(e, ""):
                    out[e] = last
    return out


def _common_last(lasts: dict[str, str]) -> str | None:
    if not lasts:
        return None
    newest = date.fromisoformat(max(lasts.values()))
    return min(v for v in lasts.values() if (newest - date.fromisoformat(v)).days <= COMMON_DAY_TOLERANCE)


def check_compare(compare: str) -> None:
    if compare not in COMPARES:
        raise PanelError("Geçersiz karşılaştırma dönemi")


def _span(e: date, days: int, compare: str = "prev") -> Window:
    """`e` gününde biten `days` gün + karşılaştırma dönemi (hemen öncesi ya da 364 gün öncesi, aynı uzunluk)."""
    b = e - timedelta(days=days - 1)
    if compare == "yoy":
        return b, e, b - timedelta(days=YOY_DAYS), e - timedelta(days=YOY_DAYS)
    oe = b - timedelta(days=1)
    return b, e, oe - timedelta(days=days - 1), oe


def _window(days: int, lasts: dict[str, str], compare: str = "prev") -> Window | None:
    last = _common_last(lasts)
    if last is None:
        return None
    return _span(date.fromisoformat(last), days, compare)


def _window_json(win: Window) -> dict[str, str]:
    b, e, ob, oe = win
    return {"start": b.isoformat(), "end": e.isoformat(), "prev_start": ob.isoformat(), "prev_end": oe.isoformat()}


def _days(start: date, n: int) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def _agg(values: list[tuple[int, int, float | None]]) -> dict[str, Any]:
    """gsc-panel `_topla`: pozisyon yalnız pozisyonu bilinen gösterimlerle ağırlıklı."""
    clicks = sum(v[0] or 0 for v in values)
    imps = sum(v[1] or 0 for v in values)
    pos_imps = sum(v[1] or 0 for v in values if v[2] is not None)
    pos_w = sum(v[2] * (v[1] or 0) for v in values if v[2] is not None)
    return {"clicks": clicks, "impressions": imps, "ctr": clicks / imps if imps else None,
            "position": pos_w / pos_imps if pos_imps else None, "position_impressions": pos_imps}


def _sum_aggs(aggs: list[dict[str, Any]]) -> dict[str, Any]:
    clicks = sum(a["clicks"] for a in aggs)
    imps = sum(a["impressions"] for a in aggs)
    pos_imps = sum(a["position_impressions"] for a in aggs)
    pos_w = sum((a["position"] or 0) * a["position_impressions"] for a in aggs)
    return {"clicks": clicks, "impressions": imps, "ctr": clicks / imps if imps else None,
            "position": pos_w / pos_imps if pos_imps else None, "position_impressions": pos_imps}


def _values(site: dict[str, dict[str, tuple[int, int, float | None]]], group: list[str],
            days: list[str]) -> list[tuple[int, int, float | None]]:
    return [site[g][d] for g in group if g in site for d in days if d in site[g]]


def _series(site: dict[str, dict[str, tuple[int, int, float | None]]], group: list[str], days: list[str],
            idx: int) -> list[int]:
    return [sum(int(site[g][d][idx] or 0) for g in group if g in site and d in site[g]) for d in days]


def _daily_field(site: dict[str, dict[str, tuple[int, int, float | None]]], group: list[str], days: list[str],
                 field: str) -> list[Any]:
    out: list[Any] = []
    for d in days:
        rows = [site[g][d] for g in group if g in site and d in site[g]]
        out.append(_agg(rows)[field] if rows else (None if field in ("ctr", "position") else 0))
    return out


def _last_day(site: dict[str, dict[str, tuple[int, int, float | None]]], group: list[str], last_d: str,
              prev_d: str) -> dict[str, int]:
    def v(d: str, i: int) -> int:
        return sum(int(site[g][d][i] or 0) for g in group if g in site and d in site[g])

    return {"clicks": v(last_d, 0), "impressions": v(last_d, 1), "prev_clicks": v(prev_d, 0),
            "prev_impressions": v(prev_d, 1)}


def _peaks(per_day: dict[str, list[int]]) -> tuple[int, int]:
    return (max((v[0] for v in per_day.values()), default=0), max((v[1] for v in per_day.values()), default=0))


def _site_peaks(site: dict[str, dict[str, tuple[int, int, float | None]]], group: list[str]) -> tuple[int, int]:
    """Kayıtlı geçmişteki en yüksek günlük tıklama ve gösterim (seçili motorların gün gün toplamı)."""
    per_day: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for g in group:
        for d, (c, i, _p) in site.get(g, {}).items():
            per_day[d][0] += c
            per_day[d][1] += i
    return _peaks(per_day)


def _last_with_impressions(days: dict[str, tuple[int, int, float | None]]) -> str | None:
    return max((d for d, v in days.items() if v[1]), default=None)


# ==== sitemap, dizin, durum =====================================================================================
def _age_days(value: str | None) -> int | None:
    if not value:
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return (utcnow() - t).days


def sitemap_analysis(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """gsc-panel `sitemap_analizi`: asıl sitemap'leri; uzun süredir okunmayan eski kayıtlardan ve http/www
    kopyalarından ayırır (eski site kalıntılarının hata/uyarısı asıl sitemap'e yazılmasın).
    classes: {yol: 'main' | 'stale' | 'duplicate'}."""
    if not rows:
        return None
    stale_days = THRESHOLDS["sitemap_stale_days"]
    ages = {r["path"]: _age_days(r.get("last_downloaded")) for r in rows}

    def fresh(r: dict[str, Any]) -> bool:
        age = ages[r["path"]]
        return age is not None and age < stale_days

    pool = [r for r in rows if fresh(r)] or rows   # hiçbiri güncel değilse hepsi değerlendirilir
    pool_paths = {r["path"] for r in pool}
    classes = {r["path"]: "stale" for r in rows if r["path"] not in pool_paths}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in pool:
        groups[re.sub(r"^https?://(www\.)?", "", r["path"].lower())].append(r)
    main = []
    for group in groups.values():
        # Sorunsuz ve en son okunan kayıt asıl sayılır; diğerleri kopyadır.
        group.sort(key=lambda r: ((r.get("errors") or 0) + (r.get("warnings") or 0) > 0,
                                  ages[r["path"]] if ages[r["path"]] is not None else 10 ** 6))
        main.append(group[0])
        classes[group[0]["path"]] = "main"
        for r in group[1:]:
            classes[r["path"]] = "duplicate"
    read = [ages[r["path"]] for r in main if ages[r["path"]] is not None]
    return {
        "count": len(main),
        "submitted": sum(r.get("url_count") or 0 for r in main),
        "errors": sum(r.get("errors") or 0 for r in main),
        "warnings": sum(r.get("warnings") or 0 for r in main),
        "last_downloaded": max((r["last_downloaded"] for r in main if r.get("last_downloaded")), default=None),
        "newest_days": min(read) if read else None,
        "stale": sum(1 for v in classes.values() if v == "stale"),
        "duplicate": sum(1 for v in classes.values() if v == "duplicate"),
        "classes": classes,
    }


def _public_sitemap(an: dict[str, Any] | None) -> dict[str, Any] | None:
    return {k: v for k, v in an.items() if k != "classes"} if an else None


def _sitemap_rows(db: Database, pids: list[int]) -> dict[tuple[str, int], list[dict[str, Any]]]:
    wanted = set(pids)
    out: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for r in db.query("SELECT * FROM engine_sitemaps ORDER BY engine, path"):
        if r["project_id"] in wanted:
            out[(r["engine"], r["project_id"])].append(r)
    return out


_UNKNOWN_SQL = ("(lower(coalesce(coverage_state, '')) LIKE '%bilinmiyor%' OR"
                " lower(coalesce(coverage_state, '')) LIKE '%unknown to google%')")


def is_unknown(coverage: str | None) -> bool:
    k = (coverage or "").lower()
    return "bilinmiyor" in k or "unknown to google" in k


def inspection_counts(db: Database) -> dict[int, dict[str, Any]]:
    """Proje başına Google URL Denetimi sayıları (gsc-panel `urller` WHERE aktif=1 karşılığı). Kapsam (Faz 55):
    "bilinen adresler" — sitemap'teki sayfalar + trafik alan ve gsc-panel listesindeki etkin adresler; sitemap
    sayısıyla (`sitemap_page_counts`, resmî sayı) karıştırılmasın diye arayüzde ayrı etiketle gösterilir."""
    since = iso(utcnow() - timedelta(days=7))
    rows = db.query(
        "SELECT project_id, count(*) AS total, coalesce(sum(inspected_at IS NOT NULL), 0) AS inspected,"  # noqa: S608
        " coalesce(sum(verdict='PASS'), 0) AS indexed,"
        " coalesce(sum(coalesce(indexed_at, '') >= ?), 0) AS added7,"
        " coalesce(sum(coalesce(dropped_at, '') >= ?), 0) AS dropped7,"
        f" coalesce(sum(inspected_at IS NOT NULL AND coalesce(verdict, '')<>'PASS' AND {_UNKNOWN_SQL}), 0) AS unknown,"
        " max(inspected_at) AS last_inspected_at"
        " FROM url_inspection_latest WHERE legacy_active=1 GROUP BY project_id", (since, since))
    return {r.pop("project_id"): r for r in rows}


def sitemap_page_counts(db: Database) -> dict[int, dict[str, Any]]:
    """Faz 30: proje başına sitemap'teki sayfa sayısı ve bunların Google URL Denetimi durumu ("X sayfada Y dizinde").
    Sayfalar PCC taramasından gelir (sitemap'te, sağlam ya da yeni); projede PCC'nin sitemap sayfası yoksa gsc-panel'in
    sitemap listesinden (denetim hedefleriyle aynı kural). Faz 55: tek sayı gereken yerde "resmî" dizin sayısı budur;
    `unknown` (Google'ın bilmediği) ve son denetim anı da döner."""
    out: dict[int, dict[str, Any]] = {}
    unknown_l = _UNKNOWN_SQL.replace("coverage_state", "l.coverage_state")
    for r in db.query(
            "SELECT p.project_id, count(*) AS total, coalesce(sum(l.inspected_at IS NOT NULL), 0) AS inspected,"  # noqa: S608
            " coalesce(sum(l.verdict='PASS'), 0) AS indexed,"
            f" coalesce(sum(l.inspected_at IS NOT NULL AND coalesce(l.verdict, '')<>'PASS' AND {unknown_l}), 0)"
            " AS unknown, max(l.inspected_at) AS last_inspected_at FROM pages p LEFT JOIN url_inspection_latest l"
            " ON l.project_id=p.project_id AND l.url=p.url WHERE p.in_sitemap=1 AND p.state IN ('ok', 'new')"
            " GROUP BY p.project_id"):
        pid = r.pop("project_id")
        out[pid] = {**r, "source": "pcc"}
    crawled = {r["project_id"] for r in db.query("SELECT DISTINCT project_id FROM pages WHERE in_sitemap=1")}
    for r in db.query(
            "SELECT project_id, count(*) AS total, coalesce(sum(inspected_at IS NOT NULL), 0) AS inspected,"  # noqa: S608
            " coalesce(sum(verdict='PASS'), 0) AS indexed,"
            f" coalesce(sum(inspected_at IS NOT NULL AND coalesce(verdict, '')<>'PASS' AND {_UNKNOWN_SQL}), 0)"
            " AS unknown, max(inspected_at) AS last_inspected_at FROM url_inspection_latest"
            " WHERE legacy_in_sitemap=1 AND legacy_active=1 GROUP BY project_id"):
        pid = r.pop("project_id")
        if pid not in crawled:
            out[pid] = {**r, "source": "gsc-panel"}
    return out


def engine_reports(db: Database, pids: set[int], engines: list[str],
                   history: bool = True) -> dict[tuple[str, int], dict[str, Any]]:
    """Motorların kendi dizin sayıları (son kayıt + son 90 gün + 7 günlük değişim) — gsc-panel `_raporlar`."""
    if not engines or not pids:
        return {}
    marks = ",".join("?" * len(engines))
    rows: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for r in db.query("SELECT project_id, engine, date, in_index, excluded, extra_json, fetched_at"  # noqa: S608
                      f" FROM engine_index_stats WHERE engine IN ({marks}) ORDER BY date", tuple(engines)):
        if r["project_id"] in pids:
            rows[(r["engine"], r["project_id"])].append(r)
    out: dict[tuple[str, int], dict[str, Any]] = {}
    for key, rs in rows.items():
        hist = [{"date": r["date"], "in_index": r["in_index"], "excluded": r["excluded"]} for r in rs
                if r["in_index"] is not None][-90:]
        before = None
        if hist:
            limit = (date.fromisoformat(hist[-1]["date"]) - timedelta(days=7)).isoformat()
            before = next((h for h in reversed(hist) if h["date"] <= limit), None)
        latest = rs[-1]
        extras = [(r, json.loads(r["extra_json"] or "{}")) for r in rs]
        reasons_row = next(((r, x) for r, x in reversed(extras) if x.get("reasons")), None)
        extra = extras[-1][1]
        report_date = (reasons_row[1].get("report_date") or reasons_row[0]["date"]) if reasons_row else None
        out[key] = {
            "engine": key[0], "date": latest["date"], "fetched_at": latest["fetched_at"],
            "in_index": latest["in_index"], "excluded": latest["excluded"], "extra": extra,
            "source": extra.get("source") or "pcc",
            "reasons": reasons_row[1]["reasons"] if reasons_row else [],
            "report_date": report_date,
            "stale": _report_stale(report_date),
            "in_index_7": (latest["in_index"] - before["in_index"])
            if before and latest["in_index"] is not None else None,
            "excluded_7": (latest["excluded"] - before["excluded"])
            if before and latest["excluded"] is not None and before["excluded"] is not None else None,
            **({"history": hist} if history else {}),
        }
    return out


REPORT_STALE_DAYS = 3  # Faz 34: rapor tarihi bu süreden eskiyse "güncel değil" sayılır (kural 6)


def _report_stale(report_date: str | None) -> bool:
    if not report_date:
        return True
    try:
        age = (utcnow().date() - date.fromisoformat(report_date[:10])).days
    except ValueError:
        return True
    return age > REPORT_STALE_DAYS


def _public_report(report: dict[str, Any] | None) -> dict[str, Any] | None:
    return {k: v for k, v in report.items() if k not in ("history", "extra")} if report else None


def _statuses(db: Database) -> dict[tuple[str, str], dict[str, Any]]:
    return {(r["engine"], r["site"]): r for r in db.query(
        "SELECT engine, site, last_sync_at, last_error, account_no FROM engine_sites")}


def pages_with_impressions(db: Database, sm: dict[int, dict[str, str]]) -> dict[int, int]:
    """Son 28 günde gösterim alan sayfa sayısı (Google; gsc-panel `sayfa_sayisi`). Sayfa verisi yoksa yok."""
    out: dict[int, int] = {}
    for pid, m in sm.items():
        prop = m.get("google")
        if not prop:
            continue
        last = db.scalar("SELECT max(date) FROM gsc_page_daily WHERE project_id=? AND property=?", (pid, prop))
        if not last:
            continue
        start = (date.fromisoformat(last) - timedelta(days=27)).isoformat()
        out[pid] = int(db.scalar("SELECT count(DISTINCT page) FROM gsc_page_daily WHERE project_id=? AND property=?"
                                 " AND date>=? AND impressions>0", (pid, prop, start)) or 0)
    return out


# ==== uyarılar ==================================================================================================
def warnings_for(engine: str, cur: dict[str, Any], prev: dict[str, Any], sm: dict[str, Any] | None,
                 ix: dict[str, int] | None, report: dict[str, Any] | None, site_last: str | None, end: date,
                 last_error: str | None) -> list[tuple[str, str, str]]:
    """gsc-panel `uyarilar`: bir motordaki site için (seviye, 'motor:tür', metin)."""
    t = THRESHOLDS
    out: list[tuple[str, str, str]] = []
    pc = prev["clicks"]
    if pc >= t["min_clicks"]:
        d = (cur["clicks"] - pc) / pc * 100
        if d <= -t["clicks_critical_pct"]:
            out.append(("critical", "clicks_drop", f"Tıklamalar %{-d:.0f} düştü"))
        elif d <= -t["clicks_drop_pct"]:
            out.append(("serious", "clicks_drop", f"Tıklamalar %{-d:.0f} düştü"))
    pi = prev["impressions"]
    if pi >= t["min_impressions"]:
        d = (cur["impressions"] - pi) / pi * 100
        if d <= -t["impressions_drop_pct"]:
            out.append(("serious", "impressions_drop", f"Gösterimler %{-d:.0f} düştü"))
    # Gösterimler belirgin arttıysa ortalama, yeni sorgulardaki alt sıralar yüzünden düşer; bu gerileme değildir.
    if (cur["position"] and prev["position"] and cur["position"] - prev["position"] >= t["position_worse"]
            and cur["impressions"] <= prev["impressions"] * 1.2):
        out.append(("warning", "position", f"Ort. pozisyon {tr_dec(prev['position'])} → {tr_dec(cur['position'])}"))
    if site_last and (end - date.fromisoformat(site_last)).days >= t["no_data_days"]:
        out.append(("warning", "no_data", f"{(end - date.fromisoformat(site_last)).days} gündür gösterim yok"))
    if not sm or not sm["count"]:
        out.append(("warning", "sitemap_missing", "Sitemap gönderilmemiş"))
    else:
        if sm["errors"]:
            out.append(("critical", "sitemap_errors", f"Sitemap'te {tr_int(sm['errors'])} hata"))
        if sm["warnings"]:
            out.append(("warning", "sitemap_warnings", f"Sitemap'te {tr_int(sm['warnings'])} uyarı"))
        if sm["newest_days"] is None:
            out.append(("warning", "sitemap_stale", "Sitemap henüz okunmadı"))
        elif sm["newest_days"] >= t["sitemap_stale_days"]:
            out.append(("warning", "sitemap_stale", f"Sitemap {sm['newest_days']} gündür okunmadı"))
        extra = [f"{sm['stale']} eski" if sm["stale"] else "",
                 f"{sm['duplicate']} yinelenen" if sm["duplicate"] else ""]
        if any(extra):
            out.append(("warning", "sitemap_extra", f"{' ve '.join(x for x in extra if x)} sitemap kaydı"
                                                    f" {TOOL_TR[engine]}'dan kaldırılabilir"))
    if ix:
        if ix["dropped7"]:
            out.append(("serious", "index_drop", f"Son 7 günde {tr_int(ix['dropped7'])} sayfa indeksten çıktı"))
        if ix["inspected"] >= 20:
            outside = ix["inspected"] - ix["indexed"]
            ratio = outside / ix["inspected"] * 100
            if ratio >= t["not_indexed_pct"]:
                out.append(("warning", "index_ratio", f"Dizinde olmayan sayfa oranı %{ratio:.0f}"
                                                      f" ({tr_int(outside)}/{tr_int(ix['inspected'])} denetlenen)"))
    elif report and report.get("in_index") and report.get("in_index_7") is not None:
        # Bing/Yandex: motorun kendi dizin sayısı 7 günde belirgin azaldıysa.
        drop = -report["in_index_7"]
        if drop >= 5 and drop / (report["in_index"] + drop) * 100 >= 10:
            out.append(("serious", "index_drop", f"Dizindeki sayfa 7 günde {tr_int(drop)} azaldı"))
    if last_error:
        out.append(("warning", "sync_error", last_error))
    return [(level, f"{engine}:{code}", text) for level, code, text in out]


def _warning_list(per_engine: dict[str, list[tuple[str, str, str]]], prefixed: bool) -> list[dict[str, Any]]:
    out = [{"level": level, "code": code, "engine": e, "text": f"{ENGINE_TR[e]}: {text}" if prefixed else text}
           for e, items in per_engine.items() for level, code, text in items]
    out.sort(key=lambda w: -LEVEL_RANK[w["level"]])
    return out


# ==== özet ======================================================================================================
def _site_summaries(svc: Services, projects: dict[int, dict[str, Any]], sm: dict[int, dict[str, str]],
                    engines: list[str], data: Daily, win: Window, only: int | None = None) -> list[dict[str, Any]]:
    db = svc.db
    b, e, ob, _oe = win
    n = (e - b).days + 1
    dates, pdates = _days(b, n), _days(ob, n)
    last_d, prev_d = e.isoformat(), (e - timedelta(days=1)).isoformat()
    pids = [pid for pid in sm if only is None or pid == only]
    analysis = {k: sitemap_analysis(v) for k, v in _sitemap_rows(db, pids).items()}
    ix = inspection_counts(db) if "google" in engines else {}
    site_pages = sitemap_page_counts(db)
    reports = engine_reports(db, set(pids), engines, history=False)
    status = _statuses(db)
    pages = pages_with_impressions(db, {pid: sm[pid] for pid in pids})
    prefixed = len(engines) > 1
    out = []
    for pid in pids:
        m = sm[pid]
        mlist = [g for g in engines if g in m]
        site = data.get(pid, {})
        per_engine: dict[str, dict[str, Any]] = {}
        per_engine_warnings: dict[str, list[tuple[str, str, str]]] = {}
        for g in mlist:
            st = status.get((g, m[g]), {})
            report = reports.get((g, pid))
            an = analysis.get((g, pid))
            last_data = _last_with_impressions(site.get(g, {}))
            ecur, eprev = _agg(_values(site, [g], dates)), _agg(_values(site, [g], pdates))
            per_engine[g] = {
                "site_id": m[g], "current": ecur, "previous": eprev, "last_day": _last_day(site, [g], last_d, prev_d),
                "series": _series(site, [g], dates, 0), "last_date": last_data,
                "last_sync_at": st.get("last_sync_at"), "last_error": st.get("last_error"),
                "pages_with_impressions": pages.get(pid) if g == "google" else None,
                "sitemap": _public_sitemap(an), "report": report,
            }
            per_engine_warnings[g] = warnings_for(g, ecur, eprev, an, ix.get(pid) if g == "google" else None, report,
                                                  last_data, e, st.get("last_error"))
        cur, prev = _agg(_values(site, mlist, dates)), _agg(_values(site, mlist, pdates))
        ld = _last_day(site, mlist, last_d, prev_d)
        peak_clicks, peak_imps = _site_peaks(site, mlist)
        main = "google" if "google" in mlist else mlist[0]
        prop = m.get("google")
        p = projects[pid]
        out.append({
            "project_id": pid, "name": p["name"], "domain": p["primary_domain"], "property": prop,
            "kind": ("domain" if prop.startswith("sc-domain:") else "prefix") if prop else "engine",
            "engines": per_engine, "current": cur, "previous": prev,
            "series": _series(site, mlist, dates, 0), "impressions_series": _series(site, mlist, dates, 1),
            "last_day": {"date": last_d, **ld,
                         "record_clicks": bool(ld["clicks"]) and ld["clicks"] >= peak_clicks,
                         "record_impressions": bool(ld["impressions"]) and ld["impressions"] >= peak_imps},
            "pages_with_impressions": per_engine[main]["pages_with_impressions"],
            "sitemap": per_engine[main]["sitemap"],
            "index": ix.get(pid) if "google" in mlist else None,
            "site_pages": site_pages.get(pid),
            "last_sync_at": max((x["last_sync_at"] for x in per_engine.values() if x["last_sync_at"]), default=None),
            "warnings": _warning_list(per_engine_warnings, prefixed),
            "account_no": status.get(("google", prop), {}).get("account_no") if prop else None,
        })
    out.sort(key=lambda r: tr_sort_key(r["name"]))
    return out


def _engine_info(sm: dict[int, dict[str, str]], lasts: dict[str, str], engines: list[str]) -> dict[str, Any]:
    common = _common_last(lasts)
    return {e: {"name": ENGINE_TR[e], "last_date": lasts.get(e), "sites": sum(1 for m in sm.values() if e in m),
                "behind": bool(lasts.get(e) and common and lasts[e] < common)} for e in engines}


def _common(svc: Services, engine: str, selected: list[str], available: list[str], sm: dict[int, dict[str, str]],
            lasts: dict[str, str]) -> dict[str, Any]:
    status = _statuses(svc.db)
    syncs = [st["last_sync_at"] for pid, m in sm.items() for e, s in m.items()
             if (st := status.get((e, s))) and st["last_sync_at"]]
    return {
        "engine": engine, "engines": selected, "available_engines": available,
        "engine_info": _engine_info(sm, lasts, selected),
        "last_sync_at": max(syncs, default=None),
        "last_inspection_at": svc.db.scalar("SELECT max(inspected_at) FROM url_inspection_latest"),
        "google_account": int(svc.settings.get("gsc.account_index")),
    }


def overview(svc: Services, days: int = 28, engine: str = "all") -> dict[str, Any]:
    """Bütün sitelerin özeti (gsc-panel `ozet`): toplam kutusu, KPI'lar, site tablosu, uyarılar."""
    selected, available, sm, projects = _selection(svc, engine)
    data = _load_daily(svc.db, sm, selected)
    lasts = _engine_lasts(data, selected)
    win = _window(days, lasts)
    common = _common(svc, engine, selected, available, sm, lasts)
    if win is None:
        return {"empty": True, **common, "site_count": len(sm)}
    sites = _site_summaries(svc, projects, sm, selected, data, win)
    b, e, _ob, _oe = win
    dates = _days(b, (e - b).days + 1)

    def sum_series(seqs: list[list[int]]) -> list[int]:
        return [sum(x) for x in zip(*seqs, strict=True)] if seqs else [0] * len(dates)

    per_day: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for pid in sm:
        for rows in data.get(pid, {}).values():
            for d, (c, i, _p) in rows.items():
                per_day[d][0] += c
                per_day[d][1] += i
    peak_clicks, peak_imps = _peaks(per_day)
    last_day = {k: sum(s["last_day"][k] for s in sites) for k in ("clicks", "impressions", "prev_clicks",
                                                                     "prev_impressions")}
    engine_totals = {}
    for g in selected:
        mo = [s["engines"][g] for s in sites if g in s["engines"]]
        if mo:
            engine_totals[g] = {"current": _sum_aggs([x["current"] for x in mo]),
                                "previous": _sum_aggs([x["previous"] for x in mo]),
                                "series": sum_series([x["series"] for x in mo])}
    return {
        "empty": False, **common, "window": _window_json(win), "dates": dates,
        "total": {
            "current": _sum_aggs([s["current"] for s in sites]),
            "previous": _sum_aggs([s["previous"] for s in sites]),
            "series": sum_series([s["series"] for s in sites]),
            "impressions_series": sum_series([s["impressions_series"] for s in sites]),
            "engines": engine_totals,
            "last_day": {"date": e.isoformat(), **last_day,
                         "record_clicks": bool(last_day["clicks"]) and last_day["clicks"] >= peak_clicks,
                         "record_impressions": bool(last_day["impressions"]) and last_day["impressions"] >= peak_imps},
        },
        "sites": sites, "site_count": len(sites),
    }


# ==== site ayrıntısı ============================================================================================
def _google_index(svc: Services, project_id: int, prop: str, summary: dict[str, int] | None,
                  report: dict[str, Any] | None) -> dict[str, Any]:
    db = svc.db
    distribution = db.query(
        "SELECT coverage_state AS coverage, verdict, count(*) AS n FROM url_inspection_latest WHERE project_id=?"
        " AND legacy_active=1 GROUP BY 1, 2 ORDER BY n DESC", (project_id,))
    not_indexed = db.query(
        "SELECT url, coverage_state, verdict, last_crawl_time, inspected_at, dropped_at, robots_state,"
        " page_fetch_state, google_canonical, user_canonical, legacy_in_sitemap, source FROM url_inspection_latest"
        " WHERE project_id=? AND legacy_active=1 AND inspected_at IS NOT NULL AND coalesce(verdict, '')<>'PASS'"
        " ORDER BY dropped_at IS NULL, dropped_at DESC, coverage_state, url LIMIT 1000", (project_id,))
    history = list(reversed(db.query(
        "SELECT date, indexed, inspected, total, source FROM gsc_index_history WHERE project_id=? ORDER BY date DESC"
        " LIMIT 120", (project_id,))))
    return {
        "summary": summary, "distribution": distribution, "not_indexed": not_indexed, "history": history,
        "report": report, "daily_limit": int(svc.settings.get("indexing.inspect_daily_limit")),
        "today_inspected": int(db.scalar("SELECT count FROM gsc_inspection_quota_daily WHERE property=? AND"
                                         " pacific_date=?", (prop, pacific_date())) or 0),
        "last_inspected_at": db.scalar("SELECT max(inspected_at) FROM url_inspection_latest WHERE project_id=?",
                                       (project_id,)),
    }


def site_detail(svc: Services, project_id: int, days: int = 28, engine: str = "all",
                compare: str = "prev") -> dict[str, Any]:
    """Tek site (gsc-panel `site_detay`): günlük seriler (önceki dönemle), motorlar, sitemap'ler, dizin.
    `compare="yoy"`: karşılaştırma geçen yılın aynı haftaları; `coverage` hangi motorun o günlerde verisi olduğunu
    söyler (verisi olmayan gün 0 sayılmaz, arayüz "ölçülmedi" der — kural 6)."""
    check_compare(compare)
    selected, available, sm, projects = _selection(svc, engine)
    if project_id not in projects:
        raise PanelError("Proje bulunamadı ya da arşivlenmiş")
    data = _load_daily(svc.db, sm, selected)
    lasts = _engine_lasts(data, selected)
    win = _window(days, lasts, compare)
    base = {"project_id": project_id, "name": projects[project_id]["name"], "compare": compare,
            "domain": projects[project_id]["primary_domain"], **_common(svc, engine, selected, available, sm, lasts)}
    if win is None or project_id not in sm:
        return {"empty": True, **base}
    b, e, ob, _oe = win
    n = (e - b).days + 1
    dates, pdates = _days(b, n), _days(ob, n)
    m = sm[project_id]
    mlist = [g for g in selected if g in m]
    site = data.get(project_id, {})
    summary = _site_summaries(svc, projects, sm, selected, data, win, only=project_id)[0]
    sitemaps = []
    for (g, _pid), rows in _sitemap_rows(svc.db, [project_id]).items():
        if g not in mlist:
            continue
        an = sitemap_analysis(rows)
        for r in rows:
            sitemaps.append({**r, "class": (an or {}).get("classes", {}).get(r["path"], "main")})
    reports = engine_reports(svc.db, {project_id}, mlist)
    prop = m.get("google")
    coverage = {g: {"days": n, "current": sum(1 for d in dates if d in site.get(g, {})),
                    "previous": sum(1 for d in pdates if d in site.get(g, {}))} for g in mlist}
    return {
        "empty": False, **base, "property": prop, "site_ids": m, "window": _window_json(win), "coverage": coverage,
        "daily": {
            "dates": dates, "prev_dates": pdates,
            "current": {f: _daily_field(site, mlist, dates, f) for f in _FIELDS},
            "previous": {f: _daily_field(site, mlist, pdates, f) for f in _FIELDS},
            "engines": {g: {f: _daily_field(site, [g], dates, f) for f in ("clicks", "impressions")} for g in mlist},
            "prev_engines": {g: {f: _daily_field(site, [g], pdates, f) for f in ("clicks", "impressions")}
                             for g in mlist},
        },
        "summary": summary,
        "sitemaps": sitemaps,
        "engine_index": {g: reports.get((g, project_id)) or {"engine": g} for g in mlist},
        "index": _google_index(svc, project_id, prop, summary["index"], reports.get(("google", project_id)))
        if prop and "google" in mlist else None,
        "opportunities": svc.gsc.list_opportunities(project_id, limit=20) if prop else [],
        "sitemap_submissions": svc.gsc.list_sitemap_submissions(project_id)[:10],
        "account_no": summary["account_no"],
    }


# ==== kırılımlar (canlı + 6 saat önbellek) =======================================================================
def _cache_get(db: Database, key: str) -> Any:
    row = db.one("SELECT value_json, fetched_at FROM gsc_breakdown_cache WHERE key=?", (key,))
    if row and parse_iso(row["fetched_at"]) > utcnow() - timedelta(seconds=CACHE_SECONDS):
        return json.loads(row["value_json"])
    return None


def _cache_put(db: Database, key: str, value: Any) -> None:
    with db.tx() as c:
        c.execute("INSERT INTO gsc_breakdown_cache(key, value_json, fetched_at) VALUES (?, ?, ?) ON CONFLICT(key)"
                  " DO UPDATE SET value_json=excluded.value_json, fetched_at=excluded.fetched_at",
                  (key, json.dumps(value, ensure_ascii=False), now_iso()))
        c.execute("DELETE FROM gsc_breakdown_cache WHERE fetched_at < ?", (iso(utcnow() - timedelta(days=2)),))


def _google_breakdown(svc: Services, prop: str, dim: str, start: date, end: date) -> dict[str, dict[str, Any]]:
    rows = svc.gsc.client.analytics(prop, start.isoformat(), end.isoformat(), [dim], row_limit=BREAKDOWN_ROWS)
    return {str(r[dim]): {"clicks": int(r.get("clicks") or 0), "impressions": int(r.get("impressions") or 0),
                          "position": float(r["position"]) if r.get("position") else None}
            for r in rows if r.get(dim)}


def _bing_weekly(svc: Services, site: str, dim: str) -> list[dict[str, Any]]:
    """Bing'in haftalık sorgu/sayfa satırları (her satır tarihiyle biten bir hafta), 6 saat önbellekli. Anahtarda
    Bing'in son günlük veri tarihi de vardır: yeni gün gelince (motor eşitlemesi) önbellek beklemeden yenilenir."""
    last = svc.db.scalar("SELECT max(date) FROM engine_traffic_daily WHERE engine='bing' AND site=?", (site,))
    key = f"bing:{dim}:{site}:{last or '-'}"
    cached = _cache_get(svc.db, key)
    if cached is not None:
        return list(cached)
    with svc.indexing.bing_client_for(site) as b:
        raw = b.query_stats(site) if dim == "query" else b.page_stats(site)
    rows = [{"date": iso_date(r.get("Date")), "key": r.get("Query"), "clicks": int(r.get("Clicks") or 0),
             "impressions": int(r.get("Impressions") or 0), "position": r.get("AvgImpressionPosition")}
            for r in raw]
    rows = [r for r in rows if r["date"] and r["key"]]
    _cache_put(svc.db, key, rows)
    return rows


def _bing_breakdown(svc: Services, site: str, dim: str, start: date, end: date) -> dict[str, dict[str, Any]]:
    """Dönemle en az 4 günü örtüşen haftalar toplanır (gsc-panel `bing.kirilim`); tek gün için kırılım yok."""
    if (end - start).days + 1 < 7:
        raise Unsupported("Bing sorgu ve sayfa verisini haftalık verir; tek gün için kırılım yok.")
    totals: dict[str, dict[str, Any]] = {}
    for r in _bing_weekly(svc, site, dim):
        week_end = date.fromisoformat(r["date"])
        overlap = (min(end, week_end) - max(start, week_end - timedelta(days=6))).days + 1
        if overlap < 4:
            continue
        s = totals.setdefault(r["key"], {"clicks": 0, "impressions": 0, "_pw": 0.0, "_pi": 0})
        s["clicks"] += r["clicks"]
        s["impressions"] += r["impressions"]
        pos = r["position"]
        if pos is not None and pos > 0 and r["impressions"]:
            s["_pw"] += float(pos) * r["impressions"]
            s["_pi"] += r["impressions"]
    return {k: {"clicks": s["clicks"], "impressions": s["impressions"],
                "position": s["_pw"] / s["_pi"] if s["_pi"] else None} for k, s in totals.items()}


def _breakdowns(svc: Services, ids: dict[str, str], dim: str,
                periods: list[tuple[date, date]], compare: str = "prev",
                ) -> tuple[list[dict[str, dict[str, dict[str, Any]]]], list[str], dict[str, str]]:
    """Her motordan dönemlerin kırılımı: (parçalar[dönem][motor], hatalar, desteklenmeyen)."""
    parts: list[dict[str, dict[str, dict[str, Any]]]] = [{} for _ in periods]
    errors: list[str] = []
    unsupported: dict[str, str] = {}
    for engine, site in ids.items():
        try:
            for i, (start, end) in enumerate(periods):
                if engine == "bing" and compare == "yoy":
                    raise Unsupported("Bing sorgu ve sayfa verisini yalnız son aylar için verir; geçen yılla "
                                      "karşılaştırılamaz.")
                if engine == "google":
                    parts[i][engine] = _google_breakdown(svc, site, dim, start, end)
                elif engine == "bing":
                    parts[i][engine] = _bing_breakdown(svc, site, dim, start, end)
                else:
                    raise Unsupported("Yandex sorgu/sayfa kırılımı bu sürümde okunmuyor.")
        except Unsupported as exc:
            unsupported[engine] = str(exc)
            for p in parts:
                p.pop(engine, None)
        except (GscError, BingError, ValueError) as exc:
            errors.append(f"{ENGINE_TR[engine]}: {exc}")
            for p in parts:
                p.pop(engine, None)
    return parts, errors, unsupported


def _merge(parts: dict[str, dict[str, dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    """{motor: {anahtar: satır}} → {anahtar: {clicks, impressions, position, engines}} (pozisyon ağırlıklı)."""
    out: dict[str, dict[str, Any]] = {}
    for engine, rows in parts.items():
        for k, r in rows.items():
            s = out.setdefault(k, {"clicks": 0, "impressions": 0, "_pw": 0.0, "_pi": 0, "engines": {}})
            s["clicks"] += r["clicks"] or 0
            s["impressions"] += r["impressions"] or 0
            if r.get("position") is not None:
                s["_pw"] += r["position"] * (r["impressions"] or 0)
                s["_pi"] += r["impressions"] or 0
            s["engines"][engine] = r["clicks"] or 0
    for s in out.values():
        pi = s.pop("_pi")
        pw = s.pop("_pw")
        s["position"] = pw / pi if pi else None
    return out


def _breakdown_ids(svc: Services, project_id: int, engine: str) -> tuple[dict[str, str], Window | None]:
    selected, _available, sm, projects = _selection(svc, engine)
    if project_id not in projects:
        raise PanelError("Proje bulunamadı ya da arşivlenmiş")
    data = _load_daily(svc.db, sm, selected)
    return sm.get(project_id, {}), _window_days_holder(data, selected)


def _window_days_holder(data: Daily, selected: list[str]) -> Window | None:
    # _breakdown_ids yalnız son günü bilmek ister; pencere uzunluğu çağıranda uygulanır (bkz. top/changes).
    last = _common_last(_engine_lasts(data, selected))
    if last is None:
        return None
    e = date.fromisoformat(last)
    return e, e, e, e


def _period(win: Window | None, days: int, compare: str = "prev") -> Window | None:
    if win is None:
        return None
    return _span(win[1], days, compare)


def _ids_key(ids: dict[str, str]) -> str:
    return ",".join(f"{k}={v}" for k, v in sorted(ids.items()))


def top(svc: Services, project_id: int, dimension: str = "query", days: int = 28,
        engine: str = "all", compare: str = "prev") -> dict[str, Any]:
    """En çok tıklanan 100 sorgu/sayfa, önceki dönemin tıklaması ve pozisyonuyla (gsc-panel `_en_iyiler`)."""
    if dimension not in DIMENSIONS:
        raise PanelError("Geçersiz kırılım")
    check_compare(compare)
    ids, last = _breakdown_ids(svc, project_id, engine)
    win = _period(last, days, compare)
    if win is None or not ids:
        return {"empty": True, "dimension": dimension}
    b, e, ob, oe = win
    key = f"top:{project_id}:{dimension}:{_ids_key(ids)}:{b}:{e}" + (f":{ob}" if compare != "prev" else "")
    cached = _cache_get(svc.db, key)
    if cached is not None:
        return dict(cached)
    (cur, prev), errors, unsupported = _breakdowns(svc, ids, dimension, [(b, e), (ob, oe)], compare)
    cur_m, prev_m = _merge(cur), _merge(prev)
    items = []
    for k, r in sorted(cur_m.items(), key=lambda x: -x[1]["clicks"])[:TOP_ITEMS]:
        o = prev_m.get(k, {})
        items.append({"key": k, "clicks": r["clicks"], "impressions": r["impressions"],
                      "ctr": r["clicks"] / r["impressions"] if r["impressions"] else None, "position": r["position"],
                      "prev_clicks": o.get("clicks", 0), "prev_position": o.get("position"), "engines": r["engines"]})
    value = {"empty": False, "dimension": dimension, "window": _window_json(win), "items": items,
             "error": " · ".join(errors) or None, "unsupported": unsupported, "fetched_at": now_iso()}
    if not errors:
        _cache_put(svc.db, key, value)
    return value


def _change_list(rows: list[dict[str, Any]], metric: str, n: int) -> dict[str, Any]:
    differ = [r for r in rows if r[metric] != r[f"prev_{metric}"]]
    differ.sort(key=lambda r: r[metric] - r[f"prev_{metric}"])
    return {
        "down": [r for r in differ[:n] if r[metric] < r[f"prev_{metric}"]],
        "up": [r for r in reversed(differ[-n:]) if r[metric] > r[f"prev_{metric}"]],
        # Kırılımın toplamı site toplamına eşit çıkmaz: Google nadir sorguları gizler (anonim).
        "breakdown_current": sum(r[metric] for r in rows),
        "breakdown_previous": sum(r[f"prev_{metric}"] for r in rows),
    }


def changes(svc: Services, project_id: int, dimension: str = "query", scope: str = "period", days: int = 28,
            engine: str = "all", compare: str = "prev") -> dict[str, Any]:
    """"Değişim nereden geldi?" (gsc-panel `degisim_kaynagi`): iki dönemin TÜM satırları birleştirilir — yalnız
    en çok tıklananlar değil; yoksa sıfırdan beliren ya da tamamen kaybolan sorgular görünmezdi.
    scope: 'day' (son veri günü / bir önceki gün) | 'period' (seçili dönem / öncesi)."""
    if dimension not in DIMENSIONS:
        raise PanelError("Geçersiz kırılım")
    if scope not in SCOPES:
        raise PanelError("Geçersiz kapsam")
    check_compare(compare)
    ids, last = _breakdown_ids(svc, project_id, engine)
    win = _period(last, days, compare)
    if win is None or not ids:
        return {"empty": True, "dimension": dimension, "scope": scope}
    b, e, ob, oe = win
    if scope == "day":
        b = e
        ob = oe = e - timedelta(days=YOY_DAYS if compare == "yoy" else 1)
    window = {"start": b.isoformat(), "end": e.isoformat(), "prev_start": ob.isoformat(), "prev_end": oe.isoformat()}
    key = f"changes:{project_id}:{_ids_key(ids)}:{dimension}:{b}:{e}:{ob}:{oe}:{CHANGE_ITEMS}"
    value = _cache_get(svc.db, key)
    if value is None:
        (cur, prev), errors, unsupported = _breakdowns(svc, ids, dimension, [(b, e), (ob, oe)], compare)
        engines_used = sorted(cur)
        truncated = any(len(x) >= 200_000 for x in (*cur.values(), *prev.values()))
        cur_m, prev_m = _merge(cur), _merge(prev)
        rows = []
        for k in cur_m.keys() | prev_m.keys():
            y, o = cur_m.get(k), prev_m.get(k)
            rows.append({"key": k, "clicks": y["clicks"] if y else 0, "prev_clicks": o["clicks"] if o else 0,
                         "impressions": y["impressions"] if y else 0, "prev_impressions": o["impressions"] if o else 0,
                         "position": y["position"] if y else None, "prev_position": o["position"] if o else None})
        value = {
            "metrics": {mt: _change_list(rows, mt, CHANGE_ITEMS) for mt in ("clicks", "impressions")}
            if engines_used else None,
            "row_counts": {"current": len(cur_m), "previous": len(prev_m), "total": len(rows)},
            "truncated": truncated, "error": " · ".join(errors) or None, "unsupported": unsupported,
            "engines": engines_used, "fetched_at": now_iso(),
        }
        if not errors:
            _cache_put(svc.db, key, value)
    # Site toplamı yalnız kırılımı alınabilen motorlardan (karşılaştırma adil olsun).
    used = [g for g in value["engines"] if g in ids]
    sm = {project_id: {g: ids[g] for g in used}}
    site = _load_daily(svc.db, sm, used).get(project_id, {})
    totals = {}
    for name, (start, end) in {"current": (b, e), "previous": (ob, oe)}.items():
        agg = _agg(_values(site, used, _days(start, (end - start).days + 1)))
        totals[name] = {"clicks": agg["clicks"], "impressions": agg["impressions"]}
    return {"empty": False, "dimension": dimension, "scope": scope, "window": window, **value, "site_total": totals}


# ==== Faz 88: yamyamlık ve sayfa grupları ========================================================================
def cannibalization(svc: Services, project_id: int, days: int = 28) -> dict[str, Any]:
    """Aynı sorguda gösterim alan birden çok sayfa (yalnız Google: sayfa×sorgu kırılımını yalnız o verir).
    Canlı istenir (6 saat önbellek). `#bölüm` ve www'lu/www'suz adres aynı sayfa sayılır; sayfa en az
    `CANNIBAL_MIN_PAGE_IMPRESSIONS` gösterim ve sorgunun gösterimlerinden en az `CANNIBAL_MIN_SHARE` pay almalı."""
    ids, last = _breakdown_ids(svc, project_id, "google")
    prop = ids.get("google")
    win = _period(last, days)
    if win is None or not prop:
        return {"empty": True, "reason": "no_data" if prop else "no_google"}
    b, e, _ob, _oe = win
    key = f"cannibal:{project_id}:{prop}:{b}:{e}:{CANNIBAL_ITEMS}"
    cached = _cache_get(svc.db, key)
    if cached is not None:
        return dict(cached)
    window = {"start": b.isoformat(), "end": e.isoformat()}
    try:
        rows = svc.gsc.client.analytics(prop, b.isoformat(), e.isoformat(), ["query", "page"],
                                        row_limit=BREAKDOWN_ROWS)
    except (GscError, ValueError) as exc:
        return {"empty": False, "window": window, "items": [], "query_count": 0, "truncated": False,
                "error": f"Google: {exc}", "fetched_at": now_iso()}
    by_query: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        q, page = r.get("query"), r.get("page")
        if not q or not page:
            continue
        url = normalize(str(page))
        s = by_query[str(q)].setdefault(_host_free(url), {"page": url, "clicks": 0, "impressions": 0, "_pw": 0.0})
        imps = int(r.get("impressions") or 0)
        s["clicks"] += int(r.get("clicks") or 0)
        s["impressions"] += imps
        if r.get("position"):
            s["_pw"] += float(r["position"]) * imps
    items = []
    for q, pages in by_query.items():
        kept = [p for p in pages.values() if p["impressions"] >= CANNIBAL_MIN_PAGE_IMPRESSIONS]
        base = sum(p["impressions"] for p in kept)
        kept = [p for p in kept if p["impressions"] >= base * CANNIBAL_MIN_SHARE]
        if len(kept) < 2:
            continue
        total_i = sum(p["impressions"] for p in kept)
        out = [{"page": p["page"], "clicks": p["clicks"], "impressions": p["impressions"],
                "position": p["_pw"] / p["impressions"] if p["_pw"] else None, "share": p["impressions"] / total_i}
               for p in sorted(kept, key=lambda x: (-x["impressions"], -x["clicks"], x["page"]))]
        items.append({"query": q, "clicks": sum(p["clicks"] for p in kept), "impressions": total_i,
                      "page_count": len(out), "top_share": out[0]["share"], "pages": out})
    items.sort(key=lambda x: (-x["impressions"], -x["clicks"], x["query"]))
    value = {"empty": False, "window": window, "query_count": len(items), "items": items[:CANNIBAL_ITEMS],
             # Search Console tek istekte en çok 25.000 satır verir; daha büyük sitede liste eksik olabilir.
             "truncated": len(rows) >= BREAKDOWN_ROWS, "error": None, "fetched_at": now_iso()}
    _cache_put(svc.db, key, value)
    return value


_LOCALE_SEG = re.compile(r"[a-z]{2}(?:-[a-z]{2})?")


def page_group(url: str) -> tuple[str, str]:
    """Adresin URL deseni grubu: (tür, yol). Tür `home` (ana sayfa), `root` (tek seviyeli sayfalar, ör. /hakkimizda)
    ya da `folder` (ilk klasör, ör. /blog/). Baştaki dil öneki (/en, /ar) grubun parçasıdır."""
    segs = [x for x in unquote(urlsplit(url).path).split("/") if x]
    prefix = ""
    if segs and _LOCALE_SEG.fullmatch(segs[0].lower()):
        prefix, segs = f"/{segs[0].lower()}", segs[1:]
    if not segs:
        return "home", prefix + "/"
    if len(segs) == 1:
        return "root", prefix + "/"
    return "folder", f"{prefix}/{segs[0]}/"


def page_groups(svc: Services, project_id: int, days: int = 28, engine: str = "all",
                compare: str = "prev") -> dict[str, Any]:
    """Sayfa kırılımının URL desenine göre toplamı (iki dönem). Kırılım toplamı site toplamına eşit çıkmaz
    (Google sayfa bazında farklı sayar); pozisyon gösterim ağırlıklıdır."""
    check_compare(compare)
    ids, last = _breakdown_ids(svc, project_id, engine)
    win = _period(last, days, compare)
    if win is None or not ids:
        return {"empty": True}
    b, e, ob, oe = win
    key = f"groups:{project_id}:{_ids_key(ids)}:{b}:{e}:{ob}"
    cached = _cache_get(svc.db, key)
    if cached is not None:
        return dict(cached)
    (cur, prev), errors, unsupported = _breakdowns(svc, ids, "page", [(b, e), (ob, oe)], compare)
    groups: dict[tuple[str, str], dict[str, Any]] = {}

    def add(rows: dict[str, dict[str, Any]], pre: str) -> None:
        for url, r in rows.items():
            g = groups.setdefault(page_group(url), {"clicks": 0, "impressions": 0, "_pw": 0.0, "_pi": 0,
                                                    "prev_clicks": 0, "prev_impressions": 0, "pages": set()})
            g[f"{pre}clicks"] += r["clicks"]
            g[f"{pre}impressions"] += r["impressions"]
            if not pre:
                g["pages"].add(url.split("#", 1)[0])
                if r.get("position") is not None:
                    g["_pw"] += r["position"] * r["impressions"]
                    g["_pi"] += r["impressions"]

    add(_merge(cur), "")
    add(_merge(prev), "prev_")
    items = [{"kind": k, "path": path, "clicks": g["clicks"], "impressions": g["impressions"],
              "ctr": g["clicks"] / g["impressions"] if g["impressions"] else None,
              "position": g["_pw"] / g["_pi"] if g["_pi"] else None, "pages": len(g["pages"]),
              "prev_clicks": g["prev_clicks"], "prev_impressions": g["prev_impressions"]}
             for (k, path), g in groups.items()]
    items.sort(key=lambda x: (-x["clicks"], -x["impressions"], x["path"], x["kind"]))
    value = {"empty": False, "compare": compare, "window": _window_json(win), "engines": sorted(cur),
             "group_count": len(items), "items": items[:GROUP_ITEMS], "error": " · ".join(errors) or None,
             "unsupported": unsupported, "fetched_at": now_iso()}
    if not errors:
        _cache_put(svc.db, key, value)
    return value


# ==== dizin özeti (Dizin sekmesi) ================================================================================
def index_overview(svc: Services, engine: str = "all") -> dict[str, Any]:
    """Görünen siteler için motorların dizin sayıları + Google URL Denetimi tahmini (gsc-panel `dizin_ozeti`)."""
    selected, _available, sm, projects = _selection(svc, engine)
    db = svc.db
    pids = list(sm)
    counts = inspection_counts(db)
    site_pages = sitemap_page_counts(db)
    reasons: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in db.query("SELECT project_id, coverage_state AS coverage, count(*) AS n FROM url_inspection_latest"
                      " WHERE legacy_active=1 AND inspected_at IS NOT NULL AND coalesce(verdict, '')<>'PASS'"
                      " GROUP BY 1, 2 ORDER BY n DESC"):
        reasons[r["project_id"]].append({"coverage": r["coverage"], "n": r["n"]})
    reports = engine_reports(db, set(pids), selected, history=False)
    limit = int(svc.settings.get("indexing.inspect_daily_limit"))
    today = pacific_date()
    zero = {"total": 0, "inspected": 0, "indexed": 0, "added7": 0, "dropped7": 0, "unknown": 0,
            "last_inspected_at": None}
    items = []
    for pid in pids:
        m = sm[pid]
        google = "google" in m
        s = counts.get(pid, zero) if google else zero
        pending = s["total"] - s["inspected"]
        items.append({
            "project_id": pid, "name": projects[pid]["name"], "domain": projects[pid]["primary_domain"],
            "engines": [g for g in selected if g in m], "site_ids": m,
            "total": s["total"], "inspected": s["inspected"], "indexed": s["indexed"],
            "not_indexed": s["inspected"] - s["indexed"] - s["unknown"], "unknown": s["unknown"],
            "pending": pending, "added7": s["added7"], "dropped7": s["dropped7"],
            "last_inspected_at": s["last_inspected_at"],
            # Faz 55: resmî sayı (sitemap'teki sayfalar · URL Denetimi); yoksa None (sıfır değil, kural 6).
            "site_pages": site_pages.get(pid) if google else None,
            "reasons": [r for r in reasons[pid] if not is_unknown(r["coverage"])][:5] if google else [],
            "today_inspected": int(db.scalar("SELECT count FROM gsc_inspection_quota_daily WHERE property=? AND"
                                             " pacific_date=?", (m["google"], today)) or 0) if google else 0,
            "days_left": math.ceil(pending / limit) if pending and limit else 0,
            "reports": {g: reports[(g, pid)] for g in selected if (g, pid) in reports},
        })
    items.sort(key=lambda x: (-max([x["total"], *((r["in_index"] or 0) for r in x["reports"].values())]),
                              tr_sort_key(x["name"])))
    keys = ("total", "inspected", "indexed", "not_indexed", "unknown", "pending", "added7", "dropped7")
    engine_totals = {}
    for g in selected:
        read = [x["reports"][g] for x in items if g in x["reports"] and x["reports"][g]["in_index"] is not None]
        if not read:
            continue
        t: dict[str, Any] = {
            "in_index": sum(r["in_index"] for r in read),
            "excluded": sum(r["excluded"] for r in read if r["excluded"] is not None)
            if any(r["excluded"] is not None for r in read) else None,
            "read": len(read), "sites": sum(1 for x in items if g in x["engines"]),
            # Faz 55: "son okuma" — en yeni okuma anı ve en eski veri günü (siteler farklı günlerde okunabilir).
            "last_read_at": max((r["fetched_at"] for r in read if r.get("fetched_at")), default=None),
            "oldest_date": min((r["report_date"] or r["date"] for r in read), default=None),
        }
        for k in ("in_index_7", "excluded_7"):
            vals = [r[k] for r in read if r[k] is not None]
            t[k] = sum(vals) if vals else None
        engine_totals[g] = t
    totals: dict[str, Any] = {k: sum(x[k] for x in items) for k in keys}
    totals["last_inspected_at"] = max((x["last_inspected_at"] for x in items if x["last_inspected_at"]), default=None)
    return {"engine": engine, "engines": selected, "sites": items,
            "totals": totals, "sitemap_totals": _sitemap_totals(items), "engine_totals": engine_totals,
            "daily_limit": limit, "google_account": int(svc.settings.get("gsc.account_index")),
            "submit": submit_status(svc)}


def _sitemap_totals(items: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Faz 55: resmî dizin sayısının (sitemap'teki sayfalar · URL Denetimi) siteler toplamı; hiçbir sitede sitemap
    sayısı yoksa None (sıfır gösterilmez, kural 6)."""
    rows = [x["site_pages"] for x in items if x.get("site_pages")]
    if not rows:
        return None
    out: dict[str, Any] = {k: sum(int(r[k] or 0) for r in rows) for k in ("total", "inspected", "indexed", "unknown")}
    out["sites"] = len(rows)
    out["last_inspected_at"] = max((r["last_inspected_at"] for r in rows if r.get("last_inspected_at")), default=None)
    return out


def submit_status(svc: Services) -> dict[str, Any]:
    """"Eksik sayfaları dizine ekle" kutusu: motor başına bugünkü hak, bekleyen aday ve son çalışma."""
    db = svc.db
    idx = svc.indexing
    quota = idx.google_quota()
    google_pending = None
    projects = [p for p in idx._projects() if idx.property_for(p["id"])]
    if projects:
        google_pending = sum(len(idx.google_candidates(p["id"], 500)) for p in projects)
    last = {r["engine"]: r for r in db.query(
        "SELECT b.engine, b.id, b.status, b.created_at, b.finished_at, b.sent_count, b.url_count, b.error_tr,"
        " b.created_by FROM index_batches b WHERE b.id IN (SELECT max(id) FROM index_batches GROUP BY engine)")}
    engines = idx.quota()["engines"]
    out: dict[str, Any] = {"auto_approve": bool(svc.settings.get("indexing.auto_approve")),
                           "google": {"limit": quota["limit"], "used": quota["pcc_used"] + quota["gsc_panel_used"],
                                      "remaining": quota["remaining"], "pending": google_pending,
                                      "last_batch": last.get("google")}}
    for g in ("bing", "yandex"):
        rows = [r for r in engines if r["engine"] == g]
        if not rows:
            continue
        out[g] = {"sites": len(rows), "used": sum(r["pcc_used_today"] for r in rows),
                  "limit": sum(min(r["pcc_cap"], r["daily_quota"]) if r["daily_quota"] is not None else r["pcc_cap"]
                               for r in rows),
                  "pending": None, "last_batch": last.get(g)}
    return out


# ==== veri gelişi ===============================================================================================
def engine_last_dates(svc: Services) -> dict[str, str]:
    """Her motorun görünen (arşivlenmemiş) projelerdeki son veri günü."""
    sm = site_map(svc)
    return _engine_lasts(_load_daily(svc.db, sm, list(ENGINES)), list(ENGINES))


def engine_day_totals(svc: Services, engine: str, days: list[str]) -> dict[str, tuple[int, int]]:
    """Görünen sitelerin o motordaki gün toplamları (tıklama, gösterim)."""
    sm = {pid: {g: s for g, s in m.items() if g == engine} for pid, m in site_map(svc).items()}
    data = _load_daily(svc.db, {pid: m for pid, m in sm.items() if m}, [engine])
    out = {}
    for d in days:
        vals = [m[engine][d] for m in data.values() if engine in m and d in m[engine]]
        out[d] = (sum(v[0] for v in vals), sum(v[1] for v in vals))
    return out


EVENT_KINDS = ("gsc.data_arrived", "gsc.index_added", "gsc.index_dropped", "gsc.site_warning", "gsc_panel.event",
               "gsc.opportunity_opened", "indexing.batch_done", "indexing.engine_index_drop", "sitemaps.health")


def events(svc: Services, engine: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """Trafik → Bildirimler (gsc-panel Bildirimler sekmesi): yeni veri, dizine giren/çıkan sayfalar, site
    uyarıları, dizine ekleme gönderimleri ve gsc-panel'den aktarılan eski olaylar — en yeni önce. Motor seçiliyse
    o motorun olayları ve motordan bağımsız olanlar (ör. sitemap sağlığı)."""
    if engine is not None and engine not in ENGINES:
        raise PanelError("Geçersiz arama motoru")
    from pcc.team.access import project_filter, visible_projects

    marks = ",".join("?" * len(EVENT_KINDS))
    member, member_ids = project_filter("n.project_id", visible_projects(svc.db))  # Faz 42: proje üyeliği
    rows = svc.db.query(
        "SELECT * FROM (SELECT n.id, n.ts, n.project_id, p.name AS project_name, n.kind, n.severity, n.title_tr,"  # noqa: S608
        " n.body_tr, n.read_at, n.dedupe_key, CASE WHEN n.entity_type='engine' THEN n.entity_id"
        " WHEN n.kind IN ('gsc.index_added', 'gsc.index_dropped', 'gsc.opportunity_opened') THEN 'google'"
        " WHEN n.entity_type='index_batch' THEN b.engine END AS engine"
        " FROM notifications n LEFT JOIN projects p ON p.id=n.project_id"
        " LEFT JOIN index_batches b ON n.entity_type='index_batch' AND b.id=CAST(n.entity_id AS INTEGER)"
        f" WHERE n.kind IN ({marks}){' AND ' + member if member else ''})"
        " WHERE (? IS NULL OR engine IS NULL OR engine=?)"
        " ORDER BY ts DESC, id DESC LIMIT ?", (*EVENT_KINDS, *member_ids, engine, engine, max(1, min(limit, 1000))))
    for r in rows:
        r["imported"] = str(r.pop("dedupe_key") or "").startswith("gsc-panel:")
    return rows


def arrivals(svc: Services, engine: str | None = None, limit: int = 60) -> dict[str, Any]:
    """Yeni günün verisinin fark edildiği anlar (en yeni önce). Aynı gün hem PCC hem gsc-panel tarafından
    görüldüyse en erken görülme alınır (paralel çalışma döneminde çift satır olmasın)."""
    if engine is not None and engine not in ENGINES:
        raise PanelError("Geçersiz arama motoru")
    rows = svc.db.query(
        "SELECT a.id, a.engine, a.date, a.previous_date, a.detected_at, a.previous_check_at, a.source"
        " FROM gsc_data_arrivals a WHERE (? IS NULL OR a.engine=?) AND NOT EXISTS (SELECT 1 FROM gsc_data_arrivals b"
        " WHERE b.engine=a.engine AND b.date=a.date AND (b.detected_at < a.detected_at OR"
        " (b.detected_at = a.detected_at AND b.id < a.id))) ORDER BY a.detected_at DESC LIMIT ?",
        (engine, engine, max(1, min(limit, 500))))
    checked = {e: svc.db.scalar("SELECT value FROM app_meta WHERE key=?", (f"gsc.arrival.checked_at.{e}",))
               for e in ENGINES}
    return {"items": rows, "checked_at": checked, "wait_hours": 12}
