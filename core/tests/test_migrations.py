# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Migration sistemi: sıfırdan kurulum, tekrar çalıştırma, değiştirilmiş dosya tespiti, otomatik yedek."""

import re
from pathlib import Path

import pytest

from conftest import legacy_migrations
from pcc.db.database import Database
from pcc.db.migrate import (
    BASELINE_FILE,
    BASELINE_SHA,
    MIGRATIONS_DIR,
    MigrationError,
    baseline_version,
    current_version,
    migrate,
    prune_pre_migration,
)


def test_sifirdan_kurulum_ve_tekrar_calistirma(tmp_path: Path) -> None:
    db = Database(tmp_path / "x.db")
    db.init()
    applied = migrate(db, tmp_path / "yedek")
    assert applied and applied[0] == "baseline.sql"  # Faz 90: boş veritabanı baseline ile kurulur
    assert current_version(db) >= 1
    tables = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    for t in ("projects", "jobs", "audit_logs", "credentials", "legacy_imports", "search_index", "schedules"):
        assert t in tables
    assert migrate(db, tmp_path / "yedek") == []
    assert db.scalar("PRAGMA journal_mode") == "wal"
    assert db.scalar("PRAGMA foreign_keys") == 1


def test_uygulanmis_migration_degisirse_acilmaz(tmp_path: Path) -> None:
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "0001_a.sql").write_text("CREATE TABLE a(x INTEGER) STRICT;", encoding="utf-8")
    db = Database(tmp_path / "x.db")
    db.init()
    migrate(db, tmp_path / "yedek", mdir)
    (mdir / "0001_a.sql").write_text("CREATE TABLE a(x INTEGER, y INTEGER) STRICT;", encoding="utf-8")
    with pytest.raises(MigrationError, match="değiştirilmiş"):
        migrate(db, tmp_path / "yedek", mdir)


def test_veri_varken_yeni_migration_once_yedek_alir(tmp_path: Path) -> None:
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "0001_a.sql").write_text("CREATE TABLE a(x INTEGER) STRICT;", encoding="utf-8")
    db = Database(tmp_path / "x.db")
    db.init()
    migrate(db, tmp_path / "yedek", mdir)
    with db.tx() as c:
        c.execute("INSERT INTO a VALUES (42)")
    (mdir / "0002_b.sql").write_text("CREATE TABLE b(y TEXT) STRICT;", encoding="utf-8")
    assert migrate(db, tmp_path / "yedek", mdir) == ["0002_b.sql"]
    backups = list((tmp_path / "yedek").glob("pcc-migration-oncesi-v0002-*.db"))
    assert len(backups) == 1


def test_migration_oncesi_yedeklerin_en_yeni_ucu_kalir(tmp_path: Path) -> None:
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "0001_a.sql").write_text("CREATE TABLE a(x INTEGER) STRICT;", encoding="utf-8")
    db = Database(tmp_path / "x.db")
    db.init()
    migrate(db, tmp_path / "yedek", mdir)
    with db.tx() as c:
        c.execute("INSERT INTO a VALUES (1)")
    elle = tmp_path / "yedek" / "pcc-manual-elle.db"
    elle.parent.mkdir()
    elle.write_bytes(b"x")
    for v in range(2, 7):
        (mdir / f"{v:04d}_t{v}.sql").write_text(f"CREATE TABLE t{v}(y TEXT) STRICT;", encoding="utf-8")
        migrate(db, tmp_path / "yedek", mdir)
    kalan = sorted(f.name[:26] for f in (tmp_path / "yedek").glob("pcc-migration-oncesi-v*.db"))
    assert kalan == ["pcc-migration-oncesi-v0004", "pcc-migration-oncesi-v0005", "pcc-migration-oncesi-v0006"]
    assert elle.is_file()
    assert prune_pre_migration(tmp_path / "yedek") == []


def test_hatali_migration_geri_alinir(tmp_path: Path) -> None:
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "0001_a.sql").write_text("CREATE TABLE a(x INTEGER) STRICT; CREATE TABLE a(y INTEGER);", encoding="utf-8")
    db = Database(tmp_path / "x.db")
    db.init()
    with pytest.raises(MigrationError):
        migrate(db, tmp_path / "yedek", mdir)
    assert db.scalar("SELECT count(*) FROM sqlite_master WHERE name='a'") == 0
    assert current_version(db) == 0


def test_gecersiz_dosya_adi(tmp_path: Path) -> None:
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "1_kotu-ad.sql").write_text("SELECT 1;", encoding="utf-8")
    db = Database(tmp_path / "x.db")
    db.init()
    with pytest.raises(MigrationError, match="Geçersiz"):
        migrate(db, tmp_path / "yedek", mdir)


@legacy_migrations
def test_gercek_migration_dosyalari_numarali() -> None:
    names = sorted(p.name for p in MIGRATIONS_DIR.glob("*.sql"))
    assert names[0] == "0001_temel.sql"


# --- Faz 90: baseline ---------------------------------------------------------------------------------------------

def _schema(db: Database) -> set[tuple[str, str, str]]:
    return {(r["type"], r["name"], r["sql"]) for r in db.query(
        "SELECT type, name, sql FROM sqlite_master WHERE name <> 'schema_migrations' AND name NOT LIKE 'sqlite_%'")}


def _only_files(tmp_path: Path, last: int) -> Path:
    import shutil

    part = tmp_path / "gecisler"
    part.mkdir()
    for f in MIGRATIONS_DIR.glob("*.sql"):
        if int(f.name[:4]) <= last:
            shutil.copy(f, part / f.name)
    return part


def test_baseline_migrationlarla_ayni_semayi_verir(tmp_path: Path) -> None:
    last = baseline_version()
    assert last >= 64
    if not (MIGRATIONS_DIR / "0001_temel.sql").exists():
        pytest.skip("eski migration dosyaları bu ağaçta yok (açık depo)")
    a = Database(tmp_path / "a.db")
    a.init()
    migrate(a, tmp_path / "ya", _only_files(tmp_path, last))
    b = Database(tmp_path / "b.db")
    b.init()
    migrate(b, tmp_path / "yb", MIGRATIONS_DIR, baseline=BASELINE_FILE)
    try:
        sa, sb = _schema(a), _schema(b)
        assert sa == sb, sorted(sa ^ sb)[:5]
    finally:
        a.close_all()
        b.close_all()


def test_baseline_kisisel_kayit_tasimaz(personal_patterns: list[re.Pattern[str]]) -> None:
    text = BASELINE_FILE.read_text(encoding="utf-8").lower()
    for word in ("backlink botu", "insert into \"seo_works\""):
        assert word not in text
    for pattern in personal_patterns:
        assert not pattern.search(text), pattern.pattern


def test_baseline_sonrasi_yeni_migration_uygulanir_eski_dosyalar_atlanir(tmp_path: Path) -> None:
    db = Database(tmp_path / "x.db")
    db.init()
    try:
        migrate(db, tmp_path / "yedek")
        last = baseline_version()
        rows = db.query("SELECT version, sha256 FROM schema_migrations WHERE version <= ?", (last,))
        assert len(rows) == last and {r["sha256"] for r in rows} == {BASELINE_SHA}
        # Baseline'la kurulmuş veritabanı, eski dosyaları içeren ağaçta da açılır (sha256 'baseline' kabul edilir).
        assert migrate(db, tmp_path / "yedek") == []
        # Baseline'dan sonraki numara normal uygulanır.
        part = tmp_path / "yeni"
        part.mkdir()
        (part / f"{last + 1:04d}_deneme.sql").write_text("CREATE TABLE deneme (x INTEGER) STRICT;", encoding="utf-8")
        assert migrate(db, tmp_path / "yedek", part) == [f"{last + 1:04d}_deneme.sql"]
    finally:
        db.close_all()


def test_dolu_veritabaninda_baseline_calismaz(tmp_path: Path) -> None:
    if not (MIGRATIONS_DIR / "0001_temel.sql").exists():
        pytest.skip("eski migration dosyaları bu ağaçta yok (açık depo)")
    db = Database(tmp_path / "x.db")
    db.init()
    try:
        migrate(db, tmp_path / "yedek", _only_files(tmp_path, 10))
        migrate(db, tmp_path / "yedek")
        assert not db.scalar("SELECT count(*) FROM schema_migrations WHERE sha256=?", (BASELINE_SHA,))
        assert current_version(db) >= baseline_version()
    finally:
        db.close_all()
