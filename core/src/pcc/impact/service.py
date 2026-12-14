# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Etki ölçümü servisi.

Bu fazda YENİ dış ağ isteği yapılmaz: ölçüm, Faz 6'nın görev tamamlanma tarihi (`tasks.completed_at`) ve
Faz 8'in zaten ingest ettiği GSC günlük verisi (`gsc_page_daily`/`gsc_site_totals`) üzerinde SQL ile
hesaplanır.

Birincil "Google'ın değişikliği gördüğü tarih" sinyali olarak `tasks.completed_at` seçildi (gerekçe:
kullanıcının/akışın "bu değişikliği şimdi yaptık" dediği en açık, tek ve doğrudan an budur). Faz 4'ün
`page_changes.detected_at`'i ikincil/bilgi amaçlı olarak gösterilir ama pencere hesaplamasında anchor
olarak KULLANILMAZ — bir sayfada birden çok algılanan değişiklik olabilir ve hangisinin "bu görevle"
ilgili olduğu belirsizdir; görev tamamlanma tarihi tek ve nedensiz bir anchor sağlar.

Dil her zaman "değişiklik sonrası"dır; nedensellik iddiası YOK — "sebep oldu" / "nedeniyle arttı" gibi
ifadeler asla kullanılmaz, yalnızca "değişiklik sonrası dönemde ölçülen" gibi nötr dil kullanılır.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from pcc.impact import model
from pcc.timeutil import now_iso, pacific_date, parse_iso

if TYPE_CHECKING:
    from pcc.services import Services


class ImpactError(ValueError):
    pass


def _gsc_property(svc: Services, project_id: int) -> str | None:
    p = svc.projects.get(project_id)
    return next((c["config"].get("property") for c in p["connections"] if c["kind"] == "gsc"), None)


def _window(anchor: str, days: int = model.WINDOW_DAYS) -> dict[str, str]:
    """Anchor günü pencerelere dahil EDİLMEZ (kısmi/gürültülü gün): önce [anchor-days, anchor),
    sonra [anchor+1, anchor+1+days)."""
    a = date.fromisoformat(anchor)
    before_start = a - timedelta(days=days)
    after_start = a + timedelta(days=1)
    after_end = after_start + timedelta(days=days)
    return {
        "before_start": before_start.isoformat(), "before_end": a.isoformat(),
        "after_start": after_start.isoformat(), "after_end": after_end.isoformat(),
    }


def _totals(db, project_id: int, property_: str, pages: list[str] | None, start: str, end: str) -> dict[str, Any]:
    """`pages=None` → site toplamı (gsc_site_totals); aksi halde o sayfalara ait toplam (gsc_page_daily)."""
    if pages is None:
        rows = db.query(
            "SELECT SUM(clicks) AS clicks, SUM(impressions) AS impressions, SUM(position*impressions) AS pos_w,"
            " COUNT(DISTINCT date) AS days FROM gsc_site_totals"
            " WHERE project_id=? AND property=? AND date>=? AND date<?",
            (project_id, property_, start, end))
    else:
        if not pages:
            return {"clicks": 0, "impressions": 0, "position": 0.0, "days": 0}
        placeholders = ",".join("?" for _ in pages)
        rows = db.query(
            "SELECT SUM(clicks) AS clicks, SUM(impressions) AS impressions, SUM(position*impressions) AS pos_w,"  # noqa: S608
            " COUNT(DISTINCT date) AS days FROM gsc_page_daily"
            f" WHERE project_id=? AND property=? AND date>=? AND date<? AND page IN ({placeholders})",
            (project_id, property_, start, end, *pages))
    r = rows[0] if rows else {}
    clicks = r.get("clicks") or 0
    impressions = r.get("impressions") or 0
    position = (r["pos_w"] / impressions) if impressions and r.get("pos_w") is not None else 0.0
    return {"clicks": clicks, "impressions": impressions, "position": round(position, 2), "days": r.get("days") or 0}


def _pct_change(before: float, after: float) -> float | None:
    if before == 0:
        return None
    return round((after - before) / before * 100, 1)


class Impact:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- görev listesi (ölçülebilir adaylar) ------------------------------------------------------
    def measurable_tasks(self, project_id: int) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        return self.db.query(
            "SELECT id, title_tr, completed_at FROM tasks"
            " WHERE project_id=? AND status='completed' AND completed_at IS NOT NULL"
            " ORDER BY completed_at DESC LIMIT 200",
            (project_id,))

    # --- ölçüm -------------------------------------------------------------------------------------
    def measure_task(self, task_id: int) -> dict[str, Any]:
        task = self.db.one(
            "SELECT id, project_id, title_tr, status, completed_at FROM tasks WHERE id=?", (task_id,))
        if task is None:
            raise ImpactError(f"Görev bulunamadı: {task_id}")
        if not task["completed_at"]:
            return {"measurable": False, "reason_tr": "Görev henüz tamamlanmadı; ölçülemiyor",
                    "task_id": task_id, "task_title_tr": task["title_tr"]}

        pages = self.db.query(
            "SELECT DISTINCT p.url FROM findings f JOIN pages p ON p.id=f.page_id"
            " WHERE f.task_id=? AND f.page_id IS NOT NULL", (task_id,))
        page_urls = [r["url"] for r in pages]
        if not page_urls:
            return {"measurable": False, "reason_tr": "Göreve bağlı, sayfa ile eşleşen bulgu yok; ölçülemiyor",
                    "task_id": task_id, "task_title_tr": task["title_tr"]}

        property_ = _gsc_property(self.svc, task["project_id"])
        if not property_:
            return {"measurable": False, "reason_tr": "Projeye bağlı bir Search Console mülkü yok; ölçülemiyor",
                    "task_id": task_id, "task_title_tr": task["title_tr"]}

        anchor = pacific_date(parse_iso(task["completed_at"]))
        win = _window(anchor)

        page_before = _totals(self.db, task["project_id"], property_, page_urls, win["before_start"], win["before_end"])
        page_after = _totals(self.db, task["project_id"], property_, page_urls, win["after_start"], win["after_end"])
        site_before = _totals(self.db, task["project_id"], property_, None, win["before_start"], win["before_end"])
        site_after = _totals(self.db, task["project_id"], property_, None, win["after_start"], win["after_end"])

        if page_before["days"] == 0 and page_after["days"] == 0:
            return {"measurable": False,
                    "reason_tr": "Bu sayfalar için pencerede hiç Search Console verisi yok; ölçülemiyor",
                    "task_id": task_id, "task_title_tr": task["title_tr"], "anchor_pacific_date": anchor}

        page_clicks_delta = _pct_change(page_before["clicks"], page_after["clicks"])
        site_clicks_delta = _pct_change(site_before["clicks"], site_after["clicks"])
        relative_clicks_delta = (
            round(page_clicks_delta - site_clicks_delta, 1)
            if page_clicks_delta is not None and site_clicks_delta is not None else None
        )

        return {
            "measurable": True,
            "task_id": task_id,
            "task_title_tr": task["title_tr"],
            "anchor_pacific_date": anchor,
            "window_days": model.WINDOW_DAYS,
            "page_count": len(page_urls),
            "window": win,
            "page": {"before": page_before, "after": page_after, "clicks_delta_pct": page_clicks_delta},
            "site_control": {"before": site_before, "after": site_after, "clicks_delta_pct": site_clicks_delta},
            "relative_clicks_delta_pct": relative_clicks_delta,
            "partial_window_tr": (
                "Pencere kısmi: öncesi veya sonrası için 28 günün tamamı için veri yok"
                if page_before["days"] < model.WINDOW_DAYS or page_after["days"] < model.WINDOW_DAYS else None
            ),
            "language_note_tr": "Bu sayılar değişiklik sonrası dönemde ölçülmüştür; nedensellik iddiası içermez.",
        }

    # --- takvim notları ------------------------------------------------------------------------------
    def calendar_notes(self, project_id: int) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        rows = self.db.query(
            "SELECT id, project_id, kind, date_start, date_end, title_tr, note_tr, source, created_at"
            " FROM impact_calendar_notes WHERE project_id IS NULL OR project_id=?"
            " ORDER BY date_start", (project_id,))
        for r in rows:
            r["kind_tr"] = model.CALENDAR_KIND_TR.get(r["kind"], r["kind"])
            r["source_tr"] = model.CALENDAR_SOURCE_TR.get(r["source"], r["source"])
        fixed_dates = {(r["date_start"], r["kind"]) for r in rows if r["source"] == "fixed"}
        fixed = model.FIXED_RAMADAN_HAJJ if self.svc.settings.get("impact.islamic_calendar") else ()
        for f in fixed:
            if (f["date_start"], f["kind"]) in fixed_dates:
                continue
            rows.append({
                "id": None, "project_id": None, "kind": f["kind"], "date_start": f["date_start"],
                "date_end": f["date_end"], "title_tr": f["title_tr"] + " (yaklaşık)", "note_tr": None,
                "source": "fixed", "created_at": None,
                "kind_tr": model.CALENDAR_KIND_TR.get(f["kind"], f["kind"]),
                "source_tr": model.CALENDAR_SOURCE_TR["fixed"],
            })
        # Faz 56: projede yapılmış SEO çalışmaları önce/sonra okumasında işaret olarak görünür (saklanmaz, türetilir).
        for w in self.svc.seowork.impact_notes(project_id):
            rows.append({
                "id": None, "project_id": project_id, "kind": "seo_work", "date_start": w["work_date"],
                "date_end": None, "title_tr": w["title"], "note_tr": w["note"], "source": "seo_work",
                "created_at": None, "kind_tr": model.CALENDAR_KIND_TR["seo_work"],
                "source_tr": model.CALENDAR_SOURCE_TR["seo_work"],
            })
        rows.sort(key=lambda r: r["date_start"])
        return rows

    def add_calendar_note(self, project_id: int | None, *, kind: str, date_start: str, date_end: str | None,
                           title_tr: str, note_tr: str | None = None) -> dict[str, Any]:
        if kind not in model.CALENDAR_KIND_TR or kind == "seo_work":
            raise ImpactError(f"Geçersiz takvim notu türü: {kind}")
        if not title_tr.strip():
            raise ImpactError("Başlık boş olamaz")
        if project_id is not None:
            self.svc.projects.get(project_id)
        now = now_iso()
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO impact_calendar_notes(project_id, kind, date_start, date_end, title_tr, note_tr,"
                " source, created_at) VALUES (?, ?, ?, ?, ?, ?, 'manual', ?)",
                (project_id, kind, date_start, date_end, title_tr.strip(), note_tr, now))
            note_id = int(cur.lastrowid)
        self.svc.audit.record("impact.calendar_note.add", f"Takvim notu eklendi: {title_tr.strip()}",
                               actor_type="user", actor="kullanici", entity_type="impact_calendar_note",
                               entity_id=note_id, project_id=project_id,
                               details={"kind": kind, "date_start": date_start, "date_end": date_end})
        return self.db.one("SELECT * FROM impact_calendar_notes WHERE id=?", (note_id,))
