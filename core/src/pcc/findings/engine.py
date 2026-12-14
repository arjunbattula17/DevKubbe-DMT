# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgu Motoru: bir projenin sayfalarında, projeye uygulanan stratejilerin aktif kurallarını çalıştırır.

Akış: strateji ataması → eşleşen sayfalar → her sayfanın son anlık görüntüsü (page_snapshots) üzerinde
kural motoru (Faz 3, `rules.engine`) → `page_rule_status` (kapsam/ESKİ için en son durum) ve `findings`
(FAIL/WARN için) güncellenir. Ağ bu modülde hiç kullanılmaz: veri zaten crawler tarafından toplanmıştır.
Snapshot'ı olmayan sayfa atlanır (KONTROL EDİLMEDİ kapsamında kalır) — asla "geçti" sayılmaz.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pcc.crawl.blobstore import BlobStore
from pcc.findings import model
from pcc.findings.fingerprint import cluster_key, fingerprint, page_target_key
from pcc.i18n import tr_int
from pcc.rules import sitedata
from pcc.rules.engine import evaluate_rules
from pcc.rules.model import FAIL, NOT_APPLICABLE, PASS, WARN, Context, HttpInfo
from pcc.rules.page import Page
from pcc.strategy.pagetypes import matches, normalize_path
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.findings")

_FAILING = (FAIL, WARN)
_PASSING = (PASS, NOT_APPLICABLE)


def _rules_for_version(db: Any, strategy_version_id: int) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    rows = db.query(
        "SELECT rv.id AS rule_version_id, rv.definition_hash, rv.reliability, rv.definition_json, sr.enabled"
        " FROM strategy_rules sr JOIN rule_versions rv ON rv.id = sr.rule_version_id"
        " WHERE sr.strategy_version_id=? ORDER BY sr.position", (strategy_version_id,))
    rules: list[dict[str, Any]] = []
    meta: dict[str, dict[str, Any]] = {}
    for r in rows:
        if not r["enabled"]:
            continue
        rule = json.loads(r["definition_json"])
        rules.append(rule)
        meta[rule["id"]] = {"rule_version_id": r["rule_version_id"], "definition_hash": r["definition_hash"],
                            "reliability": r["reliability"]}
    return rules, meta


def snapshot_http(snap: dict[str, Any], final_url: str) -> HttpInfo:
    """Tarayıcının kaydettiği yanıt: durum, son adres, yönlendirmeler ve X-Robots-Tag. Tarayıcı diğer başlıkları
    saklamaz; header_scope bunu bildirir (kayıtta olmayan başlık 'yok' değil 'bilinmiyor' sayılır). Eski çıkarıcı
    sürümlerinin anlık görüntüsünde X-Robots-Tag alanı yoksa o da bilinmiyor sayılır."""
    try:
        fields = json.loads(snap.get("fields_json") or "{}")
    except ValueError:
        fields = {}
    headers: dict[str, str] = {}
    scope: frozenset[str] = frozenset()
    if isinstance(fields, dict) and "x_robots" in fields:
        scope = frozenset({"x-robots-tag"})
        if fields["x_robots"]:
            headers["x-robots-tag"] = str(fields["x_robots"])
    try:
        redirects = tuple((int(code), str(url)) for code, url in json.loads(snap.get("redirects_json") or "[]"))
    except (ValueError, TypeError):
        redirects = ()
    return HttpInfo(status=snap["status"], final_url=final_url, headers=headers, redirects=redirects,
                    header_scope=scope)


def _assignment_matches(assignment: dict[str, Any], page: dict[str, Any]) -> bool:
    if assignment.get("page_type_key") and page["page_type"] != assignment["page_type_key"]:
        return False
    if assignment.get("url_pattern"):
        path = normalize_path(page["url"])
        if not matches({"patterns": [assignment["url_pattern"]]}, path):
            return False
    return True


class FindingEngine:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.blobs = BlobStore(svc.paths.blobs)

    # --- genel çalıştırma -----------------------------------------------------------------------
    def run_project(self, project_id: int, *, page_ids: list[int] | None = None,
                    trigger: str = "manual") -> dict[str, Any]:
        """Projeye uygulanan tüm stratejileri verili sayfalarda (yoksa taranmış tüm sayfalarda) çalıştırır."""
        hosts = frozenset(r["host"] for r in
                          self.db.query("SELECT host FROM project_hosts WHERE project_id=?", (project_id,)))
        pages = self._target_pages(project_id, page_ids)
        stats: Counter[str] = Counter()
        version_cache: dict[int, dict[str, Any]] = {}
        work: list[tuple[dict[str, Any], int]] = []
        for assignment in self.svc.strategies.applicable(project_id):
            if not assignment["enabled"] or not assignment["resolved_version"]:
                continue
            version_id = assignment["pinned_version_id"] or self.db.scalar(
                "SELECT id FROM strategy_versions WHERE strategy_id=? AND status='active'",
                (assignment["strategy_id"],))
            if version_id is None:
                continue
            if version_id not in version_cache:
                rules, meta = _rules_for_version(self.db, version_id)
                version_cache[version_id] = {"rules": rules, "meta": meta}
            work.append((assignment, version_id))
        # Site verisi (robots.txt, sitemap, görseller, Search Console, hreflang karşı sayfaları) tarama başına bir
        # kez ve yalnız kuralların gerektirdiği kadar veritabanından okunur; bulgu taraması ağa çıkmaz.
        needs = sitedata.needs_for(r for v in {v for _, v in work} for r in version_cache[v]["rules"])
        site = sitedata.load(self.db, project_id, needs) if needs.any and pages else None
        for assignment, version_id in work:
            rules, meta = version_cache[version_id]["rules"], version_cache[version_id]["meta"]
            for page in pages:
                if not _assignment_matches(assignment, page):
                    continue
                n = self._run_page(project_id, page, assignment, version_id, rules, meta, hosts, site)
                stats["pages_evaluated"] += 1 if n else 0
                stats["rules_run"] += n
        self.svc.audit.record("findings.scan", f"Bulgu taraması: {stats['pages_evaluated']} sayfa, "
                              f"{stats['rules_run']} kural çalıştırıldı", actor_type="system", actor="bulgu-motoru",
                              entity_type="project", entity_id=project_id, project_id=project_id,
                              details={"trigger": trigger, **stats})
        new_critical = stats.get("new_open_critical", 0)
        if new_critical:
            self.svc.notifications.create(
                "findings.critical", f"{tr_int(new_critical)} yeni kritik bulgu",
                severity="critical", project_id=project_id,
                dedupe_key=f"findings.critical:{project_id}", dedupe_hours=1)
        self.svc.bus.publish("findings.updated", {"project_id": project_id})
        return dict(stats)

    def _target_pages(self, project_id: int, page_ids: list[int] | None) -> list[dict[str, Any]]:
        if page_ids:
            marks = ",".join("?" * len(page_ids))
            return self.db.query(
                f"SELECT * FROM pages WHERE project_id=? AND state='ok' AND id IN ({marks})",  # noqa: S608
                (project_id, *page_ids))
        return self.db.query("SELECT * FROM pages WHERE project_id=? AND state='ok'", (project_id,))

    def _run_page(self, project_id: int, page: dict[str, Any], assignment: dict[str, Any], version_id: int,
                 rules: list[dict[str, Any]], meta: dict[str, dict[str, Any]], hosts: frozenset[str],
                 site: sitedata.SiteData | None = None) -> int:
        if not page["current_snapshot_id"] or not rules:
            return 0
        snap = self.db.one("SELECT * FROM page_snapshots WHERE id=?", (page["current_snapshot_id"],))
        html = self.blobs.get_text("html", snap["html_blob"]) if snap else None
        if html is None:
            return 0
        classified = self.svc.page_types.classify(project_id, page["url"])
        try:
            pg = Page(html, page["url"])
        except Exception:
            log.exception("Sayfa ayrıştırılamadı: %s", page["url"])
            return 0
        final_url = snap["final_url"] or page["url"]
        ctx = Context(page_url=page["url"], project_hosts=hosts, slots=classified["slots"],
                      now=datetime.now(UTC), http=snapshot_http(snap, final_url))
        if site is not None:
            site.apply(ctx)
        results = evaluate_rules(rules, pg, ctx)
        for result in results:
            m = meta.get(result.rule_id)
            if m is None:
                continue
            self._apply_result(project_id, page, assignment, version_id, result, m, classified["key"])
        return len(results)

    # --- bulgu güncelleme -------------------------------------------------------------------------
    def _apply_result(self, project_id: int, page: dict[str, Any], assignment: dict[str, Any], version_id: int,
                      result: Any, meta: dict[str, Any], page_type: str | None) -> None:
        now = now_iso()
        rule_key = result.rule_id
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO page_rule_status(page_id, rule_key, project_id, strategy_id, strategy_version_id,"
                " rule_version_id, definition_hash, engine_version, status, run_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(page_id, rule_key) DO UPDATE SET strategy_id=excluded.strategy_id,"
                " strategy_version_id=excluded.strategy_version_id, rule_version_id=excluded.rule_version_id,"
                " definition_hash=excluded.definition_hash, engine_version=excluded.engine_version,"
                " status=excluded.status, run_at=excluded.run_at",
                (page["id"], rule_key, project_id, assignment["strategy_id"], version_id, meta["rule_version_id"],
                 meta["definition_hash"], _engine_version(), result.status, now))
        if result.status in _FAILING:
            self._upsert_finding(project_id, page, rule_key, meta, result, page_type, now)
        elif result.status in _PASSING:
            self._close_if_passing(project_id, page, rule_key, meta, now)
        # ERROR/SKIPPED: kapsam durumu page_rule_status'a yazıldı; bilgi amaçlı bulgu üretimi Faz 6 borcu
        # (ör. kalıcı seçici hatası insan müdahalesi gerektirir) — burada sessizce atlanır.

    def _finding_priority(self, severity: str, risk: str, reliability: str, in_gsc: bool) -> dict[str, Any]:
        return model.priority(severity=severity, risk=risk, reliability=reliability, in_gsc=in_gsc)

    def _upsert_finding(self, project_id: int, page: dict[str, Any], rule_key: str, meta: dict[str, Any],
                        result: Any, page_type: str | None, now: str) -> None:
        fp = fingerprint(project_id, rule_key, page_target_key(page["id"]))
        existing = self.db.one("SELECT * FROM findings WHERE fingerprint=?", (fp,))
        rv = self.db.one("SELECT category, severity, risk FROM rule_versions WHERE id=?", (meta["rule_version_id"],))
        severity = model.effective_severity(rv["severity"], result.outcome.severity)
        prio = self._finding_priority(severity, rv["risk"], meta["reliability"], bool(page["in_gsc"]))
        evidence = json.dumps(list(result.outcome.evidence), ensure_ascii=False)
        measured = json.dumps(result.outcome.measured, ensure_ascii=False)
        cluster = cluster_key(project_id, rule_key, page_type)
        if existing is None:
            with self.db.tx() as c:
                cur = c.execute(
                    "INSERT INTO findings(fingerprint, project_id, page_id, target_key, rule_key, rule_version_id,"
                    " definition_hash, engine_version, category, severity, risk, status, message_tr, measured_json,"
                    " evidence_json, page_type, cluster_key, priority_score, priority_json, opened_at, last_seen_at,"
                    " created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (fp, project_id, page["id"], page_target_key(page["id"]), rule_key, meta["rule_version_id"],
                     meta["definition_hash"], _engine_version(), rv["category"], severity, rv["risk"],
                     result.outcome.message, measured, evidence, page_type, cluster, prio["score"],
                     json.dumps(prio, ensure_ascii=False), now, now, now, now))
                finding_id = int(cur.lastrowid)
                c.execute("INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type,"
                          " actor, created_at) VALUES (?, NULL, 'open', 'Yeni bulgu', 'system', 'bulgu-motoru', ?)",
                          (finding_id, now))
                c.execute("UPDATE page_rule_status SET finding_id=? WHERE page_id=? AND rule_key=?",
                          (finding_id, page["id"], rule_key))
            if severity == "critical":
                self._bump_new_critical(project_id)
            return
        new_status = existing["status"]
        note = None
        if existing["status"] in model.CLOSED_STATUSES:
            new_status = model.REOPENED
            note = f"Kural yeniden {('KALDI' if result.status == FAIL else 'UYARI verdi')}"
            if severity == "critical":
                self._bump_new_critical(project_id)
        with self.db.tx() as c:
            c.execute(
                "UPDATE findings SET rule_version_id=?, definition_hash=?, engine_version=?, category=?, severity=?,"
                " risk=?, status=?, message_tr=?, measured_json=?, evidence_json=?, page_type=?, cluster_key=?,"
                " priority_score=?, priority_json=?, last_seen_at=?, updated_at=? WHERE id=?",
                (meta["rule_version_id"], meta["definition_hash"], _engine_version(), rv["category"], severity,
                 rv["risk"], new_status, result.outcome.message, measured, evidence, page_type, cluster,
                 prio["score"], json.dumps(prio, ensure_ascii=False), now, now, existing["id"]))
            c.execute("UPDATE page_rule_status SET finding_id=? WHERE page_id=? AND rule_key=?",
                      (existing["id"], page["id"], rule_key))
            if note:
                c.execute("INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type,"
                          " actor, created_at) VALUES (?, ?, ?, ?, 'system', 'bulgu-motoru', ?)",
                          (existing["id"], existing["status"], new_status, note, now))

    def _bump_new_critical(self, project_id: int) -> None:
        # notifications.create çağrısı run_project sonunda toplu yapılır; burada sadece sayaç tutmaya gerek yok,
        # run_project kendi stats'ını Counter ile tutuyor — bu metot harici Counter'a erişemediği için
        # basitçe hemen bir bildirim tetikler (dedupe_key ile sık tekrar engellenir).
        self.svc.notifications.create("findings.critical", "Yeni kritik bulgu", severity="critical",
                                      project_id=project_id, dedupe_key=f"findings.critical:{project_id}",
                                      dedupe_hours=1)

    def _close_if_passing(self, project_id: int, page: dict[str, Any], rule_key: str, meta: dict[str, Any],
                          now: str) -> None:
        fp = fingerprint(project_id, rule_key, page_target_key(page["id"]))
        existing = self.db.one(
            "SELECT * FROM findings WHERE fingerprint=? AND status IN ('open','reviewed','in_task','reopened')", (fp,))
        if existing is None:
            return
        rule_changed = existing["definition_hash"] != meta["definition_hash"]
        new_status = model.RULE_CHANGED if rule_changed else model.RESOLVED
        note = ("Kural tanımı değişti; bu geçiş düzeltme sayılmaz" if rule_changed
               else "Sonraki taramada kural artık geçiyor")
        with self.db.tx() as c:
            c.execute("UPDATE findings SET status=?, definition_hash=?, last_seen_at=?, updated_at=?,"
                      " resolved_at=? WHERE id=?",
                      (new_status, meta["definition_hash"], now, now, now, existing["id"]))
            c.execute("INSERT INTO finding_history(finding_id, from_status, to_status, note_tr, actor_type, actor,"
                      " created_at) VALUES (?, ?, ?, ?, 'system', 'bulgu-motoru', ?)",
                      (existing["id"], existing["status"], new_status, note, now))


def _engine_version() -> str:
    from pcc.rules.model import ENGINE_VERSION
    return ENGINE_VERSION
