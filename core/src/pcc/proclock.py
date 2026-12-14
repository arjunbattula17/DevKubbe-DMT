# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Veri klasörü kilidi: aynı veri klasörünü aynı anda yalnızca tek bir çekirdek kullanır.

İki çekirdek aynı veritabanında çalışırsa biri diğerinin işlerini "yarım kaldı" sayar; taşıma paketi içe alma da
çalışan çekirdeğin veritabanını altından değiştirmemelidir. Kilit işletim sistemi düzeyindedir: süreç kapanınca ya da
çökünce kendiliğinden bırakılır (artık kilit dosyası sorun yaratmaz).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import IO


class DataDirLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._fh: IO[bytes] | None = None

    def acquire(self) -> bool:
        """Kilidi beklemeden almayı dener; başka bir süreç tutuyorsa False döner."""
        if self._fh is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = self.path.open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()).encode("ascii"))
        fh.flush()
        self._fh = fh
        return True

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self._fh.close()
            self._fh = None
