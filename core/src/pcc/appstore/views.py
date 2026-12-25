# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulamalar ekranının okuma sorguları (Faz 48). Ölçülmemiş değer `None` döner, asla 0 değil (kural 6)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from pcc.appstore.states import IOS_PLATFORM_TR, describe, track_tr
from pcc.appstore.sync import NOT_STARTED, PREPARING, SECTIONS, VITALS_THRESHOLDS
from pcc.team.access import project_filter, visible_projects

if TYPE_CHECKING:
    from pcc.services import Services

METRICS = ("installs", "uninstalls", "updates", "redownloads", "active_devices", "store_visitors",
           "store_acquisitions", "impressions", "page_views", "taps", "crash_rate", "anr_rate", "user_crash_rate",
           "user_anr_rate", "daily_rating", "total_rating")
TREND_DAYS = 30
# Yanıt bekleyen düşük puanlı yorumda geriye bakılan süre: daha eskisi artık "ilgilenilecek iş" sayılmaz.
LOW_REVIEW_DAYS = 90
# Bundan eski kararlılık ölçümü güncel durum olarak gösterilmez.
VITALS_FRESH_DAYS = 14
OVERVIEW_EVENTS, OVERVIEW_REVIEWS, REVIEW_EXCERPT = 12, 8, 280


def _days_ago(n: int) -> str:
    return (datetime.now(UTC).date() - timedelta(days=n)).isoformat()


def _shift(day: str, n: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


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

    def _total(self, listing_id: int, metric: str) -> dict[str, Any] | None:
        """Ölçülen bütün günlerin toplamı; `since` = ilk ölçülen gün (mağaza daha eskisini vermeyebilir)."""
        row = self.db.one("SELECT sum(value) AS total, count(*) AS n, min(day) AS since FROM app_store_metrics WHERE"
                          " listing_id=? AND metric=?", (listing_id, metric))
        if not row or not row["n"]:
            return None
        return {"total": row["total"], "days_measured": row["n"], "since": row["since"]}

    def _latest(self, listing_id: int, metric: str) -> dict[str, Any] | None:
        return self.db.one("SELECT day, value FROM app_store_metrics WHERE listing_id=? AND metric=? ORDER BY day"
                           " DESC LIMIT 1", (listing_id, metric))

    def _trend(self, listing_id: int, days: int = TREND_DAYS) -> list[float | None] | None:
        """Son günlerin indirmesi (dünden geriye, eskiden yeniye); ölçülmeyen gün None, hiç ölçüm yoksa None."""
        got = {r["day"]: r["value"] for r in self.db.query(
            "SELECT day, value FROM app_store_metrics WHERE listing_id=? AND metric='installs' AND day>=?",
            (listing_id, _days_ago(days)))}
        out = [got.get(_days_ago(n)) for n in range(days, 0, -1)]
        return out if any(v is not None for v in out) else None

    def _change(self, listing_id: int) -> dict[str, Any] | None:
        """Son ölçülen günde biten 7 gün ile ondan önceki 7 gün. Rapor geç geldiğinde düşüş görünmesin diye
        pencere bugüne değil son ölçülen güne bağlıdır; iki pencerenin de her günü ölçülmemişse None."""
        last = self._latest(listing_id, "installs")
        if last is None:
            return None
        until = last["day"]
        row = self.db.one(
            "SELECT sum(CASE WHEN day>=? THEN value END) AS cur, sum(CASE WHEN day<? THEN value END) AS prev,"
            " count(*) AS n FROM app_store_metrics WHERE listing_id=? AND metric='installs' AND day>=? AND day<=?",
            (_shift(until, -6), _shift(until, -6), listing_id, _shift(until, -13), until))
        if not row or row["n"] != 14:
            return None
        return {"current": row["cur"], "previous": row["prev"], "until": until}

    def _vitals(self, listing_id: int) -> dict[str, dict[str, Any]] | None:
        """Son günlerde ölçülmüş çökme/ANR oranı ve Google'ın kötü davranış eşiğini aşıp aşmadığı."""
        out = {}
        for metric, limit in VITALS_THRESHOLDS.items():
            row = self._latest(listing_id, metric)
            if row and row["day"] >= _days_ago(VITALS_FRESH_DAYS):
                out[metric] = {**row, "over": row["value"] > limit}
        return out or None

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
                         " sum(rating<=2 AND first_seen_at>=?) AS low_7d,"
                         " sum(rating<=2 AND present=1 AND reply_body IS NULL"
                         " AND COALESCE(created_at, first_seen_at)>=?) AS low_unanswered"
                         " FROM app_store_reviews WHERE listing_id=?",
                         (_days_ago(7), _days_ago(7), _days_ago(LOW_REVIEW_DAYS), l["id"]))
        sections = self._sync_sections(l) if l["account_id"] else []
        oks = [s["last_ok_at"] for s in sections if s["last_ok_at"]]
        return {
            "id": l["id"], "project_id": l["project_id"], "project_name": l["project_name"],
            "platform": l["platform"], "store_id": l["store_id"], "label": l["label"],
            "name": l["label"] or (public or {}).get("name") or l["store_id"], "enabled": bool(l["enabled"]),
            "account_id": l["account_id"], "account_label": l.get("account_label"), "remote_id": l["remote_id"],
            "public": public, "status": self.current_status(l),
            "installs_total": self._total(l["id"], "installs"),
            "installs_7d": self._sum(l["id"], "installs", 7), "installs_28d": self._sum(l["id"], "installs", 28),
            "installs_trend": self._trend(l["id"]), "installs_change": self._change(l["id"]),
            "active_devices": self._latest(l["id"], "active_devices"), "vitals": self._vitals(l["id"]),
            "visitors_28d": self._sum(l["id"], "store_visitors" if l["platform"] == "android" else "page_views", 28),
            "reviews": {"total": rv["total"], "avg_rating": rv["avg_rating"], "new_7d": rv["new_7d"] or 0,
                        "low_7d": rv["low_7d"] or 0,
                        "low_unanswered": rv["low_unanswered"] or 0} if rv and rv["total"] else None,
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

    def _install_series(self, listings: list[dict[str, Any]], dates: list[str]) -> dict[str, Any]:
        """Mağaza başına günlük toplam indirme. Raporu geç gelen uygulama toplamı düşmüş gibi göstermesin diye çizgi,
        hâlâ ölçülen uygulamaların hepsinde verisi olan son günde biter; ölçülmeyen gün None."""
        out: dict[str, Any] = {}
        for platform in ("android", "ios"):
            ids = [r["id"] for r in listings if r["platform"] == platform]
            if not ids:
                continue
            marks = ",".join("?" * len(ids))
            lasts = [r["d"] for r in self.db.query(
                "SELECT max(day) AS d FROM app_store_metrics WHERE metric='installs'"  # noqa: S608
                f" AND listing_id IN ({marks}) GROUP BY listing_id", ids)]
            fresh = [d for d in lasts if d >= _days_ago(7)]
            until = min(fresh) if fresh else max(lasts, default=None)
            rows = self.db.query(
                "SELECT day, sum(value) AS v FROM app_store_metrics WHERE metric='installs'"  # noqa: S608
                f" AND listing_id IN ({marks}) AND day>=? AND day<=? GROUP BY day", (*ids, dates[0], until or ""))
            got = {r["day"]: r["v"] for r in rows}
            values = [got.get(d) for d in dates]
            out[platform] = {"values": values, "total": sum(got.values()) if got else None, "until": until,
                             "apps_measured": len(lasts), "apps": len(ids)}
        return out

    def overview(self, days: int = TREND_DAYS) -> dict[str, Any]:
        """Uygulamalar ana sayfasının ortak panelleri: indirme eğilimi, son durum değişiklikleri, son yorumlar."""
        days = max(7, min(days, 365))
        clause, params = project_filter("l.project_id", visible_projects(self.db), allow_null=False)
        listings = self._listing_rows(f"AND {clause}" if clause else "", params)
        dates = [_days_ago(n) for n in range(days, 0, -1)]
        out: dict[str, Any] = {"dates": dates, "installs": self._install_series(listings, dates), "events": [],
                               "reviews": []}
        if not listings:
            return out
        apps = {r["id"]: {"listing_id": r["id"], "platform": r["platform"], "app_name": self._name(r)}
                for r in listings}
        marks, ids = ",".join("?" * len(apps)), list(apps)
        events = self.db.query(
            "SELECT e.listing_id, e.at, e.from_state, e.to_state, r.kind, r.version, r.track"  # noqa: S608
            " FROM app_store_release_events e JOIN app_store_releases r ON r.id=e.release_id"
            f" WHERE e.listing_id IN ({marks}) ORDER BY e.at DESC, e.id DESC LIMIT ?", (*ids, OVERVIEW_EVENTS))
        for e in events:
            app = apps[e["listing_id"]]
            out["events"].append({**app, **self._event_view(app["platform"], e)})
        reviews = self.db.query(
            "SELECT id, listing_id, rating, title, body, author, COALESCE(created_at, first_seen_at) AS at,"  # noqa: S608
            f" reply_body IS NOT NULL AS answered FROM app_store_reviews WHERE present=1 AND listing_id IN ({marks})"
            " ORDER BY COALESCE(created_at, first_seen_at) DESC, id DESC LIMIT ?", (*ids, OVERVIEW_REVIEWS))
        for r in reviews:
            body = r["body"] or ""
            if len(body) > REVIEW_EXCERPT:
                body = f"{body[:REVIEW_EXCERPT].rstrip()}…"
            out["reviews"].append({**apps[r["listing_id"]], **r, "answered": bool(r["answered"]), "body": body})
        return out

    def _name(self, l: dict[str, Any]) -> str:  # noqa: E741
        if l["label"]:
            return str(l["label"])
        row = self.db.one("SELECT name FROM app_store_snapshots WHERE listing_id=? ORDER BY id DESC LIMIT 1",
                          (l["id"],))
        return str((row or {}).get("name") or l["store_id"])

    @staticmethod
    def _event_view(platform: str, e: dict[str, Any]) -> dict[str, Any]:
        return {**e, "to_tr": describe(platform, e["kind"], e["to_state"]),
                "from_tr": describe(platform, e["kind"], e["from_state"])["state_tr"] if e["from_state"] else None,
                "track_tr": _track_label(e["kind"], e["track"])}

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
        events = [self._event_view(l["platform"], e) for e in events]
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
