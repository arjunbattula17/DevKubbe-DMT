# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 70: ana sayfa dünya haritası — bütün projelerin Google ülke kırılımı toplamı (`/api/gsc/countries`)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from pcc.gsc import analysis
from pcc.gsc.ingest import ingest_dim_daily
from pcc.services import Services
from test_traffic import END, make_project, span


def _country(svc: Services, pid: int, prop: str, code: str, clicks: int, days: int = 28) -> None:
    ingest_dim_daily(svc.db, pid, prop, "country",
                     [{"date": d, "value": code, "clicks": clicks, "impressions": clicks * 10, "ctr": 0.1,
                       "position": 5.0} for d in span(days, END)])


def test_countries_sum_across_projects(svc: Services) -> None:
    a = make_project(svc, "Alfa", "alfa.com", "sc-domain:alfa.com")
    b = make_project(svc, "Beta", "beta.com", "sc-domain:beta.com")
    _country(svc, a, "sc-domain:alfa.com", "tur", 3)
    _country(svc, a, "sc-domain:alfa.com", "deu", 1)
    _country(svc, b, "sc-domain:beta.com", "tur", 2)
    out = analysis.countries(svc, days=28)
    assert out["empty"] is False
    rows = {r["code"]: r for r in out["countries"]}
    assert rows["tur"]["clicks"] == 28 * 5
    assert [p["name"] for p in rows["tur"]["projects"]] == ["Alfa", "Beta"]
    assert rows["deu"]["clicks"] == 28
    assert out["countries"][0]["code"] == "tur"
    assert out["total_clicks"] == 28 * 6
    assert {p["name"]: p["clicks"] for p in out["projects"]} == {"Alfa": 28 * 4, "Beta": 28 * 2}


def test_countries_respects_allowed_projects(svc: Services) -> None:
    a = make_project(svc, "Alfa", "alfa.com", "sc-domain:alfa.com")
    b = make_project(svc, "Beta", "beta.com", "sc-domain:beta.com")
    _country(svc, a, "sc-domain:alfa.com", "tur", 3)
    _country(svc, b, "sc-domain:beta.com", "sau", 2)
    out = analysis.countries(svc, days=28, allowed=frozenset({b}))
    assert [r["code"] for r in out["countries"]] == ["sau"]


def test_countries_not_measured_is_empty_not_zero(svc: Services) -> None:
    # Kural 6: ülke verisi yoksa "0 tıklama" değil, boş/ölçülmedi.
    make_project(svc, "Alfa", "alfa.com", "sc-domain:alfa.com")
    assert analysis.countries(svc, days=28) == {"empty": True, "reason": "no-data"}
    assert analysis.countries(svc, days=28, engine="bing") == {"empty": True, "reason": "google-only"}


def test_countries_endpoint(client: TestClient, svc: Services) -> None:
    a = make_project(svc, "Alfa", "alfa.com", "sc-domain:alfa.com")
    _country(svc, a, "sc-domain:alfa.com", "tur", 1, days=7)
    r = client.get("/api/gsc/countries", params={"days": 28})
    assert r.status_code == 200
    assert r.json()["countries"][0]["code"] == "tur"
