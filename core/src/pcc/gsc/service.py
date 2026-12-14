# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console servisi: senkronizasyon, fırsat listesi, karşılaştırma, kota, sitemap onay akışı.

Faz 29: Trafik sayfası için saatlik "yeni gün geldi mi?" kontrolü (gsc-panel zamanlayıcısının karşılığı), uzun
dönem geçmişinin bir kez çekilmesi, veri gelişi kaydı/bildirimi, dizin geçmişi ve yeni site uyarısı bildirimleri.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from pcc.gsc import compare, model, opportunities, panel, quota
from pcc.gsc.client import GscAuthError, GscClient, GscError
from pcc.gsc.ingest import (
    ingest_dim_daily,
    ingest_page_daily,
    ingest_page_query,
    ingest_query_daily,
    ingest_site_totals,
)
from pcc.i18n import tr_day, tr_int
from pcc.timeutil import now_iso, pacific_date, parse_iso, tr_now, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

BACKFILL_DAYS = 480        # Search Console ~16 ay geriye veri verir (gsc-panel `gecmis_gun`)
REFRESH_DAYS = 10          # saatlik kontrolde yeniden çekilen son günler (geç gelen düzeltmeler de yakalanır)
ARRIVAL_WAIT_HOURS = 12    # motora yeni gün geldikten sonra o motor için bekleme (gsc-panel ile aynı)
REFRESH_ENGINES = ("google", "bing")  # Yandex günlük trafik okunmuyor (bkz. panel.py)


class GscServiceError(ValueError):
    pass


def change_tr(cur: int, prev: int) -> str:
    """gsc-panel `fark_tr`: oran ve adet birlikte — ' (▲ %12, +133)'. Önceki değer yoksa boş."""
    if not prev:
        return ""
    pct = (cur - prev) / prev * 100
    diff = cur - prev
    return f" ({'▲' if pct >= 0 else '▼'} %{abs(pct):.0f}, {'+' if diff >= 0 else '−'}{tr_int(abs(diff))})"


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    row["kind_tr"] = model.OPPORTUNITY_KIND_TR.get(row["kind"], row["kind"])
    row["status_tr"] = model.OPPORTUNITY_STATUS_TR.get(row["status"], row["status"])
    row["detail"] = json.loads(row.pop("detail_json"))
    row["metrics"] = json.loads(row.pop("metrics_json"))
    return row


def _property_of(svc: Services, project_id: int) -> str:
    """Projenin Search Console mülkü: elle bağlanan, yoksa (Faz 29) İndeksleme eşitlemesinde alan adıyla eşleşen
    mülk — ornekbagis/ornekajans gibi elle bağlanmamış ama Google hesabında doğrulanmış projeler de senkronlanır."""
    svc.projects.get(project_id)  # proje yoksa ProjectNotFound (404)
    prop = svc.indexing.property_for(project_id)
    if not prop:
        raise GscServiceError("Bu projeye bağlı bir Search Console mülkü yok")
    return prop


class Gsc:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self._client_override: GscClient | None = None

    @property
    def client(self) -> GscClient:
        """Google hesabı bağlıysa gerçek istemci, değilse DisabledGscClient (testler kendi sahtesini atar)."""
        if self._client_override is not None:
            return self._client_override
        return self.svc.indexing.gsc_client()

    @client.setter
    def client(self, value: GscClient | None) -> None:
        self._client_override = value

    # --- senkronizasyon ---------------------------------------------------------------------------
    def sync_project(self, project_id: int, *, ctx: JobContext | None = None, days: int = 28) -> dict[str, Any]:
        property_ = _property_of(self.svc, project_id)
        today = pacific_date()
        start, end = compare.period_range(today, days)

        try:
            page_rows = self.client.analytics(property_, start, end, ["date", "page"])
            query_rows = self.client.analytics(property_, start, end, ["date", "query"])
            pq_rows = self.client.analytics(property_, start, end, ["page", "query"])
            country_rows = self.client.analytics(property_, start, end, ["date", "country"])
            device_rows = self.client.analytics(property_, start, end, ["date", "device"])
            site_rows = self.client.analytics(property_, start, end, ["date"])
        except GscError as exc:
            raise GscServiceError(str(exc)) from exc
        try:
            appearance_rows: list[dict[str, Any]] | None = self._appearance_daily(property_, start, end)
        except GscError as exc:  # yan kırılım: alınamazsa senkronun geri kalanı yine kaydedilir
            appearance_rows = None
            if ctx is not None:
                ctx.log(f"Arama görünümü kırılımı alınamadı: {exc}", "warning")
        try:
            n_sitemaps: int | None = self.svc.indexing.store_engine_sitemaps(
                project_id, "google", self.svc.indexing.google_sitemap_rows(self.client.list_sitemaps(property_)))
        except GscError as exc:
            n_sitemaps = None
            if ctx is not None:
                ctx.log(f"Google sitemap listesi alınamadı: {exc}", "warning")

        n_page = ingest_page_daily(self.db, project_id, property_, page_rows)
        n_query = ingest_query_daily(self.db, project_id, property_, query_rows)
        n_pq = ingest_page_query(self.db, project_id, property_, start, end,
                                 [{"page": r["page"], "query": r["query"], "clicks": r.get("clicks", 0),
                                   "impressions": r.get("impressions", 0), "ctr": r.get("ctr", 0.0),
                                   "position": r.get("position", 0.0)} for r in pq_rows])
        n_country = ingest_dim_daily(self.db, project_id, property_, "country",
                                     [{"date": r["date"], "value": r["country"], **r} for r in country_rows])
        n_device = ingest_dim_daily(self.db, project_id, property_, "device",
                                    [{"date": r["date"], "value": r["device"], **r} for r in device_rows])
        n_appearance = None if appearance_rows is None else ingest_dim_daily(
            self.db, project_id, property_, "searchAppearance", appearance_rows)
        n_site = ingest_site_totals(self.db, project_id, property_, site_rows)

        before = {r["fingerprint"] for r in self.db.query(
            "SELECT fingerprint FROM gsc_opportunities WHERE project_id=? AND property=? AND status='open' AND"
            " severity IN ('high', 'critical')", (project_id, property_))}
        found = opportunities.detect(self.db, project_id, property_, end_date=today, days=7)
        self._notify_new_opportunities(project_id, property_, before)
        if ctx is not None:
            ctx.log(f"Search Console senkronizasyonu: {property_} ({start}..{end})")
        return {
            "property": property_, "period": {"start": start, "end": end},
            "ingested": {"page_daily": n_page, "query_daily": n_query, "page_query": n_pq,
                        "country": n_country, "device": n_device, "search_appearance": n_appearance,
                        "site_totals": n_site, "sitemaps": n_sitemaps},
            "opportunities": found,
        }

    def _appearance_daily(self, property_: str, start: str, end: str) -> list[dict[str, Any]]:
        """Arama görünümü günlük kırılımı. Google bu boyutu tarihle birlikte gruplamaz (HTTP 400): önce dönemdeki
        türler alınır, sonra her tür süzgeçle tarihe göre istenir — 1 + tür sayısı istek (çoğu sitede 0-2 tür)."""
        rows: list[dict[str, Any]] = []
        for t in self.client.analytics(property_, start, end, ["searchAppearance"]):
            kind = t.get("searchAppearance")
            if not kind:
                continue
            for r in self.client.analytics(property_, start, end, ["date"], filters=[
                    {"dimension": "searchAppearance", "operator": "equals", "expression": kind}]):
                rows.append({**r, "value": kind})
        return rows

    def _notify_new_opportunities(self, project_id: int, property_: str, before: set[str]) -> None:
        """Az önce açılan (önceden açık olmayan) yüksek/kritik fırsatlar için TEK özet bildirim (Faz 26).
        Fırsatlar zaten `opportunities.detect` ile tespit ediliyordu ama hiçbiri bildirime dönüşmüyordu.
        'Yeni' olup olmadığı parmak izinin `before` kümesinde olup olmamasıyla belirlenir — zaman damgası
        karşılaştırması kullanılmaz (art arda senkronlarda aynı saniyeye düşme riski olmaz); zaten açık bir
        fırsatın yeniden görülmesi (yalnız last_seen_at güncellenir) bildirim üretmez, çözülmüşken yeniden
        açılan bir fırsat ise (parmak izi aynı ama durumu artık 'open') bilerek yeni sayılır."""
        rows = self.db.query(
            "SELECT fingerprint, severity FROM gsc_opportunities WHERE project_id=? AND property=? AND"
            " status='open' AND severity IN ('high', 'critical')", (project_id, property_))
        new_rows = [r for r in rows if r["fingerprint"] not in before]
        if not new_rows:
            return
        n_critical = sum(1 for r in new_rows if r["severity"] == "critical")
        n_high = len(new_rows) - n_critical
        name = self.svc.projects.get(project_id)["name"]
        self.svc.notifications.create(
            "gsc.opportunity_opened", f"{name}: {tr_int(len(new_rows))} yeni önemli fırsat",
            severity="critical" if n_critical else "warning",
            body_tr=f"{tr_int(n_critical)} kritik, {tr_int(n_high)} yüksek" if n_critical else None,
            project_id=project_id, entity_type="gsc_property", entity_id=property_,
            dedupe_key=f"gsc.opportunity_opened:{project_id}:{pacific_date()}", dedupe_hours=20,
        )

    # --- fırsatlar ---------------------------------------------------------------------------------
    def list_opportunities(self, project_id: int, *, status: str | None = "open",
                           kind: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        where, params = ["project_id=?"], [project_id]
        if status:
            where.append("status=?")
            params.append(status)
        if kind:
            where.append("kind=?")
            params.append(kind)
        rows = self.db.query(
            f"SELECT * FROM gsc_opportunities WHERE {' AND '.join(where)}"  # noqa: S608
            " ORDER BY severity='critical' DESC, severity='high' DESC, last_seen_at DESC LIMIT ?",
            (*params, limit),
        )
        return [_decorate(r) for r in rows]

    def transition_opportunity(self, opportunity_id: int, status: str) -> dict[str, Any]:
        if status not in model.OPPORTUNITY_STATUSES:
            raise GscServiceError(f"Geçersiz durum: {status}")
        now = now_iso()
        with self.db.tx() as c:
            row = c.execute("SELECT id FROM gsc_opportunities WHERE id=?", (opportunity_id,)).fetchone()
            if row is None:
                raise GscServiceError("Fırsat bulunamadı")
            resolved_at = now if status == "resolved" else None
            c.execute("UPDATE gsc_opportunities SET status=?, resolved_at=?, updated_at=? WHERE id=?",
                     (status, resolved_at, now, opportunity_id))
        return _decorate(self.db.one("SELECT * FROM gsc_opportunities WHERE id=?", (opportunity_id,)))

    # --- karşılaştırma -------------------------------------------------------------------------------
    def comparison(self, project_id: int, *, days: int = 28) -> dict[str, Any]:
        property_ = _property_of(self.svc, project_id)
        today = pacific_date()
        return compare.compare(self.db, project_id, property_, end_date=today, days=days)

    # --- kota -----------------------------------------------------------------------------------------
    def quota_status(self, project_id: int) -> dict[str, Any]:
        property_ = _property_of(self.svc, project_id)
        return {"property": property_, **quota.remaining(self.db, property_)}

    # --- sitemap onay akışı ----------------------------------------------------------------------------
    def request_sitemap_submission(self, project_id: int, sitemap_url: str) -> dict[str, Any]:
        property_ = _property_of(self.svc, project_id)
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO gsc_sitemap_submissions(project_id, property, sitemap_url, status, requested_at)"
                " VALUES (?, ?, ?, 'pending_approval', ?)",
                (project_id, property_, sitemap_url, now),
            )
            new_id = c.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        self.svc.audit.record("gsc.sitemap_submission.request", f"Google sitemap gönderim onayı istendi: {sitemap_url}",
                              actor_type="user", actor="kullanici", entity_type="gsc_sitemap_submission",
                              entity_id=new_id, project_id=project_id, risk="B")
        return self._decorate_submission(self.db.one("SELECT * FROM gsc_sitemap_submissions WHERE id=?", (new_id,)))

    def decide_sitemap_submission(self, submission_id: int, approve: bool, *, decided_by: str,
                                  note_tr: str | None = None) -> dict[str, Any]:
        now = now_iso()
        with self.db.tx() as c:
            row = c.execute("SELECT id, status FROM gsc_sitemap_submissions WHERE id=?",
                            (submission_id,)).fetchone()
            if row is None:
                raise GscServiceError("Gönderi isteği bulunamadı")
            if row["status"] != "pending_approval":
                raise GscServiceError("Bu istek zaten karara bağlanmış")
            status = "approved" if approve else "rejected"
            c.execute(
                "UPDATE gsc_sitemap_submissions SET status=?, decided_at=?, decided_by=?, note_tr=?"
                " WHERE id=?", (status, now, decided_by, note_tr, submission_id),
            )
        row = self.db.one("SELECT * FROM gsc_sitemap_submissions WHERE id=?", (submission_id,))
        self.svc.audit.record("gsc.sitemap_submission.decide",
                              f"Google sitemap gönderimi {'onaylandı' if approve else 'reddedildi'}: "
                              f"{row['sitemap_url']}", actor_type="user", actor=decided_by,
                              entity_type="gsc_sitemap_submission", entity_id=submission_id,
                              project_id=row["project_id"], risk="B", details={"approve": approve})
        if approve:
            return self.submit_sitemap(submission_id)
        return self._decorate_submission(row)

    def submit_sitemap(self, submission_id: int) -> dict[str, Any]:
        """Onaylanmış sitemap'i Google'a gerçekten gönderir (PUT sitemaps). Hata olursa durum 'approved' kalır,
        hata metni saklanır ve yeniden denenebilir."""
        row = self.db.one("SELECT * FROM gsc_sitemap_submissions WHERE id=?", (submission_id,))
        if row is None:
            raise GscServiceError("Gönderi isteği bulunamadı")
        if row["status"] != "approved":
            raise GscServiceError("Yalnızca onaylanmış istekler gönderilir")
        try:
            self.client.submit_sitemap(row["property"], row["sitemap_url"])
        except GscError as exc:
            with self.db.tx() as c:
                c.execute("UPDATE gsc_sitemap_submissions SET error_tr=? WHERE id=?", (str(exc), submission_id))
            self.svc.audit.record("gsc.sitemap_submission.submit", f"Google sitemap gönderilemedi: {exc}",
                                  entity_type="gsc_sitemap_submission", entity_id=submission_id,
                                  project_id=row["project_id"], risk="B", result="error")
        else:
            with self.db.tx() as c:
                c.execute("UPDATE gsc_sitemap_submissions SET status='submitted', submitted_at=?, error_tr=NULL"
                          " WHERE id=?", (now_iso(), submission_id))
            self.svc.audit.record("gsc.sitemap_submission.submit", f"Google'a sitemap gönderildi: "
                                  f"{row['sitemap_url']}", entity_type="gsc_sitemap_submission",
                                  entity_id=submission_id, project_id=row["project_id"], risk="B")
        return self._decorate_submission(self.db.one("SELECT * FROM gsc_sitemap_submissions WHERE id=?",
                                                     (submission_id,)))

    @staticmethod
    def _decorate_submission(row: dict[str, Any]) -> dict[str, Any]:
        row["status_tr"] = model.SITEMAP_SUBMISSION_STATUS_TR.get(row["status"], row["status"])
        return row

    def list_sitemap_submissions(self, project_id: int) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM gsc_sitemap_submissions WHERE project_id=? ORDER BY requested_at DESC",
            (project_id,),
        )
        return [self._decorate_submission(r) for r in rows]

    # --- Faz 29: Trafik sayfası ------------------------------------------------------------------------
    def _meta(self, key: str) -> str | None:
        value = self.db.scalar("SELECT value FROM app_meta WHERE key=?", (key,))
        return None if value is None else str(value)

    def _set_meta(self, key: str, value: str) -> None:
        with self.db.tx() as c:
            c.execute("INSERT INTO app_meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET"
                      " value=excluded.value", (key, value))

    def _visible_projects(self) -> list[dict[str, Any]]:
        """Arşivlenmemiş ve Search Console mülkü olan projeler: [{id, name, property}]."""
        out = []
        for p in self.db.query("SELECT id, name FROM projects WHERE status <> 'archived' ORDER BY id"):
            prop = self.svc.indexing.property_for(p["id"])
            if prop:
                out.append({**p, "property": prop})
        return out

    def backfill_project(self, project_id: int, *, force: bool = False) -> int | None:
        """Uzun dönem (90/180 gün, ~16 ay) grafikleri için günlük site toplamı geçmişi mülk başına BİR KEZ çekilir
        (tek istek; gsc-panel `gecmis_gun` karşılığı). Mülk değişirse yeniden çekilir. None = zaten çekilmişti."""
        prop = _property_of(self.svc, project_id)
        key = f"gsc.backfill.{project_id}"
        if not force and self._meta(key) == prop:
            return None
        end = pacific_date()
        start = (date.fromisoformat(end) - timedelta(days=BACKFILL_DAYS)).isoformat()
        try:
            rows = self.client.analytics(prop, start, end, ["date"])
        except GscError as exc:
            raise GscServiceError(str(exc)) from exc
        n = ingest_site_totals(self.db, project_id, prop, rows)
        self._set_meta(key, prop)
        return n

    def google_connected(self) -> bool:
        return self._client_override is not None or self.svc.indexing.google.connected()

    def _refresh_google(self) -> dict[str, Any]:
        """Görünen projelerin son günlerinin site toplamı (proje başına tek hafif istek)."""
        if not self.google_connected():
            return {"skipped": "Google hesabı bağlı değil"}
        end = pacific_date()
        start = (date.fromisoformat(end) - timedelta(days=REFRESH_DAYS)).isoformat()
        out: dict[str, Any] = {"projects": 0, "errors": []}
        for p in self._visible_projects():
            try:
                ingest_site_totals(self.db, p["id"], p["property"],
                                   self.client.analytics(p["property"], start, end, ["date"]))
                out["projects"] += 1
                self.svc.indexing._site_error("google", p["property"], None)
            except GscError as exc:
                out["errors"].append({"project_id": p["id"], "error_tr": str(exc)})
                self.svc.indexing._site_error("google", p["property"], str(exc))
                if isinstance(exc, GscAuthError):   # oturum düştüyse diğer projeleri denemenin anlamı yok
                    break
        return out

    def refresh(self, ctx: JobContext | None = None, *, force: bool = False) -> dict[str, Any]:
        """Saatlik hafif kontrol (gsc-panel zamanlayıcısının "yeni gün geldi mi?" adımı): motor başına, yeni gün
        gelene kadar saatte bir son günler çekilir; geldikten sonra o motor için 12 saat beklenir (force: beklemeden).
        Google yeni gün getirdiyse tam senkron (sayfa/sorgu verisi, fırsatlar, sitemap) kuyruğa alınır."""
        out: dict[str, Any] = {"checked": [], "skipped": {}, "arrived": [], "errors": []}
        since = utcnow() - timedelta(hours=ARRIVAL_WAIT_HOURS)
        for engine in REFRESH_ENGINES:
            last = self.db.scalar("SELECT max(detected_at) FROM gsc_data_arrivals WHERE engine=? AND source='pcc'",
                                  (engine,))
            if not force and last and parse_iso(str(last)) > since:
                out["skipped"][engine] = "Bugünün verisi zaten geldi"
                continue
            res = self._refresh_google() if engine == "google" else self.svc.indexing.refresh_bing_traffic()
            if res.get("skipped"):
                out["skipped"][engine] = res["skipped"]
                continue
            out["checked"].append(engine)
            out["errors"] += [{**e, "engine": engine} for e in res.get("errors") or []]
        if out["checked"]:
            out["arrived"] = self.detect_arrivals(out["checked"])
        if any(a["engine"] == "google" for a in out["arrived"]):
            # Günlük planla aynı anahtar: ikisi aynı anda kuyruktaysa senkron bir kez çalışır.
            self.svc.queue.enqueue("gsc.sync_all", dedupe_key="schedule:gsc.sync_all",
                                   title_tr="Search Console: tüm projeler senkronu (yeni veri geldi)")
        if out["arrived"]:
            self.notify_site_warnings()
        if ctx is not None:
            for e in out["errors"]:
                ctx.log(f"{panel.ENGINE_TR[e['engine']]}: {e['error_tr']}", "warning")
        return out

    def detect_arrivals(self, engines: list[str]) -> list[dict[str, Any]]:
        """Motorun son veri günü ilerlediyse yeni günün geldiği an kaydedilir ve bildirilir (gsc-panel `veri_gelis`
        + "yeni veri" olayı). Veriyi hangi işin çektiğinden bağımsızdır: son bilinen gün app_meta'da tutulur. İlk
        çalıştırmada yalnız başlangıç noktası yazılır (eski günler "yeni" sayılmaz)."""
        lasts = panel.engine_last_dates(self.svc)
        now = now_iso()
        found: list[dict[str, Any]] = []
        for engine in engines:
            checked_key = f"gsc.arrival.checked_at.{engine}"
            previous_check = self._meta(checked_key)
            self._set_meta(checked_key, now)
            last = lasts.get(engine)
            if not last:
                continue
            key = f"gsc.arrival.last_date.{engine}"
            known = self._meta(key)
            if known is not None and last <= known:
                continue
            self._set_meta(key, last)
            if known is None:
                continue
            with self.db.tx() as c:
                c.execute("INSERT OR IGNORE INTO gsc_data_arrivals(engine, date, previous_date, detected_at,"
                          " previous_check_at, source) VALUES (?, ?, ?, ?, ?, 'pcc')",
                          (engine, last, known, now, previous_check))
            found.append({"engine": engine, "date": last, "previous_date": known})
            self._notify_arrival(engine, last, known)
        return found

    def _notify_arrival(self, engine: str, day: str, previous_day: str) -> None:
        totals = panel.engine_day_totals(self.svc, engine, [day, previous_day])
        (c1, i1), (c0, i0) = totals[day], totals[previous_day]
        gap = (date.fromisoformat(day) - date.fromisoformat(previous_day)).days
        self.svc.notifications.create(
            "gsc.data_arrived", f"{panel.ENGINE_TR[engine]}: yeni veri {tr_day(day)}"
            + (f" (+{gap} gün)" if gap > 1 else ""),
            body_tr=f"{tr_int(c1)} tıklama{change_tr(c1, c0)} · {tr_int(i1)} gösterim{change_tr(i1, i0)}"
                    f" — bir önceki veri gününe ({tr_day(previous_day)}) göre",
            entity_type="engine", entity_id=engine, dedupe_key=f"gsc.data_arrived:{engine}:{day}", dedupe_hours=72)

    def snapshot_index_history(self) -> int:
        """Google URL Denetimi özetinin bugünkü (Türkiye takvim günü) kaydı — gsc-panel `indeks_gecmis`. Gün içinde
        tekrar çağrılırsa o günün kaydı güncellenir."""
        today = tr_now().date().isoformat()
        counts = panel.inspection_counts(self.db)
        rows = [(p["id"], today, s["indexed"], s["inspected"], s["total"], now_iso())
                for p in self._visible_projects() if (s := counts.get(p["id"])) and s["total"]]
        if rows:
            with self.db.tx() as c:
                c.executemany(
                    "INSERT INTO gsc_index_history(project_id, date, indexed, inspected, total, source, recorded_at)"
                    " VALUES (?, ?, ?, ?, ?, 'pcc', ?) ON CONFLICT(project_id, date) DO UPDATE SET"
                    " indexed=excluded.indexed, inspected=excluded.inspected, total=excluded.total, source='pcc',"
                    " recorded_at=excluded.recorded_at", rows)
        return len(rows)

    def notify_site_warnings(self) -> int:
        """gsc-panel `uyarilari_isle`: yeni ortaya çıkan kritik/ciddi site uyarıları (28 gün, tüm motorlar) bildirime
        dönüşür. Uyarı sürdükçe tekrar yazılmaz; düzelip yeniden çıkarsa yeniden bildirilir. İlk çalıştırmada
        yalnız mevcut uyarılar kaydedilir (eski uyarılar toplu bildirim olmasın)."""
        view = panel.overview(self.svc, 28, "all")
        if view.get("empty"):
            return 0
        current = {f"{s['project_id']}|{w['code']}": (s, w) for s in view["sites"] for w in s["warnings"]
                   if w["level"] in ("critical", "serious")}
        stored = self._meta("gsc.site_warnings")
        self._set_meta("gsc.site_warnings", json.dumps(sorted(current)))
        if stored is None:
            return 0
        before = set(json.loads(stored))
        n = 0
        for key, (s, w) in current.items():
            if key in before:
                continue
            critical = w["level"] == "critical"
            self.svc.notifications.create(
                "gsc.site_warning", f"{s['name']}: {w['text']}", severity="error" if critical else "warning",
                body_tr="Kritik uyarı" if critical else "Ciddi uyarı", project_id=s["project_id"],
                entity_type="engine", entity_id=w["engine"], dedupe_key=f"gsc.site_warning:{key}", dedupe_hours=20)
            n += 1
        return n
