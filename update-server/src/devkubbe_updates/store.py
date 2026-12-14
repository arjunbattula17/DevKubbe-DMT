# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yayınlanmış masaüstü paketleri.

Klasör düzeni (çekirdekteki `PCC_UPDATES_DIR` ile aynı): `latest.json` + paket dosyaları.

    {"version": "0.8.0", "notes": "...", "pub_date": "2026-11-26T10:00:00Z", "file": "DevKubbe-Setup-0.8.0.exe",
     "sha256": "...", "signature": "<base64 minisign>"}

Bu servis kullanıcı verisi tutmaz: kim indirdi, hangi sürümde, hangi adresten geldi kaydedilmez. Paket imzasını
doğrulamaz (özel anahtar yalnız derleyen bilgisayardadır; genel anahtar uygulamaya gömülüdür ve doğrulamayı
uygulama yapar); yalnız imzanın biçimini ve imzadaki sürümün yayınlanan sürümle aynı olmasını denetler.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from devkubbe_updates.versions import older, version_tuple

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,150}")
MAX_META = 64 * 1024
MAX_SIGNATURE = 4096
MAX_PACKAGE = 400 * 1024 * 1024
KEEP_PACKAGES = 3


class UpdateError(ValueError):
    pass


def check_signature(value: object) -> str:
    """Tauri imzası: base64 içinde minisign metni ("untrusted comment: ...")."""
    sig = str(value or "").strip()
    if not sig:
        return ""
    if len(sig) > MAX_SIGNATURE:
        raise UpdateError("İmza çok uzun")
    try:
        text = base64.b64decode(sig, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise UpdateError("İmza biçimi geçersiz") from exc
    if not text.startswith("untrusted comment:"):
        raise UpdateError("İmza biçimi geçersiz")
    return sig


def signed_version(sig: str) -> str | None:
    """İmzanın güvenilir yorumundaki sürüm (`timestamp:..\\tfile:..\\tversion:0.7.0`)."""
    for line in base64.b64decode(sig).decode("utf-8").splitlines():
        if line.startswith("trusted comment:"):
            for field in line.removeprefix("trusted comment:").strip().split("\t"):
                if field.startswith("version:"):
                    return field.removeprefix("version:")
    return None


def rfc3339(value: object) -> str | None:
    try:
        dt = datetime.fromisoformat(str(value or ""))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Upload:
    """Yüklenen paket önce gizli geçici dosyaya yazılır; tamamlanınca atomik olarak yerine konur."""

    def __init__(self, folder: Path, name: str) -> None:
        self.target = folder / name
        self.tmp = folder / f".{name}.upd-tmp"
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
        with contextlib.suppress(OSError):
            self._f.close()
        self.tmp.unlink(missing_ok=True)


class Store:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._sha: dict[tuple[str, int, int], str] = {}

    def latest(self) -> dict[str, Any]:
        if not (self.folder / "latest.json").is_file():
            return {"available": False, "reason_tr": "Henüz yayınlanmış bir DevKubbe sürümü yok"}
        try:
            return self._read()
        except (UpdateError, ValueError, OSError) as exc:
            return {"available": False, "reason_tr": f"Güncelleme bilgisi okunamadı: {exc}"}

    def _read(self) -> dict[str, Any]:
        raw = (self.folder / "latest.json").read_bytes()
        if len(raw) > MAX_META:
            raise UpdateError("latest.json çok büyük")
        meta = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(meta, dict):
            raise UpdateError("latest.json bir nesne değil")
        version = str(meta.get("version") or "")
        if version_tuple(version) == (0,):
            raise UpdateError("latest.json'da sürüm yok")
        path = self.file(str(meta.get("file") or ""))
        stat = path.stat()
        return {"available": True, "version": version, "notes": str(meta.get("notes") or "")[:2000],
                "pub_date": str(meta.get("pub_date") or "")[:40], "file": path.name, "size": stat.st_size,
                "sha256": str(meta.get("sha256") or "").lower() or self._digest(path, stat),
                "signature": check_signature(meta.get("signature"))}

    def file(self, name: str) -> Path:
        if not NAME.fullmatch(name) or name == "latest.json":
            raise UpdateError("Geçersiz dosya adı")
        folder = self.folder.resolve()
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.resolve().parent != folder:
            raise UpdateError("Paket dosyası bulunamadı")
        return path

    def tauri_manifest(self, current: str, base_url: str) -> dict[str, Any] | None:
        """Tauri güncelleyicisinin beklediği yanıt; güncelleme yoksa (ya da imzasızsa) None -> 204."""
        info = self.latest()
        if not info.get("available") or not info.get("signature"):
            return None
        if not older(current, info["version"]):
            return None
        manifest = {"version": info["version"], "notes": info["notes"], "signature": info["signature"],
                    "url": f"{base_url.rstrip('/')}/files/{info['file']}"}
        if pub := rfc3339(info.get("pub_date")):
            manifest["pub_date"] = pub
        return manifest

    def begin_upload(self, name: str) -> Upload:
        if not NAME.fullmatch(name) or name == "latest.json" or not name.lower().endswith(".exe"):
            raise UpdateError("Geçersiz dosya adı")
        self.folder.mkdir(parents=True, exist_ok=True)
        if (self.folder / name).is_symlink():
            raise UpdateError("Geçersiz dosya adı")
        return Upload(self.folder, name)

    def upload(self, name: str, chunks: Iterable[bytes]) -> dict[str, Any]:
        up = self.begin_upload(name)
        try:
            for chunk in chunks:
                up.write(chunk)
            return up.finish()
        finally:
            up.abort()

    def publish(self, *, version: str, file: str, signature: str, sha256: str, notes: str = "") -> dict[str, Any]:
        if version_tuple(version) == (0,):
            raise UpdateError("Sürüm geçersiz")
        if not check_signature(signature):
            raise UpdateError("İmza gerekli: imzasız paket uygulama içinden kurulamaz")
        signed = signed_version(signature)
        if signed is None or version_tuple(signed) != version_tuple(version):
            raise UpdateError(f"İmzadaki sürüm ({signed or 'yok'}) yayınlanan sürümle ({version}) aynı değil")
        path = self.file(file)
        stat = path.stat()
        if self._digest(path, stat) != sha256.strip().lower():
            raise UpdateError("Yüklenen dosyanın SHA-256 özeti tutmuyor; paketi yeniden gönderin")
        current = self.latest()
        if current.get("available") and older(version, current["version"]):
            raise UpdateError(f"Sunucuda daha yeni bir sürüm ({current['version']}) yayında")
        meta = {"version": version, "file": path.name, "notes": notes.strip()[:2000], "signature": signature.strip(),
                "sha256": sha256.strip().lower(), "pub_date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
        tmp = self.folder / ".latest.json.upd-tmp"
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.folder / "latest.json")
        self._prune(keep=path.name)
        return self.latest()

    def _prune(self, keep: str) -> None:
        """Diskte yer açmak için yalnız eski kurulum paketleri (.exe) silinir: yayındaki ve en yeni
        `KEEP_PACKAGES` dosya kalır. Sunucuya başka dosya konmaz."""
        with contextlib.suppress(OSError):
            exes = sorted((p for p in self.folder.glob("*.exe") if p.is_file() and not p.is_symlink()),
                          key=lambda p: p.stat().st_mtime, reverse=True)
            for old in [p for p in exes if p.name != keep][KEEP_PACKAGES - 1:]:
                old.unlink(missing_ok=True)

    def _digest(self, path: Path, stat: os.stat_result) -> str:
        key = (path.name, stat.st_size, int(stat.st_mtime))
        if key not in self._sha:
            h = hashlib.sha256()
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            self._sha[key] = h.hexdigest()
        return self._sha[key]
