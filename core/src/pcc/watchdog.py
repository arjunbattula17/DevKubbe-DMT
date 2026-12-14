# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Süreç güvenliği: ebeveyn (Tauri kabuğu) ölürse çekirdek de kapanır; kapatma komutu stdin'den de gelebilir.

signals/server/watchdog.py'den uyarlanmıştır. Yalnızca kabuk tarafından başlatıldığında etkinleşir
(PCC_WATCHDOG=1); elle başlatılan geliştirme çekirdeği etkilenmez.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Callable

log = logging.getLogger("pcc.watchdog")


def _graceful_then_hard(request_exit: Callable[[int], None], reason: str) -> None:
    log.warning("Çekirdek kapanıyor: %s", reason)
    request_exit(0)
    time.sleep(8)
    os._exit(0)


def start_parent_watch(request_exit: Callable[[int], None]) -> None:
    if os.environ.get("PCC_WATCHDOG") != "1":
        return
    parent = int(os.environ.get("PCC_PARENT_PID") or os.getppid())

    def watch() -> None:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k32.WaitForSingleObject.restype = wintypes.DWORD
            synchronize, infinite = 0x00100000, 0xFFFFFFFF
            handle = k32.OpenProcess(synchronize, False, parent)
            if not handle:
                _graceful_then_hard(request_exit, "ebeveyn süreç bulunamadı")
                return
            k32.WaitForSingleObject(handle, infinite)
        else:
            while os.getppid() == parent:
                time.sleep(2)
        _graceful_then_hard(request_exit, "ebeveyn süreç sonlandı")

    threading.Thread(target=watch, name="pcc-ebeveyn-izleyici", daemon=True).start()


def start_stdin_control(request_exit: Callable[[int], None]) -> None:
    """Kabuk 'shutdown' yazar ya da stdin'i kapatırsa düzgün kapanış başlar."""
    if os.environ.get("PCC_STDIN_CONTROL") != "1" or sys.stdin is None:
        return

    def read() -> None:
        for line in sys.stdin:
            if line.strip().lower() == "shutdown":
                break
        _graceful_then_hard(request_exit, "kabuktan kapatma komutu")

    threading.Thread(target=read, name="pcc-stdin", daemon=True).start()
