# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Trafik > site ayrıntısı (Faz 33): panel.py'nin üstüne üç ek kırılım — cihaz/ülke/arama görünümü segmentleri,
GSC trafiği ile tarama durumunun kesişimi (sorunlu sayfalar) ve deploy/olay zaman çizelgesi.

Segment kırılımı yalnız Google'da var (`gsc_dim_daily`); diğer motorlarda `empty=True` döner (kural 6: ölçülmeyen
şey "yok" değil "bilinmiyor"dur, ama burada gerçekten Google dışı motor bu veriyi hiç vermiyor).
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from pcc.crawl.alerts import is_noindex
from pcc.gsc.panel import PanelError, _agg, _days, _load_daily, _projects, _selection, _visible, _window

if TYPE_CHECKING:
    from pcc.services import Services

_DIM_FIELDS = ("clicks", "impressions", "ctr", "position")


def _project_or_raise(svc: Services, project_id: int) -> dict[str, Any]:
    projects = _visible(svc.db, _projects(svc.db))  # Faz 42: proje üyeliği
    if project_id not in projects:
        raise PanelError("Proje bulunamadı ya da arşivlenmiş")
    return projects[project_id]


def _google_property(svc: Services, project_id: int, engine: str) -> str | None:
    _selected, _available, sm, _projects = _selection(svc, engine)
    return sm.get(project_id, {}).get("google")


def _dim_window(svc: Services, project_id: int, engine: str, days: int) -> tuple[date, date, date, date] | None:
    selected, _available, sm, _projects = _selection(svc, engine)
    data = _load_daily(svc.db, sm, selected)
    lasts: dict[str, str] = {}
    for m in data.values():
        for e, rows in m.items():
            if rows:
                last = max(rows)
                if last > lasts.get(e, ""):
                    lasts[e] = last
    return _window(days, lasts)


def _dim_rows(svc: Services, project_id: int, prop: str, dimension: str, start: date, end: date,
             prev_start: date, prev_end: date) -> dict[str, dict[str, Any]]:
    rows = svc.db.query(
        "SELECT date, value, clicks, impressions, ctr, position FROM gsc_dim_daily WHERE project_id=? AND"
        " property=? AND dimension=? AND date>=? AND date<=?",
        (project_id, prop, dimension, prev_start.isoformat(), end.isoformat()))
    cur: dict[str, list[tuple[int, int, float | None]]] = {}
    prev: dict[str, list[tuple[int, int, float | None]]] = {}
    for r in rows:
        d = date.fromisoformat(r["date"])
        bucket = cur if start <= d <= end else prev if prev_start <= d <= prev_end else None
        if bucket is None:
            continue
        imp = int(r["impressions"] or 0)
        triple = (int(r["clicks"] or 0), imp, float(r["position"]) if imp and r["position"] else None)
        bucket.setdefault(r["value"], []).append(triple)
    out: dict[str, dict[str, Any]] = {}
    for value, values in cur.items():
        agg = _agg(values)
        prev_agg = _agg(prev.get(value, []))
        out[value] = {"value": value, "clicks": agg["clicks"], "impressions": agg["impressions"],
                      "ctr": agg["ctr"], "position": agg["position"], "prev_clicks": prev_agg["clicks"],
                      "prev_impressions": prev_agg["impressions"]}
    return out


def segments(svc: Services, project_id: int, days: int = 28, engine: str = "all") -> dict[str, Any]:
    """Cihaz/ülke/arama görünümü kırılımı (`gsc_dim_daily`). Yalnız Google."""
    _project_or_raise(svc, project_id)
    prop = _google_property(svc, project_id, engine)
    win = _dim_window(svc, project_id, engine, days) if prop else None
    if prop is None or win is None:
        return {"empty": True}
    start, end, prev_start, prev_end = win
    coverage_row = svc.db.one(
        "SELECT min(date) AS first_date, max(date) AS last_date FROM gsc_dim_daily WHERE project_id=? AND"
        " property=?", (project_id, prop))
    days_with_data = svc.db.scalar(
        "SELECT count(DISTINCT date) FROM gsc_dim_daily WHERE project_id=? AND property=? AND date>=? AND date<=?",
        (project_id, prop, start.isoformat(), end.isoformat())) or 0
    device = _dim_rows(svc, project_id, prop, "device", start, end, prev_start, prev_end)
    country = _dim_rows(svc, project_id, prop, "country", start, end, prev_start, prev_end)
    appearance = _dim_rows(svc, project_id, prop, "searchAppearance", start, end, prev_start, prev_end)
    country_rows = sorted(country.values(), key=lambda r: r["clicks"], reverse=True)[:15]
    return {
        "empty": False,
        "window": {"start": start.isoformat(), "end": end.isoformat(), "prev_start": prev_start.isoformat(),
                   "prev_end": prev_end.isoformat()},
        "coverage": {"first_date": coverage_row["first_date"] if coverage_row else None,
                    "last_date": coverage_row["last_date"] if coverage_row else None,
                    "days_requested": days, "days_with_data": int(days_with_data)},
        "device": {"rows": sorted(device.values(), key=lambda r: r["clicks"], reverse=True)},
        "country": {"rows": country_rows},
        "appearance": {"rows": sorted(appearance.values(), key=lambda r: r["clicks"], reverse=True)},
    }


def classify_page(page: dict[str, Any] | None, clicks: int, impressions: int) -> dict[str, str] | None:
    """Saf sınıflandırma: tarama durumu × GSC trafiğinin kesişimi. Türkçe metin üretmez (yalnız kod); Türkçe
    karşılıkları ön yüzde. `page` None ise PCC bu adresi hiç taramamış demektir."""
    if page is None:
        if impressions > 0 or clicks > 0:
            return {"severity": "info", "reason": "not-crawled"}
        return None

    state = page.get("state")
    last_status = page.get("last_status")
    if state == "removed":
        return {"severity": "critical", "reason": "removed"}
    if last_status is not None and (last_status == 0 or last_status >= 400):
        return {"severity": "critical", "reason": "http-error"}
    if page.get("noindex") and clicks > 0:
        return {"severity": "critical", "reason": "noindex-with-clicks"}
    canonical_url = page.get("canonical_url")
    own_url = page.get("url")
    if canonical_url and own_url and canonical_url != own_url and clicks > 0:
        return {"severity": "critical", "reason": "canonical-mismatch-with-clicks"}

    if state == "redirect":
        return {"severity": "warning", "reason": "redirect"}
    if state == "blocked":
        return {"severity": "warning", "reason": "blocked"}
    verdict = page.get("verdict")
    if verdict is not None and verdict != "PASS" and impressions > 0:
        return {"severity": "warning", "reason": "not-indexed"}
    if not page.get("in_sitemap") and impressions > 0:
        return {"severity": "warning", "reason": "not-in-sitemap"}
    return None


def issues(svc: Services, project_id: int, days: int = 28, engine: str = "all") -> dict[str, Any]:
    """GSC trafiği alan sayfalar × tarama durumu kesişimi (Faz 33): noindex/404/kaldırılmış/dizin dışı/sitemap
    dışı sayfaların gerçek trafik aldığı durumları yüzeye çıkarır (kural 6: PCC'nin taramadığı sayfa 'sağlıklı'
    sayılmaz, 'info' olarak işaretlenir)."""
    _project_or_raise(svc, project_id)
    prop = _google_property(svc, project_id, engine)
    win = _dim_window(svc, project_id, engine, days)
    if prop is None or win is None:
        return {"empty": True, "rows": [], "counts": {"critical": 0, "warning": 0, "info": 0}}
    start, end, _prev_start, _prev_end = win
    totals = svc.db.query(
        "SELECT page, SUM(clicks) AS clicks, SUM(impressions) AS impressions FROM gsc_page_daily"
        " WHERE project_id=? AND property=? AND date>=? AND date<=? GROUP BY page",
        (project_id, prop, start.isoformat(), end.isoformat()))
    rows: list[dict[str, Any]] = []
    counts = {"critical": 0, "warning": 0, "info": 0}
    for t in totals:
        clicks, impressions = int(t["clicks"] or 0), int(t["impressions"] or 0)
        page_row = svc.db.one(
            "SELECT p.id AS page_id, p.state, p.last_status, p.in_sitemap, s.fields_json,"
            " l.verdict FROM pages p LEFT JOIN page_snapshots s ON s.id=p.current_snapshot_id"
            " LEFT JOIN url_inspection_latest l ON l.project_id=p.project_id AND l.url=p.url"
            " WHERE p.project_id=? AND p.url=?", (project_id, t["page"]))
        page: dict[str, Any] | None = None
        if page_row is not None:
            fields = json.loads(page_row["fields_json"]) if page_row["fields_json"] else {}
            canonicals = fields.get("canonical") or []
            page = {
                "url": t["page"], "state": page_row["state"], "last_status": page_row["last_status"],
                "in_sitemap": bool(page_row["in_sitemap"]), "verdict": page_row["verdict"],
                "noindex": is_noindex(fields.get("robots")) or is_noindex(fields.get("x_robots")),
                "canonical_url": canonicals[0] if canonicals else None,
            }
        verdict = classify_page(page, clicks, impressions)
        if verdict is None:
            continue
        counts[verdict["severity"]] += 1
        rows.append({"page": t["page"], "page_id": page_row["page_id"] if page_row is not None else None,
                     "severity": verdict["severity"], "reason": verdict["reason"], "clicks": clicks,
                     "impressions": impressions})
    rows.sort(key=lambda r: (-{"critical": 2, "warning": 1, "info": 0}[r["severity"]], -r["clicks"]))
    return {"empty": len(rows) == 0, "rows": rows, "counts": counts}


def timeline(svc: Services, project_id: int, days: int = 28) -> dict[str, Any]:
    """Deploy/olay zaman çizelgesi (Faz 33): git commit'leri, sayfa değişiklik sayıları, trafik bildirimleri ve
    her deploy için önceki/sonraki 7 günün tıklama-gösterim karşılaştırması ("etki kesin değildir" notu ön yüzde)."""
    from pcc.gsc.panel import EVENT_KINDS

    _project_or_raise(svc, project_id)
    end = date.today()
    start = end - timedelta(days=days - 1)
    commits = svc.db.query(
        "SELECT sha, committed_at, author, subject FROM repo_commits WHERE project_id=? AND"
        " committed_at>=? AND committed_at<=? ORDER BY committed_at DESC",
        (project_id, start.isoformat(), (end + timedelta(days=1)).isoformat()))
    change_rows = svc.db.query(
        "SELECT substr(detected_at, 1, 10) AS day, count(*) AS n FROM page_changes WHERE project_id=? AND"
        " detected_at>=? AND detected_at<=? GROUP BY 1", (project_id, start.isoformat(),
                                                           (end + timedelta(days=1)).isoformat()))
    page_change_counts = {r["day"]: r["n"] for r in change_rows}
    marks = ",".join("?" * len(EVENT_KINDS))
    notifications = svc.db.query(
        f"SELECT id, ts, kind, severity, title_tr FROM notifications WHERE project_id=? AND kind IN ({marks})"  # noqa: S608
        " AND ts>=? AND ts<=? ORDER BY ts DESC",
        (project_id, *EVENT_KINDS, start.isoformat(), (end + timedelta(days=1)).isoformat()))

    selected, _available, sm, _projects = _selection(svc, "all")
    data = _load_daily(svc.db, sm, selected)
    site = data.get(project_id, {})
    mlist = list(sm.get(project_id, {}))
    last_data_day = max((d for rows in site.values() for d in rows), default=None)

    deploy_impact = []
    for c in commits:
        committed_at = c["committed_at"] or ""
        commit_day = committed_at[:10] if committed_at else None
        if not commit_day:
            continue
        d = date.fromisoformat(commit_day)
        before_days = _days(d - timedelta(days=7), 7)
        after_days = _days(d + timedelta(days=1), 7)
        before = _agg([v for g in mlist for day in before_days for v in ([site[g][day]] if g in site and
                      day in site[g] else [])])
        pending = last_data_day is None or last_data_day < after_days[-1]
        after = None if pending else _agg([v for g in mlist for day in after_days for v in ([site[g][day]] if
                                           g in site and day in site[g] else [])])
        deploy_impact.append({"sha": c["sha"], "date": commit_day, "before": before, "after": after,
                              "pending": pending})

    return {"commits": commits, "page_change_counts": page_change_counts, "notifications": notifications,
            "deploy_impact": deploy_impact}


COUNTRY_LIMIT = 40
COUNTRY_PROJECT_LIMIT = 20


def countries(svc: Services, days: int = 28, engine: str = "all",
              allowed: frozenset[int] | None = None) -> dict[str, Any]:
    """Ana sayfa dünya haritası (Faz 70): bütün görünür projelerin Google ülke kırılımı (`gsc_dim_daily`) toplanır.

    Bing/Yandex ülke vermez: yalnız o motor seçiliyse `empty=True, reason="google-only"` (kural 6: veri yok, "0" değil).
    Pencere, ülke verisinin en son gününden geriye `days` gündür (ülke verisi site toplamından geç gelebilir).
    """
    _selected, _available, sm, projects = _selection(svc, engine)
    if engine not in ("all", "google"):
        return {"empty": True, "reason": "google-only"}
    props = {pid: m["google"] for pid, m in sm.items() if "google" in m and (allowed is None or pid in allowed)}
    if not props:
        return {"empty": True, "reason": "no-google"}
    marks = ",".join("?" * len(props))
    last = svc.db.scalar(
        f"SELECT max(date) FROM gsc_dim_daily WHERE dimension='country' AND project_id IN ({marks})",  # noqa: S608
        tuple(props))
    if not last:
        return {"empty": True, "reason": "no-data"}
    end = date.fromisoformat(last)
    start = end - timedelta(days=days - 1)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    by_country: dict[str, dict[str, Any]] = {}
    project_clicks: dict[int, int] = {}
    for pid, prop in props.items():
        rows = _dim_rows(svc, pid, prop, "country", start, end, prev_start, prev_end)
        for code, r in rows.items():
            c = by_country.setdefault(code, {"code": code, "clicks": 0, "impressions": 0, "prev_clicks": 0,
                                             "projects": []})
            c["clicks"] += r["clicks"]
            c["impressions"] += r["impressions"]
            c["prev_clicks"] += r["prev_clicks"]
            if r["clicks"] > 0:
                c["projects"].append({"project_id": pid, "name": projects[pid]["name"], "clicks": r["clicks"]})
            project_clicks[pid] = project_clicks.get(pid, 0) + r["clicks"]
    rows_out = sorted((c for c in by_country.values() if c["clicks"] > 0 or c["impressions"] > 0),
                      key=lambda c: (c["clicks"], c["impressions"]), reverse=True)
    for c in rows_out:
        c["projects"] = sorted(c["projects"], key=lambda p: p["clicks"], reverse=True)[:COUNTRY_PROJECT_LIMIT]
    return {
        "empty": False,
        "window": {"start": start.isoformat(), "end": end.isoformat(), "prev_start": prev_start.isoformat(),
                   "prev_end": prev_end.isoformat()},
        "total_clicks": sum(c["clicks"] for c in rows_out),
        "country_count": len(rows_out),
        "countries": rows_out[:COUNTRY_LIMIT],
        "projects": sorted(({"project_id": pid, "name": projects[pid]["name"], "clicks": n}
                            for pid, n in project_clicks.items()), key=lambda p: p["clicks"], reverse=True),
    }
