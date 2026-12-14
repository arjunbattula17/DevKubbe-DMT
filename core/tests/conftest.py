# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ortak test düzeneği: her test kendi geçici veri klasörüyle çalışır; gerçek veriye dokunulmaz."""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc import legacy_gsc, timeutil
from pcc.app import create_app
from pcc.paths import AppPaths
from pcc.radar import translate as radar_translate
from pcc.services import RuntimeConfig, Services

TOKEN = "test-token-0123456789"
LEGACY_PINNED = {"indexing.auto_approve": True, "appstore.console_enabled": True, "app.timezone": "Europe/Istanbul",
                 "impact.islamic_calendar": True, "radar.source_pack": "tr-hac-umre",
                 "experimental.chrome_automation": True}


@pytest.fixture(autouse=True)
def _istanbul_time() -> Iterator[None]:
    """Testlerdeki saatler Türkiye saatine göre yazıldı; yerel saat dilimi her testte buna ayarlanır."""
    timeutil.configure_timezone("Europe/Istanbul")
    yield
    timeutil.configure_timezone("Europe/Istanbul")
PORT = 18765
PERSONAL_PATTERNS_FILE = Path(__file__).resolve().parents[2] / "docs" / "internal" / "kisisel-desenler.txt"


@pytest.fixture
def personal_patterns() -> list[re.Pattern[str]]:
    """Kişisel iz desenleri (`scripts/check_personal_traces.py` ile aynı dosya). Dosya açık depoda yoktur; yoksa
    liste boştur ve yalnız testteki genel denetimler çalışır."""
    if not PERSONAL_PATTERNS_FILE.is_file():
        return []
    lines = PERSONAL_PATTERNS_FILE.read_text(encoding="utf-8").splitlines()
    return [re.compile(s, re.I) for s in (x.strip() for x in lines) if s and not s.startswith("#")]


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    p = AppPaths(tmp_path / "pcc-veri")
    p.ensure()
    return p


@pytest.fixture
def svc(paths: AppPaths, monkeypatch: pytest.MonkeyPatch) -> Iterator[Services]:
    s = Services(paths, RuntimeConfig(boot_id="testboot0001", token=TOKEN, dev=False, port=PORT))
    s.init_storage()
    # Gerçek gsc-panel dosyalarına (gsc.db, ayarlar.json, Windows Başlangıç klasöründeki açılış kısayolu) hiç
    # bakılmaz: varsayılan yollar geçici klasöre çevrilir; bu yolları kullanan testler kendi sahte dosyalarını ayarlar.
    s.settings.update({"legacy.gsc_db_path": str(paths.root / "gsc-panel-yok" / "gsc.db"),
                       "indexing.gsc_panel_dir": str(paths.root / "gsc-panel-yok" / "veri"),
                       # Faz 85: genel varsayılanlar değişti; testler kullanımdaki kurulumun (0061 geçişinin eski
                       # değerlerle sabitlediği) davranışıyla çalışır. Genel varsayılanlar test_profile.py'de denenir.
                       **LEGACY_PINNED})
    monkeypatch.setattr(legacy_gsc, "startup_dir", lambda: paths.root / "baslangic")
    # Faz 69d: bu bilgisayardaki gerçek Ollama'ya sorulmaz; yalnız sahte aktarımla (MockTransport) denenir.
    real_ready = radar_translate.ready
    monkeypatch.setattr(radar_translate, "ready",
                        lambda svc, *, transport=None: transport is not None and real_ready(svc, transport=transport))
    yield s
    s.stop_background()
    s.db.close_all()


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    app = create_app(svc, start_background=False)
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}",
                    headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c


@pytest.fixture
def running(svc: Services) -> Iterator[Services]:
    """Arka plan işçisi ve zamanlayıcı çalışan servis (ağ kontrolü testte devre dışı)."""
    import asyncio

    loop = asyncio.new_event_loop()
    svc.bus.bind_loop(loop)
    svc.net.check = lambda: True  # type: ignore[method-assign]
    svc.start_background()
    yield svc
    svc.stop_background()
    loop.close()


def wait_for(predicate: Callable[[], bool], timeout: float = 10.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def make_fake_gsc_db(path: Path, *, urls: int = 5) -> Path:
    """Eski widget'ın gsc.db şemasının küçük bir kopyası (WAL kipinde)."""
    c = sqlite3.connect(path)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
        CREATE TABLE siteler(site TEXT PRIMARY KEY, yetki TEXT, aktif INTEGER DEFAULT 1, son_senk TEXT,
            son_hata TEXT, sayfa_sayisi INTEGER, mevcut INTEGER DEFAULT 1);
        CREATE TABLE gunluk(site TEXT, tarih TEXT, tiklama INTEGER, gosterim INTEGER, ctr REAL, pozisyon REAL,
            PRIMARY KEY(site, tarih));
        CREATE TABLE sitemapler(site TEXT, yol TEXT, tur TEXT, son_gonderim TEXT, son_indirme TEXT, bekliyor INTEGER,
            hata INTEGER, uyari INTEGER, gonderilen INTEGER, PRIMARY KEY(site, yol));
        CREATE TABLE urller(site TEXT, url TEXT, kaynak TEXT, aktif INTEGER DEFAULT 1, eklenme TEXT, son_denetim TEXT,
            karar TEXT, kapsam TEXT, indeksleme TEXT, robots TEXT, getirme TEXT, son_tarama TEXT,
            google_canonical TEXT, kullanici_canonical TEXT, dusus_tarihi TEXT, indeks_tarihi TEXT,
            yeni INTEGER DEFAULT 0, PRIMARY KEY(site, url));
        CREATE TABLE indeks_gecmis(site TEXT, tarih TEXT, indekste INTEGER, denetlenen INTEGER, toplam INTEGER,
            PRIMARY KEY(site, tarih));
        CREATE TABLE onbellek(anahtar TEXT PRIMARY KEY, veri TEXT, zaman TEXT);
        CREATE TABLE gsc_rapor(site TEXT PRIMARY KEY, okuma TEXT, rapor_tarihi TEXT, indekste INTEGER, disinda INTEGER,
            nedenler TEXT, hata TEXT);
        CREATE TABLE gsc_rapor_gecmis(site TEXT, tarih TEXT, indekste INTEGER, disinda INTEGER,
            PRIMARY KEY(site, tarih));
        CREATE TABLE olaylar(id INTEGER PRIMARY KEY AUTOINCREMENT, zaman TEXT, tur TEXT, site TEXT, baslik TEXT,
            detay TEXT, okundu INTEGER DEFAULT 0);
    """)
    c.execute("INSERT INTO siteler(site, yetki) VALUES ('sc-domain:ornek.com', 'siteOwner')")
    c.execute("INSERT INTO siteler(site, yetki) VALUES ('https://www.deneme.com.tr/', 'siteOwner')")
    for d in range(1, 41):
        c.execute("INSERT INTO gunluk VALUES ('sc-domain:ornek.com', ?, ?, ?, 0.05, 8.5)",
                  (f"2026-08-{d:02d}" if d <= 31 else f"2026-09-{d - 31:02d}", d, d * 20))
    for i in range(urls):
        c.execute("INSERT INTO urller(site, url, karar, kapsam, son_denetim) VALUES (?, ?, 'PASS', 'Dizinde', ?)",
                  ("sc-domain:ornek.com", f"https://ornek.com/sayfa-{i}", "2026-09-30T10:00:00Z"))
    c.execute("INSERT INTO olaylar(zaman, tur, site, baslik) VALUES ('2026-09-30', 'veri', 'sc-domain:ornek.com', 'x')")
    c.commit()
    c.close()
    return path


# Faz 90: 0001..baseline arası migration dosyaları açık depoda yoktur (baseline.sql'e katlandı); bu dosyaları
# tek tek uygulayan geçiş testleri orada atlanır.
legacy_migrations = pytest.mark.skipif(
    not (Path(__file__).resolve().parents[1] / "src" / "pcc" / "db" / "migrations" / "0001_temel.sql").exists(),
    reason="eski migration dosyaları bu ağaçta yok (açık depo)")
