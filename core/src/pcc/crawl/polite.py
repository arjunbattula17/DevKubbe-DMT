# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kibar getirme: sunucu başına bütçe ve devre kesici.

- Sunucu: aynı sunucuyu paylaşan projeler tek bütçeyi paylaşır (proje `server_ref`; yoksa alan adı).
- Bütçe: aynı anda en çok N istek ve istek başlangıçları arasında en az M ms (varsayılan 2 istek, 1000 ms =
  saniyede en çok 1 sayfa). Yönlendirme adımları ve robots/sitemap istekleri de bütçeden düşer.
- Süreç geneli: istek kapıları (`HOST_GATES`) tarama, görev doğrulama, görsel indirme, GEO ve güvenlik taraması
  arasında ortaktır; bu işler aynı anda çalışsa da bir sunucuya giden toplam istek bütçeyi aşmaz. Devre kesici ve
  istatistik koşuya özeldir (`Budgets`): bir koşunun durması sonraki işi kalıcı olarak durdurmaz.
- Devre kesici: son 20 yanıtta 3 ve üzeri sunucu hatası (5xx/zaman aşımı), herhangi bir 429 ya da son 5 yanıtın
  ortanca süresinin hem 2 sn'yi hem başlangıçtaki ortancanın 3 katını aşması → o sunucuya mola (5 dk; her seferinde
  iki katı, en çok 30 dk). Bir koşuda üçüncü kez tetiklenirse o sunucuda tarama durur ("sunucuyu korumak için").
- Ortak yavaşlık: yavaşlık aynı anda başka bir sunucuda da görülürse (son 2 dk içinde o da yavaş sayıldı ya da son
  yanıtları belirgin biçimde yavaş) sebep sitelerin değil tarayıcının kendi yüküdür (çıkarma/veritabanı/ağ). O
  sunucuya yine mola verilir ama durdurma sayacına eklenmez; kısa süre önce sayılmış tek sunucu tetiklenmesi de
  geri alınır (tarama henüz durmadıysa). 5xx ve 429 her zaman sayılır.
- Saat ve bekleme dışarıdan verilebilir (`clock`, `wait`; testler gerçek zaman beklemez).
"""

from __future__ import annotations

import statistics
import threading
import time
from collections import deque
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

WINDOW = 20
ERRORS_TO_TRIP = 3
BASELINE_SAMPLES = 10
SLOW_MIN_MS = 2000
SLOW_FACTOR = 3.0
PAUSE_FIRST_S = 300
PAUSE_MAX_S = 1800
TRIPS_TO_STOP = 3
SHARED_WINDOW_S = 120
SHARED_ACTIVE_S = 60
SHARED_MIN_MS = 1000
# Herkese açık söz (README): sunucu başına en çok 2 eşzamanlı istek, başlangıçlar arası en az 1000 ms.
PROMISED_CONCURRENCY = 2
PROMISED_INTERVAL_MS = 1000


@dataclass(slots=True)
class HostGate:
    """Tek sunucunun istek kapısı. Yalnız istek sürerken (ve sırası gelene kadar) tutulur; kapıyı tutan kod
    veritabanı kilidi ya da ikinci bir kapı beklemez, bu yüzden işler birbirini kilitlemez."""

    cond: threading.Condition = field(default_factory=threading.Condition)
    active: int = 0
    next_slot: float = 0.0

    def take(self, limit: int, timeout: float = 1.0) -> bool:
        with self.cond:
            if not self.cond.wait_for(lambda: self.active < limit, timeout):
                return False
            self.active += 1
            return True

    def give(self) -> None:
        with self.cond:
            self.active = max(0, self.active - 1)
            self.cond.notify_all()

    def reserve(self, now: float, min_interval: float) -> float:
        """Sıradaki istek başlangıcını ayırır; beklenecek süreyi (sn) döndürür."""
        with self.cond:
            start = max(now, self.next_slot)
            self.next_slot = start + min_interval
            return start - now


class HostGates:
    def __init__(self) -> None:
        self._gates: dict[str, HostGate] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> HostGate:
        with self._lock:
            return self._gates.setdefault(key, HostGate())


HOST_GATES = HostGates()    # sürecin tek kapı kümesi


def server_key(project: Mapping[str, Any], hosts: Collection[str] = ()) -> str:
    """Projenin bütçe anahtarı: sunucusu (`server_ref`), yoksa ana alan adı, o da yoksa ilk alan adı. Bütün modüller
    aynı anahtarı kullanır; farklı anahtar aynı sunucuya iki ayrı bütçe açardı."""
    return str(project.get("server_ref") or project.get("primary_domain")
               or next(iter(sorted(hosts)), "varsayilan")).lower()


@dataclass(slots=True)
class ServerBudget:
    key: str
    concurrency: int
    min_interval: float
    gate: HostGate
    lock: threading.Lock = field(default_factory=threading.Lock)
    window: deque[tuple[int, int]] = field(default_factory=lambda: deque(maxlen=WINDOW))
    baseline_samples: list[int] = field(default_factory=list)
    baseline_ms: float | None = None
    paused_until: float = 0.0
    trips: int = 0
    shared_pauses: int = 0
    last_response_at: float | None = None
    last_slow_at: float | None = None
    last_trip_counted_slow: bool = False
    stopped: bool = False
    requests: int = 0
    errors_5xx: int = 0
    rate_limited: int = 0
    latencies: list[int] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

    def stats(self) -> dict[str, Any]:
        lat = sorted(self.latencies)
        p50 = lat[len(lat) // 2] if lat else None
        p95 = lat[min(len(lat) - 1, int(len(lat) * 0.95))] if lat else None
        return {"requests": self.requests, "errors_5xx": self.errors_5xx, "rate_limited": self.rate_limited,
                "latency_p50_ms": p50, "latency_p95_ms": p95, "baseline_ms": self.baseline_ms,
                "trips": self.trips, "shared_pauses": self.shared_pauses, "stopped": self.stopped,
                "events": self.events}


class Budgets:
    """Bir koşunun bütçesi. `gates` verilmezse kapılar bu nesneye özeldir (testler); üretimde `HOST_GATES` verilir."""

    def __init__(self, *, concurrency: int = 2, min_interval_ms: int = 1000,
                 clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time,
                 wait: Callable[[threading.Event, float], bool] = threading.Event.wait,
                 gates: HostGates | None = None) -> None:
        self.concurrency = max(1, concurrency)
        self.min_interval = max(0, min_interval_ms) / 1000.0
        self.gates = gates or HostGates()
        self.clock = clock
        self.wall = wall
        self.wait = wait
        self._servers: dict[str, ServerBudget] = {}
        self._lock = threading.Lock()

    def server(self, key: str) -> ServerBudget:
        with self._lock:
            b = self._servers.get(key)
            if b is None:
                b = ServerBudget(key, self.concurrency, self.min_interval, self.gates.get(key))
                self._servers[key] = b
            return b

    def acquire(self, key: str, stop: threading.Event) -> bool:
        """Sunucu için istek hakkı bekler. Durdurulduysa ya da devre kesici kalıcı açıldıysa False."""
        b = self.server(key)
        while True:
            if stop.is_set() or b.stopped:
                return False
            now = self.clock()
            if b.paused_until > now:
                self.wait(stop, min(5.0, b.paused_until - now))
                continue
            if not b.gate.take(b.concurrency):
                continue
            wait = b.gate.reserve(self.clock(), b.min_interval)
            if wait > 0 and self.wait(stop, wait):
                b.gate.give()
                return False
            if b.stopped:
                b.gate.give()
                return False
            return True

    @contextmanager
    def slot(self, key: str) -> Iterator[None]:
        """Sayısı baştan belli tek seferlik problar (GEO, güvenlik) için istek hakkı: hız sınırı aynıdır ama yanıt devre
        kesiciye yazılmaz — 403/429 orada ölçümün kendisidir, taramayı durdurma nedeni değil."""
        self.acquire(key, threading.Event())
        try:
            yield
        finally:
            self.server(key).gate.give()

    def release(self, key: str, status: int, elapsed_ms: int) -> str | None:
        """Yanıtı kaydeder; devre kesici tetiklenirse gerekçeyi döndürür."""
        b = self.server(key)
        b.gate.give()
        with b.lock:
            now = self.clock()
            b.last_response_at = now
            b.requests += 1
            error = status == 0 or status >= 500
            b.window.append((status, elapsed_ms))
            if error:
                b.errors_5xx += 1
            if status == 429:
                b.rate_limited += 1
            if 200 <= status < 400:
                b.latencies.append(elapsed_ms)
                if b.baseline_ms is None:
                    b.baseline_samples.append(elapsed_ms)
                    if len(b.baseline_samples) >= BASELINE_SAMPLES:
                        b.baseline_ms = float(statistics.median(b.baseline_samples))
            reason = None
            slow = False
            if status == 429:
                reason = "429 — sunucu çok fazla istek dedi"
            elif sum(1 for s, _ in b.window if s == 0 or s >= 500) >= ERRORS_TO_TRIP:
                reason = "art arda sunucu hataları (5xx ya da zaman aşımı)"
            else:
                recent = [ms for s, ms in list(b.window)[-5:] if 200 <= s < 400]
                if b.baseline_ms and len(recent) == 5:
                    median = statistics.median(recent)
                    if median > SLOW_MIN_MS and median > SLOW_FACTOR * b.baseline_ms:
                        reason = f"yanıt süresi arttı (ortanca {int(median)} ms, başlangıçta {int(b.baseline_ms)} ms)"
                        slow = True
            if reason is None:
                return None
            b.window.clear()
            if slow:
                b.last_slow_at = now
                others = self._shared_slow(b, now)
                if others:
                    return self._shared_pause(b, others, reason, now)
            b.trips += 1
            b.last_trip_counted_slow = slow
            event: dict[str, Any] = {"at": self.wall(), "reason_tr": reason, "trip": b.trips}
            if b.trips >= TRIPS_TO_STOP:
                b.stopped = True
                event["action_tr"] = "sunucuyu korumak için bu koşuda tarama durduruldu"
            else:
                pause = min(PAUSE_MAX_S, PAUSE_FIRST_S * 2 ** (b.trips - 1))
                b.paused_until = self.clock() + pause
                event["action_tr"] = f"{pause // 60} dakika mola"
            b.events.append(event)
            return reason

    def _shared_slow(self, b: ServerBudget, now: float) -> list[ServerBudget]:
        """Aynı anda yavaşlayan diğer etkin sunucular (b.lock tutulurken çağrılır; diğer sunucuların kilidi
        alınmaz, okunan değerler tek tek atomiktir — en kötü ihtimalle bir yanıt eski/yeni görülür)."""
        with self._lock:
            servers = [o for o in self._servers.values() if o is not b]
        found = []
        for o in servers:
            if o.last_response_at is None or now - o.last_response_at > SHARED_ACTIVE_S:
                continue
            if o.last_slow_at is not None and now - o.last_slow_at <= SHARED_WINDOW_S:
                found.append(o)
                continue
            recent = [ms for s, ms in list(o.window)[-5:] if 200 <= s < 400]
            if o.baseline_ms and len(recent) >= 3:
                median = statistics.median(recent)
                if median > SHARED_MIN_MS and median > SLOW_FACTOR * o.baseline_ms:
                    found.append(o)
        return found

    def _shared_pause(self, b: ServerBudget, others: list[ServerBudget], reason: str, now: float) -> str:
        b.shared_pauses += 1
        b.paused_until = now + PAUSE_FIRST_S
        names = ", ".join(o.key for o in others)
        b.events.append({"at": self.wall(), "reason_tr": reason, "trip": b.trips, "shared": True,
                         "action_tr": f"{PAUSE_FIRST_S // 60} dakika mola (aynı anda yavaşlayan: {names}; tarayıcı"
                                      " tarafı yük sayıldı, durdurma sayacına eklenmedi)"})
        # Kısa süre önce tek başına sayılmış yavaşlık tetiklenmesi de ortak yavaşlıktı: tarama durmadıysa geri al.
        # İki sunucu birbirini aynı anda beklemesin diye diğerinin kilidi yalnız boştaysa alınır.
        for o in others:
            if not o.lock.acquire(blocking=False):
                continue
            try:
                if (o.last_trip_counted_slow and not o.stopped and o.trips > 0 and o.last_slow_at is not None
                        and now - o.last_slow_at <= SHARED_WINDOW_S):
                    o.trips -= 1
                    o.shared_pauses += 1
                    o.last_trip_counted_slow = False
                    o.events.append({"at": self.wall(), "reason_tr": f"önceki yavaşlık {b.key} ile aynı anda",
                                     "trip": o.trips, "shared": True,
                                     "action_tr": "ortak yavaşlık sayıldı, durdurma sayacından düşüldü"})
            finally:
                o.lock.release()
        return reason

    def stats(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return {k: b.stats() for k, b in self._servers.items()}


def shared_budgets(settings: Any) -> Budgets:
    """Tarama dışındaki modüllerin bütçesi: ayarlanan tarama bütçesi, ama herkese açık sözden gevşek değil. Yalnız
    tarayıcının kendisi kullanıcının ayarladığı daha hızlı bütçeyi kullanır (kullanıcı kararı)."""
    return Budgets(concurrency=min(PROMISED_CONCURRENCY, int(settings.get("crawl.concurrency"))),
                   min_interval_ms=max(PROMISED_INTERVAL_MS, int(settings.get("crawl.min_interval_ms"))),
                   gates=HOST_GATES)
