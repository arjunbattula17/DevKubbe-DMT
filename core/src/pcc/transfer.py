# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Taşıma: yerel PCC verisini merkezi sunucuya aktarmak için paket (pcc-tasima/v1).

Paket = tutarlı veritabanı kopyası (VACUUM INTO) + en son eski GSC kopyası + manifest (sürüm, şema, sayımlar, özet).
- Gizli değerler AKTARILMAZ: masaüstündeki DPAPI ile şifreli değerler sunucuda çözülemez; sunucuda yeniden girilir.
- Oturumlar, giriş denemeleri ve ajan kayıtları aktarılmaz (her ortamın kendi güvenliği).
- İçe alma yalnızca BOŞ bir PCC'ye yapılır (mevcut veri asla ezilmez); paket özeti, bütünlüğü ve şeması doğrulanır.
- İçe alma iki adımlıdır: paket doğrulanıp veri klasöründe hazırlanır, çekirdek açılırken uygulanır. Böylece çalışan
  bir çekirdeğin veritabanı asla altından değiştirilmez (çekirdek kapalıysa komut satırı hemen uygular).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING, Any

from pcc import __version__
from pcc.db.migrate import BASELINE_SHA, MIGRATIONS_DIR, baseline_version
from pcc.db.migrate import _files as _migration_files
from pcc.timeutil import file_stamp, now_iso, unique_path

if TYPE_CHECKING:
    from pcc.paths import AppPaths
    from pcc.services import Services

log = logging.getLogger("pcc.transfer")

FORMAT = "pcc-tasima/v1"
_DB_MEMBER = "pcc.db"
_LEGACY_PREFIX = "legacy/"
_MAX_MEMBER = 2 * 1024 * 1024 * 1024
_CLEARED_TABLES = ("credentials", "user_sessions", "login_challenges", "auth_failures", "agents", "recovery_codes")
_LEGACY_NAME = re.compile(r"^gsc-[0-9A-Za-z_-]+\.db$")


class TransferError(ValueError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _counts(conn: sqlite3.Connection) -> dict[str, int]:
    out = {}
    for table in ("projects", "project_hosts", "strategies", "strategy_versions", "rule_versions", "page_types",
                  "audit_logs", "legacy_imports", "legacy_url_inspection_history", "users"):
        try:
            out[table] = int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608 — sabit liste
        except sqlite3.OperationalError:
            out[table] = 0
    return out


def export_package(svc: Services) -> dict[str, Any]:
    exports = svc.paths.exports
    exports.mkdir(parents=True, exist_ok=True)
    stamp = file_stamp()
    work = exports / f".tasima-{stamp}"
    work.mkdir()
    try:
        db_copy = work / _DB_MEMBER
        svc.db.conn().execute("VACUUM INTO ?", (str(db_copy),))
        with closing(sqlite3.connect(db_copy)) as c:
            for table in _CLEARED_TABLES:
                c.execute(f"DELETE FROM {table}")  # noqa: S608 — sabit liste
            c.execute("UPDATE jobs SET agent_id=NULL WHERE agent_id IS NOT NULL")
            # Parola özeti ve 2FA anahtarı pakete girmez (çevrimdışı kırılmasın): hedefte yönetici
            # `pcc-core user reset-password <ad>` ile geçici parola verir, kullanıcı 2FA'yı yeniden kurar.
            c.execute("UPDATE users SET password_hash='!', totp_secret_blob=NULL, totp_enabled=0,"
                      " totp_last_step=NULL, must_change_password=1")
            c.commit()
            c.execute("VACUUM")
            schema = [r[0] for r in c.execute("SELECT name FROM schema_migrations ORDER BY version")]
            counts = _counts(c)
        latest = svc.legacy.latest()
        legacy_file = Path(latest["snapshot_path"]) if latest else None
        manifest = {
            "format": FORMAT, "app_version": __version__, "created_at": now_iso(), "source_mode": svc.cfg.mode,
            "schema": schema, "counts": counts, "db_sha256": _sha256(db_copy),
            "legacy_snapshot": legacy_file.name if legacy_file and legacy_file.is_file() else None,
            "excluded": [*_CLEARED_TABLES, "users.password_hash", "users.totp_secret_blob"],
            "note_tr": "Gizli değerler (API anahtarları, OAuth) pakette yok; sunucuda yeniden girilmeli.",
        }
        target = exports / f"pcc-tasima-{stamp}.zip"
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            z.write(db_copy, _DB_MEMBER)
            if manifest["legacy_snapshot"]:
                z.write(legacy_file, _LEGACY_PREFIX + legacy_file.name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    info = {"filename": target.name, "path": str(target), "bytes": target.stat().st_size,
            "sha256": _sha256(target), "counts": counts, "schema": schema}
    svc.audit.record("transfer.export", f"Taşıma paketi oluşturuldu: {target.name}", actor_type="user",
                     actor="kullanici", entity_type="transfer", entity_id=target.name,
                     details={"bytes": info["bytes"], "sha256": info["sha256"], "counts": counts})
    return info


def read_manifest(package: Path) -> dict[str, Any]:
    if not zipfile.is_zipfile(package):
        raise TransferError("Dosya bir DevKubbe taşıma paketi değil")
    with zipfile.ZipFile(package) as z:
        names = set(z.namelist())
        allowed = {"manifest.json", _DB_MEMBER}
        for n in names:
            if n not in allowed and not (n.startswith(_LEGACY_PREFIX) and "/" not in n[len(_LEGACY_PREFIX):]
                                         and n.endswith(".db")):
                raise TransferError(f"Pakette beklenmeyen dosya: {n}")
            if z.getinfo(n).file_size > _MAX_MEMBER:
                raise TransferError(f"Paketteki dosya çok büyük: {n}")
        if not {"manifest.json", _DB_MEMBER} <= names:
            raise TransferError("Paket eksik (manifest.json ve pcc.db gerekli)")
        manifest = json.loads(z.read("manifest.json"))
    if manifest.get("format") != FORMAT:
        raise TransferError(f"Desteklenmeyen paket biçimi: {manifest.get('format')}")
    return manifest


def users_notice(count: int) -> str:
    """Kullanıcı içeren paket alınınca gösterilir: parola özetleri ve 2FA anahtarları pakete hiç girmez
    (`export_package`), hesaplar parola sıfırlanmadan kullanılamaz."""
    return (f"Pakette {count} kullanıcı hesabı var ama parolaları ve 2FA'ları yok: paket uygulandıktan sonra her "
            "kullanıcıya pcc-core user reset-password <ad> ile geçici parola verin. Kullanıcı ilk girişte parolasını "
            "değiştirir ve 2FA'yı yeniden kurar.")


def _basename(path: str) -> str:
    # Paket Windows'ta oluşturulmuş olabilir (C:\...\gsc-....db); Linux sunucuda da doğru ad alınsın.
    return PureWindowsPath(path).name


def _target_state(db_path: Path) -> dict[str, int]:
    """Hedefteki kullanıcı verisi: proje ve hesap sayısı (dosya yoksa sıfır)."""
    out = {"projects": 0, "users": 0}
    if not db_path.exists():
        return out
    try:
        with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as c:
            for table in out:
                try:
                    out[table] = int(c.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608 — sabit
                except sqlite3.OperationalError:
                    out[table] = 0
    except sqlite3.DatabaseError as exc:
        raise TransferError(f"Hedefteki veritabanı okunamadı: {exc}") from exc
    return out


def _ensure_empty(db_path: Path) -> None:
    state = _target_state(db_path)
    if any(state.values()):
        raise TransferError(
            f"Hedefte zaten veri var ({state['projects']} proje, {state['users']} kullanıcı). Taşıma yalnızca boş "
            "bir DevKubbe'ye yapılır; mevcut veri asla ezilmez. Sunucuda önce paketi alın, sonra kullanıcı ekleyin.")


def _prepare_db(db_file: Path, paths: AppPaths) -> dict[str, Any]:
    """Hazırlanan kopyayı doğrular ve bu ortama uyarlar (yol düzeltmeleri, kaynakta kalan işler)."""
    known = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for _, f in _migration_files(MIGRATIONS_DIR)}
    with closing(sqlite3.connect(db_file)) as c:
        c.execute("PRAGMA foreign_keys=ON")
        integrity = str(c.execute("PRAGMA integrity_check").fetchone()[0])
        if integrity != "ok":
            raise TransferError(f"Paketteki veritabanı bütünlük kontrolünden geçmedi: {integrity}")
        if c.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise TransferError("Paketteki veritabanında kopuk ilişki (foreign key) var")
        folded = baseline_version()
        for version, name, sha in c.execute(
                "SELECT version, name, sha256 FROM schema_migrations ORDER BY version").fetchall():
            # Faz 90: baseline'la kurulmuş kayıt ya da baseline'a katlanmış (açık depoda dosyası olmayan) eski sürüm.
            if sha == BASELINE_SHA or (name not in known and int(version) <= folded):
                continue
            if name not in known:
                raise TransferError(f"Paket daha yeni bir DevKubbe sürümüyle oluşturulmuş ({name}); "
                                    "önce bu DevKubbe'yi güncelleyin")
            if known[name] != sha:
                raise TransferError(f"Paketin şeması bu DevKubbe ile uyuşmuyor ({name})")
        now = now_iso()
        legacy_rows = c.execute("SELECT id, snapshot_path FROM legacy_imports").fetchall()
        with c:
            # Yalnızca en son eski GSC kopyası taşınır; öncekiler bu ortamda yok sayılır (geçmiş satırları korunur).
            for row_id, snapshot in legacy_rows:
                c.execute("UPDATE legacy_imports SET snapshot_path=? WHERE id=?",
                          (str(paths.legacy / _basename(snapshot)), row_id))
            c.execute("UPDATE legacy_imports SET removed_at=? WHERE removed_at IS NULL AND id <>"
                      " (SELECT max(id) FROM legacy_imports WHERE removed_at IS NULL)", (now,))
            # Yedek dosyaları kaynak bilgisayarda kaldı: kayıtlar geçmiş olarak durur, listeden düşer.
            c.execute("UPDATE backups SET removed_at=? WHERE removed_at IS NULL", (now,))
            cancelled = c.execute(
                "UPDATE jobs SET status='cancelled', finished_at=?, owner_boot=NULL,"
                " error='Taşıma: bu iş kaynak bilgisayarda kaldı' WHERE status IN ('queued', 'running', 'retrying')",
                (now,)).rowcount
        users = int(c.execute("SELECT count(*) FROM users").fetchone()[0])
    return {"integrity": integrity, "cancelled_jobs": cancelled, "users": users}


def stage_import(paths: AppPaths, package: Path) -> dict[str, Any]:
    """Paketi doğrular ve veri klasöründe hazırlar. Çalışan veritabanına dokunmaz: değişim apply_pending_import ile
    çekirdek açılırken (ya da çekirdek kapalıysa hemen) yapılır. Hedefte veri varsa hiçbir şey yapılmaz."""
    manifest = read_manifest(package)
    _ensure_empty(paths.db)
    staging = paths.import_staging
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    paths.import_marker.unlink(missing_ok=True)
    try:
        db_file = staging / _DB_MEMBER
        legacy_name = manifest.get("legacy_snapshot")
        with zipfile.ZipFile(package) as z:
            with z.open(_DB_MEMBER) as src, db_file.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            if _sha256(db_file) != manifest.get("db_sha256"):
                raise TransferError("Paketteki veritabanının özeti uyuşmuyor (dosya bozulmuş olabilir)")
            if legacy_name:
                if not _LEGACY_NAME.match(str(legacy_name)) or _LEGACY_PREFIX + legacy_name not in z.namelist():
                    raise TransferError("Paketteki eski GSC kopyası eksik ya da adı geçersiz")
                with z.open(_LEGACY_PREFIX + legacy_name) as src, (staging / legacy_name).open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        checks = _prepare_db(db_file, paths)
        marker = {"package": package.name, "package_sha256": _sha256(package), "staged_sha256": _sha256(db_file),
                  "legacy_snapshot": legacy_name, "staged_at": now_iso(), "app_version": manifest.get("app_version"),
                  "source_mode": manifest.get("source_mode"), "created_at": manifest.get("created_at"),
                  "counts": manifest.get("counts"), **checks}
        paths.import_marker.write_text(json.dumps(marker, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return marker


def apply_pending_import(paths: AppPaths) -> dict[str, Any] | None:
    """Hazırlanmış paketi uygular. Veritabanı bağlantısı kurulmadan önce çağrılır (çekirdek açılışı ya da çekirdek
    kapalıyken komut satırı). Hedef bu arada dolduysa hiçbir şey değişmez; mevcut (boş) veritabanı önce yedeklenir."""
    marker = paths.import_marker
    if not marker.is_file():
        return None
    staging = paths.import_staging
    result: dict[str, Any] = {"applied_at": now_iso()}
    try:
        info = json.loads(marker.read_text(encoding="utf-8"))
        result["requested"] = info
        db_file = staging / _DB_MEMBER
        if not db_file.is_file() or _sha256(db_file) != info.get("staged_sha256"):
            raise TransferError("Hazırlanan paket bulunamadı ya da değişmiş; içe almayı yeniden başlatın")
        _ensure_empty(paths.db)
        pre = None
        if paths.db.is_file():
            paths.backups.mkdir(parents=True, exist_ok=True)
            pre = unique_path(paths.backups, "pcc-pre_import-")
            with closing(sqlite3.connect(paths.db)) as c:
                c.execute("VACUUM INTO ?", (str(pre),))
        for suffix in ("-wal", "-shm"):
            Path(str(paths.db) + suffix).unlink(missing_ok=True)
        paths.data.mkdir(parents=True, exist_ok=True)
        os.replace(db_file, paths.db)
        legacy_name = info.get("legacy_snapshot")
        if legacy_name:
            paths.legacy.mkdir(parents=True, exist_ok=True)
            os.replace(staging / legacy_name, paths.legacy / legacy_name)
        result.update({"ok": True, "pre_import_backup": str(pre) if pre else None})
        log.warning("Taşıma paketi uygulandı: %s", info.get("package"))
    except Exception as exc:
        result.update({"ok": False, "error": str(exc)})
        log.error("Taşıma paketi uygulanamadı: %s", exc)
    finally:
        marker.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
    return result


def record_import(svc: Services, result: dict[str, Any]) -> None:
    """Uygulama sonucunu (veritabanı açıldıktan sonra) denetim kaydına ve bildirimlere yazar."""
    ok = bool(result.get("ok"))
    info = result.get("requested") or {}
    svc.audit.record("transfer.import", f"Taşıma paketi içe alındı: {info.get('package')}" if ok else
                     "Taşıma paketi içe alınamadı", actor_type="system", risk="C", result="ok" if ok else "error",
                     entity_type="transfer", entity_id=info.get("package"), details=result)
    body = users_notice(info["users"]) if ok and info.get("users") else result.get("error")
    svc.notifications.create("transfer.import", "Taşıma paketi içe alındı" if ok else "Taşıma paketi içe alınamadı",
                             severity="success" if ok else "error", body_tr=body)
