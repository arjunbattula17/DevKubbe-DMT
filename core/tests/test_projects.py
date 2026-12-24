# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje Yöneticisi, etiketler ve Türkçe arama."""

import pytest
from fastapi.testclient import TestClient

from pcc.i18n import tr_sort_key
from pcc.projects import ProjectError, normalize_host, slugify
from pcc.search import fold
from pcc.services import Services


def test_slug_ve_alan_adi_normalizasyonu() -> None:
    assert slugify("İzmir Turları") == "izmir-turlari"
    assert slugify("Örnek Umre!") == "ornek-umre"
    assert normalize_host("https://www.OrnekSeyahat.com/blog?x=1") == "www.ornekseyahat.com"
    assert normalize_host("ornekgezi.com.tr") == "ornekgezi.com.tr"
    with pytest.raises(ProjectError):
        normalize_host("bu bir alan adı değil")


def test_turkce_katlama() -> None:
    assert fold("İSTANBUL Işık Şehir Gölü Çarşı") == "istanbul isik sehir golu carsi"


def test_turkce_alfabe_sirasi(svc: Services) -> None:
    names = ["Zemzem", "İzmir Tur", "Çelik Yapı", "Örnek Umre", "Işık", "Cami", "ödeme", "Sefer Yolu", "Şelale"]
    for n in names:
        svc.projects.create({"name": n})
    want = ["Cami", "Çelik Yapı", "Işık", "İzmir Tur", "ödeme", "Örnek Umre", "Sefer Yolu", "Şelale", "Zemzem"]
    assert sorted(names, key=tr_sort_key) == want
    assert [p["name"] for p in svc.projects.list()] == want  # SQL tarafı: ORDER BY ... COLLATE TR


def test_proje_yasam_dongusu(svc: Services) -> None:
    p = svc.projects.create({
        "name": "Örnek Umre", "primary_domain": "www.ornekumre.com", "aliases": ["ornekumre.com"],
        "tags": ["umrah", "SEO"],
        "connections": [
            {"kind": "gsc", "config": {"property": "https://www.ornekumre.com/"}},
            {"kind": "repo", "config": {"path": r"D:\projeler\ornekumre-main", "default_branch": "main"}},
        ],
    })
    assert p["slug"] == "ornek-umre"
    assert {h["host"]: h["role"] for h in p["hosts"]} == {"www.ornekumre.com": "primary",
                                                           "ornekumre.com": "alias"}
    assert sorted(c["kind"] for c in p["connections"]) == ["gsc", "repo"]
    assert p["tags"] == ["seo", "umrah"]

    with pytest.raises(ProjectError, match="zaten var"):
        svc.projects.create({"name": "Örnek Umre"})
    with pytest.raises(ProjectError, match="başka bir projeye ait"):
        svc.projects.create({"name": "Başka", "primary_domain": "ornekumre.com"})
    with pytest.raises(ProjectError, match="başka bir projeye ait"):  # kısa ad da çakışsa neden alan adıdır
        svc.projects.create({"name": "Örnek Umre", "primary_domain": "ornekumre.com"})

    p2 = svc.projects.update(p["id"], {"description": "Umre turları karşılaştırma", "tags": ["umrah"]})
    assert p2["description"] == "Umre turları karşılaştırma" and p2["tags"] == ["umrah"]

    assert [r["title"] for r in svc.search.search("ornek umre")] == ["Örnek Umre"]
    assert svc.search.search("UMRE") and svc.search.search("karşılaştır")

    svc.projects.update(p["id"], {"status": "archived"})
    assert svc.projects.list() == []
    assert len(svc.projects.list(include_archived=True)) == 1
    assert svc.search.search("umre") == []  # arşivdeki proje aramada çıkmaz
    actions = [a["action"] for a in svc.audit.list()]
    assert "project.archive" in actions and "project.create" in actions


def test_gecersiz_gsc_mulku(svc: Services) -> None:
    with pytest.raises(ProjectError, match="GSC mülkü"):
        svc.projects.create({"name": "Xyz", "connections": [{"kind": "gsc", "config": {"property": "ornek.com"}}]})


def test_api_projeler(client: TestClient) -> None:
    r = client.post("/api/projects", json={"name": "Örnek Vize", "primary_domain": "ornekvize.com"})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert client.get("/api/projects").json()[0]["name"] == "Örnek Vize"
    assert client.post("/api/projects", json={"name": ""}).status_code == 422
    r = client.post(f"/api/projects/{pid}/hosts", json={"host": "www.ornekvize.com", "role": "alias"})
    assert len(r.json()["hosts"]) == 2
    r = client.put(f"/api/projects/{pid}/connections",
                   json={"kind": "gsc", "config": {"property": "sc-domain:ornekvize.com"}})
    assert r.json()["connections"][0]["config"]["property"] == "sc-domain:ornekvize.com"
    assert client.get("/api/projects/999").status_code == 404
    hits = client.get("/api/search", params={"q": "vize"}).json()
    assert hits and hits[0]["entity_type"] == "project"
