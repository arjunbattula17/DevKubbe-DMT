# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 85: kurulum profili, genel varsayılanlar, yerel saat dilimi ve kullanımdaki kurulumun korunması (0061)."""

from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from conftest import legacy_migrations
from pcc import timeutil
from pcc.db.database import Database
from pcc.db.migrate import MIGRATIONS_DIR, migrate
from pcc.paths import AppPaths
from pcc.profile import load, parse
from pcc.services import RuntimeConfig, Services
from pcc.settings import DEFAULTS, Settings, SettingsError


def _fresh(paths: AppPaths) -> Services:
    s = Services(paths, RuntimeConfig(boot_id="testboot0002", token="t" * 24, dev=False, port=18766))
    s.init_storage()
    return s


def test_genel_varsayilanlar_kisisel_deger_tasimaz(personal_patterns: list[re.Pattern[str]]) -> None:
    assert DEFAULTS["discovery.roots"] == []
    assert DEFAULTS["legacy.gsc_db_path"] == "" and DEFAULTS["indexing.gsc_panel_dir"] == ""
    assert DEFAULTS["indexing.auto_approve"] is False and DEFAULTS["appstore.console_enabled"] is False
    assert DEFAULTS["app.timezone"] == "" and DEFAULTS["impact.islamic_calendar"] is False
    assert DEFAULTS["radar.source_pack"] == ""
    text = repr(DEFAULTS).lower()
    for word in ("gsc-panel\\\\veri", "umre"):
        assert word not in text
    for pattern in personal_patterns:
        assert not pattern.search(text), pattern.pattern


def test_yeni_kurulum_genel_varsayilanlarla_acilir(tmp_path: Path) -> None:
    s = _fresh(AppPaths(tmp_path / "veri"))
    try:
        assert s.settings.get("indexing.auto_approve") is False
        assert s.settings.get("app.timezone") == ""
        assert s.radar.sources() == []  # paket seçili değilse hazır kaynak eklenmez
        assert s.radar._default_keywords() == []
        # Eski araç tanımlı değil: yol var olmayan bir yere çıkar, hiçbir şey okunmaz.
        assert not s.legacy.source_path().exists() and s.legacy.last_write() is None
        assert not s.indexing.gsc_panel_dir().exists()
        assert s.indexing.chrome_profile_dir() == s.paths.root / "chrome"
    finally:
        s.db.close_all()


def test_profil_varsayilani_ezer_veritabani_profili_ezer(tmp_path: Path) -> None:
    root = tmp_path / "veri"
    root.mkdir()
    (root / "profile.yaml").write_text(
        "settings:\n  discovery.roots: ['D:/projeler']\n  indexing.auto_approve: true\n", encoding="utf-8")
    s = _fresh(AppPaths(root))
    try:
        assert s.profile.path == root / "profile.yaml" and s.profile.error is None
        assert s.settings.get("discovery.roots") == ["D:/projeler"]
        assert s.settings.all()["indexing.auto_approve"] is True
        s.settings.update({"indexing.auto_approve": False})
        assert s.settings.get("indexing.auto_approve") is False
    finally:
        s.db.close_all()


def test_profil_ortam_degiskeniyle_verilir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "baska.json"
    f.write_text('{"settings": {"app.timezone": "America/New_York"}}', encoding="utf-8")
    monkeypatch.setenv("PCC_PROFILE", str(f))
    p = load(tmp_path / "yok")
    assert p.path == f and p.settings == {"app.timezone": "America/New_York"}


@pytest.mark.parametrize("text", [
    "settings:\n  bilinmeyen.ayar: 1\n",
    "settings:\n  indexing.auto_approve: 'evet'\n",
    "settings:\n  app.timezone: Mars/Olympus\n",
    "baska: 1\n",
    "radar:\n  presets: [1, 2]\n",
    "settings: [\n",
])
def test_bozuk_profil_uygulamayi_dusurmez(tmp_path: Path, text: str) -> None:
    (tmp_path / "profile.yaml").write_text(text, encoding="utf-8")
    p = load(tmp_path)
    assert p.error and p.settings == {} and p.radar_presets == {}


def test_bozuk_profil_hatasi_ayrintili(tmp_path: Path) -> None:
    with pytest.raises((SettingsError, ValueError)):
        parse("settings:\n  crawl.concurrency: 99\n", "yaml")


def test_saat_dilimi_ayarla_degisir(svc: Services) -> None:
    at = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    assert timeutil.next_tr_time("16:00", at).hour == 13  # İstanbul UTC+3
    svc.settings.update({"app.timezone": "America/New_York"})
    assert timeutil.LOCAL_TZ.name == "America/New_York"
    assert timeutil.next_tr_time("16:00", at).hour == 20  # New York yazın UTC-4
    assert timeutil.tr_window("15:00", "17:00", at) is None
    assert timeutil.tr_window("07:00", "09:00", at) is not None
    with pytest.raises(SettingsError):
        svc.settings.update({"app.timezone": "Bilinmeyen/Yer"})
    svc.settings.update({"app.timezone": ""})
    assert timeutil.LOCAL_TZ.name == ""


def test_yaz_saati_gecisi_dogru(svc: Services) -> None:
    svc.settings.update({"app.timezone": "Europe/Berlin"})
    winter = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    summer = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    assert winter.astimezone(timeutil.TR_TZ).hour == 13
    assert summer.astimezone(timeutil.TR_TZ).hour == 14
    assert timeutil.tr_now().utcoffset() is not None


def test_islami_takvim_ayara_bagli(svc: Services) -> None:
    pid = svc.projects.create({"name": "Blog", "slug": "blog", "primary_domain": "blog.example.com"})["id"]
    assert any(n["kind"] == "ramadan" for n in svc.impact.calendar_notes(pid))
    svc.settings.update({"impact.islamic_calendar": False})
    assert not any(n["kind"] in ("ramadan", "hajj") for n in svc.impact.calendar_notes(pid))


def _db_until(tmp_path: Path, last: int) -> tuple[Database, Path]:
    part = tmp_path / "gecisler"
    part.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if int(f.name[:4]) <= last:
            shutil.copy(f, part / f.name)
    db = Database(tmp_path / "pcc.db")
    db.init()
    (tmp_path / "yedek").mkdir()
    migrate(db, tmp_path / "yedek", part)
    return db, tmp_path / "yedek"


@legacy_migrations
def test_0061_kullanimdaki_kurulumu_korur(tmp_path: Path) -> None:
    db, backups = _db_until(tmp_path, 60)
    try:
        with db.tx() as c:
            c.execute("INSERT INTO projects(name, slug, status, created_at, updated_at)"
                      " VALUES ('A', 'aa', 'active', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
            c.execute("INSERT INTO settings(scope, scope_id, key, value_json, updated_at)"
                      " VALUES ('global', 0, 'indexing.auto_approve', 'false', '2026-01-01T00:00:00Z')")
        migrate(db, backups)
        st = Settings(db)
        assert st.get("indexing.auto_approve") is False  # kullanıcının seçimi korunur
        assert st.get("appstore.console_enabled") is True
        assert st.get("app.timezone") == "Europe/Istanbul"
        assert st.get("impact.islamic_calendar") is True and st.get("radar.source_pack") == "tr-hac-umre"
    finally:
        db.close_all()


@legacy_migrations
def test_0061_bos_kurulumda_bir_sey_yazmaz(tmp_path: Path) -> None:
    db, backups = _db_until(tmp_path, 60)
    try:
        migrate(db, backups)
        assert db.scalar("SELECT count(*) FROM settings") == 0
    finally:
        db.close_all()


def test_deneysel_chrome_otomasyonu_varsayilan_kapali(tmp_path: Path) -> None:
    """Faz 89: Search Console/Play Console arayüz otomasyonu yeni kurulumda kapalıdır; hiçbir Chrome yolu açılmaz."""
    from pcc.indexing.service import IndexingError

    assert DEFAULTS["experimental.chrome_automation"] is False
    s = _fresh(AppPaths(tmp_path / "veri"))
    try:
        with pytest.raises(IndexingError, match="deneysel"):
            s.indexing._requester()
        with pytest.raises(IndexingError, match="deneysel"):
            s.indexing.prepare_batch("google")
        assert "deneysel" in s.indexing.google_daily_tick()["skipped_tr"]
        with pytest.raises(IndexingError, match="deneysel"):
            s.appstore.console._reader()
        s.scheduler.ensure_defaults()
        enabled = {r["key"]: r["enabled"] for r in s.db.query(
            "SELECT key, enabled FROM schedules WHERE key IN ('indexing.google_report', 'appstore.console')")}
        assert enabled and not any(enabled.values())
    finally:
        s.db.close_all()


@legacy_migrations
def test_0064_kullanimdaki_kurulumda_chrome_otomasyonu_acik_kalir(tmp_path: Path) -> None:
    db, backups = _db_until(tmp_path, 63)
    try:
        with db.tx() as c:
            c.execute("INSERT INTO projects(name, slug, status, created_at, updated_at)"
                      " VALUES ('A', 'aa', 'active', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
        migrate(db, backups)
        assert Settings(db).get("experimental.chrome_automation") is True
    finally:
        db.close_all()
    (tmp_path / "bos").mkdir()
    db2, backups2 = _db_until(tmp_path / "bos", 63)
    try:
        migrate(db2, backups2)
        assert Settings(db2).get("experimental.chrome_automation") is False
    finally:
        db2.close_all()


@pytest.mark.parametrize("name", ["example.yaml", "example-umrah-tr.yaml"])
def test_ornek_profiller_gecerli(name: str) -> None:
    """Depodaki örnek profiller (profiles/) her zaman okunabilir kalmalı."""
    path = Path(__file__).resolve().parents[2] / "profiles" / name
    if not path.is_file():
        pytest.skip("depo kökü bu ortamda yok (Linux test imajına yalnız core/ kopyalanır)")
    prof = parse(path.read_text(encoding="utf-8"), "yaml", path)
    assert prof.error is None and prof.settings and prof.radar_presets
