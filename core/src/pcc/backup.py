# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Veritabanı yedekleme ve geri yükleme.

- Yedek: `VACUUM INTO` ile tutarlı tek dosya, bütünlük denetiminden sonra zstd ile sıkıştırılır (`.db.zst`;
  düz yedekler büyük veritabanında diski doldurur); sha256 sıkıştırılmış dosyanındır.
  Eski düz `.db` yedekler aynen geri yüklenebilir.
- Geri yükleme: yazılı onay ("GERİ YÜKLE", İngilizce arayüzde "RESTORE") ister. Çalışan veritabanının üzerine canlı
  yazılmaz; bir işaret dosyası bırakılır ve çekirdek yeniden başladığında, veritabanı açılmadan ÖNCE uygulanır.
  Uygulamadan önce mevcut veritabanının "geri yükleme öncesi" yedeği alınır.
- Saklama: zamanlanmış yedekler ayara göre (disk %15 boşun altına inerse en az 3 kalana dek) temizlenir;
  migration öncesi yedeklerin en yeni 3'ü kalır; elle alınanlar asla otomatik silinmez.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any

import zstandard

from pcc.paths import AppPaths
from pcc.timeutil import now_iso, unique_path

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.backup")

RESTORE_CONFIRMATION = "GERİ YÜKLE"
RESTORE_CONFIRMATIONS = (RESTORE_CONFIRMATION, "RESTORE")  # arayüz dili ne ise onun sözcüğü (i18n: restoreWord)
DISK_MIN_FREE = 0.15
DISK_MIN_KEEP = 3
ZST_SUFFIX = ".zst"
_ZST_LEVEL = 3
# Yarım kalmış zamanlanmış yedek (çekirdek yazarken yeniden başladı): kayıtta yoktur, bu süreden eskiyse silinir.
_PARTIAL_AGE_S = 3600


class BackupError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> str:
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as c:
        return str(c.execute("PRAGMA integrity_check").fetchone()[0])


def _compress(src: Path) -> Path:
    dst = src.with_name(src.name + ZST_SUFFIX)
    tmp = dst.with_name(dst.name + ".pcc-tmp")
    try:
        with src.open("rb") as fi, tmp.open("wb") as fo:
            zstandard.ZstdCompressor(level=_ZST_LEVEL).copy_stream(fi, fo)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    src.unlink()
    return dst


@contextlib.contextmanager
def _plain(path: Path) -> Iterator[Path]:
    """Yedeğin düz SQLite hâli: sıkıştırılmışsa yanına geçici olarak açılır, iş bitince silinir."""
    if path.suffix != ZST_SUFFIX:
        yield path
        return
    tmp = path.with_name(path.name.removesuffix(ZST_SUFFIX) + ".pcc-acik")
    try:
        with path.open("rb") as fi, tmp.open("wb") as fo:
            zstandard.ZstdDecompressor().copy_stream(fi, fo)
        yield tmp
    finally:
        tmp.unlink(missing_ok=True)


class Backups:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def create(self, kind: str = "manual", note: str | None = None) -> dict[str, Any]:
        if kind not in ("manual", "scheduled", "pre_migration", "pre_restore"):
            raise BackupError("Geçersiz yedek türü")
        target = unique_path(self.svc.paths.backups, f"pcc-{kind}-")
        target.parent.mkdir(parents=True, exist_ok=True)
        self.svc.db.conn().execute("VACUUM INTO ?", (str(target),))
        integrity = _integrity(target)
        if integrity != "ok":
            target.unlink(missing_ok=True)
            raise BackupError(f"Yedek bütünlük kontrolünden geçmedi: {integrity}")
        raw_bytes = target.stat().st_size
        target = _compress(target)
        from pcc.db.migrate import current_version

        info = {"ts": now_iso(), "kind": kind, "path": str(target), "bytes": target.stat().st_size,
                "sha256": _sha256(target), "schema_version": current_version(self.svc.db), "note": note}
        with self.svc.db.tx() as c:
            cur = c.execute(
                "INSERT INTO backups(ts, kind, path, bytes, sha256, schema_version, note)"
                " VALUES (:ts, :kind, :path, :bytes, :sha256, :schema_version, :note)", info)
            info["id"] = int(cur.lastrowid)
        removed = self._apply_retention() if kind == "scheduled" else 0
        self.svc.audit.record("backup.create", f"Veritabanı yedeği alındı ({kind})", entity_type="backup",
                              entity_id=info["id"], details={"dosya": target.name, "bayt": info["bytes"],
                                                             "ham_bayt": raw_bytes, "temizlenen": removed})
        self.svc.bus.publish("backup.created", {"id": info["id"], "kind": kind})
        return info

    def list(self) -> list[dict[str, Any]]:
        rows = self.svc.db.query("SELECT * FROM backups WHERE removed_at IS NULL ORDER BY id DESC")
        for r in rows:
            r["exists"] = Path(r["path"]).is_file()
        return rows

    def request_restore(self, backup_id: int, confirmation: str) -> dict[str, Any]:
        if confirmation.strip() not in RESTORE_CONFIRMATIONS:
            raise BackupError(f"Onay için tam olarak '{RESTORE_CONFIRMATION}' yazılmalı")
        row = self.svc.db.one("SELECT * FROM backups WHERE id=? AND removed_at IS NULL", (backup_id,))
        if row is None:
            raise BackupError("Yedek bulunamadı")
        path = Path(row["path"])
        if not path.is_file():
            raise BackupError("Yedek dosyası diskte yok")
        if _sha256(path) != row["sha256"]:
            raise BackupError("Yedek dosyası kayıttan sonra değişmiş (sha256 uyuşmuyor); geri yükleme reddedildi")
        with _plain(path) as plain:
            ok = _integrity(plain) == "ok"
        if not ok:
            raise BackupError("Yedek dosyası bütünlük kontrolünden geçmedi")
        marker = {"backup_id": backup_id, "path": str(path), "sha256": row["sha256"], "requested_at": now_iso()}
        self.svc.paths.restore_marker.write_text(json.dumps(marker, ensure_ascii=False), encoding="utf-8")
        self.svc.audit.record("backup.restore.request", "Geri yükleme istendi; yeniden başlatmada uygulanacak",
                              actor_type="user", actor="kullanici", entity_type="backup", entity_id=backup_id,
                              risk="C", result="pending", details={"dosya": path.name})
        return {"scheduled": True, "backup": path.name}

    def verify(self, backup_id: int | None = None, *, by_user: bool = False) -> dict[str, Any]:
        """Yedeğin geri yüklenebildiğini dener (2026-12-10): dosya var mı, sha256 kayıtla aynı mı, geçici bir dosyaya
        açılıp SQLite bütünlük denetiminden geçiyor mu ve içinde tablo var mı. Çalışan veritabanına dokunulmaz;
        geçici dosya iş bitince silinir. `backup_id` yoksa en yeni kaldırılmamış yedek denenir."""
        if backup_id is None:
            row = self.svc.db.one("SELECT * FROM backups WHERE removed_at IS NULL ORDER BY id DESC LIMIT 1")
            if row is None:
                return {"verified": False, "status": None, "detail_tr": "Doğrulanacak yedek yok"}
        else:
            row = self.svc.db.one("SELECT * FROM backups WHERE id=? AND removed_at IS NULL", (backup_id,))
            if row is None:
                raise BackupError("Yedek bulunamadı")
        path = Path(row["path"])
        status, detail = "ok", ""
        if not path.is_file():
            status, detail = "failed", "Yedek dosyası diskte yok"
        elif _sha256(path) != row["sha256"]:
            status, detail = "failed", "Yedek dosyası kayıttan sonra değişmiş (sha256 uyuşmuyor)"
        else:
            try:
                with _plain(path) as plain:
                    integrity = _integrity(plain)
                    with closing(sqlite3.connect(f"file:{plain.as_posix()}?mode=ro", uri=True)) as c:
                        tables = int(c.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0])
            except (OSError, sqlite3.Error, zstandard.ZstdError) as e:
                status, detail = "failed", f"Yedek açılamadı: {e}"
            else:
                if integrity != "ok":
                    status, detail = "failed", f"Bütünlük denetimi geçmedi: {integrity}"
                elif tables == 0:
                    status, detail = "failed", "Yedekte tablo yok"
                else:
                    detail = f"Açıldı, bütünlük denetimi geçti · {tables} tablo"
        ts = now_iso()
        with self.svc.db.tx() as c:
            c.execute("UPDATE backups SET verified_at=?, verify_status=?, verify_detail_tr=? WHERE id=?",
                      (ts, status, detail, row["id"]))
        self.svc.audit.record("backup.verify", f"Yedek doğrulandı: {'sağlam' if status == 'ok' else 'SORUNLU'}",
                              actor_type="user" if by_user else "system", actor="kullanici" if by_user else "pcc",
                              entity_type="backup", entity_id=row["id"],
                              result="ok" if status == "ok" else "error",
                              details={"dosya": path.name, "sonuc": detail})
        if status != "ok":
            log.warning("Yedek doğrulaması başarısız (%s): %s", path.name, detail)
        self.svc.bus.publish("backup.verified", {"id": row["id"], "status": status})
        return {"verified": True, "backup_id": row["id"], "status": status, "detail_tr": detail, "verified_at": ts}

    def _apply_retention(self) -> int:
        keep = int(self.svc.settings.get("backup.retention"))
        rows = self.svc.db.query(
            "SELECT id, path FROM backups WHERE kind='scheduled' AND removed_at IS NULL ORDER BY id DESC")
        kept, old = rows[:keep], rows[keep:]
        for r in old:
            self._remove(r)
        self._remove_partials()
        # Disk koruması: yedekler diski doldurursa aynı diskteki her şey bozulur. Boş alan DISK_MIN_FREE altındaysa en
        # eski zamanlanmış yedekler, en az DISK_MIN_KEEP kalana dek silinir.
        while len(kept) > DISK_MIN_KEEP and self._disk_low():
            victim = kept.pop()
            self._remove(victim)
            old.append(victim)
        return len(old)

    def _remove(self, row: dict[str, Any]) -> None:
        p = Path(row["path"])
        if p.parent.resolve() == self.svc.paths.backups.resolve():
            p.unlink(missing_ok=True)
        with self.svc.db.tx() as c:
            c.execute("UPDATE backups SET removed_at=? WHERE id=?", (now_iso(), row["id"]))

    def _remove_partials(self) -> None:
        """Kayda girmemiş yarım zamanlanmış yedekleri siler (yazılırken çekirdek yeniden başlarsa yarım dosya ve
        -journal kalır). Yalnız `pcc-scheduled-` dosyaları; elle/migration yedeklerine dokunulmaz."""
        import time

        known = {Path(r["path"]).name for r in self.svc.db.query("SELECT path FROM backups")}
        limit = time.time() - _PARTIAL_AGE_S
        for p in self.svc.paths.backups.glob("pcc-scheduled-*"):
            if p.name in known or not p.is_file():
                continue
            with contextlib.suppress(OSError):
                if p.stat().st_mtime < limit:
                    p.unlink()
                    log.warning("Yarım kalmış yedek dosyası silindi: %s", p.name)

    def _disk_low(self) -> bool:
        try:
            usage = shutil.disk_usage(self.svc.paths.backups)
        except OSError:
            return False
        return usage.free < usage.total * DISK_MIN_FREE


def _revoke_access(db: Path) -> None:
    """Yedekte açık görünen oturumlar/ajan belirteçleri o günden sonra kapatılmış olabilir: geri yüklemede hepsi
    kapanır, herkes yeniden giriş yapar (sunucu kipi; masaüstünde bu tablolar boştur)."""
    now = now_iso()
    with closing(sqlite3.connect(db)) as c:
        for table in ("user_sessions", "agents"):
            # kimlik tablolarından önceki (v0004 öncesi) bir yedekte tablo yoktur
            with contextlib.suppress(sqlite3.OperationalError):
                c.execute(f"UPDATE {table} SET revoked_at=? WHERE revoked_at IS NULL", (now,))  # noqa: S608
        c.commit()


def apply_pending_restore(paths: AppPaths) -> dict[str, Any] | None:
    """Çekirdek açılışında, veritabanı bağlantısı kurulmadan önce çağrılır."""
    marker = paths.restore_marker
    if not marker.is_file():
        return None
    info = json.loads(marker.read_text(encoding="utf-8"))
    src = Path(info["path"])
    result: dict[str, Any] = {"requested": info, "applied_at": now_iso()}
    try:
        if not src.is_file() or _sha256(src) != info["sha256"]:
            raise BackupError("Yedek dosyası doğrulanamadı")
        with _plain(src) as plain:
            if _integrity(plain) != "ok":
                raise BackupError("Yedek dosyası doğrulanamadı")
            pre = None
            if paths.db.is_file():
                pre = unique_path(paths.backups, "pcc-pre_restore-")
                with closing(sqlite3.connect(paths.db)) as c:
                    c.execute("VACUUM INTO ?", (str(pre),))
            for suffix in ("-wal", "-shm"):
                Path(str(paths.db) + suffix).unlink(missing_ok=True)
            shutil.copy2(plain, paths.db)
        _revoke_access(paths.db)
        result.update({"ok": True, "pre_restore_backup": str(pre) if pre else None})
        log.warning("Geri yükleme uygulandı: %s", src.name)
    except Exception as exc:
        result.update({"ok": False, "error": str(exc)})
        log.error("Geri yükleme uygulanamadı: %s", exc)
    finally:
        marker.unlink(missing_ok=True)
        paths.restore_result.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def backup_verify_job(ctx: JobContext) -> dict[str, Any]:
    """Haftalık yedek geri yükleme denemesi (en yeni yedek)."""
    return ctx.svc.backups.verify(ctx.payload.get("backup_id"))


def backup_job(ctx: JobContext) -> dict[str, Any]:
    kind = ctx.payload.get("kind", "scheduled")
    info = ctx.svc.backups.create(kind)
    return {"backup_id": info["id"], "bytes": info["bytes"]}
