# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""7/28/90 gün ve yıllık (Umre/Hac/Ramazan sezonları nedeniyle) karşılaştırma."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.db.database import Database

PERIODS = (7, 28, 90)


def period_range(end_date: str, days: int) -> tuple[str, str]:
    """[start, end) — end dahil değil."""
    end = date.fromisoformat(end_date)
    start = end - timedelta(days=days)
    return start.isoformat(), end.isoformat()


def yoy_range(end_date: str, days: int) -> tuple[str, str]:
    """Aynı takvim dönemi, bir önceki yıl (29 Şubat güvenle 28'e düşürülür)."""
    start, end = period_range(end_date, days)
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    try:
        prev_end = e.replace(year=e.year - 1)
    except ValueError:
        prev_end = e.replace(year=e.year - 1, day=28)
    try:
        prev_start = s.replace(year=s.year - 1)
    except ValueError:
        prev_start = s.replace(year=s.year - 1, day=28)
    return prev_start.isoformat(), prev_end.isoformat()


def query_totals(db: Database, project_id: int, property_: str, start: str, end: str) -> dict[str, dict[str, Any]]:
    rows = db.query(
        "SELECT query, SUM(clicks) AS clicks, SUM(impressions) AS impressions,"
        " SUM(position*impressions) AS pos_w FROM gsc_query_daily"
        " WHERE project_id=? AND property=? AND date>=? AND date<? GROUP BY query",
        (project_id, property_, start, end),
    )
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        impressions = r["impressions"] or 0
        position = (r["pos_w"] / impressions) if impressions else 0.0
        out[r["query"]] = {"clicks": r["clicks"] or 0, "impressions": impressions, "position": position}
    return out




def site_totals(db: Database, project_id: int, property_: str, start: str, end: str) -> dict[str, Any]:
    """Dönem toplamları. Dönemde hiç günlük veri yoksa tıklama/gösterim "0" değil None'dır (ölçülmedi, kural 6);
    `days_with_data` dönemin kaç gününün verisi olduğunu söyler (kısmi dönem arayüzde belirtilir)."""
    row = db.one(
        "SELECT count(DISTINCT date) AS days, SUM(clicks) AS clicks, SUM(impressions) AS impressions"
        " FROM gsc_site_totals WHERE project_id=? AND property=? AND date>=? AND date<?",
        (project_id, property_, start, end),
    )
    days = int((row and row["days"]) or 0)
    last_day = (date.fromisoformat(end) - timedelta(days=1)).isoformat()
    if days == 0:
        return {"clicks": None, "impressions": None, "days_with_data": 0, "last_day": last_day}
    return {"clicks": row["clicks"] or 0, "impressions": row["impressions"] or 0, "days_with_data": days,
            "last_day": last_day}


def compare(db: Database, project_id: int, property_: str, *, end_date: str, days: int) -> dict[str, Any]:
    cur_start, cur_end = period_range(end_date, days)
    prev_start, prev_end = period_range(cur_start, days)
    yoy_start, yoy_end = yoy_range(end_date, days)
    return {
        "days": days,
        "current": {"start": cur_start, "end": cur_end, **site_totals(db, project_id, property_, cur_start, cur_end)},
        "previous": {"start": prev_start, "end": prev_end,
                    **site_totals(db, project_id, property_, prev_start, prev_end)},
        "year_over_year": {"start": yoy_start, "end": yoy_end,
                          **site_totals(db, project_id, property_, yoy_start, yoy_end)},
    }
