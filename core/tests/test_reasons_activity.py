# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 40: Dizin sekmesi "Son işlemler" — rapor okuma, "Sorunu çöz", "Düzeltmeyi uygula" tıklamaları tek listede.
Ağa ve Chrome'a çıkılmaz (FakeRequester)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from pcc.indexing.reasons_activity import recent_activity
from pcc.services import Services
from test_indexing import make_project
from test_indexing_reasons import NOT_FOUND_TR, _seed_reason


def _report_job(svc: Services, project_ids: list[int] | None, *, manual: bool = True, status: str = "completed",
                result: dict | None = None, dedupe: str | None = None) -> int:
    job_id, _ = svc.queue.enqueue("indexing.google_report", payload={"manual": manual, "project_ids": project_ids},
                                  dedupe_key=dedupe, title_tr="Search Console raporu okuma")
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status=?, result_json=?, finished_at=created_at WHERE id=?",
                  (status, json.dumps(result) if result is not None else None, job_id))
    return job_id


def test_empty_project_has_no_activity(svc: Services) -> None:
    pid = make_project(svc)
    out = recent_activity(svc, pid)
    assert out["items"] == []
    assert out["last"] == {"rapor": None, "coz": None, "dogrula": None, "claude": None, "sitemap": None}
    assert out["active"] is False


def test_manual_report_runs_listed_scheduled_and_other_projects_skipped(svc: Services) -> None:
    pid = make_project(svc)
    _report_job(svc, [pid], result={"read": [pid], "errors": []})
    _report_job(svc, None, result={"read": [], "errors": [{"project_id": pid, "error_tr": "erişim yok"}]})
    _report_job(svc, [pid + 100], result={"read": [pid + 100], "errors": []})  # başka proje
    _report_job(svc, None, manual=False, result={"read": [pid], "errors": []})  # günlük otomatik okuma
    items = [i for i in recent_activity(svc, pid)["items"] if i["kind"] == "rapor"]
    assert len(items) == 2
    newest, older = items
    assert newest["status_tr"] == "Okunamadı" and newest["state"] == "bad"
    assert any(line["text_tr"] == "erişim yok" for line in newest["lines"])
    assert older["status_tr"] == "Okundu" and older["state"] == "ok"


def test_report_not_in_result_is_not_shown_as_read(svc: Services) -> None:
    """Kural 6: iş bitti ama bu site okunanlar arasında yoksa "Okundu" denmez."""
    pid = make_project(svc)
    _report_job(svc, [pid], result={"read": [], "errors": []})
    item = recent_activity(svc, pid)["last"]["rapor"]
    assert item["status_tr"] == "Bu site okunmadı"
    assert item["state"] == "neutral"


def test_running_report_marks_activity_active(svc: Services) -> None:
    pid = make_project(svc)
    _report_job(svc, [pid], status="running")
    out = recent_activity(svc, pid)
    assert out["active"] is True
    assert out["last"]["rapor"]["status_tr"] == "Okunuyor"


def test_solve_click_grouped_and_last_updated(svc: Services) -> None:
    pid = make_project(svc)
    a = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/a"])
    svc.gsc_reasons.solve(pid, [a])
    svc.gsc_reasons.solve(pid)  # "Tümünü çöz": aynı neden yeniden — ama 10 sn içinde, aynı tıklama sayılır
    out = recent_activity(svc, pid)
    coz = [i for i in out["items"] if i["kind"] == "coz"]
    assert len(coz) == 1
    assert coz[0]["count"] == 2
    assert out["last"]["coz"]["key"] == coz[0]["key"]


def test_solve_clicks_far_apart_are_separate(svc: Services) -> None:
    pid = make_project(svc)
    a = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/a"])
    svc.gsc_reasons.solve(pid, [a])
    with svc.db.tx() as c:
        c.execute("UPDATE gsc_fix_actions SET created_at='2026-01-01T00:00:00.000Z'")
    svc.gsc_reasons.solve(pid, [a])
    coz = [i for i in recent_activity(svc, pid)["items"] if i["kind"] == "coz"]
    assert len(coz) == 2
    assert coz[0]["summary_tr"] == NOT_FOUND_TR


def test_validate_click_status_follows_decision(svc: Services) -> None:
    pid = make_project(svc)
    a = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/a"])
    proposal = svc.gsc_reasons.propose_validation(pid, [a])
    item = recent_activity(svc, pid)["last"]["dogrula"]
    assert item["status_tr"] == "Onay bekliyor" and item["state"] == "waiting"
    svc.gsc_reasons.decide_validation(proposal["proposals"][0]["action_id"], False)
    item = recent_activity(svc, pid)["last"]["dogrula"]
    assert item["status_tr"] == "Reddedildi"
    assert item["finished_at"] is not None


def test_validate_click_on_unsupported_reason_still_recorded(svc: Services) -> None:
    """Elenen (Search Console'da düğmesi olmayan) neden için de tıklama kaydı tutulur; "Tamam" denmez."""
    pid = make_project(svc)
    a = _seed_reason(svc, pid, key="duplicate_google_chose",
                     text="Kopya, Google kullanıcıdan farklı bir standart sayfa seçti", urls=["https://ornek.com/k"])
    out = svc.gsc_reasons.propose_validation(pid, [a])
    assert out["proposals"] == [] and len(out["skipped"]) == 1
    item = recent_activity(svc, pid)["last"]["dogrula"]
    assert item["status_tr"] == "Desteklenmiyor"
    assert item["state"] == "neutral"


def test_activity_endpoint(svc: Services, client: TestClient) -> None:
    pid = make_project(svc)
    _report_job(svc, [pid], result={"read": [pid], "errors": []})
    r = client.get(f"/api/projects/{pid}/indexing/recent-activity?limit=5")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1 and body["last"]["rapor"]["status_tr"] == "Okundu"
    assert client.get("/api/projects/999/indexing/recent-activity").status_code == 404
