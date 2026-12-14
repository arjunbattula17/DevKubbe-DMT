# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""gsc-panel geçmişinin PCC tablolarına aktarımı (Faz 29) — eski aracın SALT-OKUNUR kopyasından, her kopyadan
sonra yeniden çalışır ve yalnız eksikleri ekler (aynı satır ikinci kez yazılmaz).

PCC'nin kendi verisi her zaman korunur: çakışan günde aktarım yazmaz. Faz 30: daha önce gsc-panel'den aktarılmış
bir gün gsc-panel'de sonradan güncellendiyse (ör. gün içinde ikinci kez yazılan dizin özeti) aktarılan satır da
güncellenir; ayırt edilebilen tablolarda (`source`) PCC'nin kendi satırına yine dokunulmaz.
- `gunluk` → Google: gsc_site_totals · Bing/Yandex: engine_traffic_daily (source='gsc-panel')
- `indeks_gecmis` → gsc_index_history (URL Denetimi özetinin günlük geçmişi)
- `dizin_rapor_gecmis` + `dizin_rapor` → engine_index_stats. Search Console'un "Sayfa dizine ekleme" raporu
  (dizindeki/dizin dışı sayfa ve nedenleri) API'de yok; gsc-panel Chrome'dan okuyordu, geçmişi buraya taşınır.
- `olaylar` → notifications (PCC'deki karşılık türleriyle; okunmuş sayılır, Windows bildirimi gösterilmez)
- `veri_gelis` → gsc_data_arrivals (motorların yeni günü hangi saatlerde yayınladığı)
- `ayarlar.json` `gsc_hesap` → `gsc.account_index` (kullanıcı PCC'de hiç değiştirmediyse)

Eski sürüm kopyalarında tablo/sütun eksik olabilir; eksik olan atlanır.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.indexing.service import _legacy_time
from pcc.legacy_gsc import property_domain
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.gsc.history")

# gsc-panel olay türü → (PCC bildirim türü, önem)
EVENT_KINDS: dict[str, tuple[str, str]] = {
    "veri": ("gsc.data_arrived", "info"),
    "bilgi": ("indexing.batch_done", "info"),
    "indeks_eklendi": ("gsc.index_added", "success"),
    "indeks_cikti": ("gsc.index_dropped", "warning"),
    "uyari": ("gsc.site_warning", "warning"),
    "hata": ("gsc.site_warning", "error"),
}
FALLBACK_KIND = "gsc_panel.event"
ENGINES = ("google", "bing", "yandex")


def _tables(conn: sqlite3.Connection) -> dict[str, set[str]]:
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return {n: {r[1] for r in conn.execute(f'PRAGMA table_info("{n}")')} for n in names}


class _Sites:
    """gsc-panel site anahtarı ('sc-domain:x.com', 'https://www.x.com/', 'alan:x.com') → PCC projesi."""

    def __init__(self, svc: Services, conn: sqlite3.Connection, tables: dict[str, set[str]]) -> None:
        self.svc = svc
        db = svc.db
        self.google = {r["site"]: r["project_id"] for r in db.query(
            "SELECT site, project_id FROM engine_sites WHERE engine='google' AND project_id IS NOT NULL")}
        self.engine_sites = {(r["engine"], r["site"]): r["project_id"] for r in db.query(
            "SELECT engine, site, project_id FROM engine_sites WHERE project_id IS NOT NULL")}
        self.connections = {str(r["prop"]): r["project_id"] for r in db.query(
            "SELECT project_id, json_extract(config_json, '$.property') AS prop FROM project_connections"
            " WHERE kind='gsc'") if r["prop"]}
        self.domains: dict[str, str] = {}
        if "alan" in tables.get("siteler", set()):
            self.domains = {r["site"]: r["alan"] for r in conn.execute("SELECT site, alan FROM siteler") if r["alan"]}
        self.motor_ids: dict[tuple[str, str], str] = {}
        if {"motor", "site", "motor_id"} <= tables.get("motor_site", set()):
            self.motor_ids = {(r["motor"], r["site"]): r["motor_id"] for r in conn.execute(
                "SELECT motor, site, motor_id FROM motor_site WHERE motor_id IS NOT NULL")}
        self._cache: dict[tuple[str, str], int | None] = {}

    def host(self, site: str) -> str:
        if site in self.domains:
            return self.domains[site].lower()
        if site.startswith("alan:"):
            return site.removeprefix("alan:").lower()
        return property_domain(site)

    def engine_site(self, engine: str, site: str) -> str | None:
        """Sitenin o motordaki kimliği: Google'da site anahtarının kendisi (mülk), diğerlerinde motor_site."""
        if engine == "google":
            return None if site.startswith("alan:") else site
        return self.motor_ids.get((engine, site))

    def project(self, site: str | None, engine: str = "google") -> int | None:
        if not site:
            return None
        key = (engine, site)
        if key not in self._cache:
            pid = self.connections.get(site) or self.google.get(site)
            motor_id = self.motor_ids.get((engine, site))
            if pid is None and motor_id:
                pid = self.engine_sites.get((engine, motor_id))
            if pid is None:
                pid = self.svc.indexing._project_for_host(self.host(site))
            self._cache[key] = pid
        return self._cache[key]


def import_history(svc: Services, snapshot: Path) -> dict[str, int]:
    """Kopyadaki geçmişi aktarır; tablo başına eklenen satır sayısını döner."""
    with closing(sqlite3.connect(f"file:{snapshot.as_posix()}?mode=ro", uri=True, timeout=30)) as conn:
        conn.row_factory = sqlite3.Row
        tables = _tables(conn)
        sites = _Sites(svc, conn, tables)
        now = now_iso()
        out = {
            "daily": _daily(svc, conn, tables, sites, now),
            "index_history": _index_history(svc, conn, tables, sites, now),
            "index_reports": _index_reports(svc, conn, tables, sites, now),
            "events": _events(svc, conn, tables, sites),
            "arrivals": _arrivals(svc, conn, tables),
        }
    out["account_index"] = _account_index(svc)
    for p in svc.db.query("SELECT id FROM projects WHERE status <> 'archived'"):
        svc.indexing.sync_legacy_inspections(p["id"])
    if any(out.values()):
        svc.audit.record("legacy.gsc.history", "gsc-panel geçmişi DevKubbe tablolarına aktarıldı",
                         entity_type="legacy_import", entity_id=snapshot.name, details=out)
    return out


def _daily(svc: Services, conn: sqlite3.Connection, tables: dict[str, set[str]], sites: _Sites, now: str) -> int:
    cols = tables.get("gunluk")
    if not cols or not {"site", "tarih", "tiklama", "gosterim"} <= cols:
        return 0
    has_motor = "motor" in cols
    google: list[tuple[Any, ...]] = []
    others: list[tuple[Any, ...]] = []
    for r in conn.execute("SELECT * FROM gunluk WHERE tarih IS NOT NULL ORDER BY tarih"):
        engine = (r["motor"] if has_motor else None) or "google"
        if engine not in ENGINES:
            continue
        site_id = sites.engine_site(engine, r["site"])
        pid = sites.project(r["site"], engine)
        if not site_id or pid is None:
            continue
        clicks, imps = int(r["tiklama"] or 0), int(r["gosterim"] or 0)
        if engine == "google":
            google.append((pid, site_id, r["tarih"], clicks, imps, float(r["ctr"] or 0) if "ctr" in cols else 0.0,
                           float(r["pozisyon"] or 0) if "pozisyon" in cols else 0.0, now, now))
        else:
            others.append((pid, engine, site_id, r["tarih"], clicks, imps, now))
    n = 0
    with svc.db.tx() as c:
        if google:
            n += c.executemany(
                "INSERT INTO gsc_site_totals(project_id, property, date, clicks, impressions, ctr, position,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(project_id, property, date) DO NOTHING", google).rowcount
        if others:
            n += c.executemany(
                "INSERT INTO engine_traffic_daily(project_id, engine, site, date, clicks, impressions, source,"
                " fetched_at) VALUES (?, ?, ?, ?, ?, ?, 'gsc-panel', ?)"
                " ON CONFLICT(project_id, engine, site, date) DO UPDATE SET clicks=excluded.clicks,"
                " impressions=excluded.impressions, fetched_at=excluded.fetched_at"
                " WHERE engine_traffic_daily.source='gsc-panel' AND (engine_traffic_daily.clicks IS NOT excluded.clicks"
                " OR engine_traffic_daily.impressions IS NOT excluded.impressions)", others).rowcount
    return max(0, n)


def _index_history(svc: Services, conn: sqlite3.Connection, tables: dict[str, set[str]], sites: _Sites,
                   now: str) -> int:
    cols = tables.get("indeks_gecmis")
    if not cols or not {"site", "tarih", "indekste", "denetlenen", "toplam"} <= cols:
        return 0
    rows = [(pid, r["tarih"], r["indekste"], r["denetlenen"], r["toplam"], now)
            for r in conn.execute("SELECT * FROM indeks_gecmis WHERE tarih IS NOT NULL")
            if (pid := sites.project(r["site"])) is not None]
    if not rows:
        return 0
    with svc.db.tx() as c:
        return max(0, c.executemany(
            "INSERT INTO gsc_index_history(project_id, date, indexed, inspected, total, source, recorded_at)"
            " VALUES (?, ?, ?, ?, ?, 'gsc-panel', ?) ON CONFLICT(project_id, date) DO UPDATE SET"
            " indexed=excluded.indexed, inspected=excluded.inspected, total=excluded.total,"
            " recorded_at=excluded.recorded_at WHERE gsc_index_history.source='gsc-panel'"
            " AND (gsc_index_history.indexed IS NOT excluded.indexed OR gsc_index_history.inspected IS NOT"
            " excluded.inspected OR gsc_index_history.total IS NOT excluded.total)", rows).rowcount)


def _index_reports(svc: Services, conn: sqlite3.Connection, tables: dict[str, set[str]], sites: _Sites,
                   now: str) -> int:
    n = 0
    source = json.dumps({"source": "gsc-panel"})
    hist = tables.get("dizin_rapor_gecmis")
    if hist and {"motor", "site", "tarih", "indekste", "disinda"} <= hist:
        rows = [(pid, r["motor"], r["tarih"], r["indekste"], r["disinda"], source, now)
                for r in conn.execute("SELECT * FROM dizin_rapor_gecmis WHERE tarih IS NOT NULL")
                if r["motor"] in ENGINES and (pid := sites.project(r["site"], r["motor"])) is not None]
        if rows:
            with svc.db.tx() as c:
                n += max(0, c.executemany(
                    "INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, extra_json,"
                    " fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, engine, date) DO NOTHING",
                    rows).rowcount)
    latest = tables.get("dizin_rapor")
    if latest and {"motor", "site", "rapor_tarihi", "indekste", "disinda", "nedenler"} <= latest:
        # Son raporun nedenleri (ör. "Yönlendirmeli sayfa: 1.502") o günün satırına eklenir. PCC'nin kendi
        # satırına dokunulmaz; gsc-panel'den gelen satır her kopyada güncellenir.
        with svc.db.tx() as c:
            for r in conn.execute("SELECT * FROM dizin_rapor WHERE rapor_tarihi IS NOT NULL"):
                pid = sites.project(r["site"], r["motor"])
                if r["motor"] not in ENGINES or pid is None:
                    continue
                try:
                    reasons = [{"reason": x.get("neden"), "source": x.get("kaynak"), "count": x.get("adet")}
                               for x in json.loads(r["nedenler"] or "[]") if isinstance(x, dict)]
                except ValueError:
                    reasons = []
                extra = json.dumps({"source": "gsc-panel", "reasons": reasons, "report_date": r["rapor_tarihi"],
                                    "read_at": _legacy_time(r["okuma"]) if "okuma" in latest else None},
                                   ensure_ascii=False)
                n += max(0, c.execute(
                    "INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, extra_json,"
                    " fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, engine, date) DO UPDATE SET"
                    " extra_json=excluded.extra_json WHERE json_extract(engine_index_stats.extra_json, '$.source')"
                    "='gsc-panel' AND engine_index_stats.extra_json <> excluded.extra_json",
                    (pid, r["motor"], r["rapor_tarihi"][:10], r["indekste"], r["disinda"], extra, now)).rowcount)
    return n


def _events(svc: Services, conn: sqlite3.Connection, tables: dict[str, set[str]], sites: _Sites) -> int:
    cols = tables.get("olaylar")
    if not cols or not {"id", "zaman", "tur", "baslik"} <= cols:
        return 0
    n = 0
    with svc.db.tx() as c:
        for r in conn.execute("SELECT * FROM olaylar ORDER BY id"):
            ts = _legacy_time(r["zaman"])
            if not ts or not r["baslik"]:
                continue
            kind, severity = EVENT_KINDS.get(r["tur"], (FALLBACK_KIND, "info"))
            detail = r["detay"] if "detay" in cols else None
            if r["tur"] == "uyari" and detail == "Kritik uyarı":
                severity = "error"
            engine = r["motor"] if "motor" in cols and r["motor"] in ENGINES else None
            pid = sites.project(r["site"] if "site" in cols else None, engine or "google")
            key = f"gsc-panel:olay:{r['id']}"
            n += c.execute(
                "INSERT INTO notifications(ts, project_id, kind, severity, title_tr, body_tr, entity_type, entity_id,"
                " dedupe_key, read_at, delivered_os_at) SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?"
                " WHERE NOT EXISTS (SELECT 1 FROM notifications WHERE dedupe_key=?)",
                (ts, pid, kind, severity, r["baslik"], detail or None, "engine" if engine else None, engine, key,
                 ts, ts, key)).rowcount
    return n


def _arrivals(svc: Services, conn: sqlite3.Connection, tables: dict[str, set[str]]) -> int:
    cols = tables.get("veri_gelis")
    if not cols or not {"zaman", "tarih"} <= cols:
        return 0
    rows = []
    for r in conn.execute("SELECT * FROM veri_gelis WHERE tarih IS NOT NULL ORDER BY zaman"):
        engine = (r["motor"] if "motor" in cols else None) or "google"
        detected = _legacy_time(r["zaman"])
        if engine not in ENGINES or not detected:
            continue
        rows.append((engine, r["tarih"], r["onceki_tarih"] if "onceki_tarih" in cols else None, detected,
                     _legacy_time(r["onceki_kontrol"]) if "onceki_kontrol" in cols else None))
    if not rows:
        return 0
    with svc.db.tx() as c:
        return max(0, c.executemany(
            "INSERT OR IGNORE INTO gsc_data_arrivals(engine, date, previous_date, detected_at, previous_check_at,"
            " source) VALUES (?, ?, ?, ?, ?, 'gsc-panel')", rows).rowcount)


def _account_index(svc: Services) -> int:
    """gsc-panel'in Search Console bağlantılarında kullandığı Google hesabı sırası (`/u/N/`). Kullanıcı PCC'de bu
    ayarı hiç değiştirmediyse bir kez aktarılır; gsc-panel dosyasına yalnız okumak için bakılır."""
    if svc.db.scalar("SELECT 1 FROM settings WHERE scope='global' AND scope_id=0 AND key='gsc.account_index'"):
        return 0
    path = svc.indexing.gsc_panel_dir().parent / "ayarlar.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("gsc_hesap")
    except (OSError, ValueError, AttributeError):
        return 0
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 9:
        return 0
    svc.settings.update({"gsc.account_index": value})
    svc.audit.record("settings.update", f"Search Console hesap sırası gsc-panel'den aktarıldı (/u/{value}/)",
                     details={"gsc.account_index": value, "kaynak": str(path)})
    return 1
