# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulamalar ekranının okuma sorguları (Faz 48). Ölçülmemiş değer `None` döner, asla 0 değil (kural 6)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from pcc.appstore.states import IOS_PLATFORM_TR, describe, track_tr
from pcc.appstore.sync import NOT_STARTED, PREPARING, SECTIONS
from pcc.team.access import project_filter, visible_projects

if TYPE_CHECKING:
    from pcc.services import Services

METRICS = ("installs", "uninstalls", "updates", "redownloads", "active_devices", "store_visitors",
           "store_acquisitions", "impressions", "page_views", "taps", "crash_rate", "anr_rate", "user_crash_rate",
           "user_anr_rate", "daily_rating", "total_rating")


def _days_ago(n: int) -> str:
    return (datetime.now(UTC).date() - timedelta(days=n)).isoformat()


def _max_code(raw_json: str | None) -> int:
    try:
        codes = json.loads(raw_json or "{}").get("versionCodes") or []
        return max((int(c) for c in codes if str(c).isdigit()), default=-1)
    except (ValueError, AttributeError):
        return -1


def _track_label(kind: str, track: str | None) -> str | None:
    if kind == "track":
        return track_tr(track)
    return IOS_PLATFORM_TR.get(track or "", track)


class Views:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    def _release_view(self, platform: str, r: dict[str, Any]) -> dict[str, Any]:
        info = describe(platform, r["kind"], r["state"])
        raw = json.loads(r.pop("raw_json", None) or "{}")
        return {**r, "present": bool(r["present"]), "state_tr": info["state_tr"], "tone": info["tone"],
                "track_tr": _track_label(r["kind"], r["track"]),
                "user_fraction": raw.get("userFraction"), "version_codes": raw.get("versionCodes")}

    def current_status(self, listing: dict[str, Any]) -> dict[str, Any] | None:
        """iOS: en yeni App Store sürümü · Android: üretim parçasındaki son sürüm (yoksa herhangi bir parça)."""
        if listing["platform"] == "ios":
            row = self.db.one("SELECT * FROM app_store_releases WHERE listing_id=? AND kind='version' ORDER BY"
                              " COALESCE(state_at, first_seen_at) DESC, id DESC LIMIT 1", (listing["id"],))
        else:
            # Play sürümlerinin tarihi yok; aynı parçada kademeli yeni sürüm ile tamamlanmış eski sürüm birlikte
            # durur. Gösterilen: üretim parçası (yoksa herhangi biri) içinde en yüksek sürüm kodlu sürüm.
            rows = self.db.query("SELECT * FROM app_store_releases WHERE listing_id=? AND kind='track' AND present=1"
                                 " ORDER BY id", (listing["id"],))
            prod = [r for r in rows if r["track"] == "production"] or rows
            row = max(prod, key=lambda r: (_max_code(r["raw_json"]), r["first_seen_at"], r["id"])) if prod else None
        return self._release_view(listing["platform"], row) if row else None

    def _sum(self, listing_id: int, metric: str, days: int) -> dict[str, Any] | None:
        row = self.db.one("SELECT sum(value) AS total, count(*) AS n FROM app_store_metrics WHERE listing_id=? AND"
                          " metric=? AND day>=?", (listing_id, metric, _days_ago(days)))
        if not row or not row["n"]:
            return None
        return {"total": row["total"], "days_measured": row["n"]}

    def _latest(self, listing_id: int, metric: str) -> dict[str, Any] | None:
        return self.db.one("SELECT day, value FROM app_store_metrics WHERE listing_id=? AND metric=? ORDER BY day"
                           " DESC LIMIT 1", (listing_id, metric))

    def _sync_sections(self, listing: dict[str, Any]) -> list[dict[str, Any]]:
        rows = {r["section"]: r for r in self.db.query(
            "SELECT section, last_attempt_at, last_ok_at, last_error FROM app_store_sync_state WHERE listing_id=?",
            (listing["id"],))}
        out = []
        for s in SECTIONS[listing["platform"]]:
            r = rows.get(s) or {"section": s, "last_attempt_at": None, "last_ok_at": None, "last_error": None}
            failing = (bool(r["last_error"]) and r["last_error"] != PREPARING
                       and (r["last_ok_at"] is None or r["last_attempt_at"] > r["last_ok_at"]))
            out.append({**r, "failing": failing})
        return out

    def _summary(self, l: dict[str, Any]) -> dict[str, Any]:  # noqa: E741
        public = self.db.one("SELECT checked_at, published, name, version, last_updated, rating, rating_count,"
                             " store_url, error FROM app_store_snapshots WHERE listing_id=? ORDER BY id DESC LIMIT 1",
                             (l["id"],))
        if public:
            public["published"] = None if public["published"] is None else bool(public["published"])
            if public["rating_count"] == 0:
                public["rating"] = None  # puansız uygulamada mağazanın verdiği 0 ortalama ölçüm değildir
        rv = self.db.one("SELECT count(*) AS total, avg(rating) AS avg_rating, sum(first_seen_at>=?) AS new_7d,"
                         " sum(rating<=2 AND first_seen_at>=?) AS low_7d FROM app_store_reviews WHERE listing_id=?",
                         (_days_ago(7), _days_ago(7), l["id"]))
        sections = self._sync_sections(l) if l["account_id"] else []
        oks = [s["last_ok_at"] for s in sections if s["last_ok_at"]]
        return {
            "id": l["id"], "project_id": l["project_id"], "project_name": l["project_name"],
            "platform": l["platform"], "store_id": l["store_id"], "label": l["label"],
            "name": l["label"] or (public or {}).get("name") or l["store_id"], "enabled": bool(l["enabled"]),
            "account_id": l["account_id"], "account_label": l.get("account_label"), "remote_id": l["remote_id"],
            "public": public, "status": self.current_status(l),
            "installs_7d": self._sum(l["id"], "installs", 7), "installs_28d": self._sum(l["id"], "installs", 28),
            "visitors_28d": self._sum(l["id"], "store_visitors" if l["platform"] == "android" else "page_views", 28),
            "reviews": {"total": rv["total"], "avg_rating": rv["avg_rating"], "new_7d": rv["new_7d"] or 0,
                        "low_7d": rv["low_7d"] or 0} if rv and rv["total"] else None,
            "sync": {"last_ok_at": max(oks) if oks else None,
                     "failing": [s["section"] for s in sections if s["failing"]]} if l["account_id"] else None,
            # Faz 48b: Play Console'dan okunan inceleme/ret ve politika durumu (iOS'ta None)
            "console": self.svc.appstore.console.summary(l),
        }

    def _listing_rows(self, where: str, params: list[Any]) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT l.*, p.name AS project_name, a.label AS account_label FROM app_store_listings l"  # noqa: S608
            " JOIN projects p ON p.id=l.project_id LEFT JOIN app_store_accounts a ON a.id=l.account_id"
            f" WHERE l.archived_at IS NULL {where} ORDER BY p.name, l.platform, l.store_id", params)

    def list_apps(self) -> list[dict[str, Any]]:
        clause, params = project_filter("l.project_id", visible_projects(self.db), allow_null=False)
        return [self._summary(r) for r in self._listing_rows(f"AND {clause}" if clause else "", params)]

    def detail(self, listing_id: int) -> dict[str, Any] | None:
        rows = self._listing_rows("AND l.id=?", [listing_id])
        if not rows:
            return None
        l = rows[0]  # noqa: E741
        out = self._summary(l)
        releases = self.db.query("SELECT id, kind, external_key, track, version, state, state_at, first_seen_at,"
                                 " last_seen_at, present, raw_json FROM app_store_releases WHERE listing_id=? ORDER BY"
                                 " COALESCE(state_at, first_seen_at) DESC, id DESC LIMIT 200", (listing_id,))
        events = self.db.query(
            "SELECT e.at, e.from_state, e.to_state, r.kind, r.version, r.track FROM app_store_release_events e"
            " JOIN app_store_releases r ON r.id=e.release_id WHERE e.listing_id=? ORDER BY e.at DESC, e.id DESC"
            " LIMIT 200", (listing_id,))
        for e in events:
            e["to_tr"] = describe(l["platform"], e["kind"], e["to_state"])
            e["from_tr"] = describe(l["platform"], e["kind"], e["from_state"])["state_tr"] if e["from_state"] else None
            e["track_tr"] = _track_label(e["kind"], e["track"])
        sections = self._sync_sections(l) if l["account_id"] else []
        analytics = next((s for s in sections if s["section"] == "analytics"), None)
        latest = {m: self._latest(listing_id, m) for m in ("crash_rate", "anr_rate", "user_crash_rate",
                                                             "user_anr_rate", "active_devices", "total_rating")}
        return {**out, "releases": [self._release_view(l["platform"], r) for r in releases], "events": events,
                "sections": sections, "latest": latest, "console": self.svc.appstore.console.detail(l),
                "analytics_not_started": bool(analytics and analytics["last_error"] == NOT_STARTED)}

    def metrics(self, listing_id: int, days: int = 90) -> dict[str, Any]:
        days = max(7, min(days, 730))
        start = _days_ago(days)
        rows = self.db.query("SELECT day, metric, value FROM app_store_metrics WHERE listing_id=? AND day>=? ORDER BY"
                             " day", (listing_id, start))
        dates = [_days_ago(n) for n in range(days, 0, -1)]
        index = {d: i for i, d in enumerate(dates)}
        series: dict[str, list[float | None]] = {}
        for r in rows:
            if r["day"] not in index:
                continue
            series.setdefault(r["metric"], [None] * len(dates))[index[r["day"]]] = r["value"]
        return {"dates": dates, "series": series}

    def reviews(self, listing_id: int, *, rating: int | None = None, q: str | None = None, unanswered: bool = False,
                limit: int = 50, offset: int = 0) -> dict[str, Any]:
        where, params = ["listing_id=?"], [listing_id]
        if rating:
            where.append("rating=?")
            params.append(rating)
        if q and q.strip():
            where.append("(lower(coalesce(body,'')||' '||coalesce(title,'')||' '||coalesce(author,'')) LIKE ?)")
            params.append(f"%{q.strip().lower()}%")
        if unanswered:
            where.append("reply_body IS NULL")
        cond = " AND ".join(where)
        total = self.db.scalar(f"SELECT count(*) FROM app_store_reviews WHERE {cond}", params)  # noqa: S608
        rows = self.db.query(
            f"SELECT id, review_id, rating, title, body, author, territory, language, app_version, device,"  # noqa: S608
            f" created_at, reply_body, reply_at, first_seen_at, present FROM app_store_reviews WHERE {cond}"
            " ORDER BY COALESCE(created_at, first_seen_at) DESC, id DESC LIMIT ? OFFSET ?",
            (*params, max(1, min(limit, 200)), max(0, offset)))
        dist = {r["rating"]: r["n"] for r in self.db.query(
            "SELECT rating, count(*) AS n FROM app_store_reviews WHERE listing_id=? GROUP BY rating", (listing_id,))}
        return {"total": total, "items": rows, "by_rating": {str(k): dist.get(k, 0) for k in range(1, 6)}}
