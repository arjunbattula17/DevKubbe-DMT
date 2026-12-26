# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gelen Mesajlar (Faz 59): projelerin sitelerindeki iletişim/talep formlarından gelen kayıtlar tek listede.

Her site salt-okunur `/api/devkubbe/inbox` adresi sunar (docs/gelen-mesajlar-sozlesmesi.md); DevKubbe 10 dakikada
bir çeker. Anahtar yalnız `pcc.credentials`'ta (`inbox:<slug>`) durur ve API'den dönmez. Siteden kaybolan kayıt
silinmez; durum ve not yalnız DevKubbe'de tutulur (siteye yazılmaz). Yönetici olmayan kullanıcı yalnız görebildiği
projelerin mesajlarını görür.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from pcc.context import resolve_actor
from pcc.inbox import model
from pcc.inbox.client import InboxError, InboxNotFound, fetch_page
from pcc.projects import ProjectNotFound
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import TR_TZ, iso, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.inbox")

_URL = re.compile(r"^https://[^/\s?#]+(/[^\s#]*)?$")
_LOCAL_URL = re.compile(r"^http://(127\.0\.0\.1|localhost)(:\d+)?(/[^\s#]*)?$")
_TOKEN = re.compile(r"^[A-Za-z0-9_\-.~]+$")
_LIST_MAX = 500
_SEARCH_SCAN = 5000

__all__ = ["Inbox", "InboxError", "InboxNotFound"]


def _fold(text: str) -> str:
    return " ".join(text.replace("I", "ı").replace("İ", "i").lower().split())


class Inbox:
    def __init__(self, svc: Services, *, transport: Any = None) -> None:
        self.svc = svc
        self.db = svc.db
        self.transport = transport  # testlerde httpx2.MockTransport

    # --- yardımcılar ---------------------------------------------------------------------------------
    def _project(self, project_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT id, slug, name, primary_domain, status FROM projects WHERE id=?", (project_id,))
        if row is None or not can_see(self.db, project_id):
            raise ProjectNotFound("Proje bulunamadı")
        return row

    def _projects(self) -> list[dict[str, Any]]:
        cond, args = project_filter("p.id", visible_projects(self.db), allow_null=False)
        return self.db.query(
            "SELECT p.id, p.slug, p.name, p.primary_domain, s.endpoint_url, s.enabled, s.last_run_at,"  # noqa: S608
            " s.last_ok_at, s.last_error, s.last_new, s.skipped_total, s.updated_at AS source_updated_at,"
            " s.updated_by AS source_updated_by,"
            " (SELECT count(*) FROM inbox_messages m WHERE m.project_id=p.id) AS message_count,"
            " (SELECT count(*) FROM inbox_messages m WHERE m.project_id=p.id AND m.status='yeni') AS new_count"
            " FROM projects p LEFT JOIN inbox_sources s ON s.project_id=p.id"
            f" WHERE p.status != 'archived'{' AND ' + cond if cond else ''} ORDER BY p.name COLLATE NOCASE", args)

    @staticmethod
    def default_url(primary_domain: str | None) -> str | None:
        return f"https://{primary_domain}{model.DEFAULT_PATH}" if primary_domain else None

    @staticmethod
    def _clean_url(url: str) -> str:
        url = url.strip()
        if not (_URL.match(url) or _LOCAL_URL.match(url)):
            raise InboxError("Adres 'https://alanadi.com/api/devkubbe/inbox' biçiminde olmalı (yalnız https)")
        if len(url) > 500:
            raise InboxError("Adres en çok 500 karakter olabilir")
        return url

    @staticmethod
    def _clean_token(token: str) -> str:
        token = token.strip()
        if not (model.TOKEN_MIN <= len(token) <= model.TOKEN_MAX) or not _TOKEN.match(token):
            raise InboxError(f"Anahtar {model.TOKEN_MIN}–{model.TOKEN_MAX} karakter olmalı ve yalnız harf, rakam,"
                             " '-', '_', '.', '~' içermeli")
        return token

    @staticmethod
    def _row(row: dict[str, Any]) -> dict[str, Any]:
        row["kind_tr"] = model.KIND_TR.get(row["kind"], row["kind"])
        row["status_tr"] = model.STATUS_TR.get(row["status"], row["status"])
        raw = row.pop("extra_json", None)
        try:
            row["extra"] = json.loads(raw) if raw else {}
        except ValueError:
            row["extra"] = {}
        return row

    # --- okuma ---------------------------------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        """Sayfanın üst bilgisi: proje bağlantıları ve sayaçlar."""
        projects = self._projects()
        for p in projects:
            p["connected"] = p["endpoint_url"] is not None
            p["enabled"] = bool(p["enabled"]) if p["connected"] else False
            p["default_url"] = self.default_url(p["primary_domain"])
        cond, args = project_filter("project_id", visible_projects(self.db), allow_null=False)
        where = f" AND {cond}" if cond else ""
        now = utcnow()
        day = iso(now - timedelta(days=1))
        week = iso(now - timedelta(days=7))
        counts = self.db.one(
            "SELECT count(*) AS total, coalesce(sum(status='yeni'), 0) AS new,"  # noqa: S608
            " coalesce(sum(received_at >= ?), 0) AS last_day, coalesce(sum(received_at >= ?), 0) AS last_week"
            f" FROM inbox_messages WHERE 1=1{where}", [day, week, *args]) or {}
        # Durum dağılımı (arayüzdeki depo halkası): her durum anahtarı her zaman var, kaydı olmayan 0.
        by_status = dict.fromkeys(model.STATUSES, 0)
        for r in self.db.query(
            f"SELECT status, count(*) AS n FROM inbox_messages WHERE 1=1{where} GROUP BY status", args,  # noqa: S608
        ):
            if r["status"] in by_status:
                by_status[r["status"]] = r["n"]
        counts = {**counts, "by_status": by_status}
        # Kurban talebi yalnız kurban sitelerine özgüdür: süzgeçte böyle bir mesaj varsa görünür.
        kurban = self.db.one(f"SELECT 1 FROM inbox_messages WHERE kind='kurban'{where} LIMIT 1", args)  # noqa: S608
        kinds = [k for k in model.KINDS if k != "kurban" or kurban]
        return {
            "projects": projects,
            "counts": counts,
            "kinds": [{"key": k, "label": model.KIND_TR[k]} for k in kinds],
            "statuses": [{"key": k, "label": model.STATUS_TR[k]} for k in model.STATUSES],
        }

    def list(self, *, project_id: int | None = None, status: str | None = None, kind: str | None = None,
             q: str | None = None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        """Süzülmüş mesaj listesi (en yeni üstte). `status`: tek durum, 'acik' (yeni+okundu) ya da boş (tümü)."""
        cond, args = project_filter("m.project_id", visible_projects(self.db), allow_null=False)
        where: list[str] = [cond] if cond else []
        params: list[Any] = list(args)
        if project_id is not None:
            where.append("m.project_id=?")
            params.append(project_id)
        if status == "acik":
            where.append("m.status IN ('yeni', 'okundu')")
        elif status in model.STATUSES:
            where.append("m.status=?")
            params.append(status)
        if kind in model.KINDS:
            where.append("m.kind=?")
            params.append(kind)
        sql_where = (" WHERE " + " AND ".join(where)) if where else ""
        base = ("SELECT m.id, m.project_id, p.name AS project_name, p.slug AS project_slug, m.remote_id, m.kind,"  # noqa: S608
                " m.form, m.name, m.email, m.phone, m.subject, m.body, m.page, m.site_status, m.extra_json,"
                " m.received_at, m.fetched_at, m.status, m.note, m.status_at, m.status_by"
                " FROM inbox_messages m JOIN projects p ON p.id=m.project_id"
                f"{sql_where} ORDER BY m.received_at DESC, m.id DESC")
        limit = max(1, min(int(limit), _LIST_MAX))
        offset = max(0, int(offset))
        needle = _fold(q) if q and q.strip() else ""
        if needle:
            # Türkçe büyük/küçük harf duyarsız arama SQLite LIKE ile yapılamaz; süzülmüş en yeni kayıtlar üzerinde.
            rows = self.db.query(base + f" LIMIT {_SEARCH_SCAN}", params)
            fields = ("name", "email", "phone", "subject", "body", "form", "note", "remote_id")
            rows = [r for r in rows if needle in _fold(" ".join(str(r[f] or "") for f in fields)
                                                       + " " + str(r["extra_json"] or ""))]
            total = len(rows)
            rows = rows[offset:offset + limit]
        else:
            total = int(self.db.scalar(
                f"SELECT count(*) FROM inbox_messages m{sql_where}", params) or 0)  # noqa: S608
            rows = self.db.query(base + " LIMIT ? OFFSET ?", [*params, limit, offset])
        return {"items": [self._row(r) for r in rows], "total": total, "limit": limit, "offset": offset}

    def get(self, message_id: int) -> dict[str, Any]:
        row = self.db.one(
            "SELECT m.*, p.name AS project_name, p.slug AS project_slug FROM inbox_messages m"
            " JOIN projects p ON p.id=m.project_id WHERE m.id=?", (message_id,))
        if row is None or not can_see(self.db, row["project_id"]):
            raise InboxNotFound("Mesaj bulunamadı")
        return self._row(row)

    def for_project(self, project_id: int) -> dict[str, Any]:
        self._project(project_id)
        recent = self.list(project_id=project_id, limit=5)
        src = next((p for p in self.overview()["projects"] if p["id"] == project_id), None)
        return {"source": src, "recent": recent["items"], "total": recent["total"]}

    # --- durum / not ---------------------------------------------------------------------------------
    def set_status(self, message_id: int, status: str, *, note: str | None = None, set_note: bool = False,
                   actor: str = "kullanici") -> dict[str, Any]:
        msg = self.get(message_id)
        if status not in model.STATUSES:
            raise InboxError("Geçersiz durum")
        if set_note and note is not None and len(note) > model.NOTE_MAX:
            raise InboxError(f"Not en çok {model.NOTE_MAX} karakter olabilir")
        new_note = (note.strip() or None) if set_note and note is not None else (None if set_note else msg["note"])
        if status == msg["status"] and new_note == msg["note"]:
            return msg
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            c.execute("UPDATE inbox_messages SET status=?, note=?, status_at=?, status_by=? WHERE id=?",
                      (status, new_note, now, who, message_id))
        changed = []
        if status != msg["status"]:
            changed.append(f"{model.STATUS_TR[msg['status']]} → {model.STATUS_TR[status]}")
        if new_note != msg["note"]:
            changed.append("not güncellendi")
        self.svc.audit.record(
            "inbox.status", f"Gelen mesaj ({msg['project_name']}, #{message_id}): {', '.join(changed)}",
            actor_type="user", actor=actor, entity_type="inbox_message", entity_id=message_id,
            project_id=msg["project_id"], details={"from": msg["status"], "to": status})
        return self.get(message_id)

    def mark_all_read(self, *, project_id: int | None = None, actor: str = "kullanici") -> dict[str, Any]:
        """Görünen (ya da tek projedeki) tüm 'yeni' mesajları 'okundu' yapar."""
        if project_id is not None:
            self._project(project_id)
        cond, args = project_filter("project_id", visible_projects(self.db), allow_null=False)
        where = ["status='yeni'"] + ([cond] if cond else [])
        params: list[Any] = list(args)
        if project_id is not None:
            where.append("project_id=?")
            params.append(project_id)
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            n = c.execute(f"UPDATE inbox_messages SET status='okundu', status_at=?, status_by=?"  # noqa: S608
                          f" WHERE {' AND '.join(where)}", [now, who, *params]).rowcount
        if n:
            self.svc.audit.record("inbox.mark_all_read", f"{n} gelen mesaj okundu sayıldı", actor_type="user",
                                  actor=actor, entity_type="inbox_message", project_id=project_id,
                                  details={"count": n})
        return {"updated": n}

    # --- bağlantılar ---------------------------------------------------------------------------------
    def _source(self, project_id: int) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM inbox_sources WHERE project_id=?", (project_id,))

    def connect(self, project_id: int, *, endpoint_url: str | None, token: str | None,
                enabled: bool | None = None, actor: str = "kullanici") -> dict[str, Any]:
        """Bağlantıyı ekler ya da günceller. Anahtar verilmezse mevcut anahtar korunur."""
        project = self._project(project_id)
        current = self._source(project_id)
        url = self._clean_url(endpoint_url) if endpoint_url else (
            current["endpoint_url"] if current else self.default_url(project["primary_domain"]))
        if not url:
            raise InboxError("Projenin alan adı yok; adresi elle girin")
        url = self._clean_url(url)
        label = f"inbox:{project['slug']}"
        if token:
            self.svc.credentials.put(label, "inbox_token", self._clean_token(token),
                                     {"project_id": project_id, "endpoint_url": url})
        elif current is None:
            raise InboxError("İlk bağlantıda anahtar gerekli")
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            if current is None:
                c.execute(
                    "INSERT INTO inbox_sources(project_id, endpoint_url, credential_label, enabled, created_at,"
                    " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (project_id, url, label, 1 if enabled is None else int(enabled), now, who, now, who))
            else:
                c.execute(
                    "UPDATE inbox_sources SET endpoint_url=?, credential_label=?, enabled=?, updated_at=?,"
                    " updated_by=? WHERE project_id=?",
                    (url, label, current["enabled"] if enabled is None else int(enabled), now, who, project_id))
        what = "bağlandı" if current is None else "bağlantısı güncellendi"
        self.svc.audit.record(
            "inbox.connect", f"Gelen Mesajlar: {project['name']} {what}", actor_type="user", actor=actor,
            entity_type="inbox_source", entity_id=project_id, project_id=project_id,
            details={"endpoint_url": url, "token_changed": bool(token), "enabled": enabled})
        return next(p for p in self.overview()["projects"] if p["id"] == project_id)

    def test(self, project_id: int) -> dict[str, Any]:
        """Kaydetmeden tek kayıt ister: adres, anahtar ve biçim doğru mu."""
        project = self._project(project_id)
        src = self._source(project_id)
        if src is None:
            raise InboxError("Bu proje bağlı değil")
        try:
            items, has_more = fetch_page(src["endpoint_url"], self.svc.credentials.get_secret(
                src["credential_label"]), since=None, limit=1, transport=self.transport)
        except InboxError as exc:
            result = {"ok": False, "message_tr": str(exc)}
        except Exception as exc:  # anahtar okunamadı vb.
            result = {"ok": False, "message_tr": f"Anahtar okunamadı ({type(exc).__name__})"}
        else:
            valid = [x for x in items if model.normalize(x)]
            note = "kayıt var" if (valid or has_more) else "henüz kayıt yok"
            result = {"ok": True, "message_tr": f"Bağlantı çalışıyor ({note})"}
        self.svc.audit.record("inbox.test", f"Gelen Mesajlar bağlantı sınaması: {project['name']} —"
                              f" {result['message_tr']}", actor_type="user", actor="kullanici",
                              entity_type="inbox_source", entity_id=project_id, project_id=project_id,
                              result="ok" if result["ok"] else "error")
        return result

    # --- çekme ---------------------------------------------------------------------------------------
    def poll_all(self, ctx: JobContext | None = None) -> dict[str, Any]:
        sources = self.db.query("SELECT s.project_id FROM inbox_sources s JOIN projects p ON p.id=s.project_id"
                                " WHERE s.enabled=1 AND p.status != 'archived' ORDER BY p.name COLLATE NOCASE")
        total_new = 0
        errors: list[str] = []
        for i, s in enumerate(sources):
            if ctx is not None:
                ctx.check_cancel()
                ctx.progress(i / max(len(sources), 1), f"{i + 1}/{len(sources)} proje")
            r = self.poll_one(int(s["project_id"]))
            total_new += r["new"]
            if r.get("error_tr"):
                errors.append(f"{r['project']}: {r['error_tr']}")
        return {"projects": len(sources), "new": total_new, "errors": errors,
                "summary_tr": f"{len(sources)} proje, {total_new} yeni mesaj"
                + (f", {len(errors)} hata" if errors else "")}

    def poll_one(self, project_id: int) -> dict[str, Any]:
        project = self.db.one("SELECT id, slug, name FROM projects WHERE id=?", (project_id,))
        src = self._source(project_id)
        if project is None or src is None:
            raise InboxError("Bu proje bağlı değil")
        first = src["cursor"] is None
        full = not first and self._full_due(src["last_run_at"])
        cursor = None if full else src["cursor"]
        new_ids: list[int] = []
        inserted = 0
        skipped = 0
        error: str | None = None
        old_cut = iso(utcnow() - timedelta(days=model.FIRST_SYNC_NEW_DAYS))
        try:
            token = self.svc.credentials.get_secret(src["credential_label"])
            for _ in range(model.MAX_PAGES):
                items, has_more = fetch_page(src["endpoint_url"], token, since=cursor, limit=model.PAGE_LIMIT,
                                             transport=self.transport)
                rows = [model.normalize(x) for x in items]
                skipped += sum(1 for r in rows if r is None)
                valid = [r for r in rows if r is not None]
                fresh, count = self._store(project_id, valid, first=first, old_cut=old_cut)
                new_ids += fresh
                inserted += count
                top = max((r["received_at"] for r in valid), default=cursor)
                stuck = top == cursor
                if top and (cursor is None or top > cursor):
                    cursor = top
                if not has_more:
                    break
                if stuck:  # aynı anda limitten fazla kayıt: ilerlenemiyor, sonraki çekmede yeniden denenir
                    error = "Aynı zaman damgasında sayfa sınırından fazla kayıt var; site sözleşmesini kontrol edin"
                    break
        except InboxError as exc:
            error = str(exc)
        except Exception as exc:
            log.warning("Gelen Mesajlar çekme hatası (%s): %s", project["slug"], type(exc).__name__)
            error = f"Beklenmeyen hata ({type(exc).__name__})"
        if src["cursor"] and (cursor is None or src["cursor"] > cursor):
            cursor = src["cursor"]  # tam geçiş yarıda kaldıysa imleç geri gitmez
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "UPDATE inbox_sources SET cursor=?, last_run_at=?, last_ok_at=CASE WHEN ? IS NULL THEN ? ELSE"
                " last_ok_at END, last_error=?, last_new=?, skipped_total=skipped_total+? WHERE project_id=?",
                (cursor, now, error, now, error, len(new_ids), skipped, project_id))
        self._after_poll(project, src, new_ids, inserted, error, first=first)
        return {"project": project["name"], "new": len(new_ids), "inserted": inserted, "skipped": skipped,
                "error_tr": error, "full": full}

    @staticmethod
    def _full_due(last_run_at: str | None) -> bool:
        """Türkiye gününün ilk çekmesi baştan (since olmadan) yapılır.

        İmleç yalnız ileri gider; sitede sonradan görünür olan kayıt (taslaktan gönderilmişe geçen başvuru, süzgeci
        değişen form, geri yüklenen yedek) imleçten eski tarihli kalır ve hiç çekilmezdi. Tam geçişte var olan
        kayıtların yalnız site durumu güncellenir; bulunan yeni kayıt "yeni" sayılır ve bildirim üretir.
        """
        if not last_run_at:
            return True
        try:
            last = parse_iso(last_run_at).astimezone(TR_TZ).date()
        except ValueError:
            return True
        return last != utcnow().astimezone(TR_TZ).date()

    def _store(self, project_id: int, rows: list[dict[str, Any]], *, first: bool,
               old_cut: str) -> tuple[list[int], int]:
        """Kayıtları ekler (var olanın yalnız site durumu güncellenir): (yeni durumlu kimlikler, eklenen sayısı)."""
        now = now_iso()
        ids: list[int] = []
        inserted = 0
        with self.db.tx() as c:
            for r in rows:
                status, status_at, status_by = "yeni", None, None
                if first and r["received_at"] < old_cut:
                    status, status_at, status_by = "okundu", now, "pcc (ilk eşitleme)"
                cur = c.execute(
                    "INSERT INTO inbox_messages(project_id, remote_id, kind, form, name, email, phone, subject, body,"
                    " page, site_status, extra_json, received_at, fetched_at, status, status_at, status_by)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(project_id, remote_id) DO UPDATE SET site_status=excluded.site_status"
                    " WHERE inbox_messages.site_status IS NOT excluded.site_status",
                    (project_id, r["remote_id"], r["kind"], r["form"], r["name"], r["email"], r["phone"],
                     r["subject"], r["body"], r["page"], r["site_status"], r["extra_json"], r["received_at"], now,
                     status, status_at, status_by))
                if not cur.rowcount:
                    continue
                row = c.execute("SELECT id, fetched_at FROM inbox_messages WHERE project_id=? AND remote_id=?",
                                (project_id, r["remote_id"])).fetchone()
                if row and row[1] == now:  # gerçekten yeni eklendi (yalnız site durumu güncellenmedi)
                    inserted += 1
                    if status == "yeni":
                        ids.append(int(row[0]))
        return ids, inserted

    @staticmethod
    def _error_due(src: dict[str, Any]) -> bool:
        """Hata bildirilsin mi (`src`: çekmeden önceki satır).

        Site dağıtılırken birkaç dakika 404/502 döner; çalışan bağlantıda hata üst üste ve `ERROR_NOTIFY_MINUTES`
        sürünce bildirilir. Süren hata her çekmede buraya düşer, 24 saatlik tekilleştirme günde bir hatırlatır.
        """
        if not src["last_ok_at"]:
            return True
        return bool(src["last_error"]) and parse_iso(src["last_ok_at"]) <= utcnow() - timedelta(
            minutes=model.ERROR_NOTIFY_MINUTES)

    def _after_poll(self, project: dict[str, Any], src: dict[str, Any], new_ids: list[int], inserted: int,
                    error: str | None, *, first: bool) -> None:
        pid = int(project["id"])
        if new_ids and not first:
            latest = self.db.one("SELECT name, subject, form FROM inbox_messages WHERE id=?", (max(new_ids),)) or {}
            who = latest.get("name") or "Adsız"
            about = latest.get("subject") or latest.get("form") or ""
            self.svc.notifications.create(
                "inbox.new", f"{project['name']}: {len(new_ids)} yeni mesaj", severity="info",
                body_tr=f"{who}{' — ' + about if about else ''}", project_id=pid, entity_type="inbox_message",
                entity_id=max(new_ids), dedupe_key=f"inbox.new:{pid}:{max(new_ids)}")
        if inserted:
            self.svc.audit.record("inbox.fetch", f"Gelen Mesajlar: {project['name']} — {inserted} yeni kayıt"
                                  + (" (ilk eşitleme)" if first else ""), entity_type="inbox_source",
                                  entity_id=pid, project_id=pid,
                                  details={"inserted": inserted, "new": len(new_ids), "first": first})
        if error and self._error_due(src):
            self.svc.notifications.create(
                "inbox.error", f"{project['name']}: gelen mesajlar çekilemiyor", severity="warning",
                body_tr=error, project_id=pid, entity_type="inbox_source", entity_id=pid,
                dedupe_key=f"inbox.error:{pid}", dedupe_hours=24)
        if error and not src["last_error"]:
            self.svc.audit.record("inbox.fetch", f"Gelen Mesajlar çekilemedi: {project['name']} — {error}",
                                  entity_type="inbox_source", entity_id=pid, project_id=pid, result="error")
        elif not error and src["last_error"]:
            self.svc.audit.record("inbox.fetch", f"Gelen Mesajlar yeniden çekilebiliyor: {project['name']}",
                                  entity_type="inbox_source", entity_id=pid, project_id=pid)
