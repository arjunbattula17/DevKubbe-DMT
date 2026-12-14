# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Masaüstü güncellemesi sunucudan (Faz 46).

Yönetici yeni kurulum paketini sunucunun güncelleme klasörüne (`PCC_UPDATES_DIR`, yoksa `<veri>/updates`) koyar ve
yanına `latest.json` yazar:

    {"version": "0.6.0", "notes": "Kısa Türkçe açıklama", "pub_date": "2026-10-25",
     "file": "PCC_0.6.0_x64-setup.exe", "sha256": "<isteğe bağlı; yoksa hesaplanır>"}

Oturum açmış herkes durumu görür ve dosyayı indirir (kurulum paketi gizli değer içermez ama PCC'nin kodudur; giriş
gerektirir). Dosya adı yalnız klasörün kendi düz dosyalarından biri olabilir (`..`, alt klasör, sembolik bağlantı
reddedilir). Klasör yoksa ya da `latest.json` bozuksa "güncelleme yok" değil, nedeni döner (kural 6).

Faz 52 — uygulama içi güncelleme:
- Paketi derleyen bilgisayarda `scripts/build-app.ps1` imzalı paketi yerel veri klasörünün `guncelleme-giden/`
  klasörüne koyar (`outbox`). Yönetici Ayarlar'dan "Sunucuya gönder" der: arayüz dosyayı yerel çekirdekten okuyup
  sunucuya yükler (`upload`) ve yayınlar (`publish`; `latest.json` atomik yazılır, eski paketler silinmez).
- Masaüstü kabuğu (Tauri güncelleyicisi) `tauri_manifest`'i sorar; yeni sürüm varsa paketi oturum belirteciyle
  indirir, imzayı uygulamaya gömülü genel anahtarla doğrular ve kurar. İmzası olmayan yayın güncelleyiciye sunulmaz.

Faz 62 (kullanıcı kararı 2026-11-06): yöneticinin bilgisayarı giden kutusundaki sürümle (yani o paketi kurmuş olarak)
açılınca arayüz paketi kendiliğinden gönderir; "Sunucuya gönder" yedek olarak kalır. Yayın herkese `updates.published`
bildirimi açar; kurulumdan sonraki ilk açılışta "güncellendi" bildirimini arayüz gösterir.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc import __version__, compat

if TYPE_CHECKING:
    from pcc.services import Services

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,150}")
_MAX_META = 64 * 1024
_MAX_SIGNATURE = 4096
MAX_PACKAGE = 400 * 1024 * 1024
OUTBOX = "guncelleme-giden"


def _signature(value: object) -> str:
    """Tauri imzası: base64 içinde minisign metni ("untrusted comment: ..."). Doğrulamayı istemci yapar."""
    sig = str(value or "").strip()
    if not sig:
        return ""
    if len(sig) > _MAX_SIGNATURE:
        raise UpdateError("İmza çok uzun")
    try:
        text = base64.b64decode(sig, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise UpdateError("İmza biçimi geçersiz") from exc
    if not text.startswith("untrusted comment:"):
        raise UpdateError("İmza biçimi geçersiz")
    return sig


def _signed_version(sig: str) -> str | None:
    """İmzanın güvenilir yorumundaki sürüm (`timestamp:..\\tfile:..\\tversion:0.7.0`). Kabuk bunu yayınlanan sürümle
    karşılaştırır (`requireSignedVersion`); sunucu yayın sırasında aynı denetimi yapıp hatayı baştan gösterir."""
    for line in base64.b64decode(sig).decode("utf-8").splitlines():
        if line.startswith("trusted comment:"):
            for field in line.removeprefix("trusted comment:").strip().split("\t"):
                if field.startswith("version:"):
                    return field.removeprefix("version:")
    return None


def _rfc3339(value: object) -> str | None:
    try:
        dt = datetime.fromisoformat(str(value or ""))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class UpdateError(ValueError):
    pass


class Upload:
    """Yüklenen paket önce gizli geçici dosyaya yazılır; tamamlanınca atomik olarak yerine konur."""

    def __init__(self, folder: Path, name: str) -> None:
        self.target = folder / name
        self.tmp = folder / f".{name}.pcc-tmp"
        self._f = self.tmp.open("wb")
        self._h = hashlib.sha256()
        self.size = 0

    def write(self, chunk: bytes) -> None:
        self.size += len(chunk)
        if self.size > MAX_PACKAGE:
            raise UpdateError("Paket çok büyük")
        self._h.update(chunk)
        self._f.write(chunk)

    def finish(self) -> dict[str, Any]:
        self._f.close()
        if self.size == 0:
            raise UpdateError("Paket boş")
        os.replace(self.tmp, self.target)
        return {"file": self.target.name, "size": self.size, "sha256": self._h.hexdigest()}

    def abort(self) -> None:
        self._f.close()
        self.tmp.unlink(missing_ok=True)


class Updates:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._sha: dict[tuple[str, int, int], str] = {}

    def folder(self) -> Path:
        env = os.environ.get("PCC_UPDATES_DIR", "").strip()
        return Path(env) if env else self.svc.paths.root / "updates"

    def latest(self) -> dict[str, Any]:
        base = {"current": __version__, "min_client_version": compat.MIN_CLIENT_VERSION}
        if not self.svc.cfg.server:
            return {**base, "available": False, "reason_tr": "Güncellemeler sunucudan dağıtılır"}
        meta_path = self.folder() / "latest.json"
        if not meta_path.is_file():
            return {**base, "available": False, "reason_tr": "Sunucuda yayınlanmış masaüstü paketi yok"}
        try:
            return {**base, **self._read(self.folder())}
        except (UpdateError, ValueError, OSError) as exc:
            return {**base, "available": False, "reason_tr": f"Güncelleme bilgisi okunamadı: {exc}"}

    def _read(self, folder: Path) -> dict[str, Any]:
        raw = (folder / "latest.json").read_bytes()
        if len(raw) > _MAX_META:
            raise UpdateError("latest.json çok büyük")
        meta = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(meta, dict):
            raise UpdateError("latest.json bir nesne değil")
        version = str(meta.get("version") or "")
        if compat.version_tuple(version) == (0,):
            raise UpdateError("latest.json'da sürüm yok")
        path = self._file(str(meta.get("file") or ""), folder)
        stat = path.stat()
        return {"available": True, "version": version, "notes": str(meta.get("notes") or "")[:2000],
                "pub_date": str(meta.get("pub_date") or "")[:40], "file": path.name, "size": stat.st_size,
                "sha256": str(meta.get("sha256") or "").lower() or self._digest(path, stat),
                "signature": _signature(meta.get("signature"))}

    def _file(self, name: str, folder: Path | None = None) -> Path:
        if not _NAME.fullmatch(name) or name == "latest.json":
            raise UpdateError("Geçersiz dosya adı")
        folder = (folder or self.folder()).resolve()
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.resolve().parent != folder:
            raise UpdateError("Paket dosyası bulunamadı")
        return path

    def tauri_manifest(self, current: str, base_url: str) -> dict[str, Any] | None:
        """Tauri güncelleyicisinin beklediği yanıt; güncelleme yoksa (ya da imzasızsa) None → 204."""
        info = self.latest()
        if not info.get("available") or not info.get("signature"):
            return None
        if not compat.older(current, info["version"]):
            return None
        manifest = {"version": info["version"], "notes": info["notes"], "signature": info["signature"],
                    "url": f"{base_url.rstrip('/')}/api/updates/files/{info['file']}"}
        if pub := _rfc3339(info.get("pub_date")):
            manifest["pub_date"] = pub
        return manifest

    def begin_upload(self, name: str) -> Upload:
        """Yönetici paketi yükler. Dosya yayınlanana dek kimseye sunulmaz; aynı ad yeniden yüklenebilir."""
        if not self.svc.cfg.server:
            raise UpdateError("Güncellemeler sunucudan dağıtılır")
        if not _NAME.fullmatch(name) or name == "latest.json" or not name.lower().endswith(".exe"):
            raise UpdateError("Geçersiz dosya adı")
        folder = self.folder()
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / name).is_symlink():
            raise UpdateError("Geçersiz dosya adı")
        return Upload(folder, name)

    def upload(self, name: str, chunks: Iterable[bytes]) -> dict[str, Any]:
        up = self.begin_upload(name)
        try:
            for chunk in chunks:
                up.write(chunk)
            return up.finish()
        finally:
            up.abort()

    def publish(self, *, version: str, file: str, signature: str, sha256: str, notes: str = "") -> dict[str, Any]:
        if not self.svc.cfg.server:
            raise UpdateError("Güncellemeler sunucudan dağıtılır")
        if compat.version_tuple(version) == (0,):
            raise UpdateError("Sürüm geçersiz")
        if not _signature(signature):
            raise UpdateError("İmza gerekli: imzasız paket uygulama içinden kurulamaz")
        signed = _signed_version(signature)
        if signed is None or compat.version_tuple(signed) != compat.version_tuple(version):
            raise UpdateError(f"İmzadaki sürüm ({signed or 'yok'}) yayınlanan sürümle ({version}) aynı değil")
        path = self._file(file)
        stat = path.stat()
        if self._digest(path, stat) != sha256.strip().lower():
            raise UpdateError("Yüklenen dosyanın SHA-256 özeti tutmuyor; paketi yeniden gönderin")
        current = self.latest()
        if current.get("available") and compat.older(version, current["version"]):
            raise UpdateError(f"Sunucuda daha yeni bir sürüm ({current['version']}) yayında")
        meta = {"version": version, "file": path.name, "notes": notes.strip()[:2000], "signature": signature.strip(),
                "sha256": sha256.strip().lower(), "pub_date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
        tmp = self.folder() / ".latest.json.pcc-tmp"
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.folder() / "latest.json")
        self.svc.audit.record("updates.publish", f"Masaüstü güncellemesi yayınlandı: {version} ({path.name})",
                              actor_type="user", actor="kullanici", entity_type="update", entity_id=version, risk="B")
        # Faz 62: herkese duyuru (aynı sürüm yeniden yayınlanırsa tekrar gitmez).
        body = f"{meta['notes']}\n" if meta["notes"] else ""
        self.svc.notifications.create(
            "updates.published", f"Yeni DevKubbe sürümü yayınlandı: {version}", severity="success",
            body_tr=body + "Üstteki şeritten \"Güncelle\" ile kurulur.", entity_type="update", entity_id=version,
            dedupe_key=f"updates.published:{version}", dedupe_hours=24 * 365)
        return self.latest()

    def outbox_folder(self) -> Path:
        return self.svc.paths.root / OUTBOX

    def outbox(self) -> dict[str, Any]:
        """Bu bilgisayarda derlenip gönderilmeyi bekleyen paket (yalnız masaüstü çekirdeği)."""
        if self.svc.cfg.server:
            return {"available": False, "reason_tr": "Yalnız masaüstü uygulamasında"}
        if not (self.outbox_folder() / "latest.json").is_file():
            return {"available": False, "reason_tr": "Bu bilgisayarda gönderilecek paket yok"}
        try:
            info = self._read(self.outbox_folder())
        except (UpdateError, ValueError, OSError) as exc:
            return {"available": False, "reason_tr": f"Paket bilgisi okunamadı: {exc}"}
        if not info["signature"]:
            return {"available": False, "reason_tr": "Paket imzasız; scripts\\build-app.ps1 ile yeniden derleyin"}
        return info

    def outbox_file(self, name: str) -> Path:
        if self.svc.cfg.server:
            raise UpdateError("Yalnız masaüstü uygulamasında")
        return self._file(name, self.outbox_folder())

    def file_for_download(self, name: str) -> Path:
        if not self.svc.cfg.server:
            raise UpdateError("Güncellemeler sunucudan dağıtılır")
        path = self._file(name)
        self.svc.audit.record("updates.download", f"Masaüstü paketi indirildi: {name}", actor_type="user",
                              actor="kullanici", entity_type="update", entity_id=name, risk="A")
        return path

    def _digest(self, path: Path, stat: os.stat_result) -> str:
        key = (path.name, stat.st_size, int(stat.st_mtime))
        if key not in self._sha:
            h = hashlib.sha256()
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            self._sha[key] = h.hexdigest()
        return self._sha[key]
