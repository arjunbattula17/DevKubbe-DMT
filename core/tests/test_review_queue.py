# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Kuyruğu (Faz 64): migration, taramadan otomatik besleme, tek açık kayıt, hücre/durum geçişleri, elle
ekleme, "Claude'a incelet" (sahte Claude çalıştırıcısı — gerçek CLI'ye çıkılmaz), sonuç ayrıştırma ve API."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import legacy_migrations
from pcc.claude.package import build_inspect_prompt
from pcc.claude.runner import DISALLOWED_TOOLS, DONE_MARKER, FakeClaudeRunner, tool_lists
from pcc.db.database import Database
from pcc.db.migrate import MIGRATIONS_DIR, migrate
from pcc.review import model
from pcc.review.service import ReviewError, ReviewNotFound, change_fields
from pcc.services import Services
from pcc.timeutil import now_iso
from pcc.uitest.runner import FakeUiTestRunner
from test_claude_fix import make_repo

_counter = [0]


@pytest.fixture(autouse=True)
def _claude_cli_present(monkeypatch: pytest.MonkeyPatch) -> None:
    real_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "claude" if n == "claude" else real_which(n, *a, **k))


def make_project(svc: Services, *, repo: Path | None = None) -> int:
    _counter[0] += 1
    pid = svc.projects.create({"name": f"Kuyruk {_counter[0]}", "primary_domain": f"kuyruk{_counter[0]}.com",
                               "connections": []})["id"]
    if repo is not None:
        svc.projects.update(pid, {"local_repo_path": str(repo)})
    return pid


def domain(svc: Services, pid: int) -> str:
    return str(svc.projects.get(pid)["primary_domain"])


def add_page(svc: Services, pid: int, path: str, *, state: str = "ok") -> tuple[int, str]:
    url = f"https://{domain(svc, pid)}{path}"
    now = now_iso()
    with svc.db.tx() as c:
        cur = c.execute("INSERT INTO pages(project_id, url, path, sources_json, first_seen_at, last_seen_at, state)"
                        " VALUES (?, ?, ?, '[]', ?, ?, ?)", (pid, url, path, now, now, state))
    return int(cur.lastrowid), url


def add_run(svc: Services) -> int:
    with svc.db.tx() as c:
        cur = c.execute("INSERT INTO crawl_runs(kind, status, project_ids_json, started_at) VALUES"
                        " ('full', 'completed', '[]', ?)", (now_iso(),))
    return int(cur.lastrowid)


def add_change(svc: Services, pid: int, page_id: int, run_id: int, kind: str, fields: list[str] | None = None, *,
               important: int = 1, summary: str = "Değişti") -> None:
    with svc.db.tx() as c:
        c.execute("INSERT INTO page_changes(project_id, page_id, run_id, detected_at, kind, fields_json, important,"
                  " summary_tr) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                  (pid, page_id, run_id, now_iso(), kind, json.dumps(fields or []), important, summary))


def items_of(svc: Services, pid: int, status: str = "tumu") -> list[dict]:
    return svc.review.list(project_id=pid, status=status)["items"]


# --- migration ---------------------------------------------------------------------------------------------------
@legacy_migrations
def test_migration_rebuilds_claude_runs_and_keeps_rows(tmp_path: Path) -> None:
    older = tmp_path / "eski"
    older.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if int(f.name[:4]) < 50:
            shutil.copy(f, older / f.name)
    db = Database(tmp_path / "x.db")
    db.init()
    migrate(db, tmp_path / "yedek", older)
    now = now_iso()
    with db.tx() as c:
        c.execute("INSERT INTO projects(id, name, slug, status, created_at, updated_at) VALUES"
                  " (1, 'P', 'pp', 'active', ?, ?)", (now, now))
        c.execute("INSERT INTO claude_fix_runs(project_id, status, prompt_tr, repo_path, created_at, kind,"
                  " calendar_item_ids_json, tool_profile) VALUES (1, 'tamam', 'eski', 'C:/d', ?, 'calendar',"
                  " '[5]', 'check')", (now,))
    applied = migrate(db, tmp_path / "yedek")
    assert applied[0] == "0050_kontrol_kuyrugu.sql"
    assert applied == sorted(f.name for f in MIGRATIONS_DIR.glob("*.sql") if int(f.name[:4]) >= 50)
    row = db.one("SELECT * FROM claude_fix_runs WHERE id=1")
    assert row["prompt_tr"] == "eski" and row["kind"] == "calendar" and row["tool_profile"] == "check"
    assert row["calendar_item_ids_json"] == "[5]" and row["review_item_ids_json"] == "[]"
    with db.tx() as c:
        c.execute("INSERT INTO claude_fix_runs(project_id, prompt_tr, repo_path, created_at, kind, tool_profile,"
                  " review_item_ids_json) VALUES (1, 'yeni', 'C:/d', ?, 'inspect', 'inspect', '[1]')", (now,))
    tables = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"review_items", "review_item_events", "review_settings"} <= tables
    assert db.scalar("PRAGMA foreign_key_check") is None


# --- otomatik besleme --------------------------------------------------------------------------------------------
def test_change_fields_rules() -> None:
    assert change_fields("tasarim", "new", True, [], "") == []
    assert change_fields("tasarim", "returned", True, [], "") == []
    assert change_fields("tasarim", "removed", True, [], "") is None
    assert change_fields("onemli", "redirected", True, ["final_url"], "") is None
    assert change_fields("tasarim", "changed", True, ["final_url", "h1"], "") is None
    assert change_fields("tasarim", "changed", True, ["h1", "links"], "") == ["h1"]
    assert change_fields("tasarim", "changed", True, ["links"], "") is None
    assert change_fields("tasarim", "changed", False, ["main_text"], "(ana metinde küçük değişiklik)") is None
    # Liste kartı dönüşümü (benzer turlar): başlık yapısı ve ana metin kuyruğa sokmaz
    listing = "Değişti: iç bağlantılar (liste kartlarında küçük değişiklik: başlık yapısı, ana metin)"
    assert change_fields("tasarim", "changed", False, ["links", "headings", "main_text"], listing) is None
    assert change_fields("tasarim", "changed", False, ["headings", "main_text"],
                         "Liste kartlarında küçük değişiklik: başlık yapısı, ana metin") is None
    assert change_fields("tasarim", "changed", True, ["meta_description"], "") is None
    assert change_fields("onemli", "changed", True, ["meta_description"], "") == ["meta_description"]
    assert change_fields("onemli", "changed", False, ["meta_description"], "") is None
    assert change_fields("onemli", "changed", False, ["images"], "") == ["images"]
    assert change_fields("yeni", "changed", True, ["h1"], "") is None
    assert change_fields("kapali", "new", True, [], "") is None


def test_sync_from_crawl_adds_new_and_design_changes_only(svc: Services) -> None:
    pid = make_project(svc)
    p_new, u_new = add_page(svc, pid, "/yeni")
    p_h1, u_h1 = add_page(svc, pid, "/h1")
    p_links, _ = add_page(svc, pid, "/baglanti")
    p_removed, _ = add_page(svc, pid, "/silindi", state="removed")
    p_redir, _ = add_page(svc, pid, "/yon")
    p_meta, _ = add_page(svc, pid, "/meta")
    run = add_run(svc)
    add_change(svc, pid, p_new, run, "new", summary="Yeni sayfa")
    add_change(svc, pid, p_h1, run, "changed", ["h1"], summary="H1 değişti")
    add_change(svc, pid, p_links, run, "changed", ["links"], important=0)
    add_change(svc, pid, p_removed, run, "removed")
    add_change(svc, pid, p_redir, run, "redirected", ["final_url"])
    add_change(svc, pid, p_meta, run, "changed", ["meta_description"])
    counts = svc.review.sync_from_crawl(pid, run)
    assert counts == {"added": 2, "updated": 0, "reopened": 0}
    rows = {r["url"]: r for r in items_of(svc, pid)}
    assert set(rows) == {u_new, u_h1}
    assert rows[u_new]["source"] == "change" and rows[u_new]["change_kind"] == "new"
    assert rows[u_h1]["fields"] == ["h1"] and rows[u_h1]["reason_tr"] == "H1 değişti"
    assert all(c["state"] == "bekliyor" for c in rows[u_h1]["cells"].values())  # kimse bakmadı: tamam değil
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='review.added'") == 1
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='review.sync'") == 1


def test_auto_mode_kapali_and_yeni(svc: Services) -> None:
    pid = make_project(svc)
    p1, _ = add_page(svc, pid, "/a")
    p2, u2 = add_page(svc, pid, "/b")
    svc.review.set_auto_mode(pid, "kapali")
    run = add_run(svc)
    add_change(svc, pid, p1, run, "new")
    assert svc.review.sync_from_crawl(pid, run)["added"] == 0
    svc.review.set_auto_mode(pid, "yeni")
    run2 = add_run(svc)
    add_change(svc, pid, p1, run2, "changed", ["h1"])
    add_change(svc, pid, p2, run2, "new")
    svc.review.sync_from_crawl(pid, run2)
    assert [r["url"] for r in items_of(svc, pid)] == [u2]
    with pytest.raises(ReviewError):
        svc.review.set_auto_mode(pid, "hepsi")


def test_single_open_record_and_reopen_after_close(svc: Services) -> None:
    pid = make_project(svc)
    page, url = add_page(svc, pid, "/tur")
    run = add_run(svc)
    add_change(svc, pid, page, run, "new")
    svc.review.sync_from_crawl(pid, run)
    item = items_of(svc, pid)[0]
    svc.review.set_cells(item["id"], {"light.mobile": "tamam", "dark.desktop": "sorun"})
    assert svc.review.get(item["id"])["status"] == "sorunlu"

    run2 = add_run(svc)
    add_change(svc, pid, page, run2, "changed", ["images"], summary="Görseller değişti")
    assert svc.review.sync_from_crawl(pid, run2)["updated"] == 1
    rows = items_of(svc, pid)
    assert len(rows) == 1  # aynı sayfanın tek açık kaydı
    again = svc.review.get(item["id"])
    assert again["change_count"] == 2 and again["status"] == "bekliyor"
    assert all(c["state"] == "bekliyor" for c in again["cells"].values())  # yeniden değişti: işaretler sıfırlandı
    assert any(e["kind"] == "changed_again" for e in again["events"])

    svc.review.set_status(item["id"], "tamam", note="Baktım")
    closed = svc.review.get(item["id"])
    assert closed["closed_at"] and closed["open"] is False
    run3 = add_run(svc)
    add_change(svc, pid, page, run3, "changed", ["h1"])
    assert svc.review.sync_from_crawl(pid, run3)["reopened"] == 1
    rows = items_of(svc, pid)
    assert len(rows) == 2  # eski kayıt silinmedi
    fresh = next(r for r in rows if r["open"])
    assert fresh["prev_item_id"] == item["id"] and fresh["url"] == url


# --- elle ekleme, durum, hücre -----------------------------------------------------------------------------------
def test_manual_add_relative_absolute_page_and_duplicate(svc: Services) -> None:
    pid = make_project(svc)
    page, url = add_page(svc, pid, "/hakkimizda")
    out = svc.review.add(pid, url="/hakkimizda", note="Menü kaydı")
    assert out["created"] is True
    item = out["item"]
    assert item["url"] == url and item["page_id"] == page and item["source"] == "manual"
    assert item["note_tr"] == "Menü kaydı"
    dup = svc.review.add(page_id=page, note="İkinci not")
    assert dup["created"] is False and dup["item"]["id"] == item["id"]
    assert "İkinci not" in dup["item"]["note_tr"]
    other = svc.review.add(pid, url=f"{domain(svc, pid)}/yeni-sayfa")
    assert other["item"]["url"].endswith("/yeni-sayfa") and other["item"]["page_id"] is None
    with pytest.raises(ReviewError):
        svc.review.add(pid, url="https://baska-site.com/x")
    with pytest.raises(ReviewError):
        svc.review.add(pid, url="")
    with pytest.raises(ReviewNotFound):
        svc.review.add(page_id=999999)


def test_status_and_cell_transitions(svc: Services) -> None:
    pid = make_project(svc)
    item = svc.review.add(pid, url="/a")["item"]
    assert item["status"] == "bekliyor"
    after = svc.review.set_cells(item["id"], {"light.desktop": "tamam"})
    assert after["status"] == "inceleniyor"
    assert after["cells"]["light.desktop"]["state"] == "tamam" and after["cells"]["light.desktop"]["by"]
    assert after["cell_counts"] == {"bekliyor": 5, "tamam": 1, "sorun": 0}
    after = svc.review.set_cells(item["id"], {"dark.mobile": "sorun"})
    assert after["status"] == "sorunlu"
    after = svc.review.set_cells(item["id"], {"dark.mobile": "tamam"})
    assert after["status"] == "inceleniyor"
    with pytest.raises(ReviewError):
        svc.review.set_cells(item["id"], {"dark.watch": "tamam"})
    svc.review.set_note(item["id"], "Not")
    assert svc.review.get(item["id"])["note_tr"] == "Not"
    done = svc.review.set_status(item["id"], "atlandi")
    assert done["status"] == "atlandi" and done["closed_by"]
    # yeniden açılabilir; ama aynı sayfanın başka açık kaydı varken açılamaz
    second = svc.review.add(pid, url="/a")["item"]
    assert second["id"] != item["id"]
    with pytest.raises(ReviewError, match="açık bir kaydı"):
        svc.review.set_status(item["id"], "bekliyor")
    with pytest.raises(ReviewError):
        svc.review.set_status(item["id"], "bitti")
    actions = {r["action"] for r in svc.db.query("SELECT action FROM audit_logs WHERE action LIKE 'review.%'")}
    assert {"review.add", "review.cells", "review.status", "review.note"} <= actions


def test_bulk_skip_and_counts(svc: Services) -> None:
    pid = make_project(svc)
    ids = [svc.review.add(pid, url=f"/s{i}")["item"]["id"] for i in range(3)]
    assert svc.review.count() == {"open": 3, "sorunlu": 0}
    svc.review.set_cells(ids[0], {"light.mobile": "sorun"})
    summary = svc.review.summary()
    assert summary["open"] == 3 and summary["sorunlu"] == 1 and summary["today"] == 3
    out = svc.review.bulk_status(ids[1:], "atlandi")
    assert sorted(out["updated"]) == sorted(ids[1:])
    assert svc.review.count() == {"open": 1, "sorunlu": 1}
    with pytest.raises(ReviewError):
        svc.review.bulk_status(ids, "sorunlu")


def test_uitest_results_shown_but_do_not_mark_cells(svc: Services) -> None:
    pid = make_project(svc)
    _, url = add_page(svc, pid, "/")
    item = svc.review.add(pid, url=url)["item"]
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop", "mobile"])
    svc.uitest.run(pid, urls=[url], runner=FakeUiTestRunner())
    got = svc.review.get(item["id"])
    assert got["uitest"] is not None and got["uitest"]["fresh"] is True
    assert set(got["uitest"]["cells"]) == {"light.desktop", "dark.desktop", "light.mobile", "dark.mobile"}
    assert got["uitest"]["results"] and "id" in got["uitest"]["results"][0]
    assert all(c["state"] == "bekliyor" for c in got["cells"].values())  # otomatik test hücreyi işaretlemez
    assert any(e["kind"] == "uitest" for e in got["events"])
    # UI Testleri'nde onaylanınca açık kayıt kapanır
    svc.uicoverage.approve(pid, [url], "tamam")
    assert svc.review.get(item["id"])["status"] == "tamam"


def test_status_tamam_approves_clean_tested_coverage(svc: Services) -> None:
    pid = make_project(svc)
    _, url = add_page(svc, pid, "/")
    svc.uicoverage.sync_inventory(pid)
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["desktop"])
    svc.uitest.run(pid, urls=[url], runner=FakeUiTestRunner())
    item = svc.review.add(pid, url=url, note="kontrol")["item"]
    # elle ekleme kapsamı "yeniden kontrol gerekli" yapar; yeniden test edilince onaylanabilir
    svc.uitest.run(pid, urls=[url], runner=FakeUiTestRunner())
    out = svc.review.set_status(item["id"], "tamam")
    assert out["coverage_tr"] == "UI kapsamında da onaylandı"
    assert svc.db.scalar("SELECT approved_at FROM ui_coverage WHERE project_id=? AND url=?", (pid, url))


# --- Claude'a incelet ---------------------------------------------------------------------------------------------
def test_inspect_profile_is_read_only() -> None:
    tools, allowed = tool_lists("inspect")
    assert "ToolSearch" in tools
    for forbidden in ("Edit", "Write", "Bash", "NotebookEdit"):
        assert forbidden not in tools and forbidden not in allowed
    for name in allowed:
        assert not name.startswith("Bash")
        assert name.rsplit("__", 1)[-1] not in ("click", "fill", "fill_form", "evaluate_script", "upload_file",
                                                "press_key", "type_text", "drag", "hover", "handle_dialog")
    assert "mcp__brave-canli__emulate" in allowed and "mcp__chrome-devtools__resize_page" in allowed
    assert "mcp__brave-canli__take_screenshot" in allowed
    assert not set(allowed) & set(DISALLOWED_TOOLS)


def test_build_inspect_prompt_contents() -> None:
    text = build_inspect_prompt("Örnek", [{"id": 7, "url": "https://ornek.com/a", "reason_tr": "H1 değişti",
                                           "fields_tr": "H1", "note_tr": "Menüye bak"}], site="ornek.com",
                                dark_mode_method="class-localstorage", dark_mode_selector="html.dark")
    assert "SAYFA #7: https://ornek.com/a" in text and "Menüye bak" in text
    assert "resize_page" in text and "emulate" in text and "take_screenshot" in text
    assert "390" in text and "1440" in text
    assert "html.dark" in text and "yapılamadı" in text
    assert "[SONUÇ] #<sayfa no>" in text
    assert "HİÇBİR dosyayı değiştirme" in text
    assert text.rstrip().endswith(DONE_MARKER) or DONE_MARKER in text


def test_parse_results() -> None:
    text = "\n".join([
        "Özet:",
        "[SONUÇ] #5 açık/mobil: tamam — taşma yok",
        "[SONUÇ] #5 koyu/masaüstü: sorun — başlık okunmuyor",
        "- [SONUÇ] #5 koyu/tablet: yapılamadı — tema açılmadı",
        "[SONUÇ] #5 açık/tablet: sorun yok — düzgün",
        "[SONUÇ] #5 genel: menü koyu temada kontrastsız",
        "[SONUÇ] #9 açık/mobil: tamam — başka kayıt",
        "[SONUÇ] #5 açık/saat: tamam",
    ])
    out = model.parse_results(text, [5])
    assert set(out) == {5}
    cells = out[5]["cells"]
    assert cells["light.mobile"] == ("tamam", "taşma yok")
    assert cells["dark.desktop"] == ("sorun", "başlık okunmuyor")
    assert cells["dark.tablet"][0] is None
    assert cells["light.tablet"][0] == "tamam"
    assert "menü koyu temada kontrastsız" in out[5]["general"]
    assert any("saat" in g for g in out[5]["general"])


def test_inspect_queues_run_and_applies_results(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc, repo=make_repo(tmp_path))
    a = svc.review.add(pid, url="/a", note="Menüye bak")["item"]
    b = svc.review.add(pid, url="/b")["item"]
    svc.review.set_cells(b["id"], {"light.mobile": "sorun"})  # kullanıcının işareti korunmalı
    out = svc.review.inspect([a["id"], b["id"]])
    assert len(out["started"]) == 1 and out["skipped"] == []
    run_id = out["started"][0]["run_id"]
    run = svc.db.one("SELECT * FROM claude_fix_runs WHERE id=?", (run_id,))
    assert run["kind"] == "inspect" and run["tool_profile"] == "inspect"
    assert json.loads(run["review_item_ids_json"]) == [a["id"], b["id"]]
    assert f"SAYFA #{a['id']}" in run["prompt_tr"] and "Menüye bak" in run["prompt_tr"]
    assert svc.db.scalar("SELECT kind FROM jobs WHERE id=?", (run["job_id"],)) == "claude.inspect_run"
    assert svc.review.get(a["id"])["status"] == "inceleniyor"
    assert svc.review.summary()["in_claude"] == 2
    # aynı kayıtlar ikinci kez gönderilmez
    again = svc.review.inspect([a["id"]])
    assert again["started"] == [] and "sürüyor" in again["skipped"][0]["text_tr"]

    result = "\n".join([
        *(f"[SONUÇ] #{a['id']} {k}: tamam — düzgün" for k in ("açık/mobil", "açık/tablet", "açık/masaüstü",
                                                               "koyu/mobil", "koyu/tablet")),
        f"[SONUÇ] #{a['id']} koyu/masaüstü: sorun — logo görünmüyor",
        f"[SONUÇ] #{a['id']} genel: koyu temada logo kayboluyor",
        f"[SONUÇ] #{b['id']} açık/mobil: tamam — Claude tamam dedi",
        DONE_MARKER,
    ])
    svc.claude_fix.runner = FakeClaudeRunner(result_tr=result)
    svc.claude_fix.run_job(run_id)
    call = svc.claude_fix.runner.calls[0]
    assert call["profile"] == "inspect" and call["auto"] is True
    got_a = svc.review.get(a["id"])
    assert got_a["cells"]["dark.desktop"]["state"] == "sorun" and got_a["cells"]["dark.desktop"]["source"] == "claude"
    assert got_a["cells"]["light.mobile"]["state"] == "tamam"
    assert got_a["status"] == "sorunlu"
    assert "logo kayboluyor" in got_a["claude_note_tr"]
    got_b = svc.review.get(b["id"])
    assert got_b["cells"]["light.mobile"]["state"] == "sorun" and got_b["cells"]["light.mobile"]["source"] == "user"
    assert got_b["cells"]["dark.mobile"]["state"] == "bekliyor"  # Claude yazmadı: bekliyor kalır (kural 6)
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='claude.inspect_done'") == 1


def test_inspect_unparsed_result_becomes_claude_note(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc, repo=make_repo(tmp_path))
    a = svc.review.add(pid, url="/a")["item"]
    run_id = svc.review.inspect([a["id"]])["started"][0]["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(result_tr="Sayfa genel olarak iyi görünüyor.")
    svc.claude_fix.run_job(run_id)
    got = svc.review.get(a["id"])
    assert got["claude_note_tr"] == "Sayfa genel olarak iyi görünüyor."
    assert all(c["state"] == "bekliyor" for c in got["cells"].values())


def test_inspect_skipped_when_kill_switch_or_closed(svc: Services, tmp_path: Path) -> None:
    pid = make_project(svc, repo=make_repo(tmp_path))
    a = svc.review.add(pid, url="/a")["item"]
    closed = svc.review.add(pid, url="/b")["item"]
    svc.review.set_status(closed["id"], "atlandi")
    svc.claude.set_kill_switch(True)
    out = svc.review.inspect([a["id"], closed["id"]])
    assert out["started"] == []
    texts = " ".join(s["text_tr"] for s in out["skipped"])
    assert "kill switch" in texts and "kapalı" in texts
    assert svc.db.scalar("SELECT count(*) FROM claude_fix_runs") == 0


# --- API ---------------------------------------------------------------------------------------------------------
def test_api_flow(client: TestClient, svc: Services) -> None:
    pid = make_project(svc)
    page, url = add_page(svc, pid, "/iletisim")
    r = client.post("/api/review/items", json={"page_id": page, "note": "Formu kontrol et"})
    assert r.status_code == 200, r.text
    item_id = r.json()["item"]["id"]
    assert client.get("/api/review/count").json() == {"open": 1, "sorunlu": 0}
    listed = client.get("/api/review/items", params={"project_id": pid}).json()
    assert listed["total"] == 1 and listed["items"][0]["path"] == "/iletisim"
    r = client.post(f"/api/review/items/{item_id}/cells", json={"cells": {"dark.tablet": "sorun"}})
    assert r.status_code == 200 and r.json()["status"] == "sorunlu"
    assert client.post(f"/api/review/items/{item_id}/cells", json={"cells": {"x.y": "tamam"}}).status_code == 400
    assert client.post(f"/api/review/items/{item_id}/note", json={"note": "yeni"}).json()["note_tr"] == "yeni"
    r = client.post(f"/api/review/items/{item_id}/status", json={"status": "tamam"})
    assert r.status_code == 200 and r.json()["status"] == "tamam"
    assert client.get("/api/review/items", params={"status": "kapali"}).json()["total"] == 1
    assert client.get("/api/review/items", params={"status": "yok"}).status_code == 400
    assert client.get("/api/review/items/999999").status_code == 404
    detail = client.get(f"/api/review/items/{item_id}").json()
    assert detail["events"] and detail["url"] == url
    summary = client.get("/api/review/summary").json()
    assert summary["closed_today"] == 1
    settings = client.get("/api/review/settings").json()
    assert any(p["project_id"] == pid and p["auto_mode"] == "tasarim" for p in settings["projects"])
    assert client.post(f"/api/review/settings/{pid}", json={"auto_mode": "onemli"}).status_code == 200
    assert svc.review.auto_mode(pid) == "onemli"
    assert client.post(f"/api/review/settings/{pid}", json={"auto_mode": "x"}).status_code == 422
    r = client.post("/api/review/items", json={"project_id": pid, "url": "/b"})
    second = r.json()["item"]["id"]
    r = client.post("/api/review/bulk", json={"item_ids": [second], "action": "atla"})
    assert r.status_code == 200 and r.json()["updated"] == [second]
    r = client.post("/api/review/bulk", json={"item_ids": [second], "action": "uitest"})
    assert r.status_code == 200 and r.json()["jobs"][0]["project_id"] == pid


def test_server_guard_editor_can_write_review_paths() -> None:
    from pcc.server_guard import EDITOR_WRITE

    def editor_ok(path: str) -> bool:
        return any(p.fullmatch(path) for p in EDITOR_WRITE)

    for path in ("/api/review/items", "/api/review/items/3/status", "/api/review/items/3/cells",
                 "/api/review/items/3/note", "/api/review/items/3/uitest", "/api/review/bulk", "/api/review/inspect",
                 "/api/review/settings/4"):
        assert editor_ok(path), path


# --- şablon grupları (Faz 74) ------------------------------------------------------------------------------------
def set_html(svc: Services, page_id: int, html: str, words: int) -> None:
    from pcc.crawl.blobstore import BlobStore

    key = BlobStore(svc.paths.blobs).put("html", html.encode("utf-8"))
    with svc.db.tx() as c:
        snap = c.execute("INSERT INTO page_snapshots(page_id, fetched_at, status, fields_json, hashes_json, html_blob,"
                         " extractor_version) VALUES (?, ?, 200, ?, '{}', ?, 'test')",
                         (page_id, now_iso(), json.dumps({"word_count": words}), key)).lastrowid
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap, page_id))


def test_template_key_and_blocks() -> None:
    from pcc.review import templates

    assert templates.template_key("https://x.com/hizmet-bolgeleri/nilufer-vip-kurye") == "/hizmet-bolgeleri/"
    assert templates.template_key("https://x.com/a/b/c/") == "/a/b/"
    assert templates.template_key("https://x.com/hakkimizda") is None
    assert templates.template_key("https://x.com/hizmet-bolgeleri/") is None
    assert templates.template_key("https://x.com/") is None
    html = ("<header><form id='teklif'></form></header><main><h1>Gemlik</h1><div class='table-wrap'><TABLE>"
            "</TABLE></div><details><summary>SSS</summary></details></main>")
    assert templates.blocks_of(html) == frozenset({"table", "details"})       # üst bilgideki form sayılmaz
    assert templates.blocks_of("<body><table></table><form></form></body>") == frozenset({"table", "form"})
    assert templates.variant_label(frozenset({"details", "table"})) == "tablo + açılır kutu"
    assert templates.variant_label(frozenset()) == "düz metin"
    assert templates.variant_label(None) == "içerik okunamadı"


def test_template_group_representatives_and_complete(svc: Services) -> None:
    pid = make_project(svc)
    plain = "<main><h1>İlçe</h1><p>Metin</p></main>"
    table = "<main><h1>İlçe</h1><div class='table-wrap'><table><tr><td>km</td></tr></table></div></main>"
    pages: dict[str, int] = {}
    for name, html, words in (("a", plain, 900), ("b", plain, 1200), ("c", plain, 800), ("d", table, 1000),
                              ("e", table, 1300), ("f", None, 0)):
        page_id, _ = add_page(svc, pid, f"/bolge/{name}")
        if html:
            set_html(svc, page_id, html, words)
        pages[name] = svc.review.add(page_id=page_id)["item"]["id"]
    other = svc.review.add(pid, url="/hakkimizda")["item"]["id"]

    listed = svc.review.list(project_id=pid)
    assert len(listed["templates"]) == 1
    group = listed["templates"][0]
    assert group["key"] == "/bolge/" and group["open"] == 6
    by_label = {v["label_tr"]: v for v in group["variants"]}
    assert by_label["düz metin"]["rep_id"] == pages["b"] and by_label["düz metin"]["count"] == 3   # en uzun içerik
    assert by_label["tablo"]["rep_id"] == pages["e"]
    assert by_label["içerik okunamadı"]["rep_id"] == pages["f"]    # HTML'i okunamayan kendi başına kontrol edilir
    assert sorted(group["inspect_ids"]) == sorted([pages["b"], pages["e"], pages["f"]])
    assert sorted(group["uitest_ids"]) == sorted([pages["a"], pages["c"], pages["d"]])
    item_tpl = {it["id"]: it["template"] for it in listed["items"]}
    assert item_tpl[other] is None
    assert item_tpl[pages["b"]]["representative"] is True and item_tpl[pages["a"]]["representative"] is False
    assert item_tpl[pages["a"]]["text_tr"] == "UI testi yapılmadı"

    # önizleme hiçbir şeyi kapatmaz; kapatılabilecek kayıt yokken onay hata verir
    preview = svc.review.complete_template(pid, "/bolge/")
    assert preview["ready"] == [] and preview["closed"] == []
    with pytest.raises(ReviewError):
        svc.review.complete_template(pid, "/bolge/", confirm=True)
    with pytest.raises(ReviewNotFound):
        svc.review.complete_template(pid, "/yok/")

    # UI testi temiz + temsilci kontrol edildi → düz metin türü kapanabilir; tablo türünün temsilcisi bekliyor
    svc.uitest.set_config(pid, dark_mode_method="prefers-color-scheme", devices=["mobile"])
    urls = [svc.review.get(pages[n])["url"] for n in ("a", "c", "d")]
    svc.uitest.run(pid, urls=urls, runner=FakeUiTestRunner())
    svc.review.set_cells(pages["b"], dict.fromkeys(model.CELL_KEYS, "tamam"))
    preview = svc.review.complete_template(pid, "/bolge/")
    assert sorted(r["id"] for r in preview["ready"]) == sorted([pages["a"], pages["b"], pages["c"]])
    blocked = {b["id"]: b["text_tr"] for b in preview["blocked"]}
    assert "henüz kontrol edilmedi" in blocked[pages["d"]] and pages["e"] in blocked and pages["f"] in blocked
    assert all(svc.review.get(pages[n])["status"] != "tamam" for n in "abc")

    out = svc.review.complete_template(pid, "/bolge/", confirm=True)
    assert sorted(out["closed"]) == sorted([pages["a"], pages["b"], pages["c"]])
    a = svc.review.get(pages["a"])
    assert a["status"] == "tamam" and any(f"#{pages['b']} temsilcisiyle" in e["detail_tr"] for e in a["events"])
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='review.template'") >= 1

    # kısmen tamamlanan grup kaybolmaz (açık 3 + bu turda kapanan 3); tablo temsilcisi sorunluysa tür kapanmaz
    group = svc.review.list(project_id=pid)["templates"][0]
    assert group["open"] == 3 and group["done"] == 3
    svc.review.set_cells(pages["e"], {"light.mobile": "sorun"})
    blocked = {b["id"]: b["text_tr"] for b in svc.review.complete_template(pid, "/bolge/")["blocked"]}
    assert "sorunlu" in blocked[pages["d"]]
    svc.review.set_cells(pages["e"], dict.fromkeys(model.CELL_KEYS, "tamam"))
    out = svc.review.complete_template(pid, "/bolge/", confirm=True)
    assert sorted(out["closed"]) == sorted([pages["d"], pages["e"]])
    assert svc.review.get(pages["f"])["status"] == "bekliyor"     # okunamayan sayfa kendi kontrolünü bekler


def test_template_complete_api_and_guard(client: TestClient, svc: Services) -> None:
    from pcc.server_guard import EDITOR_WRITE

    pid = make_project(svc)
    for name in "xyz":
        page_id, _ = add_page(svc, pid, f"/tur/{name}")
        set_html(svc, page_id, "<main><p>tur</p></main>", 100)
        svc.review.add(page_id=page_id)
    r = client.post("/api/review/templates/complete", json={"project_id": pid, "key": "/tur/"})
    assert r.status_code == 200 and r.json()["ready"] == [] and len(r.json()["blocked"]) == 3
    r = client.post("/api/review/templates/complete", json={"project_id": pid, "key": "/tur/", "confirm": True})
    assert r.status_code == 400 and "kapatılabilecek" in r.json()["detail"]
    assert client.post("/api/review/templates/complete", json={"project_id": pid, "key": "/yok/"}).status_code == 404
    assert any(p.fullmatch("/api/review/templates/complete") for p in EDITOR_WRITE)
