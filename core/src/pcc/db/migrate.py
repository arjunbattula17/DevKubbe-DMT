# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Numaralı SQL migration çalıştırıcısı.

- migrations/NNNN_ad.sql dosyaları sırayla, her biri tek bir işlem (transaction) içinde uygulanır.
- Uygulanan her dosyanın sha256'sı schema_migrations'ta tutulur; uygulandıktan sonra
  değiştirilmiş bir migration tespit edilirse çekirdek açılmaz (sessiz şema kayması olmaz).
- Bekleyen migration varsa ve veritabanında veri varsa, önce otomatik yedek alınır.
- Baseline (Faz 90): `baseline.sql` 0001..N'nin birleşik şemasıdır. Boş veritabanında önce o çalışır ve 1..N
  "uygulanmış" yazılır (sha256 = `baseline`); sonra N'den büyük dosyalar uygulanır. Dolu veritabanında baseline hiç
  çalışmaz. Dosyası olmayan uygulanmış sürüm yok sayılır: açık depoda 0001..N dosyaları bulunmaz, kullanımdaki
  veritabanı yine açılır.
"""

from __future__ import annotations

import hashlib
import logging
import re
from contextlib import suppress
from pathlib import Path

from pcc.db.database import Database
from pcc.timeutil import now_iso, unique_path

log = logging.getLogger("pcc.db.migrate")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
BASELINE_FILE = Path(__file__).parent / "baseline.sql"
BASELINE_SHA = "baseline"
_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
_BASELINE_HEAD = re.compile(r"^-- baseline-version: (\d+)\s*$", re.M)


class MigrationError(RuntimeError):
    pass


# Migration öncesi yedekler otomatiktir ve her biri tam veritabanı boyundadır (sunucuda ~2,7 GB). Hiç
# silinmeyince 3 haftada 40 GB'a ulaşıp sunucu diskini doldurdu; aynı sunucudaki deploy'lar build ortasında
# öldü (2026-11-23). En yeni birkaçı kalır; elle alınan yedeklere dokunulmaz.
PRE_MIGRATION_KEEP = 3
PRE_MIGRATION_PREFIX = "pcc-migration-oncesi-v"


def prune_pre_migration(backup_dir: Path, keep: int = PRE_MIGRATION_KEEP) -> list[str]:
    files = sorted(backup_dir.glob(f"{PRE_MIGRATION_PREFIX}*.db"), key=lambda p: (p.stat().st_mtime, p.name))
    removed = []
    for f in files[:-keep] if keep > 0 else files:
        with suppress(OSError):
            f.unlink()
            Path(f"{f}-journal").unlink(missing_ok=True)
            removed.append(f.name)
    if removed:
        log.info("Eski migration öncesi yedekler silindi: %s", ", ".join(removed))
    return removed


def _files(directory: Path) -> list[tuple[int, Path]]:
    found = []
    for f in directory.glob("*.sql"):
        m = _NAME.match(f.name)
        if not m:
            raise MigrationError(f"Geçersiz migration dosya adı: {f.name}")
        found.append((int(m.group(1)), f))
    found.sort()
    versions = [v for v, _ in found]
    if len(versions) != len(set(versions)):
        raise MigrationError("Aynı numaraya sahip birden fazla migration dosyası var")
    return found


def baseline_version(path: Path = BASELINE_FILE) -> int:
    """baseline.sql'in kapsadığı son migration numarası (dosya yoksa 0)."""
    if not path.is_file():
        return 0
    m = _BASELINE_HEAD.search(path.read_text(encoding="utf-8")[:500])
    if not m:
        raise MigrationError(f"{path.name} başlığında baseline-version satırı yok")
    return int(m.group(1))


def _apply_baseline(db: Database, path: Path) -> int:
    last = baseline_version(path)
    now = now_iso()
    # Değerler sayı ve sabittir (dış girdi değil); executescript parametre almaz.
    marks = "\n".join(f"INSERT INTO schema_migrations(version, name, sha256, applied_at) VALUES ({v}, 'baseline.sql',"  # noqa: S608
                      f" '{BASELINE_SHA}', '{now}');" for v in range(1, last + 1))
    conn = db.conn()
    try:
        conn.executescript(f"BEGIN IMMEDIATE;\n{path.read_text(encoding='utf-8')}\n{marks}\nCOMMIT;")
    except Exception as exc:
        with suppress(Exception):
            conn.execute("ROLLBACK")
        raise MigrationError(f"baseline.sql uygulanamadı: {exc}") from exc
    log.info("Baseline uygulandı (0001..%04d)", last)
    return last


def current_version(db: Database) -> int:
    _ensure_table(db)
    return int(db.scalar("SELECT coalesce(max(version), 0) FROM schema_migrations") or 0)


def _ensure_table(db: Database) -> None:
    db.conn().execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY, name TEXT NOT NULL, sha256 TEXT NOT NULL, applied_at TEXT NOT NULL"
        ") STRICT"
    )


def migrate(db: Database, backup_dir: Path, directory: Path = MIGRATIONS_DIR,
            baseline: Path | None = None) -> list[str]:
    """`baseline` verilmezse yalnız varsayılan klasörde `BASELINE_FILE` kullanılır (testlerin klasörü baseline'sız)."""
    _ensure_table(db)
    if baseline is None and directory == MIGRATIONS_DIR:
        baseline = BASELINE_FILE
    done: list[str] = []
    if (baseline is not None and baseline.is_file() and db.user_table_count() == 0
            and not db.scalar("SELECT count(*) FROM schema_migrations")):
        _apply_baseline(db, baseline)
        done.append(baseline.name)
    applied = {r["version"]: r for r in db.query("SELECT version, name, sha256 FROM schema_migrations")}
    pending: list[tuple[int, Path, str]] = []
    for version, f in _files(directory):
        sha = hashlib.sha256(f.read_bytes()).hexdigest()
        if version in applied:
            if applied[version]["sha256"] not in (sha, BASELINE_SHA):
                raise MigrationError(
                    f"{f.name} uygulandıktan sonra değiştirilmiş (sha256 uyuşmuyor). "
                    "Uygulanmış migration'lar asla düzenlenmez; yeni bir migration ekleyin."
                )
            continue
        pending.append((version, f, sha))

    if not pending:
        return done

    if db.user_table_count() > 0:
        backup_dir.mkdir(parents=True, exist_ok=True)
        target = unique_path(backup_dir, f"pcc-migration-oncesi-v{pending[0][0]:04d}-")
        db.conn().execute("VACUUM INTO ?", (str(target),))
        log.info("Migration öncesi yedek alındı: %s", target.name)
        prune_pre_migration(backup_dir)

    conn = db.conn()
    for version, f, sha in pending:
        sql = f.read_text(encoding="utf-8")
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{sql}\n"
            f"INSERT INTO schema_migrations(version, name, sha256, applied_at) "
            f"VALUES ({version}, '{f.name}', '{sha}', '{now_iso()}');\n"
            "COMMIT;"
        )
        try:
            conn.executescript(script)
        except Exception as exc:
            with suppress(Exception):  # işlem zaten kapanmış olabilir
                conn.execute("ROLLBACK")
            raise MigrationError(f"{f.name} uygulanamadı: {exc}") from exc
        log.info("Migration uygulandı: %s", f.name)
        done.append(f.name)
    return done
