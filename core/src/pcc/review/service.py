# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Kuyruğu (Faz 64): tasarım/işlev bakımından incelenecek sayfalar.

Kaynaklar: tarama değişikliği (`change`, kendiliğinden — `sync_from_crawl`), kullanıcının eklediği sayfa (`manual`)
ve UI testi (`uitest`). Her kayıtta açık/koyu tema × mobil/tablet/masaüstü hücreleri bulunur; hücreyi kullanıcı ya da
Claude incelemesi ("Claude'a incelet", `ClaudeFix.start_inspect`) işaretler. Kimse bakmadıysa hücre "bekliyor"dur —
UI testinin otomatik sonucu ayrıca gösterilir ama hücreyi kendiliğinden "tamam" yapmaz (kural 6).

Aynı sayfanın yalnız bir açık kaydı olur: sayfa yeniden değişirse açık kayda "yeniden değişti" yazılır ve verilen
işaretler sıfırlanır (eski hâli geçmişte kalır); kapalı kayıt yeniden açılmaz, yeni kayıt açılır (`prev_item_id`).
Hiçbir kayıt silinmez (kural 2): kapatmak = "tamam" ya da "atlandı".

UI kapsamı (Faz 28, `pcc.uitest.coverage`) ile bağ: elle eklenen sayfa kapsamda "elle işaretlendi" olur; kuyrukta
"tamam" denen sayfa UI testi temiz ve güncelse kapsamda da onaylanır; UI Testleri'nde onaylanan sayfanın açık kaydı
kapanır.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlsplit

from pcc.context import resolve_actor
from pcc.crawl.blobstore import BlobStore
from pcc.crawl.diff import FIELD_TR, is_listing_note
from pcc.i18n import tr_int
from pcc.projects import ProjectNotFound
from pcc.review import model, templates
from pcc.rules.urls import normalize
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import iso, now_iso, tr_now

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.review")

_OPEN_SQL = "('bekliyor', 'inceleniyor', 'sorunlu')"


class ReviewError(ValueError):
    """Kullanıcıya gösterilecek Türkçe hata."""


class ReviewNotFound(ReviewError):
    pass


def change_fields(mode: str, kind: str, important: bool, fields: list[str], summary: str) -> list[str] | None:
    """Tarama değişikliği kuyruğa girer mi; girerse anlamlı alanları döner (yeni sayfada boş liste), girmezse None.
    removed/redirected hiçbir kipte girmez; yönlendirme (`final_url`) değişikliği de tasarım kontrolü değildir."""
    if mode == "kapali" or "final_url" in fields:
        return None
    if kind in ("new", "returned"):
        return []
    if kind != "changed" or mode == "yeni":
        return None
    # fields_json = alanlar + küçük değişiklikler; ana metindeki küçük oynama (özet "küçük değişiklik" der) sayılmaz.
    minor_text = "küçük değişiklik" in (summary or "")
    listing = is_listing_note(summary)   # benzer tur/yazı kartları döndü: başlıklar da küçük değişiklik
    real = [f for f in fields if f != "links" and not (f == "main_text" and minor_text)
            and not (f == "headings" and listing)]
    if mode == "tasarim":
        return real if set(real) & model.DESIGN_FIELDS else None
    return real if real and (important or "images" in real) else None


def fields_tr(fields: list[str]) -> str:
    return ", ".join(FIELD_TR.get(f, f) for f in fields)


def _today_start() -> str:
    now = tr_now()
    return iso(now.replace(hour=0, minute=0, second=0, microsecond=0))


class ReviewQueue:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        # Anlık görüntü kimliği → ana içerikteki bloklar (Faz 74). Anlık görüntünün HTML'i değişmez; önbellek güvenli.
        self._blocks_cache: dict[int, frozenset[str] | None] = {}

    # --- yardımcılar ---------------------------------------------------------------------------------
    def _project(self, project_id: int) -> dict[str, Any]:
        try:
            project = self.svc.projects.get(project_id)
        except ProjectNotFound as exc:
            raise ReviewNotFound("Proje bulunamadı") from exc
        if not can_see(self.db, project_id):
            raise ReviewNotFound("Proje bulunamadı")
        return project

    def _raw(self, item_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM review_items WHERE id=?", (item_id,))
        if row is None or not can_see(self.db, row["project_id"]):
            raise ReviewNotFound("Kuyruk kaydı bulunamadı")
        return row

    @staticmethod
    def _event(c: Any, item_id: int, kind: str, detail_tr: str, actor: str | None, at: str) -> None:
        c.execute("INSERT INTO review_item_events(item_id, at, kind, detail_tr, actor) VALUES (?, ?, ?, ?, ?)",
                  (item_id, at, kind, detail_tr, actor))

    def _publish(self, project_ids: set[int] | list[int]) -> None:
        self.svc.bus.publish("review.updated", {"project_ids": sorted({int(p) for p in project_ids})})

    @staticmethod
    def _cells(raw: str | None) -> dict[str, dict[str, Any]]:
        try:
            stored = json.loads(raw or "{}")
        except ValueError:
            stored = {}
        out: dict[str, dict[str, Any]] = {}
        for key in model.CELL_KEYS:
            cell = stored.get(key) if isinstance(stored, dict) else None
            if isinstance(cell, dict) and cell.get("state") in model.CELL_STATES:
                out[key] = {"state": cell["state"], "by": cell.get("by"), "at": cell.get("at"),
                            "source": cell.get("source") or "user", "note": cell.get("note")}
            else:
                out[key] = {"state": "bekliyor", "by": None, "at": None, "source": None, "note": None}
        return out

    @staticmethod
    def _path(url: str) -> str:
        parts = urlsplit(url)
        return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")

    def _row(self, r: dict[str, Any], *, runs: dict[int, dict[str, Any]], tests: dict[tuple[int, str], Any],
             names: dict[int, str]) -> dict[str, Any]:
        cells = self._cells(r.pop("cells_json"))
        fields = json.loads(r.pop("fields_json") or "[]")
        counts = {s: 0 for s in model.CELL_STATES}
        for cell in cells.values():
            counts[cell["state"]] += 1
        run = runs.get(r["claude_run_id"]) if r["claude_run_id"] else None
        test = tests.get((r["project_id"], r["url"]))
        if test is not None:
            since = r["last_change_at"] or r["created_at"]
            test = {**test, "fresh": test["at"] >= since}
        return {
            **r, "project_name": names.get(r["project_id"]), "path": self._path(r["url"]),
            "source_tr": model.SOURCE_TR.get(r["source"], r["source"]),
            "status_tr": model.STATUS_TR.get(r["status"], r["status"]), "open": r["status"] in model.OPEN_STATUSES,
            "fields": fields, "fields_tr": fields_tr(fields), "cells": cells, "cell_counts": counts,
            "claude_run": run, "uitest": test,
        }

    def _decorate(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not rows:
            return []
        run_ids = sorted({r["claude_run_id"] for r in rows if r["claude_run_id"]})
        runs: dict[int, dict[str, Any]] = {}
        if run_ids:
            marks = ",".join("?" * len(run_ids))
            for run in self.db.query(f"SELECT id, status, error_tr, created_at, finished_at FROM claude_fix_runs"  # noqa: S608
                                     f" WHERE id IN ({marks})", run_ids):
                runs[run["id"]] = run
        by_project: dict[int, set[str]] = {}
        for r in rows:
            by_project.setdefault(r["project_id"], set()).add(r["url"])
        tests: dict[tuple[int, str], Any] = {}
        for pid, urls in by_project.items():
            tests.update(self._latest_tests(pid, sorted(urls)))
        names = {p["id"]: p["name"] for p in self.db.query(
            f"SELECT id, name FROM projects WHERE id IN ({','.join('?' * len(by_project))})",  # noqa: S608
            list(by_project))}
        return [self._row(r, runs=runs, tests=tests, names=names) for r in rows]

    def _latest_tests(self, project_id: int, urls: list[str], *,
                      with_results: bool = False) -> dict[tuple[int, str], Any]:
        """Adres başına en son UI testi çalıştırmasının özeti (hücre hücre otomatik sonuç). Yatay mobil bileşimi
        hücre değildir; sayılarda vardır."""
        out: dict[tuple[int, str], Any] = {}
        for i in range(0, len(urls), 400):
            chunk = urls[i:i + 400]
            marks = ",".join("?" * len(chunk))
            rows = self.db.query(
                "SELECT r.id, r.run_id, r.url, r.device, r.theme, r.status, r.created_at, r.screenshot_hash,"  # noqa: S608
                " r.has_overflow, r.contrast_issues_json, r.console_errors_json, r.error_tr"
                " FROM ui_test_results r JOIN (SELECT url, max(run_id) AS run_id FROM ui_test_results"
                f" WHERE project_id=? AND url IN ({marks}) GROUP BY url) m ON m.url=r.url AND m.run_id=r.run_id"
                " WHERE r.project_id=? ORDER BY r.id", (project_id, *chunk, project_id))
            for r in rows:
                entry = out.setdefault((project_id, r["url"]), {"run_id": r["run_id"], "at": r["created_at"], "ok": 0,
                                                                "fail": 0, "error": 0, "cells": {}, "results": []})
                entry["at"] = max(entry["at"], r["created_at"])
                entry[r["status"]] = entry.get(r["status"], 0) + 1
                key = model.cell_key(r["theme"], r["device"])
                if key in model.CELL_KEYS:
                    entry["cells"][key] = r["status"]
                if with_results:
                    entry["results"].append({
                        "id": r["id"], "device": r["device"], "theme": r["theme"], "status": r["status"],
                        "has_screenshot": bool(r["screenshot_hash"]), "has_overflow": r["has_overflow"],
                        "contrast_issues": json.loads(r["contrast_issues_json"] or "[]"),
                        "console_errors": json.loads(r["console_errors_json"] or "[]"), "error_tr": r["error_tr"]})
        if not with_results:
            for entry in out.values():
                entry.pop("results", None)
        return out

    # --- ayarlar -------------------------------------------------------------------------------------
    def auto_mode(self, project_id: int) -> str:
        return str(self.db.scalar("SELECT auto_mode FROM review_settings WHERE project_id=?", (project_id,))
                   or model.DEFAULT_AUTO_MODE)

    def settings(self) -> dict[str, Any]:
        cond, args = project_filter("p.id", visible_projects(self.db), allow_null=False)
        rows = self.db.query(
            "SELECT p.id AS project_id, p.name AS project_name, s.auto_mode, s.updated_at, s.updated_by"  # noqa: S608
            " FROM projects p LEFT JOIN review_settings s ON s.project_id=p.id"
            f" WHERE p.status != 'archived'{' AND ' + cond if cond else ''} ORDER BY p.name COLLATE TR", args)
        for r in rows:
            r["auto_mode"] = r["auto_mode"] or model.DEFAULT_AUTO_MODE
        return {"projects": rows, "default": model.DEFAULT_AUTO_MODE,
                "modes": [{"key": k, "label": model.AUTO_MODE_TR[k]} for k in model.AUTO_MODES]}

    def set_auto_mode(self, project_id: int, mode: str, *, actor: str = "kullanici") -> dict[str, Any]:
        project = self._project(project_id)
        if mode not in model.AUTO_MODES:
            raise ReviewError("Geçersiz otomatik besleme kipi")
        before = self.auto_mode(project_id)
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            c.execute("INSERT INTO review_settings(project_id, auto_mode, updated_at, updated_by) VALUES (?, ?, ?, ?)"
                      " ON CONFLICT(project_id) DO UPDATE SET auto_mode=excluded.auto_mode,"
                      " updated_at=excluded.updated_at, updated_by=excluded.updated_by", (project_id, mode, now, who))
        self.svc.audit.record("review.settings", f"Kontrol kuyruğu ({project['name']}): otomatik besleme"
                              f" '{model.AUTO_MODE_TR[before]}' → '{model.AUTO_MODE_TR[mode]}'", actor_type="user",
                              actor=actor, project_id=project_id, details={"from": before, "to": mode})
        self._publish({project_id})
        return {"project_id": project_id, "auto_mode": mode}

    # --- besleme -------------------------------------------------------------------------------------
    def sync_from_crawl(self, project_id: int, run_id: int) -> dict[str, int]:
        """Tarama çalıştırmasının page_changes kayıtlarından kuyruğa ekler. Temel çizgi (ilk tarama) zaten 'new'
        üretmez (crawl/runner.py); yalnız iç bağlantı değişikliği kaydedilmez. Sayfa şu an yayında değilse eklenmez."""
        mode = self.auto_mode(project_id)
        counts = {"added": 0, "updated": 0, "reopened": 0}
        if mode == "kapali":
            return counts
        changes = self.db.query(
            "SELECT pc.id, pc.page_id, pc.kind, pc.fields_json, pc.important, pc.summary_tr, pc.detected_at, p.url,"
            " p.state FROM page_changes pc JOIN pages p ON p.id=pc.page_id WHERE pc.project_id=? AND pc.run_id=?"
            " ORDER BY pc.id", (project_id, run_id))
        picked: dict[str, tuple[dict[str, Any], list[str]]] = {}
        for ch in changes:
            if ch["state"] != "ok":
                continue
            try:
                fields = [str(f) for f in json.loads(ch["fields_json"] or "[]")]
            except ValueError:
                fields = []
            real = change_fields(mode, ch["kind"], bool(ch["important"]), fields, ch["summary_tr"] or "")
            if real is not None:
                picked[ch["url"]] = (ch, real)  # aynı çalıştırmada bir sayfa bir kez
        if not picked:
            return counts
        now = now_iso()
        with self.db.tx() as c:
            for url, (ch, real) in picked.items():
                reason = ch["summary_tr"] or ("Yeni sayfa bulundu" if ch["kind"] == "new" else "Sayfa değişti")
                outcome = self._upsert_change(c, project_id, ch["page_id"], url, kind=ch["kind"], fields=real,
                                              reason=reason, change_id=ch["id"], at=ch["detected_at"] or now, now=now)
                counts[outcome] += 1
        added = counts["added"] + counts["reopened"]
        if added or counts["updated"]:
            project = self.svc.projects.get(project_id)
            if added:
                self.svc.notifications.create(
                    "review.added", f"Kontrol kuyruğu: {project['name']} için {tr_int(added)} sayfa incelenmeyi"
                    " bekliyor", severity="info", project_id=project_id,
                    body_tr=f"{tr_int(counts['updated'])} açık kayıtta sayfa yeniden değişti" if counts["updated"]
                    else None, dedupe_key=f"review.added:{project_id}:{run_id}")
            self.svc.audit.record("review.sync", f"Kontrol kuyruğu ({project['name']}): {tr_int(added)} yeni,"
                                  f" {tr_int(counts['updated'])} yeniden değişen sayfa", actor_type="system",
                                  actor="tarama", project_id=project_id, details={**counts, "run_id": run_id})
            self._publish({project_id})
        return counts

    def _upsert_change(self, c: Any, project_id: int, page_id: int | None, url: str, *, kind: str,
                       fields: list[str], reason: str, change_id: int, at: str, now: str) -> str:
        row = self.db.one(f"SELECT * FROM review_items WHERE project_id=? AND url=? AND status IN {_OPEN_SQL}",  # noqa: S608
                          (project_id, url))
        if row is not None:
            merged = list(dict.fromkeys([*json.loads(row["fields_json"] or "[]"), *fields]))
            cells = self._cells(row["cells_json"])
            touched = [k for k, v in cells.items() if v["state"] != "bekliyor"]
            # Sayfa yeniden değişti: verilen işaretler artık bu sürüm için geçerli değil (geçmişte kalır).
            new_status = "bekliyor" if row["status"] == "sorunlu" else row["status"]
            c.execute("UPDATE review_items SET page_id=coalesce(?, page_id), change_kind=coalesce(change_kind, ?),"
                      " fields_json=?, change_id=?, change_count=change_count+1, last_change_at=?, reason_tr=?,"
                      " cells_json=?, status=?, updated_at=? WHERE id=?",
                      (page_id, kind, json.dumps(merged), change_id, at, reason,
                       json.dumps({} if touched else json.loads(row["cells_json"] or "{}")), new_status, now,
                       row["id"]))
            detail = f"Sayfa yeniden değişti: {reason}"
            if touched:
                detail += f" — {len(touched)} hücrenin işareti sıfırlandı"
            self._event(c, row["id"], "changed_again", detail, "tarama", now)
            return "updated"
        prev = self.db.scalar("SELECT max(id) FROM review_items WHERE project_id=? AND url=?", (project_id, url))
        cur = c.execute(
            "INSERT INTO review_items(project_id, page_id, url, source, reason_tr, change_kind, fields_json, change_id,"
            " change_count, last_change_at, status, prev_item_id, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 'change', ?, ?, ?, ?, 1, ?, 'bekliyor', ?, ?, 'tarama', ?, 'tarama')",
            (project_id, page_id, url, reason, kind, json.dumps(fields), change_id, at, prev, now, now))
        item_id = int(cur.lastrowid)
        self._event(c, item_id, "created", f"Taramada bulundu: {reason}"
                    + (f" (önceki kayıt #{prev} kapanmıştı)" if prev else ""), "tarama", now)
        return "reopened" if prev else "added"

    # --- elle ekleme ---------------------------------------------------------------------------------
    def _resolve_url(self, project: dict[str, Any], url: str) -> str:
        text = (url or "").strip()
        if not text:
            raise ReviewError("Adres gerekli")
        if len(text) > 2000:
            raise ReviewError("Adres en çok 2000 karakter olabilir")
        if text.startswith("/"):
            host = project.get("primary_domain") or next((h["host"] for h in project.get("hosts", [])), None)
            if not host:
                raise ReviewError("Projenin alan adı yok; tam adresi yazın (https://…)")
            text = urljoin(f"https://{host}/", text)
        elif "://" not in text:
            text = f"https://{text}"
        parts = urlsplit(text)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ReviewError("Adres 'https://alanadi.com/sayfa' biçiminde olmalı")
        hosts = {h["host"].lower() for h in project.get("hosts", [])}
        if project.get("primary_domain"):
            hosts.add(str(project["primary_domain"]).lower())
        host = parts.hostname.lower()
        if hosts and host not in hosts and host.removeprefix("www.") not in {h.removeprefix("www.") for h in hosts}:
            raise ReviewError("Bu adres projenin alan adlarından birinde değil")
        return normalize(text)

    def add(self, project_id: int | None = None, *, url: str | None = None, page_id: int | None = None,
            note: str | None = None, reason: str | None = None, source: str = "manual",
            actor: str = "kullanici") -> dict[str, Any]:
        """Sayfayı kuyruğa elle ekler (proje + adres ya da sayfa kimliği). Açık kaydı varsa yenisi açılmaz; nota ek
        yazılır ve mevcut kayıt döner (`created: false`)."""
        if source not in ("manual", "uitest"):
            raise ReviewError("Geçersiz kaynak")
        if note is not None and len(note) > model.NOTE_MAX:
            raise ReviewError(f"Not en çok {model.NOTE_MAX} karakter olabilir")
        if page_id is not None:
            page = self.db.one("SELECT id, project_id, url FROM pages WHERE id=?", (page_id,))
            if page is None or not can_see(self.db, page["project_id"]):
                raise ReviewNotFound("Sayfa bulunamadı")
            if project_id is not None and int(project_id) != int(page["project_id"]):
                raise ReviewError("Sayfa bu projeye ait değil")
            project_id = int(page["project_id"])
            project = self._project(project_id)
            full = page["url"]
        else:
            if project_id is None:
                raise ReviewError("Proje gerekli")
            project = self._project(project_id)
            full = self._resolve_url(project, url or "")
            page_id = self.db.scalar("SELECT id FROM pages WHERE project_id=? AND url=?", (project_id, full))
        who = resolve_actor(actor)
        now = now_iso()
        text = (note or "").strip() or None
        why = (reason or "").strip()[:300] or "Elle eklendi"
        existing = self.db.one(f"SELECT * FROM review_items WHERE project_id=? AND url=? AND status IN {_OPEN_SQL}",  # noqa: S608
                               (project_id, full))
        with self.db.tx() as c:
            if existing is not None:
                if text:
                    merged = f"{existing['note_tr']}\n{text}" if existing["note_tr"] else text
                    c.execute("UPDATE review_items SET note_tr=?, updated_at=?, updated_by=? WHERE id=?",
                              (merged[:model.NOTE_MAX], now, who, existing["id"]))
                self._event(c, existing["id"], "added_again", "Yeniden eklenmek istendi (kayıt zaten açık)"
                            + (f": {text}" if text else ""), who, now)
                item_id, created = int(existing["id"]), False
            else:
                prev = self.db.scalar("SELECT max(id) FROM review_items WHERE project_id=? AND url=?",
                                      (project_id, full))
                cur = c.execute(
                    "INSERT INTO review_items(project_id, page_id, url, source, reason_tr, note_tr, status,"
                    " prev_item_id,"
                    " created_at, created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, 'bekliyor', ?, ?, ?,"
                    " ?, ?)", (project_id, page_id, full, source, why, text, prev, now, who, now, who))
                item_id, created = int(cur.lastrowid), True
                self._event(c, item_id, "created", f"{model.SOURCE_TR[source]}: {why}", who, now)
        if created:
            # UI kapsamında da "elle işaretlendi": UI Testleri sayfası aynı sayfayı yeniden kontrol gerekli gösterir.
            try:
                self.svc.uicoverage.mark_manual(project_id, [full], "Kontrol kuyruğuna elle eklendi")
            except Exception:
                log.warning("UI kapsamı işaretlenemedi: %s", full, exc_info=True)
        self.svc.audit.record("review.add", f"Kontrol kuyruğuna eklendi ({project['name']}): {self._path(full)}"
                              + ("" if created else " — kayıt zaten açıktı"), actor_type="user", actor=actor,
                              project_id=project_id, entity_type="review_item", entity_id=item_id,
                              details={"url": full, "source": source, "created": created})
        self._publish({project_id})
        return {"item": self.get(item_id), "created": created}

    # --- okuma ---------------------------------------------------------------------------------------
    def _where(self, *, project_id: int | None, status: str | None, source: str | None,
               page_id: int | None = None, q: str | None = None) -> tuple[str, list[Any]]:
        cond, args = project_filter("i.project_id", visible_projects(self.db), allow_null=False)
        where: list[str] = [cond] if cond else []
        params: list[Any] = list(args)
        if project_id is not None:
            where.append("i.project_id=?")
            params.append(project_id)
        if page_id is not None:
            where.append("i.page_id=?")
            params.append(page_id)
        if status in (None, "", "acik"):
            where.append(f"i.status IN {_OPEN_SQL}")
        elif status == "kapali":
            where.append("i.status IN ('tamam', 'atlandi')")
        elif status in model.STATUSES:
            where.append("i.status=?")
            params.append(status)
        elif status != "tumu":
            raise ReviewError("Geçersiz durum süzgeci")
        if source:
            if source not in model.SOURCES:
                raise ReviewError("Geçersiz kaynak süzgeci")
            where.append("i.source=?")
            params.append(source)
        if q and q.strip():
            where.append("i.url LIKE ?")
            params.append(f"%{q.strip()[:200]}%")
        return (" WHERE " + " AND ".join(where)) if where else "", params

    def list(self, *, project_id: int | None = None, status: str | None = None, source: str | None = None,
             page_id: int | None = None, q: str | None = None, limit: int = 500, offset: int = 0) -> dict[str, Any]:
        """Süzülmüş kayıtlar; projeye göre sıralı (arayüz gruplar). `status`: tek durum, 'acik' (varsayılan),
        'kapali' ya da 'tumu'."""
        sql_where, params = self._where(project_id=project_id, status=status, source=source, page_id=page_id, q=q)
        limit = max(1, min(int(limit), model.LIST_MAX))
        offset = max(0, int(offset))
        total = int(self.db.scalar(f"SELECT count(*) FROM review_items i{sql_where}", params) or 0)  # noqa: S608
        rows = self.db.query(
            "SELECT i.* FROM review_items i JOIN projects p ON p.id=i.project_id"  # noqa: S608
            f"{sql_where} ORDER BY p.name COLLATE TR, CASE i.status WHEN 'sorunlu' THEN 0 WHEN 'inceleniyor' THEN 1"
            " WHEN 'bekliyor' THEN 2 ELSE 3 END, coalesce(i.last_change_at, i.created_at) DESC, i.id DESC"
            " LIMIT ? OFFSET ?", [*params, limit, offset])
        items = self._decorate(rows)
        # Şablon grupları (Faz 74) süzgeçten bağımsız hesaplanır: grubun tamamlanması tüm açık kayıtlarına bakar.
        groups = self.templates({int(r["project_id"]) for r in items if r["open"]})
        member: dict[int, dict[str, Any]] = {}
        for g in groups:
            member.update(g["items"])
        for it in items:
            it["template"] = member.get(int(it["id"]))
        summaries = [{k: v for k, v in g.items() if k != "items"} for g in groups]
        return {"items": items, "total": total, "limit": limit, "offset": offset, "templates": summaries}

    def get(self, item_id: int) -> dict[str, Any]:
        row = self._raw(item_id)
        item = self._decorate([dict(row)])[0]
        detail = self._latest_tests(row["project_id"], [row["url"]], with_results=True).get(
            (row["project_id"], row["url"]))
        if detail is not None:
            since = row["last_change_at"] or row["created_at"]
            item["uitest"] = {**detail, "fresh": detail["at"] >= since}
        item["events"] = self.db.query("SELECT id, at, kind, detail_tr, actor FROM review_item_events WHERE item_id=?"
                                       " ORDER BY at DESC, id DESC LIMIT 100", (item_id,))
        item["history"] = self.db.query(
            "SELECT id, status, created_at, closed_at, closed_by, reason_tr FROM review_items WHERE project_id=? AND"
            " url=? AND id != ? ORDER BY id DESC LIMIT 20", (row["project_id"], row["url"], item_id))
        if row["claude_run_id"]:
            run = self.db.one("SELECT id, status, result_tr, error_tr, created_at, started_at, finished_at, agent_name,"
                              " started_by FROM claude_fix_runs WHERE id=?", (row["claude_run_id"],))
            item["claude_run"] = run
        return item

    def summary(self) -> dict[str, Any]:
        cond, args = project_filter("project_id", visible_projects(self.db), allow_null=False)
        where = f" AND {cond}" if cond else ""
        today = _today_start()
        counts = self.db.one(
            f"SELECT coalesce(sum(status IN {_OPEN_SQL}), 0) AS open,"  # noqa: S608
            " coalesce(sum(status='bekliyor'), 0) AS bekliyor, coalesce(sum(status='inceleniyor'), 0) AS inceleniyor,"
            " coalesce(sum(status='sorunlu'), 0) AS sorunlu,"
            " coalesce(sum(created_at >= ?), 0) AS today,"
            " coalesce(sum(closed_at >= ?), 0) AS closed_today"
            f" FROM review_items WHERE 1=1{where}", [today, today, *args]) or {}
        in_claude = int(self.db.scalar(
            f"SELECT count(*) FROM review_items i JOIN claude_fix_runs r ON r.id=i.claude_run_id"  # noqa: S608
            f" WHERE i.status IN {_OPEN_SQL} AND r.status IN ('kuyrukta', 'calisiyor')"
            f"{' AND ' + cond.replace('project_id', 'i.project_id') if cond else ''}", args) or 0)
        projects = self.db.query(
            "SELECT i.project_id, p.name AS project_name, count(*) AS open,"  # noqa: S608
            " coalesce(sum(i.status='sorunlu'), 0) AS sorunlu FROM review_items i JOIN projects p ON p.id=i.project_id"
            f" WHERE i.status IN {_OPEN_SQL}{' AND ' + cond.replace('project_id', 'i.project_id') if cond else ''}"
            " GROUP BY i.project_id ORDER BY p.name COLLATE TR", args)
        return {**{k: int(v) for k, v in counts.items()}, "in_claude": in_claude, "projects": projects,
                "statuses": [{"key": k, "label": model.STATUS_TR[k]} for k in model.STATUSES],
                "sources": [{"key": k, "label": model.SOURCE_TR[k]} for k in model.SOURCES]}

    def count(self) -> dict[str, int]:
        """Sol menü rozeti için hafif sayaç: açık ve sorunlu kayıt sayısı."""
        cond, args = project_filter("project_id", visible_projects(self.db), allow_null=False)
        row = self.db.one(
            f"SELECT count(*) AS open, coalesce(sum(status='sorunlu'), 0) AS sorunlu FROM review_items"  # noqa: S608
            f" WHERE status IN {_OPEN_SQL}{' AND ' + cond if cond else ''}", args) or {}
        return {"open": int(row.get("open") or 0), "sorunlu": int(row.get("sorunlu") or 0)}

    # --- şablon grupları (Faz 74) ----------------------------------------------------------------------
    def _page_info(self, project_id: int, urls: list[str]) -> dict[str, tuple[frozenset[str] | None, int]]:
        """Adres → (ana içerikteki bloklar, kelime sayısı) güncel anlık görüntüden. HTML'i saklanmayan ya da
        hiç taranmamış sayfanın blokları None'dır: içeriği okunmadan gruptakilerle aynı sayılmaz (kural 6)."""
        out: dict[str, tuple[frozenset[str] | None, int]] = {}
        store = BlobStore(self.svc.paths.blobs)
        for i in range(0, len(urls), 400):
            chunk = urls[i:i + 400]
            marks = ",".join("?" * len(chunk))
            rows = self.db.query(
                "SELECT p.url, s.id AS snap_id, s.html_blob, s.fields_json FROM pages p"  # noqa: S608
                " LEFT JOIN page_snapshots s ON s.id=p.current_snapshot_id"
                f" WHERE p.project_id=? AND p.url IN ({marks})",
                (project_id, *chunk))
            for r in rows:
                try:
                    words = int((json.loads(r["fields_json"] or "{}") or {}).get("word_count") or 0)
                except (ValueError, TypeError, AttributeError):
                    words = 0
                blocks: frozenset[str] | None = None
                snap = r["snap_id"]
                if snap is not None and r["html_blob"]:
                    if snap not in self._blocks_cache:
                        html = store.get_text("html", r["html_blob"])
                        if len(self._blocks_cache) > 20000:
                            self._blocks_cache.clear()
                        self._blocks_cache[snap] = templates.blocks_of(html) if html is not None else None
                    blocks = self._blocks_cache[snap]
                out[r["url"]] = (blocks, words)
        return out

    def _template_groups(self, project_id: int) -> list[dict[str, Any]]:
        """Projedeki şablon grupları: aynı klasörde en az `GROUP_MIN` açık kayıt. Bu turda (grubun en eski açık
        kaydından sonra) "tamam" kapanan kayıtlar da gruba girer: kapatılan temsilci, türünün kontrolüdür."""
        open_rows = self.db.query(f"SELECT * FROM review_items WHERE project_id=? AND status IN {_OPEN_SQL}"  # noqa: S608
                                  " ORDER BY id", (project_id,))
        by_key: dict[str, list[dict[str, Any]]] = {}
        for r in open_rows:
            key = templates.template_key(r["url"])
            if key is not None:
                by_key.setdefault(key, []).append(r)
        if not by_key:
            return []
        open_urls = {r["url"] for r in open_rows}
        starts = {k: min(r["created_at"] for r in rows) for k, rows in by_key.items()}
        done: dict[str, list[dict[str, Any]]] = {}
        for r in self.db.query("SELECT * FROM review_items WHERE project_id=? AND status='tamam' AND closed_at>=?"
                               " ORDER BY id", (project_id, min(starts.values()))):
            key = templates.template_key(r["url"])
            if key in by_key and r["url"] not in open_urls and r["closed_at"] >= starts[key]:
                done.setdefault(key, []).append(r)
        # Eşik açık + bu turda kapananlarla sayılır: grup kısmen tamamlanınca kalan kayıtlar gruptan düşmez.
        return [self._build_group(project_id, key, rows, done.get(key, [])) for key, rows in sorted(by_key.items())
                if len(rows) + len(done.get(key, [])) >= templates.GROUP_MIN]

    def _build_group(self, project_id: int, key: str, open_rows: list[dict[str, Any]],
                     done_rows: list[dict[str, Any]]) -> dict[str, Any]:
        info = self._page_info(project_id, [r["url"] for r in [*open_rows, *done_rows]])
        tests = self._latest_tests(project_id, [r["url"] for r in open_rows])
        entries: list[dict[str, Any]] = []
        for r in [*open_rows, *done_rows]:
            blocks, words = info.get(r["url"], (None, 0))
            states = [c["state"] for c in self._cells(r["cells_json"]).values()]
            entries.append({
                "row": r, "id": int(r["id"]), "path": self._path(r["url"]), "open": r["status"] in model.OPEN_STATUSES,
                "variant": templates.variant_key(blocks) if blocks is not None else f"?{r['id']}",
                "variant_tr": templates.variant_label(blocks), "words": words,
                "marked": sum(s != "bekliyor" for s in states),
                "checked": r["status"] == "tamam" or all(s == "tamam" for s in states),
                "problem": r["status"] == "sorunlu" or "sorun" in states,
            })
        variants: dict[str, list[dict[str, Any]]] = {}
        for e in entries:
            variants.setdefault(e["variant"], []).append(e)
        out_variants: list[dict[str, Any]] = []
        reps: dict[str, dict[str, Any]] = {}
        for vkey, members in variants.items():
            # Temsilci: sorun işaretlenmiş sayfa (bilinen sorun gizlenmez), yoksa kontrol edilmiş olan, yoksa en çok
            # işaretlenen, sonra en uzun içerikli (en zor) sayfa.
            rep = sorted(members, key=lambda e: (not e["problem"], not e["checked"], -e["marked"], -e["words"],
                                                 e["id"]))[0]
            reps[vkey] = rep
            state = "problem" if rep["problem"] else "checked" if rep["checked"] else "waiting"
            out_variants.append({"key": vkey, "label_tr": rep["variant_tr"], "count": len(members),
                                 "open": sum(e["open"] for e in members), "rep_id": rep["id"], "rep_path": rep["path"],
                                 "rep_open": rep["open"], "rep_state": state})
        items: dict[int, dict[str, Any]] = {}
        ready: list[int] = []
        inspect_ids: list[int] = []
        uitest_ids: list[int] = []
        for e in entries:
            if not e["open"]:
                continue
            rep = reps[e["variant"]]
            is_rep = rep["id"] == e["id"]
            text: str | None = None
            if is_rep:
                if e["problem"]:
                    text = "Temsilcide sorun işaretlendi; düzeltilip yeniden kontrol edilmeli"
                elif e["checked"]:
                    ready.append(e["id"])
                else:
                    text = "Temsilci: bu sayfayı 6 bileşimde kontrol edin (ya da Claude'a incelettirin)"
                    inspect_ids.append(e["id"])
            elif e["problem"]:
                text = "Bu sayfada sorun işaretlendi"
            elif e["checked"]:
                ready.append(e["id"])   # kendisi 6 bileşimde tamam işaretlendi
            else:
                test = tests.get((project_id, e["row"]["url"]))
                since = e["row"]["last_change_at"] or e["row"]["created_at"]
                if test is None or not (test.get("ok") or test.get("fail") or test.get("error")):
                    text = "UI testi yapılmadı"
                    uitest_ids.append(e["id"])
                elif test["at"] < since:
                    text = "UI testi sayfanın son değişikliğinden eski"
                    uitest_ids.append(e["id"])
                elif test.get("fail") or test.get("error"):
                    text = (f"UI testi sorun buldu ({tr_int(int(test.get('fail') or 0))} sorunlu,"
                            f" {tr_int(int(test.get('error') or 0))} açılamadı)")
                elif rep["problem"]:
                    text = f"Temsilci #{rep['id']} ({rep['path']}) sorunlu"
                elif not rep["checked"]:
                    text = f"Temsilci #{rep['id']} ({rep['path']}) henüz kontrol edilmedi"
                else:
                    ready.append(e["id"])
            items[e["id"]] = {"key": key, "variant": e["variant"], "variant_tr": e["variant_tr"],
                              "representative": is_rep, "ready": e["id"] in ready, "text_tr": text}
        return {"project_id": project_id, "key": key, "open": len(open_rows), "done": len(done_rows),
                "variants": sorted(out_variants, key=lambda v: (-v["count"], v["label_tr"])), "items": items,
                "ready_ids": ready, "inspect_ids": inspect_ids, "uitest_ids": uitest_ids,
                "open_ids": [int(r["id"]) for r in open_rows]}

    def templates(self, project_ids: set[int]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for pid in sorted(project_ids):
            if can_see(self.db, pid):
                out.extend(self._template_groups(pid))
        return out

    def complete_template(self, project_id: int, key: str, *, confirm: bool = False,
                          actor: str = "kullanici") -> dict[str, Any]:
        """"Grubu tamamla": temsilcisi kontrol edilmiş ve kendi UI testi temiz/güncel olan kayıtlar ile 6 bileşimi
        tamam işaretlenmiş temsilciler "tamam" kapanır. `confirm=False` yalnız ne olacağını döner (önizleme).
        Kendiliğinden kapanma yoktur: kullanıcı onaylar (kural 6 / Faz 64)."""
        project = self._project(project_id)
        group = next((g for g in self._template_groups(project_id) if g["key"] == key), None)
        if group is None:
            raise ReviewNotFound("Şablon grubu bulunamadı (açık kayıt sayısı azalmış olabilir; listeyi yenileyin)")
        paths = {e_id: info for e_id, info in group["items"].items()}
        rows_by_id = {int(r["id"]): r for r in self.db.query(
            f"SELECT * FROM review_items WHERE id IN ({','.join('?' * len(group['open_ids']))})",  # noqa: S608
            group["open_ids"])}
        ready = [{"id": i, "path": self._path(rows_by_id[i]["url"])} for i in group["ready_ids"][:model.BULK_MAX]]
        blocked = [{"id": i, "path": self._path(rows_by_id[i]["url"]), "text_tr": info["text_tr"]}
                   for i, info in paths.items() if not info["ready"] and info["text_tr"]]
        if not confirm:
            return {"key": key, "ready": ready, "blocked": blocked, "closed": []}
        if not ready:
            raise ReviewError("Bu grupta kapatılabilecek kayıt yok")
        rep_of = {v["key"]: v for v in group["variants"]}
        who = resolve_actor(actor)
        now = now_iso()
        closed: list[int] = []
        with self.db.tx() as c:
            for entry in ready:
                info = paths[entry["id"]]
                if info["representative"]:
                    note = f"Şablon grubu {key}: temsilci ({info['variant_tr']}) 6 bileşimde kontrol edildi"
                else:
                    rep = rep_of[info["variant"]]
                    if rep["rep_id"] == entry["id"] or rep["rep_state"] != "checked":
                        note = f"Şablon grubu {key}: sayfa 6 bileşimde kontrol edildi"
                    else:
                        note = (f"Şablon grubu {key}: #{rep['rep_id']} temsilcisiyle aynı içerik türü"
                                f" ({info['variant_tr']}); UI testi temiz")
                if self._set_status_tx(c, rows_by_id[entry["id"]], "tamam", who, now, note):
                    closed.append(entry["id"])
        coverage = sum(1 for i in closed if self._approve_coverage(rows_by_id[i]) == "UI kapsamında da onaylandı")
        self.svc.audit.record("review.template", f"Kontrol kuyruğu ({project['name']}): şablon grubu {key} —"
                              f" {tr_int(len(closed))} kayıt tamam, {tr_int(len(blocked))} kayıt açık kaldı",
                              actor_type="user", actor=actor, project_id=project_id,
                              details={"key": key, "closed": closed, "blocked": [b["id"] for b in blocked],
                                       "coverage_approved": coverage})
        self._publish({project_id})
        return {"key": key, "ready": ready, "blocked": blocked, "closed": closed, "coverage_approved": coverage}

    # --- durum / hücre / not -------------------------------------------------------------------------
    def _set_status_tx(self, c: Any, row: dict[str, Any], status: str, who: str | None, now: str,
                       note: str | None = None) -> bool:
        if status == row["status"]:
            return False
        if status in model.OPEN_STATUSES and row["status"] in model.CLOSED_STATUSES:
            clash = self.db.scalar(f"SELECT id FROM review_items WHERE project_id=? AND url=? AND id != ? AND status IN"  # noqa: S608
                                   f" {_OPEN_SQL}", (row["project_id"], row["url"], row["id"]))
            if clash:
                raise ReviewError(f"Bu sayfanın açık bir kaydı zaten var (#{clash})")
        closing = status in model.CLOSED_STATUSES
        c.execute("UPDATE review_items SET status=?, updated_at=?, updated_by=?, closed_at=?, closed_by=? WHERE id=?",
                  (status, now, who, now if closing else None, who if closing else None, row["id"]))
        detail = f"{model.STATUS_TR[row['status']]} → {model.STATUS_TR[status]}" + (f": {note}" if note else "")
        self._event(c, row["id"], "status", detail, who, now)
        return True

    def set_status(self, item_id: int, status: str, *, note: str | None = None,
                   actor: str = "kullanici") -> dict[str, Any]:
        row = self._raw(item_id)
        if status not in model.STATUSES:
            raise ReviewError("Geçersiz durum")
        if note is not None and len(note) > model.NOTE_MAX:
            raise ReviewError(f"Not en çok {model.NOTE_MAX} karakter olabilir")
        who = resolve_actor(actor)
        now = now_iso()
        text = (note or "").strip() or None
        with self.db.tx() as c:
            changed = self._set_status_tx(c, row, status, who, now, text)
            if text:
                merged = f"{row['note_tr']}\n{text}" if row["note_tr"] else text
                c.execute("UPDATE review_items SET note_tr=? WHERE id=?", (merged[:model.NOTE_MAX], item_id))
        coverage = self._approve_coverage(row) if changed and status == "tamam" else None
        if changed:
            self.svc.audit.record("review.status", f"Kontrol kuyruğu #{item_id} ({self._path(row['url'])}):"
                                  f" {model.STATUS_TR[row['status']]} → {model.STATUS_TR[status]}", actor_type="user",
                                  actor=actor, project_id=row["project_id"], entity_type="review_item",
                                  entity_id=item_id, details={"from": row["status"], "to": status,
                                                              "coverage": coverage})
            self._publish({row["project_id"]})
        item = self.get(item_id)
        item["coverage_tr"] = coverage
        return item

    def _approve_coverage(self, row: dict[str, Any]) -> str | None:
        """Kuyrukta "tamam" denen sayfa UI kapsamında da onaylanır — yalnız son UI testi temiz ve güncelse.
        Dönüş: kullanıcıya gösterilecek kısa açıklama."""
        cov = self.db.one("SELECT tested_at, auto_status, stale_since, approved_at FROM ui_coverage WHERE project_id=?"
                          " AND url=? AND in_scope=1", (row["project_id"], row["url"]))
        if cov is None or cov["tested_at"] is None:
            return "UI testi yapılmadığı için UI kapsamında onaylanmadı"
        if cov["stale_since"]:
            return "UI testi sayfanın son hâlinden eski; UI kapsamında onaylanmadı"
        if cov["auto_status"] in ("fail", "error"):
            return "UI testi sorun bulduğu için UI kapsamında onaylanmadı (UI Testleri'nden notla onaylayın)"
        if cov["approved_at"]:
            return "UI kapsamında zaten onaylı"
        try:
            self.svc.uicoverage.approve(row["project_id"], [row["url"]], "Kontrol kuyruğunda tamam işaretlendi")
        except Exception as exc:
            return f"UI kapsamında onaylanamadı: {exc}"
        return "UI kapsamında da onaylandı"

    def set_cells(self, item_id: int, cells: dict[str, str], *, actor: str = "kullanici") -> dict[str, Any]:
        row = self._raw(item_id)
        if not cells:
            raise ReviewError("İşaretlenecek hücre yok")
        bad = [k for k, v in cells.items() if k not in model.CELL_KEYS or v not in model.CELL_STATES]
        if bad:
            raise ReviewError("Geçersiz hücre: " + ", ".join(bad[:6]))
        who = resolve_actor(actor)
        now = now_iso()
        current = self._cells(row["cells_json"])
        changed: list[str] = []
        for key, state in cells.items():
            if current[key]["state"] == state and current[key]["source"] == "user":
                continue
            current[key] = ({"state": "bekliyor", "by": None, "at": None, "source": None, "note": None}
                            if state == "bekliyor" else {"state": state, "by": who, "at": now, "source": "user",
                                                         "note": None})
            changed.append(f"{model.cell_label(key)}: {model.CELL_STATE_TR[state]}")
        if not changed:
            return self.get(item_id)
        stored = {k: v for k, v in current.items() if v["state"] != "bekliyor"}
        status = row["status"]
        if status in model.OPEN_STATUSES:
            if any(v["state"] == "sorun" for v in current.values()):
                status = "sorunlu"
            elif status == "bekliyor" or (status == "sorunlu" and not any(v["state"] == "sorun"
                                                                          for v in current.values())):
                status = "inceleniyor"
        with self.db.tx() as c:
            c.execute("UPDATE review_items SET cells_json=?, updated_at=?, updated_by=? WHERE id=?",
                      (json.dumps(stored, ensure_ascii=False), now, who, item_id))
            self._event(c, item_id, "cell", "; ".join(changed), who, now)
            self._set_status_tx(c, row, status, who, now)
        self.svc.audit.record("review.cells", f"Kontrol kuyruğu #{item_id}: {'; '.join(changed)}", actor_type="user",
                              actor=actor, project_id=row["project_id"], entity_type="review_item", entity_id=item_id,
                              details={"cells": cells})
        self._publish({row["project_id"]})
        return self.get(item_id)

    def set_note(self, item_id: int, note: str | None, *, actor: str = "kullanici") -> dict[str, Any]:
        row = self._raw(item_id)
        if note is not None and len(note) > model.NOTE_MAX:
            raise ReviewError(f"Not en çok {model.NOTE_MAX} karakter olabilir")
        text = (note or "").strip() or None
        if text == row["note_tr"]:
            return self.get(item_id)
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            c.execute("UPDATE review_items SET note_tr=?, updated_at=?, updated_by=? WHERE id=?",
                      (text, now, who, item_id))
            self._event(c, item_id, "note", "Not güncellendi" if text else "Not silindi", who, now)
        self.svc.audit.record("review.note", f"Kontrol kuyruğu #{item_id}: not güncellendi", actor_type="user",
                              actor=actor, project_id=row["project_id"], entity_type="review_item", entity_id=item_id)
        self._publish({row["project_id"]})
        return self.get(item_id)

    # --- toplu ---------------------------------------------------------------------------------------
    def _rows(self, item_ids: list[int]) -> list[dict[str, Any]]:
        ids = list(dict.fromkeys(int(i) for i in item_ids))
        if not ids:
            raise ReviewError("Kayıt seçilmedi")
        if len(ids) > model.BULK_MAX:
            raise ReviewError(f"Tek seferde en çok {model.BULK_MAX} kayıt")
        rows = self.db.query(f"SELECT * FROM review_items WHERE id IN ({','.join('?' * len(ids))})", ids)  # noqa: S608
        return [r for r in rows if can_see(self.db, r["project_id"])]

    def bulk_status(self, item_ids: list[int], status: str, *, note: str | None = None,
                    actor: str = "kullanici") -> dict[str, Any]:
        if status not in ("atlandi", "tamam", "bekliyor"):
            raise ReviewError("Toplu işlemde yalnız atla, tamam ya da yeniden beklet seçilebilir")
        rows = self._rows(item_ids)
        who = resolve_actor(actor)
        now = now_iso()
        text = (note or "").strip()[:model.NOTE_MAX] or None
        updated: list[int] = []
        skipped: list[dict[str, Any]] = []
        with self.db.tx() as c:
            for row in rows:
                try:
                    if self._set_status_tx(c, row, status, who, now, text):
                        updated.append(int(row["id"]))
                except ReviewError as exc:
                    skipped.append({"id": row["id"], "text_tr": str(exc)})
        coverage = 0
        if status == "tamam":
            for row in rows:
                if int(row["id"]) in updated and self._approve_coverage(row) == "UI kapsamında da onaylandı":
                    coverage += 1
        projects = {int(r["project_id"]) for r in rows if int(r["id"]) in updated}
        if updated:
            self.svc.audit.record("review.bulk", f"Kontrol kuyruğu: {tr_int(len(updated))} kayıt →"
                                  f" {model.STATUS_TR[status]}", actor_type="user", actor=actor,
                                  details={"ids": updated, "status": status, "coverage_approved": coverage})
            self._publish(projects)
        return {"updated": updated, "skipped": skipped, "coverage_approved": coverage}

    def run_uitest(self, item_ids: list[int], *, actor: str = "kullanici") -> dict[str, Any]:
        """Seçilen kayıtların sayfaları için UI testi (cihaz × tema, ekran görüntüsü) — proje başına bir iş."""
        rows = self._rows(item_ids)
        by_project: dict[int, list[dict[str, Any]]] = {}
        for r in rows:
            by_project.setdefault(int(r["project_id"]), []).append(r)
        jobs: list[dict[str, Any]] = []
        now = now_iso()
        who = resolve_actor(actor)
        for pid, items in by_project.items():
            urls = list(dict.fromkeys(r["url"] for r in items))
            job_id, _ = self.svc.queue.enqueue("uitest.run", project_id=pid, payload={"project_id": pid, "urls": urls},
                                               title_tr=f"UI testi: {len(urls)} sayfa (Kontrol Kuyruğu)")
            with self.db.tx() as c:
                for r in items:
                    self._event(c, r["id"], "uitest_start", f"UI testi kuyruğa alındı (iş #{job_id})", who, now)
            jobs.append({"project_id": pid, "job_id": job_id, "pages": len(urls)})
            self.svc.audit.record("review.uitest", f"Kontrol kuyruğu: {len(urls)} sayfa için UI testi",
                                  actor_type="user", actor=actor, project_id=pid, details={"job_id": job_id})
        return {"jobs": jobs}

    def inspect(self, item_ids: list[int], *, actor: str = "kullanici", agent_id: int | None = None) -> dict[str, Any]:
        """"Claude'a incelet": proje başına tek Claude oturumu (o projenin seçilen sayfaları, en çok
        INSPECT_MAX_ITEMS). Kapalı kayıt ve süren bir Claude incelemesindeki kayıt gönderilmez."""
        rows = self._rows(item_ids)
        active = {int(r["id"]) for r in self.db.query(
            "SELECT id FROM claude_fix_runs WHERE status IN ('kuyrukta', 'calisiyor') AND kind='inspect'")}
        by_project: dict[int, list[dict[str, Any]]] = {}
        skipped: list[dict[str, Any]] = []
        for r in rows:
            if r["status"] not in model.OPEN_STATUSES:
                skipped.append({"project_id": r["project_id"], "items": 1, "run_id": None,
                                "text_tr": f"#{r['id']} kapalı; önce yeniden açın"})
                continue
            if r["claude_run_id"] in active:
                skipped.append({"project_id": r["project_id"], "items": 1, "run_id": r["claude_run_id"],
                                "text_tr": f"#{r['id']} için Claude incelemesi zaten sürüyor"})
                continue
            by_project.setdefault(int(r["project_id"]), []).append(r)
        started: list[dict[str, Any]] = []
        for pid, items in by_project.items():
            project = self._project(pid)
            batch, rest = items[:model.INSPECT_MAX_ITEMS], items[model.INSPECT_MAX_ITEMS:]
            prompt_items = [{"id": r["id"], "url": r["url"], "reason_tr": r["reason_tr"], "note_tr": r["note_tr"],
                             "fields_tr": fields_tr(json.loads(r["fields_json"] or "[]"))} for r in batch]
            res = self.svc.claude_fix.start_inspect(pid, prompt_items, actor=actor, agent_id=agent_id)
            entry = {"project_id": pid, "project_name": project["name"], "items": len(batch), "run_id": res["run_id"]}
            if res.get("skipped_tr"):
                skipped.append({**entry, "text_tr": res["skipped_tr"]})
                continue
            started.append(entry)
            if rest:
                skipped.append({"project_id": pid, "project_name": project["name"], "items": len(rest),
                                "run_id": None, "text_tr": f"Tek oturumda en çok {model.INSPECT_MAX_ITEMS} sayfa"
                                                           " incelenir; kalanları bu inceleme bitince gönderin"})
            who = resolve_actor(actor)
            now = now_iso()
            with self.db.tx() as c:
                for r in batch:
                    c.execute("UPDATE review_items SET claude_run_id=?, updated_at=?, updated_by=? WHERE id=?",
                              (res["run_id"], now, who, r["id"]))
                    if r["status"] == "bekliyor":
                        self._set_status_tx(c, r, "inceleniyor", who, now)
                    self._event(c, r["id"], "claude_start",
                                f"Claude incelemesine gönderildi (çalışma #{res['run_id']})",
                                who, now)
            self._publish({pid})
        for s in skipped:
            s.setdefault("project_name", self.db.scalar("SELECT name FROM projects WHERE id=?", (s["project_id"],)))
        self.svc.audit.record("review.inspect", f"Kontrol kuyruğu: {len(started)} proje Claude incelemesine"
                              f" gönderildi, {len(skipped)} atlandı", actor_type="user", actor=actor, risk="B",
                              details={"started": [[e["project_id"], e["run_id"]] for e in started],
                                       "skipped": [[e["project_id"], e["text_tr"]] for e in skipped]})
        return {"started": started, "skipped": skipped}

    # --- dış olaylar ---------------------------------------------------------------------------------
    def apply_claude_run(self, run_id: int) -> dict[str, Any]:
        """Claude incelemesi bitince (`ClaudeFix.run_job`): `[SONUÇ]` satırları hücrelere işlenir. Kullanıcının
        işaretlediği hücreye dokunulmaz; ayrıştırılamayan sonuç "Claude notu" olarak kalır. Claude 'tamam'
        yazmadıysa hücre tamam sayılmaz (kural 6)."""
        run = self.db.one("SELECT id, project_id, status, result_tr, error_tr, review_item_ids_json FROM"
                          " claude_fix_runs WHERE id=?", (run_id,))
        if run is None:
            return {"items": 0}
        ids = [int(i) for i in json.loads(run["review_item_ids_json"] or "[]")]
        if not ids:
            return {"items": 0}
        rows = self.db.query(f"SELECT * FROM review_items WHERE id IN ({','.join('?' * len(ids))})"  # noqa: S608
                             " AND claude_run_id=?", [*ids, run_id])
        now = now_iso()
        if run["status"] != "tamam":
            note = f"Claude incelemesi tamamlanmadı: {run['error_tr'] or run['status']}"
            with self.db.tx() as c:
                for r in rows:
                    c.execute("UPDATE review_items SET claude_note_tr=?, claude_at=?, updated_at=? WHERE id=?",
                              (note, now, now, r["id"]))
                    if r["status"] == "inceleniyor" and not any(
                            v["state"] != "bekliyor" for v in self._cells(r["cells_json"]).values()):
                        self._set_status_tx(c, r, "bekliyor", "claude-inceleme", now)
                    self._event(c, r["id"], "claude_result", note, "claude-inceleme", now)
            self._publish({run["project_id"]})
            return {"items": len(rows), "parsed": 0}
        text = run["result_tr"] or ""
        parsed = model.parse_results(text, [int(r["id"]) for r in rows])
        applied = 0
        with self.db.tx() as c:
            for r in rows:
                entry = parsed.get(int(r["id"]))
                cells = self._cells(r["cells_json"])
                if entry is None:
                    # Bu sayfa için okunabilir satır yok: sonucun tamamı not olarak görünür.
                    note = text.strip()[:model.NOTE_MAX] or "Claude bir sonuç yazmadı"
                    c.execute("UPDATE review_items SET claude_note_tr=?, claude_at=?, updated_at=? WHERE id=?",
                              (note, now, now, r["id"]))
                    self._event(c, r["id"], "claude_result", "Claude incelemesi bitti; sonuç satırları okunamadı"
                                " (Claude notuna bakın)", "claude-inceleme", now)
                    continue
                tally = {"tamam": 0, "sorun": 0, "yapilamadi": 0}
                unable: list[str] = []
                for key, (state, note) in entry["cells"].items():
                    if state is None:
                        tally["yapilamadi"] += 1
                        unable.append(f"{model.cell_label(key)}: {note}")
                        continue
                    tally[state] += 1
                    if cells[key]["source"] == "user" and cells[key]["state"] != "bekliyor":
                        continue  # kullanıcının işareti korunur
                    cells[key] = {"state": state, "by": "Claude", "at": now, "source": "claude", "note": note[:500]}
                applied += 1
                stored = {k: v for k, v in cells.items() if v["state"] != "bekliyor"}
                general = list(entry["general"])
                if unable:
                    general.append("Bakılamadı — " + "; ".join(unable))
                c.execute("UPDATE review_items SET cells_json=?, claude_note_tr=?, claude_at=?, updated_at=?"
                          " WHERE id=?",
                          (json.dumps(stored, ensure_ascii=False), "\n".join(general)[:model.NOTE_MAX] or None, now,
                           now, r["id"]))
                if r["status"] in model.OPEN_STATUSES and any(v["state"] == "sorun" for v in cells.values()):
                    self._set_status_tx(c, r, "sorunlu", "claude-inceleme", now)
                self._event(c, r["id"], "claude_result", f"Claude incelemesi: {tally['tamam']} tamam,"
                            f" {tally['sorun']} sorun, {tally['yapilamadi']} bakılamadı", "claude-inceleme", now)
        self._publish({run["project_id"]})
        return {"items": len(rows), "parsed": applied}

    def on_coverage_approved(self, project_id: int, urls: list[str], note: str | None = None) -> int:
        """UI Testleri'nde onaylanan sayfanın açık kuyruk kaydı "tamam" olur (onay = kontrol edildi)."""
        if not urls:
            return 0
        marks = ",".join("?" * len(urls))
        rows = self.db.query(f"SELECT * FROM review_items WHERE project_id=? AND url IN ({marks}) AND status IN"  # noqa: S608
                             f" {_OPEN_SQL}", (project_id, *urls))
        if not rows:
            return 0
        who = resolve_actor("kullanici")
        now = now_iso()
        with self.db.tx() as c:
            for r in rows:
                self._set_status_tx(c, r, "tamam", who, now, f"UI Testleri'nde onaylandı{': ' + note if note else ''}")
        self._publish({project_id})
        return len(rows)

    def on_uitest_recorded(self, project_id: int, run_id: int, urls: list[str]) -> int:
        """UI testi bitince açık kayıtlara geçmiş satırı düşer ve arayüz tazelenir (sonuç hücreyi işaretlemez)."""
        if not urls:
            return 0
        marks = ",".join("?" * len(urls))
        rows = self.db.query(f"SELECT id, url FROM review_items WHERE project_id=? AND url IN ({marks}) AND status IN"  # noqa: S608
                             f" {_OPEN_SQL}", (project_id, *urls))
        if not rows:
            return 0
        summary = {r["url"]: r for r in self.db.query(
            "SELECT url, sum(status='ok') AS ok, sum(status='fail') AS fail, sum(status='error') AS error"
            " FROM ui_test_results WHERE run_id=? GROUP BY url", (run_id,))}
        now = now_iso()
        with self.db.tx() as c:
            for r in rows:
                s = summary.get(r["url"]) or {}
                self._event(c, r["id"], "uitest", f"UI testi bitti (çalıştırma #{run_id}): {s.get('ok') or 0} sorunsuz,"
                            f" {s.get('fail') or 0} sorunlu, {s.get('error') or 0} açılamadı", "uitest", now)
        self._publish({project_id})
        return len(rows)
