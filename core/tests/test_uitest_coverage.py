# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI kapsamı (Faz 28): envanter/şablon gruplama, crawl/git/ayar kaynaklı "yeniden gerekli", kayıt ve onay.
Gerçek tarayıcı kullanılmaz (FakeUiTestRunner); ağ yok."""

from __future__ import annotations

from pcc.services import Services
from pcc.timeutil import now_iso
from pcc.uitest.coverage import UiCoverageError
from pcc.uitest.runner import FakeUiTestRunner

_counter = [0]


def make_project(svc: Services) -> int:
    _counter[0] += 1
    return svc.projects.create({"name": f"Kapsam {_counter[0]}", "primary_domain": f"kapsam{_counter[0]}.com",
                                "connections": []})["id"]


def add_page(svc: Services, pid: int, url: str, *, page_type: str | None = "home", inlinks: int = 0,
            state: str = "ok") -> int:
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute(
            "INSERT INTO pages(project_id, url, path, page_type, sources_json, first_seen_at, last_seen_at, state,"
            " inlinks) VALUES (?, ?, '/x', ?, '[]', ?, ?, ?, ?)", (pid, url, page_type, now, now, state, inlinks))
    return int(cur.lastrowid)


def add_run(svc: Services) -> int:
    with svc.db.tx() as c:
        cur = c.execute("INSERT INTO crawl_runs(kind, status, project_ids_json, started_at) VALUES"
                        " ('full', 'completed', '[]', ?)", (now_iso(),))
    return int(cur.lastrowid)


def add_change(svc: Services, pid: int, page_id: int, run_id: int, kind: str, summary: str = "değişti") -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO page_changes(project_id, page_id, run_id, detected_at, kind, summary_tr)"
                  " VALUES (?, ?, ?, ?, ?, ?)", (pid, page_id, run_id, now_iso(), kind, summary))


def test_sync_inventory_groups_large_template_into_sample_and_tail(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/", page_type="home")
    for i in range(15):
        add_page(svc, pid, f"https://ornek.com/blog/{i}", page_type="blog_article", inlinks=i)
    svc.uicoverage.sync_inventory(pid)
    pages = {r["url"]: r for r in svc.uicoverage.pages(pid)["pages"]}
    assert pages["https://ornek.com/"]["group_mode"] == "direct"
    blog_rows = [r for u, r in pages.items() if u.startswith("https://ornek.com/blog/")]
    assert sum(1 for r in blog_rows if r["group_mode"] == "sample") == 3
    assert sum(1 for r in blog_rows if r["group_mode"] == "tail") == 12
    # en çok iç bağlantı alanlar örnek seçilir
    sample_urls = {r["url"] for r in blog_rows if r["group_mode"] == "sample"}
    assert "https://ornek.com/blog/14" in sample_urls


def test_small_group_is_all_direct(svc: Services) -> None:
    pid = make_project(svc)
    for i in range(3):
        add_page(svc, pid, f"https://ornek.com/t/{i}", page_type="tur")
    svc.uicoverage.sync_inventory(pid)
    pages = svc.uicoverage.pages(pid)["pages"]
    assert all(r["group_mode"] == "direct" for r in pages)


def test_sync_from_crawl_marks_tested_page_stale_but_not_untested(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid, "https://ornek.com/")
    svc.uicoverage.sync_inventory(pid)
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop"])
    svc.uitest.run(pid, urls=["https://ornek.com/"], runner=FakeUiTestRunner())
    row = svc.uicoverage.pages(pid)["pages"][0]
    assert row["status"] == "onay_bekliyor"

    run_id = add_run(svc)
    add_change(svc, pid, page_id, run_id, "changed", "H1 değişti")
    svc.uicoverage.sync_from_crawl(pid, run_id)
    row = svc.uicoverage.pages(pid)["pages"][0]
    assert row["status"] == "yeniden_gerekli" and row["stale_reason_tr"] == "H1 değişti"


def test_sync_from_crawl_new_page_is_untested_not_stale(svc: Services) -> None:
    pid = make_project(svc)
    page_id = add_page(svc, pid, "https://ornek.com/yeni")
    svc.uicoverage.sync_inventory(pid)
    run_id = add_run(svc)
    add_change(svc, pid, page_id, run_id, "new", "Yeni sayfa")
    svc.uicoverage.sync_from_crawl(pid, run_id)
    row = svc.uicoverage.pages(pid)["pages"][0]
    assert row["status"] == "test_edilmedi"
    events = svc.uicoverage.events(pid, "https://ornek.com/yeni")
    assert events and events[0]["kind"] == "new"


def test_record_run_clears_previous_approval_and_stale(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/")
    svc.uicoverage.sync_inventory(pid)
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop"])
    svc.uitest.run(pid, urls=["https://ornek.com/"], runner=FakeUiTestRunner())
    svc.uicoverage.approve(pid, ["https://ornek.com/"])
    assert svc.uicoverage.pages(pid)["pages"][0]["status"] == "onayli"
    svc.uitest.run(pid, urls=["https://ornek.com/"], runner=FakeUiTestRunner())
    row = svc.uicoverage.pages(pid)["pages"][0]
    assert row["status"] == "onay_bekliyor" and row["approved_at"] is None


def test_approve_rejects_untested_stale_and_issue_without_note(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/")
    svc.uicoverage.sync_inventory(pid)
    try:
        svc.uicoverage.approve(pid, ["https://ornek.com/"])
    except UiCoverageError:
        pass
    else:
        raise AssertionError("beklenen UiCoverageError (test edilmemiş)")

    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop"])

    class Broken(FakeUiTestRunner):
        def run(self, url: str, device: str, theme: str):
            r = super().run(url, device, theme)
            r.has_overflow = True
            return r

    svc.uitest.run(pid, urls=["https://ornek.com/"], runner=Broken())
    try:
        svc.uicoverage.approve(pid, ["https://ornek.com/"])
    except UiCoverageError:
        pass
    else:
        raise AssertionError("beklenen UiCoverageError (not gerekli)")
    out = svc.uicoverage.approve(pid, ["https://ornek.com/"], "bilinen üçüncü taraf hatası", accept_issues=True)
    assert out["approved"] == ["https://ornek.com/"]


def test_mark_from_commit_global_file_marks_tested_pages(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/")
    svc.uicoverage.sync_inventory(pid)
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop"])
    svc.uitest.run(pid, urls=["https://ornek.com/"], runner=FakeUiTestRunner())
    svc.uicoverage.mark_from_commit(pid, "abc1234567", "Header güncellendi", ["https://ornek.com/"], is_global=True)
    row = svc.uicoverage.pages(pid)["pages"][0]
    assert row["status"] == "yeniden_gerekli" and row["stale_kind"] == "global"


def test_config_change_marks_tested_pages_stale(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/")
    svc.uicoverage.sync_inventory(pid)
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop"])
    svc.uitest.run(pid, urls=["https://ornek.com/"], runner=FakeUiTestRunner())
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop", "mobile"])
    row = svc.uicoverage.pages(pid)["pages"][0]
    assert row["status"] == "yeniden_gerekli" and row["stale_kind"] == "config"


def test_next_batch_excludes_tail_unless_night(svc: Services) -> None:
    pid = make_project(svc)
    for i in range(15):
        add_page(svc, pid, f"https://ornek.com/blog/{i}", page_type="blog_article", inlinks=i)
    svc.uicoverage.sync_inventory(pid)
    manual = svc.uicoverage.next_batch(pid, night=False, limit=100)
    night = svc.uicoverage.next_batch(pid, night=True, limit=100)
    assert len(manual) == 3        # yalnız örnek (doğrudan sayfa yok)
    assert len(night) == 15        # örnek + sıradaki


def test_removed_page_leaves_scope(svc: Services) -> None:
    pid = make_project(svc)
    add_page(svc, pid, "https://ornek.com/eski", state="ok")
    svc.uicoverage.sync_inventory(pid)
    assert svc.uicoverage.summary(pid)["total"] == 1
    with svc.db.tx() as c:
        c.execute("UPDATE pages SET state='removed' WHERE project_id=?", (pid,))
    svc.uicoverage.sync_inventory(pid)
    assert svc.uicoverage.summary(pid)["total"] == 0
