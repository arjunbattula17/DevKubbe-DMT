# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 92: İngilizce yanıt — katalogla çeviri, kalıp eşleme, Accept-Language ve varsayılan Türkçe."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc import i18n


@pytest.fixture
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path / "en.json"
    path.write_text(json.dumps({
        "Proje bulunamadı": "Project not found",
        "Proje bulunamadı: {}": "Project not found: {}",
        "{} sayfa tarandı ({} hata)": "{} pages crawled ({} errors)",
        "Bekliyor": "Pending",
        "Eksik çeviri {}": "",
        "Sayı uyuşmuyor {}": "Mismatch",
        "Süslü {{x}} {}": "Braces {{x}} {}",
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(i18n, "CATALOG_PATH", path)
    i18n._catalog.cache_clear()
    yield
    i18n._catalog.cache_clear()


def test_tam_eslesme_ve_kalip(catalog: None) -> None:
    assert i18n.translate("Proje bulunamadı", "en") == "Project not found"
    assert i18n.translate("Proje bulunamadı: alfa", "en") == "Project not found: alfa"
    assert i18n.translate("12 sayfa tarandı (0 hata)", "en") == "12 pages crawled (0 errors)"
    assert i18n.translate("Süslü {x} 5", "en") == "Braces {x} 5"


def test_ic_ice_deger_de_cevrilir(catalog: None) -> None:
    assert i18n.translate("Proje bulunamadı: Bekliyor", "en") == "Project not found: Pending"


def test_karsiligi_olmayan_ya_da_bozuk_ceviri_turkce_kalir(catalog: None) -> None:
    assert i18n.translate("Hiç bilinmeyen metin", "en") == "Hiç bilinmeyen metin"
    assert i18n.translate("Eksik çeviri 3", "en") == "Eksik çeviri 3"  # boş çeviri
    assert i18n.translate("Sayı uyuşmuyor 3", "en") == "Sayı uyuşmuyor 3"  # {} sayısı tutmuyor


def test_turkce_secildiginde_dokunulmaz(catalog: None) -> None:
    assert i18n.translate("Proje bulunamadı", "tr") == "Proje bulunamadı"
    payload = {"detail": "Proje bulunamadı"}
    assert i18n.translate_payload(payload, "tr") is payload


def test_yanit_govdesinde_yalniz_kullanici_metinleri(catalog: None) -> None:
    out = i18n.translate_payload({"status_tr": "Bekliyor", "status": "Bekliyor", "items": [{"reason_tr": "Bekliyor"}],
                                  "problems": ["Proje bulunamadı"]}, "en")
    assert out == {"status_tr": "Pending", "status": "Bekliyor", "items": [{"reason_tr": "Pending"}],
                   "problems": ["Project not found"]}


def test_baslik_dil_secimi() -> None:
    assert i18n.lang_from_header("en-US,en;q=0.9") == "en"
    assert i18n.lang_from_header("tr-TR,tr;q=0.9,en;q=0.8") == "tr"
    assert i18n.lang_from_header("") == "tr" and i18n.lang_from_header(None) == "tr"


def test_api_hatasi_istenen_dilde(client: TestClient, catalog: None) -> None:
    tr_resp = client.get("/api/projects/999")
    en_resp = client.get("/api/projects/999", headers={"Accept-Language": "en"})
    assert tr_resp.status_code == en_resp.status_code == 404
    tr_text = tr_resp.json()["detail"]
    i18n._catalog.cache_clear()
    path = i18n.CATALOG_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    data[tr_text] = "Not found (test)"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    i18n._catalog.cache_clear()
    assert client.get("/api/projects/999", headers={"Accept-Language": "en"}).json()["detail"] == "Not found (test)"
    assert client.get("/api/projects/999").json()["detail"] == tr_text


def test_istem_dil_yonergesi() -> None:
    assert i18n.prompt_language("") == "" and i18n.prompt_language("tr") == ""
    assert i18n.prompt_language("en").startswith("LANGUAGE:")


@pytest.mark.parametrize(("tr", "en"), [
    ("Title çok kısa: 8 karakter (önerilen 25–65)", "Title too short: 8 characters (recommended 25–65)"),
    ("Ana içerikte 0 farklı iç bağlantı (en az 3)", "Main content: 0 different internal links (at least 3)"),
    ("Canonical sorunlu: https değil", "Canonical problem: not https"),
    ("'og:title' meta etiketi yok; 'og:image' meta etiketi yok",
     "The 'og:title' meta tag is missing; The 'og:image' meta tag is missing"),
])
def test_birlesik_kural_mesajlari(tr: str, en: str) -> None:
    """Parçalardan kurulan kural mesajı parça parça çevrilir; genel "{} yok" kalıbı hepsini yutmaz."""
    assert i18n.translate(tr, "en") == en


def test_hazir_kurallarin_urettigi_mesajlarda_turkce_kalmaz() -> None:
    """Kural takımının ürettiği her mesaj İngilizce istemcide çevrilmiş görünür (örnek sayfanın kendi metni hariç)."""
    from pcc.rules import selftest

    page_text = ("umre", "Bölüm", "ümre", "Giriş", "Fiyat tablosu", "özel")
    left = set()
    for case in selftest.load_suite():
        _, out, _ = selftest.run_case(case)
        text = i18n.translate(out.message or "", "en")
        if re.search("[çğışöüÇĞİŞÖÜ]", text) and not any(w.lower() in text.lower() for w in page_text):
            left.add(text)
    assert not left
