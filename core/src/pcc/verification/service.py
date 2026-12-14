# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Doğrulama Motoru: bir görev YAYINDA'ya geçince canlı sayfayı önbellek kırarak yeniden kontrol eder.

Akış: `start()` ilk denemeyi hemen kuyruğa alır. Her deneme (`run_attempt`, iş kuyruğundan çağrılır):
canlı sayfayı nonce + no-cache ile çeker (cf-cache-status kaydedilir), görevin bağlı bulgularının aynı
kural sürümünü (Faz 5 bulgu motorunun kullandığı Page/Context/evaluate_rules üçlüsüyle) yeniden çalıştırır.
Art arda 2 taze geçiş → DOĞRULANDI (bulgular ÇÖZÜLDÜ). Takvim tükenip geçmiyorsa → BAŞARISIZ (bulgular
yeniden AÇIK). Hiçbir denemede canlıya erişilemediyse → görev VERIFYING'de kalır, kullanıcıya bildirim gider.
"""

from __future__ import annotations

import json
import secrets
import threading
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pcc.crawl.fetcher import CrawlFetcher
from pcc.crawl.polite import Budgets
from pcc.rules import sitedata
from pcc.rules.engine import evaluate_rules
from pcc.rules.model import NOT_APPLICABLE, PASS, Context, HttpInfo
from pcc.rules.page import Page
from pcc.tasks import model as task_model
from pcc.timeutil import in_seconds, now_iso
from pcc.verification import model

if TYPE_CHECKING:
    from pcc.services import Services

ACTOR = "doğrulama-motoru"
_PASSING = (PASS, NOT_APPLICABLE)


class VerificationError(ValueError):
    pass


class Verification:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.http_client_factory = _default_client  # testler sahte httpx2.MockTransport ile değiştirir

    # --- başlatma -------------------------------------------------------------------------------
    def start(self, task_id: int, *, run_after: str | None = None) -> None:
        """Görev YAYINDA'ya geçince ilk doğrulama denemesini kuyruğa alır (`run_after` verilmezse hemen; git
        izlemesi push'tan sonra deploy bitişini verir, bkz. crawl/gitwatch.link_tasks)."""
        row = self.db.one("SELECT project_id FROM tasks WHERE id=?", (task_id,))
        if row is None:
            raise VerificationError(f"Görev bulunamadı: {task_id}")
        self.svc.queue.enqueue(
            "task.verify", payload={"task_id": task_id}, project_id=row["project_id"], run_after=run_after,
            dedupe_key=f"verify:{task_id}:1", title_tr="Görev doğrulama (canlı kontrol)")

    def retrigger(self, task_id: int) -> None:
        """Kullanıcı elle 'şimdi tekrar dene' ister (ör. 'kanıt yok' durumunda)."""
        row = self.db.one("SELECT project_id, verify_attempts FROM tasks WHERE id=?", (task_id,))
        if row is None:
            raise VerificationError(f"Görev bulunamadı: {task_id}")
        self.svc.queue.enqueue(
            "task.verify", payload={"task_id": task_id}, project_id=row["project_id"],
            dedupe_key=f"verify:{task_id}:{row['verify_attempts'] + 1}:manuel",
            title_tr="Görev doğrulama (elle tekrar)")

    # --- deneme ----------------------------------------------------------------------------------
    def run_attempt(self, task_id: int) -> dict[str, Any]:
        task = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if task is None:
            raise VerificationError(f"Görev bulunamadı: {task_id}")
        if task["status"] == task_model.DEPLOYED:
            self.svc.tasks.transition(task_id, task_model.VERIFYING, actor=ACTOR, actor_type="system",
                                      note_tr="Doğrulama başladı: canlı sayfa önbellek kırılarak kontrol ediliyor")
            task = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if task["status"] != task_model.VERIFYING:
            return {"skipped": True, "reason": f"görev {task['status']} durumunda, doğrulama bekleniyor"}

        findings = self.db.query(
            "SELECT f.id, f.page_id, f.rule_key, f.rule_version_id FROM findings f WHERE f.task_id=?"
            " AND f.page_id IS NOT NULL", (task_id,))
        attempt_no = task["verify_attempts"] + 1
        nonce = secrets.token_hex(8)
        now = now_iso()
        page_results, details, http_status, cf_cache_status = self._check_pages(findings, nonce)
        reachable = [r for r in page_results if r is not None]
        if not reachable:
            attempt_passed: bool | None = None
        elif len(reachable) < len(page_results):
            attempt_passed = False
        else:
            attempt_passed = all(reachable)

        with self.db.tx() as c:
            c.execute(
                "INSERT INTO task_verifications(task_id, attempt_no, scheduled_at, run_at, passed, pages_checked,"
                " pages_passed, http_status, cf_cache_status, nonce, rule_results_json, note_tr, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, attempt_no, task["next_verify_at"] or now, now,
                 None if attempt_passed is None else int(attempt_passed), len(page_results),
                 sum(1 for r in reachable if r), http_status, cf_cache_status, nonce,
                 json.dumps(details, ensure_ascii=False), None, now))
            c.execute("UPDATE tasks SET verify_attempts=? WHERE id=?", (attempt_no, task_id))

        history = self.db.query(
            "SELECT passed FROM task_verifications WHERE task_id=? ORDER BY attempt_no", (task_id,))
        results = [None if h["passed"] is None else bool(h["passed"]) for h in history]
        decision = model.decide(results)
        self._apply_decision(task_id, attempt_no, decision)
        return {"attempt_no": attempt_no, "passed": attempt_passed, "decision": decision, "pages": details}

    def _check_pages(self, findings: list[dict[str, Any]], nonce: str,
                     ) -> tuple[list[bool | None], list[dict[str, Any]], int | None, str | None]:
        page_ids = sorted({f["page_id"] for f in findings})
        budgets = Budgets(concurrency=2, min_interval_ms=500)
        stop = threading.Event()
        results: list[bool | None] = []
        details: list[dict[str, Any]] = []
        http_status: int | None = None
        cf_cache_status: str | None = None
        for page_id in page_ids:
            page = self.db.one("SELECT * FROM pages WHERE id=?", (page_id,))
            if page is None:
                results.append(None)
                details.append({"page_id": page_id, "error": "sayfa bulunamadı"})
                continue
            project_id = page["project_id"]
            hosts = frozenset(r["host"] for r in
                              self.db.query("SELECT host FROM project_hosts WHERE project_id=?", (project_id,)))
            server_key = self.db.scalar("SELECT coalesce(server_ref, primary_domain) FROM projects WHERE id=?",
                                        (project_id,)) or page["url"]
            fetcher = CrawlFetcher(self.http_client_factory(), budgets, trusted_hosts=hosts)
            fetch = fetcher.get(page["url"], server_key=str(server_key), stop=stop, follow_hosts=hosts,
                                cache_bust=nonce, follow=True)
            if http_status is None:
                http_status = fetch.status or None
            if cf_cache_status is None:
                cf_cache_status = fetch.headers.get("cf-cache-status")
            page_rules = [f for f in findings if f["page_id"] == page_id]
            if fetch.error or not fetch.is_html or fetch.text is None:
                results.append(None)
                details.append({"page_id": page_id, "url": page["url"], "error": fetch.error or "HTML değil"})
                continue
            passed = self._evaluate_page(project_id, page, fetch, page_rules)
            all_pass = all(p["passed"] for p in passed)
            results.append(all_pass)
            details.append({"page_id": page_id, "url": page["url"], "status": fetch.status,
                           "cf_cache_status": fetch.headers.get("cf-cache-status"), "rules": passed})
        return results, details, http_status, cf_cache_status

    def _evaluate_page(self, project_id: int, page: dict[str, Any], fetch: Any,
                       page_findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        try:
            pg = Page(fetch.text, page["url"])
        except Exception as exc:  # sayfa ayrıştırılamadı: "geçmedi" sayılır (taze kanıt yok, sahte VERIFIED olmaz)
            return [{"rule_key": f["rule_key"], "passed": False, "error": f"ayrıştırılamadı: {exc}"}
                    for f in page_findings]
        classified = self.svc.page_types.classify(project_id, page["url"])
        # Yanıtın tüm başlıkları elde (taze istek); site verisi (robots.txt, sitemap, görseller, Search Console,
        # hreflang karşı sayfaları) tarayıcının son kaydından okunur — doğrulama ek istek yapmaz.
        ctx = Context(page_url=page["url"], project_hosts=frozenset(
            r["host"] for r in self.db.query("SELECT host FROM project_hosts WHERE project_id=?", (project_id,))),
            slots=classified["slots"], now=datetime.now(UTC), http=HttpInfo(
                status=fetch.status, final_url=fetch.final_url, headers=dict(fetch.headers),
                redirects=tuple((int(c), str(u)) for c, u in fetch.redirects)))
        rules: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
        for f in page_findings:
            rv = self.db.one("SELECT definition_json FROM rule_versions WHERE id=?", (f["rule_version_id"],))
            rules.append((f, json.loads(rv["definition_json"]) if rv is not None else None))
        needs = sitedata.needs_for(rule for _, rule in rules if rule is not None)
        if needs.any:
            sitedata.load(self.db, project_id, needs).apply(ctx)
        out = []
        for f, rule in rules:
            if rule is None:
                out.append({"rule_key": f["rule_key"], "passed": False, "error": "kural sürümü bulunamadı"})
                continue
            results = evaluate_rules([rule], pg, ctx)
            status = results[0].status if results else None
            out.append({"rule_key": f["rule_key"], "passed": status in _PASSING, "status": status})
        return out

    def _apply_decision(self, task_id: int, attempt_no: int, decision: str) -> None:
        if decision == "verified":
            self.svc.tasks.transition(task_id, task_model.VERIFIED, actor=ACTOR, actor_type="system",
                                      note_tr="Art arda 2 taze (önbellek kırılmış) canlı geçiş alındı")
            return
        if decision == "exhausted":
            self.svc.tasks.transition(task_id, task_model.FAILED, actor=ACTOR, actor_type="system",
                                      note_tr="Doğrulama takvimi tükendi: canlıda art arda 2 taze geçiş alınamadı")
            return
        if decision == "no_evidence":
            with self.db.tx() as c:
                c.execute("UPDATE tasks SET deploy_evidence_tr=? WHERE id=?",
                          ("24 saatte canlı sayfaya hiç erişilemedi; deploy durumu bilinmiyor", task_id))
            task = self.db.one("SELECT project_id, title_tr FROM tasks WHERE id=?", (task_id,))
            self.svc.notifications.create(
                "task.verify_unknown", f"Görev doğrulanamadı (deploy bilinmiyor): {task['title_tr']}",
                severity="warning", project_id=task["project_id"],
                body_tr="24 saat boyunca canlı sayfaya hiç erişilemedi; deploy olup olmadığı bilinmiyor. "
                        "Elle tekrar deneyin ya da görevi inceleyin.")
            return
        delay = model.next_delay_seconds(attempt_no)
        if delay is None:
            return
        next_at = in_seconds(delay)
        with self.db.tx() as c:
            c.execute("UPDATE tasks SET next_verify_at=? WHERE id=?", (next_at, task_id))
        row = self.db.one("SELECT project_id FROM tasks WHERE id=?", (task_id,))
        self.svc.queue.enqueue(
            "task.verify", payload={"task_id": task_id}, project_id=row["project_id"], run_after=next_at,
            dedupe_key=f"verify:{task_id}:{attempt_no + 1}", title_tr="Görev doğrulama (canlı kontrol, tekrar)")


def _default_client() -> Any:
    import httpx2

    return httpx2.Client(timeout=httpx2.Timeout(30.0, connect=10.0), follow_redirects=False,
                         limits=httpx2.Limits(max_connections=4, max_keepalive_connections=2))
