# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Resmi mağaza verisini eşitleme (Faz 48).

Her uygulama için bölümler bağımsız çalışır; biri hata verirse diğerleri sürer, hata o bölümün
`app_store_sync_state` satırına yazılır (arayüzde "son başarı / son hata").

- iOS: `status` (sürümler, inceleme gönderimleri, derlemeler), `reviews`, `installs` (satış raporu), `analytics`
- Android: `status` (parçalar), `reviews`, `installs` (toplu rapor dosyaları: kurulum, puan, mağaza ziyareti),
  `vitals` (çökme/ANR)

Bildirim: durum değişimi (`appstore.status`) ve yeni yorum (`appstore.review`). Bir uygulamanın İLK eşitlemesinde
bildirim gönderilmez (geçmişin tamamı "yeni" sayılmasın); olaylar yine de kaydedilir.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from pcc.appstore.accounts import AccountError
from pcc.appstore.asc import AscClient, AscError
from pcc.appstore.play import PlayClient, PlayError
from pcc.appstore.states import describe, track_tr
from pcc.crawl.alerts import SiteAlerts
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.appstore.sync")

SECTIONS = {"ios": ("status", "reviews", "installs", "analytics"),
            "android": ("status", "reviews", "installs", "vitals")}
SALES_BACKFILL_DAYS = 30
# İlk eşitlemede bir kez geriye doldurulan gün sayısı: Apple günlük satış raporunu yaklaşık bir yıl saklar.
SALES_HISTORY_DAYS = 365
# Google'ın "kötü davranış" eşikleri (kullanıcının fark ettiği oranlar): bunların üstü mağaza görünürlüğünü düşürür.
VITALS_THRESHOLDS = {"user_crash_rate": 0.0109, "user_anr_rate": 0.0047}
NOT_STARTED = "Analitik raporlar henüz başlatılmadı (uygulama sayfasında \"Analitik raporları başlat\")"
# Bekleme durumu, hata değil: Apple ilk raporu hazırlayana kadar bölüm "hatalı" sayılmaz.
PREPARING = "Apple raporu hazırlıyor; ilk veriler genellikle 1-2 gün içinde gelir"


class SyncSkip(Exception):
    """Bölüm bu koşulda çalıştırılamaz (eksik ayar ya da henüz başlatılmamış rapor)."""


class Sync:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self._sales: dict[tuple[int, str], dict[str, dict[str, float]] | None] = {}

    # --- yardımcılar ---------------------------------------------------------------------------------
    def _listing(self, listing_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT l.*, p.name AS project_name FROM app_store_listings l JOIN projects p"
                          " ON p.id=l.project_id WHERE l.id=?", (listing_id,))
        if row is None:
            raise AccountError("Uygulama kaydı bulunamadı")
        return row

    def _state(self, listing_id: int, section: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM app_store_sync_state WHERE listing_id=? AND section=?", (listing_id, section))
        return row or {"cursor_json": "{}", "last_ok_at": None}

    def _set_state(self, listing_id: int, section: str, *, ok: bool, error: str | None,
                   cursor: dict[str, Any] | None = None) -> None:
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO app_store_sync_state(listing_id, section, last_attempt_at, last_ok_at, last_error,"
                " cursor_json) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(listing_id, section) DO UPDATE SET"
                " last_attempt_at=excluded.last_attempt_at,"
                " last_ok_at=COALESCE(excluded.last_ok_at, app_store_sync_state.last_ok_at),"
                " last_error=excluded.last_error,"
                " cursor_json=CASE WHEN ? THEN excluded.cursor_json ELSE app_store_sync_state.cursor_json END",
                (listing_id, section, now, now if ok else None, error, json.dumps(cursor or {}), cursor is not None),
            )

    def _name_of(self, listing: dict[str, Any]) -> str:
        snap = self.db.scalar("SELECT name FROM app_store_snapshots WHERE listing_id=? AND name IS NOT NULL"
                              " ORDER BY id DESC LIMIT 1", (listing["id"],))
        return listing.get("label") or snap or listing["store_id"]

    # --- giriş noktaları ------------------------------------------------------------------------------
    def sync_listing(self, listing_id: int, *, sections: tuple[str, ...] | None = None,
                     _batch: bool = False) -> dict[str, Any]:
        if not _batch:
            self._sales = {}  # satış raporu önbelleği yalnız tek bir toplu eşitleme içinde geçerli
        listing = self._listing(listing_id)
        if listing["account_id"] is None:
            return {"listing_id": listing_id, "skipped": "Hesap bağlı değil", "sections": {}}
        try:
            account = self.svc.appstore.accounts.get(int(listing["account_id"]))
        except AccountError as exc:
            return {"listing_id": listing_id, "skipped": str(exc), "sections": {}}
        listing["_name"] = self._name_of(listing)
        wanted = [s for s in SECTIONS[listing["platform"]] if sections is None or s in sections]
        result: dict[str, Any] = {}
        try:
            client = self.svc.appstore.accounts.client(account)
        except AccountError as exc:
            for s in wanted:
                self._set_state(listing_id, s, ok=False, error=str(exc))
            return {"listing_id": listing_id, "sections": dict.fromkeys(wanted, str(exc))}
        first = self.db.scalar("SELECT count(*) FROM app_store_sync_state WHERE listing_id=? AND last_ok_at IS NOT"
                               " NULL", (listing_id,)) == 0
        with client:
            for section in wanted:
                try:
                    detail = getattr(self, f"_{listing['platform']}_{section}")(listing, account, client, first=first)
                    self._set_state(listing_id, section, ok=True, error=None,
                                    cursor=detail.pop("_cursor", None) if isinstance(detail, dict) else None)
                    result[section] = detail
                except SyncSkip as exc:
                    self._set_state(listing_id, section, ok=False, error=str(exc))
                    result[section] = {"skipped": str(exc)}
                except (AscError, PlayError, AccountError) as exc:
                    self._set_state(listing_id, section, ok=False, error=str(exc))
                    result[section] = {"error": str(exc)}
                except Exception:
                    log.exception("Mağaza eşitlemesi beklenmeyen hata (%s, %s)", listing_id, section)
                    self._set_state(listing_id, section, ok=False, error="Beklenmeyen hata; ayrıntı log dosyasında")
                    result[section] = {"error": "beklenmeyen"}
        self.svc.bus.publish("appstore.synced", {"listing_id": listing_id, "project_id": listing["project_id"]})
        return {"listing_id": listing_id, "sections": result}

    def sync_all(self, *, ctx: JobContext | None = None, sections: tuple[str, ...] | None = None) -> dict[str, Any]:
        rows = self.db.query("SELECT id, store_id FROM app_store_listings WHERE account_id IS NOT NULL AND enabled=1"
                             " AND archived_at IS NULL ORDER BY platform, id")
        self._sales = {}
        errors = 0
        for i, r in enumerate(rows):
            if ctx is not None:
                ctx.check_cancel()
                ctx.progress((i + 1) / max(1, len(rows)), f"{i + 1}/{len(rows)}: {r['store_id']}")
            out = self.sync_listing(r["id"], sections=sections, _batch=True)
            errors += sum(1 for v in out["sections"].values() if isinstance(v, dict) and v.get("error"))
        return {"apps": len(rows), "errors": errors}

    # --- ortak: sürüm durumları ------------------------------------------------------------------------
    def _record_releases(self, listing: dict[str, Any], kind: str, items: list[dict[str, Any]], *, first: bool,
                         full_list: bool) -> dict[str, int]:
        now = now_iso()
        changed = 0
        seen: set[str] = set()
        notify: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
        with self.db.tx() as c:
            for it in items:
                key = str(it["external_key"])
                seen.add(key)
                row = c.execute("SELECT id, state FROM app_store_releases WHERE listing_id=? AND kind=? AND"
                                " external_key=?", (listing["id"], kind, key)).fetchone()
                raw = json.dumps(it.get("raw") or {}, ensure_ascii=False, default=str)
                if row is None:
                    cur = c.execute(
                        "INSERT INTO app_store_releases(listing_id, kind, external_key, track, version, state,"
                        " state_at, first_seen_at, last_seen_at, raw_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (listing["id"], kind, key, it.get("track"), it.get("version"), it.get("state"),
                         it.get("state_at"), now, now, raw))
                    rid, prev = int(cur.lastrowid), None
                else:
                    rid, prev = int(row[0]), row[1]
                    c.execute("UPDATE app_store_releases SET track=?, version=?, state=?, state_at=COALESCE(?,"
                              " state_at), last_seen_at=?, present=1, raw_json=? WHERE id=?",
                              (it.get("track"), it.get("version"), it.get("state"), it.get("state_at"), now, raw, rid))
                if row is None or prev != it.get("state"):
                    c.execute("INSERT INTO app_store_release_events(release_id, listing_id, at, from_state, to_state)"
                              " VALUES (?, ?, ?, ?, ?)", (rid, listing["id"], now, prev, it.get("state")))
                    changed += 1
                    info = describe(listing["platform"], kind, it.get("state"))
                    if info["notify"] and not first:
                        notify.append((rid, it, info))
            if full_list:
                marks = ",".join("?" * len(seen)) or "''"
                c.execute(f"UPDATE app_store_releases SET present=0 WHERE listing_id=? AND kind=? AND"  # noqa: S608
                          f" external_key NOT IN ({marks})", (listing["id"], kind, *seen))
        for rid, it, info in notify:
            what = it.get("version") or ""
            if kind == "track":
                what = f"{track_tr(it.get('track'))} {what}".strip()
            elif kind == "build":
                what = f"derleme {what}".strip()
            self.svc.notifications.create(
                "appstore.status", f"{listing['_name']}: {what} — {info['state_tr']}".replace(":  —", ": —"),
                severity=info["notify"], project_id=listing["project_id"], entity_type="app_store_listing",
                entity_id=listing["id"], dedupe_key=f"appstore.status:{rid}:{it.get('state')}", dedupe_hours=24 * 30)
        return {"items": len(items), "changed": changed}

    def _update_status_alert(self, listing: dict[str, Any]) -> None:
        """Güncel sürüm (iOS: en yeni App Store sürümü · Android: üretim parçasındaki son sürüm) reddedildiyse ya
        da durdurulduysa alarm; düzelince kapanır."""
        cur = self.svc.appstore.views.current_status(listing)
        alerts = SiteAlerts(self.svc)
        target = f"{listing['platform']}:{listing['store_id']}"
        if cur is None:
            return
        if cur["tone"] == "bad":
            alerts.open(listing["project_id"], "appstore_rejected", "error",
                        f"Uygulama: {listing['_name']} {cur['version'] or ''} — {cur['state_tr']}".replace("  ", " "),
                        target=target, detail_tr="Mağaza bu sürümü reddetti ya da yayını durdurdu. Ayrıntı ve "
                        "gerekçe App Store Connect / Play Console'da.")
        else:
            alerts.resolve(listing["project_id"], "appstore_rejected", target)

    # --- ortak: yorumlar -------------------------------------------------------------------------------
    def _record_reviews(self, listing: dict[str, Any], reviews: list[dict[str, Any]], *, first: bool) -> dict[str, int]:
        now = now_iso()
        new: list[dict[str, Any]] = []
        updated = 0
        with self.db.tx() as c:
            for r in reviews:
                old = c.execute("SELECT id, rating, body, reply_body FROM app_store_reviews WHERE listing_id=? AND"
                                " review_id=?", (listing["id"], str(r["review_id"]))).fetchone()
                vals = (r.get("rating"), r.get("title"), r.get("body"), r.get("author"), r.get("territory"),
                        r.get("language"), r.get("app_version"), r.get("device"), r.get("created_at"),
                        r.get("reply_body"), r.get("reply_at"))
                if old is None:
                    c.execute("INSERT INTO app_store_reviews(listing_id, review_id, rating, title, body, author,"
                              " territory, language, app_version, device, created_at, reply_body, reply_at,"
                              " first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                              (listing["id"], str(r["review_id"]), *vals, now, now))
                    new.append(r)
                else:
                    if (old[1], old[2], old[3]) != (r.get("rating"), r.get("body"), r.get("reply_body")):
                        updated += 1
                    c.execute("UPDATE app_store_reviews SET rating=?, title=?, body=?, author=?, territory=?,"
                              " language=?, app_version=?, device=?, created_at=?, reply_body=?, reply_at=?,"
                              " last_seen_at=?, present=1 WHERE id=?", (*vals, now, old[0]))
        if new and not first:
            low = [r for r in new if r.get("rating") is not None and int(r["rating"]) <= 2]
            for r in low[:5]:
                text = (r.get("title") or r.get("body") or "").strip()
                self.svc.notifications.create(
                    "appstore.review", f"{listing['_name']}: {r['rating']} yıldızlı yorum",
                    severity="warning", body_tr=text[:300] or None, project_id=listing["project_id"],
                    entity_type="app_store_listing", entity_id=listing["id"],
                    dedupe_key=f"appstore.review:{listing['id']}:{r['review_id']}", dedupe_hours=24 * 30)
            rest = len(new) - len(low[:5])
            if rest > 0:
                self.svc.notifications.create(
                    "appstore.review", f"{listing['_name']}: {rest} yeni yorum", severity="info",
                    project_id=listing["project_id"], entity_type="app_store_listing", entity_id=listing["id"])
        return {"fetched": len(reviews), "new": len(new), "updated": updated}

    # --- ortak: metrikler --------------------------------------------------------------------------------
    def _write_metrics(self, listing_id: int, values: dict[tuple[str, str], float], source: str, *,
                       additive: bool = False) -> int:
        now = now_iso()
        sql = ("INSERT INTO app_store_metrics(listing_id, day, metric, value, source, fetched_at) VALUES"
               " (?, ?, ?, ?, ?, ?) ON CONFLICT(listing_id, day, metric) DO UPDATE SET "
               + ("value=app_store_metrics.value+excluded.value" if additive else "value=excluded.value")
               + ", source=excluded.source, fetched_at=excluded.fetched_at")
        with self.db.tx() as c:
            for (day, metric), value in values.items():
                c.execute(sql, (listing_id, day, metric, float(value), source, now))
        return len(values)

    # --- iOS -----------------------------------------------------------------------------------------------
    def _remote_id(self, listing: dict[str, Any], client: AscClient) -> str:
        if listing.get("remote_id"):
            return str(listing["remote_id"])
        store_id = str(listing["store_id"])
        remote = store_id if store_id.isdigit() else None
        if remote is None:
            found = client.find_app(store_id)
            if found is None:
                raise SyncSkip("Bu bundle id bağlı App Store Connect hesabında bulunamadı")
            remote = str(found["remote_id"])
        with self.db.tx() as c:
            c.execute("UPDATE app_store_listings SET remote_id=? WHERE id=?", (remote, listing["id"]))
        listing["remote_id"] = remote
        return remote

    def _ios_status(self, listing: dict[str, Any], account: dict[str, Any], client: AscClient, *,
                    first: bool) -> dict[str, Any]:
        app_id = self._remote_id(listing, client)
        out = {
            "versions": self._record_releases(listing, "version", client.versions(app_id), first=first,
                                              full_list=False),
            "submissions": self._record_releases(listing, "submission", client.submissions(app_id), first=first,
                                                 full_list=False),
            "builds": self._record_releases(listing, "build", client.builds(app_id), first=first, full_list=False),
        }
        self._update_status_alert(listing)
        return out

    def _ios_reviews(self, listing: dict[str, Any], account: dict[str, Any], client: AscClient, *,
                     first: bool) -> dict[str, Any]:
        app_id = self._remote_id(listing, client)
        known = {r["review_id"] for r in self.db.query("SELECT review_id FROM app_store_reviews WHERE listing_id=?",
                                                       (listing["id"],))}
        return self._record_reviews(listing, client.reviews(app_id, known=known), first=first)

    def _ios_installs(self, listing: dict[str, Any], account: dict[str, Any], client: AscClient, *,
                      first: bool) -> dict[str, Any]:
        app_id = self._remote_id(listing, client)
        vendor = json.loads(account["meta_json"] or "{}").get("vendor_number")
        if not vendor:
            raise SyncSkip("Vendor Number girilmemiş (Uygulamalar → Hesaplar); indirme sayısı okunamıyor")
        have = {r["day"] for r in self.db.query(
            "SELECT DISTINCT day FROM app_store_metrics WHERE listing_id=? AND metric='installs'", (listing["id"],))}
        cursor = json.loads(self._state(listing["id"], "installs")["cursor_json"] or "{}")
        today = datetime.now(UTC).date()
        span = SALES_BACKFILL_DAYS if cursor.get("history") else SALES_HISTORY_DAYS
        days = [(today - timedelta(days=d)).isoformat() for d in range(1, span + 1)]
        recent = days[:SALES_BACKFILL_DAYS]
        written = missing = 0
        for day in days:
            if day in have:
                continue
            key = (int(account["id"]), day)
            if key not in self._sales:
                try:
                    self._sales[key] = client.sales_day(vendor, day)
                except AscError as exc:
                    # Apple'ın artık vermediği eski gün ölçülmemiş sayılır; son günlerdeki hata gizlenmez.
                    if day in recent or exc.status != 400:
                        raise
                    self._sales[key] = None
            report = self._sales[key]
            if report is None:
                missing += 1
                continue
            row = report.get(app_id) or {"installs": 0.0, "updates": 0.0, "redownloads": 0.0}
            written += self._write_metrics(listing["id"], {(day, m): v for m, v in row.items()}, "asc_sales")
        return {"written": written, "not_ready": missing, "_cursor": {**cursor, "history": True}}

    def _ios_analytics(self, listing: dict[str, Any], account: dict[str, Any], client: AscClient, *,
                       first: bool) -> dict[str, Any]:
        app_id = self._remote_id(listing, client)
        cursor = json.loads(self._state(listing["id"], "analytics")["cursor_json"] or "{}")
        req = next((r for r in client.analytics_requests(app_id)
                    if r.get("accessType") == "ONGOING" and not r.get("stoppedDueToInactivity")), None)
        if req is None:
            raise SyncSkip(NOT_STARTED)
        done = set(cursor.get("done") or [])
        totals, processed = client.analytics_daily(req["id"], app_id, done=done)
        self._write_metrics(listing["id"], totals, "asc_analytics", additive=True)
        done_list = [*(cursor.get("done") or []), *processed][-500:]
        return {"instances": len(processed), "values": len(totals),
                "_cursor": {"request_id": req["id"], "done": done_list}}

    def start_analytics(self, listing_id: int, *, actor: str = "kullanici") -> dict[str, Any]:
        listing = self._listing(listing_id)
        if listing["platform"] != "ios" or listing["account_id"] is None:
            raise AccountError("Analitik raporlar yalnız App Store Connect hesabına bağlı iOS uygulamalarında var")
        account = self.svc.appstore.accounts.get(int(listing["account_id"]))
        with self.svc.appstore.accounts.client(account) as client:
            assert isinstance(client, AscClient)
            app_id = self._remote_id(listing, client)
            existing = next((r for r in client.analytics_requests(app_id)
                             if r.get("accessType") == "ONGOING" and not r.get("stoppedDueToInactivity")), None)
            request_id = existing["id"] if existing else client.create_analytics_request(app_id)
        self.svc.audit.record("appstore.analytics.start", "Apple analitik raporları başlatıldı",
                              actor_type="user", actor=actor, project_id=listing["project_id"],
                              entity_type="app_store_listing", entity_id=listing_id, risk="B",
                              details={"request_id": request_id, "existing": existing is not None})
        self._set_state(listing_id, "analytics", ok=False,
                        error=PREPARING,
                        cursor={"request_id": request_id, "done": []})
        return {"request_id": request_id, "existing": existing is not None}

    # --- Android -----------------------------------------------------------------------------------------
    def _android_status(self, listing: dict[str, Any], account: dict[str, Any], client: PlayClient, *,
                        first: bool) -> dict[str, Any]:
        out = self._record_releases(listing, "track", client.tracks(listing["store_id"]), first=first,
                                    full_list=True)
        self._update_status_alert(listing)
        return out

    def _android_reviews(self, listing: dict[str, Any], account: dict[str, Any], client: PlayClient, *,
                         first: bool) -> dict[str, Any]:
        return self._record_reviews(listing, client.reviews(listing["store_id"]), first=first)

    def _android_installs(self, listing: dict[str, Any], account: dict[str, Any], client: PlayClient, *,
                          first: bool) -> dict[str, Any]:
        bucket = json.loads(account["meta_json"] or "{}").get("bucket")
        if not bucket:
            raise SyncSkip("Rapor kovası (Cloud Storage URI) girilmemiş (Uygulamalar → Hesaplar); kurulum sayısı "
                           "okunamıyor")
        cursor = json.loads(self._state(listing["id"], "installs")["cursor_json"] or "{}")
        today = datetime.now(UTC).date()
        prev = (today.replace(day=1) - timedelta(days=1))
        # İlk okumada kovadaki bütün aylar alınır (toplam indirme); sonra yalnız değişebilecek son iki ay.
        months = [prev.strftime("%Y%m"), today.strftime("%Y%m")] if cursor.get("history") else None
        values = client.stats(bucket, listing["store_id"], months)
        out: dict[str, Any] = {"written": self._write_metrics(listing["id"], values, "play_stats")}
        if values:
            out["_cursor"] = {**cursor, "history": True}
        return out

    def _android_vitals(self, listing: dict[str, Any], account: dict[str, Any], client: PlayClient, *,
                        first: bool) -> dict[str, Any]:
        values = client.vitals(listing["store_id"])
        self._write_metrics(listing["id"], values, "play_reporting")
        alerts = SiteAlerts(self.svc)
        target = f"android:{listing['store_id']}"
        latest_day = max((d for d, _ in values), default=None)
        if latest_day is not None:
            over = [(m, values[(latest_day, m)]) for m in VITALS_THRESHOLDS
                    if (latest_day, m) in values and values[(latest_day, m)] > VITALS_THRESHOLDS[m]]
            if over:
                names = {"user_crash_rate": "çökme", "user_anr_rate": "yanıt vermeme (ANR)"}
                text = ", ".join(f"{names[m]} %{v * 100:.2f}" for m, v in over)
                alerts.open(listing["project_id"], "appstore_vitals", "warning",
                            f"Uygulama: {listing['_name']} kararlılık eşiği aşıldı ({text})", target=target,
                            detail_tr="Google'ın kötü davranış eşiği: çökme %1.09, ANR %0.47. Aşılınca uygulama "
                                      "mağazada daha az gösterilebilir.", details={"day": latest_day})
            else:
                alerts.resolve(listing["project_id"], "appstore_vitals", target)
        return {"values": len(values), "latest_day": latest_day}
