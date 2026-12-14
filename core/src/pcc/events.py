# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Süreç içi olay yayını → arayüze SSE ile akar.

İş thread'leri publish() çağırır; olaylar asyncio döngüsüne güvenli biçimde aktarılır.
Yavaş bir abone kuyruğunu doldurursa en eski olay atılır (yayın asla bloklanmaz).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

from pcc.timeutil import now_iso

_QUEUE_SIZE = 500


class EventBus:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subs: set[asyncio.Queue] = set()
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, type_: str, data: dict[str, Any] | None = None) -> None:
        event = {"type": type_, "ts": now_iso(), "data": data or {}}
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            loop.call_soon_threadsafe(_offer, q, event)

    def open(self) -> asyncio.Queue:
        """Abone kuyruğu açar. SSE gibi zaman aşımlı beklemelerde kullanılır: Queue.get() iptal
        edilse bile abonelik kapanmaz (async generator'daki gibi finally tetiklenmez)."""
        q: asyncio.Queue = asyncio.Queue(maxsize=_QUEUE_SIZE)
        with self._lock:
            self._subs.add(q)
        return q

    def close(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        q = self.open()
        try:
            while True:
                yield await q.get()
        finally:
            self.close(q)

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)


def _offer(q: asyncio.Queue, event: dict[str, Any]) -> None:
    if q.full():
        with suppress(asyncio.QueueEmpty):
            q.get_nowait()
    q.put_nowait(event)
