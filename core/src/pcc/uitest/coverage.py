# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI kapsamı: her sayfa × cihaz × tema biçiminin "kontrol edildi/onaylı" takibi (Faz 28).

Şablonu paylaşan kalabalık gruplar (`pages.page_type`) doğrudan değil örnekle (`sample`) kapsanır; grubun
kalanı (`tail`) gece penceresinde tek tek sıraya girer. Durum bu tablodaki sütunlardan türetilir (`status_of`):
ayrı bir durum sütunu yok, böylece tutarsız duruma düşülmez. Otomatik kontrol temiz olsa bile sayfa yalnız
kullanıcı "Onayla" deyince `onayli` sayılır (bkz. CLAUDE.md kural 6: ölçülmemiş/onaylanmamış asla "sağlıklı"
gösterilmez).
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any

from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

SAMPLE_GROUP_MAX = 10      # bu sayıdan az sayfalı grup tamamen doğrudan test edilir
SAMPLE_PER_GROUP = 3       # daha kalabalık grupta doğrudan test edilecek örnek sayısı
MANUAL_BATCH = 30          # "Kapsamı çıkar" bir çalıştırmada en çok bu kadar sayfa (direct+sample öncelikli)
NIGHT_BATCH_PER_PROJECT = 5  # gece penceresinde proje başına bir turda bu kadar sayfa (dönüşümlü ilerler)

STATUSES = ("yeniden_gerekli", "test_edilmedi", "sablonla_kapsandi", "sorunlu", "onay_bekliyor", "onayli")
STATUS_LABELS: dict[str, str] = {
    "yeniden_gerekli": "Yeniden kontrol gerekli", "test_edilmedi": "Test edilmedi",
    "sablonla_kapsandi": "Şablonla kapsandı", "sorunlu": "Sorunlu", "onay_bekliyor": "Onay bekliyor",
    "onayli": "Onaylı",
}
STALE_KIND_LABELS: dict[str, str] = {
    "new": "Yeni sayfa", "content": "İçerik değişti", "git": "Deploy sonrası değişiklik",
    "global": "Ortak dosya değişti", "config": "Cihaz/tema ayarı değişti", "manual": "Elle işaretlendi",
}


class UiCoverageError(ValueError):
    pass


def status_of(row: dict[str, Any]) -> str:
    if row.get("stale_since"):
        return "yeniden_gerekli"
    if row.get("tested_at") is None:
        return "sablonla_kapsandi" if row.get("group_mode") == "tail" else "test_edilmedi"
    if row.get("auto_status") in ("fail", "error"):
        return "sorunlu"
    return "onayli" if row.get("approved_at") else "onay_bekliyor"


class UiCoverage:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    # --- envanter ------------------------------------------------------------------------------------------
    def sync_inventory(self, project_id: int) -> dict[str, Any]:
        """pages (state='ok') → ui_coverage. Grup (page_type) SAMPLE_GROUP_MAX'ten kalabalıksa en çok iç
        bağlantı alan SAMPLE_PER_GROUP sayfa 'sample', kalanı 'tail'; page_type NULL ya da küçük grup 'direct'."""
        self.svc.projects.get(project_id)
        pages = self.db.query("SELECT id, url, page_type, inlinks FROM pages WHERE project_id=? AND state='ok'",
                              (project_id,))
        groups: dict[str | None, list[dict[str, Any]]] = {}
        for p in pages:
            groups.setdefault(p["page_type"], []).append(p)
        assignment: dict[str, tuple[str, str | None, int]] = {}
        for page_type, members in groups.items():
            if page_type is None or len(members) <= SAMPLE_GROUP_MAX:
                for m in members:
                    assignment[m["url"]] = ("direct", page_type, m["id"])
                continue
            ranked = sorted(members, key=lambda m: (-(m["inlinks"] or 0), m["url"]))
            for m in ranked[:SAMPLE_PER_GROUP]:
                assignment[m["url"]] = ("sample", page_type, m["id"])
            for m in ranked[SAMPLE_PER_GROUP:]:
                assignment[m["url"]] = ("tail", page_type, m["id"])
        now = now_iso()
        with self.db.tx() as c:
            for url, (mode, ptype, pid) in assignment.items():
                c.execute(
                    "INSERT INTO ui_coverage(project_id, url, page_id, page_type, group_mode, in_scope, created_at,"
                    " updated_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?) ON CONFLICT(project_id, url) DO UPDATE SET"
                    " page_id=excluded.page_id, page_type=excluded.page_type, group_mode=excluded.group_mode,"
                    " in_scope=1, updated_at=excluded.updated_at",
                    (project_id, url, pid, ptype, mode, now, now))
            if assignment:
                marks = ",".join("?" * len(assignment))
                c.execute(
                    f"UPDATE ui_coverage SET in_scope=0, updated_at=? WHERE project_id=? AND in_scope=1 AND"  # noqa: S608
                    f" url NOT IN ({marks})", (now, project_id, *assignment))
            else:
                c.execute("UPDATE ui_coverage SET in_scope=0, updated_at=? WHERE project_id=? AND in_scope=1",
                         (now, project_id))
        return {"project_id": project_id, "pages": len(assignment)}

    # --- durum bayatlatma ------------------------------------------------------------------------------------
    def _mark_many(self, project_id: int, items: list[tuple[str, str]], kind: str, *,
                  ref_type: str | None = None, ref_id: str | None = None) -> None:
        items = [(u, r) for u, r in items if u]
        if not items:
            return
        now = now_iso()
        urls = [u for u, _ in items]
        marks = ",".join("?" * len(urls))
        rows = {r["url"]: r for r in self.db.query(
            f"SELECT url, group_mode, page_type FROM ui_coverage WHERE project_id=? AND url IN ({marks})",  # noqa: S608
            (project_id, *urls))}
        propagate: set[tuple[str, str]] = set()
        with self.db.tx() as c:
            for url, reason in items:
                c.execute(
                    "UPDATE ui_coverage SET stale_since=coalesce(stale_since, ?), stale_kind=coalesce(stale_kind, ?),"
                    " stale_reason_tr=coalesce(stale_reason_tr, ?), updated_at=? WHERE project_id=? AND url=? AND"
                    " in_scope=1 AND tested_at IS NOT NULL",
                    (now, kind, reason, now, project_id, url))
                c.execute(
                    "INSERT INTO ui_coverage_events(project_id, url, at, kind, detail_tr, ref_type, ref_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)", (project_id, url, now, kind, reason, ref_type, ref_id))
                row = rows.get(url)
                if row and row["group_mode"] == "sample" and row["page_type"]:
                    propagate.add((row["page_type"], url))
            for page_type, sample_url in propagate:
                reason = f"Şablon örneği değişti ({sample_url})"
                c.execute(
                    "UPDATE ui_coverage SET stale_since=coalesce(stale_since, ?), stale_kind=coalesce(stale_kind, ?),"
                    " stale_reason_tr=coalesce(stale_reason_tr, ?), updated_at=? WHERE project_id=? AND page_type=?"
                    " AND group_mode='tail' AND in_scope=1",
                    (now, kind, reason, now, project_id, page_type))

    def sync_from_crawl(self, project_id: int, run_id: int) -> dict[str, int]:
        """Bu tarama çalıştırmasının page_changes kayıtlarından: yeni sayfa bulundu notu, değişen/dönen sayfa
        yeniden gerekli. Temel çizgi (ilk tarama) zaten page_changes'te 'new' üretmez (bkz. crawl/runner.py)."""
        changes = self.db.query(
            "SELECT pc.kind, pc.summary_tr, p.url FROM page_changes pc JOIN pages p ON p.id=pc.page_id"
            " WHERE pc.project_id=? AND pc.run_id=?", (project_id, run_id))
        new_items = [(c["url"], "Yeni sayfa bulundu") for c in changes if c["kind"] == "new"]
        changed_items = [(c["url"], c["summary_tr"] or "İçerik değişti") for c in changes
                         if c["kind"] in ("changed", "returned")]
        self._mark_many(project_id, new_items, "new", ref_type="run", ref_id=str(run_id))
        self._mark_many(project_id, changed_items, "content", ref_type="run", ref_id=str(run_id))
        return {"new": len(new_items), "changed": len(changed_items)}

    def mark_manual(self, project_id: int, urls: list[str], reason: str) -> None:
        """Faz 64: Kontrol Kuyruğu'na elle eklenen sayfa kapsamda da "yeniden kontrol gerekli" olur."""
        self._mark_many(project_id, [(u, reason) for u in urls], "manual")

    def mark_from_commit(self, project_id: int, sha: str, subject: str, urls: list[str], *, is_global: bool) -> None:
        reason = f"Deploy sonrası değişiklik (commit {sha[:7]}: {subject[:80]})"
        kind = "global" if is_global else "git"
        self._mark_many(project_id, [(u, reason) for u in urls], kind, ref_type="commit", ref_id=sha)

    def mark_config_changed(self, project_id: int) -> None:
        rows = self.db.query("SELECT url FROM ui_coverage WHERE project_id=? AND in_scope=1 AND tested_at IS NOT NULL",
                             (project_id,))
        self._mark_many(project_id, [(r["url"], "Cihaz/tema ayarı değişti") for r in rows], "config")

    # --- sıradaki küme ---------------------------------------------------------------------------------------
    def next_batch(self, project_id: int, *, night: bool = False, limit: int) -> list[str]:
        base = ("SELECT url, group_mode, stale_since FROM ui_coverage WHERE project_id=? AND in_scope=1 AND"
               " (stale_since IS NOT NULL OR tested_at IS NULL)")
        sql = base if night else base + " AND group_mode != 'tail'"
        rows = self.db.query(sql, (project_id,))

        def key(r: dict[str, Any]) -> tuple[int, str, str]:
            if r["stale_since"]:
                return (0, r["stale_since"], r["url"])
            pri = 1 if r["group_mode"] == "direct" else (2 if r["group_mode"] == "sample" else 3)
            return (pri, "", r["url"])

        rows.sort(key=key)
        return [r["url"] for r in rows[:limit]]

    # --- test sonrası kaydetme ---------------------------------------------------------------------------------
    def record_run(self, run_id: int) -> None:
        run = self.db.one("SELECT project_id FROM ui_test_runs WHERE id=?", (run_id,))
        if run is None:
            return
        project_id = run["project_id"]
        by_url: dict[str, list[str]] = {}
        for r in self.db.query("SELECT url, status FROM ui_test_results WHERE run_id=?", (run_id,)):
            by_url.setdefault(r["url"], []).append(r["status"])
        now = now_iso()
        with self.db.tx() as c:
            for url, statuses in by_url.items():
                auto = ("error" if all(s == "error" for s in statuses)
                       else "fail" if any(s in ("fail", "error") for s in statuses) else "ok")
                c.execute(
                    "INSERT INTO ui_coverage(project_id, url, group_mode, in_scope, tested_at, tested_run_id,"
                    " auto_status, combos_done, created_at, updated_at) VALUES (?, ?, 'direct', 1, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(project_id, url) DO UPDATE SET tested_at=excluded.tested_at,"
                    " tested_run_id=excluded.tested_run_id, auto_status=excluded.auto_status,"
                    " combos_done=excluded.combos_done, approved_at=NULL, approved_run_id=NULL,"
                    " approve_note_tr=NULL, stale_since=NULL, stale_kind=NULL, stale_reason_tr=NULL,"
                    " updated_at=excluded.updated_at",
                    (project_id, url, now, run_id, auto, len(statuses), now, now))
                c.execute(
                    "INSERT INTO ui_coverage_events(project_id, url, at, kind, detail_tr, ref_type, ref_id)"
                    " VALUES (?, ?, ?, 'tested', ?, 'run', ?)",
                    (project_id, url, now, f"Test edildi: {len(statuses)} bileşim, sonuç {auto}", str(run_id)))
        # Faz 64: Kontrol Kuyruğu'ndaki açık kayıtlara "UI testi bitti" satırı (hücreleri işaretlemez).
        self.svc.review.on_uitest_recorded(project_id, run_id, list(by_url))

    # --- onay ------------------------------------------------------------------------------------------------
    def approve(self, project_id: int, urls: list[str], note_tr: str | None = None, *,
               accept_issues: bool = False) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        if not urls:
            raise UiCoverageError("Onaylanacak adres yok")
        marks = ",".join("?" * len(urls))
        rows = {r["url"]: r for r in self.db.query(
            f"SELECT url, tested_at, auto_status, stale_since FROM ui_coverage WHERE project_id=? AND"  # noqa: S608
            f" url IN ({marks})", (project_id, *urls))}
        now = now_iso()
        approved: list[str] = []
        with self.db.tx() as c:
            for url in urls:
                row = rows.get(url)
                if row is None or row["tested_at"] is None:
                    raise UiCoverageError(f"Önce test edilmeli: {url}")
                if row["stale_since"]:
                    raise UiCoverageError(f"Yeniden test edilmeli, onaylanamaz: {url}")
                if row["auto_status"] in ("fail", "error") and (not accept_issues or not note_tr):
                    raise UiCoverageError(
                        f"Sorunlu sayfa; onaylamak için not girip 'sorunlu kabul et' işaretleyin: {url}")
                c.execute("UPDATE ui_coverage SET approved_at=?, approved_run_id=tested_run_id, approve_note_tr=?,"
                         " updated_at=? WHERE project_id=? AND url=?", (now, note_tr, now, project_id, url))
                c.execute("INSERT INTO ui_coverage_events(project_id, url, at, kind, detail_tr) VALUES"
                         " (?, ?, ?, 'approved', ?)", (project_id, url, now, note_tr or "Onaylandı"))
                approved.append(url)
        self.svc.audit.record("uitest.coverage.approve", f"UI kontrolü onaylandı: {len(approved)} sayfa",
                              actor_type="user", actor="kullanici", project_id=project_id,
                              details={"urls": approved})
        # Faz 64: onaylanan sayfanın Kontrol Kuyruğu'ndaki açık kaydı "tamam" olur.
        self.svc.review.on_coverage_approved(project_id, approved, note_tr)
        return {"approved": approved}

    def unapprove(self, project_id: int, urls: list[str]) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        if not urls:
            raise UiCoverageError("Adres yok")
        now = now_iso()
        with self.db.tx() as c:
            for url in urls:
                c.execute("UPDATE ui_coverage SET approved_at=NULL, approved_run_id=NULL, approve_note_tr=NULL,"
                         " updated_at=? WHERE project_id=? AND url=?", (now, project_id, url))
                c.execute("INSERT INTO ui_coverage_events(project_id, url, at, kind, detail_tr) VALUES"
                         " (?, ?, ?, 'manual', 'Onay geri alındı')", (project_id, url, now))
        self.svc.audit.record("uitest.coverage.unapprove", f"UI kontrolü onayı geri alındı: {len(urls)} sayfa",
                              actor_type="user", actor="kullanici", project_id=project_id, details={"urls": urls})
        return {"unapproved": urls}

    # --- okuma -----------------------------------------------------------------------------------------------
    def summary(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        rows = self.db.query("SELECT * FROM ui_coverage WHERE project_id=? AND in_scope=1", (project_id,))
        counts = Counter(status_of(r) for r in rows)
        total = len(rows)
        approved = counts.get("onayli", 0)
        return {"project_id": project_id, "total": total, "approved": approved,
                "approved_pct": round(100 * approved / total, 1) if total else 0.0,
                "counts": {k: counts.get(k, 0) for k in STATUSES}}

    def pages(self, project_id: int, *, state: str | None = None, q: str | None = None,
             limit: int = 50, offset: int = 0) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        rows = self.db.query("SELECT * FROM ui_coverage WHERE project_id=? AND in_scope=1 ORDER BY url",
                             (project_id,))
        out = []
        for r in rows:
            st = status_of(r)
            if state and st != state:
                continue
            if q and q.lower() not in r["url"].lower():
                continue
            r = dict(r)
            r["status"] = st
            out.append(r)
        return {"project_id": project_id, "total": len(out), "pages": out[offset:offset + limit]}

    def events(self, project_id: int, url: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        if url:
            rows = self.db.query("SELECT * FROM ui_coverage_events WHERE project_id=? AND url=? ORDER BY at DESC"
                                 " LIMIT ?", (project_id, url, limit))
        else:
            rows = self.db.query("SELECT * FROM ui_coverage_events WHERE project_id=? ORDER BY at DESC LIMIT ?",
                                 (project_id, limit))
        return rows
