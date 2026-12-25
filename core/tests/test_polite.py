# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu bütçesi (README'deki söz): sunucu başına en çok 2 eşzamanlı istek, başlangıçlar arası en az 1000 ms; bütün
modüller aynı kapıyı paylaşır. Zaman sahtedir (`FakeTime`), gerçek bekleme ve ağ yoktur."""

from __future__ import annotations

import threading
from typing import Any

from pcc.crawl.polite import HOST_GATES, Budgets, HostGates, server_key, shared_budgets
from pcc.crawl.runner import CrawlRun
from pcc.services import Services


class FakeTime:
    """Beklemenin saati ilerlettiği sahte zaman; `shared` üretimdeki `shared_budgets`'ın sahte saatli karşılığıdır."""

    def __init__(self) -> None:
        self.t = 0.0
        self.gates = HostGates()

    def _wait(self, stop: threading.Event, seconds: float) -> bool:
        self.t += seconds
        return stop.is_set()

    def budgets(self, **kw: Any) -> Budgets:
        return Budgets(clock=lambda: self.t, wait=self._wait, gates=self.gates, **kw)

    def shared(self, settings: Any) -> Budgets:
        real = shared_budgets(settings)
        return self.budgets(concurrency=real.concurrency, min_interval_ms=int(real.min_interval * 1000))


def test_shared_budget_follows_setting_but_never_breaks_promise(svc: Services) -> None:
    b = shared_budgets(svc.settings)
    assert (b.concurrency, b.min_interval) == (2, 1.0) and b.gates is HOST_GATES
    svc.settings.update({"crawl.concurrency": 1, "crawl.min_interval_ms": 3000})
    b = shared_budgets(svc.settings)
    assert (b.concurrency, b.min_interval) == (1, 3.0)
    # Kullanıcının tarayıcı için hızlandırdığı ayar yalnız tarayıcıda geçerlidir.
    svc.settings.update({"crawl.concurrency": 4, "crawl.min_interval_ms": 250})
    b = shared_budgets(svc.settings)
    assert (b.concurrency, b.min_interval) == (2, 1.0)
    run = CrawlRun(svc, kind="full", project_ids=[], reason_tr="test")
    assert (run.budgets.concurrency, run.budgets.min_interval) == (4, 0.25)
    assert run.budgets.gates is HOST_GATES  # tarama ile diğer modüller aynı kapıdan geçer


def test_two_modules_share_one_host_gate() -> None:
    time = FakeTime()
    crawl, images = time.budgets(), time.budgets()
    stop = threading.Event()
    starts = []
    for b in (crawl, images, crawl, images):
        assert b.acquire("ornek", stop)
        starts.append(time.t)
        b.release("ornek", 200, 50)
    assert starts == [0.0, 1.0, 2.0, 3.0]
    assert crawl.acquire("ornek", stop) and images.acquire("ornek", stop)
    assert not time.gates.get("ornek").take(2, timeout=0)   # iki istek sürüyor: üçüncüsü hangi modülden olursa bekler
    assert time.gates.get("baska").take(2, timeout=0)       # başka sunucu etkilenmez
    images.release("ornek", 200, 50)
    assert time.gates.get("ornek").take(2, timeout=0)


def test_threads_of_different_modules_never_exceed_the_limit() -> None:
    gates = HostGates()
    lock = threading.Lock()
    seen = {"now": 0, "max": 0, "done": 0}

    def module() -> None:
        b = Budgets(min_interval_ms=0, gates=gates)
        for _ in range(20):
            assert b.acquire("ornek", threading.Event())
            with lock:
                seen["now"] += 1
                seen["max"] = max(seen["max"], seen["now"])
            with lock:
                seen["now"] -= 1
                seen["done"] += 1
            b.release("ornek", 200, 1)

    threads = [threading.Thread(target=module, daemon=True) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)
    assert seen["done"] == 120 and seen["max"] <= 2 and gates.get("ornek").active == 0


def test_breaker_stays_with_its_own_run() -> None:
    """Bir koşuda devre kesicinin durdurduğu sunucu, sonraki işin (ör. elle doğrulama) önünü kalıcı kesmez."""
    time = FakeTime()
    crawl = time.budgets()
    stop = threading.Event()
    for _ in range(3):
        assert crawl.acquire("ornek", stop)
        crawl.release("ornek", 429, 10)
    assert crawl.server("ornek").stopped and not crawl.acquire("ornek", stop)
    assert time.budgets().acquire("ornek", stop)


def test_slot_is_paced_without_breaker_and_released_on_error() -> None:
    time = FakeTime()
    b = time.budgets()
    starts = []
    for _ in range(4):
        try:
            with b.slot("ornek"):
                starts.append(time.t)
                raise RuntimeError("prob hatası")
        except RuntimeError:
            pass
    assert starts == [0.0, 1.0, 2.0, 3.0]
    assert time.gates.get("ornek").active == 0 and b.server("ornek").requests == 0


def test_server_key_is_the_same_rule_everywhere() -> None:
    assert server_key({"server_ref": "Sunucu-1", "primary_domain": "ornek.com"}) == "sunucu-1"
    assert server_key({"server_ref": "", "primary_domain": "Ornek.com"}) == "ornek.com"
    assert server_key({"server_ref": None, "primary_domain": None}, {"www.ornek.com", "ornek.com"}) == "ornek.com"
