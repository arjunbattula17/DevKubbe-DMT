# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console satırlarını ilgili tabloya yazar (toplayici.py'deki DB yazma mantığının taşınmış hali).

Her satır sözlüğü `{clicks, impressions, ctr, position}` + boyut anahtarlarını (`date`, `page`, `query`,
`value`...) içerir — istemcinin (gerçek veya sahte) ürettiği şekille aynıdır."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.db.database import Database


def _metrics(row: dict[str, Any]) -> tuple[int, int, float, float]:
    return (
        int(row.get("clicks", 0)),
        int(row.get("impressions", 0)),
        float(row.get("ctr", 0.0)),
        float(row.get("position", 0.0)),
    )


def ingest_page_daily(db: Database, project_id: int, property_: str, rows: list[dict[str, Any]]) -> int:
    now = now_iso()
    with db.tx() as c:
        for row in rows:
            clicks, impressions, ctr, position = _metrics(row)
            c.execute(
                "INSERT INTO gsc_page_daily(project_id, property, date, page, clicks, impressions, ctr,"
                " position, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id, property, date, page) DO UPDATE SET clicks=excluded.clicks,"
                " impressions=excluded.impressions, ctr=excluded.ctr, position=excluded.position,"
                " updated_at=excluded.updated_at",
                (project_id, property_, row["date"], row["page"], clicks, impressions, ctr, position, now, now),
            )
    return len(rows)


def ingest_query_daily(db: Database, project_id: int, property_: str, rows: list[dict[str, Any]]) -> int:
    now = now_iso()
    with db.tx() as c:
        for row in rows:
            clicks, impressions, ctr, position = _metrics(row)
            c.execute(
                "INSERT INTO gsc_query_daily(project_id, property, date, query, clicks, impressions, ctr,"
                " position, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id, property, date, query) DO UPDATE SET clicks=excluded.clicks,"
                " impressions=excluded.impressions, ctr=excluded.ctr, position=excluded.position,"
                " updated_at=excluded.updated_at",
                (project_id, property_, row["date"], row["query"], clicks, impressions, ctr, position, now, now),
            )
    return len(rows)


def ingest_page_query(db: Database, project_id: int, property_: str, period_start: str, period_end: str,
                      rows: list[dict[str, Any]]) -> int:
    now = now_iso()
    with db.tx() as c:
        for row in rows:
            clicks, impressions, ctr, position = _metrics(row)
            c.execute(
                "INSERT INTO gsc_page_query(project_id, property, period_start, period_end, page, query,"
                " clicks, impressions, ctr, position, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id, property, period_start, period_end, page, query)"
                " DO UPDATE SET clicks=excluded.clicks, impressions=excluded.impressions, ctr=excluded.ctr,"
                " position=excluded.position, updated_at=excluded.updated_at",
                (project_id, property_, period_start, period_end, row["page"], row["query"], clicks,
                 impressions, ctr, position, now, now),
            )
    return len(rows)


def ingest_dim_daily(db: Database, project_id: int, property_: str, dimension: str,
                     rows: list[dict[str, Any]]) -> int:
    now = now_iso()
    with db.tx() as c:
        for row in rows:
            clicks, impressions, ctr, position = _metrics(row)
            c.execute(
                "INSERT INTO gsc_dim_daily(project_id, property, dimension, date, value, clicks, impressions,"
                " ctr, position, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id, property, dimension, date, value) DO UPDATE SET"
                " clicks=excluded.clicks, impressions=excluded.impressions, ctr=excluded.ctr,"
                " position=excluded.position, updated_at=excluded.updated_at",
                (project_id, property_, dimension, row["date"], row["value"], clicks, impressions, ctr,
                 position, now, now),
            )
    return len(rows)


def ingest_site_totals(db: Database, project_id: int, property_: str, rows: list[dict[str, Any]]) -> int:
    now = now_iso()
    with db.tx() as c:
        for row in rows:
            clicks, impressions, ctr, position = _metrics(row)
            c.execute(
                "INSERT INTO gsc_site_totals(project_id, property, date, clicks, impressions, ctr, position,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id, property, date) DO UPDATE SET clicks=excluded.clicks,"
                " impressions=excluded.impressions, ctr=excluded.ctr, position=excluded.position,"
                " updated_at=excluded.updated_at",
                (project_id, property_, row["date"], clicks, impressions, ctr, position, now, now),
            )
    return len(rows)
