# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Takvimi: dosya okuma/doğrulama, eşitleme (silmeden), PCC kararları, hatırlatma ve API."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.agenda import service as agenda_mod
from pcc.agenda.service import AgendaError, effective, owner_of, parse_file
from pcc.services import Services

TODAY = date(2026, 10, 15)


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agenda_mod, "tr_today", lambda: TODAY)


def _write(repo: Path, items: list[dict], **extra) -> Path:
    path = repo / ".claude" / "takvim.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"surum": 1, "proje": "umre", "isler": items, **extra}, ensure_ascii=False),
                    encoding="utf-8")
    return path


def _item(ext_id: str, **over) -> dict:
    return {"id": ext_id, "baslik": f"Madde {ext_id}", "tur": "olcum", "tarih": "2026-10-14", "durum": "bekliyor",
            **over}


@pytest.fixture
def project(svc: Services, tmp_path: Path) -> tuple[int, Path]:
    repo = tmp_path / "ornekumre"
    (repo / ".git").mkdir(parents=True)
    pid = svc.projects.create({"name": "Örnek Umre", "primary_domain": "ornekumre.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    return pid, repo


def test_dosya_dogrulama_turkce_hatalar() -> None:
    text = json.dumps({"surum": 1, "isler": [
        _item("a"),
        {"id": "b", "baslik": "", "tur": "yanlis", "tarih": "2026-13-01"},
        {"id": "c", "baslik": "Koşullu", "tur": "kontrol", "kosul": "Ölçüm iyi çıkarsa"},
        _item("a"),
        {"baslik": "kimliksiz", "tur": "olcum", "tarih": "2026-10-20"},
        {"id": "d", "baslik": "Tarihsiz", "tur": "kontrol"},
        _item("e", tarih="2026-10-20", son_tarih="2026-10-10"),
    ]}, ensure_ascii=False)
    items, errors, broken = parse_file(text)
    assert [i["ext_id"] for i in items] == ["a", "c"]
    joined = " | ".join(errors)
    assert "'baslik' zorunlu" in joined and "'tur'" in joined and "geçerli bir tarih değil" in joined
    assert "birden fazla" in joined and "'id' zorunlu" in joined and "en az biri" in joined
    assert "önce olamaz" in joined
    assert broken == {"b", "a", "d", "e"}


@pytest.mark.parametrize("text", ["{bozuk", "[]", json.dumps({"surum": 2, "isler": []}),
                                  json.dumps({"surum": 1, "isler": {}})])
def test_bozuk_dosya(text: str) -> None:
    with pytest.raises(AgendaError):
        parse_file(text)


def test_gruplar_ve_gecikme() -> None:
    base = {"file_status": "bekliyor", "override_status": None, "override_due": None, "deadline": None,
            "due_date": None}
    g = lambda **o: effective({**base, **o}, TODAY)  # noqa: E731
    assert g(due_date="2026-10-14")["group"] == "overdue"
    assert g(due_date="2026-10-15")["group"] == "today"
    pencere = g(due_date="2026-10-14", deadline="2026-10-24")
    assert pencere["group"] == "today" and pencere["late"] is False
    assert g(due_date="2026-10-10", deadline="2026-10-14")["late"] is True
    assert g(due_date="2026-10-20")["group"] == "week"
    assert g(due_date="2026-11-20")["group"] == "later"
    assert g()["group"] == "conditional"
    assert g(due_date="2026-10-01", override_status="yapildi")["group"] == "closed"
    assert g(due_date="2026-10-01", override_due="2026-10-30")["group"] == "later"
    dosya = g(file_status="yapildi", override_status=None, due_date="2026-10-01")
    assert dosya["closed_by"] == "file"


def test_kosul_bekleyen_madde_gecikmis_sayilmaz() -> None:
    """Faz 86: Claude'un yapmadığı koşullu maddenin geçen tarihi gecikme değildir; kullanıcı ertelediyse olağan."""
    base = {"file_status": "bekliyor", "override_status": None, "override_due": None, "deadline": None,
            "due_date": "2026-10-01", "condition_tr": "Fotoğraflar teslim edilince"}
    bekler = effective(base, TODAY, waits_condition=True)
    assert bekler["group"] == "conditional" and bekler["late"] is False
    assert effective(base, TODAY)["group"] == "overdue"  # Claude işi: zamanı gelince Claude koşulu kendisi bakar
    assert effective({**base, "condition_tr": None}, TODAY, waits_condition=True)["group"] == "overdue"
    assert effective({**base, "override_due": "2026-10-10"}, TODAY, waits_condition=True)["late"] is True
    kapali = effective({**base, "override_status": "yapildi"}, TODAY, waits_condition=True)
    assert kapali["group"] == "closed"


def test_kimin_isi() -> None:
    assert owner_of("kod", "uygulama") == "claude"
    assert owner_of("kontrol", "olcum") == "claude"
    assert owner_of("yok", "olcum") == "olcum"  # ölçüm "senin işin" sayılmaz
    assert owner_of("yok", "hatirlatma") == "kullanici"
    assert owner_of("yok", "olcum", user_step="GSC'de dizine eklemeyi iste") == "kullanici"
    assert owner_of("kod", "uygulama", waiting=True) == "kullanici"


def test_kullanici_adimi_okunur(svc: Services, project: tuple[int, Path]) -> None:
    _, repo = project
    _write(repo, [_item("a", tur="hatirlatma", kullanici_adimi="  Coolify'da anahtarı gir.  "),
                  _item("b"), _item("c", kullanici_adimi=5)])
    svc.agenda.sync_all()
    items = {i["ext_id"]: i for i in svc.agenda.list()["items"]}
    assert items["a"]["user_step"] == "Coolify'da anahtarı gir." and items["a"]["owner"] == "kullanici"
    assert items["b"]["user_step"] is None and items["b"]["owner"] == "olcum"
    assert items["c"]["user_step"] is None  # metin olmayan değer (diğer isteğe bağlı alanlar gibi) yok sayılır


def test_esitleme_silmez_ve_dosya_kazanir(svc: Services, project: tuple[int, Path]) -> None:
    _, repo = project
    _write(repo, [_item("a"), _item("b", tarih=None, kosul="a iyi çıkarsa", tur="uygulama")])
    assert svc.agenda.sync_all() == {"projects": 1, "items": 2, "errors": 0}
    items = {i["ext_id"]: i for i in svc.agenda.list()["items"]}
    assert items["a"]["group"] == "overdue" and items["b"]["group"] == "conditional"

    # PCC'de ertelenir; dosyaya yazılmaz
    before = (repo / ".claude" / "takvim.json").read_bytes()
    svc.agenda.postpone(items["a"]["id"], "2026-10-30", note="ölçüm bekliyor")
    assert (repo / ".claude" / "takvim.json").read_bytes() == before
    assert svc.agenda.get(items["a"]["id"])["group"] == "later"

    # Dosyadan kaybolan madde silinmez, işaretlenir; dosyada yapildi olursa dosya kazanır
    _write(repo, [_item("a", durum="yapildi", sonuc="CTR %20 arttı")])
    svc.agenda.sync_all()
    items = {i["ext_id"]: i for i in svc.agenda.list()["items"]}
    assert items["b"]["in_file"] is False
    assert items["a"]["status"] == "yapildi" and items["a"]["closed_by"] == "file"
    with pytest.raises(AgendaError):
        svc.agenda.set_status(items["a"]["id"], "bekliyor")

    # Bozuk dosya mevcut kayıtlara dokunmaz, hata kaynağa yazılır
    (repo / ".claude" / "takvim.json").write_text("{bozuk", encoding="utf-8")
    svc.agenda.sync_all()
    data = svc.agenda.list()
    assert len(data["items"]) == 2
    src = data["sources"][0]
    assert src["status"] == "error" and "okunamadı" in src["errors"][0]


def test_dosya_yoksa_kaynak_missing(svc: Services, project: tuple[int, Path]) -> None:
    svc.agenda.sync_all()
    src = svc.agenda.list()["sources"][0]
    assert src["status"] == "missing" and src["item_count"] == 0


def test_hatirlatma_gunde_bir(svc: Services, project: tuple[int, Path]) -> None:
    _, repo = project
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    _write(repo, [_item("a"), _item("gec", tarih="2026-10-01", son_tarih="2026-10-10"),
                  _item("yarin", tarih=tomorrow), _item("sonra", tarih="2026-12-01"),
                  _item("kosul", tarih=None, kosul="x"),
                  _item("kosul_gecti", tarih="2026-10-01", kosul="karar verilirse")])
    svc.agenda.sync_all()
    assert svc.agenda.remind() == {"due": 2, "upcoming": 1}
    assert svc.agenda.remind() == {"due": 0, "upcoming": 0}
    rows = svc.db.query("SELECT kind, severity, title_tr FROM notifications ORDER BY id")
    late = next(r for r in rows if "Madde gec" in r["title_tr"])
    assert late["severity"] == "warning" and "gecikti" in late["title_tr"]
    assert any(r["kind"] == "calendar.upcoming" and "yarın" in r["title_tr"] for r in rows)


def test_api(client: TestClient, svc: Services, project: tuple[int, Path]) -> None:
    pid, repo = project
    _write(repo, [_item("a")])
    r = client.post("/api/calendar/rescan")
    assert r.status_code == 200 and r.json()["items"] == 1
    r = client.post("/api/calendar/items", json={"title": "Genel kontrol", "kind": "hatirlatma",
                                                 "due_date": "2026-10-15"})
    assert r.status_code == 200, r.text
    new_id = r.json()["id"]
    assert r.json()["source"] == "pcc" and r.json()["group"] == "today"
    assert client.post("/api/calendar/items", json={"title": "X", "due_date": "2026-02-30"}).status_code == 400
    assert client.post("/api/calendar/items", json={"title": "X"}).status_code == 400
    summary = client.get("/api/calendar/summary").json()
    assert summary["counts"]["overdue"] == 1 and summary["counts"]["today"] == 1
    r = client.post(f"/api/calendar/items/{new_id}/status", json={"status": "yapildi", "note": "bakıldı"})
    assert r.json()["status"] == "yapildi"
    assert client.post(f"/api/calendar/items/{new_id}/postpone", json={"due_date": "2026-10-20"}).status_code == 400
    listed = client.get("/api/calendar/items", params={"status": "open", "project_id": pid}).json()
    assert [i["ext_id"] for i in listed["items"]] == ["a"]
    actions = {r["action"] for r in svc.db.query("SELECT action FROM audit_logs")}
    assert {"calendar.create", "calendar.status", "calendar.rescan"} <= actions
