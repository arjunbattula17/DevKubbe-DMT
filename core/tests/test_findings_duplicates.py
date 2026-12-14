# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgular ve Görevler (Faz 64): Genel SEO / Blog Makale eşdeğer kural tablosu, yinelenen SEO bulgusunu
listelemede gizleme (veri silinmez), sayfa tipi kapsamı, özet şeridi ve görev kaynağı."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from pcc.context import current_user
from pcc.crawl.blobstore import BlobStore
from pcc.findings import duplicates
from pcc.findings.service import FindingNotFound
from pcc.services import Services
from pcc.strategy.schema import load_text
from pcc.tasks import model as task_model
from pcc.timeutil import now_iso

HOST = "ikiz.test"
BUILTIN = Path(__file__).resolve().parents[1] / "src" / "pcc" / "strategy" / "builtin"

_RULE = """
  - id: {id}
    name: {name}
    category: seo
    severity: {severity}
    risk: A
    detector: {detector}
    recommendation: Düzeltin.
"""
_TITLE = "{type: text_length, params: {source: title, unit: chars, pass: [10, 65], warn: [5, 80], on_missing: FAIL}}"
_H1 = "{type: element_exists, params: {selector: h1, exclude_hidden: true}}"


def _strategy(key: str, page_types: str, rules: list[tuple[str, str, str, str]]) -> str:
    body = "".join(_RULE.format(id=i, name=n, severity=s, detector=d) for i, n, s, d in rules)
    return (f"schema: pcc.strategy/v1\nkey: {key}\nname: {key}\nversion: 1.0.0\ncategory: seo\n"
            f"description: Test\napplies_to:\n  page_types: [{page_types}]\nrules:{body}")


def _setup(svc: Services) -> int:
    pid = svc.projects.create({"name": "İkiz", "primary_domain": HOST})["id"]
    svc.strategies.import_text(_strategy("test-seo", "blog_article, landing", [
        ("SEO-001", "Title", "high", _TITLE), ("SEO-003", "Tek H1", "medium", _H1)]), "yaml")
    svc.strategies.import_text(_strategy("test-blog", "blog_article", [
        ("BLOG-001", "Title", "high", _TITLE), ("BLOG-002", "H1 mevcut", "high", _H1)]), "yaml")
    svc.strategies.activate("test-seo", "1.0.0")
    svc.strategies.activate("test-blog", "1.0.0")
    svc.strategies.add_assignment("test-seo", project_id=pid)
    svc.strategies.add_assignment("test-blog", project_id=pid, page_type_key="blog_article")
    return pid


def _page(svc: Services, pid: int, path: str, page_type: str) -> int:
    blobs = BlobStore(svc.paths.blobs)
    html = '<!doctype html><html lang="tr"><head><title>Kısa</title></head><body><p>İçerik</p></body></html>'
    key = blobs.put("html", html.encode())
    url, now = f"https://{HOST}{path}", now_iso()
    with svc.db.tx() as c:
        page_id = int(c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, state, first_seen_at, last_seen_at,"
            " last_checked_at, last_status) VALUES (?, ?, ?, ?, 'ok', ?, ?, ?, 200)",
            (pid, url, path, page_type, now, now, now)).lastrowid)
        snap = int(c.execute(
            "INSERT INTO page_snapshots(page_id, fetched_at, status, final_url, content_type, bytes, elapsed_ms,"
            " valid, fields_json, hashes_json, html_blob, extractor_version)"
            " VALUES (?, ?, 200, ?, 'text/html', ?, 10, 1, '{}', '{}', ?, 'test')",
            (page_id, now, url, len(html), key)).lastrowid)
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap, page_id))
    return page_id


def _rules_of(name: str) -> set[str]:
    doc = load_text((BUILTIN / name).read_text(encoding="utf-8"), "yaml")
    return {r["id"] for r in doc["rules"]}


def test_equivalence_table_matches_builtin_strategies() -> None:
    seo = _rules_of("genel-seo-1.1.0.yaml") & _rules_of("genel-seo-1.0.0.yaml")
    blog = _rules_of("blog-makale-1.0.0.yaml")
    for seo_key, blog_key in duplicates.pairs():
        assert seo_key in seo, seo_key
        assert blog_key in blog, blog_key
    assert ("SEO-001", "BLOG-001") in duplicates.pairs()
    assert ("SEO-002", "BLOG-004") in duplicates.pairs()
    assert {b for s, b in duplicates.pairs() if s == "SEO-003"} == {"BLOG-002", "BLOG-003"}


def test_seo_twin_hidden_on_blog_page_only(svc: Services) -> None:
    pid = _setup(svc)
    blog = _page(svc, pid, "/blog/a", "blog_article")
    landing = _page(svc, pid, "/umre", "landing")
    svc.findings.run_project(pid)
    total = svc.db.scalar("SELECT count(*) FROM findings WHERE project_id=?", (pid,))
    assert total == 6  # blog: SEO-001, SEO-003, BLOG-001, BLOG-002; landing: SEO-001, SEO-003

    shown = svc.findings.list(project_id=pid, include_duplicates=False)
    keys = {(f["page_id"], f["rule_key"]) for f in shown}
    assert keys == {(blog, "BLOG-001"), (blog, "BLOG-002"), (landing, "SEO-001"), (landing, "SEO-003")}
    # Veri silinmez: yinelenen bulgu hâlâ var ve istenince görünür.
    assert len(svc.findings.list(project_id=pid, include_duplicates=True)) == 6
    assert svc.db.scalar("SELECT count(*) FROM findings WHERE project_id=?", (pid,)) == 6

    # BLOG eşdeğeri kapanınca (ör. yanlış pozitif) SEO bulgusu yeniden listelenir.
    blog_title = next(f for f in shown if f["rule_key"] == "BLOG-001")
    svc.findings.transition(blog_title["id"], "false_positive")
    keys = {(f["page_id"], f["rule_key"]) for f in svc.findings.list(project_id=pid, include_duplicates=False)}
    assert (blog, "SEO-001") in keys and (blog, "SEO-003") not in keys


def test_api_scope_filters_and_clusters(client: TestClient, svc: Services) -> None:
    pid = _setup(svc)
    blog = _page(svc, pid, "/blog/a", "blog_article")
    _page(svc, pid, "/umre", "landing")
    svc.findings.run_project(pid)

    site = client.get(f"/api/findings?project_id={pid}&exclude_page_type=blog_article").json()
    assert {f["rule_key"] for f in site} == {"SEO-001", "SEO-003"}
    assert all(f["page_id"] != blog for f in site)

    only_blog = client.get(f"/api/findings?project_id={pid}&page_type=blog_article").json()
    assert {f["rule_key"] for f in only_blog} == {"BLOG-001", "BLOG-002"}
    with_dups = client.get(f"/api/findings?project_id={pid}&page_type=blog_article&include_duplicates=true").json()
    assert len(with_dups) == 4

    by_page = client.get(f"/api/findings?page_id={blog}").json()
    assert {f["rule_key"] for f in by_page} == {"BLOG-001", "BLOG-002"}

    clusters = client.get(f"/api/findings/clusters?project_id={pid}").json()
    assert {c["rule_key"] for c in clusters} == {"SEO-001", "SEO-003", "BLOG-001", "BLOG-002"}
    seo_cluster = next(c for c in clusters if c["rule_key"] == "SEO-001")
    assert seo_cluster["count"] == 1 and seo_cluster["page_count"] == 1
    blog_clusters = client.get(f"/api/findings/clusters?project_id={pid}&page_type=blog_article").json()
    assert {c["rule_key"] for c in blog_clusters} == {"BLOG-001", "BLOG-002"}


def test_summary_counts_and_unmeasured(client: TestClient, svc: Services) -> None:
    pid = _setup(svc)
    before = client.get(f"/api/findings/summary?project_id={pid}").json()
    assert before["rules_ran"] is False  # kural çalışmadıysa arayüz "—" gösterir (kural 6)

    _page(svc, pid, "/blog/a", "blog_article")
    _page(svc, pid, "/umre", "landing")
    svc.findings.run_project(pid)
    s = client.get(f"/api/findings/summary?project_id={pid}").json()
    assert s["rules_ran"] is True
    assert s["open_total"] == 4 and s["duplicates_hidden"] == 2
    assert s["high"] == 3 and s["critical"] == 0  # SEO-001 (landing), BLOG-001, BLOG-002
    site = client.get(f"/api/findings/summary?project_id={pid}&exclude_page_type=blog_article").json()
    assert site["open_total"] == 2 and site["duplicates_hidden"] == 0
    all_rows = client.get(f"/api/findings/summary?project_id={pid}&include_duplicates=true").json()
    assert all_rows["open_total"] == 6 and all_rows["duplicates_hidden"] == 0
    assert s["tasks_open"] == 0 and s["tasks_waiting_approval"] == 0

    finding = svc.findings.list(project_id=pid, rule_key="BLOG-001")[0]
    task = svc.tasks.create_from_finding(finding["id"], action_channel="manual")
    assert task["source"] == "finding"
    assert client.get(f"/api/findings/summary?project_id={pid}").json()["tasks_open"] == 1


def test_task_source() -> None:
    assert task_model.task_source(None) == "manual"
    assert task_model.task_source("gsc.reason:3:crawled_not_indexed") == "gsc"
    assert task_model.task_source("ab12cd") == "finding"


def test_member_sees_only_own_project_findings(svc: Services) -> None:
    """Faz 42 üyeliği bulgu listesine, kümelere, özete ve ayrıntıya da uygulanır (önceden süzülmüyordu)."""
    pid = _setup(svc)
    _page(svc, pid, "/umre", "landing")
    other = svc.projects.create({"name": "Başka", "primary_domain": "baska.test"})["id"]
    svc.findings.run_project(pid)
    own = svc.findings.list(project_id=pid)[0]
    user = svc.auth.create_user("deniz", "Uzun-ve-Guclu-Parola-2026", role="editor")
    with svc.db.tx() as c:
        c.execute("UPDATE users SET all_projects=0 WHERE id=?", (user["id"],))
        c.execute("INSERT INTO project_members(user_id, project_id, added_at) VALUES (?, ?, ?)",
                  (user["id"], other, now_iso()))
    token = current_user.set(SimpleNamespace(user_id=user["id"], username="deniz", role="editor"))
    try:
        assert svc.findings.list() == []
        assert svc.findings.clusters() == []
        assert svc.findings.summary()["open_total"] == 0
        with pytest.raises(FindingNotFound):
            svc.findings.detail(own["id"])
    finally:
        current_user.reset(token)
    assert len(svc.findings.list()) == 2  # masaüstü/yönetici kısıtsız
