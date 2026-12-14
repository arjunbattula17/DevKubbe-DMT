# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sitemap/İndeksleme servisi: üçgenleme (dört uyumsuzluk kategorisi) ve IndexNow onay akışı.

Sitemap ağacı, ayrıştırma hataları ve robots.txt zaten Faz 4'te toplanıp `sitemaps`/`sitemap_urls`/
`robots_snapshots` ve `pages.in_sitemap`/`pages.in_gsc`/`pages.state` içinde duruyor
(bkz. pcc.crawl.runner._read_sitemaps, _upsert_pages). Bu servis ağ erişimi yapmaz; yalnızca mevcut
veriyi çaprazlar.
"""

from __future__ import annotations

import contextlib
import json
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from pcc.sitemaps.model import INDEXNOW_SUBMISSION_STATUS_TR, TRIANGULATION_KINDS
from pcc.timeutil import iso, now_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

_SAMPLE_LIMIT = 50
_STALE_DAYS = 7  # Faz 26: bu süreden eski fetched_at "eski" sayılır
_RETIRED_GAP = timedelta(days=1)


def retired_sitemap_urls(db: Any, project_id: int) -> set[str]:
    """Artık hiçbir yerden gösterilmeyen eski sitemap kayıtları. Tarayıcı her geçişte yalnız robots.txt'teki,
    motorlarda kayıtlı, dizin sitemap'inde listelenen ve /sitemap.xml adreslerini okur; listeden çıkan adresin satırı
    silinmeden (kural 2) son okunduğu durumda kalır. Son okumadan bir günden eskiyse ve robots.txt'te ya da bir motorda
    kayıtlı değilse sorun sayılmaz: 404 hata ve "eski" uyarısı her gün yeniden açılıyordu (iki sitede)."""
    rows = db.query("SELECT url, fetched_at FROM sitemaps WHERE project_id=?", (project_id,))
    last = max((r["fetched_at"] or "" for r in rows), default="")
    if not last:
        return set()
    cutoff = iso(datetime.fromisoformat(last.replace("Z", "+00:00")) - _RETIRED_GAP)
    referenced = {r["path"] for r in db.query("SELECT DISTINCT path FROM engine_sitemaps WHERE project_id=?",
                                               (project_id,))}
    for r in db.query("SELECT sitemaps_json FROM robots_snapshots WHERE id IN (SELECT max(id) FROM robots_snapshots"
                      " WHERE project_id=? GROUP BY host)", (project_id,)):
        with contextlib.suppress(ValueError, TypeError):
            referenced |= {str(u).strip() for u in json.loads(r["sitemaps_json"] or "[]")}
    return {r["url"] for r in rows
            if r["fetched_at"] and r["fetched_at"] < cutoff and r["url"].strip() not in referenced}

# Faz 63: sitemap'e girmesi beklenen sayfa — sorgu parametresi yok, son anlamlı sürümü noindex değil ve canonical'ı
# başka adresi göstermiyor. Bunlar sitemap dışında olmalı; "sitemap'te yok" diye sayılmazlar (iki sitenin
# denetiminde sayıları yüzlerce şişiriyordu). Görüntüsü olmayan sayfa aday sayılır (bilinmeyen = uyarı).
SITEMAP_CANDIDATE_SQL = (
    "p.url NOT LIKE '%?%' AND NOT EXISTS (SELECT 1 FROM page_snapshots cs WHERE cs.id=p.current_snapshot_id AND ("
    "lower(coalesce(json_extract(cs.fields_json, '$.robots'), '')) LIKE '%noindex%'"
    " OR lower(coalesce(json_extract(cs.fields_json, '$.x_robots'), '')) LIKE '%noindex%'"
    " OR (coalesce(json_array_length(cs.fields_json, '$.canonical'), 0) > 0"
    " AND json_extract(cs.fields_json, '$.canonical[0]') <> p.url)))")

# kind -> (SQL koşulu, örnekleme için ek sıralama)
_QUERIES = {
    "sitemap_unreachable": "p.in_sitemap=1 AND p.state IN ('error', 'blocked', 'removed')",
    "crawled_not_sitemap": f"p.in_sitemap=0 AND p.state='ok' AND {SITEMAP_CANDIDATE_SQL}",
    "gsc_not_sitemap": "p.in_gsc=1 AND p.in_sitemap=0",
    "sitemap_not_gsc": "p.in_sitemap=1 AND p.in_gsc=0 AND p.state='ok' AND NOT EXISTS (SELECT 1 FROM"
                       " url_inspection_latest l WHERE l.project_id=p.project_id AND l.url=p.url AND"
                       " l.inspected_at IS NOT NULL)",
    # Faz 19: URL Denetimi sonucu biliniyorsa kesin bilgi (PCC ya da gsc-panel'in kendi denetimi).
    "sitemap_not_indexed": "p.in_sitemap=1 AND p.state='ok' AND EXISTS (SELECT 1 FROM url_inspection_latest l"
                           " WHERE l.project_id=p.project_id AND l.url=p.url AND l.inspected_at IS NOT NULL AND"
                           " coalesce(l.verdict, '')<>'PASS')",
}


class SitemapsServiceError(ValueError):
    pass


class Sitemaps:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- üçgenleme ------------------------------------------------------------------------------
    def triangulation(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        categories = []
        for kind, meta in TRIANGULATION_KINDS.items():
            where = _QUERIES[kind]
            count = int(self.db.scalar(f"SELECT count(*) FROM pages p WHERE p.project_id=? AND ({where})",  # noqa: S608
                                       (project_id,)) or 0)
            sample = self.db.query(
                f"SELECT p.id, p.url, p.state, p.last_status, p.in_sitemap, p.in_gsc FROM pages p"  # noqa: S608
                f" WHERE p.project_id=? AND ({where}) ORDER BY p.url LIMIT ?",
                (project_id, _SAMPLE_LIMIT))
            categories.append({"kind": kind, "title_tr": meta["title_tr"], "detail_tr": meta["detail_tr"],
                               "count": count, "sample": sample, "truncated": count > len(sample)})
        return {"project_id": project_id, "categories": categories}

    # --- sağlık kontrolü (Faz 26) -----------------------------------------------------------------
    def check_health(self, project_id: int) -> list[dict[str, Any]]:
        """Sitemap yok/hata/eski. Hiç taranmamış (hiç sayfası olmayan) proje için 'yok' sayılmaz — bu, henüz
        tarama yapılmadığı anlamına gelir, sitemap sorunuyla karıştırılmaz. Sağlıklıysa boş liste döner."""
        has_pages = bool(self.db.scalar("SELECT 1 FROM pages WHERE project_id=? LIMIT 1", (project_id,)))
        if not has_pages:
            return []
        rows = self.db.query("SELECT url, status, errors_json, fetched_at FROM sitemaps WHERE project_id=?",
                             (project_id,))
        if not rows:
            return [{"kind": "missing", "url": None, "detail_tr": "Hiç sitemap bulunamadı"}]
        stale_before = iso(utcnow() - timedelta(days=_STALE_DAYS))
        retired = retired_sitemap_urls(self.db, project_id)
        problems = []
        for r in rows:
            if r["url"] in retired:
                continue
            if r["status"] is not None and not (200 <= r["status"] < 300):
                problems.append({"kind": "error", "url": r["url"], "detail_tr": f"HTTP {r['status']}"})
            elif r["errors_json"] not in ("[]", "", None):
                problems.append({"kind": "error", "url": r["url"], "detail_tr": "Ayrıştırma hatası"})
            elif not r["fetched_at"] or r["fetched_at"] < stale_before:
                problems.append({"kind": "stale", "url": r["url"], "detail_tr": "Uzun süredir yenilenmedi"})
        return problems

    def notify_health(self, project_id: int) -> None:
        """`check_health` sonucunu tek özet bildirime çevirir (günlük senkrondan çağrılır). Aynı gün içinde
        tekrarlanan taramalar dedupe_key ile tek bildirime düşer."""
        problems = self.check_health(project_id)
        if not problems:
            return
        name = self.svc.projects.get(project_id)["name"]
        if any(p["kind"] == "missing" for p in problems):
            title = f"{name}: sitemap bulunamadı"
        else:
            n_err = sum(1 for p in problems if p["kind"] == "error")
            n_stale = sum(1 for p in problems if p["kind"] == "stale")
            parts = [s for s in (f"{n_err} hata" if n_err else "", f"{n_stale} eski" if n_stale else "") if s]
            title = f"{name}: sitemap sorunu ({', '.join(parts)})"
        self.svc.notifications.create(
            "sitemaps.health", title, severity="warning", project_id=project_id,
            dedupe_key=f"sitemaps.health:{project_id}:{now_iso()[:10]}", dedupe_hours=20,
        )

    # --- IndexNow onay akışı ---------------------------------------------------------------------
    def _candidate_urls(self, project_id: int, sitemap_id: int | None) -> list[str]:
        if sitemap_id is not None:
            row = self.db.one("SELECT id FROM sitemaps WHERE id=? AND project_id=?", (sitemap_id, project_id))
            if row is None:
                raise SitemapsServiceError("Sitemap bu projeye ait değil")
            rows = self.db.query("SELECT url FROM sitemap_urls WHERE sitemap_id=?", (sitemap_id,))
        else:
            rows = self.db.query("SELECT url FROM pages WHERE project_id=? AND in_sitemap=1 AND state='ok'",
                                 (project_id,))
        return [r["url"] for r in rows]

    def request_indexnow_submission(self, project_id: int, sitemap_id: int | None = None) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        urls = self._candidate_urls(project_id, sitemap_id)
        if not urls:
            raise SitemapsServiceError("Gönderilecek adres bulunamadı")
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO indexnow_submissions(project_id, sitemap_id, url_count, status, requested_at)"
                " VALUES (?, ?, ?, 'pending_approval', ?)", (project_id, sitemap_id, len(urls), now))
            new_id = c.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        self.svc.audit.record("indexnow.submission.request",
                              f"IndexNow gönderim onayı istendi ({len(urls)} adres)", actor_type="user",
                              actor="kullanici", entity_type="indexnow_submission", entity_id=new_id,
                              project_id=project_id, risk="B",
                              details={"sitemap_id": sitemap_id, "url_count": len(urls)})
        return self._decorate(self.db.one("SELECT * FROM indexnow_submissions WHERE id=?", (new_id,)))

    def decide_indexnow_submission(self, submission_id: int, approve: bool, *, decided_by: str,
                                   note_tr: str | None = None) -> dict[str, Any]:
        now = now_iso()
        with self.db.tx() as c:
            row = c.execute("SELECT id, status, project_id FROM indexnow_submissions WHERE id=?",
                            (submission_id,)).fetchone()
            if row is None:
                raise SitemapsServiceError("Gönderi isteği bulunamadı")
            if row["status"] != "pending_approval":
                raise SitemapsServiceError("Bu istek zaten karara bağlanmış")
            status = "approved" if approve else "rejected"
            c.execute("UPDATE indexnow_submissions SET status=?, decided_at=?, decided_by=?, note_tr=? WHERE id=?",
                      (status, now, decided_by, note_tr, submission_id))
        karar_tr = "onaylandı" if approve else "reddedildi"
        self.svc.audit.record("indexnow.submission.decide", f"IndexNow gönderimi {karar_tr}",
                              actor_type="user", actor=decided_by, entity_type="indexnow_submission",
                              entity_id=submission_id, project_id=row["project_id"], risk="B",
                              details={"approve": approve})
        return self._decorate(self.db.one("SELECT * FROM indexnow_submissions WHERE id=?", (submission_id,)))

    def list_indexnow_submissions(self, project_id: int) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM indexnow_submissions WHERE project_id=? ORDER BY requested_at DESC",
                             (project_id,))
        return [self._decorate(r) for r in rows]

    @staticmethod
    def _decorate(row: dict[str, Any]) -> dict[str, Any]:
        row["status_tr"] = INDEXNOW_SUBMISSION_STATUS_TR.get(row["status"], row["status"])
        return row
