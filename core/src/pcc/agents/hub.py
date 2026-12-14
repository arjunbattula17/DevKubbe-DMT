# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ajan çağrı merkezi (sunucu kipi, Faz 44).

Sunucudaki iş mantığı (görev geçişleri, denetim kaydı, bildirim…) sunucuda kalır; yalnız bir bilgisayarda
yapılabilen adım (yerel repoda git, Claude CLI, Chrome profili, tarayıcıyla UI testi) uygun ajana "çağrı" olarak
gönderilir ve sonucu beklenir:

    sonuç = hub.call("repo.status", {...}, needs=["repo:ornekumre"], user_id=deniz)

- Ajan sunucuya yalnız giden bağlantı kurar: `/api/agent/next` uzun yoklamasıyla çağrı alır, olay/ilerleme
  gönderir, sonucu bildirir. Bilgisayarda port açılmaz.
- Uygun ajan = çevrimiçi + gereken yeteneklerin hepsi (bildirilen ∩ verilen, bkz. caps.py) + istenen kişi/ajan.
  Uygun ajan yoksa çağrı hemen Türkçe `AgentUnavailable` verir; zamanlanmış işler bu durumda kuyrukta
  "ajan bekleniyor" olarak kalır (hata sayılmaz, bkz. jobs.worker).
- Çağrılar bellekte tutulur: sunucu yeniden başlarsa yarım çağrının işi zaten yarıda kalmıştır (kuyruk kurtarır).
- Ajan uzun çağrıda 30 sn'de bir "nabız" gönderir; 150 sn ses gelmezse çağrı "ajan yanıt vermedi" ile biter.
"""

from __future__ import annotations

import itertools
import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from pcc.agents import caps as capmod
from pcc.context import current_job
from pcc.team import access

if TYPE_CHECKING:
    from pcc.auth import AgentInfo
    from pcc.services import Services

log = logging.getLogger("pcc.agents.hub")

ONLINE_SECONDS = 75.0     # son yoklamadan bu yana: uzun yoklama 25 sn + pay
STALE_SECONDS = 150.0     # çağrı alınmış ama ajandan bu kadar süre ses yok → koptu
CANCEL_GRACE = 60.0       # iptal istendikten sonra ajanın "durdum" demesi için beklenen süre
MAX_WAIT = 25.0           # ajanın uzun yoklama üst sınırı


class AgentUnavailable(RuntimeError):
    """Uygun ajan çevrimiçi değil (ileti Türkçe, kullanıcıya gösterilir)."""


class AgentCallError(RuntimeError):
    """Ajan çağrıyı yürütemedi ya da bağlantı koptu (ileti Türkçe)."""


class AgentCallCancelled(AgentCallError):
    pass


@dataclass
class _Presence:
    agent_id: int
    name: str
    user_id: int
    username: str
    granted: tuple[str, ...]
    reported: tuple[str, ...] = ()
    caps: frozenset[str] = frozenset()
    version: str | None = None
    last_seen: float = 0.0
    polling: int = 0
    admin: bool = False  # ajanın sahibi yönetici mi (sunucuya ait, projeler arası veri taşıyan çağrılar için)

    def online(self, now: float) -> bool:
        return self.polling > 0 or now - self.last_seen < ONLINE_SECONDS


@dataclass
class _Call:
    id: int
    method: str
    args: dict[str, Any]
    needs: frozenset[str]
    user_id: int | None
    agent_id: int | None
    title_tr: str
    job_id: int | None
    admin_only: bool = False
    created: float = field(default_factory=time.monotonic)
    claimed_by: int | None = None
    last_activity: float = field(default_factory=time.monotonic)
    events: deque = field(default_factory=deque)
    done: bool = False
    result: Any = None
    error: str | None = None
    cancel: bool = False


class AgentHub:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._cond = threading.Condition()
        self._agents: dict[int, _Presence] = {}
        self._calls: dict[int, _Call] = {}
        self._ids = itertools.count(1)

    # ==== ajan varlığı ==========================================================================================
    def touch(self, agent: AgentInfo, *, reported: Iterable[str] | None = None, version: str | None = None,
              polling: int = 0) -> _Presence:
        """Ajanın her isteğinde çağrılır: son görülme, bildirdiği yetenekler ve kullanabileceği yetenekler."""
        with self._cond:
            p = self._agents.get(agent.agent_id)
            if p is None or p.granted != tuple(agent.capabilities) or p.user_id != agent.user_id:
                p = _Presence(agent.agent_id, agent.name, agent.user_id, agent.username, tuple(agent.capabilities),
                              reported=p.reported if p else (), version=p.version if p else None)
                self._agents[agent.agent_id] = p
            p.name = agent.name
            p.last_seen = time.monotonic()
            p.polling += polling
            if version:
                p.version = version
            changed = reported is not None and tuple(capmod.clean(reported)) != p.reported
            if reported is not None:
                p.reported = tuple(capmod.clean(reported))
        if changed or not p.caps:
            caps = frozenset(self._usable(p))
            admin = self._is_admin(p.user_id)
            with self._cond:
                p.caps = caps
                p.admin = admin
                self._cond.notify_all()
        if changed:
            with self.svc.db.tx() as c:
                c.execute("UPDATE agents SET reported_json=? WHERE id=?", (json.dumps(list(p.reported)), p.agent_id))
        return p

    def _usable(self, p: _Presence) -> list[str]:
        caps = capmod.effective(p.reported, p.granted)
        repos = [c for c in caps if capmod.repo_slug(c)]
        if not repos:
            return caps
        allowed = access.visible_projects_for(self.svc.db, p.user_id, None)
        slugs = {r["slug"]: r["id"] for r in self.svc.db.query(
            "SELECT id, slug FROM projects WHERE status != 'archived'")}
        ok = {c for c in repos if (pid := slugs.get(capmod.repo_slug(c) or "")) is not None
              and (allowed is None or pid in allowed)}
        return [c for c in caps if not capmod.repo_slug(c) or c in ok]

    def _is_admin(self, user_id: int) -> bool:
        row = self.svc.db.one("SELECT role, disabled_at FROM users WHERE id=?", (user_id,))
        return bool(row) and row["role"] == "admin" and not row["disabled_at"]

    def refresh(self) -> None:
        """Proje/üyelik/rol değişince kullanılabilir yetenekler yeniden hesaplanır."""
        with self._cond:
            agents = list(self._agents.values())
        for p in agents:
            caps = frozenset(self._usable(p))
            admin = self._is_admin(p.user_id)
            with self._cond:
                p.caps = caps
                p.admin = admin
                self._cond.notify_all()

    def forget(self, agent_id: int) -> None:
        with self._cond:
            self._agents.pop(agent_id, None)

    def presence(self) -> dict[int, dict[str, Any]]:
        now = time.monotonic()
        with self._cond:
            busy: dict[int, list[str]] = {}
            for call in self._calls.values():
                if call.claimed_by is not None and not call.done:
                    busy.setdefault(call.claimed_by, []).append(call.title_tr)
            return {a.agent_id: {"online": a.online(now), "caps": sorted(a.caps), "reported": list(a.reported),
                                 "version": a.version, "busy": busy.get(a.agent_id, [])}
                    for a in self._agents.values()}

    def _eligible(self, needs: frozenset[str], user_id: int | None, agent_id: int | None,
                  admin_only: bool = False) -> list[_Presence]:
        now = time.monotonic()
        rows = [a for a in self._agents.values() if a.online(now) and needs <= a.caps
                and (user_id is None or a.user_id == user_id) and (agent_id is None or a.agent_id == agent_id)
                and (not admin_only or a.admin)]
        return sorted(rows, key=lambda a: a.last_seen, reverse=True)

    def can_serve(self, needs: Iterable[str], *, user_id: int | None = None, agent_id: int | None = None,
                  admin_only: bool = False) -> bool:
        with self._cond:
            return bool(self._eligible(frozenset(needs), user_id, agent_id, admin_only))

    def agents_for(self, user_id: int) -> list[dict[str, Any]]:
        """Kişinin çevrimiçi ajanları (en son görülen önce)."""
        now = time.monotonic()
        with self._cond:
            rows = sorted((a for a in self._agents.values() if a.user_id == user_id and a.online(now)),
                          key=lambda a: a.last_seen, reverse=True)
            return [{"agent_id": a.agent_id, "name": a.name, "caps": sorted(a.caps)} for a in rows]

    def missing_tr(self, needs: Iterable[str], *, user_id: int | None = None, agent_id: int | None = None) -> str:
        """Uygun ajan neden yok: Türkçe, kullanıcıya gösterilecek açıklama."""
        need = frozenset(needs)
        labels = ", ".join(capmod.label_tr(c) for c in sorted(need)) or "ajan"
        now = time.monotonic()
        with self._cond:
            pool = [a for a in self._agents.values() if (user_id is None or a.user_id == user_id)
                    and (agent_id is None or a.agent_id == agent_id)]
            online = [a for a in pool if a.online(now)]
        who = self._who(user_id, agent_id)
        if not online:
            return (f"{who} çevrimiçi değil (DevKubbe açık ve sunucuya ajan olarak bağlı olmalı). Gereken: {labels}")
        lacking = sorted(need - frozenset().union(*(a.caps for a in online)))
        return f"{who} bu işi yapamıyor; eksik: {', '.join(capmod.label_tr(c) for c in lacking) or labels}"

    def _who(self, user_id: int | None, agent_id: int | None) -> str:
        if agent_id is not None:
            row = self.svc.db.one("SELECT a.name, u.username FROM agents a JOIN users u ON u.id=a.user_id"
                                  " WHERE a.id=?", (agent_id,))
            return f"'{row['name']}' ajanı ({row['username']})" if row else f"Ajan #{agent_id}"
        if user_id is not None:
            row = self.svc.db.one("SELECT username, display_name FROM users WHERE id=?", (user_id,))
            name = (row["display_name"] or row["username"]) if row else f"#{user_id}"
            return f"{name} kullanıcısının bilgisayarı"
        return "Uygun bir ajan"

    # ==== sunucu tarafı: çağrı ==================================================================================
    def call(self, method: str, args: dict[str, Any] | None = None, *, needs: Iterable[str] = (),
             user_id: int | None = None, agent_id: int | None = None, title_tr: str | None = None,
             job_id: int | None = None, timeout: float = 600.0, claim_wait: float = 30.0,
             on_event: Callable[[dict[str, Any]], None] | None = None,
             check_cancel: Callable[[], bool] | None = None,
             on_claimed: Callable[[dict[str, Any]], None] | None = None, admin_only: bool = False) -> Any:
        """`admin_only`: kişiye değil sunucuya ait, projeler arası veri taşıyan çağrı (ör. Gündem Radarı) yalnız
        yöneticinin ajanına gider — kendine yetenek verebilen düzenleyicinin ajanı onu alamaz."""
        need = frozenset(needs)
        if (ctx := current_job.get()) is not None:
            job_id = job_id if job_id is not None else ctx.job_id
            check_cancel = check_cancel or ctx.cancelled
        with self._cond:
            if not self._eligible(need, user_id, agent_id, admin_only):
                eligible = False
            else:
                eligible = True
                call = _Call(next(self._ids), method, dict(args or {}), need, user_id, agent_id,
                             title_tr or method, job_id, admin_only)
                self._calls[call.id] = call
                self._cond.notify_all()
        if not eligible:
            msg = self.missing_tr(need, user_id=user_id, agent_id=agent_id)
            raise AgentUnavailable(msg + (" (yönetici ajanı gerekli)" if admin_only else ""))
        try:
            return self._await(call, timeout, claim_wait, on_event, check_cancel, on_claimed)
        finally:
            with self._cond:
                self._calls.pop(call.id, None)

    def _await(self, call: _Call, timeout: float, claim_wait: float,
               on_event: Callable[[dict[str, Any]], None] | None, check_cancel: Callable[[], bool] | None,
               on_claimed: Callable[[dict[str, Any]], None] | None) -> Any:
        start = time.monotonic()
        with self._cond:
            while call.claimed_by is None:
                if check_cancel and check_cancel():
                    raise AgentCallCancelled("İş iptal edildi")
                if time.monotonic() - start > claim_wait:
                    raise AgentUnavailable(self.missing_tr(call.needs, user_id=call.user_id, agent_id=call.agent_id)
                                           + " (ajan çağrıyı almadı)")
                self._cond.wait(1.0)
            agent = self._agents.get(call.claimed_by)
            info = {"agent_id": call.claimed_by, "name": agent.name if agent else None,
                    "username": agent.username if agent else None}
        self._mark_job(call.job_id, call.claimed_by)
        if on_claimed:
            on_claimed(info)
        cancel_at: float | None = None
        while True:
            with self._cond:
                if not call.events and not call.done:
                    self._cond.wait(1.0)
                events = list(call.events)
                call.events.clear()
                done, last = call.done, call.last_activity
            for evt in events:
                if on_event:
                    on_event(evt)
            if done:
                break
            now = time.monotonic()
            if cancel_at is None and check_cancel and check_cancel():
                with self._cond:
                    call.cancel = True
                cancel_at = now
            if cancel_at is not None and now - cancel_at > CANCEL_GRACE:
                raise AgentCallCancelled("İş iptal edildi (ajan durduğunu bildirmedi)")
            if now - last > STALE_SECONDS:
                raise AgentCallError(f"Ajan yanıt vermedi ({info['name'] or call.claimed_by}); bağlantı koptu")
            if now - start > timeout:
                with self._cond:
                    call.cancel = True
                raise AgentCallError("Ajan işi süre sınırı içinde bitiremedi")
        if call.error is not None:
            if cancel_at is not None:
                raise AgentCallCancelled(call.error)
            raise AgentCallError(call.error)
        return call.result

    def _mark_job(self, job_id: int | None, agent_id: int | None) -> None:
        if job_id is None or agent_id is None:
            return
        with self.svc.db.tx() as c:
            c.execute("UPDATE jobs SET agent_id=? WHERE id=?", (agent_id, job_id))
        self.svc.bus.publish("job.updated", self.svc.queue.summary(job_id))

    # ==== ajan tarafı (ajan belirteciyle gelen istekler) ===========================================================
    def next_call(self, agent: AgentInfo, *, wait: float = MAX_WAIT,
                  reported: Iterable[str] | None = None) -> dict[str, Any] | None:
        p = self.touch(agent, reported=reported, polling=1)
        end = time.monotonic() + max(0.0, min(wait, MAX_WAIT))
        try:
            with self._cond:
                while True:
                    for call in self._calls.values():
                        if (call.claimed_by is None and call.needs <= p.caps
                                and (not call.admin_only or p.admin)
                                and (call.user_id is None or call.user_id == p.user_id)
                                and (call.agent_id is None or call.agent_id == p.agent_id)):
                            call.claimed_by = p.agent_id
                            call.last_activity = time.monotonic()
                            self._cond.notify_all()
                            return {"id": call.id, "method": call.method, "args": call.args,
                                    "title_tr": call.title_tr, "job_id": call.job_id}
                    left = end - time.monotonic()
                    if left <= 0:
                        return None
                    self._cond.wait(min(left, 5.0))
        finally:
            with self._cond:
                p.polling = max(0, p.polling - 1)
                p.last_seen = time.monotonic()

    def _own(self, agent_id: int, call_id: int) -> _Call:
        call = self._calls.get(call_id)
        if call is None or call.claimed_by != agent_id or call.done:
            raise PermissionError("Bu çağrı bu ajana ait değil ya da artık beklenmiyor")
        return call

    def post_events(self, agent_id: int, call_id: int, events: list[dict[str, Any]]) -> dict[str, Any]:
        with self._cond:
            call = self._own(agent_id, call_id)
            call.events.extend(e for e in events if isinstance(e, dict))
            call.last_activity = time.monotonic()
            if (p := self._agents.get(agent_id)) is not None:
                p.last_seen = time.monotonic()
            self._cond.notify_all()
            return {"cancel": call.cancel}

    def complete(self, agent_id: int, call_id: int, result: Any) -> None:
        with self._cond:
            call = self._own(agent_id, call_id)
            call.result, call.done = result, True
            self._cond.notify_all()

    def fail(self, agent_id: int, call_id: int, error: str) -> None:
        with self._cond:
            call = self._own(agent_id, call_id)
            call.error, call.done = (error or "Ajan hatası")[:2000], True
            self._cond.notify_all()


def user_id_of(svc: Services, username: str | None) -> int | None:
    if not username:
        return None
    return svc.db.scalar("SELECT id FROM users WHERE username=? COLLATE NOCASE", (username,))
