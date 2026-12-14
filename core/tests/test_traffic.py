# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Trafik sayfası (Faz 29): çok motorlu özet, uyarılar, site ayrıntısı, kırılımlar, dizin özeti, olaylar, veri
gelişleri ve elle başlatılan işler. Ölçülmemiş değer hiçbir yerde 0/sağlıklı dönmez (kural 6)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pcc.gsc import panel
from pcc.gsc.client import FakeGscClient
from pcc.gsc.ingest import ingest_site_totals
from pcc.services import Services
from pcc.timeutil import iso, now_iso, utcnow
from test_indexing import add_page

END = date(2026, 10, 14)
ALFA = "sc-domain:alfa.com"
BETA = "https://beta.com/"
BING_ALFA = "https://alfa.com/"
WINDOW = {"start": "2026-09-17", "end": "2026-10-14", "prev_start": "2026-08-20", "prev_end": "2026-09-16"}


def make_project(svc: Services, name: str, domain: str, prop: str | None = None) -> int:
    connections = [{"kind": "gsc", "config": {"property": prop}}] if prop else []
    return svc.projects.create({"name": name, "primary_domain": domain, "connections": connections})["id"]


def span(n: int, end: date = END) -> list[str]:
    """`end` gününde biten n gün, eskiden yeniye."""
    return [(end - timedelta(days=n - 1 - i)).isoformat() for i in range(n)]


def add_google(svc: Services, pid: int, prop: str, days: list[str], clicks: int, impressions: int,
               position: float = 8.0) -> None:
    ingest_site_totals(svc.db, pid, prop, [{"date": d, "clicks": clicks, "impressions": impressions,
                                            "ctr": clicks / impressions, "position": position} for d in days])


def add_bing_site(svc: Services, pid: int, site: str = BING_ALFA) -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_sites(engine, site, project_id, verified) VALUES ('bing', ?, ?, 1)", (site, pid))


def add_bing(svc: Services, pid: int, days: list[str], clicks: int, impressions: int, site: str = BING_ALFA) -> None:
    with svc.db.tx() as c:
        for d in days:
            c.execute("INSERT INTO engine_traffic_daily(project_id, engine, site, date, clicks, impressions,"
                      " fetched_at) VALUES (?, 'bing', ?, ?, ?, ?, ?)", (pid, site, d, clicks, impressions, now_iso()))


def ago(days: int) -> str:
    return iso(utcnow() - timedelta(days=days))


@pytest.fixture
def sites(svc: Services) -> dict[str, int]:
    """Alfa: tıklama yarıya indi (önceki 28 gün 10/gün, bu 28 gün 5/gün, son gün 7). Beta: değişmedi (20/gün)."""
    alfa = make_project(svc, "Alfa", "alfa.com", ALFA)
    add_google(svc, alfa, ALFA, span(28, END - timedelta(days=28)), 10, 300)
    add_google(svc, alfa, ALFA, span(27, END - timedelta(days=1)), 5, 150)
    add_google(svc, alfa, ALFA, [END.isoformat()], 7, 160)
    beta = make_project(svc, "Beta", "beta.com", BETA)
    add_google(svc, beta, BETA, span(56), 20, 400, position=5.0)
    return {"alfa": alfa, "beta": beta}


# --- özet ------------------------------------------------------------------------------------------------------
def test_overview_totals_window_and_last_day(client: TestClient, sites: dict[str, int]) -> None:
    r = client.get("/api/gsc/panel", params={"days": 28})
    assert r.status_code == 200
    data = r.json()
    assert data["empty"] is False
    assert data["engines"] == ["google"] and data["available_engines"] == ["google"]
    assert data["window"] == WINDOW
    assert len(data["dates"]) == 28 and data["dates"][-1] == "2026-10-14"
    assert data["total"]["current"]["clicks"] == 27 * 5 + 7 + 28 * 20
    assert data["total"]["previous"]["clicks"] == 28 * 10 + 28 * 20
    assert data["total"]["last_day"]["date"] == "2026-10-14"
    assert (data["total"]["last_day"]["clicks"], data["total"]["last_day"]["prev_clicks"]) == (27, 25)
    alfa, beta = data["sites"]
    assert (alfa["name"], beta["name"]) == ("Alfa", "Beta")
    assert (alfa["kind"], beta["kind"]) == ("domain", "prefix")
    assert alfa["current"]["position"] == pytest.approx(8.0)
    assert alfa["last_day"]["record_clicks"] is False
    # Beta her gün 20 tıklama: son gün kayıtlardaki en yüksek güne eşit → rekor.
    assert beta["last_day"]["record_clicks"] is True
    # Kural 6: denetim/sayfa verisi hiç okunmadı → None (0 değil).
    assert alfa["index"] is None and alfa["pages_with_impressions"] is None and alfa["last_sync_at"] is None
    assert alfa["site_pages"] is None


def test_overview_warnings_follow_gsc_panel_thresholds(svc: Services, sites: dict[str, int]) -> None:
    alfa, beta = panel.overview(svc, days=28)["sites"]
    assert [(w["level"], w["code"], w["text"]) for w in alfa["warnings"]] == [
        ("critical", "google:clicks_drop", "Tıklamalar %49 düştü"),
        ("serious", "google:impressions_drop", "Gösterimler %50 düştü"),
        ("warning", "google:sitemap_missing", "Sitemap gönderilmemiş"),
    ]
    assert [w["code"] for w in beta["warnings"]] == ["google:sitemap_missing"]


def test_overview_period_length(client: TestClient, sites: dict[str, int]) -> None:
    data = client.get("/api/gsc/panel", params={"days": 7}).json()
    assert data["window"] == {"start": "2026-10-08", "end": "2026-10-14", "prev_start": "2026-10-01",
                              "prev_end": "2026-10-07"}
    alfa = data["sites"][0]
    assert (alfa["current"]["clicks"], alfa["previous"]["clicks"]) == (6 * 5 + 7, 7 * 5)
    assert client.get("/api/gsc/panel", params={"days": 3}).status_code == 422
    assert client.get("/api/gsc/panel", params={"engine": "duckduckgo"}).status_code == 422


def test_overview_with_bing_prefixes_warnings_and_keeps_position_google_only(svc: Services,
                                                                               sites: dict[str, int]) -> None:
    add_bing_site(svc, sites["alfa"])
    add_bing(svc, sites["alfa"], span(56), 2, 50)
    data = panel.overview(svc, days=28)
    assert data["engines"] == ["google", "bing"]
    alfa = data["sites"][0]
    assert set(alfa["engines"]) == {"google", "bing"}
    assert alfa["engines"]["bing"]["current"]["clicks"] == 56
    assert alfa["engines"]["bing"]["current"]["position"] is None  # Bing günlük pozisyon vermez
    assert alfa["current"]["clicks"] == 27 * 5 + 7 + 56
    # Pozisyon yalnız pozisyonu bilinen (Google) gösterimlerle ağırlıklı.
    assert alfa["current"]["position"] == pytest.approx(8.0)
    assert alfa["current"]["position_impressions"] == 27 * 150 + 160
    texts = [w["text"] for w in alfa["warnings"]]
    assert texts[0] == "Google: Tıklamalar %49 düştü"
    assert "Bing: Sitemap gönderilmemiş" in texts
    assert set(data["total"]["engines"]) == {"google", "bing"}

    only = panel.overview(svc, days=28, engine="bing")
    assert only["engines"] == ["bing"] and [s["name"] for s in only["sites"]] == ["Alfa"]
    bing = only["sites"][0]
    assert bing["current"]["clicks"] == 56 and bing["current"]["position"] is None
    assert bing["index"] is None and bing["pages_with_impressions"] is None
    assert [w["text"] for w in bing["warnings"]] == ["Sitemap gönderilmemiş"]


def test_window_ends_on_common_last_day(svc: Services, sites: dict[str, int]) -> None:
    add_bing_site(svc, sites["alfa"])
    add_bing(svc, sites["alfa"], span(40, END - timedelta(days=2)), 2, 50)
    data = panel.overview(svc, days=28)
    assert data["window"]["end"] == "2026-10-12"
    assert data["engine_info"]["bing"]["behind"] is False


def test_engine_far_behind_does_not_pull_window_back(svc: Services, sites: dict[str, int]) -> None:
    add_bing_site(svc, sites["alfa"])
    add_bing(svc, sites["alfa"], span(28, END - timedelta(days=15)), 2, 50)
    data = panel.overview(svc, days=28)
    assert data["window"]["end"] == "2026-10-14"
    assert data["engine_info"]["bing"] == {"name": "Bing", "last_date": "2026-09-29", "sites": 1, "behind": True}
    assert data["engine_info"]["google"]["behind"] is False


def test_overview_empty_states(svc: Services) -> None:
    none = panel.overview(svc)
    assert none["empty"] is True and none["site_count"] == 0 and none["available_engines"] == []
    pid = make_project(svc, "Boş", "bos.com", "sc-domain:bos.com")
    waiting = panel.overview(svc)
    assert waiting["empty"] is True and waiting["site_count"] == 1 and waiting["engines"] == ["google"]
    detail = panel.site_detail(svc, pid)
    assert detail["empty"] is True and detail["name"] == "Boş"


def test_archived_project_is_left_out(client: TestClient, svc: Services, sites: dict[str, int]) -> None:
    svc.projects.update(sites["beta"], {"status": "archived"})
    assert [s["name"] for s in client.get("/api/gsc/panel").json()["sites"]] == ["Alfa"]
    r = client.get(f"/api/gsc/panel/{sites['beta']}")
    assert r.status_code == 400 and "arşiv" in r.json()["detail"]
    assert client.get("/api/gsc/panel/9999").status_code == 400


# --- site ayrıntısı --------------------------------------------------------------------------------------------
def test_site_detail_series_and_unread_engines(client: TestClient, svc: Services, sites: dict[str, int]) -> None:
    add_bing_site(svc, sites["alfa"])
    add_bing(svc, sites["alfa"], span(56), 2, 50)
    data = client.get(f"/api/gsc/panel/{sites['alfa']}").json()
    assert data["empty"] is False
    assert data["property"] == ALFA and data["site_ids"] == {"google": ALFA, "bing": BING_ALFA}
    assert data["window"] == WINDOW
    daily = data["daily"]
    assert len(daily["dates"]) == len(daily["prev_dates"]) == 28
    assert daily["current"]["clicks"][-1] == 7 + 2
    assert daily["previous"]["clicks"][0] == 10 + 2
    assert daily["current"]["position"][-1] == pytest.approx(8.0)
    assert daily["engines"]["bing"]["clicks"][-1] == 2
    assert data["summary"]["project_id"] == sites["alfa"]
    # Kural 6: motorun dizin sayısı hiç okunmadıysa yalnız motor adı döner (0 değil).
    assert data["engine_index"] == {"google": {"engine": "google"}, "bing": {"engine": "bing"}}
    assert data["index"]["summary"] is None and data["index"]["report"] is None
    assert data["index"]["daily_limit"] == 1500 and data["index"]["today_inspected"] == 0
    assert data["sitemaps"] == [] and data["opportunities"] == []

    google_only = client.get(f"/api/gsc/panel/{sites['alfa']}", params={"engine": "google"}).json()
    assert google_only["site_ids"] == {"google": ALFA}
    assert google_only["daily"]["current"]["clicks"][-1] == 7


def test_site_detail_engine_index_reads_reports(svc: Services, sites: dict[str, int]) -> None:
    add_bing_site(svc, sites["alfa"])
    with svc.db.tx() as c:
        for d, n, ex in (((END - timedelta(days=8)).isoformat(), 100, 10), (END.isoformat(), 120, 5)):
            c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, fetched_at)"
                      " VALUES (?, 'bing', ?, ?, ?, ?)", (sites["alfa"], d, n, ex, now_iso()))
    report = panel.site_detail(svc, sites["alfa"])["engine_index"]["bing"]
    assert (report["in_index"], report["excluded"], report["in_index_7"], report["excluded_7"]) == (120, 5, 20, -5)
    assert [h["in_index"] for h in report["history"]] == [100, 120]


# --- kırılımlar ------------------------------------------------------------------------------------------------
class PeriodClient(FakeGscClient):
    """Dönemin (başlangıç, bitiş) günlerine göre satır döner ve çağrıları sayar."""

    def __init__(self, by_period: dict[tuple[str, str], list[dict[str, Any]]]) -> None:
        super().__init__()
        self.by_period = by_period
        self.calls: list[tuple[str, str, str]] = []

    def analytics(self, property_: str, start: str, end: str, dimensions: list[str], *,
                  row_limit: int = 25_000) -> list[dict[str, Any]]:
        self.calls.append((property_, start, end))
        return list(self.by_period.get((start, end), []))[:row_limit]


def query_rows(*rows: tuple[str, int, int, float]) -> list[dict[str, Any]]:
    return [{"query": q, "clicks": c, "impressions": i, "position": p} for q, c, i, p in rows]


@pytest.fixture
def breakdown(svc: Services) -> PeriodClient:
    fake = PeriodClient({
        ("2026-09-17", "2026-10-14"): query_rows(("umre", 50, 500, 3.0), ("hac", 10, 200, 6.0)),
        ("2026-08-20", "2026-09-16"): query_rows(("umre", 40, 450, 4.0), ("kaybolan", 30, 300, 5.0)),
        ("2026-10-14", "2026-10-14"): query_rows(("umre", 4, 40, 3.0)),
        ("2026-10-13", "2026-10-13"): query_rows(("umre", 2, 30, 3.5)),
    })
    svc.gsc.client = fake
    return fake


def test_top_queries_with_previous_period_and_cache(client: TestClient, sites: dict[str, int],
                                                    breakdown: PeriodClient) -> None:
    url = f"/api/gsc/panel/{sites['alfa']}/top"
    data = client.get(url, params={"dimension": "query"}).json()
    assert data["empty"] is False and data["error"] is None and data["window"] == WINDOW
    umre, hac = data["items"]
    assert umre == {"key": "umre", "clicks": 50, "impressions": 500, "ctr": 0.1, "position": 3.0,
                    "prev_clicks": 40, "prev_position": 4.0, "engines": {"google": 50}}
    assert (hac["key"], hac["prev_clicks"], hac["prev_position"]) == ("hac", 0, None)
    assert [c[0] for c in breakdown.calls] == [ALFA, ALFA]
    # 6 saat önbellek: ikinci istek Search Console'a gitmez.
    assert client.get(url, params={"dimension": "query"}).json()["items"] == data["items"]
    assert len(breakdown.calls) == 2
    assert client.get(url, params={"dimension": "country"}).status_code == 422


def test_breakdown_error_is_reported_and_not_cached(svc: Services, sites: dict[str, int],
                                                    breakdown: PeriodClient) -> None:
    add_bing_site(svc, sites["alfa"])
    add_bing(svc, sites["alfa"], span(56), 2, 50)
    data = panel.top(svc, sites["alfa"])
    # Bing anahtarı kayıtlı değil: hata gösterilir, Google satırları yine gelir.
    assert data["error"] == "Bing: Bu Bing sitesi için kayıtlı API anahtarı yok"
    assert [i["key"] for i in data["items"]] == ["umre", "hac"]
    panel.top(svc, sites["alfa"])
    assert len(breakdown.calls) == 4


def test_changes_merge_both_periods(client: TestClient, sites: dict[str, int], breakdown: PeriodClient) -> None:
    data = client.get(f"/api/gsc/panel/{sites['alfa']}/changes",
                      params={"dimension": "query", "scope": "period", "engine": "google"}).json()
    assert data["empty"] is False and data["engines"] == ["google"]
    assert data["row_counts"] == {"current": 2, "previous": 2, "total": 3}
    clicks = data["metrics"]["clicks"]
    # Tamamen kaybolan sorgu da görünür (yalnız en çok tıklananlar değil).
    assert [r["key"] for r in clicks["down"]] == ["kaybolan"]
    assert {r["key"] for r in clicks["up"]} == {"umre", "hac"}
    assert (clicks["breakdown_current"], clicks["breakdown_previous"]) == (60, 70)
    assert data["site_total"]["current"]["clicks"] == 27 * 5 + 7
    assert data["site_total"]["previous"]["clicks"] == 28 * 10


def test_changes_last_day_leaves_bing_out_of_site_total(svc: Services, sites: dict[str, int],
                                                        breakdown: PeriodClient) -> None:
    add_bing_site(svc, sites["alfa"])
    add_bing(svc, sites["alfa"], span(56), 2, 50)
    data = panel.changes(svc, sites["alfa"], scope="day")
    assert data["window"] == {"start": "2026-10-14", "end": "2026-10-14", "prev_start": "2026-10-13",
                              "prev_end": "2026-10-13"}
    assert set(data["unsupported"]) == {"bing"} and data["error"] is None
    assert data["engines"] == ["google"]
    # Kırılımı alınamayan Bing'in tıklamaları site toplamına katılmaz (karşılaştırma adil olsun).
    assert data["site_total"] == {"current": {"clicks": 7, "impressions": 160},
                                  "previous": {"clicks": 5, "impressions": 150}}
    assert [r["key"] for r in data["metrics"]["clicks"]["up"]] == ["umre"]
    with pytest.raises(panel.PanelError):
        panel.changes(svc, sites["alfa"], scope="hafta")


# --- dizin özeti -----------------------------------------------------------------------------------------------
def add_inspection(svc: Services, pid: int, url: str, *, verdict: str | None, coverage: str | None = None,
                   inspected: bool = True, active: int = 1, indexed_at: str | None = None,
                   dropped_at: str | None = None) -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO url_inspection_latest(project_id, url, property, source, inspected_at, verdict,"
                  " coverage_state, legacy_active, indexed_at, dropped_at) VALUES (?, ?, ?, 'pcc', ?, ?, ?, ?, ?, ?)",
                  (pid, url, ALFA, ago(2) if inspected else None, verdict, coverage, active, indexed_at, dropped_at))


def test_index_overview_counts_and_unread_engines(client: TestClient, svc: Services, sites: dict[str, int]) -> None:
    alfa = sites["alfa"]
    add_bing_site(svc, alfa)
    add_inspection(svc, alfa, "https://alfa.com/a1", verdict="PASS", indexed_at=ago(1))
    add_inspection(svc, alfa, "https://alfa.com/a2", verdict="PASS", indexed_at=ago(30))
    add_inspection(svc, alfa, "https://alfa.com/a3", verdict="PASS")
    add_inspection(svc, alfa, "https://alfa.com/a4", verdict="NEUTRAL",
                   coverage="Tarandı - şu anda dizine eklenmiş değil", dropped_at=ago(1))
    add_inspection(svc, alfa, "https://alfa.com/a5", verdict="NEUTRAL", coverage="URL, Google tarafından bilinmiyor")
    add_inspection(svc, alfa, "https://alfa.com/a6", verdict=None, inspected=False)
    add_inspection(svc, alfa, "https://alfa.com/eski", verdict="PASS", active=0)

    data = client.get("/api/gsc/index").json()
    assert data["engines"] == ["google", "bing"]
    first = data["sites"][0]
    assert first["name"] == "Alfa"
    assert {k: first[k] for k in ("total", "inspected", "indexed", "not_indexed", "unknown", "pending", "added7",
                                  "dropped7", "days_left")} == {
        "total": 6, "inspected": 5, "indexed": 3, "not_indexed": 1, "unknown": 1, "pending": 1, "added7": 1,
        "dropped7": 1, "days_left": 1}
    # "Bilinmiyor" bir neden değil; en sık neden listesine girmez.
    assert first["reasons"] == [{"coverage": "Tarandı - şu anda dizine eklenmiş değil", "n": 1}]
    # Kural 6: motorların kendi dizin sayısı okunmadı → rapor da toplam da yok (0 değil).
    assert first["reports"] == {} and data["engine_totals"] == {}
    assert data["totals"]["total"] == 6
    submit = data["submit"]
    assert submit["auto_approve"] is True
    assert submit["google"]["limit"] == 11 and submit["google"]["used"] == 0 and submit["google"]["pending"] == 0
    assert submit["google"]["last_batch"] is None
    assert submit["bing"] == {"sites": 1, "used": 0, "limit": 20, "pending": None, "last_batch": None}


def test_site_pages_count_sitemap_pages_and_their_inspection(svc: Services, sites: dict[str, int]) -> None:
    """Faz 30 ("X sayfada Y dizinde"): sayfa = PCC taramasının sitemap'teki sağlam/yeni sayfaları; dizinde = bunların
    URL Denetimi PASS olanları (sitemap dışı ya da kaldırılmış adres sayılmaz). PCC sitemap'i olmayan projede
    gsc-panel'in sitemap listesi kullanılır."""
    alfa, beta = sites["alfa"], sites["beta"]
    for u in ("a", "b", "c", "d"):
        add_page(svc, alfa, f"https://alfa.com/{u}")
    add_page(svc, alfa, "https://alfa.com/kaldirildi", state="removed")
    add_page(svc, alfa, "https://alfa.com/sitemap-disi", in_sitemap=0)
    add_inspection(svc, alfa, "https://alfa.com/a", verdict="PASS")
    add_inspection(svc, alfa, "https://alfa.com/b", verdict="PASS")
    add_inspection(svc, alfa, "https://alfa.com/c", verdict="NEUTRAL")
    add_inspection(svc, alfa, "https://alfa.com/kaldirildi", verdict="PASS")
    add_inspection(svc, alfa, "https://alfa.com/sitemap-disi", verdict="PASS")
    with svc.db.tx() as c:
        for url, verdict, in_sitemap in (("https://beta.com/x", "PASS", 1), ("https://beta.com/y", "NEUTRAL", 1),
                                         ("https://beta.com/z", "PASS", 0)):
            c.execute("INSERT INTO url_inspection_latest(project_id, url, property, source, inspected_at, verdict,"
                      " legacy_in_sitemap, legacy_active) VALUES (?, ?, ?, 'gsc-panel', ?, ?, ?, 1)",
                      (beta, url, BETA, ago(3), verdict, in_sitemap))
    by = {s["name"]: s for s in panel.overview(svc, days=28)["sites"]}
    alfa_pages = by["Alfa"]["site_pages"]
    assert alfa_pages.pop("last_inspected_at")
    assert alfa_pages == {"total": 4, "inspected": 3, "indexed": 2, "unknown": 0, "source": "pcc"}
    beta_pages = by["Beta"]["site_pages"]
    assert beta_pages.pop("last_inspected_at")
    assert beta_pages == {"total": 2, "inspected": 2, "indexed": 1, "unknown": 0, "source": "gsc-panel"}


def test_index_scopes_are_kept_apart(svc: Services, sites: dict[str, int]) -> None:
    """Faz 55: aynı site için üç ayrı "dizinde değil" kümesi. Resmî sayı (sitemap'teki sayfalar · URL Denetimi)
    yalnız sitemap sayfalarını sayar; "bilinen adresler" sitemap dışı trafik adresini de sayar; eski (etkin olmayan)
    kayıt ikisine de girmez. Google'ın bilmediği adres ayrı (`unknown`) sayılır; son denetim anı döner."""
    alfa = sites["alfa"]
    for u in ("a", "b", "c"):
        add_page(svc, alfa, f"https://alfa.com/{u}")
    add_inspection(svc, alfa, "https://alfa.com/a", verdict="PASS")
    add_inspection(svc, alfa, "https://alfa.com/b", verdict="NEUTRAL",
                   coverage="Tarandı - şu anda dizine eklenmiş değil")
    add_inspection(svc, alfa, "https://alfa.com/c", verdict="NEUTRAL", coverage="URL, Google tarafından bilinmiyor")
    add_inspection(svc, alfa, "https://alfa.com/trafik", verdict="NEUTRAL", coverage="Keşfedildi")
    add_inspection(svc, alfa, "https://alfa.com/eski", verdict="NEUTRAL", active=0)

    data = panel.index_overview(svc)
    site = next(s for s in data["sites"] if s["name"] == "Alfa")
    official = site["site_pages"]
    assert (official["total"], official["inspected"], official["indexed"], official["unknown"]) == (3, 3, 1, 1)
    assert official["last_inspected_at"]
    assert (site["total"], site["indexed"], site["not_indexed"], site["unknown"]) == (4, 1, 2, 1)
    assert site["last_inspected_at"]
    totals = data["sitemap_totals"]
    assert (totals["total"], totals["indexed"], totals["unknown"], totals["sites"]) == (3, 1, 1, 1)
    assert data["totals"]["last_inspected_at"] == site["last_inspected_at"]


def test_index_overview_without_sitemap_pages_has_no_official_total(svc: Services, sites: dict[str, int]) -> None:
    """Kural 6: sitemap sayısı ölçülmediyse resmî toplam yoktur (sıfır değil)."""
    add_inspection(svc, sites["alfa"], "https://alfa.com/x", verdict="PASS")
    data = panel.index_overview(svc)
    assert data["sitemap_totals"] is None
    assert all(s["site_pages"] is None for s in data["sites"])


def test_index_overview_engine_totals_and_last_batch(svc: Services, sites: dict[str, int]) -> None:
    add_bing_site(svc, sites["alfa"])
    with svc.db.tx() as c:
        for d, n in (((END - timedelta(days=8)).isoformat(), 100), (END.isoformat(), 120)):
            c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, fetched_at)"
                      " VALUES (?, 'bing', ?, ?, NULL, ?)", (sites["alfa"], d, n, now_iso()))
        c.execute("INSERT INTO index_batches(engine, status, created_at, created_by, url_count, sent_count)"
                  " VALUES ('google', 'done', ?, 'otomasyon', 4, 3)", (now_iso(),))
    data = panel.index_overview(svc)
    bing = data["engine_totals"]["bing"]
    assert bing.pop("last_read_at")
    assert data["engine_totals"] == {"bing": {"in_index": 120, "excluded": None, "read": 1, "sites": 1,
                                              "in_index_7": 20, "excluded_7": None,
                                              "oldest_date": END.isoformat()}}
    # En çok sayfası olan site üstte (motor raporu dahil).
    assert data["sites"][0]["name"] == "Alfa" and data["sites"][0]["reports"]["bing"]["in_index"] == 120
    last = data["submit"]["google"]["last_batch"]
    assert (last["status"], last["sent_count"], last["created_by"]) == ("done", 3, "otomasyon")
    assert panel.index_overview(svc, engine="google")["engine_totals"] == {}


# --- olaylar ve veri gelişi ------------------------------------------------------------------------------------
def test_events_filter_kinds_and_engines(client: TestClient, svc: Services, sites: dict[str, int]) -> None:
    n = svc.notifications
    n.create("gsc.index_dropped", "Dizinden çıktı", severity="warning", project_id=sites["alfa"])
    with svc.db.tx() as c:
        batch = c.execute("INSERT INTO index_batches(engine, status, created_at) VALUES ('bing', 'done', ?)",
                          (now_iso(),)).lastrowid
    n.create("indexing.batch_done", "Bing gönderimi bitti", entity_type="index_batch", entity_id=batch)
    n.create("gsc.data_arrived", "Yandex: yeni gün", entity_type="engine", entity_id="yandex")
    n.create("sitemaps.health", "Sitemap sorunu", severity="warning")
    n.create("gsc_panel.event", "Eski olay", dedupe_key="gsc-panel:olay:1")
    n.create("backup.done", "Yedek alındı")

    items = client.get("/api/gsc/events").json()
    by_kind = {i["kind"]: i for i in items}
    assert set(by_kind) == {"gsc.index_dropped", "indexing.batch_done", "gsc.data_arrived", "sitemaps.health",
                            "gsc_panel.event"}
    assert {k: v["engine"] for k, v in by_kind.items()} == {
        "gsc.index_dropped": "google", "indexing.batch_done": "bing", "gsc.data_arrived": "yandex",
        "sitemaps.health": None, "gsc_panel.event": None}
    assert by_kind["gsc.index_dropped"]["project_name"] == "Alfa"
    assert [k for k, v in by_kind.items() if v["imported"]] == ["gsc_panel.event"]
    assert all("dedupe_key" not in i for i in items)
    # Motor seçiliyse o motorun olayları + motordan bağımsız olanlar.
    bing = client.get("/api/gsc/events", params={"engine": "bing"}).json()
    assert {i["kind"] for i in bing} == {"indexing.batch_done", "sitemaps.health", "gsc_panel.event"}
    assert len(client.get("/api/gsc/events", params={"limit": 2}).json()) == 2
    assert client.get("/api/gsc/events", params={"engine": "all"}).status_code == 422


def test_arrivals_keep_the_earliest_sighting(client: TestClient, svc: Services) -> None:
    with svc.db.tx() as c:
        c.executemany("INSERT INTO gsc_data_arrivals(engine, date, previous_date, detected_at, source)"
                      " VALUES (?, ?, ?, ?, ?)", [
                          ("google", "2026-10-14", "2026-10-13", "2026-10-15T09:00:00Z", "pcc"),
                          ("google", "2026-10-14", "2026-10-13", "2026-10-15T07:30:00Z", "gsc-panel"),
                          ("bing", "2026-10-14", "2026-10-13", "2026-10-15T12:00:00Z", "pcc"),
                      ])
        c.execute("INSERT INTO app_meta(key, value) VALUES ('gsc.arrival.checked_at.google', '2026-10-16T05:00:00Z')")
    data = client.get("/api/gsc/arrivals").json()
    assert [(i["engine"], i["detected_at"], i["source"]) for i in data["items"]] == [
        ("bing", "2026-10-15T12:00:00Z", "pcc"), ("google", "2026-10-15T07:30:00Z", "gsc-panel")]
    assert data["checked_at"] == {"google": "2026-10-16T05:00:00Z", "bing": None, "yandex": None}
    google = client.get("/api/gsc/arrivals", params={"engine": "google"}).json()["items"]
    assert [i["source"] for i in google] == ["gsc-panel"]


# --- elle başlatılan işler ---------------------------------------------------------------------------------------
@pytest.mark.parametrize(("path", "kinds", "action"), [
    ("/api/gsc/refresh", ["gsc.sync_all", "indexing.engine_sync"], "gsc.traffic_refresh"),
    ("/api/gsc/inspect-all", ["gsc.inspect_all"], "gsc.traffic_inspect_all"),
    ("/api/gsc/index-now", ["indexing.auto_index"], "gsc.traffic_index_now"),
])
def test_manual_jobs_are_queued_once_and_audited(client: TestClient, svc: Services, path: str, kinds: list[str],
                                                 action: str) -> None:
    first = client.post(path)
    assert first.status_code == 202
    body = first.json()
    assert [j["kind"] for j in body["jobs"]] == kinds and body["queued"] == len(kinds)
    assert all(j["created"] for j in body["jobs"])
    # Zaten kuyruktaysa ikinci kez eklenmez (günlük planla aynı dedupe anahtarı).
    again = client.post(path).json()
    assert again["queued"] == 0 and [j["job_id"] for j in again["jobs"]] == [j["job_id"] for j in body["jobs"]]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action=?", (action,)) == 2


@pytest.mark.parametrize("path", ["/api/gsc/index-now", "/api/gsc/inspect-all"])
def test_buttons_mark_their_jobs_manual(client: TestClient, svc: Services, path: str) -> None:
    # Dizine ekleme: düğmeye basmak onay sayılır. URL Denetimi: gsc-panel hâlâ çalışıyor olsa da yapılır.
    job_id = client.post(path).json()["jobs"][0]["job_id"]
    payload = svc.db.scalar("SELECT payload_json FROM jobs WHERE id=?", (job_id,))
    assert '"manual": true' in payload


# --- uyarı kuralları ---------------------------------------------------------------------------------------------
FRESH_SITEMAP = {"count": 1, "errors": 0, "warnings": 0, "newest_days": 1, "stale": 0, "duplicate": 0}


def agg(clicks: int, impressions: int, position: float | None = None) -> dict[str, Any]:
    return {"clicks": clicks, "impressions": impressions, "position": position}


def codes(items: list[tuple[str, str, str]]) -> list[str]:
    return [code for _level, code, _text in items]


def test_warnings_need_minimum_volume() -> None:
    # Önceki dönem 19 tıklama (< 20): %100 düşüş bile uyarı değildir.
    assert panel.warnings_for("google", agg(0, 100), agg(19, 150), FRESH_SITEMAP, None, None, None, END, None) == []


def test_position_warning_ignores_impression_growth() -> None:
    worse = panel.warnings_for("google", agg(100, 1000, 12.0), agg(100, 1000, 8.0), FRESH_SITEMAP, None, None, None,
                               END, None)
    assert worse == [("warning", "google:position", "Ort. pozisyon 8,0 → 12,0")]
    # Gösterimler %20'den fazla arttıysa ortalamanın düşmesi gerileme sayılmaz.
    grown = panel.warnings_for("google", agg(100, 1300, 12.0), agg(100, 1000, 8.0), FRESH_SITEMAP, None, None, None,
                               END, None)
    assert grown == []


def test_index_and_data_warnings() -> None:
    ix = {"dropped7": 2, "inspected": 40, "indexed": 20}
    out = panel.warnings_for("google", agg(0, 0), agg(0, 0), FRESH_SITEMAP, ix, None,
                             (END - timedelta(days=8)).isoformat(), END, "Yetki yok")
    assert out == [
        ("warning", "google:no_data", "8 gündür gösterim yok"),
        ("serious", "google:index_drop", "Son 7 günde 2 sayfa indeksten çıktı"),
        ("warning", "google:index_ratio", "Dizinde olmayan sayfa oranı %50 (20/40 denetlenen)"),
        ("warning", "google:sync_error", "Yetki yok"),
    ]


def test_engine_report_drop_warning() -> None:
    big = panel.warnings_for("bing", agg(0, 0), agg(0, 0), FRESH_SITEMAP, None, {"in_index": 80, "in_index_7": -20},
                             None, END, None)
    assert big == [("serious", "bing:index_drop", "Dizindeki sayfa 7 günde 20 azaldı")]
    small = panel.warnings_for("bing", agg(0, 0), agg(0, 0), FRESH_SITEMAP, None,
                               {"in_index": 1000, "in_index_7": -20}, None, END, None)
    assert small == []


def test_sitemap_analysis_separates_stale_and_duplicate_records() -> None:
    rows = [
        {"path": "https://alfa.com/sitemap.xml", "last_downloaded": ago(1), "errors": 0, "warnings": 0,
         "url_count": 50},
        {"path": "http://www.alfa.com/sitemap.xml", "last_downloaded": ago(2), "errors": 2, "warnings": 0,
         "url_count": 50},
        {"path": "https://alfa.com/eski.xml", "last_downloaded": ago(40), "errors": 1, "warnings": 0, "url_count": 10},
    ]
    an = panel.sitemap_analysis(rows)
    assert an is not None
    assert {k: an[k] for k in ("count", "submitted", "errors", "newest_days", "stale", "duplicate")} == {
        "count": 1, "submitted": 50, "errors": 0, "newest_days": 1, "stale": 1, "duplicate": 1}
    assert an["classes"] == {"https://alfa.com/sitemap.xml": "main", "http://www.alfa.com/sitemap.xml": "duplicate",
                             "https://alfa.com/eski.xml": "stale"}
    # Eski site kalıntısının hatası asıl sitemap'e yazılmaz; yalnız temizlik önerilir.
    assert panel.warnings_for("google", agg(0, 0), agg(0, 0), an, None, None, None, END, None) == [
        ("warning", "google:sitemap_extra", "1 eski ve 1 yinelenen sitemap kaydı Search Console'dan kaldırılabilir")]
    assert panel.sitemap_analysis([]) is None
