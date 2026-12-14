# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 34: Search Console "Sayfa dizine ekleme" raporunu PCC'nin kendisinin okuması (gsc-panel'in eski Chrome
okuyucusunun taşınmış hâli). Hiçbir test gerçek ağa ya da Chrome'a çıkmaz (FakeRequester)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from pcc.gsc.panel import engine_reports
from pcc.indexing.chrome import FakeRequester, NotLoggedIn, report_date
from pcc.indexing.service import IndexingError
from pcc.services import Services
from pcc.timeutil import now_iso, utcnow
from test_indexing import make_project

PROPERTY = "sc-domain:ornek.com"


def test_report_date_parses_tr_format() -> None:
    assert report_date("21.09.2026") == "2026-09-21"
    assert report_date(None) is None
    assert report_date("bozuk") is None


def test_read_google_reports_stores_stats_and_history(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: {
            "indekste": 5939, "disinda": 3098, "guncelleme": "21.09.2026",
            "nedenler": [{"neden": "Yönlendirmeli sayfa", "kaynak": "Web sitesi", "adet": 640}],
            "gecmis": [{"tarih": "2026-09-19", "indekste": 5700, "disinda": 3090},
                      {"tarih": "2026-09-20", "indekste": 5710, "disinda": 3098}],
        },
    })
    out = svc.indexing.read_google_reports([pid])
    assert out == {"read": [pid], "errors": []}

    row = svc.db.one("SELECT in_index, excluded, extra_json FROM engine_index_stats WHERE project_id=? AND"
                      " engine='google' AND date='2026-09-21'", (pid,))
    assert row["in_index"] == 5939 and row["excluded"] == 3098
    extra = json.loads(row["extra_json"])
    assert extra["source"] == "pcc" and extra["report_date"] == "2026-09-21"
    assert extra["reasons"] == [{"reason": "Yönlendirmeli sayfa", "source": "Web sitesi", "count": 640}]

    hist = svc.db.query("SELECT date, in_index, excluded FROM engine_index_stats WHERE project_id=? AND"
                        " engine='google' ORDER BY date", (pid,))
    assert [(r["date"], r["in_index"], r["excluded"]) for r in hist] == [
        ("2026-09-19", 5700, 3090), ("2026-09-20", 5710, 3098), ("2026-09-21", 5939, 3098)]

    # öğrenilen hesap numarası geri yazılır
    assert svc.db.scalar("SELECT account_no FROM engine_sites WHERE engine='google' AND site=?",
                         (PROPERTY,)) == 0


def test_read_google_reports_overwrites_gsc_panel_row_same_day(svc: Services) -> None:
    """Aynı günün gsc-panel kaydı varsa PCC'nin okuduğu satır onun üzerine yazar (bkz. gsc/history.py)."""
    pid = make_project(svc)
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, extra_json,"
                  " fetched_at) VALUES (?, 'google', '2026-09-21', 5710, 3098, ?, ?)",
                  (pid, json.dumps({"source": "gsc-panel"}), now_iso()))
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: {"indekste": 5939, "disinda": 3098, "guncelleme": "21.09.2026", "nedenler": [], "gecmis": []},
    })
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT in_index, extra_json FROM engine_index_stats WHERE project_id=? AND engine='google'"
                      " AND date='2026-09-21'", (pid,))
    assert row["in_index"] == 5939
    assert json.loads(row["extra_json"])["source"] == "pcc"


def test_read_google_reports_access_denied_does_not_fabricate(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={PROPERTY: {"hata": "yetki"}})
    out = svc.indexing.read_google_reports([pid])
    assert out["read"] == []
    assert out["errors"] == [{"project_id": pid,
                              "error_tr": "Bu mülke Chrome'daki Google hesaplarıyla erişilemiyor"}]
    assert svc.db.scalar("SELECT count(*) FROM engine_index_stats WHERE project_id=?", (pid,)) == 0
    err = svc.db.scalar("SELECT last_error FROM engine_sites WHERE engine='google' AND site=?", (PROPERTY,))
    assert err and "erişilemiyor" in err


def test_read_google_reports_not_logged_in_fails_with_hint(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(logged_in=False)
    with pytest.raises(IndexingError, match="Chrome'u aç"):
        svc.indexing.read_google_reports([pid])


def test_read_google_reports_no_change_no_notification(svc: Services) -> None:
    pid = make_project(svc)
    report = {"indekste": 100, "disinda": 50, "guncelleme": "01.10.2026", "nedenler": [], "gecmis": []}
    svc.indexing.requester = FakeRequester(reports={PROPERTY: dict(report)})
    svc.indexing.read_google_reports([pid])
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind IN"
                         " ('gsc.index_added', 'gsc.index_dropped')") == 0

    # rapor tarihi değişmeden tekrar okunursa da bildirim çıkmaz
    svc.indexing.requester = FakeRequester(reports={PROPERTY: dict(report)})
    svc.indexing.read_google_reports([pid])
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind IN"
                         " ('gsc.index_added', 'gsc.index_dropped')") == 0


def test_read_google_reports_notifies_on_change(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: {"indekste": 100, "disinda": 50, "guncelleme": "01.10.2026", "nedenler": [], "gecmis": []}})
    svc.indexing.read_google_reports([pid])

    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: {"indekste": 130, "disinda": 60, "guncelleme": "02.10.2026", "nedenler": [], "gecmis": []}})
    svc.indexing.read_google_reports([pid])
    added = svc.db.one("SELECT title_tr FROM notifications WHERE kind='gsc.index_added'")
    assert added and "30" in added["title_tr"]

    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: {"indekste": 90, "disinda": 60, "guncelleme": "03.10.2026", "nedenler": [], "gecmis": []}})
    svc.indexing.read_google_reports([pid])
    dropped = svc.db.one("SELECT title_tr FROM notifications WHERE kind='gsc.index_dropped'")
    assert dropped and "40" in dropped["title_tr"]


def test_read_google_reports_no_projects_is_noop(svc: Services) -> None:
    assert svc.indexing.read_google_reports([]) == {"read": [], "errors": []}


def test_google_report_server_mode_waits_for_agent(svc: Services) -> None:
    """Faz 45: sunucuda Chrome okuması "Chrome (Search Console)" yetkili ajanı bekler; ajan yoksa hata değil
    `AgentUnavailable` (işçi işi "ajan bekleniyor" olarak kuyruğa döndürür)."""
    from pcc.agents.hub import AgentUnavailable

    pid = make_project(svc)
    svc.cfg.mode = "server"
    with pytest.raises(AgentUnavailable, match="çevrimiçi değil"):
        svc.indexing.read_google_reports([pid])


def test_engine_reports_marks_stale_report(svc: Services) -> None:
    pid = make_project(svc)
    old = (utcnow() - timedelta(days=30)).date().isoformat()
    reasons = [{"reason": "Yönlendirmeli sayfa", "source": "Web sitesi", "count": 10}]
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, extra_json,"
                  " fetched_at) VALUES (?, 'google', ?, 100, 50, ?, ?)",
                  (pid, old, json.dumps({"source": "pcc", "report_date": old, "reasons": reasons}), now_iso()))
    reports = engine_reports(svc.db, {pid}, ["google"], history=False)
    r = reports[("google", pid)]
    assert r["report_date"] == old
    assert r["stale"] is True


def test_engine_reports_marks_fresh_report_not_stale(svc: Services) -> None:
    pid = make_project(svc)
    today = utcnow().date().isoformat()
    reasons = [{"reason": "Yönlendirmeli sayfa", "source": "Web sitesi", "count": 10}]
    with svc.db.tx() as c:
        c.execute("INSERT INTO engine_index_stats(project_id, engine, date, in_index, excluded, extra_json,"
                  " fetched_at) VALUES (?, 'google', ?, 100, 50, ?, ?)",
                  (pid, today, json.dumps({"source": "pcc", "report_date": today, "reasons": reasons}), now_iso()))
    reports = engine_reports(svc.db, {pid}, ["google"], history=False)
    r = reports[("google", pid)]
    assert r["report_date"] == today
    assert r["stale"] is False


def test_read_google_reports_multiple_projects_each_tracked(svc: Services) -> None:
    pid1 = make_project(svc, domain="ornek.com", prop=PROPERTY)
    pid2 = make_project(svc, domain="deneme.com", prop="sc-domain:deneme.com")
    fake = FakeRequester(reports={
        PROPERTY: {"indekste": 1, "disinda": 1, "guncelleme": None, "nedenler": [], "gecmis": []}})
    svc.indexing.requester = fake
    out = svc.indexing.read_google_reports([pid1, pid2])
    # _projects() isimlere göre sıralar (COLLATE TR): "deneme.com" önce gelir
    assert fake.report_calls == ["sc-domain:deneme.com", PROPERTY]
    assert out["read"] == [pid1]
    assert out["errors"] == [{"project_id": pid2, "error_tr": "Bu mülke Chrome'daki Google hesaplarıyla erişilemiyor"}]


def test_fake_requester_not_logged_in_raises() -> None:
    fake = FakeRequester(logged_in=False)
    with pytest.raises(NotLoggedIn):
        fake.read_reports(["sc-domain:ornek.com"], {}, lambda *_: None, stop=lambda: False)
