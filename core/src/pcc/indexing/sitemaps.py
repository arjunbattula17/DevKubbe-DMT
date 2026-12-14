# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sitemap Merkezi: sitenin kendi sitemap'leri ↔ Google/Bing/Yandex'te kayıtlı sitemap'ler karşılaştırması,
"yapılacaklar ve gereklilikler" listesi ve tek tıkla (önizlemeli) sitemap gönderimi.

Kurallar:
- Motorlardan sitemap ASLA silinmez (Google sitemaps.delete, Bing RemoveFeed, Yandex silme çağrısı yok). Motorda
  kayıtlı ama sitede bozuk/olmayan sitemap için yalnızca "motor konsolundan elle kaldırın" önerisi verilir.
- Gönderilecek sitemap'ler projenin kendi alan adlarındaki, sitede okunabilen (2xx + sitemap biçimi) KÖK
  sitemap'lerdir: robots.txt'teki `Sitemap:` satırları ve /sitemap.xml; bunlar yoksa okunabilen tüm kök sitemap'ler.
- Önizlemede listelenen satırlar gönderim koşusuna aynen yazılır; iş yalnızca onları gönderir.
"""

from __future__ import annotations

import contextlib
import json
import logging
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.context import resolve_actor
from pcc.gsc.client import GscAuthError, GscError
from pcc.i18n import tr_int
from pcc.indexing import model
from pcc.indexing.bing import BingError
from pcc.indexing.service import IndexingError
from pcc.indexing.yandex import YandexError, host_name
from pcc.sitemaps.service import retired_sitemap_urls
from pcc.timeutil import now_iso, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.indexing.sitemaps")

ENGINE_STALE_DAYS = 14      # motor sitemap'i bundan uzun süredir okumadıysa yeniden gönderilir
OWN_STALE_DAYS = 7          # PCC sitenin sitemap'lerini bundan uzun süredir okumadıysa "yeniden oku" önerilir
COUNT_GAP_RATIO = 0.2       # sitedeki ve motordaki adres sayısı farkı bu oranı ve COUNT_GAP_MIN'i aşarsa bildirilir
COUNT_GAP_MIN = 10
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
RUN_STATUS_TR = {"queued": "Sırada", "running": "Gönderiliyor", "done": "Bitti", "failed": "Hata"}
ITEM_STATUS_TR = {"pending": "Bekliyor", "submitted": "Gönderildi", "failed": "Hata", "skipped": "Gönderilmedi"}


def variant_key(url: str) -> str:
    """http/https ve www farkını yok sayan anahtar: aynı sitemap'in çift kaydını bulmak için."""
    p = urlsplit((url or "").strip())
    host = (p.hostname or "").lower().removeprefix("www.")
    return host + (p.path or "/") + (f"?{p.query}" if p.query else "")


def _host(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def age_days(value: Any) -> float | None:
    """Motorların farklı tarih biçimleri (ISO zaman, yalnız tarih, +03:00) → bugünden geriye gün."""
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        try:
            d = date.fromisoformat(text[:10])
        except ValueError:
            return None
        dt = datetime(d.year, d.month, d.day, tzinfo=UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return max(0.0, (utcnow() - dt).total_seconds() / 86400)


def _issues(errors_json: str | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        items = json.loads(errors_json or "[]")
    except ValueError:
        items = []
    errs = [i for i in items if isinstance(i, dict) and i.get("severity") == "error"]
    warns = [i for i in items if isinstance(i, dict) and i.get("severity") != "error"]
    return errs, warns


def _issue_text(i: dict[str, Any]) -> str:
    where = f" (satır {i['line']}, sütun {i.get('column') or '?'})" if i.get("line") else ""
    return f"{i.get('message_tr') or ''}{where}"


def _readable(row: dict[str, Any]) -> bool:
    return row.get("status") is not None and 200 <= int(row["status"]) < 300 and row.get("kind") in ("index", "urlset")


class SitemapCenter:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    @property
    def ix(self) -> Any:
        return self.svc.indexing

    # ==== veri toplama ========================================================================================
    def _own(self, project_id: int) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT s.id, s.url, s.parent_id, s.kind, s.source, s.fetched_at, s.status, s.url_count, s.errors_json,"
            " (SELECT p.url FROM sitemaps p WHERE p.id=s.parent_id) AS parent_url,"
            " (SELECT max(u.lastmod) FROM sitemap_urls u WHERE u.sitemap_id=s.id) AS lastmod,"
            " (SELECT count(*) FROM sitemaps c WHERE c.parent_id=s.id) AS children"
            " FROM sitemaps s WHERE s.project_id=? ORDER BY s.parent_id IS NOT NULL, s.url", (project_id,))
        hosts = self.ix._hosts(project_id)
        retired = retired_sitemap_urls(self.db, project_id)
        for r in rows:
            r["retired"] = r["url"] in retired   # artık robots.txt'te/motorda/dizinde yok: eski kayıt, sorun sayılmaz
            errs, warns = _issues(r.pop("errors_json"))
            r["error_count"], r["warning_count"] = len(errs), len(warns)
            r["issues"] = [_issue_text(i) for i in (errs + warns)[:5]]
            r["readable"] = _readable(r)
            r["own_host"] = not hosts or _host(r["url"]) in hosts
            if r["kind"] == "index":   # dizin sitemap'inin adres sayısı = çocuklarının toplamı
                r["url_count"] = int(self.db.scalar(
                    "SELECT coalesce(sum(url_count), 0) FROM sitemaps WHERE parent_id=?", (r["id"],)) or 0)
        return rows

    def _robots(self, project_id: int) -> dict[str, Any]:
        rows = self.db.query(
            "SELECT host, status, sitemaps_json, fetched_at FROM robots_snapshots WHERE id IN (SELECT max(id) FROM"
            " robots_snapshots WHERE project_id=? GROUP BY host)", (project_id,))
        urls: list[str] = []
        ok = False
        for r in rows:
            if r["status"] and 200 <= int(r["status"]) < 300:
                ok = True
            with contextlib.suppress(ValueError):
                urls += [str(u).strip() for u in json.loads(r["sitemaps_json"] or "[]") if str(u).strip()]
        return {"read": bool(rows), "ok": ok, "sitemaps": list(dict.fromkeys(urls)),
                "fetched_at": max((r["fetched_at"] for r in rows), default=None)}

    def _engine_rows(self, project_id: int) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {e: [] for e in model.ENGINES}
        for r in self.db.query("SELECT engine, path, type, last_submitted, last_downloaded, pending, errors, warnings,"
                               " url_count, fetched_at FROM engine_sitemaps WHERE project_id=? ORDER BY path",
                               (project_id,)):
            out[r["engine"]].append(r)
        return out

    def _engine_sites(self, project_id: int, engine: str) -> list[dict[str, Any]]:
        return self.db.query("SELECT site, credential_label, last_sync_at, last_error FROM engine_sites WHERE engine=?"
                             " AND project_id=? ORDER BY site", (engine, project_id))

    # ==== gereklilikler ======================================================================================
    def requirements(self, project_id: int) -> dict[str, dict[str, Any]]:
        """Motor başına: gönderim yapılabilir mi, yapılamıyorsa neden ve nasıl düzelir."""
        out: dict[str, dict[str, Any]] = {}
        g = self.ix.google
        prop = self.ix._property(project_id)
        google_sites = self._engine_sites(project_id, "google")
        if not g.connected():
            out["google"] = {"ok": False, "code": "google_not_connected", "site": prop,
                             "text_tr": "Google hesabı bağlı değil", "action": {"type": "connect", "engine": "google"}}
        elif not g.has_write_scope():
            out["google"] = {"ok": False, "code": "google_no_write_scope", "site": prop,
                             "text_tr": "Google girişi sitemap gönderme izni içermiyor; Google'a yazma izniyle yeniden"
                                        " bağlanın", "action": {"type": "connect", "engine": "google"}}
        elif not prop:
            out["google"] = {"ok": False, "code": "google_no_property", "site": None,
                             "text_tr": "Projeye bağlı Search Console mülkü yok (proje ayarlarından ekleyin)",
                             "action": None}
        else:
            out["google"] = {"ok": True, "code": "ok", "site": prop, "text_tr": None, "action": None}
        out["google"]["last_sync_at"] = max((s["last_sync_at"] or "" for s in google_sites), default=None) or None
        out["google"]["last_error"] = next((s["last_error"] for s in google_sites if s["last_error"]), None)

        labels = set(self.ix.bing_labels())
        bing_sites = [s for s in self._engine_sites(project_id, "bing") if s["credential_label"] in labels]
        if not labels:
            out["bing"] = {"ok": False, "code": "bing_no_key", "site": None, "text_tr": "Bing API anahtarı yok",
                           "action": {"type": "connect", "engine": "bing"}}
        elif not bing_sites:
            out["bing"] = {"ok": False, "code": "bing_no_site", "site": None,
                           "text_tr": "Bu site Bing hesaplarında doğrulanmış görünmüyor (Motorlardan eşitleyin; yine"
                                      " yoksa Bing Webmaster'da siteyi doğrulayın ya da doğru hesabın anahtarını"
                                      " ekleyin)",
                           "action": {"type": "sync", "engines": ["bing"]}}
        else:
            out["bing"] = {"ok": True, "code": "ok", "site": bing_sites[0]["site"], "text_tr": None, "action": None}
        out["bing"]["sites"] = [s["site"] for s in bing_sites]
        out["bing"]["last_sync_at"] = max((s["last_sync_at"] or "" for s in bing_sites), default=None) or None
        out["bing"]["last_error"] = next((s["last_error"] for s in bing_sites if s["last_error"]), None)

        y_sites = self._engine_sites(project_id, "yandex")
        if self.ix.yandex_meta() is None:
            out["yandex"] = {"ok": False, "code": "yandex_no_token", "site": None,
                             "text_tr": "Yandex belirteci girilmemiş",
                             "action": {"type": "connect", "engine": "yandex"}}
        elif not y_sites:
            out["yandex"] = {"ok": False, "code": "yandex_no_site", "site": None,
                             "text_tr": "Bu site Yandex'te doğrulanmış görünmüyor (Motorlardan eşitleyin)",
                             "action": {"type": "sync", "engines": ["yandex"]}}
        else:
            out["yandex"] = {"ok": True, "code": "ok", "site": y_sites[0]["site"], "text_tr": None, "action": None}
        out["yandex"]["sites"] = [s["site"] for s in y_sites]
        out["yandex"]["last_sync_at"] = max((s["last_sync_at"] or "" for s in y_sites), default=None) or None
        out["yandex"]["last_error"] = next((s["last_error"] for s in y_sites if s["last_error"]), None)
        for engine, req in out.items():
            req["engine"] = engine
            req["engine_tr"] = model.ENGINE_TR[engine]
        return out

    def _site_for(self, engine: str, sitemap_url: str, req: dict[str, Any]) -> str | None:
        """Sitemap'in gideceği motor sitesi (Bing/Yandex'te aynı alanın www'li/www'siz iki kaydı olabilir)."""
        if engine == "google":
            return req.get("site")
        sites = req.get("sites") or []
        u = urlsplit(sitemap_url)
        host = (u.hostname or "").lower()

        def site_host(s: str) -> str:
            return host_name(s) if engine == "yandex" else _host(s)

        def site_scheme(s: str) -> str:
            return s.split(":", 1)[0].lower()

        for s in sites:
            if site_host(s) == host and site_scheme(s) == u.scheme.lower():
                return s
        for s in sites:
            if site_host(s) == host:
                return s
        for s in sites:
            if site_host(s).removeprefix("www.") == host.removeprefix("www."):
                return s
        return sites[0] if sites else None

    # ==== gönderilecekler ======================================================================================
    def submit_candidates(self, project_id: int, own: list[dict[str, Any]] | None = None,
                          robots: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        own = own if own is not None else self._own(project_id)
        robots = robots if robots is not None else self._robots(project_id)
        # Boş urlset (ör. haber yokken sitemap-news.xml) gönderilmez: Google bunu hata sayar (15.10'da yaşandı).
        ok = [r for r in own if r["readable"] and r["own_host"] and not r.get("retired")
              and not (r["kind"] == "urlset" and r["url_count"] == 0)]
        robots_set = set(robots["sitemaps"])
        primary = [r for r in ok if r["url"] in robots_set or (r["parent_id"] is None and r["source"] == "known")]
        chosen = primary or [r for r in ok if r["parent_id"] is None]
        out = []
        for r in chosen:
            reason = "robots.txt'te listeli" if r["url"] in robots_set else (
                "Varsayılan /sitemap.xml" if r["source"] == "known" else "Sitede okunabilen kök sitemap")
            if r["error_count"]:
                reason += f" · sitede {r['error_count']} XML hatası var"
            out.append({"url": r["url"], "kind": r["kind"], "url_count": r["url_count"], "reason_tr": reason,
                        "error_count": r["error_count"]})
        return out

    def plan(self, project_ids: list[int] | None, engines: list[str] | None, *, force: bool = False,
             urls: list[str] | None = None) -> dict[str, Any]:
        engines = [e for e in (engines or list(model.ENGINES)) if e in model.ENGINES]
        if not engines:
            raise IndexingError("En az bir arama motoru seçin")
        projects = self.ix._projects(project_ids)
        if project_ids and not projects:
            raise IndexingError("Proje bulunamadı")
        only = set(urls or [])
        items: list[dict[str, Any]] = []
        blockers: list[dict[str, Any]] = []
        for p in projects:
            pid = p["id"]
            own = self._own(pid)
            robots = self._robots(pid)
            cands = [c for c in self.submit_candidates(pid, own, robots) if not only or c["url"] in only]
            reqs = self.requirements(pid)
            erows = self._engine_rows(pid)
            if not cands:
                blockers.append({"project_id": pid, "project_name": p["name"], "engine": None,
                                 "text_tr": "Sitede gönderilebilecek okunabilir sitemap bulunamadı"
                                 + ("" if own else " (sitemap'ler hiç okunmadı; önce 'Sitemap'leri yeniden oku')")})
                continue
            for engine in engines:
                req = reqs[engine]
                if not req["ok"]:
                    blockers.append({"project_id": pid, "project_name": p["name"], "engine": engine,
                                     "text_tr": req["text_tr"]})
                    continue
                registered = {r["path"]: r for r in erows[engine]}
                for c in cands:
                    site = self._site_for(engine, c["url"], req)
                    if not site:
                        continue
                    reg = registered.get(c["url"])
                    send, why = True, c["reason_tr"]
                    if reg is not None and not force:
                        stale = age_days(reg["last_downloaded"])
                        if reg["errors"]:
                            why = f"Motorda {reg['errors']} hata görünüyor; yeniden gönderilecek"
                        elif reg["pending"]:
                            send, why = False, "Zaten kayıtlı, motor işliyor"
                        elif stale is None and reg["last_downloaded"] is None and engine == "google":
                            send, why = False, "Zaten kayıtlı (henüz okunmadı)"
                        elif stale is not None and stale > ENGINE_STALE_DAYS:
                            why = f"Motor {int(stale)} gündür okumadı; yeniden gönderilecek"
                        else:
                            send, why = False, "Zaten kayıtlı ve hatasız"
                    elif reg is not None and force:
                        why = "Yeniden gönder (zorla)"
                    items.append({"project_id": pid, "project_name": p["name"], "engine": engine,
                                  "engine_tr": model.ENGINE_TR[engine], "site": site, "sitemap_url": c["url"],
                                  "will_send": send, "reason_tr": why})
        return {"items": items, "blockers": blockers, "engines": engines, "force": force,
                "send_count": sum(1 for i in items if i["will_send"]),
                "skip_count": sum(1 for i in items if not i["will_send"])}

    def start_submit(self, project_ids: list[int] | None, engines: list[str] | None, *, force: bool = False,
                     urls: list[str] | None = None, actor: str = "kullanici") -> dict[str, Any]:
        plan = self.plan(project_ids, engines, force=force, urls=urls)
        send = [i for i in plan["items"] if i["will_send"]]
        if not send:
            raise IndexingError("Gönderilecek sitemap yok (hepsi zaten kayıtlı ya da gereklilikler eksik)")
        project_id = project_ids[0] if project_ids and len(project_ids) == 1 else None
        now = now_iso()
        with self.db.tx() as c:
            run_id = int(c.execute(
                "INSERT INTO sitemap_submit_runs(project_id, engines_json, force, status, created_at, created_by,"
                " item_count, summary_json) VALUES (?, ?, ?, 'queued', ?, ?, ?, ?)",
                (project_id, json.dumps(plan["engines"]), 1 if force else 0, now, resolve_actor(actor), len(send),
                 json.dumps({"skipped": plan["skip_count"], "blockers": plan["blockers"]}, ensure_ascii=False)),
            ).lastrowid)
            c.executemany("INSERT OR IGNORE INTO sitemap_submit_items(run_id, project_id, engine, site, sitemap_url,"
                          " reason_tr) VALUES (?, ?, ?, ?, ?, ?)",
                          [(run_id, i["project_id"], i["engine"], i["site"], i["sitemap_url"], i["reason_tr"])
                           for i in send])
        job_id, _ = self.svc.queue.enqueue("indexing.sitemap_submit", payload={"run_id": run_id},
                                           project_id=project_id, dedupe_key=f"indexing.sitemap_submit:{run_id}",
                                           title_tr=f"Sitemap gönderimi ({len(send)} kayıt)")
        with self.db.tx() as c:
            c.execute("UPDATE sitemap_submit_runs SET job_id=? WHERE id=?", (job_id, run_id))
        self.svc.audit.record("indexing.sitemap_submit_start", f"Sitemap gönderimi başlatıldı ({len(send)} kayıt)",
                              actor_type="user", actor=actor, entity_type="sitemap_submit_run", entity_id=run_id,
                              project_id=project_id, risk="B",
                              details={"engines": plan["engines"], "force": force, "count": len(send)})
        return self.get_run(run_id)

    # ==== gönderim işi ========================================================================================
    def _set_item(self, item_id: int, status: str, message: str | None) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE sitemap_submit_items SET status=?, message=?, at=? WHERE id=?",
                      (status, (message or None) and str(message)[:500], now_iso(), item_id))

    def run_submit(self, run_id: int, ctx: JobContext | None = None) -> dict[str, Any]:
        run = self.db.one("SELECT * FROM sitemap_submit_runs WHERE id=?", (run_id,))
        if run is None:
            raise IndexingError("Sitemap gönderim kaydı bulunamadı")
        if run["status"] not in ("queued", "running"):
            return self.get_run(run_id)
        with self.db.tx() as c:
            c.execute("UPDATE sitemap_submit_runs SET status='running', started_at=? WHERE id=?", (now_iso(), run_id))
        items = self.db.query("SELECT * FROM sitemap_submit_items WHERE run_id=? AND status='pending' ORDER BY engine,"
                              " project_id, id", (run_id,))
        stopped: dict[str, str] = {}   # motor → durdurma nedeni (oturum/izin hatası: kalanlar denenmez)
        bing_keys: dict[str, str] | None = None
        done = 0
        for it in items:
            engine = it["engine"]
            if ctx is not None and ctx.cancelled():
                break
            if engine in stopped:
                self._set_item(it["id"], "skipped", stopped[engine])
                continue
            try:
                if engine == "google":
                    self.ix.gsc_client().submit_sitemap(it["site"], it["sitemap_url"])
                elif engine == "bing":
                    if bing_keys is None:
                        bing_keys = self.ix._bing_keys()
                    label = self.db.scalar("SELECT credential_label FROM engine_sites WHERE engine='bing' AND site=?",
                                           (it["site"],))
                    if not label or label not in bing_keys:
                        raise IndexingError("Bu Bing sitesi için anahtar bulunamadı (Motorlardan eşitleyin)")
                    with self.ix._bing(bing_keys[label]) as b:
                        b.submit_feed(it["site"], it["sitemap_url"])
                else:
                    with self.ix._yandex() as y:
                        y.add_sitemap(it["site"], it["sitemap_url"])
                self._set_item(it["id"], "submitted", None)
            except GscAuthError as exc:
                self._set_item(it["id"], "failed", f"Google: {exc}")
                stopped[engine] = f"Google oturum/izin hatası nedeniyle gönderilmedi: {exc}"
            except BingError as exc:
                self._set_item(it["id"], "failed", f"Bing: {exc}")
                if exc.auth or exc.quota:
                    stopped[engine] = f"Bing: {exc}"
            except YandexError as exc:
                if exc.code == "SITEMAP_ALREADY_ADDED":
                    self._set_item(it["id"], "submitted", "Yandex: zaten ekliydi")
                else:
                    self._set_item(it["id"], "failed", f"Yandex: {exc}")
                    if exc.auth or exc.quota:
                        stopped[engine] = f"Yandex: {exc}"
            except (GscError, IndexingError) as exc:
                self._set_item(it["id"], "failed", str(exc))
            done += 1
            if ctx is not None:
                ctx.progress(done / max(1, len(items)), f"{done}/{len(items)} sitemap gönderildi")
        with self.db.tx() as c:
            c.execute("UPDATE sitemap_submit_items SET status='skipped', message=coalesce(message, 'İptal edildi'),"
                      " at=? WHERE run_id=? AND status='pending'", (now_iso(), run_id))
        # Gönderimden sonra motorların listesi tazelenir (yeni kayıt, bekleyen durum).
        refreshed: dict[str, Any] = {}
        pids = sorted({it["project_id"] for it in items if it["project_id"]})
        engines_sent = sorted({it["engine"] for it in self.db.query(
            "SELECT engine FROM sitemap_submit_items WHERE run_id=? AND status='submitted'", (run_id,))})
        if pids and engines_sent:
            try:
                out = self.ix.sync_engines(pids, engines_sent)
                refreshed = {k: len(v.get("errors", [])) for k, v in out.items()}
            except Exception:
                log.warning("Gönderim sonrası motor eşitlemesi başarısız", exc_info=True)
                refreshed = {"error": True}
        counts = {r["status"]: r["n"] for r in self.db.query(
            "SELECT status, count(*) AS n FROM sitemap_submit_items WHERE run_id=? GROUP BY status", (run_id,))}
        summary = json.loads(run["summary_json"] or "{}")
        summary.update({"results": counts, "refresh_errors": refreshed})
        status = "failed" if counts.get("submitted", 0) == 0 and counts.get("failed", 0) else "done"
        with self.db.tx() as c:
            c.execute("UPDATE sitemap_submit_runs SET status=?, finished_at=?, summary_json=?, error_tr=? WHERE id=?",
                      (status, now_iso(), json.dumps(summary, ensure_ascii=False),
                       "; ".join(dict.fromkeys(stopped.values())) or None, run_id))
        sent = counts.get("submitted", 0)
        self.svc.audit.record("indexing.sitemap_submit", f"Sitemap gönderimi bitti: {sent} gönderildi,"
                              f" {counts.get('failed', 0)} hata", entity_type="sitemap_submit_run", entity_id=run_id,
                              project_id=run["project_id"], risk="B", result="ok" if status == "done" else "error",
                              details={"results": counts})
        self.svc.notifications.create(
            "indexing.sitemap_submit", f"Sitemap gönderimi: {tr_int(sent)} gönderildi",
            severity="warning" if counts.get("failed") else "info",
            body_tr=(f"{tr_int(counts.get('failed', 0))} sitemap gönderilemedi" if counts.get("failed") else None),
            project_id=run["project_id"], entity_type="sitemap_submit_run", entity_id=run_id)
        return self.get_run(run_id)

    def get_run(self, run_id: int) -> dict[str, Any]:
        run = self.db.one("SELECT r.*, p.name AS project_name FROM sitemap_submit_runs r LEFT JOIN projects p ON"
                          " p.id=r.project_id WHERE r.id=?", (run_id,))
        if run is None:
            raise IndexingError("Sitemap gönderim kaydı bulunamadı")
        return {**self._decorate_run(run), "items": self._items(run_id)}

    def _items(self, run_id: int) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT i.*, p.name AS project_name FROM sitemap_submit_items i LEFT JOIN projects p ON"
                             " p.id=i.project_id WHERE i.run_id=?"
                             " ORDER BY i.engine, p.name COLLATE TR, i.sitemap_url", (run_id,))
        for r in rows:
            r["status_tr"] = ITEM_STATUS_TR.get(r["status"], r["status"])
            r["engine_tr"] = model.ENGINE_TR.get(r["engine"], r["engine"])
        return rows

    @staticmethod
    def _decorate_run(r: dict[str, Any]) -> dict[str, Any]:
        r["engines"] = json.loads(r.pop("engines_json") or "[]")
        r["summary"] = json.loads(r.pop("summary_json") or "{}")
        r["status_tr"] = RUN_STATUS_TR.get(r["status"], r["status"])
        r["force"] = bool(r["force"])
        return r

    def list_runs(self, *, project_id: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
        where, params = "1=1", []
        if project_id:
            where = "(r.project_id=? OR EXISTS (SELECT 1 FROM sitemap_submit_items i WHERE i.run_id=r.id AND" \
                    " i.project_id=?))"
            params = [project_id, project_id]
        rows = self.db.query(
            "SELECT r.*, p.name AS project_name FROM sitemap_submit_runs r LEFT JOIN projects p ON p.id=r.project_id"  # noqa: S608
            f" WHERE {where} ORDER BY r.id DESC LIMIT ?", (*params, max(1, min(limit, 100))))
        out = []
        for r in rows:
            d = self._decorate_run(r)
            items = self._items(d["id"])
            d["items"] = [i for i in items if not project_id or i["project_id"] == project_id]
            out.append(d)
        return out

    # ==== karşılaştırma ve yapılacaklar ==========================================================================
    def comparison(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        own = self._own(project_id)
        robots = self._robots(project_id)
        erows = self._engine_rows(project_id)
        reqs = self.requirements(project_id)
        cands = {c["url"] for c in self.submit_candidates(project_id, own, robots)}
        rows: dict[str, dict[str, Any]] = {}

        def row(url: str) -> dict[str, Any]:
            if url not in rows:
                rows[url] = {"url": url, "key": variant_key(url), "on_site": None, "in_robots": False,
                             "submit_candidate": False, "engines": {e: None for e in model.ENGINES}}
            return rows[url]

        for r in own:
            row(r["url"])["on_site"] = r
        for u in robots["sitemaps"]:
            row(u)["in_robots"] = True
        for engine, items in erows.items():
            for r in items:
                stale = age_days(r["last_downloaded"])
                row(r["path"])["engines"][engine] = {**r, "pending": bool(r["pending"]),
                                                    "read_age_days": None if stale is None else round(stale, 1)}
        groups: dict[str, list[str]] = {}
        for url, r in rows.items():
            r["submit_candidate"] = url in cands
            groups.setdefault(r["key"], []).append(url)
        for r in rows.values():
            r["variants"] = [u for u in groups[r["key"]] if u != r["url"]]

        def order(r: dict[str, Any]) -> tuple[int, str]:
            o = r["on_site"]
            if o is None:
                return 3, r["url"]
            return (0 if o["parent_id"] is None else 1), (o.get("parent_url") or "") + r["url"]

        stats = {}
        for engine in model.ENGINES:
            s = self.db.one("SELECT date, in_index, excluded FROM engine_index_stats WHERE project_id=? AND engine=?"
                            " ORDER BY date DESC LIMIT 1", (project_id, engine))
            stats[engine] = s
        own_read = max((r["fetched_at"] or "" for r in own), default="") or None
        return {"project_id": project_id, "rows": sorted(rows.values(), key=order), "robots": robots,
                "requirements": reqs, "engine_stats": stats, "own_last_read_at": own_read,
                "actions": self.actions(project_id, own=own, robots=robots, erows=erows, reqs=reqs, rows=rows,
                                        cands=cands)}

    def actions(self, project_id: int, *, own: list[dict[str, Any]], robots: dict[str, Any],
                erows: dict[str, list[dict[str, Any]]], reqs: dict[str, dict[str, Any]],
                rows: dict[str, dict[str, Any]], cands: set[str]) -> list[dict[str, Any]]:
        acts: list[dict[str, Any]] = []

        def add(code: str, severity: str, title: str, *, detail: str | None = None, engine: str | None = None,
                url: str | None = None, action: dict[str, Any] | None = None) -> None:
            acts.append({"code": code, "severity": severity, "engine": engine,
                         "engine_tr": model.ENGINE_TR.get(engine or "", None), "sitemap_url": url, "title_tr": title,
                         "detail_tr": detail, "fix": "auto" if action and action["type"] in ("submit", "refresh",
                                                                                             "sync") else "manual",
                         "action": action})

        own_read = max((r["fetched_at"] or "" for r in own), default="") or None
        read_age = age_days(own_read)
        if not own:
            add("own_never_read", "high", "Sitenin sitemap'leri henüz okunmadı",
                detail="DevKubbe robots.txt ve sitemap'leri okumadan karşılaştırma yapılamaz.",
                action={"type": "refresh"})
        elif read_age is not None and read_age > OWN_STALE_DAYS:
            add("own_stale", "medium", f"Sitemap'ler {int(read_age)} gündür okunmadı",
                detail="Son durumu görmek için sitemap'leri yeniden okuyun.", action={"type": "refresh"})
        readable = [r for r in own if r["readable"] and r["own_host"] and not r.get("retired")]
        if own and not readable:
            add("no_sitemap", "critical", "Sitede okunabilen sitemap yok",
                detail="robots.txt'te ve /sitemap.xml adresinde geçerli bir sitemap bulunamadı. Sitemap'i site"
                       " reposunda oluşturun ya da düzeltin.")
        for r in own:
            if not r["own_host"] or r.get("retired"):
                continue
            if r["status"] is not None and not (200 <= int(r["status"]) < 300):
                where = ("robots.txt'te listeli" if rows.get(r["url"], {}).get("in_robots") else
                         "motorda kayıtlı" if r["source"] == "engine" else "başvurulan")
                add("site_broken", "high", "Sitemap sitede açılmıyor",
                    detail=f"{where} sitemap HTTP {r['status'] or 'hata'} döndü. Site reposunda düzeltin ya da"
                           " başvuruyu kaldırın.", url=r["url"])
            elif r["error_count"]:
                add("xml_errors", "high", f"Sitemap'te {r['error_count']} XML hatası",
                    detail="; ".join(r["issues"][:3]) + " — site reposunda düzeltin.", url=r["url"])
            elif r["warning_count"]:
                add("xml_warnings", "low", f"Sitemap'te {r['warning_count']} uyarı",
                    detail="; ".join(r["issues"][:3]), url=r["url"])
        if robots["read"] and robots["ok"] and not robots["sitemaps"]:
            add("robots_no_sitemap", "low", "robots.txt'te Sitemap: satırı yok",
                detail="Motorların sitemap'i kendiliğinden bulması için robots.txt'e 'Sitemap: <adres>' satırı"
                       " ekleyin (site reposunda).")
        elif robots["read"] and not robots["ok"]:
            add("robots_unreadable", "medium", "robots.txt okunamadı",
                detail="robots.txt alınamadı; motorlar siteyi taramayı durdurabilir.")
        for engine in model.ENGINES:
            req = reqs[engine]
            et = model.ENGINE_TR[engine]
            if not req["ok"]:
                sev = {"google_not_connected": "high", "google_no_write_scope": "high", "google_no_property": "medium",
                       "bing_no_key": "medium", "bing_no_site": "medium", "yandex_no_token": "info",
                       "yandex_no_site": "low"}.get(req["code"], "medium")
                add(f"req_{req['code']}", sev, f"{et}: {req['text_tr']}", engine=engine, action=req["action"])
                continue
            if not req.get("last_sync_at"):
                add("engine_never_synced", "medium", f"{et} sitemap listesi henüz eşitlenmedi", engine=engine,
                    action={"type": "sync", "engines": [engine]})
            elif req.get("last_error"):
                add("engine_sync_error", "medium", f"{et} eşitlemesi hata verdi", engine=engine,
                    detail=req["last_error"], action={"type": "sync", "engines": [engine]})
            registered = {r["path"]: r for r in erows[engine]}
            reg_keys: dict[str, list[str]] = {}
            for path in registered:
                reg_keys.setdefault(variant_key(path), []).append(path)
            for url in sorted(cands):
                if url in registered:
                    continue
                twin = [p for p in reg_keys.get(variant_key(url), []) if p != url]
                add("not_submitted", "high", f"{et}'a gönderilmemiş", engine=engine, url=url,
                    detail=(f"Motorda farklı yazımla kayıtlı: {', '.join(twin)}" if twin else None),
                    action={"type": "submit", "engines": [engine], "urls": [url], "force": False})
            for path, r in registered.items():
                site_row = rows.get(path, {}).get("on_site")
                if site_row is None or not site_row["readable"]:
                    add("engine_registered_broken", "medium", f"{et}'ta kayıtlı ama sitede yok/bozuk", engine=engine,
                        url=path, detail=f"Bu sitemap sitede {'okunamıyor' if site_row else 'bulunamadı'}."
                        f" {et} konsolundan elle kaldırmayı düşünün (DevKubbe motorlardan sitemap silmez)."
                        + (" Önce 'Sitemap'leri yeniden oku' ile doğrulayın." if site_row is None else ""))
                    continue
                if r["errors"]:
                    add("engine_errors", "high", f"{et} bu sitemap'te {r['errors']} hata bildiriyor", engine=engine,
                        url=path, detail=f"Ayrıntı için {et} konsoluna bakın; düzelttikten sonra yeniden gönderin.",
                        action={"type": "submit", "engines": [engine], "urls": [path], "force": True})
                elif r["warnings"]:
                    add("engine_warnings", "low", f"{et} bu sitemap'te {r['warnings']} uyarı bildiriyor",
                        engine=engine, url=path, detail=f"Ayrıntı için {et} konsoluna bakın.")
                stale = age_days(r["last_downloaded"])
                if stale is not None and stale > ENGINE_STALE_DAYS and not r["pending"]:
                    add("engine_stale", "medium", f"{et} {int(stale)} gündür okumadı", engine=engine, url=path,
                        action={"type": "submit", "engines": [engine], "urls": [path], "force": True})
                own_n, eng_n = site_row.get("url_count") or 0, r.get("url_count")
                if eng_n is not None and own_n and abs(own_n - eng_n) >= max(COUNT_GAP_MIN, own_n * COUNT_GAP_RATIO):
                    add("count_gap", "low", f"Adres sayısı farkı: sitede {own_n}, {et}'ta {eng_n}", engine=engine,
                        url=path, detail="Motor sitemap'in eski hâlini görmüş olabilir; yeniden göndermek tazeler.",
                        action={"type": "submit", "engines": [engine], "urls": [path], "force": True})
            for paths in reg_keys.values():
                if len(paths) > 1:
                    add("engine_duplicates", "medium", f"{et}'ta aynı sitemap {len(paths)} farklı yazımla kayıtlı",
                        engine=engine, url=paths[0],
                        detail=f"{', '.join(paths)} — http/https ya da www farkı. Doğru olanı bırakıp diğerlerini"
                               f" {et} konsolundan elle kaldırın.")
        acts.sort(key=lambda a: (SEVERITY_ORDER.get(a["severity"], 9), a["engine"] or "", a["sitemap_url"] or ""))
        return acts

    def overview(self) -> dict[str, Any]:
        out = []
        totals = {k: 0 for k in SEVERITY_ORDER}
        for p in self.ix._projects(None):
            c = self.comparison(p["id"])
            sev = {k: 0 for k in SEVERITY_ORDER}
            for a in c["actions"]:
                sev[a["severity"]] = sev.get(a["severity"], 0) + 1
                totals[a["severity"]] = totals.get(a["severity"], 0) + 1
            own_rows = [r["on_site"] for r in c["rows"] if r["on_site"] is not None]
            engines = {}
            for engine in model.ENGINES:
                req = c["requirements"][engine]
                regs = [r["engines"][engine] for r in c["rows"] if r["engines"][engine]]
                missing = sum(1 for a in c["actions"] if a["engine"] == engine and a["code"] == "not_submitted")
                errors = sum(1 for a in c["actions"] if a["engine"] == engine and a["code"] in (
                    "engine_errors", "engine_registered_broken"))
                if not req["ok"]:
                    state = "blocked"
                elif not req.get("last_sync_at"):
                    state = "not_synced"
                elif errors:
                    state = "error"
                elif missing:
                    state = "missing"
                else:
                    state = "ok"
                engines[engine] = {"state": state, "registered": len(regs), "missing": missing, "errors": errors,
                                   "reason_tr": req["text_tr"]}
            out.append({"project_id": p["id"], "project_name": p["name"],
                        "own_count": sum(1 for r in own_rows if r["readable"]),
                        "own_broken": sum(1 for r in own_rows if not r["readable"]),
                        "candidates": sum(1 for r in c["rows"] if r["submit_candidate"]),
                        "robots_has_sitemap": bool(c["robots"]["sitemaps"]), "own_last_read_at": c["own_last_read_at"],
                        "engines": engines, "actions": sev, "action_count": len(c["actions"])})
        return {"projects": out, "totals": totals}


def sitemap_submit_job(ctx: JobContext) -> dict[str, Any]:
    r = ctx.svc.sitemap_center.run_submit(int(ctx.payload["run_id"]), ctx)
    return {"run_id": r["id"], "status": r["status"], "results": r["summary"].get("results")}
