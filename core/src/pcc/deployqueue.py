# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Toplu commit + push sırası: aynı sunucudaki projeler birer birer push edilir.

Coolify her push'ta bir deploy (derleme) başlatır; toplu push'ta aynı sunucuda birden çok derleme aynı anda
çalışınca sunucu kilitlenebiliyor. Projeler sunucuya göre gruplanır (proje "Sunucu" alanı `server_ref`, yoksa
Coolify uygulamasının bulunduğu sunucu): her sunucuda ilk proje hemen push edilir, sıradaki bir öncekinin deploy'u
bitince (Coolify izlemesinden okunur). Farklı sunucular birbirini beklemez. Sunucusu bilinmeyen proje eskisi gibi
hemen push edilir.

Sıra her değişiklikte `app_meta`'ya (`deploy_queue.state`) yazılır ve açılışta kaldığı yerden sürdürülür (`resume`):
listede DevKubbe'nin kendi deposu (pcc) da varsa onun push'u sunucuyu yeniden dağıtır; sıra yalnız bellekte olunca
sıradaki projeler sessizce kayboluyordu (2026-11-10/19/22). Push'u yarıda kalan proje yeniden denenir (commit + push
tekrarlanabilir: bekleyen değişiklik yoksa hiçbir şey yapılmaz). `RESUME_MAX`'tan eski kayıt sürdürülmez. Bir deploy
üst sınırda bitmezse sunucu sıkışmış olabilir; sıra durur, kalanlar push edilmez (bildirim açılır)."""

from __future__ import annotations

import contextvars
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.agents.hub import user_id_of
from pcc.context import actor_name, job_actor
from pcc.coolify import ACTIVE
from pcc.team import access
from pcc.timeutil import iso, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger(__name__)

POLL_SECONDS = 5.0
APPEAR_SECONDS = 5 * 60       # push'tan sonra deploy kaydı bu sürede görünmezse deploy tetiklenmemiş sayılır
DEPLOY_SECONDS = 45 * 60      # tek deploy (ya da sunucudaki başka deploy) için üst sınır; aşılırsa sıra durur
ACTIVE_WINDOW = timedelta(hours=3)  # bundan eski "sürüyor" kaydı (izlenmeyen artık) sunucuyu meşgul saymaz
STATE_KEY = "deploy_queue.state"
RESUME_MAX = timedelta(hours=12)    # bundan eski kayıtlı sıra açılışta sürdürülmez
RESUME_DELAY = 60.0                 # açılıştan sonra ajanlar yeniden bağlansın diye beklenir
AGENT_RETRY_SECONDS = 10 * 60       # ajan çevrimdışıysa push bu süre boyunca yeniden denenir
AGENT_RETRY_EVERY = 30.0

_ACTIVE_QUERY = (
    "SELECT DISTINCT coalesce(p.name, a.name) AS name, p.server_ref, s.base_url FROM coolify_deployments d"
    " JOIN coolify_apps a ON a.id=d.app_id JOIN coolify_servers s ON s.id=a.server_id"
    " LEFT JOIN projects p ON p.id=a.project_id"
    " WHERE d.status IN ('queued','in_progress') AND a.gone_at IS NULL AND s.enabled=1 AND d.first_seen_at >= ?")


@dataclass
class _Item:
    project_id: int
    name: str
    message: str
    actor: str
    user_id: int | None
    ctx: contextvars.Context
    queued_at: str = field(default_factory=now_iso)
    user_name: str | None = None

    def state(self) -> dict[str, Any]:
        return {"project_id": self.project_id, "name": self.name, "message": self.message, "actor": self.actor,
                "user_id": self.user_id, "user_name": self.user_name, "queued_at": self.queued_at}


@dataclass
class _Train:
    key: str
    label: str
    items: list[_Item]
    after: tuple[int, str, str] | None = None   # (proje, ad, push zamanı): önce bu deploy beklenir
    current: dict[str, Any] | None = None       # {"project_id", "name", "stage": push|deploy|busy, "since"}
    pushed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    user_id: int | None = None
    active: _Item | None = None                 # push'u süren öğe (yeniden başlarsa yeniden denenir)
    resumed: bool = False


class DeployQueue:
    def __init__(self, svc: Services, *, clock: Callable[[], float] = time.monotonic,
                 poll: float = POLL_SECONDS) -> None:
        self.svc = svc
        self._clock = clock
        self._poll = poll
        self._lock = threading.Lock()
        self._trains: dict[str, _Train] = {}
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._save_lock = threading.Lock()

    # --- kalıcılık ------------------------------------------------------------------------------
    def _save(self) -> None:
        """Sıranın güncel hâlini yazar. Kapanırken yazılmaz: son kayıt yarıda kalan işi taşır."""
        if self._stop.is_set():
            return
        with self._lock:
            trains = [{"key": t.key, "label": t.label, "user_id": t.user_id,
                       "after": list(t.after) if t.after else None,
                       "items": [i.state() for i in ([t.active] if t.active else []) + t.items]}
                      for t in self._trains.values()]
        trains = [t for t in trains if t["items"]]
        value = json.dumps({"saved_at": now_iso(), "trains": trains}, ensure_ascii=False) if trains else None
        with self._save_lock, self.svc.db.tx() as c:
            if value is None:
                c.execute("DELETE FROM app_meta WHERE key=?", (STATE_KEY,))
            else:
                c.execute("INSERT INTO app_meta(key, value) VALUES (?, ?)"
                          " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (STATE_KEY, value))

    def resume(self) -> int:
        """Açılış: kayıtlı sırayı kaldığı yerden sürdürür. Dönüş: sıraya geri alınan proje sayısı."""
        raw = self.svc.db.scalar("SELECT value FROM app_meta WHERE key=?", (STATE_KEY,))
        if not raw:
            return 0
        try:
            state = json.loads(raw)
            saved = parse_iso(state["saved_at"])
            trains = [t for t in state.get("trains") or [] if t.get("items")]
        except (ValueError, KeyError, TypeError, AttributeError):
            log.warning("Kayıtlı deploy sırası okunamadı; atlandı")
            saved, trains = None, []
        with self.svc.db.tx() as c:
            c.execute("DELETE FROM app_meta WHERE key=?", (STATE_KEY,))
        if not trains:
            return 0
        names = [str(i.get("name")) for t in trains for i in t["items"]]
        if saved is None or utcnow() - saved > RESUME_MAX:
            self.svc.audit.record(
                "localrepo.deploy_queue_expired", f"Eski deploy sırası sürdürülmedi ({len(names)} proje)",
                actor_type="system", actor="deploy-sirasi", risk="B", result="error", details={"projeler": names})
            return 0
        count = 0
        for t in trains:
            items = []
            for i in t["items"]:
                token = job_actor.set(i.get("user_name"))  # push, sırayı başlatan kişinin adıyla (ve ajanında)
                try:
                    ctx = contextvars.copy_context()
                finally:
                    job_actor.reset(token)
                items.append(_Item(int(i["project_id"]), str(i["name"]), str(i["message"]), str(i["actor"]),
                                   i.get("user_id"), ctx, queued_at=str(i.get("queued_at") or now_iso()),
                                   user_name=i.get("user_name")))
            after = t.get("after")
            train = _Train(str(t["key"]), str(t["label"]), items,
                           after=(int(after[0]), str(after[1]), str(after[2])) if after else None,
                           user_id=t.get("user_id"), resumed=True)
            with self._lock:
                if train.key in self._trains:
                    continue
                self._trains[train.key] = train
            count += len(items)
            self._start(train)
        if count:
            self.svc.audit.record(
                "localrepo.deploy_queue_resume", f"Deploy sırası kaldığı yerden sürdürüldü ({count} proje)",
                actor_type="system", actor="deploy-sirasi", risk="C", details={"projeler": names})
            self._save()
            self._changed(pushed=False)
        return count

    def _start(self, train: _Train) -> None:
        t = threading.Thread(target=contextvars.copy_context().run, args=(self._run, train),
                             name=f"pcc-deploy-sirasi-{train.key}", daemon=True)
        self._threads = [x for x in self._threads if x.is_alive()] + [t]
        t.start()

    # --- sunucu anahtarı ------------------------------------------------------------------------
    def keys(self, project_ids: list[int]) -> dict[int, tuple[str, str] | None]:
        """Proje → (sunucu anahtarı, görünen ad). Anahtar tarama bütçesindekiyle aynıdır (`server_ref`); boşsa
        projenin Coolify uygulamalarının tek sunucusu. İkisi de yoksa None (sırasız, hemen push)."""
        servers = self.svc.db.query("SELECT id, name, base_url FROM coolify_servers")
        host_of = {s["id"]: (urlsplit(s["base_url"]).hostname or "").lower() for s in servers}
        name_by_host = {host_of[s["id"]]: s["name"] for s in servers}
        out: dict[int, tuple[str, str] | None] = {}
        for pid in project_ids:
            ref = (self.svc.db.scalar("SELECT server_ref FROM projects WHERE id=?", (pid,)) or "").strip().lower()
            if not ref:
                hosts = {host_of.get(r["server_id"], "") for r in self.svc.db.query(
                    "SELECT server_id FROM coolify_apps WHERE project_id=? AND gone_at IS NULL"
                    " AND link_mode != 'ignored'", (pid,))} - {""}
                ref = next(iter(hosts)) if len(hosts) == 1 else ""
            out[pid] = (ref, name_by_host.get(ref, ref)) if ref else None
        return out

    def _apps(self, project_id: int) -> list[int]:
        return [r["id"] for r in self.svc.db.query(
            "SELECT a.id FROM coolify_apps a JOIN coolify_servers s ON s.id=a.server_id WHERE a.project_id=?"
            " AND a.gone_at IS NULL AND a.link_mode != 'ignored' AND s.enabled=1", (project_id,))]

    def _monitored(self) -> bool:
        """Deploy durumu ancak Coolify izleniyorsa beklenebilir (masaüstü ekip sunucusuna bağlıyken izlemeyi
        sunucu yapar; bu kopyadaki kayıtlar tazelenmez)."""
        return bool(self.svc.db.scalar("SELECT count(*) FROM coolify_servers WHERE enabled=1")) and \
            not self.svc.scheduler.paused()

    def active_on(self, key: str) -> list[str]:
        """Bu sunucuda şu an süren (sırada/derleniyor) deploy'ların uygulama/proje adları."""
        since = iso(utcnow() - ACTIVE_WINDOW)
        rows = self.svc.db.query(_ACTIVE_QUERY, (since,))
        out = []
        for r in rows:
            ref = (r["server_ref"] or "").strip().lower() or (urlsplit(r["base_url"]).hostname or "").lower()
            if ref == key:
                out.append(r["name"])
        return out

    # --- toplu push ---------------------------------------------------------------------------
    def run_all(self, rows: list[dict[str, Any]], *, message: str, actor: str) -> list[dict[str, Any]]:
        """`rows`: push bekleyen projeler (sırasıyla). Her sunucunun ilki (sunucu boşsa) hemen push edilir,
        kalanlar sıraya alınır; sonuçta sıradakiler `queued: true` döner."""
        order = {r["project_id"]: i for i, r in enumerate(rows)}
        keys = self.keys([r["project_id"] for r in rows])
        waiting: dict[str, list[dict[str, Any]]] = {}       # sunucu → sıraya girecekler
        after: dict[str, tuple[int, str, str] | None] = {}  # sunucu → hemen push edilen ilk proje
        results: list[dict[str, Any]] = []
        for r in rows:
            k = keys.get(r["project_id"])
            if k is None:
                results.append(self.svc.localrepo.commit_push(r["project_id"], message=message, actor=actor))
                continue
            key = k[0]
            if key in waiting:
                waiting[key].append(r)
                continue
            waiting[key] = []
            with self._lock:
                running = key in self._trains
            if running or (self._monitored() and self.active_on(key)):
                waiting[key].append(r)
                after[key] = None
                continue
            started = now_iso()
            res = self.svc.localrepo.commit_push(r["project_id"], message=message, actor=actor)
            results.append(res)
            after[key] = (r["project_id"], r["name"], started) if res.get("pushed") else None
        for key, members in waiting.items():
            if members:
                label = next(v[1] for v in keys.values() if v and v[0] == key)
                results.extend(self._enqueue(key, label, members, message=message, actor=actor, after=after[key]))
        results.sort(key=lambda x: order.get(x["project_id"], len(order)))
        return results

    def _enqueue(self, key: str, label: str, members: list[dict[str, Any]], *, message: str, actor: str,
                 after: tuple[int, str, str] | None) -> list[dict[str, Any]]:
        user_name = actor_name()
        uid = user_id_of(self.svc, user_name)
        ctx = contextvars.copy_context()
        items = [_Item(m["project_id"], m["name"], message, actor, uid, ctx, user_name=user_name) for m in members]
        with self._lock:
            train = self._trains.get(key)
            start = train is None
            if start:
                train = self._trains[key] = _Train(key, label, [], after=after, user_id=uid)
            assert train is not None
            waiting = {i.project_id for i in train.items}
            if train.current:
                waiting.add(train.current["project_id"])
            fresh = [i for i in items if i.project_id not in waiting]
            train.items.extend(fresh)
            positions = {i.project_id: n for n, i in enumerate(train.items, start=1)}
        if fresh:
            self.svc.audit.record(
                "localrepo.deploy_queue", f"{label}: {len(fresh)} proje deploy sırasına alındı (sırayla push edilecek)",
                actor_type="user", actor=actor, entity_type="server", entity_id=key, risk="C",
                details={"sunucu": key, "projeler": [i.name for i in fresh]})
        self._save()
        if start:
            self._start(train)
        self._changed(pushed=False)
        return [{"project_id": i.project_id, "name": i.name, "ok": True, "committed": False, "pushed": False,
                 "queued": True, "server": label, "position": positions.get(i.project_id)} for i in items]

    # --- sıra yürütücüsü ----------------------------------------------------------------------
    def _set(self, train: _Train, current: dict[str, Any] | None) -> None:
        with self._lock:
            train.current = current
        self._changed(pushed=False)

    def _run(self, train: _Train) -> None:
        stopped: str | None = None
        try:
            if train.resumed and self._wait(RESUME_DELAY):
                return
            wait_for = train.after
            while not self._stop.is_set():
                if wait_for and (why := self._wait_deploy(train, *wait_for)):
                    stopped = why
                    break
                if wait_for:
                    with self._lock:
                        train.after = None
                    self._save()
                if why := self._wait_idle(train):
                    stopped = why
                    break
                with self._lock:
                    if not train.items or self._stop.is_set():
                        break
                    item = train.items.pop(0)
                    train.active = item
                    train.current = {"project_id": item.project_id, "name": item.name, "stage": "push",
                                     "since": now_iso()}
                self._save()
                self._changed(pushed=False)
                started = now_iso()
                res = self._push(item)
                if self._stop.is_set():
                    return  # kapanış: yarıda kalan push kayıtta durur, açılışta yeniden denenir
                wait_for = None
                with self._lock:
                    train.active = None
                    if res.get("pushed"):
                        train.after = (item.project_id, item.name, started)
                self._save()
                if res.get("pushed"):
                    train.pushed.append(item.name)
                    wait_for = (item.project_id, item.name, started)
                elif not res.get("ok"):
                    train.failed.append(item.name)
                    self.svc.notifications.create(
                        "localrepo.push_failed", f"{item.name}: sıradaki push başarısız", severity="error",
                        body_tr=str(res.get("error") or ""), project_id=item.project_id,
                        entity_type="project", entity_id=item.project_id, target_user_id=item.user_id)
                self._changed(pushed=True)
        except Exception:
            log.exception("Deploy sırası durdu (%s)", train.key)
            stopped = "beklenmeyen hata"
        finally:
            # Kapanışta sıra bırakılır: kayıtlı hâli açılışta sürdürülür (resume).
            if not self._stop.is_set():
                self._close(train, stopped)

    def _close(self, train: _Train, stopped: str | None) -> None:
        with self._lock:
            left = [i.name for i in train.items]
        self._finish(train, stopped, left)  # sıra listeden kalkmadan önce: bildirim/denetim kaydı hazır olsun
        with self._lock:
            train.items.clear()
            train.current = None
            if self._trains.get(train.key) is train:
                del self._trains[train.key]
        self._save()
        self._changed(pushed=False)

    def _push(self, item: _Item) -> dict[str, Any]:
        """Öğenin commit + push'u. Ajan çevrimdışıysa (ör. sunucu yeniden başladı, ajan henüz bağlanmadı) bir süre
        yeniden denenir; ancak sonra başarısız sayılır."""
        start = self._clock()
        while True:
            res = item.ctx.copy().run(self.svc.localrepo.commit_push, item.project_id, message=item.message,
                                      actor=item.actor)
            if not res.get("agent_unavailable") or self._clock() - start >= AGENT_RETRY_SECONDS:
                return res
            if self._wait(AGENT_RETRY_EVERY):
                return res

    def _wait(self, seconds: float) -> bool:
        """Bekler; DevKubbe kapanıyorsa True."""
        return self._stop.wait(seconds)

    def _wait_deploy(self, train: _Train, project_id: int, name: str, pushed_at: str) -> str | None:
        """Push edilen projenin yeni deploy'u bitene dek bekler. Dönüş: sırayı durdurma nedeni ya da None."""
        apps = self._apps(project_id)
        if not apps or not self._monitored():
            return None
        self._set(train, {"project_id": project_id, "name": name, "stage": "deploy", "since": pushed_at})
        marks = ",".join("?" * len(apps))
        start = self._clock()
        while True:
            rows = self.svc.db.query(
                f"SELECT status FROM coolify_deployments WHERE app_id IN ({marks}) AND first_seen_at >= ?",  # noqa: S608
                (*apps, pushed_at))
            if rows and not any(r["status"] in ACTIVE for r in rows):
                return None
            elapsed = self._clock() - start
            if not rows and elapsed >= APPEAR_SECONDS:
                return None  # deploy tetiklenmedi (otomatik deploy kapalı ya da dal farklı)
            if elapsed >= DEPLOY_SECONDS:
                return f"{name} deploy'u {DEPLOY_SECONDS // 60} dakikada bitmedi"
            if self._wait(self._poll):
                return None

    def _wait_idle(self, train: _Train) -> str | None:
        """Sunucuda başka bir deploy sürüyorsa (ör. elle push) o bitene dek bekler."""
        if not self._monitored():
            return None
        start = self._clock()
        while busy := self.active_on(train.key):
            with self._lock:
                if not train.items:
                    return None
            if self._clock() - start >= DEPLOY_SECONDS:
                return f"sunucudaki deploy ({', '.join(busy)}) {DEPLOY_SECONDS // 60} dakikada bitmedi"
            if not train.current or train.current.get("stage") != "busy":
                self._set(train, {"project_id": None, "name": ", ".join(busy), "stage": "busy", "since": now_iso()})
            if self._wait(self._poll):
                return None
        return None

    def _finish(self, train: _Train, stopped: str | None, left: list[str]) -> None:
        if not (train.pushed or train.failed or left):
            return
        if stopped and left:
            self.svc.audit.record(
                "localrepo.deploy_queue_stop", f"{train.label}: deploy sırası durdu — {stopped}",
                actor_type="system", actor="deploy-sirasi", entity_type="server", entity_id=train.key,
                result="error", risk="C", details={"sunucu": train.key, "push_edilmeyen": left})
            self.svc.notifications.create(
                "localrepo.queue_stopped", f"{train.label}: deploy sırası durduruldu", severity="warning",
                body_tr=f"Neden: {stopped}. Sunucu sıkışmış olabilir; Coolify'da kontrol edin. Push edilmeyen"
                        f" projeler: {', '.join(left)} (Yayın Merkezi'nde bekleyen olarak duruyor).",
                entity_type="server", entity_id=train.key, target_user_id=train.user_id)
            return
        if self._stop.is_set() and left:
            return  # kapanış: kalanlar listede bekleyen olarak durur
        body = f"Push edilen: {', '.join(train.pushed) or '—'}"
        if train.failed:
            body += f"\nBaşarısız: {', '.join(train.failed)}"
        self.svc.notifications.create(
            "localrepo.queue_done", f"{train.label}: deploy sırası tamamlandı",
            severity="warning" if train.failed else "success", body_tr=body,
            entity_type="server", entity_id=train.key, target_user_id=train.user_id)

    # --- görünüm / iptal ----------------------------------------------------------------------
    def snapshot(self) -> list[dict[str, Any]]:
        allowed = access.visible_projects(self.svc.db)

        def ok(pid: int | None) -> bool:
            return pid is None or allowed is None or pid in allowed

        with self._lock:
            out = []
            for t in self._trains.values():
                cur = dict(t.current) if t.current and ok(t.current.get("project_id")) else None
                items = [{"project_id": i.project_id, "name": i.name, "queued_at": i.queued_at}
                         for i in t.items if ok(i.project_id)]
                if cur or items:
                    out.append({"server": t.key, "label": t.label, "current": cur, "items": items})
        return sorted(out, key=lambda x: x["label"])

    def cancel(self, *, actor: str = "kullanici") -> dict[str, Any]:
        """Sıradaki (henüz push edilmemiş) projeleri sıradan çıkarır; süren push/deploy etkilenmez."""
        allowed = access.visible_projects(self.svc.db)
        removed: list[str] = []
        with self._lock:
            for t in self._trains.values():
                keep = [i for i in t.items if allowed is not None and i.project_id not in allowed]
                removed += [i.name for i in t.items if i not in keep]
                t.items[:] = keep
        self._save()
        if removed:
            self.svc.audit.record("localrepo.deploy_queue_cancel", f"Deploy sırası iptal edildi ({len(removed)} proje)",
                                  actor_type="user", actor=actor, risk="B", details={"projeler": removed})
        self._changed(pushed=False)
        return {"ok": True, "removed": removed}

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout)

    def _changed(self, *, pushed: bool) -> None:
        self.svc.bus.publish("localrepo.queue", {"pushed": pushed})
