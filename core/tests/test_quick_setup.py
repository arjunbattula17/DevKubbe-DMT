# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Hazır stratejilerin hızlı kurulumu ve hazırlık (kategori × durum) sayımı."""

from __future__ import annotations

from fastapi.testclient import TestClient

from pcc.services import Services

HDR = {"X-PCC-Request": "1"}


def make_project(svc: Services, name: str) -> int:
    return svc.projects.create({"name": name, "primary_domain": f"{name.lower()}.com", "connections": []})["id"]


def test_setup_status_before_and_after(client: TestClient, svc: Services) -> None:
    pid = make_project(svc, "Kurulum")
    st = client.get("/api/strategy-setup").json()
    assert st["active_assignments"] == 0 and st["quick_setup_available"] is True
    assert client.get("/api/dashboard/overview").json()["strategy_setup"]["active_assignments"] == 0

    assert client.post("/api/strategy-setup", json={}, headers=HDR).status_code == 400
    r = client.post("/api/strategy-setup", json={"confirm": True}, headers=HDR)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["problems"] == []
    assert set(body["assigned"]) == {"Genel SEO Stratejisi", "Blog Makale Stratejisi"}
    assert body["findings_scans"] == 1

    st = client.get("/api/strategy-setup").json()
    assert st["active_assignments"] == 2 and st["quick_setup_available"] is False
    applicable = {a["strategy_key"]: a for a in svc.strategies.applicable(pid)}
    assert applicable["genel-seo"]["resolved_status"] == "active"
    assert applicable["blog-makale"]["page_type_key"] == "blog_article"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='strategy.quick_setup'") == 1


def test_quick_setup_keeps_user_assignments(svc: Services) -> None:
    pid = make_project(svc, "Elle")
    draft = svc.db.scalar("SELECT v.version FROM strategy_versions v JOIN strategies s ON s.id=v.strategy_id"
                          " WHERE s.key='genel-seo' AND v.status='draft'")
    svc.strategies.activate("genel-seo", draft)
    svc.strategies.add_assignment("genel-seo", project_id=pid)
    result = svc.strategies.quick_setup()
    assert result["assigned"] == ["Blog Makale Stratejisi"]  # kullanıcının ataması korunur, ikinci kez eklenmez
    assert svc.db.scalar("SELECT count(*) FROM strategy_assignments a JOIN strategies s ON s.id=a.strategy_id"
                         " WHERE s.key='genel-seo'") == 1
    assert svc.strategies.quick_setup()["assigned"] == []  # ikinci çağrı hiçbir şey yapmaz


def test_readiness_unmeasured_is_empty(client: TestClient, svc: Services) -> None:
    make_project(svc, "Hazirlik")
    data = client.get("/api/readiness").json()
    assert data["projects"] == []  # kural çalışmadıysa kategori sayısı yok ("—"), "uygun" değil


def test_overview_rules_ran_flag(client: TestClient, svc: Services) -> None:
    make_project(svc, "Bayrak")
    # Kural hiç çalışmadıysa bulgu sayıları "0" değil "ölçülmedi" gösterilir (kural 6).
    assert client.get("/api/dashboard/overview").json()["rules_ran"] is False
    assert client.get("/api/dashboard/today").json()["rules_ran"] is False
