# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ağ durumu izleyici. Çevrimdışıyken ağ gerektiren işler kuyrukta bekler (hata sayılmaz)."""

from __future__ import annotations

import logging
import socket
import threading
from collections.abc import Callable

log = logging.getLogger("pcc.net")


class NetworkMonitor:
    def __init__(self, hosts: Callable[[], list[str]], on_change: Callable[[bool], None] | None = None,
                 interval: float = 30.0) -> None:
        self._hosts = hosts
        self._on_change = on_change
        self.interval = interval
        self.online = True
        self.last_check: str | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def _probe(self) -> bool:
        for entry in self._hosts():
            host, _, port = entry.partition(":")
            try:
                with socket.create_connection((host, int(port or 443)), timeout=3):
                    return True
            except OSError:
                continue
        return False

    def check(self) -> bool:
        from pcc.timeutil import now_iso

        state = self._probe()
        self.last_check = now_iso()
        if state != self.online:
            self.online = state
            log.info("Ağ durumu değişti: %s", "çevrimiçi" if state else "çevrimdışı")
            if self._on_change:
                self._on_change(state)
        return state

    def probe_now(self) -> None:
        self._wake.set()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="pcc-ag", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.check()
            except Exception:
                log.exception("Ağ kontrolünde hata")
            self._wake.wait(self.interval)
            self._wake.clear()
