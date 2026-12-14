# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Trafik (Faz 29) arka plan işleri: gsc-panel geçmişinin aktarımı, saatlik "yeni gün geldi mi?" kontrolü, veri gelişi
ve yeni site uyarısı bildirimleri, dizin geçmişi, günlük URL Denetimi, dizine giriş/çıkış anları, Bing'de asıl site
seçimi ve ilk açılıştaki tek seferlik yakalama. Gerçek ağa çıkılmaz; gerçek gsc.db'ye bakılmaz (geçici sahte dosya)."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

from conftest import make_fake_gsc_db
from pcc import legacy_gsc
from pcc.gsc import history, panel, quota
from pcc.gsc.client import FakeGscClient, GscError
from pcc.gsc.jobs import inspect_all_job, sync_all_job
from pcc.gsc.service import GscServiceError, change_tr
from pcc.indexing.service import Indexing
from pcc.services import TRAFFIC_CATCHUP, Services
from pcc.timeutil import now_iso, pacific_date, parse_iso, utcnow
from test_indexing import BING_KEY, add_page, connect_google
from test_traffic import ALFA, BING_ALFA, END, add_bing, add_bing_site, add_google, make_project, span

NOT_INDEXED = {"verdict": "NEUTRAL", "coverageState": "Tarandı - şu anda dizine eklenmemiş"}


def _all_notes(svc: Services) -> list[dict[str, Any]]:
    """Oluşan tüm bildirimler (akış süzgecinden bağımsız: `gsc.data_arrived` akışta gizli, Trafik'te görünür)."""
    return svc.db.query("SELECT * FROM notifications ORDER BY ts DESC, id DESC")


def autostart(svc: Services) -> None:
    """gsc-panel'in Windows açılış kısayolu (testte geçici Başlangıç klasöründe; bkz. conftest)."""
    folder = legacy_gsc.startup_dir()
    assert folder is not None
    folder.mkdir(parents=True, exist_ok=True)
    (folder / legacy_gsc.GSC_PANEL_SHORTCUT).write_bytes(b"")
    assert svc.legacy.autostarts()


def ctx_for(svc: Services) -> SimpleNamespace:
    """İş bağlamının testte gereken kadarı (ilerleme, iptal ve günlük yok sayılır)."""
    return SimpleNamespace(svc=svc, payload={}, log=lambda *a, **k: None, progress=lambda *a, **k: None,
                           check_cancel=lambda: None)


def day_row(d: str, clicks: int, impressions: int, position: float = 8.0) -> dict[str, Any]:
    return {"date": d, "clicks": clicks, "impressions": impressions, "ctr": clicks / impressions, "position": position}


class CountingClient(FakeGscClient):
    """Search Console istekleri sayılır; günlük site toplamı `rows['date']`ten gelir."""

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.calls: list[tuple[str, str, str, tuple[str, ...]]] = []

    def analytics(self, property_: str, start: str, end: str, dimensions: list[str],
                  **kw: Any) -> list[dict[str, Any]]:
        self.calls.append((property_, start, end, tuple(dimensions)))
        return super().analytics(property_, start, end, dimensions, **kw)


class FailingClient(FakeGscClient):
    def analytics(self, *args: Any, **kw: Any) -> list[dict[str, Any]]:
        raise GscError("Search Console yanıt vermedi")


def bing_date(d: str) -> str:
    return f"/Date({int(datetime.fromisoformat(d).replace(hour=12, tzinfo=UTC).timestamp() * 1000)})/"


def use_bing(svc: Services, days: dict[str, list[tuple[str, int, int]]]) -> tuple[list[str], str]:
    """Kayıtlı Bing anahtarı + sahte Bing (site → günlük tarih/tıklama/gösterim). (istenen siteler, anahtar etiketi)."""
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(parse_qs(urlsplit(str(request.url)).query).get("siteUrl", [""])[0])
        if request.url.path.rsplit("/", 1)[-1] == "GetRankAndTrafficStats":
            return httpx2.Response(200, json={"d": [{"Date": bing_date(d), "Clicks": c, "Impressions": i}
                                                    for d, c, i in days.get(seen[-1], [])]})
        return httpx2.Response(404)

    svc.indexing.transport = httpx2.MockTransport(handler)
    return seen, svc.indexing.add_bing_key(BING_KEY, test=False)["label"]


def bing_site(svc: Services, pid: int, site: str, label: str) -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_sites(engine, site, project_id, verified, credential_label)"
                  " VALUES ('bing', ?, ?, 1, ?)", (site, pid, label))


# --- gsc-panel geçmişinin aktarımı -------------------------------------------------------------------------------
# gsc-panel'in güncel (çok motorlu) şeması — gsc-panel/db.py'deki tabloların aktarımı ilgilendirenleri.
PANEL_SCHEMA = """
CREATE TABLE siteler(site TEXT PRIMARY KEY, yetki TEXT, aktif INTEGER DEFAULT 1, son_senk TEXT, son_hata TEXT,
    sayfa_sayisi INTEGER, mevcut INTEGER DEFAULT 1, alan TEXT);
CREATE TABLE motor_site(motor TEXT, site TEXT, motor_id TEXT, son_senk TEXT, son_hata TEXT, sayfa_sayisi INTEGER,
    mevcut INTEGER DEFAULT 1, PRIMARY KEY(motor, site));
CREATE TABLE gunluk(motor TEXT NOT NULL DEFAULT 'google', site TEXT, tarih TEXT, tiklama INTEGER, gosterim INTEGER,
    ctr REAL, pozisyon REAL, PRIMARY KEY(motor, site, tarih));
CREATE TABLE urller(site TEXT, url TEXT, kaynak TEXT, aktif INTEGER DEFAULT 1, eklenme TEXT, son_denetim TEXT,
    karar TEXT, kapsam TEXT, indeksleme TEXT, robots TEXT, getirme TEXT, son_tarama TEXT, google_canonical TEXT,
    kullanici_canonical TEXT, dusus_tarihi TEXT, indeks_tarihi TEXT, yeni INTEGER DEFAULT 0, istek_tarihi TEXT,
    istek_sonucu TEXT, PRIMARY KEY(site, url));
CREATE TABLE indeks_gecmis(site TEXT, tarih TEXT, indekste INTEGER, denetlenen INTEGER, toplam INTEGER,
    PRIMARY KEY(site, tarih));
CREATE TABLE onbellek(anahtar TEXT PRIMARY KEY, veri TEXT, zaman TEXT);
CREATE TABLE dizin_rapor(motor TEXT, site TEXT, okuma TEXT, rapor_tarihi TEXT, indekste INTEGER, disinda INTEGER,
    nedenler TEXT, hata TEXT, ek TEXT, PRIMARY KEY(motor, site));
CREATE TABLE dizin_rapor_gecmis(motor TEXT, site TEXT, tarih TEXT, indekste INTEGER, disinda INTEGER,
    PRIMARY KEY(motor, site, tarih));
CREATE TABLE veri_gelis(zaman TEXT, onceki_kontrol TEXT, tarih TEXT, onceki_tarih TEXT, motor TEXT DEFAULT 'google');
CREATE TABLE olaylar(id INTEGER PRIMARY KEY AUTOINCREMENT, zaman TEXT, tur TEXT, site TEXT, baslik TEXT, detay TEXT,
    okundu INTEGER DEFAULT 0, motor TEXT);
"""


def panel_db(path: Path) -> Path:
    """Alfa: Google mülkü + Bing sitesi; Beta: yalnız Bing'de ('alan:' anahtarı); yok.com: PCC'de projesi yok."""
    c = sqlite3.connect(path)
    c.executescript(PANEL_SCHEMA)
    c.executemany("INSERT INTO siteler(site, alan) VALUES (?, ?)", [
        (ALFA, "alfa.com"), ("alan:beta.com", "beta.com"), ("sc-domain:yok.com", "yok.com")])
    c.executemany("INSERT INTO motor_site(motor, site, motor_id) VALUES (?, ?, ?)", [
        ("google", ALFA, ALFA), ("bing", ALFA, BING_ALFA), ("bing", "alan:beta.com", "https://www.beta.com/")])
    c.executemany("INSERT INTO gunluk VALUES (?, ?, ?, ?, ?, ?, ?)", [
        ("google", ALFA, "2026-10-12", 10, 200, 0.05, 7.5),
        ("google", ALFA, "2026-10-13", 11, 210, 0.05, 7.0),         # PCC'nin kendi satırı var: yazılmaz
        ("bing", ALFA, "2026-10-12", 3, 40, None, None),
        ("bing", ALFA, "2026-10-13", 4, 50, None, None),            # PCC'nin kendi satırı var: yazılmaz
        ("bing", "alan:beta.com", "2026-10-13", 5, 60, None, None),
        ("yandex", "alan:beta.com", "2026-10-13", 1, 9, None, None),  # Yandex sitesi eşleşmemiş: atlanır
        ("google", "sc-domain:yok.com", "2026-10-13", 1, 1, 1.0, 3.0),  # projesi yok: atlanır
    ])
    c.executemany("INSERT INTO indeks_gecmis VALUES (?, ?, ?, ?, ?)", [
        (ALFA, "2026-10-12", 40, 50, 60), (ALFA, "2026-10-13", 41, 51, 61)])
    c.executemany("INSERT INTO dizin_rapor_gecmis VALUES (?, ?, ?, ?, ?)", [
        ("google", ALFA, "2026-10-12", 900, 300), ("bing", ALFA, "2026-10-13", 31, None)])
    reasons = json.dumps([{"neden": "Yönlendirmeli sayfa", "kaynak": "Web sitesi", "adet": 120}], ensure_ascii=False)
    c.executemany("INSERT INTO dizin_rapor(motor, site, okuma, rapor_tarihi, indekste, disinda, nedenler)"
                  " VALUES (?, ?, ?, ?, ?, ?, ?)", [
                      ("google", ALFA, "2026-10-15T09:00:00", "2026-10-13", 950, 280, reasons),
                      ("bing", ALFA, "2026-10-15T09:00:00", "2026-10-13", 31, None, "[]")])
    c.executemany("INSERT INTO olaylar(id, zaman, tur, site, baslik, detay, okundu, motor)"
                  " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
                      (1, "2026-10-15T09:10:00", "veri", None, "Google: yeni veri 14 Ekim", "12 tıklama", 0, "google"),
                      (2, "2026-10-14T10:00:00", "indeks_cikti", ALFA, "Alfa: 2 sayfa dizinden çıktı", "/x, /y", 0,
                       "google"),
                      (3, "2026-10-14T11:00:00", "uyari", "alan:beta.com", "Beta: Bing: Tıklamalar %50 düştü",
                       "Kritik uyarı", 0, "bing"),
                      (4, "2026-10-13T08:00:00", "yedek", None, "Yedek alındı", None, 1, None),
                      (5, None, "veri", None, "Zamansız olay", None, 0, "google"),
                  ])
    c.executemany("INSERT INTO veri_gelis VALUES (?, ?, ?, ?, ?)", [
        ("2026-10-15T09:10:00", "2026-10-15T08:10:00", "2026-10-14", "2026-10-13", "google"),
        ("2026-10-15T09:20:00", "2026-10-15T08:20:00", "2026-10-14", "2026-10-13", "google"),  # aynı gün: ilki
        ("2026-10-15T12:00:00", None, "2026-10-14", "2026-10-13", "bing"),
    ])
    c.commit()
    c.close()
    return path


def test_history_import_maps_sites_keeps_pcc_rows_and_runs_once(svc: Services, tmp_path: Path) -> None:
    alfa = make_project(svc, "Alfa", "alfa.com", ALFA)
    beta = make_project(svc, "Beta", "beta.com")
    add_bing_site(svc, beta, "https://www.beta.com/")
    # PCC'nin kendi verisi: aynı gün aktarımda hiç ezilmez.
    add_google(svc, alfa, ALFA, ["2026-10-13"], 99, 990)
    add_bing(svc, alfa, ["2026-10-13"], 77, 770)
    with svc.db.tx() as c:
        c.execute("INSERT INTO gsc_index_history(project_id, date, indexed, inspected, total, recorded_at)"
                  " VALUES (?, '2026-10-13', 50, 60, 70, ?)", (alfa, now_iso()))
        c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, extra_json, fetched_at)"
                  " VALUES (?, 'bing', '2026-10-13', 30, NULL, '{\"crawled\": 5}', ?)", (alfa, now_iso()))
    src = panel_db(tmp_path / "gsc.db")
    settings_dir = svc.indexing.gsc_panel_dir().parent
    settings_dir.mkdir(parents=True)
    (settings_dir / "ayarlar.json").write_text(json.dumps({"gsc_hesap": 2}), encoding="utf-8")
    svc.settings.update({"legacy.gsc_db_path": str(src)})

    # Her kopyadan sonra aktarım da yapılır (hata kopyayı geçersiz kılmaz ama sessizce yutulmamalı: sonuç dolu).
    imported = svc.legacy.snapshot()["imported"]
    assert imported == {"daily": 3, "index_history": 1, "index_reports": 2, "events": 4, "arrivals": 2,
                        "account_index": 1}

    google = {r["date"]: r["clicks"] for r in svc.db.query(
        "SELECT date, clicks FROM gsc_site_totals WHERE project_id=? AND property=?", (alfa, ALFA))}
    assert google == {"2026-10-12": 10, "2026-10-13": 99}
    assert not svc.db.scalar("SELECT count(*) FROM gsc_site_totals WHERE property='sc-domain:yok.com'")
    traffic = {(r["project_id"], r["site"], r["date"]): (r["clicks"], r["source"]) for r in svc.db.query(
        "SELECT project_id, site, date, clicks, source FROM engine_traffic_daily")}
    assert traffic == {(alfa, BING_ALFA, "2026-10-12"): (3, "gsc-panel"), (alfa, BING_ALFA, "2026-10-13"): (77, "pcc"),
                       (beta, "https://www.beta.com/", "2026-10-13"): (5, "gsc-panel")}
    index_history = {r["date"]: (r["indexed"], r["source"]) for r in svc.db.query(
        "SELECT date, indexed, source FROM gsc_index_history WHERE project_id=?", (alfa,))}
    assert index_history == {"2026-10-12": (40, "gsc-panel"), "2026-10-13": (50, "pcc")}

    stats = {(r["engine"], r["date"]): r for r in svc.db.query(
        "SELECT engine, date, in_index, excluded, extra_json FROM engine_index_stats WHERE project_id=?", (alfa,))}
    assert set(stats) == {("google", "2026-10-12"), ("google", "2026-10-13"), ("bing", "2026-10-13")}
    assert (stats[("google", "2026-10-12")]["in_index"], stats[("google", "2026-10-12")]["excluded"]) == (900, 300)
    report = json.loads(stats[("google", "2026-10-13")]["extra_json"])
    assert report == {"source": "gsc-panel", "report_date": "2026-10-13", "read_at": "2026-10-15T06:00:00.000Z",
                      "reasons": [{"reason": "Yönlendirmeli sayfa", "source": "Web sitesi", "count": 120}]}
    # Motorun PCC'nin kendi okuduğu satırına dokunulmaz.
    assert json.loads(stats[("bing", "2026-10-13")]["extra_json"]) == {"crawled": 5}
    assert stats[("bing", "2026-10-13")]["in_index"] == 30

    # Eski olaylar okunmuş sayılır, Windows bildirimi gösterilmez; Trafik → Bildirimler'de kendi tarihinde durur.
    events = panel.events(svc)
    assert [(e["kind"], e["severity"], e["project_id"], e["engine"], e["imported"]) for e in events] == [
        ("gsc.data_arrived", "info", None, "google", True),
        ("gsc.site_warning", "error", beta, "bing", True),
        ("gsc.index_dropped", "warning", alfa, "google", True),
        ("gsc_panel.event", "info", None, None, True),
    ]
    assert events[0]["ts"] == "2026-10-15T06:10:00.000Z"
    assert not svc.db.scalar("SELECT count(*) FROM notifications WHERE dedupe_key LIKE 'gsc-panel:%'"
                             " AND (read_at IS NULL OR delivered_os_at IS NULL)")
    arrivals = [(a["engine"], a["detected_at"], a["previous_check_at"], a["source"])
                for a in panel.arrivals(svc)["items"]]
    assert arrivals == [("bing", "2026-10-15T09:00:00.000Z", None, "gsc-panel"),
                        ("google", "2026-10-15T06:10:00.000Z", "2026-10-15T05:10:00.000Z", "gsc-panel")]
    assert svc.settings.get("gsc.account_index") == 2

    # Sonraki kopyalarda yalnız eksikler eklenir: aynı kopya ikinci kez hiçbir şey yazmaz; kullanıcının hesap
    # sırası ayarı (artık kayıtlı) gsc-panel'den yeniden alınmaz.
    svc.settings.update({"gsc.account_index": 0})
    assert history.import_history(svc, src) == {"daily": 0, "index_history": 0, "index_reports": 0, "events": 0,
                                                "arrivals": 0, "account_index": 0}
    assert svc.settings.get("gsc.account_index") == 0
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='legacy.gsc.history'") == 1


def test_history_import_refreshes_rows_it_imported_but_never_pcc_rows(svc: Services, tmp_path: Path) -> None:
    """Faz 30: gsc-panel bir günü sonradan güncellediyse (gün içinde ikinci kez yazılan dizin özeti, düzelen Bing
    günü) önceden aktarılmış satır da güncellenir; PCC'nin kendi satırı yine korunur, değişmeyen satır yazılmaz."""
    alfa = make_project(svc, "Alfa", "alfa.com", ALFA)
    add_bing(svc, alfa, ["2026-10-13"], 77, 770)
    with svc.db.tx() as c:
        c.execute("INSERT INTO gsc_index_history(project_id, date, indexed, inspected, total, recorded_at)"
                  " VALUES (?, '2026-10-13', 50, 60, 70, ?)", (alfa, now_iso()))
    src = panel_db(tmp_path / "gsc.db")
    history.import_history(svc, src)
    c = sqlite3.connect(src)
    c.execute("UPDATE indeks_gecmis SET indekste=indekste+5")
    c.execute("UPDATE gunluk SET tiklama=tiklama+1 WHERE motor='bing'")
    c.commit()
    c.close()

    out = history.import_history(svc, src)
    assert (out["index_history"], out["daily"]) == (1, 1)
    index_history = {r["date"]: (r["indexed"], r["source"]) for r in svc.db.query(
        "SELECT date, indexed, source FROM gsc_index_history WHERE project_id=?", (alfa,))}
    assert index_history == {"2026-10-12": (45, "gsc-panel"), "2026-10-13": (50, "pcc")}
    traffic = {r["date"]: (r["clicks"], r["source"]) for r in svc.db.query(
        "SELECT date, clicks, source FROM engine_traffic_daily WHERE project_id=?", (alfa,))}
    assert traffic == {"2026-10-12": (4, "gsc-panel"), "2026-10-13": (77, "pcc")}
    assert history.import_history(svc, src) == {"daily": 0, "index_history": 0, "index_reports": 0, "events": 0,
                                                "arrivals": 0, "account_index": 0}


def test_history_import_tolerates_old_schema(svc: Services, tmp_path: Path) -> None:
    """Eski sürüm kopyası: `motor` sütunu ve dizin raporu/veri gelişi tabloları yok — olan aktarılır, hata yok."""
    pid = make_project(svc, "Örnek", "ornek.com", "sc-domain:ornek.com")
    src = make_fake_gsc_db(tmp_path / "eski.db", urls=0)
    assert history.import_history(svc, src) == {"daily": 40, "index_history": 0, "index_reports": 0, "events": 1,
                                                "arrivals": 0, "account_index": 0}
    assert svc.db.scalar("SELECT count(*) FROM gsc_site_totals WHERE project_id=?", (pid,)) == 40
    assert svc.db.scalar("SELECT kind FROM notifications WHERE dedupe_key='gsc-panel:olay:1'") == "gsc.data_arrived"


# --- saatlik kontrol ve veri gelişi ------------------------------------------------------------------------------
def test_refresh_records_each_engines_new_day_once_and_then_waits(svc: Services) -> None:
    pid = make_project(svc, "Alfa", "alfa.com", ALFA)
    add_google(svc, pid, ALFA, span(3, END - timedelta(days=1)), 10, 250)
    fake = CountingClient(rows={"date": [day_row("2026-10-13", 10, 250)]})
    svc.gsc.client = fake
    bing_days = {BING_ALFA: [("2026-10-12", 3, 40), ("2026-10-13", 4, 50)]}
    seen, label = use_bing(svc, bing_days)
    bing_site(svc, pid, BING_ALFA, label)
    bing_site(svc, pid, "https://www.alfa.com/", label)  # aynı projenin ikinci Bing sitesi: trafiği okunmaz

    # İlk kontrol yalnız başlangıç noktasını yazar: eldeki günler "yeni" sayılmaz.
    assert svc.gsc.refresh() == {"checked": ["google", "bing"], "skipped": {}, "arrived": [], "errors": []}
    assert seen == [BING_ALFA]
    assert svc.db.scalar("SELECT count(*) FROM engine_traffic_daily WHERE site=? AND source='pcc'", (BING_ALFA,)) == 2
    assert not _all_notes(svc)

    fake.rows["date"].append(day_row("2026-10-14", 12, 300))
    bing_days[BING_ALFA].append(("2026-10-14", 6, 70))
    second = svc.gsc.refresh()
    assert second["arrived"] == [{"engine": "google", "date": "2026-10-14", "previous_date": "2026-10-13"},
                                 {"engine": "bing", "date": "2026-10-14", "previous_date": "2026-10-13"}]
    notes = {n["title_tr"]: n["body_tr"] for n in _all_notes(svc) if n["kind"] == "gsc.data_arrived"}
    assert notes == {
        "Google: yeni veri 14 Ekim":
            "12 tıklama (▲ %20, +2) · 300 gösterim (▲ %20, +50) — bir önceki veri gününe (13 Ekim) göre",
        "Bing: yeni veri 14 Ekim":
            "6 tıklama (▲ %50, +2) · 70 gösterim (▲ %40, +20) — bir önceki veri gününe (13 Ekim) göre",
    }
    rows = svc.db.query("SELECT engine, date, previous_date, previous_check_at, source FROM gsc_data_arrivals"
                        " ORDER BY engine")
    assert [(r["engine"], r["date"], r["previous_date"], r["source"]) for r in rows] == [
        ("bing", "2026-10-14", "2026-10-13", "pcc"), ("google", "2026-10-14", "2026-10-13", "pcc")]
    assert all(r["previous_check_at"] for r in rows)
    # Google'a yeni gün geldi: sayfa/sorgu kırılımları için tam senkron kuyruğa alınır (günlük planla aynı anahtar).
    assert svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='gsc.sync_all' AND status='queued'") == 1

    # Gün geldikten sonra o motor 12 saat yeniden sorulmaz.
    calls, requests = len(fake.calls), len(seen)
    waiting = svc.gsc.refresh()
    assert waiting["checked"] == [] and waiting["skipped"] == {"google": "Bugünün verisi zaten geldi",
                                                               "bing": "Bugünün verisi zaten geldi"}
    assert (len(fake.calls), len(seen)) == (calls, requests)

    forced = svc.gsc.refresh(force=True)
    assert forced["checked"] == ["google", "bing"] and forced["arrived"] == []
    assert len([n for n in _all_notes(svc) if n["kind"] == "gsc.data_arrived"]) == 2
    assert svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='gsc.sync_all'") == 1


def test_refresh_skips_engines_that_are_not_connected(svc: Services) -> None:
    make_project(svc, "Alfa", "alfa.com", ALFA)
    assert svc.gsc.refresh() == {"checked": [], "arrived": [], "errors": [],
                                 "skipped": {"google": "Google hesabı bağlı değil", "bing": "Bing anahtarı yok"}}
    assert not svc.db.scalar("SELECT count(*) FROM gsc_data_arrivals")


def test_arrival_after_a_gap_names_the_skipped_days(svc: Services) -> None:
    pid = make_project(svc, "Alfa", "alfa.com", ALFA)
    add_google(svc, pid, ALFA, ["2026-10-11"], 8, 200)
    add_google(svc, pid, ALFA, ["2026-10-14"], 4, 100)
    svc.gsc._set_meta("gsc.arrival.last_date.google", "2026-10-11")
    assert svc.gsc.detect_arrivals(["google"]) == [
        {"engine": "google", "date": "2026-10-14", "previous_date": "2026-10-11"}]
    (note,) = _all_notes(svc)
    assert note["title_tr"] == "Google: yeni veri 14 Ekim (+3 gün)"
    assert note["body_tr"] == ("4 tıklama (▼ %50, −4) · 100 gösterim (▼ %50, −100)"
                               " — bir önceki veri gününe (11 Ekim) göre")
    assert (note["entity_type"], note["entity_id"]) == ("engine", "google")
    # Aynı gün ikinci kez kaydedilmez ve bildirilmez.
    assert svc.gsc.detect_arrivals(["google"]) == []
    assert svc.db.scalar("SELECT count(*) FROM gsc_data_arrivals") == 1
    assert len(_all_notes(svc)) == 1


def test_change_text_matches_gsc_panel() -> None:
    assert change_tr(12, 10) == " (▲ %20, +2)"
    assert change_tr(1500, 2000) == " (▼ %25, −500)"
    assert change_tr(5, 0) == ""


# --- uzun dönem geçmişi ve günlük senkron --------------------------------------------------------------------------
def test_backfill_fetches_long_history_once_per_property(svc: Services) -> None:
    pid = make_project(svc, "Alfa", "alfa.com", ALFA)
    fake = CountingClient(rows={"date": [day_row("2025-07-01", 3, 90), day_row("2026-10-14", 5, 100)]})
    svc.gsc.client = fake
    assert svc.gsc.backfill_project(pid) == 2
    ((prop, start, end, dims),) = fake.calls
    assert (prop, dims, end) == (ALFA, ("date",), pacific_date())
    assert (date.fromisoformat(end) - date.fromisoformat(start)).days == 480
    assert svc.gsc.backfill_project(pid) is None and len(fake.calls) == 1
    # Mülk değiştiyse (ör. alan adı mülküne geçildi) yeniden çekilir.
    svc.gsc._set_meta(f"gsc.backfill.{pid}", "https://alfa.com/")
    assert svc.gsc.backfill_project(pid) == 2 and len(fake.calls) == 2

    other = make_project(svc, "Beta", "beta.com", "sc-domain:beta.com")
    svc.gsc.client = FailingClient()
    with pytest.raises(GscServiceError, match="yanıt vermedi"):
        svc.gsc.backfill_project(other)
    assert svc.gsc._meta(f"gsc.backfill.{other}") is None  # bir sonraki senkronda yeniden denenir


def test_sync_all_covers_matched_property_without_connection_and_records_site_error(svc: Services) -> None:
    """Elle bağlanmamış ama Google hesabında doğrulanmış mülk (ornekbagis/ornekajans) de senkronlanır; hata
    sitenin kaydına yazılır, başarıda temizlenir."""
    pid = make_project(svc, "Kurban", "ornekbagis.com")
    prop = "sc-domain:ornekbagis.com"
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_sites(engine, site, project_id, verified) VALUES ('google', ?, ?, 1)",
                  (prop, pid))
    svc.gsc.client = FakeGscClient(rows={"date": [day_row("2026-10-14", 5, 100)]})
    assert sync_all_job(ctx_for(svc)) == {"synced": [pid], "failed": []}
    assert svc.gsc._meta(f"gsc.backfill.{pid}") == prop
    assert svc.db.scalar("SELECT clicks FROM gsc_site_totals WHERE project_id=? AND date='2026-10-14'", (pid,)) == 5

    svc.gsc.client = FailingClient()
    out = sync_all_job(ctx_for(svc))
    assert out == {"synced": [], "failed": [{"project_id": pid, "error_tr": "Search Console yanıt vermedi"}]}
    assert svc.db.scalar("SELECT last_error FROM engine_sites WHERE engine='google'") == "Search Console yanıt vermedi"

    svc.gsc.client = FakeGscClient(rows={"date": [day_row("2026-10-14", 5, 100)]})
    sync_all_job(ctx_for(svc))
    assert svc.db.scalar("SELECT last_error FROM engine_sites WHERE engine='google'") is None


# --- site uyarısı bildirimleri ------------------------------------------------------------------------------------
def test_site_warnings_notify_only_new_critical_and_serious(svc: Services) -> None:
    alfa = make_project(svc, "Alfa", "alfa.com", ALFA)
    add_google(svc, alfa, ALFA, span(28, END - timedelta(days=28)), 10, 300)
    add_google(svc, alfa, ALFA, span(28), 5, 150)  # tıklama ve gösterim yarıya indi: kritik + ciddi
    beta = make_project(svc, "Beta", "beta.com", "sc-domain:beta.com")
    add_google(svc, beta, "sc-domain:beta.com", span(56), 20, 400)
    # İlk çalıştırma yalnız mevcut uyarıları kaydeder (eski uyarılar toplu bildirim olmasın).
    assert svc.gsc.notify_site_warnings() == 0
    assert svc.gsc.notify_site_warnings() == 0

    svc.indexing.store_engine_sitemaps(beta, "google", [{"path": "https://beta.com/sitemap.xml",
                                                         "last_downloaded": now_iso(), "errors": 2, "url_count": 10}])
    assert svc.gsc.notify_site_warnings() == 1
    (note,) = [n for n in _all_notes(svc) if n["kind"] == "gsc.site_warning"]
    assert (note["title_tr"], note["severity"], note["body_tr"], note["project_id"]) == (
        "Beta: Sitemap'te 2 hata", "error", "Kritik uyarı", beta)
    # Uyarı sürdükçe yeniden yazılmaz; "uyarı" seviyesindekiler (ör. sitemap gönderilmemiş) hiç bildirilmez.
    assert svc.gsc.notify_site_warnings() == 0
    assert [e["engine"] for e in panel.events(svc) if e["kind"] == "gsc.site_warning"] == ["google"]


# --- URL Denetimi: dizine giriş/çıkış, dizin geçmişi, günlük denetim -----------------------------------------------
def test_inspection_transitions_record_times_and_notify(svc: Services) -> None:
    pid = make_project(svc, "Alfa", "alfa.com", ALFA)
    urls = [f"https://alfa.com/{u}" for u in ("a", "b", "c")]
    for u in urls:
        add_page(svc, pid, u)
    connect_google(svc)
    fake = FakeGscClient(inspections={urls[1]: NOT_INDEXED})
    svc.indexing.gsc_client = lambda: fake  # type: ignore[method-assign]

    first = svc.indexing.inspect_urls(pid, urls)
    # İlk denetim bir geçiş sayılmaz (önceki durum bilinmiyor).
    assert (first["newly_indexed"], first["dropped"]) == (0, 0)
    assert not [n for n in _all_notes(svc) if n["kind"].startswith("gsc.index_")]

    fake.inspections = {urls[2]: NOT_INDEXED}  # b dizine girdi, c dizinden çıktı
    second = svc.indexing.inspect_urls(pid, urls)
    assert (second["newly_indexed"], second["dropped"]) == (1, 1)
    rows = {r["url"]: r for r in svc.db.query(
        "SELECT url, indexed_at, dropped_at FROM url_inspection_latest WHERE project_id=?", (pid,))}
    assert rows[urls[1]]["indexed_at"] and rows[urls[1]]["dropped_at"] is None
    assert rows[urls[2]]["dropped_at"] and rows[urls[2]]["indexed_at"] is None
    assert rows[urls[0]]["indexed_at"] is None and rows[urls[0]]["dropped_at"] is None
    notes = {n["kind"]: n for n in _all_notes(svc)}
    assert (notes["gsc.index_added"]["title_tr"], notes["gsc.index_added"]["body_tr"],
            notes["gsc.index_added"]["severity"]) == ("Alfa: Google'da 1 sayfa dizine eklendi", "/b", "success")
    assert (notes["gsc.index_dropped"]["title_tr"], notes["gsc.index_dropped"]["body_tr"],
            notes["gsc.index_dropped"]["severity"]) == ("Alfa: Google'da 1 sayfa dizinden çıktı", "/c", "warning")
    counts = panel.inspection_counts(svc.db)[pid]
    assert (counts["total"], counts["indexed"], counts["added7"], counts["dropped7"]) == (3, 2, 1, 1)
    assert {e["kind"] for e in panel.events(svc, engine="google")} >= {"gsc.index_added", "gsc.index_dropped"}

    # Dizin geçmişi: günün kaydı yazılır, gün içinde tekrar çağrılınca aynı satır güncellenir.
    assert svc.gsc.snapshot_index_history() == 1
    assert svc.gsc.snapshot_index_history() == 1
    (hist,) = svc.db.query("SELECT indexed, inspected, total, source FROM gsc_index_history WHERE project_id=?", (pid,))
    assert hist == {"indexed": 2, "inspected": 3, "total": 3, "source": "pcc"}


def test_inspect_all_job_uses_the_daily_limit_minus_todays_usage(svc: Services) -> None:
    pids = {name: make_project(svc, name, f"{name.lower()}.com", f"sc-domain:{name.lower()}.com")
            for name in ("Alfa", "Beta", "Gamma")}
    # Hiç denetlenmemiş sayfalardan en yeni bulunan önce gelir (inspection_targets); tarihler açık verilir ki aynı
    # milisaniyede eklenen sayfaların sırası şansa kalmasın: c en yeni.
    for name, pid in pids.items():
        for i, u in enumerate(("a", "b", "c")):
            add_page(svc, pid, f"https://{name.lower()}.com/{u}", first_seen=f"2026-10-1{i}T00:00:00.000Z")
    ctx = ctx_for(svc)
    svc.settings.update({"indexing.inspect_daily_limit": 0})
    assert inspect_all_job(ctx) == {"skipped_tr": "Günlük URL Denetimi ayarlardan kapalı"}
    svc.settings.update({"indexing.inspect_daily_limit": 2})
    assert inspect_all_job(ctx) == {"skipped_tr": "Google hesabı bağlı değil"}

    connect_google(svc)
    fake = FakeGscClient()
    svc.indexing.gsc_client = lambda: fake  # type: ignore[method-assign]
    quota.reserve(svc.db, "sc-domain:beta.com", 1)   # Beta'da bugün elle 1 denetim yapıldı: 1 hak kaldı
    quota.reserve(svc.db, "sc-domain:gamma.com", 2)  # Gamma'nın günlük sınırı doldu: atlanır
    out = inspect_all_job(ctx)
    assert out["projects"] == [pids["Alfa"], pids["Beta"]]
    assert (out["inspected"], out["errors"]) == (3, [])
    assert sorted(fake.inspected) == ["https://alfa.com/b", "https://alfa.com/c", "https://beta.com/c"]
    # Denetimden sonra dizin geçmişi yazılır.
    assert svc.db.scalar("SELECT count(*) FROM gsc_index_history WHERE source='pcc'") == 2


def test_daily_inspection_waits_while_gsc_panel_still_runs(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc, "Alfa", "alfa.com", "sc-domain:alfa.com")
    for i, u in enumerate(("a", "b")):
        add_page(svc, pid, f"https://alfa.com/{u}", first_seen=f"2026-10-1{i}T00:00:00.000Z")
    connect_google(svc)
    fake = FakeGscClient()
    svc.indexing.gsc_client = lambda: fake  # type: ignore[method-assign]
    gsc_db = tmp_path / "gsc-panel" / "gsc.db"
    gsc_db.parent.mkdir()
    gsc_db.write_bytes(b"")   # gsc-panel veritabanına az önce yazdı ve Windows açılışında başlıyor: hâlâ çalışıyor
    autostart(svc)
    svc.settings.update({"legacy.gsc_db_path": str(gsc_db), "indexing.inspect_daily_limit": 1})
    ctx = ctx_for(svc)

    out = inspect_all_job(ctx)
    assert out["skipped_tr"].startswith("gsc-panel kendi günlük URL Denetimini sürdürüyor (son etkinlik ")
    assert fake.inspected == []
    # Dün yazdıysa bugün yine çalışacaktır: beklenir.
    yesterday = time.time() - 25 * 3600
    os.utime(gsc_db, (yesterday, yesterday))
    assert inspect_all_job(ctx)["skipped_tr"].startswith("gsc-panel kendi günlük URL Denetimini sürdürüyor")
    # Elle başlatılan denetim gsc-panel çalışırken de yapılır.
    ctx.payload = {"manual": True}
    assert inspect_all_job(ctx)["inspected"] == 1
    assert fake.inspected == ["https://alfa.com/b"]
    # gsc-panel bir günden uzun süredir yazmıyorsa (devreden çıktı) günlük denetim PCC'de kendiliğinden çalışır.
    ctx.payload = {}
    old = time.time() - 27 * 3600
    os.utime(gsc_db, (old, old))
    svc.settings.update({"indexing.inspect_daily_limit": 2})
    assert inspect_all_job(ctx)["inspected"] == 1
    assert fake.inspected == ["https://alfa.com/b", "https://alfa.com/a"]


def test_daily_inspection_takes_over_the_next_quota_day_once_gsc_panel_is_retired(svc: Services,
                                                                                   tmp_path: Path) -> None:
    """Faz 30: kullanıcı gsc-panel'i devreden çıkardı (açılış kısayolu yedekte). PCC yalnız gsc-panel'in son yazdığı
    Google kota gününde bekler; ertesi kota gününde 26 saat dolmadan devralır."""
    pid = make_project(svc, "Alfa", "alfa.com", "sc-domain:alfa.com")
    for i, u in enumerate(("a", "b", "c")):
        add_page(svc, pid, f"https://alfa.com/{u}", first_seen=f"2026-10-1{i}T00:00:00.000Z")
    connect_google(svc)
    fake = FakeGscClient()
    svc.indexing.gsc_client = lambda: fake  # type: ignore[method-assign]
    gsc_db = tmp_path / "gsc-panel" / "gsc.db"
    gsc_db.parent.mkdir()
    gsc_db.write_bytes(b"")   # gsc-panel kapatılmadan hemen önce yazdı (bugünkü kotadan harcamış olabilir)
    svc.settings.update({"legacy.gsc_db_path": str(gsc_db), "indexing.inspect_daily_limit": 1})
    assert not svc.legacy.autostarts()
    ctx = ctx_for(svc)

    out = inspect_all_job(ctx)
    assert out["skipped_tr"].startswith("gsc-panel bugünkü Google kotasından harcamış olabilir (son etkinlik ")
    assert fake.inspected == []
    # Ertesi kota günü (25 saat önce yazmak her zaman önceki Pasifik gününe düşer): PCC devralır.
    yesterday = time.time() - 25 * 3600
    os.utime(gsc_db, (yesterday, yesterday))
    assert pacific_date(datetime.fromtimestamp(yesterday, UTC)) != pacific_date()
    assert inspect_all_job(ctx)["inspected"] == 1
    # Salt-okunur okuyucunun (PCC'nin kopyası) oluşturduğu boş -wal yazma sayılmaz; içi dolu -wal sayılır.
    wal = gsc_db.with_name("gsc.db-wal")
    wal.write_bytes(b"")
    assert svc.legacy.last_write() == pytest.approx(yesterday)
    svc.settings.update({"indexing.inspect_daily_limit": 2})   # bugün 1 denetim yapıldı: 1 hak kaldı
    assert inspect_all_job(ctx)["inspected"] == 1
    wal.write_bytes(b"x")
    assert inspect_all_job(ctx)["skipped_tr"].startswith("gsc-panel bugünkü Google kotasından harcamış olabilir")
    assert fake.inspected == ["https://alfa.com/c", "https://alfa.com/b"]


# --- Bing'de asıl site ---------------------------------------------------------------------------------------------
def test_primary_site_prefers_exact_host_then_www_variant_then_first(svc: Services) -> None:
    www = make_project(svc, "Www", "www.ornek.com")
    beta = make_project(svc, "Beta", "beta.com")
    gamma = make_project(svc, "Gamma", "gamma.com")
    for pid, site in ((www, "https://ornek.com/"), (www, "https://www.ornek.com/"), (beta, "https://blog.beta.com/"),
                      (beta, "https://www.beta.com/"), (gamma, "https://b.gamma.net/"), (gamma, "https://a.gamma.net/")):
        add_bing_site(svc, pid, site)
    assert svc.indexing.primary_sites("bing") == {www: "https://www.ornek.com/", beta: "https://www.beta.com/",
                                                  gamma: "https://a.gamma.net/"}
    assert Indexing.site_host("google", "sc-domain:Ornek.com") == "ornek.com"
    assert Indexing.site_host("yandex", "https:www.ornek.com:443") == "www.ornek.com"
    assert Indexing.site_host("bing", "https://WWW.Ornek.com/") == "www.ornek.com"


# --- ilk açılış -----------------------------------------------------------------------------------------------------
CATCHUP_KINDS = ("legacy.gsc_snapshot", "gsc.sync_all", "indexing.engine_sync")


def catchup_jobs(svc: Services) -> list[dict[str, Any]]:
    return svc.db.query("SELECT kind, run_after FROM jobs WHERE kind IN (?, ?, ?) ORDER BY id", CATCHUP_KINDS)


def test_first_start_catchup_is_queued_once_and_delayed(svc: Services) -> None:
    svc._ensure_traffic_catchup()
    jobs = catchup_jobs(svc)
    assert [j["kind"] for j in jobs] == list(CATCHUP_KINDS)
    # Açılıştan sonra beklenir: ağ ve arayüz otursun, zamanlayıcının ilk planlarıyla çakışmasın.
    assert all(parse_iso(j["run_after"]) > utcnow() + timedelta(seconds=60) for j in jobs)
    assert svc.db.scalar("SELECT value FROM app_meta WHERE key='gsc.traffic_catchup'")
    svc._ensure_traffic_catchup()
    assert len(catchup_jobs(svc)) == 3


def test_catchup_runs_once_more_after_version_bump(svc: Services) -> None:
    """Faz 30: önceki sürümde yakalama yapılmış (yalnız zaman damgası var) → yeni sürümün ilk açılışında bir kez daha
    (gsc-panel kapandıktan sonraki son kopya + düzeltilmiş senkron); sonra tekrar etmez."""
    with svc.db.tx() as c:
        c.execute("INSERT INTO app_meta(key, value) VALUES ('gsc.traffic_catchup', '2026-10-16T18:00:00.000Z')")
    svc._ensure_traffic_catchup()
    assert [j["kind"] for j in catchup_jobs(svc)] == list(CATCHUP_KINDS)
    assert svc.db.scalar("SELECT value FROM app_meta WHERE key='gsc.traffic_catchup_version'") == TRAFFIC_CATCHUP
    svc._ensure_traffic_catchup()
    assert len(catchup_jobs(svc)) == 3


def test_catchup_on_server_has_no_local_legacy_copy(svc: Services) -> None:
    svc.cfg.mode = "server"
    svc._ensure_traffic_catchup()
    assert [j["kind"] for j in catchup_jobs(svc)] == ["gsc.sync_all", "indexing.engine_sync"]
