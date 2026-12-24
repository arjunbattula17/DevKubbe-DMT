# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GSC "Sayfa dizine ekleme" nedenleri: kayıt, teşhis, "Sorunu çöz", "Düzeltmeyi uygula" (Faz 35).

Chrome okuması Faz 34'teki `_store_google_report` tarafından her sabah tetiklenir; bu modül okunan nedenleri
ve örnek adresleri kalıcı tablolara yazar (`store`), mevcut verilerle teşhis eder (`diagnose`) ve kullanıcının
"sorunu çöz" / "düzeltmeyi uygula" isteklerini yürütür. Google'ın dizine ekleme kotasına giren adaylar
(discovered-not-indexed) burada ayrıca bir parti oluşturmaz: mevcut günlük `indexing.auto_index` işi bunları
zaten kapsar (bkz. `indexing/service.py` docstring'i) — burada yalnız durumu `cozuluyor` işaretlenir.
Faz 63'ten beri crawled-not-indexed kuyruğa girmez; içerik görevi açılır (bkz. reasons.py).
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

from pcc.agents.hub import AgentUnavailable
from pcc.context import resolve_actor
from pcc.indexing import reasons as catalog
from pcc.indexing.chrome import validation_state_from_text
from pcc.timeutil import now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.indexing.reasons")

# Search Console örnek tablosundaki simge düğmelerinin yazı tipi glifleri (Unicode özel kullanım alanı) adres
# hücresinin metnine karışıyordu (2026-12-17: 7.307 adresin 6.839'u U+E14D U+E89E U+E8B6 ile bitiyordu).
_PRIVATE_USE = re.compile(r"[\uE000-\uF8FF]")


def clean_example_url(url: str | None) -> str | None:
    """Okunan örnek adresten görünmez simge karakterlerini ve baş/son boşluğu atar."""
    if not url:
        return None
    return _PRIVATE_USE.sub("", url).strip() or None


MAX_LIVE_CHECK_URLS = 50
STALE_DIAGNOSIS_DAYS = 3
NO_PAGES_TR = "Search Console'da bu nedende sayfa yok (0 sayfa) — görev açılmadı"
NO_URLS_TR = ("Örnek adresler Search Console'dan henüz okunamadı — görev açılmadı, Claude'a gönderilmedi."
              " 'Raporu şimdi oku' ile yeniden okuyun.")
CLAUDE_NO_URLS_TR = ("Claude'a gönderilecek adres yok: seçilen nedenlerin örnek adresleri Search Console'dan"
                     " henüz okunamadı. Önce 'Raporu şimdi oku'ya basın.")


class ReasonsError(ValueError):
    pass


class GscReasons:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # ==== Faz 34 okumasının yazdığı yer ======================================================================
    def store(self, project_id: int, property_: str, result: dict[str, Any]) -> None:
        """Okunan nedenleri ve (varsa) örnek adresleri `gsc_index_reasons`/`gsc_index_reason_urls`'a yazar.
        Rapordan kalkan neden/adres silinmez, `in_report`/`present` sıfırlanır (kural 2)."""
        now = now_iso()
        rdate = result.get("report_date")
        seen_keys: set[str] = set()
        for row in result.get("nedenler") or []:
            text = row.get("neden") or ""
            entry = catalog.catalog_entry(text)
            key = entry.key if entry else f"bilinmiyor:{catalog.normalize_reason_text(text)}"
            seen_keys.add(key)
            existing = self.db.one(
                "SELECT id, task_id, pcc_state, in_report FROM gsc_index_reasons WHERE project_id=? AND"
                " reason_key=?", (project_id, key))
            if not existing and entry:
                # Katalog sonradan güncellenip bu metni artık tanıyorsa (bkz. reasons.py 2026-10-19), eski
                # "bilinmiyor:<normalize edilmiş metin>" satırını yeniden anahtarla — yoksa her katalog
                # güncellemesinde eski satır çöp "düzeldi" kaydı olarak kalır, yenisi sıfırdan açılır.
                stale_key = f"bilinmiyor:{catalog.normalize_reason_text(text)}"
                stale = self.db.one(
                    "SELECT id FROM gsc_index_reasons WHERE project_id=? AND reason_key=?",
                    (project_id, stale_key))
                if stale:
                    with self.db.tx() as c:
                        c.execute("UPDATE gsc_index_reasons SET reason_key=? WHERE id=?", (key, stale["id"]))
                    existing = self.db.one(
                        "SELECT id, task_id, pcc_state, in_report FROM gsc_index_reasons WHERE id=?",
                        (stale["id"],))
            if existing:
                # Daha önce rapordan düşüp 'duzeldi' işaretlenen bir neden yeniden rapora girerse (regresyon)
                # durum sessizce 'duzeldi' kalmasın (kural 6) — yeniden açılır ve kullanıcı bilgilendirilir.
                regressed = existing["in_report"] == 0 and existing["pcc_state"] == "duzeldi"
                new_state = "acik" if regressed else existing["pcc_state"]
                with self.db.tx() as c:
                    c.execute(
                        "UPDATE gsc_index_reasons SET reason_tr=?, source=?, page_count=?, report_date=?,"
                        " read_at=?, in_report=1, pcc_state=?, updated_at=? WHERE id=?",
                        (text, row.get("kaynak"), row.get("adet"), rdate, now, new_state, now, existing["id"]))
                reason_id = int(existing["id"])
                if regressed:
                    self._notify_regression(project_id, reason_id, text)
            else:
                with self.db.tx() as c:
                    cur = c.execute(
                        "INSERT INTO gsc_index_reasons(project_id, property, reason_key, reason_tr, source,"
                        " page_count, report_date, read_at, in_report, pcc_state, created_at, updated_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'acik', ?, ?)",
                        (project_id, property_, key, text, row.get("kaynak"), row.get("adet"), rdate, now, now,
                         now))
                    reason_id = int(cur.lastrowid)
            self._store_examples(reason_id, row.get("ornekler") or [], now)
        # Rapordan kalkan nedenler: silinmez, in_report=0 ve (hâlâ açıksa) pcc_state='duzeldi'.
        for row in self.db.query("SELECT id, reason_key, pcc_state FROM gsc_index_reasons WHERE project_id=?",
                                 (project_id,)):
            if row["reason_key"] in seen_keys:
                continue
            with self.db.tx() as c:
                new_state = "duzeldi" if row["pcc_state"] not in ("duzeldi",) else row["pcc_state"]
                c.execute("UPDATE gsc_index_reasons SET in_report=0, pcc_state=?, updated_at=? WHERE id=?",
                          (new_state, now, row["id"]))

    def _notify_regression(self, project_id: int, reason_id: int, reason_tr: str) -> None:
        """Düzelmiş görünen bir neden yeniden rapora düştüğünde bildirim ve denetim kaydı oluşturur; daha
        önce onaylı bir 'düzeltmeyi uygula' varsa kullanıcıya bunun hatırlatılması için mesaja eklenir."""
        project = self.svc.projects.get(project_id)
        had_fix = bool(self.db.scalar(
            "SELECT count(*) FROM gsc_fix_actions WHERE reason_id=? AND kind='dogrula' AND status='tamam'",
            (reason_id,)))
        body = ("Bu neden için düzeltme daha önce uygulanmış ve Search Console'a gönderilmişti; sayfalar"
                " yeniden rapora düştü." if had_fix else
                "Bu neden düzelmiş görünüyordu; sayfalar yeniden rapora düştü.")
        self.svc.notifications.create(
            "gsc.reason_regressed", f"{project['name']}: \"{reason_tr}\" nedeni yeniden ortaya çıktı",
            severity="warning", body_tr=body, project_id=project_id, entity_type="gsc_index_reason",
            entity_id=reason_id, dedupe_key=f"gsc.reason_regressed:{reason_id}", dedupe_hours=20)
        self.svc.audit.record(
            "gsc.reason_regressed", f"{project['name']}: \"{reason_tr}\" nedeni düzeldi sonrası yeniden"
            " rapora girdi", entity_type="gsc_index_reason", entity_id=reason_id, project_id=project_id,
            risk="B", details={"had_applied_fix": had_fix})

    def store_reason_detail(self, reason_id: int, result: dict[str, Any]) -> None:
        """`requester.read_reason` sonucunu yazar: ilk tespit, doğrulama durumu, item_key, örnek adresler."""
        now = now_iso()
        validation_tr = result.get("dogrulama_metni")
        with self.db.tx() as c:
            c.execute(
                "UPDATE gsc_index_reasons SET item_key=coalesce(?, item_key), first_detected=coalesce(?,"
                " first_detected), validation_tr=?, validation_state=?, examples_total=?, updated_at=?"
                " WHERE id=?",
                (result.get("item_key"), result.get("ilk_tespit"), validation_tr,
                 validation_state_from_text(validation_tr), result.get("etkilenen"), now, reason_id))
        examples = [{"url": e.get("url"), "son_tarama": e.get("son_tarama")} for e in result.get("ornekler") or []]
        self._store_examples(reason_id, examples, now, authoritative=True)

    def _store_examples(self, reason_id: int, examples: list[dict[str, Any]], now: str, *,
                        authoritative: bool = False) -> None:
        """`authoritative=True`: bu liste nedenin TÜM örneklerini temsil eder (drilldown okuması) — artık
        listede olmayan adres `present=0` olur. `authoritative=False`: özet okumasından gelen kısmi veridir
        (Faz 34 özetinde örnek yok); boşsa hiçbir şey değiştirilmez."""
        if not examples and not authoritative:
            return
        seen_urls: set[str] = set()
        with self.db.tx() as c:
            for ex in examples:
                url = clean_example_url(ex.get("url"))
                if not url:
                    continue
                seen_urls.add(url)
                last_crawled = ex.get("son_tarama")
                existing = c.execute("SELECT id FROM gsc_index_reason_urls WHERE reason_id=? AND url=?",
                                     (reason_id, url)).fetchone()
                if existing:
                    c.execute("UPDATE gsc_index_reason_urls SET last_crawled=?, last_seen=?, present=1"
                              " WHERE id=?", (last_crawled, now, existing["id"]))
                else:
                    c.execute("INSERT INTO gsc_index_reason_urls(reason_id, url, last_crawled, first_seen,"
                              " last_seen, present) VALUES (?, ?, ?, ?, ?, 1)",
                              (reason_id, url, last_crawled, now, now))
            c.execute("UPDATE gsc_index_reasons SET examples_read=? WHERE id=?", (len(seen_urls), reason_id))
            for row in c.execute("SELECT id, url FROM gsc_index_reason_urls WHERE reason_id=?",
                                 (reason_id,)).fetchall():
                if row["url"] not in seen_urls:
                    c.execute("UPDATE gsc_index_reason_urls SET present=0 WHERE id=?", (row["id"],))

    # ==== Teşhis ==============================================================================================
    def diagnose(self, project_id: int, reason_id: int | None = None) -> dict[str, Any]:
        """Örnek adresleri mevcut `pages`/`url_inspection_latest` verisiyle teşhis eder; eski/bilinmeyen
        durumdaki adresler için (en fazla `MAX_LIVE_CHECK_URLS`/neden) `crawl.pages` işi kuyruğa alınır. Canlı
        istek atmaz — yalnız sonucu okur ya da tarama kuyruğuna ekler."""
        reasons = self._project_reasons(project_id, reason_id)
        queued_total = 0
        for reason in reasons:
            entry = catalog.CATALOG.get(reason["reason_key"])
            urls = self.db.query(
                "SELECT url, diagnosed_at FROM gsc_index_reason_urls WHERE reason_id=? AND present=1",
                (reason["id"],))
            to_check: list[str] = []
            for u in urls:
                age = self._age_days(u["diagnosed_at"])
                if age is None or age >= STALE_DIAGNOSIS_DAYS:
                    to_check.append(u["url"])
            for u in urls:
                page = self.db.one("SELECT state, in_sitemap, last_status FROM pages WHERE project_id=? AND url=?",
                                   (project_id, u["url"]))
                diag = self._diagnose_url(entry, page)
                if diag:
                    with self.db.tx() as c:
                        c.execute("UPDATE gsc_index_reason_urls SET diagnosis_tr=?, diagnosed_at=?"
                                  " WHERE reason_id=? AND url=?", (diag, now_iso(), reason["id"], u["url"]))
            if entry and entry.pcc_action == "live_check" and to_check:
                sample = to_check[:MAX_LIVE_CHECK_URLS]
                _job_id, queued = self.svc.queue.enqueue(
                    "crawl.pages", project_id=project_id, dedupe_key=f"gsc.reasons.live:{project_id}",
                    payload={"project_id": project_id, "urls": sample,
                            "reason_tr": f"GSC nedeni canlı kontrol: {reason['reason_tr']}"},
                    title_tr=f"GSC nedeni canlı kontrol: {reason['reason_tr']} ({len(sample)} adres)")
                queued_total += len(sample) if queued else 0
        return {"reasons_checked": len(reasons), "urls_queued": queued_total}

    def _diagnose_url(self, entry: catalog.ReasonCatalogEntry | None, page: dict[str, Any] | None) -> str | None:
        if entry is None:
            return None
        if page is None:
            return "Site taramasında yok (henüz keşfedilmedi ya da farklı bir adres)"
        if entry.pcc_action == "live_check":
            if page["state"] == "ok":
                return f"Canlıda artık düzgün (durum: ok, HTTP {page['last_status']})"
            return f"Hâlâ hatalı (durum: {page['state']}, HTTP {page['last_status']})"
        if entry.pcc_action == "sitemap_check":
            if page["in_sitemap"]:
                return "Çelişki: sitemap'te duruyor ama bu nedenle dizinde değil"
            return "Sitemap'te değil — beklenen durumla uyumlu"
        return None

    def _age_days(self, iso_text: str | None) -> float | None:
        if not iso_text:
            return None
        try:
            dt = parse_iso(iso_text)
        except ValueError:
            return None
        return (utcnow() - dt).total_seconds() / 86400

    def _project_reasons(self, project_id: int, reason_id: int | None) -> list[dict[str, Any]]:
        if reason_id is not None:
            row = self.db.one("SELECT * FROM gsc_index_reasons WHERE id=? AND project_id=?",
                              (reason_id, project_id))
            if row is None:
                raise ReasonsError(f"Neden bulunamadı: {reason_id}")
            return [row]
        return self.db.query("SELECT * FROM gsc_index_reasons WHERE project_id=? AND in_report=1", (project_id,))

    # ==== "Sorunu çöz" =========================================================================================
    def solve(self, project_id: int, reason_ids: list[int] | None = None, *, actor: str = "kullanici",
             ctx: JobContext | None = None) -> dict[str, Any]:
        reasons = (self._reasons_by_ids(project_id, reason_ids) if reason_ids
                  else self.db.query("SELECT * FROM gsc_index_reasons WHERE project_id=? AND in_report=1",
                                     (project_id,)))
        for reason in reasons:
            self.diagnose(project_id, reason["id"])
        reasons = self._reasons_by_ids(project_id, [r["id"] for r in reasons])
        project = self.svc.projects.get(project_id)
        index_candidates = 0
        tasks_opened = 0
        expected = 0
        no_urls = 0
        for reason in reasons:
            entry = catalog.CATALOG.get(reason["reason_key"])
            action_id = self._record_action(project_id, reason["id"], "coz", "calisiyor", actor)
            needs_task = entry is None or (not entry.expected and entry.pcc_action not in ("index_candidate",
                                                                                            "live_check"))
            if needs_task and not self._present_url_count(reason["id"]):
                # Görev ve Claude çalışması yalnız okunmuş örnek adres varken anlamlı: "Adresler (0 adet)" ile
                # açılan görev Claude'a boş liste gönderiyordu (2026-10-20, bir sitede).
                no_urls += 1
                self._finish_action(action_id, "tamam", NO_PAGES_TR if not reason["page_count"] else NO_URLS_TR)
                continue
            if entry is None:
                self._open_task(project_id, project, reason, catalog.UNKNOWN_INSTRUCTION_TR)
                tasks_opened += 1
                self._finish_action(action_id, "tamam", "Bilinmeyen neden — görev açıldı")
                continue
            if entry.expected:
                diag_urls = self.db.query(
                    "SELECT diagnosis_tr FROM gsc_index_reason_urls WHERE reason_id=? AND present=1"
                    " AND diagnosis_tr LIKE 'Çelişki%'", (reason["id"],))
                if diag_urls:
                    self._open_task(project_id, project, reason, entry.instruction_tr)
                    tasks_opened += 1
                    self._finish_action(action_id, "tamam", f"{len(diag_urls)} adreste çelişki — görev açıldı")
                else:
                    self._set_state(reason["id"], "beklenen")
                    expected += 1
                    self._finish_action(action_id, "tamam", "Beklenen durum, işlem yapılmadı")
                continue
            if entry.pcc_action == "index_candidate":
                # Mevcut günlük indexing.auto_index işi bu adresleri zaten kapsıyor; burada yalnız izlenir.
                self._set_state(reason["id"], "cozuluyor")
                index_candidates += reason["page_count"] or 0
                self._finish_action(action_id, "tamam",
                                    "Günlük otomatik dizine ekleme kuyruğu bu adresleri kapsıyor")
                continue
            if entry.pcc_action == "live_check":
                self._set_state(reason["id"], "cozuluyor")
                still_broken = self.db.query(
                    "SELECT url FROM gsc_index_reason_urls WHERE reason_id=? AND present=1"
                    " AND diagnosis_tr LIKE 'Hâlâ hatalı%'", (reason["id"],))
                if still_broken:
                    self._open_task(project_id, project, reason, entry.instruction_tr)
                    tasks_opened += 1
                self._finish_action(action_id, "tamam", f"Canlı kontrol kuyruğa alındı ({len(still_broken)} hâlâ"
                                                         " hatalı)")
                continue
            # Kod gerektiren diğer nedenler (kopya, soft 404…)
            self._open_task(project_id, project, reason, entry.instruction_tr)
            tasks_opened += 1
            self._set_state(reason["id"], "cozuluyor")
            self._finish_action(action_id, "tamam", "Görev açıldı")
        self.svc.audit.record("gsc.reasons_solve", f"{project['name']}: {len(reasons)} GSC nedeni için işlem"
                              f" yapıldı ({tasks_opened} görev)", actor_type="user", actor=actor,
                              project_id=project_id, entity_type="project", entity_id=project_id, risk="B",
                              details={"tasks_opened": tasks_opened, "expected": expected,
                                       "index_candidates": index_candidates, "no_urls": no_urls})
        if tasks_opened:
            claude_result = self.svc.claude_fix.start(project_id, actor=actor)
        else:
            claude_result = {"run_id": None, "skipped_tr": CLAUDE_NO_URLS_TR if no_urls else None}
        return {"reasons": len(reasons), "tasks_opened": tasks_opened, "expected": expected,
               "index_candidates": index_candidates, "no_urls": no_urls, "claude": claude_result}

    def _present_url_count(self, reason_id: int) -> int:
        return int(self.db.scalar("SELECT count(*) FROM gsc_index_reason_urls WHERE reason_id=? AND present=1",
                                  (reason_id,)) or 0)

    def _open_task(self, project_id: int, project: dict[str, Any], reason: dict[str, Any],
                   instruction_tr: str) -> dict[str, Any]:
        examples = self.db.query(
            "SELECT url, diagnosis_tr FROM gsc_index_reason_urls WHERE reason_id=? AND present=1",
            (reason["id"],))
        lines = [f"Search Console nedeni: {reason['reason_tr']} ({reason['page_count'] or 0} sayfa)", "",
                instruction_tr, "",
                f"Adresler ({len(examples)} adet, hepsi aşağıda listelendi):"]
        lines += [f"- {e['url']}" + (f" — {e['diagnosis_tr']}" if e["diagnosis_tr"] else "") for e in examples]
        description = "\n".join(lines)
        task = self.svc.tasks.create_direct(
            project_id, cluster_key=f"gsc.reason:{project_id}:{reason['reason_key']}",
            title_tr=f"GSC: {reason['reason_tr']} ({reason['page_count'] or 0} sayfa)",
            description_tr=description, category="indexing", risk="B", action_channel="code_change",
            actor="pcc")
        with self.db.tx() as c:
            c.execute("UPDATE gsc_index_reasons SET task_id=?, updated_at=? WHERE id=?",
                      (task["id"], now_iso(), reason["id"]))
        return task

    def _set_state(self, reason_id: int, state: str) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE gsc_index_reasons SET pcc_state=?, updated_at=? WHERE id=?",
                      (state, now_iso(), reason_id))

    def _reasons_by_ids(self, project_id: int, reason_ids: list[int]) -> list[dict[str, Any]]:
        if not reason_ids:
            return []
        rows = self.db.query(
            f"SELECT * FROM gsc_index_reasons WHERE project_id=? AND id IN ({','.join('?' * len(reason_ids))})",  # noqa: S608
            (project_id, *reason_ids))
        return rows

    # ==== "Düzeltmeyi uygula" ==================================================================================
    def propose_validation(self, project_id: int, reason_ids: list[int], *,
                           actor: str = "kullanici") -> dict[str, Any]:
        """Tek satırdan (1 id) ya da "Tümünü düzeltmeyi uygula" ile toplu (çok id) çağrılır. Search Console'da
        hiç 'Düzeltmeyi doğrula' düğmesi sunulmayan nedenler (bkz. reasons.py `validatable=False`) Chrome'a hiç
        gitmeden burada elenir — kullanıcıya gerekçesiyle `skipped` listesinde bildirilir, hata fırlatılmaz;
        toplu çağrıda tek bir desteklenmeyen neden diğerlerini engellemesin diye."""
        reasons = self._reasons_by_ids(project_id, reason_ids)
        if not reasons:
            raise ReasonsError("Geçerli neden yok")
        proposals = []
        skipped = []
        for reason in reasons:
            entry = catalog.CATALOG.get(reason["reason_key"])
            if entry is not None and not entry.validatable:
                skip_tr = ("Search Console'da bu neden için 'Düzeltmeyi doğrula' düğmesi yok (hata/uyarı değil,"
                           " bilgi amaçlı bir durum).")
                skipped.append({"reason_id": reason["id"], "reason_tr": reason["reason_tr"],
                                "skip_reason_tr": skip_tr})
                # Tıklama "Son işlemler"de görünsün diye elenen neden de kayda geçer (Faz 40).
                skip_id = self._record_action(project_id, reason["id"], "dogrula", "desteklenmiyor", actor)
                self._finish_action(skip_id, "desteklenmiyor", skip_tr)
                continue
            still_broken = self.db.query(
                "SELECT url FROM gsc_index_reason_urls WHERE reason_id=? AND present=1"
                " AND diagnosis_tr LIKE 'Hâlâ hatalı%'", (reason["id"],))
            action_id = self._record_action(project_id, reason["id"], "dogrula", "onay_bekliyor", actor)
            proposals.append({"action_id": action_id, "reason_id": reason["id"],
                              "reason_tr": reason["reason_tr"], "still_broken_count": len(still_broken),
                              "warning_tr": (f"{len(still_broken)} örnek adres hâlâ hatalı görünüyor; doğrulama"
                                             " başarısız dönebilir" if still_broken else None)})
        return {"proposals": proposals, "skipped": skipped}

    def decide_validation(self, action_id: int, approve: bool, *, actor: str = "kullanici",
                          note_tr: str | None = None) -> dict[str, Any]:
        action = self.db.one("SELECT * FROM gsc_fix_actions WHERE id=?", (action_id,))
        if action is None:
            raise ReasonsError(f"İşlem bulunamadı: {action_id}")
        if action["status"] != "onay_bekliyor":
            raise ReasonsError(f"Bu işlem zaten karara bağlanmış: {action['status']}")
        now = now_iso()
        if not approve:
            with self.db.tx() as c:
                c.execute("UPDATE gsc_fix_actions SET status='reddedildi', decided_by=?, decided_at=?,"
                          " result_tr=? WHERE id=?", (resolve_actor(actor), now, note_tr, action_id))
            self.svc.audit.record("gsc.validate_reject", "Düzeltmeyi doğrula reddedildi", actor_type="user",
                                  actor=actor, project_id=action["project_id"], entity_type="gsc_fix_action",
                                  entity_id=action_id, risk="B", details={"note": note_tr})
            return {"status": "reddedildi"}
        with self.db.tx() as c:
            c.execute("UPDATE gsc_fix_actions SET status='calisiyor', decided_by=?, decided_at=? WHERE id=?",
                      (resolve_actor(actor), now, action_id))
        job_id, _ = self.svc.queue.enqueue("indexing.validate_fix", payload={"action_id": action_id},
                                           project_id=action["project_id"],
                                           dedupe_key=f"gsc.validate:{action_id}",
                                           title_tr="Search Console: Düzeltmeyi doğrula")
        with self.db.tx() as c:
            c.execute("UPDATE gsc_fix_actions SET job_id=? WHERE id=?", (job_id, action_id))
        self.svc.audit.record("gsc.validate_approve", "Düzeltmeyi doğrula onaylandı", actor_type="user",
                              actor=actor, project_id=action["project_id"], entity_type="gsc_fix_action",
                              entity_id=action_id, risk="B", details={"job_id": job_id})
        return {"status": "calisiyor", "job_id": job_id}

    def run_validation(self, action_id: int, ctx: JobContext | None = None) -> dict[str, Any]:
        """`indexing.validate_fix` işi: Chrome ile tek tıklama yapar, sonucu yazar."""
        action = self.db.one("SELECT * FROM gsc_fix_actions WHERE id=?", (action_id,))
        if action is None:
            raise ReasonsError(f"İşlem bulunamadı: {action_id}")
        reason = self.db.one("SELECT * FROM gsc_index_reasons WHERE id=?", (action["reason_id"],))
        if reason is None:
            self._finish_action(action_id, "desteklenmiyor", "Neden kaydı bulunamadı")
            return {"status": "desteklenmiyor"}
        accounts = {r["site"]: int(r["account_no"]) for r in self.db.query(
            "SELECT site, account_no FROM engine_sites WHERE engine='google' AND account_no IS NOT NULL")}
        account = accounts.get(reason["property"], 0)
        requester = self.svc.indexing._requester()
        try:
            # item_key bilinmiyorsa Chrome rapordaki neden satırından öğrenir (2026-10-20, bir sitede: 5 nedende
            # item_key yoktu ve hiçbiri Search Console'a gitmeden "desteklenmiyor" düşüyordu).
            result = requester.validate_fix(reason["property"], reason["item_key"], account, reason["reason_tr"])
        except AgentUnavailable:
            raise  # Faz 45: Chrome'lu ajan çevrimdışı — işlem "bekliyor" kalır, iş ajanı bekler
        except Exception as exc:  # NotLoggedIn dahil — Türkçe sonuç yazılır, sayı uydurulmaz
            self._finish_action(action_id, "hata", str(exc))
            raise
        if result.get("item_key") and not reason["item_key"]:
            with self.db.tx() as c:
                c.execute("UPDATE gsc_index_reasons SET item_key=?, updated_at=? WHERE id=?",
                          (result["item_key"], now_iso(), reason["id"]))
        status = str(result.get("durum") or "hata")
        self._finish_action(action_id, status, result.get("mesaj"))
        if status == "tamam":
            self._set_state(reason["id"], "dogrulama_basladi")
            if reason["task_id"]:
                with self.db.tx() as c:
                    c.execute("UPDATE tasks SET status='verifying', updated_at=? WHERE id=? AND"
                              " status NOT IN ('completed', 'failed')", (now_iso(), reason["task_id"]))
        return {"status": status}

    def _record_action(self, project_id: int, reason_id: int, kind: str, status: str, actor: str) -> int:
        now = now_iso()
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO gsc_fix_actions(project_id, reason_id, kind, status, requested_by, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)", (project_id, reason_id, kind, status, resolve_actor(actor), now))
            return int(cur.lastrowid)

    def _finish_action(self, action_id: int, status: str, result_tr: str | None) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE gsc_fix_actions SET status=?, result_tr=?, finished_at=? WHERE id=?",
                      (status, result_tr, now_iso(), action_id))


def validate_fix_job(ctx: JobContext) -> dict[str, Any]:
    return ctx.svc.gsc_reasons.run_validation(int(ctx.payload["action_id"]), ctx)
