# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console: Pasifik saati, veri yazma, kota defteri, fırsat motoru, API uçları."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from pcc.gsc import compare, opportunities, quota
from pcc.gsc.client import FakeGscClient, GscError
from pcc.gsc.ingest import ingest_page_daily, ingest_query_daily, ingest_site_totals
from pcc.gsc.service import GscServiceError
from pcc.services import Services
from pcc.timeutil import pacific_date, pacific_minute_bucket

PROPERTY = "sc-domain:ornek.com"


def make_project(svc: Services, *, with_gsc: bool = True) -> int:
    connections = [{"kind": "gsc", "config": {"property": PROPERTY}}] if with_gsc else []
    return svc.projects.create({"name": "Örnek", "primary_domain": "ornek.com",
                                "connections": connections})["id"]


# --- Pasifik saati ----------------------------------------------------------------------------------


def test_pacific_date_crosses_utc_midnight() -> None:
    # 03:30 UTC = önceki günün 19:30'u (PST, UTC-8) ya da 20:30'u (PDT, UTC-7) — her iki durumda da bir gün geri.
    at = datetime(2026, 1, 15, 3, 30, tzinfo=UTC)
    assert pacific_date(at) == "2026-01-14"


def test_pacific_date_dst_summer() -> None:
    # Temmuz'da PDT (UTC-7): 06:30 UTC hâlâ önceki günün akşamı.
    at = datetime(2026, 7, 15, 6, 30, tzinfo=UTC)
    assert pacific_date(at) == "2026-07-14"


def test_pacific_minute_bucket_format() -> None:
    at = datetime(2026, 1, 15, 20, 5, tzinfo=UTC)
    bucket = pacific_minute_bucket(at)
    assert bucket == "2026-01-15T12:05"


# --- veri yazma: site toplamı ile sayfa toplamları ayrı saklanır ------------------------------------


def test_site_totals_and_page_daily_are_independent(svc: Services) -> None:
    pid = make_project(svc)
    ingest_page_daily(svc.db, pid, PROPERTY, [
        {"date": "2026-01-01", "page": "https://ornek.com/a", "clicks": 10, "impressions": 100,
         "ctr": 0.1, "position": 5.0},
        {"date": "2026-01-01", "page": "https://ornek.com/b", "clicks": 5, "impressions": 100,
         "ctr": 0.05, "position": 8.0},
    ])
    ingest_site_totals(svc.db, pid, PROPERTY, [
        {"date": "2026-01-01", "clicks": 12, "impressions": 150, "ctr": 0.08, "position": 6.0},
    ])
    pages = svc.db.query("SELECT SUM(clicks) AS c, SUM(impressions) AS i FROM gsc_page_daily WHERE project_id=?",
                         (pid,))[0]
    site = svc.db.one("SELECT clicks, impressions FROM gsc_site_totals WHERE project_id=?", (pid,))
    assert pages["c"] == 15 and pages["i"] == 200
    assert site["clicks"] == 12 and site["impressions"] == 150
    assert (pages["c"], pages["i"]) != (site["clicks"], site["impressions"])


def test_ingest_upsert_updates_existing_row(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-01-01", "query": "umre paketleri", "clicks": 1, "impressions": 10,
                         "ctr": 0.1, "position": 9.0}])
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-01-01", "query": "umre paketleri", "clicks": 3, "impressions": 20,
                         "ctr": 0.15, "position": 7.0}])
    rows = svc.db.query("SELECT * FROM gsc_query_daily WHERE project_id=?", (pid,))
    assert len(rows) == 1
    assert rows[0]["clicks"] == 3 and rows[0]["impressions"] == 20


# --- kota defteri -------------------------------------------------------------------------------------


def test_quota_reserve_blocks_over_minute_limit(svc: Services) -> None:
    at = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    quota.reserve(svc.db, PROPERTY, quota.MINUTE_LIMIT, at=at)
    with pytest.raises(quota.QuotaExceeded):
        quota.reserve(svc.db, PROPERTY, 1, at=at)
    remaining = quota.remaining(svc.db, PROPERTY, at=at)
    assert remaining["minute_remaining"] == 0
    assert remaining["daily_remaining"] == quota.DAILY_LIMIT - quota.MINUTE_LIMIT


def test_quota_reserve_blocks_over_daily_limit(svc: Services) -> None:
    # Dört farklı dakikada (her biri dakika limitinin altında) günlük limite ulaşılır.
    chunk = quota.DAILY_LIMIT // 4
    for minute in range(4):
        at = datetime(2026, 1, 15, 12, minute, tzinfo=UTC)
        quota.reserve(svc.db, PROPERTY, chunk, at=at)
    with pytest.raises(quota.QuotaExceeded):
        quota.reserve(svc.db, PROPERTY, 1, at=datetime(2026, 1, 15, 12, 10, tzinfo=UTC))


def test_quota_does_not_change_state_when_rejected(svc: Services) -> None:
    at = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    quota.reserve(svc.db, PROPERTY, 10, at=at)
    with pytest.raises(quota.QuotaExceeded):
        quota.reserve(svc.db, PROPERTY, quota.MINUTE_LIMIT, at=at)
    remaining = quota.remaining(svc.db, PROPERTY, at=at)
    assert remaining["minute_remaining"] == quota.MINUTE_LIMIT - 10


# --- fırsat motoru: minimum eşik altı sinyaller sayılmaz ------------------------------------------------


def test_low_impression_query_is_not_an_opportunity(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-02-01", "query": "az gösterim", "clicks": 0, "impressions": 3,
                         "ctr": 0.0, "position": 5.0}])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["low_ctr"] == 0 and found["position_4_10"] == 0


def test_low_ctr_opportunity_detected_above_threshold(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-02-01", "query": "yuksek gosterim dusuk ctr", "clicks": 1,
                         "impressions": 500, "ctr": 0.002, "position": 4.0}])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["low_ctr"] == 1
    assert found["position_4_10"] == 1
    rows = svc.db.query("SELECT * FROM gsc_opportunities WHERE project_id=? AND kind='low_ctr'", (pid,))
    assert len(rows) == 1 and rows[0]["status"] == "open"


def test_opportunity_fingerprint_is_stable_across_runs(svc: Services) -> None:
    pid = make_project(svc)
    rows = [{"date": "2026-02-01", "query": "yuksek gosterim dusuk ctr", "clicks": 1, "impressions": 500,
            "ctr": 0.002, "position": 4.0}]
    ingest_query_daily(svc.db, pid, PROPERTY, rows)
    opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    count = svc.db.scalar("SELECT count(*) FROM gsc_opportunities WHERE project_id=? AND kind='low_ctr'", (pid,))
    assert count == 1


def test_traffic_drop_requires_previous_period_data(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-02-07", "query": "dusen sorgu", "clicks": 1, "impressions": 50,
                         "ctr": 0.02, "position": 6.0}])
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-01-27", "query": "dusen sorgu", "clicks": 20, "impressions": 100,
                         "ctr": 0.2, "position": 3.0}])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["traffic_drop"] == 1
    assert found["rank_drop"] == 1


def test_new_and_lost_query(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-02-07", "query": "yeni sorgu", "clicks": 2, "impressions": 15,
                         "ctr": 0.13, "position": 9.0}])
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-01-27", "query": "kaybolan sorgu", "clicks": 5, "impressions": 30,
                         "ctr": 0.16, "position": 5.0}])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["new_query"] == 1
    assert found["lost_query"] == 1


def test_cannibalization_needs_two_pages(svc: Services) -> None:
    pid = make_project(svc)
    start, end = compare.period_range("2026-02-08", 7)
    from pcc.gsc.ingest import ingest_page_query

    ingest_query_daily(svc.db, pid, PROPERTY, [{"date": "2026-02-07", "query": "cakisan sorgu", "clicks": 5,
                                                "impressions": 35, "ctr": 0.14, "position": 6.5}])
    ingest_page_query(svc.db, pid, PROPERTY, start, end, [
        {"page": "https://ornek.com/a", "query": "cakisan sorgu", "clicks": 3, "impressions": 20,
         "ctr": 0.15, "position": 6.0},
        {"page": "https://ornek.com/b", "query": "cakisan sorgu", "clicks": 2, "impressions": 15,
         "ctr": 0.13, "position": 7.0},
    ])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["cannibalization"] == 1


def test_index_anomaly_for_uncrawled_gsc_page(svc: Services) -> None:
    pid = make_project(svc)
    ingest_page_daily(svc.db, pid, PROPERTY,
                      [{"date": "2026-02-01", "page": "https://ornek.com/bilinmeyen", "clicks": 5,
                        "impressions": 40, "ctr": 0.12, "position": 4.0}])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["index_anomaly"] == 1


def test_jump_link_fragments_are_the_same_page(svc: Services) -> None:
    """Google atlama bağlantılarını (#bölüm) ayrı adres raporlar: taranmış sayfanın parçası anomali değildir,
    eski sürümün açtığı #'li kayıt silinmeden "yok sayıldı"ya alınır; yamyamlaşmada tek sayfa sayılır."""
    from pcc.gsc.ingest import ingest_page_query

    pid = make_project(svc)
    now = "2026-02-01T00:00:00Z"
    with svc.db.tx() as c:
        c.execute("INSERT INTO pages(project_id, url, path, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                  (pid, "https://ornek.com/blog/hava-durumu", "/blog/hava-durumu", now, now))
        c.execute("INSERT INTO gsc_opportunities(project_id, property, kind, fingerprint, severity, title_tr,"
                  " detail_json, metrics_json, status, opened_at, last_seen_at, created_at, updated_at)"
                  " VALUES (?, ?, 'index_anomaly', 'eski', 'medium', 'eski', ?, '{}', 'open', ?, ?, ?, ?)",
                  (pid, PROPERTY, '{"page": "https://ornek.com/blog/hava-durumu#ocak"}', now, now, now, now))
    ingest_page_daily(svc.db, pid, PROPERTY, [
        {"date": "2026-02-02", "page": "https://ornek.com/blog/hava-durumu#%D8%B7%D9%82%D8%B3", "clicks": 1,
         "impressions": 30, "ctr": 0.03, "position": 5.0},
        {"date": "2026-02-02", "page": "https://ornek.com/blog/hava-durumu#ocak", "clicks": 0,
         "impressions": 12, "ctr": 0.0, "position": 6.0},
    ])
    start, end = compare.period_range("2026-02-08", 7)
    ingest_page_query(svc.db, pid, PROPERTY, start, end, [
        {"page": "https://ornek.com/blog/hava-durumu", "query": "hava durumu", "clicks": 1, "impressions": 20,
         "ctr": 0.05, "position": 5.0},
        {"page": "https://ornek.com/blog/hava-durumu#ocak", "query": "hava durumu", "clicks": 0,
         "impressions": 9, "ctr": 0.0, "position": 6.0},
    ])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["index_anomaly"] == 0
    assert found["cannibalization"] == 0
    assert found["index_anomaly_fragment_ignored"] == 1
    row = svc.db.one("SELECT status FROM gsc_opportunities WHERE fingerprint='eski'")
    assert row["status"] == "ignored"


def _q(date: str, query: str, clicks: int, impressions: int, position: float) -> dict[str, Any]:
    return {"date": date, "query": query, "clicks": clicks, "impressions": impressions,
            "ctr": clicks / impressions, "position": position}


def test_window_ends_at_last_data_day_not_today(svc: Services) -> None:
    """Search Console 2-3 gün geriden gelir: son günleri boş "bu hafta" dolu "geçen hafta"yla karşılaşırsa her
    sorgu düşmüş görünür. Pencere son veri gününe dayanır."""
    pid = make_project(svc)
    # Her gün aynı trafik; veri 5 Şubat'ta bitiyor, "bugün" 8 Şubat.
    rows = [_q(f"2026-01-{d:02d}", "sabit sorgu", 3, 40, 4.0) for d in range(22, 32)]
    rows += [_q(f"2026-02-{d:02d}", "sabit sorgu", 3, 40, 4.0) for d in range(1, 6)]
    ingest_query_daily(svc.db, pid, PROPERTY, rows)
    assert opportunities.data_end(svc.db, pid, PROPERTY, "2026-02-08") == "2026-02-06"
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["traffic_drop"] == 0
    assert found["rank_drop"] == 0
    assert found["lost_query"] == 0


def test_no_data_detects_nothing(svc: Services) -> None:
    pid = make_project(svc)
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert sum(found.values()) == 0


def test_small_click_counts_and_deep_positions_are_not_alarms(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY, [
        _q("2026-01-30", "tek tik", 2, 40, 5.0), _q("2026-02-07", "tek tik", 1, 20, 5.0),
        _q("2026-02-07", "derin sorgu", 0, 300, 34.0),
    ])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["traffic_drop"] == 0
    assert found["low_ctr"] == 0


def test_ignored_stays_ignored_and_gone_signal_is_resolved(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY, [_q("2026-02-07", "dusuk ctr", 0, 200, 3.0),
                                               _q("2026-02-07", "gecici", 0, 60, 7.0)])
    opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    low = svc.db.one("SELECT id FROM gsc_opportunities WHERE kind='low_ctr' AND title_tr LIKE '%dusuk ctr%'")
    svc.gsc.transition_opportunity(low["id"], "ignored")
    # Ertesi gün: 'dusuk ctr' sürüyor, 'gecici' artık yok.
    ingest_query_daily(svc.db, pid, PROPERTY, [_q("2026-02-08", "dusuk ctr", 0, 200, 3.0)])
    with svc.db.tx() as c:
        c.execute("DELETE FROM gsc_query_daily WHERE query='gecici'")
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-09", days=7)
    assert svc.db.one("SELECT status FROM gsc_opportunities WHERE id=?", (low["id"],))["status"] == "ignored"
    gone = svc.db.query("SELECT status, resolved_at FROM gsc_opportunities WHERE title_tr LIKE '%gecici%'")
    assert gone and all(r["status"] == "resolved" and r["resolved_at"] for r in gone)
    assert found["closed"] == len(gone)


def test_www_variant_of_crawled_page_is_not_anomaly(svc: Services) -> None:
    pid = make_project(svc)
    now = "2026-02-01T00:00:00Z"
    with svc.db.tx() as c:
        c.execute("INSERT INTO pages(project_id, url, path, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
                  (pid, "https://ornek.com/sehir/ankara", "/sehir/ankara", now, now))
    ingest_page_daily(svc.db, pid, PROPERTY, [
        {"date": "2026-02-07", "page": "https://www.ornek.com/sehir/ankara", "clicks": 1, "impressions": 30,
         "ctr": 0.03, "position": 5.0},
        {"date": "2026-02-07", "page": "https://www.ornek.com/taranmamis", "clicks": 1, "impressions": 30,
         "ctr": 0.03, "position": 5.0},
    ])
    found = opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert found["index_anomaly"] == 1


# --- servis / API --------------------------------------------------------------------------------------


def test_comparison_requires_gsc_connection(svc: Services) -> None:
    pid = make_project(svc, with_gsc=False)
    with pytest.raises(GscServiceError):
        svc.gsc.comparison(pid)


def test_sync_project_raises_while_real_api_disabled(svc: Services) -> None:
    pid = make_project(svc)
    with pytest.raises(GscServiceError):
        svc.gsc.sync_project(pid)


def test_sync_project_with_fake_client_ingests_and_detects(svc: Services) -> None:
    pid = make_project(svc)
    svc.gsc.client = FakeGscClient(rows={
        "date,page": [{"date": "2026-02-01", "page": "https://ornek.com/a", "clicks": 10, "impressions": 200,
                      "ctr": 0.05, "position": 5.0}],
        "date,query": [{"date": "2026-02-01", "query": "umre paketleri", "clicks": 1, "impressions": 400,
                       "ctr": 0.0025, "position": 4.0}],
        "page,query": [{"page": "https://ornek.com/a", "query": "umre paketleri", "clicks": 10,
                       "impressions": 200, "ctr": 0.05, "position": 5.0}],
        "date,country": [{"date": "2026-02-01", "country": "tur", "clicks": 10, "impressions": 200,
                         "ctr": 0.05, "position": 5.0}],
        "date,device": [{"date": "2026-02-01", "device": "MOBILE", "clicks": 10, "impressions": 200,
                        "ctr": 0.05, "position": 5.0}],
        "searchAppearance": [{"searchAppearance": "PRODUCT_SNIPPETS", "clicks": 3, "impressions": 90,
                              "ctr": 0.033, "position": 4.0}],
        "date|searchAppearance=PRODUCT_SNIPPETS": [{"date": "2026-02-01", "clicks": 3, "impressions": 90,
                                                    "ctr": 0.033, "position": 4.0}],
        "date": [{"date": "2026-02-01", "clicks": 12, "impressions": 220, "ctr": 0.055, "position": 5.2}],
    })
    from unittest.mock import patch

    with patch("pcc.timeutil.utcnow", return_value=datetime(2026, 2, 8, 12, 0, tzinfo=UTC)):
        result = svc.gsc.sync_project(pid, days=28)
    assert result["ingested"]["page_daily"] == 1
    assert result["ingested"]["site_totals"] == 1
    assert result["ingested"]["search_appearance"] == 1
    assert svc.db.scalar("SELECT count(*) FROM gsc_dim_daily WHERE project_id=?", (pid,)) == 3
    row = svc.db.one("SELECT date, value, impressions FROM gsc_dim_daily WHERE project_id=? AND"
                     " dimension='searchAppearance'", (pid,))
    assert dict(row) == {"date": "2026-02-01", "value": "PRODUCT_SNIPPETS", "impressions": 90}


def test_fake_client_rejects_search_appearance_with_another_dimension() -> None:
    """Canlıda (16-17.10) her projenin senkronu HTTP 400 ile düşüyordu: Google searchAppearance'ı tarih dahil hiçbir
    boyutla birlikte gruplamaz. Sahte istemci aynı kuralı uygular; senkron bu biçime dönerse testler kırılır."""
    with pytest.raises(GscError, match="search appearance"):
        FakeGscClient().analytics(PROPERTY, "2026-02-01", "2026-02-28", ["date", "searchAppearance"])
    assert FakeGscClient().analytics(PROPERTY, "2026-02-01", "2026-02-28", ["searchAppearance"]) == []


def test_sync_project_keeps_main_data_when_search_appearance_fails(svc: Services) -> None:
    """Arama görünümü yan kırılımdır: alınamazsa senkron düşmez; sayısı 'ölçülmedi' (None) kalır, 0 yazılmaz."""

    class AppearanceDown(FakeGscClient):
        def analytics(self, property_: str, start: str, end: str, dimensions: list[str], **kw: Any
                      ) -> list[dict[str, Any]]:
            if "searchAppearance" in dimensions:
                raise GscError("Search Console yanıt vermedi")
            return super().analytics(property_, start, end, dimensions, **kw)

    pid = make_project(svc)
    svc.gsc.client = AppearanceDown(rows={
        "date": [{"date": "2026-02-01", "clicks": 12, "impressions": 220, "ctr": 0.055, "position": 5.2}]})
    from unittest.mock import patch

    with patch("pcc.timeutil.utcnow", return_value=datetime(2026, 2, 8, 12, 0, tzinfo=UTC)):
        result = svc.gsc.sync_project(pid, days=28)
    assert result["ingested"]["site_totals"] == 1
    assert result["ingested"]["search_appearance"] is None


def test_sync_project_notifies_once_for_newly_opened_high_severity_opportunity(svc: Services) -> None:
    """Faz 26: fırsat motoru zaten tespit ediyordu (`opportunities.detect`) ama hiç bildirime dönüşmüyordu.
    Yüksek önemli (impressions>=500) yeni bir fırsat tek özet bildirime dönüşür; aynı fırsatın ikinci senkronda
    yeniden görülmesi (yalnızca last_seen_at güncellenir) ikinci bir bildirim üretmez."""
    pid = make_project(svc)
    svc.gsc.client = FakeGscClient(rows={
        "date,query": [{"date": "2026-02-01", "query": "onemli sorgu", "clicks": 1, "impressions": 600,
                       "ctr": 0.0017, "position": 4.0}],
        "date": [{"date": "2026-02-01", "clicks": 1, "impressions": 600, "ctr": 0.0017, "position": 4.0}],
    })
    from unittest.mock import patch

    with patch("pcc.timeutil.utcnow", return_value=datetime(2026, 2, 8, 12, 0, tzinfo=UTC)):
        svc.gsc.sync_project(pid, days=28)
        notes = svc.notifications.list()
        assert len(notes) == 1 and notes[0]["kind"] == "gsc.opportunity_opened"
        assert svc.db.scalar("SELECT count(*) FROM gsc_opportunities WHERE project_id=? AND severity='high'",
                             (pid,)) >= 1
        svc.gsc.sync_project(pid, days=28)  # aynı fırsatlar yeniden görülür, yeni açılan yok
    assert len(svc.notifications.list()) == 1


def test_sync_all_job_covers_all_gsc_projects_and_skips_errors(svc: Services) -> None:
    """Faz 26: `gsc.sync_all` tüm GSC-bağlı projelerde senkron dener; birinin hatası (bağlantı/kota/ağ)
    diğerlerini durdurmaz, bağlı olmayan proje hiç denenmez."""
    from types import SimpleNamespace

    from pcc.gsc.jobs import sync_all_job

    def gsc_project(domain: str) -> int:
        conn = [{"kind": "gsc", "config": {"property": f"sc-domain:{domain}"}}]
        return svc.projects.create({"name": domain, "primary_domain": domain, "connections": conn})["id"]

    ok_pid = gsc_project("tamam.com")
    broken_pid = gsc_project("bozuk.com")
    svc.projects.create({"name": "Bagsiz", "primary_domain": "bagsiz.com", "connections": []})
    svc.gsc.client = FakeGscClient(rows={"date": [{"date": "2026-02-01", "clicks": 1, "impressions": 20,
                                                   "ctr": 0.05, "position": 5.0}]})
    real_sync = svc.gsc.sync_project

    def fake_sync(pid, *, ctx=None, days=28):
        if pid == broken_pid:
            raise GscServiceError("deneme hatası")
        return real_sync(pid, ctx=ctx, days=days)

    svc.gsc.sync_project = fake_sync  # type: ignore[method-assign]
    ctx = SimpleNamespace(svc=svc, log=lambda *a, **k: None)
    result = sync_all_job(ctx)
    assert result["synced"] == [ok_pid]
    assert result["failed"] == [{"project_id": broken_pid, "error_tr": "deneme hatası"}]


def test_real_client_disabled_by_default() -> None:
    from pcc.gsc.client import DisabledGscClient

    with pytest.raises(GscError):
        DisabledGscClient().analytics("sc-domain:ornek.com", "2026-01-01", "2026-01-02", ["date"])


def test_opportunity_transition_to_resolved(svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-02-01", "query": "yuksek gosterim dusuk ctr", "clicks": 1,
                         "impressions": 500, "ctr": 0.002, "position": 4.0}])
    opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    opp = svc.db.one("SELECT id FROM gsc_opportunities WHERE project_id=?", (pid,))
    updated = svc.gsc.transition_opportunity(opp["id"], "resolved")
    assert updated["status"] == "resolved" and updated["detail"]["query"] == "yuksek gosterim dusuk ctr"


def test_sitemap_submission_requires_decision_actor(svc: Services) -> None:
    pid = make_project(svc)
    req = svc.gsc.request_sitemap_submission(pid, "https://ornek.com/sitemap.xml")
    assert req["status"] == "pending_approval"
    decided = svc.gsc.decide_sitemap_submission(req["id"], True, decided_by="murat")
    assert decided["status"] == "approved" and decided["decided_by"] == "murat"
    with pytest.raises(GscServiceError):
        svc.gsc.decide_sitemap_submission(req["id"], True, decided_by="murat")


def test_api_sync_endpoint_enqueues_job(client, svc: Services) -> None:
    pid = make_project(svc)
    r = client.post(f"/api/projects/{pid}/gsc/sync", json={"days": 28})
    assert r.status_code == 200
    assert r.json()["created"] is True


def test_api_opportunities_endpoint(client, svc: Services) -> None:
    pid = make_project(svc)
    ingest_query_daily(svc.db, pid, PROPERTY,
                       [{"date": "2026-02-01", "query": "yuksek gosterim dusuk ctr", "clicks": 1,
                         "impressions": 500, "ctr": 0.002, "position": 4.0}])
    opportunities.detect(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    r = client.get(f"/api/projects/{pid}/gsc/opportunities")
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_api_quota_endpoint(client, svc: Services) -> None:
    pid = make_project(svc)
    r = client.get(f"/api/projects/{pid}/gsc/quota")
    assert r.status_code == 200
    body = r.json()
    assert body["minute_remaining"] == quota.MINUTE_LIMIT


def test_compare_period_without_data_is_not_zero(svc: Services) -> None:
    pid = make_project(svc)
    ingest_site_totals(svc.db, pid, PROPERTY, [
        {"date": "2026-02-01", "clicks": 0, "impressions": 40, "ctr": 0.0, "position": 9.0},
        {"date": "2026-02-02", "clicks": 3, "impressions": 60, "ctr": 0.05, "position": 8.0},
    ])
    out = compare.compare(svc.db, pid, PROPERTY, end_date="2026-02-08", days=7)
    assert out["current"]["clicks"] == 3 and out["current"]["impressions"] == 100
    assert out["current"]["days_with_data"] == 2
    assert out["current"]["last_day"] == "2026-02-07", "bitiş günü dahil değildir; gösterilen son gün bir öncekidir"
    # Geçen yılın aynı döneminde hiç veri yok: "0 tıklama" değil "ölçülmedi" (kural 6).
    assert out["year_over_year"]["clicks"] is None and out["year_over_year"]["impressions"] is None
    assert out["year_over_year"]["days_with_data"] == 0
