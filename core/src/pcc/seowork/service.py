# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""SEO Çalışmaları (Faz 56): bir sitede yapılıp diğerlerine uyarlanan çalışmaların notu ve proje çizelgesi.

Çalışma silinmez, arşivlenir (kural 2). Hücre (çalışma × proje) satırı yoksa durum "yapılmadı"dır; her değişiklik
`seo_work_history`'ye ve denetim kaydına yazılır. Yönetici olmayan kullanıcı yalnız görebildiği projeleri görür.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

from pcc.agenda.service import tr_today
from pcc.context import resolve_actor
from pcc.seowork import links, model
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services


class SeoWorkError(ValueError):
    pass


class SeoWorkNotFound(SeoWorkError):
    pass


def _text(value: Any, limit: int, field: str) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) > limit:
        raise SeoWorkError(f"{field} en çok {limit} karakter olabilir")
    return text or None


def _fold(text: str) -> str:
    return " ".join(text.replace("I", "ı").replace("İ", "i").lower().split())


def _day(value: Any) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    try:
        if len(text) != 10:
            raise ValueError
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise SeoWorkError(f"Geçersiz tarih: {text} (YYYY-AA-GG olmalı)") from None


_HISTORY_NOTE = "INSERT INTO seo_work_history(work_id, project_id, note, actor, created_at) VALUES (?, ?, ?, ?, ?)"


class SeoWorks:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- okuma ---------------------------------------------------------------------------------------
    def _projects(self) -> list[dict[str, Any]]:
        """Çizelgenin sütunları: arşivlenmemiş ve kullanıcının görebildiği projeler."""
        cond, args = project_filter("id", visible_projects(self.db), allow_null=False)
        return self.db.query(
            "SELECT id, slug, name, status, primary_domain FROM projects"  # noqa: S608
            f" WHERE status != 'archived'{' AND ' + cond if cond else ''} ORDER BY name COLLATE NOCASE", args)

    def _work(self, work_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM seo_works WHERE id=?", (work_id,))
        if row is None:
            raise SeoWorkNotFound("Çalışma bulunamadı")
        row["category_tr"] = model.CATEGORY_TR.get(row["category"], row["category"])
        return row

    def _cells(self, project_ids: list[int], work_id: int | None = None) -> list[dict[str, Any]]:
        if not project_ids:
            return []
        sql = ("SELECT work_id, project_id, status, work_date, note, evidence, updated_at, updated_by"  # noqa: S608
               f" FROM seo_work_projects WHERE project_id IN ({','.join('?' * len(project_ids))})")
        args: list[Any] = list(project_ids)
        if work_id is not None:
            sql += " AND work_id=?"
            args.append(work_id)
        rows = self.db.query(sql, args)
        for r in rows:
            r["status_tr"] = model.STATUS_TR.get(r["status"], r["status"])
        return rows

    @staticmethod
    def _counts(cells: list[dict[str, Any]], project_count: int) -> dict[str, int]:
        counts = dict.fromkeys(model.STATUSES, 0)
        for c in cells:
            counts[c["status"]] = counts.get(c["status"], 0) + 1
        # İşaretlenmemiş projeler de "yapılmadı"dır.
        counts["yapilmadi"] = project_count - sum(v for k, v in counts.items() if k != "yapilmadi")
        counts["total"] = project_count
        # "Gerekmez" denen projeler kapsam dışıdır: ilerleme yapılması gereken projeler üzerinden okunur.
        counts["applicable"] = project_count - counts["gerekmez"]
        return counts

    def board(self, *, include_archived: bool = False) -> dict[str, Any]:
        projects = self._projects()
        pids = [p["id"] for p in projects]
        works = self.db.query(
            "SELECT * FROM seo_works WHERE ? OR archived_at IS NULL"
            " ORDER BY archived_at IS NOT NULL, sort_order, title COLLATE NOCASE", (int(include_archived),))
        cells = self._cells(pids)
        by_work: dict[int, list[dict[str, Any]]] = {}
        for c in cells:
            by_work.setdefault(c["work_id"], []).append(c)
        work_ids = {w["id"] for w in works}
        link_counts = [x for x in self._link_counts(pids) if x["work_id"] in work_ids]
        hosts = self._host_counts(pids)
        for w in works:
            w["category_tr"] = model.CATEGORY_TR.get(w["category"], w["category"])
            w["counts"] = self._counts(by_work.get(w["id"], []), len(pids))
            w["links"] = {"active": sum(x["active"] for x in link_counts if x["work_id"] == w["id"]),
                          "hosts": hosts.get(w["id"], 0)}
        return {
            "works": works,
            "projects": projects,
            "cells": [c for c in cells if c["work_id"] in work_ids],
            "link_counts": link_counts,
            "statuses": [{"key": k, "label": model.STATUS_TR[k]} for k in model.STATUSES],
            "categories": [{"key": k, "label": model.CATEGORY_TR[k]} for k in model.CATEGORIES],
        }

    def detail(self, work_id: int) -> dict[str, Any]:
        work = self._work(work_id)
        projects = self._projects()
        pids = [p["id"] for p in projects]
        cells = self._cells(pids, work_id)
        work["counts"] = self._counts(cells, len(pids))
        cond, args = project_filter("h.project_id", visible_projects(self.db))
        history = self.db.query(
            "SELECT h.id, h.project_id, p.name AS project_name, h.from_status, h.to_status, h.work_date, h.note,"  # noqa: S608
            " h.actor, h.created_at FROM seo_work_history h LEFT JOIN projects p ON p.id=h.project_id"
            f" WHERE h.work_id=?{' AND ' + cond if cond else ''} ORDER BY h.id DESC LIMIT 200", [work_id, *args])
        for h in history:
            h["from_status_tr"] = model.STATUS_TR.get(h["from_status"]) if h["from_status"] else None
            h["to_status_tr"] = model.STATUS_TR.get(h["to_status"]) if h["to_status"] else None
        return {"work": work, "projects": projects, "cells": cells, "history": history,
                "links": self._links(pids, work_id),
                "link_kinds": [{"key": k, "label": model.LINK_KIND_TR[k]} for k in model.LINK_KINDS],
                "link_statuses": [{"key": k, "label": model.LINK_STATUS_TR[k]} for k in model.LINK_STATUSES]}

    def _host_counts(self, project_ids: list[int]) -> dict[int, int]:
        if not project_ids:
            return {}
        # Site = platform adı (x.wordpress.com ile y.wordpress.com aynı sitedir), yoksa alan adı.
        rows = self.db.query(
            "SELECT work_id, count(DISTINCT coalesce(lower(platform), host)) AS n FROM seo_work_links"  # noqa: S608
            f" WHERE status != 'kaldirildi' AND project_id IN ({','.join('?' * len(project_ids))})"
            " GROUP BY work_id", project_ids)
        return {r["work_id"]: r["n"] for r in rows}

    def for_project(self, project_id: int) -> list[dict[str, Any]]:
        """Projenin tüm (arşivlenmemiş) çalışmaları ve bu projedeki durumu; satır yoksa "yapılmadı"."""
        self.svc.projects.get(project_id)
        rows = self.db.query(
            "SELECT w.id, w.title, w.category, c.status, c.work_date, c.note, c.evidence, c.updated_at, c.updated_by,"
            " (SELECT count(*) FROM seo_work_links l WHERE l.work_id=w.id AND l.project_id=?"
            "  AND l.status != 'kaldirildi') AS link_count"
            " FROM seo_works w LEFT JOIN seo_work_projects c ON c.work_id=w.id AND c.project_id=?"
            " WHERE w.archived_at IS NULL ORDER BY w.sort_order, w.title COLLATE NOCASE", (project_id, project_id))
        for r in rows:
            r["status"] = r["status"] or "yapilmadi"
            r["status_tr"] = model.STATUS_TR[r["status"]]
            r["category_tr"] = model.CATEGORY_TR.get(r["category"], r["category"])
        return rows

    def impact_notes(self, project_id: int) -> list[dict[str, Any]]:
        """Etki takvimine eklenecek işaretler: projede yapılmış ve tarihi olan çalışmalar."""
        return self.db.query(
            "SELECT w.id AS work_id, w.title, c.work_date, c.note FROM seo_work_projects c"
            " JOIN seo_works w ON w.id=c.work_id"
            " WHERE c.project_id=? AND c.status='yapildi' AND c.work_date IS NOT NULL ORDER BY c.work_date",
            (project_id,))

    # --- yazma ---------------------------------------------------------------------------------------
    def _clean_work(self, data: dict[str, Any], *, partial: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if "title" in data or not partial:
            title = _text(data.get("title"), model.TITLE_MAX, "Başlık")
            if not title:
                raise SeoWorkError("Başlık boş olamaz")
            out["title"] = title
        if "category" in data or not partial:
            category = data.get("category") or "diger"
            if category not in model.CATEGORIES:
                raise SeoWorkError(f"Geçersiz çalışma türü: {category}")
            out["category"] = category
        if "description" in data or not partial:
            out["description"] = _text(data.get("description"), model.DESCRIPTION_MAX, "Not")
        if "reference" in data or not partial:
            out["reference"] = _text(data.get("reference"), model.REFERENCE_MAX, "Kaynak")
        return out

    def _check_title(self, title: str, work_id: int | None = None) -> None:
        # SQLite lower() yalnız ASCII'yi küçültür; karşılaştırma Türkçe büyük/küçük harfe göre burada yapılır.
        key = _fold(title)
        rows = self.db.query("SELECT id, title FROM seo_works WHERE archived_at IS NULL AND id IS NOT ?", (work_id,))
        if any(_fold(r["title"]) == key for r in rows):
            raise SeoWorkError("Bu adla açık bir çalışma zaten var")

    def create(self, data: dict[str, Any], *, actor: str = "kullanici") -> dict[str, Any]:
        clean = self._clean_work(data, partial=False)
        self._check_title(clean["title"])
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            order = c.execute("SELECT coalesce(max(sort_order), -1) + 1 FROM seo_works").fetchone()[0]
            cur = c.execute(
                "INSERT INTO seo_works(title, category, description, reference, sort_order, created_at, created_by,"
                " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (clean["title"], clean["category"], clean["description"], clean["reference"], order, now, who,
                 now, who))
            work_id = int(cur.lastrowid)
        self.svc.audit.record("seowork.create", f"SEO çalışması eklendi: {clean['title']}", actor_type="user",
                              actor=actor, entity_type="seo_work", entity_id=work_id,
                              details={"category": clean["category"]})
        return self._work(work_id)

    def update(self, work_id: int, data: dict[str, Any], *, actor: str = "kullanici") -> dict[str, Any]:
        work = self._work(work_id)
        clean = self._clean_work(data, partial=True)
        if not clean:
            return work
        if "title" in clean and work["archived_at"] is None:
            self._check_title(clean["title"], work_id)
        clean["updated_at"] = now_iso()
        clean["updated_by"] = resolve_actor(actor)
        sets = ", ".join(f"{k}=?" for k in clean)
        with self.db.tx() as c:
            c.execute(f"UPDATE seo_works SET {sets} WHERE id=?", [*clean.values(), work_id])  # noqa: S608
        changed = sorted(k for k in clean if k not in ("updated_at", "updated_by") and clean[k] != work.get(k))
        self.svc.audit.record("seowork.update", f"SEO çalışması güncellendi: {clean.get('title', work['title'])}",
                              actor_type="user", actor=actor, entity_type="seo_work", entity_id=work_id,
                              details={"fields": changed})
        return self._work(work_id)

    def set_archived(self, work_id: int, archived: bool, *, actor: str = "kullanici") -> dict[str, Any]:
        work = self._work(work_id)
        if archived == (work["archived_at"] is not None):
            return work
        if not archived:
            self._check_title(work["title"], work_id)
        now = now_iso()
        who = resolve_actor(actor)
        with self.db.tx() as c:
            c.execute("UPDATE seo_works SET archived_at=?, archived_by=?, updated_at=?, updated_by=? WHERE id=?",
                      (now if archived else None, who if archived else None, now, who, work_id))
            c.execute("INSERT INTO seo_work_history(work_id, project_id, note, actor, created_at)"
                      " VALUES (?, NULL, ?, ?, ?)",
                      (work_id, "Arşivlendi" if archived else "Arşivden çıkarıldı", who, now))
        verb = "arşivlendi" if archived else "arşivden çıkarıldı"
        self.svc.audit.record("seowork.archive" if archived else "seowork.unarchive",
                              f"SEO çalışması {verb}: {work['title']}", actor_type="user", actor=actor,
                              entity_type="seo_work", entity_id=work_id)
        return self._work(work_id)

    def set_cell(self, work_id: int, project_id: int, data: dict[str, Any], *,
                 actor: str = "kullanici") -> dict[str, Any]:
        work = self._work(work_id)
        if work["archived_at"] is not None:
            raise SeoWorkError("Arşivdeki çalışma değiştirilemez; önce arşivden çıkarın")
        if not can_see(self.db, project_id):
            raise SeoWorkError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        project = self.svc.projects.get(project_id)
        status = data.get("status")
        if status not in model.STATUSES:
            raise SeoWorkError(f"Geçersiz durum: {status}")
        work_date = _day(data.get("work_date"))
        today = tr_today().isoformat()
        if status == "yapildi":
            work_date = work_date or today
            if work_date > today:
                raise SeoWorkError("Yapıldı tarihi ileri bir gün olamaz")
        elif status not in ("planlandi", "suruyor"):
            work_date = None  # tarih yalnız yapıldı/planlandı/sürüyor için anlamlıdır
        note = _text(data.get("note"), model.NOTE_MAX, "Not")
        evidence = _text(data.get("evidence"), model.EVIDENCE_MAX, "Kanıt")
        old = self.db.one("SELECT * FROM seo_work_projects WHERE work_id=? AND project_id=?", (work_id, project_id))
        old_status = old["status"] if old else "yapilmadi"
        if old and (old["status"], old["work_date"], old["note"], old["evidence"]) == (status, work_date, note,
                                                                                        evidence):
            return self._cell_out(work_id, project_id)
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO seo_work_projects(work_id, project_id, status, work_date, note, evidence, updated_at,"
                " updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(work_id, project_id) DO UPDATE SET"
                " status=excluded.status, work_date=excluded.work_date, note=excluded.note,"
                " evidence=excluded.evidence, updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                (work_id, project_id, status, work_date, note, evidence, now, who))
            c.execute("INSERT INTO seo_work_history(work_id, project_id, from_status, to_status, work_date, note,"
                      " actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                      (work_id, project_id, old_status, status, work_date, note, who, now))
        label = model.STATUS_TR[status]
        summary = (f"{project['name']}: {work['title']} → {label}" if old_status != status
                   else f"{project['name']}: {work['title']} notu güncellendi")
        self.svc.audit.record("seowork.cell", summary, actor_type="user", actor=actor, entity_type="seo_work",
                              entity_id=work_id, project_id=project_id,
                              details={"from": old_status, "to": status, "work_date": work_date})
        return self._cell_out(work_id, project_id)

    def _cell_out(self, work_id: int, project_id: int) -> dict[str, Any]:
        cells = self._cells([project_id], work_id)
        return cells[0]

    # --- yayın yerleri (Faz 56b) -----------------------------------------------------------------------
    def _links(self, project_ids: list[int], work_id: int | None = None) -> list[dict[str, Any]]:
        if not project_ids:
            return []
        sql = (f"SELECT * FROM seo_work_links WHERE project_id IN ({','.join('?' * len(project_ids))})"  # noqa: S608
               + (" AND work_id=?" if work_id is not None else "")
               + " ORDER BY status='kaldirildi', coalesce(published_on, '') DESC, host, id")
        rows = self.db.query(sql, [*project_ids, *([work_id] if work_id is not None else [])])
        for r in rows:
            r["kind_tr"] = model.LINK_KIND_TR.get(r["kind"], r["kind"])
            r["status_tr"] = model.LINK_STATUS_TR.get(r["status"], r["status"])
            r["rel_tr"] = model.LINK_REL_TR.get(r["rel"], r["rel"])
            r["source_tr"] = model.LINK_SOURCE_TR.get(r["source"], r["source"])
        return rows

    def _link_counts(self, project_ids: list[int]) -> list[dict[str, Any]]:
        """Hücre başına yayın yeri sayısı (kaldırılanlar hariç) ve takipli olanlar."""
        if not project_ids:
            return []
        return self.db.query(
            "SELECT work_id, project_id, count(*) AS active, sum(rel='takipli') AS followed,"  # noqa: S608
            " sum(status='dogrulandi') AS verified FROM seo_work_links"
            f" WHERE status != 'kaldirildi' AND project_id IN ({','.join('?' * len(project_ids))})"
            " GROUP BY work_id, project_id", project_ids)

    def _writable(self, work_id: int, project_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
        work = self._work(work_id)
        if work["archived_at"] is not None:
            raise SeoWorkError("Arşivdeki çalışma değiştirilemez; önce arşivden çıkarın")
        if not can_see(self.db, project_id):
            raise SeoWorkError("Proje bulunamadı ya da bu projenin üyesi değilsiniz")
        return work, self.svc.projects.get(project_id)

    @staticmethod
    def _clean_link(data: dict[str, Any]) -> dict[str, Any]:
        try:
            url = links.clean_url(data.get("url"), "Yayın adresi")
        except links.LinkInputError as exc:
            raise SeoWorkError(str(exc)) from None
        kind = data.get("kind") or "yazi"
        status = data.get("status") or "yayinda"
        rel = data.get("rel") or "bilinmiyor"
        if kind not in model.LINK_KINDS:
            raise SeoWorkError(f"Geçersiz yayın türü: {kind}")
        if status not in model.LINK_STATUSES:
            raise SeoWorkError(f"Geçersiz bağlantı durumu: {status}")
        if rel not in model.LINK_RELS:
            raise SeoWorkError(f"Geçersiz takip bilgisi: {rel}")
        today = tr_today().isoformat()
        published_on = _day(data.get("published_on"))
        verified_on = _day(data.get("verified_on"))
        if (published_on and published_on > today) or (verified_on and verified_on > today):
            raise SeoWorkError("Yayın/kontrol tarihi ileri bir gün olamaz")
        return {
            "url": url,
            "host": links.host_of(url),
            "platform": _text(data.get("platform"), model.LINK_TEXT_MAX, "Site / platform"),
            "kind": kind,
            "title": _text(data.get("title"), model.LINK_TEXT_MAX, "Başlık"),
            "target_url": _text(data.get("target_url"), model.URL_MAX, "Hedef sayfa"),
            "anchor": _text(data.get("anchor"), model.LINK_TEXT_MAX, "Bağlantı metni"),
            "rel": rel,
            "status": status,
            "published_on": published_on,
            "verified_on": verified_on,
            "note": _text(data.get("note"), model.NOTE_MAX, "Not"),
        }

    def _link_out(self, link_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT project_id, work_id FROM seo_work_links WHERE id=?", (link_id,))
        if row is None:
            raise SeoWorkNotFound("Yayın yeri bulunamadı")
        return next(x for x in self._links([row["project_id"]], row["work_id"]) if x["id"] == link_id)

    def add_link(self, work_id: int, project_id: int, data: dict[str, Any], *,
                 actor: str = "kullanici") -> dict[str, Any]:
        work, project = self._writable(work_id, project_id)
        clean = self._clean_link(data)
        if self.db.one("SELECT 1 FROM seo_work_links WHERE work_id=? AND project_id=? AND url=?",
                       (work_id, project_id, clean["url"])):
            raise SeoWorkError("Bu adres bu projede zaten kayıtlı")
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            cur = c.execute(
                f"INSERT INTO seo_work_links(work_id, project_id, {', '.join(clean)}, source, created_at, created_by,"  # noqa: S608
                f" updated_at, updated_by) VALUES (?, ?, {', '.join('?' * len(clean))}, 'elle', ?, ?, ?, ?)",
                [work_id, project_id, *clean.values(), now, who, now, who])
            link_id = int(cur.lastrowid)
            c.execute(_HISTORY_NOTE,
                      (work_id, project_id, f"Yayın yeri eklendi: {clean['host']}", who, now))
        self.svc.audit.record("seowork.link",
                              f"{project['name']}: {work['title']} — yayın yeri eklendi: {clean['url']}",
                              actor_type="user", actor=actor, entity_type="seo_work", entity_id=work_id,
                              project_id=project_id, details={"link_id": link_id, "status": clean["status"]})
        return self._link_out(link_id)

    def update_link(self, work_id: int, link_id: int, data: dict[str, Any], *,
                    actor: str = "kullanici") -> dict[str, Any]:
        old = self.db.one("SELECT * FROM seo_work_links WHERE id=? AND work_id=?", (link_id, work_id))
        if old is None:
            raise SeoWorkNotFound("Yayın yeri bulunamadı")
        work, project = self._writable(work_id, old["project_id"])
        clean = self._clean_link(data)
        if clean["url"] != old["url"] and self.db.one(
                "SELECT 1 FROM seo_work_links WHERE work_id=? AND project_id=? AND url=? AND id!=?",
                (work_id, old["project_id"], clean["url"], link_id)):
            raise SeoWorkError("Bu adres bu projede zaten kayıtlı")
        changed = sorted(k for k in clean if clean[k] != old[k])
        if not changed:
            return self._link_out(link_id)
        who = resolve_actor(actor)
        now = now_iso()
        status_note = (f" ({model.LINK_STATUS_TR[old['status']]} → {model.LINK_STATUS_TR[clean['status']]})"
                       if clean["status"] != old["status"] else "")
        with self.db.tx() as c:
            c.execute(f"UPDATE seo_work_links SET {', '.join(f'{k}=?' for k in clean)}, updated_at=?, updated_by=?"  # noqa: S608
                      " WHERE id=?", [*clean.values(), now, who, link_id])
            c.execute(_HISTORY_NOTE,
                      (work_id, old["project_id"], f"Yayın yeri güncellendi: {clean['host']}{status_note}", who, now))
        self.svc.audit.record("seowork.link", f"{project['name']}: {work['title']} — yayın yeri güncellendi: "
                              f"{clean['url']}", actor_type="user", actor=actor, entity_type="seo_work",
                              entity_id=work_id, project_id=old["project_id"],
                              details={"link_id": link_id, "fields": changed})
        return self._link_out(link_id)

    _IMPORT_FIELDS = ("platform", "kind", "title", "target_url", "anchor", "rel", "status", "published_on",
                      "verified_on")

    def import_links(self, work_id: int, project_id: int, text: str, *, confirm: bool,
                     actor: str = "kullanici") -> dict[str, Any]:
        """Backlink botunun takip.csv'si → yayın yerleri. Adres eşleşirse güncellenir; dosyada olmayan kayda
        dokunulmaz (silinmez). Önizlemede (confirm=False) hiçbir şey yazılmaz."""
        work, project = self._writable(work_id, project_id)
        try:
            parsed = links.parse_bot_csv(text)
        except links.LinkInputError as exc:
            raise SeoWorkError(str(exc)) from None
        existing = {r["url"]: r for r in self.db.query(
            "SELECT * FROM seo_work_links WHERE work_id=? AND project_id=?", (work_id, project_id))}
        new, updates, unchanged = [], [], 0
        for link in parsed["links"]:
            old = existing.get(link["url"])
            if old is None:
                new.append(link)
                continue
            # Elle yazılmış not korunur; botun notu (sorun özeti) yalnız botun kendi kaydında yenilenir.
            # Elle "kaldırıldı" denen kayıt eski bir dosyayla yeniden açılmaz.
            fields = [*self._IMPORT_FIELDS, *(["note"] if old["source"] == "backlink_bot" or not old["note"] else [])]
            if old["status"] == "kaldirildi":
                fields.remove("status")
            diff = {k: link[k] for k in fields if link[k] != old[k]}
            if diff:
                updates.append((old["id"], diff))
            else:
                unchanged += 1
        result = {"new": len(new), "updated": len(updates), "unchanged": unchanged, "skipped": parsed["skipped"],
                  "problems": parsed["problems"], "sample": [x["url"] for x in new[:10]], "applied": False}
        if not confirm or not (new or updates):
            return result
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            for link in new:
                cols = ["url", "host", *self._IMPORT_FIELDS, "note"]
                vals = [link["url"], links.host_of(link["url"]), *(link[k] for k in cols[2:])]
                c.execute(f"INSERT INTO seo_work_links(work_id, project_id, {', '.join(cols)}, source, created_at,"  # noqa: S608
                          f" created_by, updated_at, updated_by) VALUES (?, ?, {', '.join('?' * len(cols))},"
                          " 'backlink_bot', ?, ?, ?, ?)", [work_id, project_id, *vals, now, who, now, who])
            for link_id, diff in updates:
                c.execute(f"UPDATE seo_work_links SET {', '.join(f'{k}=?' for k in diff)}, updated_at=?, updated_by=?"  # noqa: S608
                          " WHERE id=?", [*diff.values(), now, who, link_id])
            c.execute(_HISTORY_NOTE,
                      (work_id, project_id, f"takip.csv içe aktarıldı: {len(new)} yeni, {len(updates)} güncellendi",
                       who, now))
        self.svc.audit.record("seowork.import", f"{project['name']}: {work['title']} — takip.csv içe aktarıldı "
                              f"({len(new)} yeni, {len(updates)} güncellendi)", actor_type="user", actor=actor,
                              entity_type="seo_work", entity_id=work_id, project_id=project_id,
                              details={"new": len(new), "updated": len(updates), "skipped": parsed["skipped"]})
        result["applied"] = True
        return result
