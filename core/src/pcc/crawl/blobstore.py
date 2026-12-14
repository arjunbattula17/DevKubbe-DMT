# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İçerik adresli, sıkıştırılmış dosya deposu (ham HTML ve ana metin).

- Ad = içeriğin SHA-256 özeti; aynı içerik bir kez yazılır. Yol: blobs/<tür>/ab/abcdef….zst
- Yazma atomiktir (geçici dosya + yeniden adlandırma); okuma özet doğrulaması yapar.
- Temizlik (gc): veritabanında başvurusu kalmayan dosyalar silinir; yalnızca bu klasörün altındaki dosyalar.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from pathlib import Path

import zstandard

_LEVEL = 10


class BlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, kind: str, key: str) -> Path:
        return self.root / kind / key[:2] / f"{key}.zst"

    def put(self, kind: str, data: bytes) -> str:
        key = hashlib.sha256(data).hexdigest()
        path = self._path(kind, key)
        if path.exists():
            return key
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        tmp.write_bytes(zstandard.ZstdCompressor(level=_LEVEL).compress(data))
        os.replace(tmp, path)
        return key

    def exists(self, kind: str, key: str | None) -> bool:
        return bool(key) and self._path(kind, key).is_file()

    def get(self, kind: str, key: str) -> bytes | None:
        path = self._path(kind, key)
        if not path.is_file():
            return None
        data = zstandard.ZstdDecompressor().decompress(path.read_bytes())
        if hashlib.sha256(data).hexdigest() != key:
            return None
        return data

    def get_text(self, kind: str, key: str | None) -> str | None:
        if not key:
            return None
        data = self.get(kind, key)
        return data.decode("utf-8", errors="replace") if data is not None else None

    def gc(self, kind: str, keep: Iterable[str]) -> int:
        """Başvurusu kalmayan dosyaları siler; silinen dosya sayısını döndürür."""
        keep_set = set(keep)
        base = self.root / kind
        if not base.is_dir():
            return 0
        removed = 0
        for f in base.glob("*/*.zst"):
            if f.stem not in keep_set:
                f.unlink(missing_ok=True)
                removed += 1
        return removed

    def size(self, kind: str) -> int:
        base = self.root / kind
        return sum(f.stat().st_size for f in base.glob("*/*.zst")) if base.is_dir() else 0
