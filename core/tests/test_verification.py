# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Doğrulama Motoru (Faz 7): canlı yeniden kontrol, önbellek kırma, karar mantığı (yerel/simüle, ağ yok)."""

from __future__ import annotations

import httpx2
import pytest

from pcc.crawl.blobstore import BlobStore
from pcc.crawl.polite import Budgets
from pcc.services import Services
from pcc.timeutil import now_iso
from pcc.verification import model
from pcc.verification import service as verification_service
from test_polite import FakeTime

HOST = "ornek.test"
URL = f"https://{HOST}/blog/a"

_YAML = """
schema: pcc.strategy/v1
key: test-dogrulama
name: Test Doğrulama Stratejisi
version: 1.0.0
category: seo
description: Test stratejisi
applies_to:
  page_types: [blog_article]
rules:
  - id: TEST-001
    name: Title uzunluk testi
    category: seo
    severity: high
    risk: A
    detector: {type: text_length, params: {source: title, unit: chars, pass: [10, 65], warn: [5, 80], on_missing: FAIL}}
    recommendation: Title ekleyin.
"""


@pytest.fixture(autouse=True)
def _no_real_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(verification_service, "shared_budgets", lambda settings: Budgets(min_interval_ms=0))


def _project(svc: Services) -> int:
    return svc.projects.create({"name": "Örnek", "primary_domain": HOST, "server_ref": HOST})["id"]


def _page(svc: Services, project_id: int, path: str, title: str) -> int:
    blobs = BlobStore(svc.paths.blobs)
    html = f'<!doctype html><html lang="tr"><head><title>{title}</title></head><body><h1>{title}</h1></body></html>'
    html_key = blobs.put("html", html.encode())
    url = f"https://{HOST}{path}"
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at,"
            " last_checked_at, last_status) VALUES (?, ?, ?, 'blog_article', 'ok', ?, ?, ?, 200)",
            (project_id, url, path, now, now, now))
        page_id = int(cur.lastrowid)
        cur2 = c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
            " valid, fields_json, hashes_json, html_blob, extractor_version)"
            " VALUES (?, ?, 200, ?, 'text/html', ?, 10, 1, '{}', '{}', ?, 'test')",
            (page_id, now, url, len(html), html_key))
        snap_id = int(cur2.lastrowid)
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap_id, page_id))
    return page_id


def _setup_failing_finding(svc: Services) -> tuple[int, int, int]:
    svc.strategies.import_text(_YAML, "yaml")
    svc.strategies.activate("test-dogrulama", "1.0.0")
    project_id = _project(svc)
    svc.strategies.add_assignment("test-dogrulama", project_id=project_id)
    page_id = _page(svc, project_id, "/blog/a", "Kısa")  # 4 karakter < 10 → FAIL
    svc.findings.run_project(project_id)
    finding = svc.db.one("SELECT id FROM findings WHERE page_id=?", (page_id,))
    assert finding is not None
    return project_id, page_id, finding["id"]


def _advance_to_deployed(svc: Services, task_id: int) -> None:
    for status in ("reviewed", "planned", "in_progress", "done", "deployed"):
        svc.tasks.transition(task_id, status)


class FixedSite:
    """Sahte canlı site: her istek kaydedilir, sabit title ile yanıt verir (ya da hep ulaşılamaz)."""

    def __init__(self, title: str = "Umre Rehberi Tam Başlık", *, unreachable: bool = False) -> None:
        self.title = title
        self.unreachable = unreachable
        self.requests: list[httpx2.Request] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.unreachable:
            raise httpx2.ConnectError("bağlanılamadı")
        html = (f'<!doctype html><html lang="tr"><head><title>{self.title}</title></head>'
               f"<body><h1>{self.title}</h1></body></html>")
        return httpx2.Response(200, headers={"content-type": "text/html; charset=utf-8",
                                             "cf-cache-status": "DYNAMIC"}, content=html.encode())


def _client_factory(site: FixedSite):
    return lambda: httpx2.Client(transport=httpx2.MockTransport(site.handler))


def test_verified_after_two_consecutive_passes(svc: Services) -> None:
    _project_id, _page_id, finding_id = _setup_failing_finding(svc)
    task = svc.tasks.create_from_finding(finding_id, action_channel="code_change")
    task_id = task["id"]
    _advance_to_deployed(svc, task_id)

    site = FixedSite(title="Umre Rehberi Tam Başlık")
    svc.verification.http_client_factory = _client_factory(site)

    first = svc.verification.run_attempt(task_id)
    assert first["decision"] == "retry"
    second = svc.verification.run_attempt(task_id)
    assert second["decision"] == "verified"

    detail = svc.tasks.detail(task_id)
    assert detail["status"] == "verified"
    finding = svc.db.one("SELECT status FROM findings WHERE id=?", (finding_id,))
    assert finding["status"] == "resolved"

    assert all("_pcc_nonce=" in str(r.url) for r in site.requests)
    assert all(r.headers.get("cache-control") == "no-cache" for r in site.requests)
    assert all(r.headers.get("pragma") == "no-cache" for r in site.requests)


def test_exhausted_after_schedule_fails(svc: Services) -> None:
    _project_id, _page_id, finding_id = _setup_failing_finding(svc)
    task = svc.tasks.create_from_finding(finding_id, action_channel="code_change")
    task_id = task["id"]
    _advance_to_deployed(svc, task_id)

    site = FixedSite(title="Kısa")  # her zaman yine kısa/kötü title
    svc.verification.http_client_factory = _client_factory(site)

    decisions = [svc.verification.run_attempt(task_id)["decision"] for _ in range(model.MAX_ATTEMPTS)]
    assert decisions == ["retry", "retry", "retry", "retry", "exhausted"]

    detail = svc.tasks.detail(task_id)
    assert detail["status"] == "failed"
    finding = svc.db.one("SELECT status, task_id FROM findings WHERE id=?", (finding_id,))
    assert finding["status"] == "open"
    assert finding["task_id"] is None


def test_no_evidence_when_unreachable(svc: Services) -> None:
    _project_id, _page_id, finding_id = _setup_failing_finding(svc)
    task = svc.tasks.create_from_finding(finding_id, action_channel="code_change")
    task_id = task["id"]
    _advance_to_deployed(svc, task_id)

    site = FixedSite(unreachable=True)
    svc.verification.http_client_factory = _client_factory(site)

    decisions = [svc.verification.run_attempt(task_id)["decision"] for _ in range(model.MAX_ATTEMPTS)]
    assert decisions[-1] == "no_evidence"

    detail = svc.tasks.detail(task_id)
    assert detail["status"] == "verifying"
    assert detail["deploy_evidence_tr"]
    notif = svc.db.one("SELECT id FROM notifications WHERE kind='task.verify_unknown' AND project_id=?",
                       (_project_id,))
    assert notif is not None


def test_manual_retrigger(svc: Services) -> None:
    _project_id, _page_id, finding_id = _setup_failing_finding(svc)
    task = svc.tasks.create_from_finding(finding_id, action_channel="code_change")
    task_id = task["id"]
    _advance_to_deployed(svc, task_id)

    site = FixedSite(unreachable=True)
    svc.verification.http_client_factory = _client_factory(site)
    for _ in range(model.MAX_ATTEMPTS):
        svc.verification.run_attempt(task_id)

    before = svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='task.verify'")
    svc.verification.retrigger(task_id)
    after = svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='task.verify'")
    assert after == before + 1


def test_live_check_uses_the_crawl_budget(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """Doğrulama istekleri de sunucu bütçesinden geçer: başlangıçlar arası en az 1000 ms."""
    time = FakeTime()
    monkeypatch.setattr(verification_service, "shared_budgets", time.shared)
    project_id, _page_id, _finding_id = _setup_failing_finding(svc)
    _page(svc, project_id, "/blog/b", "Kısa")
    svc.findings.run_project(project_id)
    findings = svc.db.query("SELECT id, page_id, rule_key, rule_version_id FROM findings WHERE project_id=?",
                            (project_id,))
    starts: list[float] = []

    class Site(FixedSite):
        def handler(self, request: httpx2.Request) -> httpx2.Response:
            starts.append(time.t)
            return super().handler(request)

    svc.verification.http_client_factory = _client_factory(Site())
    results, *_ = svc.verification._check_pages(findings, "tek")
    assert results == [True, True] and starts == [0.0, 1.0]


def test_decide_pure_logic() -> None:
    assert model.decide([True]) == "retry"
    assert model.decide([True, True]) == "verified"
    assert model.decide([False, True, True]) == "verified"
    assert model.decide([False, False, False, False, False]) == "exhausted"
    assert model.decide([None, None, None, None, None]) == "no_evidence"
    assert model.decide([False, None, False, None, False]) == "exhausted"


def test_next_delay_seconds() -> None:
    assert model.next_delay_seconds(1) == 300
    assert model.next_delay_seconds(2) == 1800
    assert model.next_delay_seconds(3) == 7200
    assert model.next_delay_seconds(4) == 86400
    assert model.next_delay_seconds(5) is None
