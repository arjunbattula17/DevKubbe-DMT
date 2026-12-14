# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 88: Trafik site ayrıntısı ikinci faz — geçen yılla karşılaştırma (YoY), aynı sorguda yarışan sayfalar
(yamyamlık) ve URL deseni bazlı sayfa grupları. Ölçülmemiş geçen yıl 0 sayılmaz (kural 6)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pcc.gsc import panel
from pcc.services import Services
from test_traffic import ALFA, END, WINDOW, PeriodClient, add_bing, add_bing_site, add_google, make_project, span

CUR = ("2026-09-17", "2026-10-14")
YOY = ("2025-09-18", "2025-10-15")      # 364 gün önce: haftanın günleri denk
YOY_WINDOW = {"start": CUR[0], "end": CUR[1], "prev_start": YOY[0], "prev_end": YOY[1]}


def rows(dim: str, *items: tuple[str, int, int, float]) -> list[dict[str, Any]]:
    return [{dim: k, "clicks": c, "impressions": i, "position": p} for k, c, i, p in items]


def pq(*items: tuple[str, str, int, int, float]) -> list[dict[str, Any]]:
    return [{"query": q, "page": u, "clicks": c, "impressions": i, "position": p} for q, u, c, i, p in items]


@pytest.fixture
def alfa(svc: Services) -> int:
    pid = make_project(svc, "Alfa", "alfa.com", ALFA)
    add_google(svc, pid, ALFA, span(28), 5, 150)
    add_google(svc, pid, ALFA, span(28, END - timedelta(days=364)), 3, 100, position=9.0)
    return pid


@pytest.fixture
def fake(svc: Services) -> PeriodClient:
    client = PeriodClient({})
    svc.gsc.client = client
    return client


# --- geçen yılla karşılaştırma --------------------------------------------------------------------------------
def test_site_detail_yoy_window_totals_and_coverage(client: TestClient, svc: Services, alfa: int) -> None:
    prev = client.get(f"/api/gsc/panel/{alfa}").json()
    assert prev["compare"] == "prev" and prev["window"] == WINDOW
    data = client.get(f"/api/gsc/panel/{alfa}", params={"compare": "yoy"}).json()
    assert data["compare"] == "yoy" and data["window"] == YOY_WINDOW
    assert data["daily"]["prev_dates"][0] == YOY[0] and data["daily"]["prev_dates"][-1] == YOY[1]
    assert data["summary"]["current"]["clicks"] == 28 * 5
    assert data["summary"]["previous"]["clicks"] == 28 * 3
    assert data["coverage"] == {"google": {"days": 28, "current": 28, "previous": 28}}
    assert client.get(f"/api/gsc/panel/{alfa}", params={"compare": "yil"}).status_code == 422
    with pytest.raises(panel.PanelError):
        panel.site_detail(svc, alfa, compare="yil")


def test_site_detail_yoy_without_last_year_reports_zero_coverage(svc: Services) -> None:
    pid = make_project(svc, "Yeni", "yeni.com", "sc-domain:yeni.com")
    add_google(svc, pid, "sc-domain:yeni.com", span(28), 4, 80)
    data = panel.site_detail(svc, pid, compare="yoy")
    # Geçen yıl hiç veri yok: kapsama 0 gün (arayüz "ölçülmedi" der, %-100 düşüş göstermez).
    assert data["coverage"]["google"] == {"days": 28, "current": 28, "previous": 0}


def test_top_and_changes_yoy_use_last_year_window(svc: Services, alfa: int, fake: PeriodClient) -> None:
    fake.by_period = {CUR: rows("query", ("umre", 50, 500, 3.0)),
                      YOY: rows("query", ("umre", 20, 300, 6.0), ("hac", 9, 90, 7.0)),
                      ("2026-10-14", "2026-10-14"): rows("query", ("umre", 4, 40, 3.0)),
                      ("2025-10-15", "2025-10-15"): rows("query", ("umre", 1, 20, 5.0))}
    top = panel.top(svc, alfa, compare="yoy")
    assert top["window"] == YOY_WINDOW
    assert [(i["key"], i["clicks"], i["prev_clicks"]) for i in top["items"]] == [("umre", 50, 20)]
    # Önceki dönemle istenen liste ayrı önbellekte durur (aynı bitiş, farklı karşılaştırma).
    assert panel.top(svc, alfa)["items"][0]["prev_clicks"] == 0
    assert (CUR[0], CUR[1]) in [(c[1], c[2]) for c in fake.calls]
    ch = panel.changes(svc, alfa, compare="yoy")
    assert [r["key"] for r in ch["metrics"]["clicks"]["down"]] == ["hac"]
    assert ch["site_total"]["previous"]["clicks"] == 28 * 3
    day = panel.changes(svc, alfa, scope="day", compare="yoy")
    assert day["window"] == {"start": "2026-10-14", "end": "2026-10-14", "prev_start": "2025-10-15",
                             "prev_end": "2025-10-15"}
    assert day["metrics"]["clicks"]["up"][0]["prev_clicks"] == 1


def test_yoy_breakdown_marks_bing_unsupported(svc: Services, alfa: int, fake: PeriodClient) -> None:
    add_bing_site(svc, alfa)
    add_bing(svc, alfa, span(28), 2, 50)
    fake.by_period = {CUR: rows("query", ("umre", 50, 500, 3.0)), YOY: rows("query", ("umre", 20, 300, 6.0))}
    data = panel.top(svc, alfa, compare="yoy")
    assert set(data["unsupported"]) == {"bing"} and data["error"] is None
    assert data["items"][0]["engines"] == {"google": 50}


# --- yamyamlık ---------------------------------------------------------------------------------------------------
def test_cannibalization_groups_pages_per_query(client: TestClient, alfa: int, fake: PeriodClient) -> None:
    fake.by_period = {CUR: pq(
        ("umre fiyatları", "https://alfa.com/umre", 30, 400, 3.0),
        ("umre fiyatları", "https://www.alfa.com/umre#fiyat", 2, 40, 5.0),   # aynı sayfa (www + #bölüm)
        ("umre fiyatları", "https://alfa.com/blog/umre-fiyat", 10, 200, 6.0),
        ("umre fiyatları", "https://alfa.com/eski", 0, 3, 40.0),             # eşiğin altında
        ("hac", "https://alfa.com/hac", 9, 90, 4.0),
        ("hac", "https://alfa.com/blog/hac", 0, 2, 30.0),                    # tek sayfa kalır: yarış yok
        ("mekke", "https://alfa.com/mekke", 90, 950, 2.0),
        ("mekke", "https://alfa.com/blog/mekke", 1, 50, 9.0),                # payı %5: yarışmıyor
        ("kabe", "https://alfa.com/kabe", 1, 20, 8.0),
        ("kabe", "https://alfa.com/blog/kabe", 1, 20, 9.0),
    )}
    data = client.get(f"/api/gsc/panel/{alfa}/cannibalization").json()
    assert data["empty"] is False and data["error"] is None and data["window"] == {"start": CUR[0], "end": CUR[1]}
    assert data["query_count"] == 2 and data["truncated"] is False
    first, second = data["items"]
    assert (first["query"], first["page_count"], first["impressions"], first["clicks"]) == (
        "umre fiyatları", 2, 640, 42)
    assert [p["page"] for p in first["pages"]] == ["https://alfa.com/umre", "https://alfa.com/blog/umre-fiyat"]
    assert first["pages"][0]["impressions"] == 440 and first["pages"][0]["position"] == pytest.approx(
        (3.0 * 400 + 5.0 * 40) / 440)
    assert first["top_share"] == pytest.approx(440 / 640)
    assert second["query"] == "kabe" and second["top_share"] == pytest.approx(0.5)
    calls = len(fake.calls)
    client.get(f"/api/gsc/panel/{alfa}/cannibalization")
    assert len(fake.calls) == calls


def test_cannibalization_needs_google(svc: Services) -> None:
    pid = make_project(svc, "Bingli", "bingli.com")
    add_bing_site(svc, pid, "https://bingli.com/")
    add_bing(svc, pid, span(28), 2, 50, site="https://bingli.com/")
    assert panel.cannibalization(svc, pid) == {"empty": True, "reason": "no_google"}


# --- sayfa grupları ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("url", "group"), [
    ("https://alfa.com/", ("home", "/")),
    ("https://alfa.com/hakkimizda", ("root", "/")),
    ("https://alfa.com/blog/umre-rehberi", ("folder", "/blog/")),
    ("https://alfa.com/blog/2026/umre/", ("folder", "/blog/")),
    ("https://alfa.com/ar", ("home", "/ar/")),
    ("https://alfa.com/ar/%D9%85%D9%82%D8%A7%D9%84/x", ("folder", "/ar/مقال/")),
    ("https://alfa.com/en-us/tours/x", ("folder", "/en-us/tours/")),
    ("https://alfa.com/umre-turlari/ramazan#fiyat", ("folder", "/umre-turlari/")),
])
def test_page_group(url: str, group: tuple[str, str]) -> None:
    assert panel.page_group(url) == group


def test_page_groups_sum_both_periods(client: TestClient, alfa: int, fake: PeriodClient) -> None:
    fake.by_period = {
        CUR: rows("page", ("https://alfa.com/blog/a", 30, 300, 4.0), ("https://alfa.com/blog/b", 10, 100, 8.0),
                  ("https://alfa.com/", 50, 400, 2.0), ("https://alfa.com/iletisim", 1, 10, 9.0)),
        ("2026-08-20", "2026-09-16"): rows("page", ("https://alfa.com/blog/a", 20, 250, 5.0),
                                           ("https://alfa.com/tur/x", 7, 70, 6.0)),
    }
    data = client.get(f"/api/gsc/panel/{alfa}/groups").json()
    assert data["empty"] is False and data["window"] == WINDOW and data["group_count"] == 4
    by = {(i["kind"], i["path"]): i for i in data["items"]}
    blog = by[("folder", "/blog/")]
    assert (blog["clicks"], blog["impressions"], blog["pages"], blog["prev_clicks"]) == (40, 400, 2, 20)
    assert blog["position"] == pytest.approx((4.0 * 300 + 8.0 * 100) / 400)
    # Bu dönemde hiç tıklanmayan grup da görünür (önceki dönemden): kaybolan bölüm gözden kaçmasın.
    tur = by[("folder", "/tur/")]
    assert (tur["clicks"], tur["pages"], tur["position"], tur["prev_clicks"]) == (0, 0, None, 7)
    assert [i["path"] for i in data["items"]][:2] == ["/", "/blog/"]
    yoy = client.get(f"/api/gsc/panel/{alfa}/groups", params={"compare": "yoy"}).json()
    assert yoy["window"] == YOY_WINDOW and yoy["compare"] == "yoy"
