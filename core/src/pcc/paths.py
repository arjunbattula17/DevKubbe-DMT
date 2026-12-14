# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulama veri dizinleri.

Program dosyaları ile kullanıcı verisi ayrıdır. Veri kökü varsayılan olarak
%LOCALAPPDATA%\\ProjectControlCenter (büyük, makineye özel veri için Windows standardı);
PCC_DATA_DIR ile değiştirilebilir (testler ve geliştirme bunu kullanır).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def default_root() -> Path:
    env = os.environ.get("PCC_DATA_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    # Program adı DevKubbe oldu (0.7.2); veri klasörü bilerek eski adla kalır (mevcut veri yerinde bulunur).
    return Path(base) / "ProjectControlCenter"


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def db(self) -> Path:
        return self.data / "pcc.db"

    @property
    def blobs(self) -> Path:
        return self.data / "blobs"

    @property
    def screenshots(self) -> Path:
        return self.data / "screenshots"

    @property
    def thumbs(self) -> Path:
        return self.data / "thumbs"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def legacy(self) -> Path:
        return self.root / "legacy"

    @property
    def exports(self) -> Path:
        return self.root / "exports"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    @property
    def restore_marker(self) -> Path:
        return self.data / "restore-pending.json"

    @property
    def restore_result(self) -> Path:
        return self.data / "restore-result.json"

    @property
    def core_lock(self) -> Path:
        return self.data / "cekirdek.lock"

    @property
    def import_marker(self) -> Path:
        return self.data / "import-pending.json"

    @property
    def import_staging(self) -> Path:
        return self.data / "import-staging"

    def all_dirs(self) -> list[Path]:
        return [
            self.data, self.blobs, self.screenshots, self.thumbs, self.logs,
            self.backups, self.legacy, self.exports, self.cache,
        ]

    def ensure(self) -> None:
        for d in self.all_dirs():
            d.mkdir(parents=True, exist_ok=True)
