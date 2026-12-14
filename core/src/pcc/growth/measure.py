# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80: Search Console verisinden sayfa/site toplamları ve deney ölçümü (saf SQL, ağ yok).

Google bir yazıyı www'lu/www'suz ve `#bölüm` atlama bağlantılarıyla ayrı adresler olarak raporlar; hepsi aynı
sayfadır. Sayfa anahtarı alan adı ve parçası atılmış yoldur (`page_key`). Pencereler Pasifik günüdür; çapa günü
dahil edilmez (impact/service.py ile aynı).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from pcc.growth import model
from pcc.gsc.opportunities import benchmark_ctr
from pcc.rules.urls import normalize

if TYPE_CHECKING:
    from pcc.db.database import Database


def page_key(url: str) -> str:
    path = unquote(urlsplit(normalize(url)).path or "/")
    return path.rstrip("/") or "/"


def page_variants(db: Database, project_id: int, property_: str, key: str) -> list[str]:
    """Search Console'daki bu sayfaya ait ham adresler (www/www'suz, #bölüm, sondaki /)."""
    tail = key.rsplit("/", 1)[-1] or "/"
    rows = db.query("SELECT DISTINCT page FROM gsc_page_daily WHERE project_id=? AND property=? AND page LIKE ?",
                    (project_id, property_, f"%{tail}%"))
    return sorted(r["page"] for r in rows if page_key(r["page"]) == key)


def _totals(rows: list[dict[str, Any]]) -> model.Totals:
    r = rows[0] if rows else {}
    impressions = int(r.get("impressions") or 0)
    pos = (float(r["pos_w"]) / impressions) if impressions and r.get("pos_w") is not None else None
    return model.Totals(int(r.get("clicks") or 0), impressions, pos, int(r.get("days") or 0))


def page_totals(db: Database, project_id: int, property_: str, pages: list[str], start: str, end: str) -> model.Totals:
    if not pages:
        return model.Totals(0, 0, None, 0)
    marks = ",".join("?" * len(pages))
    return _totals(db.query(
        "SELECT SUM(clicks) AS clicks, SUM(impressions) AS impressions, SUM(position*impressions) AS pos_w,"  # noqa: S608
        f" COUNT(DISTINCT date) AS days FROM gsc_page_daily WHERE project_id=? AND property=? AND date>=? AND date<?"
        f" AND page IN ({marks})", (project_id, property_, start, end, *pages)))


def site_totals(db: Database, project_id: int, property_: str, start: str, end: str) -> model.Totals:
    return _totals(db.query(
        "SELECT SUM(clicks) AS clicks, SUM(impressions) AS impressions, SUM(position*impressions) AS pos_w,"
        " COUNT(DISTINCT date) AS days FROM gsc_site_totals WHERE project_id=? AND property=? AND date>=? AND date<?",
        (project_id, property_, start, end)))


def last_data_day(db: Database, project_id: int, property_: str) -> str | None:
    """Sayfa verisinin geldiği son gün (sayfa ve site verisi ikisi de o güne kadar gelmiş olmalı)."""
    page_last = db.scalar("SELECT max(date) FROM gsc_page_daily WHERE project_id=? AND property=?",
                          (project_id, property_))
    site_last = db.scalar("SELECT max(date) FROM gsc_site_totals WHERE project_id=? AND property=?",
                          (project_id, property_))
    if not page_last or not site_last:
        return None
    return min(str(page_last), str(site_last))


def ctr_index(t: model.Totals) -> float | None:
    """Konuma göre düzeltilmiş tıklama oranı: CTR / o konumda beklenen CTR (1 = beklendiği kadar)."""
    if t.ctr is None or t.position is None:
        return None
    return round(t.ctr / benchmark_ctr(t.position), 3)


def windows(anchor: str, after_days: int) -> dict[str, str]:
    a = date.fromisoformat(anchor)
    after_start = a + timedelta(days=1)
    return {"before_start": (a - timedelta(days=model.WINDOW_DAYS)).isoformat(), "before_end": a.isoformat(),
            "after_start": after_start.isoformat(), "after_end": (after_start + timedelta(days=after_days)).isoformat()}


def query_rank(db: Database, project_id: int, property_: str, pages: list[str],
               weights: dict[str, float], end: str) -> float | None:
    """Yazının ANA sorgularındaki (deney öncesi en çok gösterim alan sorgular, `weights`) ortalama sırası; `end`
    gününe kadar biten son 28 günlük sayfa×sorgu döneminden. Yeni eklenen uzun kuyruk sorgular ortalamayı bozmasın
    diye sorgu kümesi sabittir. Ağırlığın yarısından azı ölçülebiliyorsa None."""
    if not pages or not weights:
        return None
    row = db.one("SELECT period_start, period_end FROM gsc_page_query WHERE project_id=? AND property=?"
                 " AND period_end<=? ORDER BY period_end DESC LIMIT 1", (project_id, property_, end))
    if row is None:
        return None
    marks = ",".join("?" * len(pages))
    got: dict[str, list[float]] = {}
    for r in db.query(f"SELECT query, impressions, position FROM gsc_page_query WHERE project_id=? AND property=?"  # noqa: S608
                      f" AND period_start=? AND period_end=? AND page IN ({marks})",
                      (project_id, property_, row["period_start"], row["period_end"], *pages)):
        if r["query"] in weights and r["impressions"]:
            g = got.setdefault(r["query"], [0.0, 0.0])
            g[0] += float(r["position"]) * float(r["impressions"])
            g[1] += float(r["impressions"])
    total = sum(weights.values())
    covered = sum(weights[q] for q in got)
    if not total or covered < 0.5 * total:
        return None
    return round(sum(weights[q] * (g[0] / g[1]) for q, g in got.items()) / covered, 2)


def checkpoint(db: Database, project_id: int, property_: str, pages: list[str], *, anchor: str, after_days: int,
               action: str, final: bool, confounded: bool,
               main_queries: dict[str, float] | None = None) -> dict[str, Any]:
    """Bir ölçüm noktası: önce/sonra sayfa ve site toplamları, ana sorgulardaki sıra + karar."""
    w = windows(anchor, after_days)
    rank_before = query_rank(db, project_id, property_, pages, main_queries or {}, w["before_end"])
    rank_after = query_rank(db, project_id, property_, pages, main_queries or {}, w["after_end"])
    pb = page_totals(db, project_id, property_, pages, w["before_start"], w["before_end"])
    pa = page_totals(db, project_id, property_, pages, w["after_start"], w["after_end"])
    sb = site_totals(db, project_id, property_, w["before_start"], w["before_end"])
    sa = site_totals(db, project_id, property_, w["after_start"], w["after_end"])
    d = model.decide(action=action, page_before=pb, page_after=pa, site_before=sb, site_after=sa,
                     after_days=after_days, final=final, ctr_index_before=ctr_index(pb), ctr_index_after=ctr_index(pa),
                     confounded=confounded, rank_before=rank_before, rank_after=rank_after)
    return {"day": after_days, "final": final, "window": w, "page_before": pb.as_dict(), "page_after": pa.as_dict(),
            "site_before": sb.as_dict(), "site_after": sa.as_dict(),
            "ctr_index_before": ctr_index(pb), "ctr_index_after": ctr_index(pa),
            "relative_pct": d.relative_pct, "extra_clicks": d.extra_clicks,
            "rank_before": rank_before, "rank_after": rank_after,
            "verdict": d.verdict, "reason_tr": d.reason_tr}


def window_complete(db: Database, project_id: int, property_: str, anchor: str, after_days: int) -> bool:
    last = last_data_day(db, project_id, property_)
    if last is None:
        return False
    return date.fromisoformat(last) >= date.fromisoformat(windows(anchor, after_days)["after_end"]) - timedelta(days=1)
