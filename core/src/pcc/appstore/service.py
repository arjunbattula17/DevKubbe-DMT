# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulama Mağazası İzleme (Faz 47): her proje için Android (Google Play) ve iOS (App Store) kaydı —
yayında mı, puan/yorum sayısı, (yalnız iOS'ta güvenilir) sürüm ve son güncelleme tarihi.

Halka açık kontrol kimlik bilgisi gerektirmez (bkz. pcc.appstore.client). Faz 48: kayıt bir mağaza hesabına
bağlanınca resmi veriler (inceleme durumu, yorumlar, indirmeler, kararlılık) `accounts`/`sync`/`views` ile gelir.
Faz 48b: Android'de inceleme/ret ve politika durumu Play Console'dan Chrome ile okunur (`console`).
Kaldırılan kayıt silinmez, arşivlenir (kural 2); aynı kimlik yeniden eklenince arşivden döner.
"""

from __future__ import annotations

import json
import threading
import time
from typing import TYPE_CHECKING, Any

from pcc.appstore.accounts import Accounts
from pcc.appstore.client import fetch_listing
from pcc.appstore.console import PlayConsole
from pcc.appstore.sync import Sync
from pcc.appstore.views import Views
from pcc.crawl.alerts import SiteAlerts
from pcc.crawl.fetcher import USER_AGENT
from pcc.crawl.polite import Budgets
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

_BUDGET_KEY = {"android": "play.google.com", "ios": "itunes.apple.com"}


class AppStoreError(ValueError):
    pass


def _row_with_snapshot(db: Any, listing: dict[str, Any]) -> dict[str, Any]:
    snap = db.one(
        "SELECT checked_at, source, published, name, version, last_updated, rating, rating_count, price,"
        " currency, store_url, error FROM app_store_snapshots WHERE listing_id=? ORDER BY id DESC LIMIT 1",
        (listing["id"],),
    )
    if snap is not None and snap["published"] is not None:
        snap["published"] = bool(snap["published"])  # arayüz true/false/null bekler (1/0 rozeti bozuyordu)
    if snap is not None and snap["rating_count"] == 0:
        snap["rating"] = None  # puansız uygulamada mağazanın verdiği 0 ortalama ölçüm değildir (kural 6)
    return {**listing, "enabled": bool(listing["enabled"]), "last": snap}


class AppStore:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.accounts = Accounts(svc)
        self.sync = Sync(svc)
        self.views = Views(svc)
        self.console = PlayConsole(svc)  # Faz 48b: Play Console (Chrome, salt-okunur)

    # --- liste / kayıt yönetimi ------------------------------------------------------------------
    def list_for_project(self, project_id: int) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        rows = self.db.query(
            "SELECT id, project_id, platform, store_id, label, enabled, created_at, account_id FROM"
            " app_store_listings WHERE project_id=? AND archived_at IS NULL ORDER BY platform, store_id",
            (project_id,),
        )
        return [_row_with_snapshot(self.db, r) for r in rows]

    def add(self, project_id: int, platform: str, store_id: str, label: str | None = None, *,
            account_id: int | None = None) -> dict[str, Any]:
        if platform not in ("android", "ios"):
            raise AppStoreError("Platform yalnızca 'android' ya da 'ios' olabilir")
        store_id = store_id.strip()
        if not store_id:
            raise AppStoreError("Paket adı / bundle id boş olamaz")
        self.svc.projects.get(project_id)
        if account_id is not None:
            account = self.accounts.get(account_id)
            if account["platform"] != platform:
                raise AppStoreError("Seçilen hesap bu mağazaya ait değil")
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO app_store_listings(project_id, platform, store_id, label, enabled, created_at,"
                " account_id) VALUES (?, ?, ?, ?, 1, ?, ?) ON CONFLICT(project_id, platform, store_id) DO UPDATE SET"
                " label=COALESCE(excluded.label, app_store_listings.label), enabled=1, archived_at=NULL,"
                " account_id=COALESCE(excluded.account_id, app_store_listings.account_id)",
                (project_id, platform, store_id, label, now_iso(), account_id),
            )
        row = self.db.one("SELECT id, project_id, platform, store_id, label, enabled, created_at, account_id FROM"
                          " app_store_listings WHERE project_id=? AND platform=? AND store_id=?",
                          (project_id, platform, store_id))
        return _row_with_snapshot(self.db, row)

    def remove(self, listing_id: int) -> None:
        """Arşivler: izleme durur, geçmiş (yorumlar, metrikler, durum geçmişi) korunur."""
        with self.db.tx() as c:
            c.execute("UPDATE app_store_listings SET archived_at=?, enabled=0 WHERE id=? AND archived_at IS NULL",
                      (now_iso(), listing_id))

    def update(self, listing_id: int, *, label: str | None = None, enabled: bool | None = None,
               account_id: int | None = None, unlink: bool = False) -> None:
        row = self.db.one("SELECT platform FROM app_store_listings WHERE id=? AND archived_at IS NULL", (listing_id,))
        if row is None:
            raise AppStoreError("Mağaza kaydı bulunamadı")
        if account_id is not None and self.accounts.get(account_id)["platform"] != row["platform"]:
            raise AppStoreError("Seçilen hesap bu mağazaya ait değil")
        with self.db.tx() as c:
            if label is not None:
                c.execute("UPDATE app_store_listings SET label=? WHERE id=?", (label.strip() or None, listing_id))
            if enabled is not None:
                c.execute("UPDATE app_store_listings SET enabled=? WHERE id=?", (1 if enabled else 0, listing_id))
            if account_id is not None or unlink:
                c.execute("UPDATE app_store_listings SET account_id=?, remote_id=NULL WHERE id=?",
                          (None if unlink else account_id, listing_id))

    # --- kontrol -----------------------------------------------------------------------------------
    def _make_client(self) -> Any:
        import httpx2

        return httpx2.Client(timeout=httpx2.Timeout(20.0, connect=10.0), follow_redirects=True,
                             headers={"User-Agent": USER_AGENT})

    def _store_snapshot(self, listing: dict[str, Any], data: dict[str, Any]) -> None:
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO app_store_snapshots(listing_id, checked_at, source, published, name, version,"
                " last_updated, rating, rating_count, price, currency, store_url, error, raw_json) VALUES"
                " (?, ?, 'public', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (listing["id"], now_iso(), data.get("published"), data.get("name"), data.get("version"),
                 data.get("last_updated"), data.get("rating"), data.get("rating_count"), data.get("price"),
                 data.get("currency"), data.get("store_url"), data.get("error"),
                 json.dumps(data, ensure_ascii=False, default=str)),
            )
        alerts = SiteAlerts(self.svc)
        target = f"{listing['platform']}:{listing['store_id']}"
        label = listing.get("label") or listing["store_id"]
        # "Kalkmış" yalnız daha önce yayında görülmüş ya da resmi hesabı bağlı olmayan (yazım hatası ayırt
        # edilemeyen) uygulama için denir. Resmi hesaba bağlı, hiç yayında görülmemiş uygulama henüz yayınlanmamıştır
        # (ilk inceleme, kapalı test); onun durumu Uygulamalar ekranındaki resmi durumdan izlenir.
        account = self.db.scalar("SELECT account_id FROM app_store_listings WHERE id=?", (listing["id"],))
        seen = self.db.scalar("SELECT count(*) FROM app_store_snapshots WHERE listing_id=? AND published=1",
                              (listing["id"],))
        if data.get("published") is False and account is not None and not seen:
            alerts.resolve(listing["project_id"], "appstore_removed", target)
        elif data.get("published") is False:
            alerts.open(listing["project_id"], "appstore_removed", "critical",
                        f"Uygulama mağazadan kalkmış görünüyor: {label}", target=target,
                        detail_tr="Mağaza sayfası bulunamadı (404/sonuç yok). Mağazadan kaldırılmış ya da "
                                  "paket adı/bundle id hatalı olabilir.")
        elif data.get("published") is True:
            alerts.resolve(listing["project_id"], "appstore_removed", target)

    def check_one(self, listing_id: int, *, client: Any = None) -> dict[str, Any]:
        listing = self.db.one("SELECT id, project_id, platform, store_id, label, enabled FROM app_store_listings"
                              " WHERE id=?", (listing_id,))
        if listing is None:
            raise AppStoreError("Mağaza kaydı bulunamadı")
        own_client = client is None
        http_client = client or self._make_client()
        try:
            data = fetch_listing(listing["platform"], listing["store_id"], http_client)
        finally:
            if own_client:
                http_client.close()
        self._store_snapshot(listing, data)
        return _row_with_snapshot(self.db, listing)

    def check_due(self, *, ctx: JobContext | None = None, client: Any = None) -> dict[str, Any]:
        """Tüm etkin kayıtları kontrol eder (günlük iş). Mağaza başına en az 1.5 sn aralık — nezaket bütçesi."""
        listings = self.db.query(
            "SELECT id, project_id, platform, store_id, label FROM app_store_listings WHERE enabled=1"
            " AND archived_at IS NULL ORDER BY platform, store_id")
        if not listings:
            return {"checked": 0, "removed": 0, "failed": 0}
        budgets = Budgets(concurrency=1, min_interval_ms=1500)
        stop = threading.Event()
        own_client = client is None
        client = client or self._make_client()
        checked = removed = failed = 0
        try:
            for i, listing in enumerate(listings):
                if ctx is not None:
                    ctx.check_cancel()
                    ctx.progress((i + 1) / len(listings), f"{i + 1}/{len(listings)}: {listing['store_id']}")
                key = _BUDGET_KEY.get(listing["platform"], listing["platform"])
                if not budgets.acquire(key, stop):
                    continue
                t0 = time.monotonic()
                data = fetch_listing(listing["platform"], listing["store_id"], client)
                budgets.release(key, 200 if data.get("error") is None else 0, int((time.monotonic() - t0) * 1000))
                self._store_snapshot(listing, data)
                checked += 1
                if data.get("published") is False:
                    removed += 1
                elif data.get("error"):
                    failed += 1
        finally:
            if own_client:
                client.close()
        return {"checked": checked, "removed": removed, "failed": failed}
