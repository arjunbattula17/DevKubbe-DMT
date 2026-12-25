# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Eski GSC verisinin salt-okunur korunması ve yedekleme/geri yükleme."""

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import zstandard

from conftest import make_fake_gsc_db
from pcc.backup import RESTORE_CONFIRMATION, BackupError, apply_pending_restore
from pcc.legacy_gsc import LegacyError, property_domain, snapshot_job
from pcc.services import Services


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _veri_icerigi(src: Path) -> tuple[str, bytes]:
    """Veritabanının VERİ içeriği: ana dosya + WAL. (-shm SQLite'ın okuyucu koordinasyon dosyasıdır.)"""
    wal = Path(str(src) + "-wal")
    return _sha(src), wal.read_bytes() if wal.exists() else b""


def test_kopya_kaynaga_dokunmaz_ve_sayimlar_esit(svc: Services, tmp_path: Path) -> None:
    src = make_fake_gsc_db(tmp_path / "gsc.db", urls=7)
    svc.settings.update({"legacy.gsc_db_path": str(src)})
    before = _veri_icerigi(src)
    r = svc.legacy.snapshot()
    assert _veri_icerigi(src) == before, "kaynak gsc.db ve WAL içeriği değişmemeli"
    assert r["match"] is True and r["integrity"] == "ok" and r["missing_tables"] == []
    assert r["counts"]["urller"] == 7 and r["counts"]["gunluk"] == 40 and r["counts"]["siteler"] == 2
    assert r["history_rows"] == 7  # ilk kopya: temel (baseline) kayıtlar
    assert (svc.paths.legacy / r["snapshot"]).is_file()


def test_ardisik_kopyalar_degisimi_gecmise_yazar(svc: Services, tmp_path: Path) -> None:
    src = make_fake_gsc_db(tmp_path / "gsc.db", urls=3)
    svc.settings.update({"legacy.gsc_db_path": str(src)})
    svc.legacy.snapshot()
    c = sqlite3.connect(src)
    c.execute("UPDATE urller SET karar='NEUTRAL', kapsam='Keşfedildi' WHERE url LIKE '%sayfa-0'")
    c.execute("INSERT INTO urller(site, url, karar) VALUES ('sc-domain:ornek.com', 'https://ornek.com/yeni', 'PASS')")
    c.execute("DELETE FROM urller WHERE url LIKE '%sayfa-2'")
    c.commit()
    c.close()
    r = svc.legacy.snapshot()
    assert r["history_rows"] == 3
    kinds = {row["change_kind"] for row in svc.db.query(
        "SELECT change_kind FROM legacy_url_inspection_history WHERE change_kind <> 'baseline'")}
    assert kinds == {"changed", "new", "removed"}


def test_saklama_yalniz_kendi_kopyalarini_siler(svc: Services, tmp_path: Path) -> None:
    src = make_fake_gsc_db(tmp_path / "gsc.db")
    svc.settings.update({"legacy.gsc_db_path": str(src), "legacy.snapshot_retention": 3})
    for _ in range(5):
        svc.legacy.snapshot()  # aynı milisaniyede bile dosya adları çakışmaz
    assert len(list(svc.paths.legacy.glob("gsc-*.db"))) == 3
    assert src.is_file()


def test_kaynak_yoksa_anlasilir_hata(svc: Services, tmp_path: Path) -> None:
    svc.settings.update({"legacy.gsc_db_path": str(tmp_path / "yok.db")})
    with pytest.raises(LegacyError, match="bulunamadı"):
        svc.legacy.snapshot()


def test_ozet_ve_mulkler(svc: Services, tmp_path: Path) -> None:
    src = make_fake_gsc_db(tmp_path / "gsc.db")
    svc.settings.update({"legacy.gsc_db_path": str(src)})
    svc.legacy.snapshot()
    props = svc.legacy.properties()
    assert {p["domain"] for p in props} == {"ornek.com", "www.deneme.com.tr"}
    s = svc.legacy.site_summary("sc-domain:ornek.com", days=7)
    assert len(s["series"]) == 7 and s["current"]["clicks"] == sum(range(34, 41))
    assert s["previous"]["days"] == 7
    assert s["snapshot_at"] == svc.legacy.latest()["created_at"]  # Faz 55: eski kaydın tarihi
    assert property_domain("https://www.ornekseyahat.com/") == "www.ornekseyahat.com"


def test_yedek_ve_geri_yukleme(svc: Services) -> None:
    svc.projects.create({"name": "Yedekten Önce"})
    info = svc.backups.create("manual", "test")
    assert Path(info["path"]).is_file() and info["schema_version"] >= 1
    svc.projects.create({"name": "Yedekten Sonra"})

    with pytest.raises(BackupError, match="GERİ YÜKLE"):
        svc.backups.request_restore(info["id"], "evet")
    svc.backups.request_restore(info["id"], RESTORE_CONFIRMATION)
    assert svc.paths.restore_marker.is_file()

    svc.db.close_all()
    result = apply_pending_restore(svc.paths)
    assert result["ok"] is True and Path(result["pre_restore_backup"]).is_file()
    assert not svc.paths.restore_marker.is_file()
    names = [r["name"] for r in svc.db.query("SELECT name FROM projects")]
    assert names == ["Yedekten Önce"]
    assert json.loads(svc.paths.restore_result.read_text(encoding="utf-8"))["ok"] is True


@pytest.mark.parametrize("word", ["GERİ YÜKLE", " GERİ YÜKLE ", "RESTORE", " RESTORE\n"])
def test_geri_yukleme_onayi_iki_dilde(svc: Services, word: str) -> None:
    """Arayüz seçili dilin sözcüğünü gönderir (tr: GERİ YÜKLE, en: RESTORE); ikisi de geçerlidir."""
    info = svc.backups.create("manual")
    assert svc.backups.request_restore(info["id"], word)["scheduled"] is True
    assert svc.paths.restore_marker.is_file()


@pytest.mark.parametrize("word", ["", "evet", "restore", "RESTORE!", "geri yükle", "RESTORE GERİ YÜKLE"])
def test_geri_yukleme_onayi_tam_yazilmali(svc: Services, word: str) -> None:
    info = svc.backups.create("manual")
    with pytest.raises(BackupError, match="tam olarak"):
        svc.backups.request_restore(info["id"], word)
    assert not svc.paths.restore_marker.exists()


def test_degismis_yedek_geri_yuklenmez(svc: Services) -> None:
    info = svc.backups.create("manual")
    with Path(info["path"]).open("ab") as f:
        f.write(b"bozulma")
    with pytest.raises(BackupError, match="sha256"):
        svc.backups.request_restore(info["id"], RESTORE_CONFIRMATION)


def test_zamanlanmis_yedek_saklama_elle_alinanlara_dokunmaz(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc.backups, "_disk_low", lambda: False)
    svc.settings.update({"backup.retention": 3})
    manual = svc.backups.create("manual")
    for _ in range(5):
        svc.backups.create("scheduled")
    kinds = [b["kind"] for b in svc.backups.list()]
    assert kinds.count("scheduled") == 3 and kinds.count("manual") == 1
    assert Path(manual["path"]).is_file()


def test_disk_dolarken_eski_zamanlanmis_yedekler_silinir(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """Yedekler sunucu diskini doldurursa aynı diskteki Coolify deploy'ları da derleme ortasında ölür."""
    svc.settings.update({"backup.retention": 14})
    monkeypatch.setattr(svc.backups, "_disk_low", lambda: False)
    manual = svc.backups.create("manual")
    for _ in range(6):
        svc.backups.create("scheduled")
    assert [b["kind"] for b in svc.backups.list()].count("scheduled") == 6
    monkeypatch.setattr(svc.backups, "_disk_low", lambda: True)
    svc.backups.create("scheduled")
    rows = svc.backups.list()
    scheduled = [b for b in rows if b["kind"] == "scheduled"]
    assert len(scheduled) == 3 and all(Path(b["path"]).is_file() for b in scheduled)
    assert scheduled[0]["id"] == max(b["id"] for b in scheduled)
    assert Path(manual["path"]).is_file()


def test_kopya_yaninda_wal_shm_birakmaz(svc: Services, tmp_path: Path) -> None:
    src = make_fake_gsc_db(tmp_path / "gsc.db")
    svc.settings.update({"legacy.gsc_db_path": str(src)})
    r = svc.legacy.snapshot()
    svc.legacy.site_summary("sc-domain:ornek.com")  # salt-okunur açılış
    snap = svc.paths.legacy / r["snapshot"]
    assert not Path(str(snap) + "-wal").exists() and not Path(str(snap) + "-shm").exists()


def test_ozet_bing_satirlarini_karistirmaz(svc: Services, tmp_path: Path) -> None:
    """gsc-panel'in yeni şeması Bing satırlarını aynı tabloda tutar (motor sütunu); özet yalnız Google'ı okur."""
    src = tmp_path / "gsc-motorlu.db"
    c = sqlite3.connect(src)
    c.executescript("""
        CREATE TABLE siteler(site TEXT PRIMARY KEY, yetki TEXT, aktif INTEGER DEFAULT 1);
        CREATE TABLE gunluk(motor TEXT NOT NULL DEFAULT 'google', site TEXT, tarih TEXT, tiklama INTEGER,
            gosterim INTEGER, ctr REAL, pozisyon REAL, PRIMARY KEY(motor, site, tarih));
        CREATE TABLE sitemapler(motor TEXT NOT NULL DEFAULT 'google', site TEXT, yol TEXT, tur TEXT,
            son_gonderim TEXT, son_indirme TEXT, bekliyor INTEGER, hata INTEGER, uyari INTEGER, gonderilen INTEGER,
            PRIMARY KEY(motor, site, yol));
        CREATE TABLE urller(site TEXT, url TEXT, aktif INTEGER DEFAULT 1, karar TEXT, PRIMARY KEY(site, url));
    """)
    c.execute("INSERT INTO siteler(site, yetki) VALUES ('sc-domain:ornek.com', 'siteOwner')")
    for d in range(1, 8):
        day = f"2026-09-0{d}"
        c.execute("INSERT INTO gunluk VALUES ('google', 'sc-domain:ornek.com', ?, 10, 100, 0.1, 5.0)", (day,))
        c.execute("INSERT INTO gunluk VALUES ('bing', 'sc-domain:ornek.com', ?, 0, 7, 0.0, NULL)", (day,))
    for motor in ("google", "bing"):
        c.execute("INSERT INTO sitemapler(motor, site, yol, gonderilen) VALUES (?, 'sc-domain:ornek.com',"
                  " 'https://ornek.com/sitemap.xml', 12)", (motor,))
    c.commit()
    c.close()
    svc.settings.update({"legacy.gsc_db_path": str(src)})
    svc.legacy.snapshot()

    s = svc.legacy.site_summary("sc-domain:ornek.com", days=7)
    assert [p["date"] for p in s["series"]] == [f"2026-09-0{d}" for d in range(1, 8)], "her gün tek satır"
    assert s["current"]["clicks"] == 70 and s["current"]["impressions"] == 700, "Bing gösterimleri eklenmez"
    assert len(s["sitemaps"]) == 1
    assert svc.legacy.known_sitemaps("sc-domain:ornek.com") == ["https://ornek.com/sitemap.xml"]


def test_yedek_sikistirilir_eski_duz_yedek_de_geri_yuklenir(svc: Services) -> None:
    """Düz yedekler sunucu diskini hızla doldurur; yeni yedekler zstd ile sıkıştırılır, eskisi de geri yüklenir."""
    svc.projects.create({"name": "Düz Yedekten Önce"})
    info = svc.backups.create("manual")
    path = Path(info["path"])
    assert path.name.endswith(".db.zst") and info["bytes"] == path.stat().st_size
    assert not path.with_name(path.name.removesuffix(".zst")).exists()
    # Eski sürümlerin bıraktığı düz .db yedeği: kayıt yolu ve sha256 düz dosyayı gösterir.
    plain = path.with_name("pcc-manual-eski.db")
    plain.write_bytes(zstandard.ZstdDecompressor().decompress(path.read_bytes(), max_output_size=1 << 30))
    with svc.db.tx() as c:
        c.execute("UPDATE backups SET path=?, sha256=? WHERE id=?",
                  (str(plain), hashlib.sha256(plain.read_bytes()).hexdigest(), info["id"]))
    svc.projects.create({"name": "Düz Yedekten Sonra"})
    svc.backups.request_restore(info["id"], RESTORE_CONFIRMATION)
    svc.db.close_all()
    assert apply_pending_restore(svc.paths)["ok"] is True
    assert [r["name"] for r in svc.db.query("SELECT name FROM projects")] == ["Düz Yedekten Önce"]
    assert not list(svc.paths.backups.glob("*.pcc-acik"))


def test_bozuk_sikistirilmis_yedek_canli_veritabanina_dokunmaz(svc: Services) -> None:
    info = svc.backups.create("manual")
    svc.backups.request_restore(info["id"], RESTORE_CONFIRMATION)
    path = Path(info["path"])
    data = zstandard.ZstdCompressor().compress(b"bozuk")
    path.write_bytes(data)
    marker = json.loads(svc.paths.restore_marker.read_text(encoding="utf-8"))
    marker["sha256"] = hashlib.sha256(data).hexdigest()
    svc.paths.restore_marker.write_text(json.dumps(marker), encoding="utf-8")
    svc.projects.create({"name": "Kalmalı"})
    svc.db.close_all()
    assert apply_pending_restore(svc.paths)["ok"] is False
    assert "Kalmalı" in [r["name"] for r in svc.db.query("SELECT name FROM projects")]


def test_yarim_kalmis_zamanlanmis_yedek_temizlenir(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc.backups, "_disk_low", lambda: False)
    d = svc.paths.backups
    d.mkdir(parents=True, exist_ok=True)
    old = time.time() - 7200
    stale = [d / "pcc-scheduled-20261206-072110-191.db", d / "pcc-scheduled-20261206-072110-191.db-journal"]
    fresh = d / "pcc-scheduled-20261206-999999-000.db"
    manual = d / "pcc-manual-20261101-000000-000.db"
    for p in [*stale, fresh, manual]:
        p.write_bytes(b"yarim")
    for p in [*stale, manual]:
        os.utime(p, (old, old))
    info = svc.backups.create("scheduled")
    assert not any(p.exists() for p in stale)
    assert fresh.exists() and manual.exists() and Path(info["path"]).exists()


def test_yedek_dogrulama_saglam_yedegi_olcer_ve_saglik_kontrolune_yazar(svc: Services) -> None:
    # Hiç yedek yokken doğrulanacak bir şey yok; "sağlam" denmez.
    assert svc.backups.verify()["status"] is None
    info = svc.backups.create("manual")
    checks = {c["key"]: c for c in svc.health.report()["checks"]}
    assert checks["backup_verify"]["status"] != "ok"  # henüz denenmedi (kural 6)

    result = svc.backups.verify()
    assert result["backup_id"] == info["id"] and result["status"] == "ok"
    assert "tablo" in result["detail_tr"]
    row = svc.db.one("SELECT verified_at, verify_status FROM backups WHERE id=?", (info["id"],))
    assert row is not None and row["verify_status"] == "ok" and row["verified_at"]
    # Geçici açılmış dosya kalmaz.
    assert not list(svc.paths.backups.glob("*.pcc-acik"))
    checks = {c["key"]: c for c in svc.health.report()["checks"]}
    assert checks["backup_verify"]["status"] == "ok"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='backup.verify'") == 1


def test_bozulmus_yedek_dogrulamada_hata_verir_canli_veritabanina_dokunmaz(svc: Services) -> None:
    svc.projects.create({"name": "Canlı"})
    info = svc.backups.create("manual")
    with Path(info["path"]).open("ab") as f:
        f.write(b"bozulma")
    result = svc.backups.verify(info["id"], by_user=True)
    assert result["status"] == "failed" and "sha256" in result["detail_tr"]
    checks = {c["key"]: c for c in svc.health.report()["checks"]}
    assert checks["backup_verify"]["status"] == "error"
    assert [r["name"] for r in svc.db.query("SELECT name FROM projects")] == ["Canlı"]
    with pytest.raises(BackupError, match="bulunamadı"):
        svc.backups.verify(9999)


def test_eski_arac_kullanilmayan_kurulumda_iz_birakmaz(svc: Services, tmp_path: Path) -> None:
    """Yolu, dosyası ve kopyası olmayan kurulumda eski araç görünmez; planlı iş hata bırakmadan atlanır."""
    svc.settings.update({"legacy.gsc_db_path": ""})
    assert svc.legacy.status()["configured"] is False
    assert "legacy_gsc" not in {c["key"] for c in svc.health.report()["checks"]}
    assert "skipped" in snapshot_job(SimpleNamespace(svc=svc, progress=lambda *a, **k: None))  # type: ignore[arg-type]
    # Yolu yazılmış ama dosyası olmayan kurulumda uyarı ve hata eskisi gibi sürer.
    svc.settings.update({"legacy.gsc_db_path": str(tmp_path / "yok.db")})
    assert svc.legacy.status()["configured"] is True
    assert next(c for c in svc.health.report()["checks"] if c["key"] == "legacy_gsc")["status"] == "warning"
    with pytest.raises(LegacyError):
        snapshot_job(SimpleNamespace(svc=svc, progress=lambda *a, **k: None))  # type: ignore[arg-type]
    # Kopyası alınmışsa yol sonradan silinse de eski kayıtlar görünür kalır.
    svc.settings.update({"legacy.gsc_db_path": str(make_fake_gsc_db(tmp_path / "gsc.db", urls=2))})
    svc.legacy.snapshot()
    svc.settings.update({"legacy.gsc_db_path": ""})
    assert svc.legacy.status()["configured"] is True
