# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 35: GSC dizine ekleme nedenleri — kayıt, teşhis, "Sorunu çöz", "Düzeltmeyi uygula". Ağa ve Chrome'a
çıkılmaz (FakeRequester)."""

from __future__ import annotations

import pytest

from pcc.indexing import reasons as catalog
from pcc.indexing.chrome import FakeRequester
from pcc.indexing.reasons_service import ReasonsError
from pcc.services import Services
from test_indexing import PROPERTY, add_page, make_project

REDIRECT_TR = "Yönlendirmeli sayfa"
NOT_FOUND_TR = "Bulunamadı (404)"
DISCOVERED_TR = "Keşfedildi - şu anda dizine eklenmemiş"
DUPLICATE_NO_CANONICAL_TR = "Kopya - standart sayfa seçilmedi"
UNKNOWN_TR = "Google'ın Henüz Kataloglamadığı Garip Bir Neden"


def _report(nedenler: list[dict]) -> dict:
    return {"indekste": 10, "disinda": 20, "guncelleme": "01.10.2026", "nedenler": nedenler, "gecmis": []}


def test_catalog_matches_both_google_phrasings_for_discovered_and_crawled() -> None:
    """2026-10-19 canlı denemede Örnek Umre'de Google'ın gerçek metni "eklenmemiş" değil "eklenmiş
    değil" çıktı; eski metin de (başka bir tarih/hesapta görülme ihtimaline karşı) hâlâ eşleşmeli."""
    for text in ("Keşfedildi - şu anda dizine eklenmemiş", "Keşfedildi - şu anda dizine eklenmiş değil"):
        entry = catalog.catalog_entry(text)
        assert entry is not None and entry.key == "discovered_not_indexed"
    for text in ("Tarandı - şu anda dizine eklenmemiş", "Tarandı - şu anda dizine eklenmiş değil"):
        entry = catalog.catalog_entry(text)
        assert entry is not None and entry.key == "crawled_not_indexed"


def test_store_maps_known_reason_and_creates_row(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: _report([{"neden": REDIRECT_TR, "kaynak": "Web sitesi", "adet": 5}])})
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT * FROM gsc_index_reasons WHERE project_id=?", (pid,))
    assert row["reason_key"] == "redirect_page"
    assert row["page_count"] == 5
    assert row["in_report"] == 1
    assert row["pcc_state"] == "acik"


def test_store_unknown_reason_is_flagged_not_fabricated(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: _report([{"neden": UNKNOWN_TR, "kaynak": "Web sitesi", "adet": 3}])})
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT * FROM gsc_index_reasons WHERE project_id=?", (pid,))
    assert row["reason_key"].startswith("bilinmiyor:")


def test_store_rekeys_stale_unknown_row_when_catalog_later_learns_it(
    svc: Services, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """2026-10-19: katalog 'bilinmiyor' kalan bir metni sonradan öğrenince (bkz. reasons.py _TEXT_TO_KEY
    düzeltmesi) eski satır çöp 'düzeldi' kaydı olarak kalıp yenisi sıfırdan açılmamalı — aynı satır yeniden
    anahtarlanmalı (sayaç/geçmiş kaybolmamalı)."""
    text = "Google'ın Henüz Kataloglamadığı Ama Yarın Öğrenecek Bir Neden"
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: _report([{"neden": text, "kaynak": "Web sitesi", "adet": 7}])})
    svc.indexing.read_google_reports([pid])
    first = svc.db.one("SELECT id, reason_key FROM gsc_index_reasons WHERE project_id=?", (pid,))
    assert first["reason_key"].startswith("bilinmiyor:")

    monkeypatch.setitem(catalog._TEXT_TO_KEY, catalog.normalize_reason_text(text), "redirect_page")
    svc.indexing.read_google_reports([pid])
    rows = svc.db.query("SELECT id, reason_key, page_count, in_report FROM gsc_index_reasons WHERE project_id=?",
                        (pid,))
    assert len(rows) == 1  # yeni ayrı satır açılmadı
    assert rows[0]["id"] == first["id"]
    assert rows[0]["reason_key"] == "redirect_page"
    assert rows[0]["in_report"] == 1


def test_store_missing_reason_not_deleted_marked_fixed(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: _report([{"neden": REDIRECT_TR, "kaynak": "Web sitesi", "adet": 5}])})
    svc.indexing.read_google_reports([pid])
    first = svc.db.one("SELECT id FROM gsc_index_reasons WHERE project_id=?", (pid,))

    svc.indexing.requester = FakeRequester(reports={PROPERTY: _report([])})
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT in_report, pcc_state FROM gsc_index_reasons WHERE id=?", (first["id"],))
    assert row["in_report"] == 0
    assert row["pcc_state"] == "duzeldi"
    # satır silinmedi
    assert svc.db.scalar("SELECT count(*) FROM gsc_index_reasons WHERE id=?", (first["id"],)) == 1


def test_store_regression_after_fixed_reopens_and_notifies(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: _report([{"neden": REDIRECT_TR, "kaynak": "Web sitesi", "adet": 5}])})
    svc.indexing.read_google_reports([pid])
    first = svc.db.one("SELECT id FROM gsc_index_reasons WHERE project_id=?", (pid,))

    svc.indexing.requester = FakeRequester(reports={PROPERTY: _report([])})
    svc.indexing.read_google_reports([pid])
    assert svc.db.scalar("SELECT pcc_state FROM gsc_index_reasons WHERE id=?", (first["id"],)) == "duzeldi"

    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: _report([{"neden": REDIRECT_TR, "kaynak": "Web sitesi", "adet": 3}])})
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT in_report, pcc_state FROM gsc_index_reasons WHERE id=?", (first["id"],))
    assert row["in_report"] == 1
    assert row["pcc_state"] == "acik"
    notif = svc.db.one("SELECT kind, severity FROM notifications WHERE kind='gsc.reason_regressed'")
    assert notif is not None
    assert notif["severity"] == "warning"


def test_store_reason_detail_writes_examples_and_item_key(svc: Services) -> None:
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(
        reports={PROPERTY: _report([{"neden": NOT_FOUND_TR, "kaynak": "Web sitesi", "adet": 2}])},
        reasons={NOT_FOUND_TR: {"ilk_tespit": "1 Eki 2026", "dogrulama_metni": "Başlamadı", "etkilenen": 2,
                                "ornekler": [{"url": "https://ornek.com/a", "son_tarama": "1 Eki 2026"},
                                            {"url": "https://ornek.com/b", "son_tarama": "2 Eki 2026"}],
                                "item_key": "KEY-404"}})
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT * FROM gsc_index_reasons WHERE project_id=?", (pid,))
    assert row["item_key"] == "KEY-404"
    assert row["validation_state"] == "baslamadi"
    assert row["examples_read"] == 2
    urls = svc.db.query("SELECT url FROM gsc_index_reason_urls WHERE reason_id=? ORDER BY url", (row["id"],))
    assert [u["url"] for u in urls] == ["https://ornek.com/a", "https://ornek.com/b"]


def test_store_reason_detail_missing_example_marked_not_present(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """2026-10-20: aynı Türkiye takvim günü içinde zaten tam okunmuş (item_key bulunmuş) bir neden artık
    Chrome'a tekrar gidilmeden atlanıyor (hız şikâyeti); bu yüzden "düzeldi" senaryosu burada bir gün sonraki
    okumayı simüler — Google'ın raporu da günde en fazla bir kez güncellendiği için gerçek davranışla örtüşür."""
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(
        reports={PROPERTY: _report([{"neden": NOT_FOUND_TR, "kaynak": "Web sitesi", "adet": 1}])},
        reasons={NOT_FOUND_TR: {"ornekler": [{"url": "https://ornek.com/a", "son_tarama": "1 Eki 2026"}],
                                "item_key": "KEY-404"}})
    svc.indexing.read_google_reports([pid])
    reason_id = svc.db.scalar("SELECT id FROM gsc_index_reasons WHERE project_id=?", (pid,))

    import datetime as dt

    import pcc.indexing.service as service_module
    from pcc.timeutil import tr_now

    monkeypatch.setattr(service_module, "tr_now", lambda: tr_now() + dt.timedelta(days=1))
    svc.indexing.requester = FakeRequester(
        reports={PROPERTY: _report([{"neden": NOT_FOUND_TR, "kaynak": "Web sitesi", "adet": 1}])},
        reasons={NOT_FOUND_TR: {"ornekler": [], "item_key": "KEY-404"}})
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT present FROM gsc_index_reason_urls WHERE reason_id=? AND url=?",
                     (reason_id, "https://ornek.com/a"))
    assert row["present"] == 0
    assert svc.db.scalar("SELECT count(*) FROM gsc_index_reason_urls WHERE reason_id=?", (reason_id,)) == 1


def test_store_reason_detail_skipped_same_day_when_already_fresh(svc: Services) -> None:
    """2026-10-20: aynı gün içinde "Raporu şimdi oku" ikinci kez tetiklenince, zaten item_key'i bulunmuş ve
    doğrulaması 'başladı' durumunda olmayan nedenler için Chrome'a hiç gidilmez (eski örnekler korunur)."""
    pid = make_project(svc)
    svc.indexing.requester = FakeRequester(
        reports={PROPERTY: _report([{"neden": NOT_FOUND_TR, "kaynak": "Web sitesi", "adet": 1}])},
        reasons={NOT_FOUND_TR: {"ornekler": [{"url": "https://ornek.com/a", "son_tarama": "1 Eki 2026"}],
                                "item_key": "KEY-404"}})
    svc.indexing.read_google_reports([pid])
    reason_id = svc.db.scalar("SELECT id FROM gsc_index_reasons WHERE project_id=?", (pid,))

    svc.indexing.requester = FakeRequester(
        reports={PROPERTY: _report([{"neden": NOT_FOUND_TR, "kaynak": "Web sitesi", "adet": 1}])},
        reasons={NOT_FOUND_TR: {"ornekler": [], "item_key": "KEY-404"}})
    svc.indexing.read_google_reports([pid])
    row = svc.db.one("SELECT present FROM gsc_index_reason_urls WHERE reason_id=? AND url=?",
                     (reason_id, "https://ornek.com/a"))
    assert row["present"] == 1


def _seed_reason(svc: Services, pid: int, *, key: str, text: str, urls: list[str]) -> int:
    svc.indexing.requester = FakeRequester(reports={
        PROPERTY: _report([{"neden": text, "kaynak": "Web sitesi", "adet": len(urls)}])})
    svc.indexing.read_google_reports([pid])
    reason_id = svc.db.scalar("SELECT id FROM gsc_index_reasons WHERE project_id=? AND reason_key=?", (pid, key))
    now = svc.db.scalar("SELECT read_at FROM gsc_index_reasons WHERE id=?", (reason_id,))
    with svc.db.tx() as c:
        for url in urls:
            c.execute("INSERT INTO gsc_index_reason_urls(reason_id, url, first_seen, last_seen, present)"
                      " VALUES (?, ?, ?, ?, 1)", (reason_id, url, now, now))
    return reason_id


def test_diagnose_sitemap_check_finds_contradiction(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="excluded_noindex",
                             text="\"noindex\" etiketi tarafından hariç tutuldu",
                             urls=["https://ornek.com/noindex-ama-sitemapte"])
    add_page(svc, pid, "https://ornek.com/noindex-ama-sitemapte", in_sitemap=1)
    svc.gsc_reasons.diagnose(pid, reason_id)
    row = svc.db.one("SELECT diagnosis_tr FROM gsc_index_reason_urls WHERE reason_id=?", (reason_id,))
    assert row["diagnosis_tr"].startswith("Çelişki")


def test_diagnose_live_check_queues_crawl(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR,
                             urls=["https://ornek.com/eski-sayfa"])
    out = svc.gsc_reasons.diagnose(pid, reason_id)
    assert out["urls_queued"] == 1
    job = svc.db.one("SELECT payload_json FROM jobs WHERE kind='crawl.pages'")
    assert job is not None


def test_solve_opens_task_for_contradiction(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="excluded_noindex",
                             text="\"noindex\" etiketi tarafından hariç tutuldu",
                             urls=["https://ornek.com/noindex-ama-sitemapte"])
    add_page(svc, pid, "https://ornek.com/noindex-ama-sitemapte", in_sitemap=1)
    out = svc.gsc_reasons.solve(pid, [reason_id])
    assert out["tasks_opened"] == 1
    task_id = svc.db.scalar("SELECT task_id FROM gsc_index_reasons WHERE id=?", (reason_id,))
    assert task_id is not None
    task = svc.db.one("SELECT title_tr, action_channel FROM tasks WHERE id=?", (task_id,))
    assert "noindex" in task["title_tr"].lower()
    assert task["action_channel"] == "code_change"


def test_solve_marks_expected_without_task(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="excluded_noindex",
                             text="\"noindex\" etiketi tarafından hariç tutuldu",
                             urls=["https://ornek.com/kasitli-noindex"])
    add_page(svc, pid, "https://ornek.com/kasitli-noindex", in_sitemap=0)
    out = svc.gsc_reasons.solve(pid, [reason_id])
    assert out["tasks_opened"] == 0
    assert out["expected"] == 1
    assert svc.db.scalar("SELECT pcc_state FROM gsc_index_reasons WHERE id=?", (reason_id,)) == "beklenen"


def test_solve_index_candidate_defers_to_auto_index(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="discovered_not_indexed", text=DISCOVERED_TR,
                             urls=["https://ornek.com/yeni-sayfa"])
    out = svc.gsc_reasons.solve(pid, [reason_id])
    assert out["tasks_opened"] == 0
    assert out["index_candidates"] >= 1
    assert svc.db.scalar("SELECT pcc_state FROM gsc_index_reasons WHERE id=?", (reason_id,)) == "cozuluyor"


def test_solve_crawled_not_indexed_opens_content_task(svc: Services) -> None:
    """Faz 63: "Tarandı - dizine eklenmemiş" istek kuyruğuna bırakılmaz (istek çözmez, hakkı harcar); içerik
    görevi açılır."""
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="crawled_not_indexed", text="Tarandı - şu anda dizine eklenmemiş",
                             urls=["https://ornek.com/ince-sayfa"])
    out = svc.gsc_reasons.solve(pid, [reason_id])
    assert out["tasks_opened"] == 1 and out["index_candidates"] == 0


def test_solve_unknown_reason_opens_task(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key=f"bilinmiyor:{UNKNOWN_TR.lower()}", text=UNKNOWN_TR,
                             urls=["https://ornek.com/garip"])
    out = svc.gsc_reasons.solve(pid, [reason_id])
    assert out["tasks_opened"] == 1


def test_solve_same_reason_twice_updates_single_task(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="duplicate_no_canonical", text=DUPLICATE_NO_CANONICAL_TR,
                             urls=["https://ornek.com/bos"])
    svc.gsc_reasons.solve(pid, [reason_id])
    task_id_1 = svc.db.scalar("SELECT task_id FROM gsc_index_reasons WHERE id=?", (reason_id,))
    svc.gsc_reasons.solve(pid, [reason_id])
    task_id_2 = svc.db.scalar("SELECT task_id FROM gsc_index_reasons WHERE id=?", (reason_id,))
    assert task_id_1 == task_id_2
    assert svc.db.scalar("SELECT count(*) FROM tasks WHERE project_id=?", (pid,)) == 1


def test_propose_validation_warns_on_still_broken(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR,
                             urls=["https://ornek.com/hala-404"])
    with svc.db.tx() as c:
        c.execute("UPDATE gsc_index_reason_urls SET diagnosis_tr='Hâlâ hatalı (durum: error, HTTP 404)'"
                  " WHERE reason_id=?", (reason_id,))
    out = svc.gsc_reasons.propose_validation(pid, [reason_id])
    assert out["proposals"][0]["still_broken_count"] == 1
    assert out["proposals"][0]["warning_tr"]


def test_propose_validation_skips_non_validatable_reason(svc: Services) -> None:
    """duplicate_google_chose'da Search Console'un 'Düzeltmeyi doğrula' düğmesi yok (doğrulama sütunu "Yok").
    Chrome'a hiç gidilmeden, propose aşamasında `skipped` listesine düşüyor; toplu çağrıda diğer nedenleri
    engellemiyor."""
    pid = make_project(svc)
    unsupported_id = _seed_reason(svc, pid, key="duplicate_google_chose",
                                  text="Kopya, Google kullanıcıdan farklı bir standart sayfa seçti",
                                  urls=["https://ornek.com/kopya"])
    supported_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/404"])
    out = svc.gsc_reasons.propose_validation(pid, [unsupported_id, supported_id])
    assert out["skipped"] == [{
        "reason_id": unsupported_id, "reason_tr": "Kopya, Google kullanıcıdan farklı bir standart sayfa seçti",
        "skip_reason_tr": "Search Console'da bu neden için 'Düzeltmeyi doğrula' düğmesi yok (hata/uyarı değil,"
                          " bilgi amaçlı bir durum).",
    }]
    assert len(out["proposals"]) == 1 and out["proposals"][0]["reason_id"] == supported_id


def test_decide_validation_reject_records_action(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/x"])
    proposal = svc.gsc_reasons.propose_validation(pid, [reason_id])
    action_id = proposal["proposals"][0]["action_id"]
    out = svc.gsc_reasons.decide_validation(action_id, False, note_tr="henüz değil")
    assert out["status"] == "reddedildi"
    assert svc.db.scalar("SELECT status FROM gsc_fix_actions WHERE id=?", (action_id,)) == "reddedildi"


def test_decide_validation_approve_queues_job(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/x"])
    proposal = svc.gsc_reasons.propose_validation(pid, [reason_id])
    action_id = proposal["proposals"][0]["action_id"]
    out = svc.gsc_reasons.decide_validation(action_id, True)
    assert out["status"] == "calisiyor"
    job = svc.db.one("SELECT kind FROM jobs WHERE id=?", (out["job_id"],))
    assert job["kind"] == "indexing.validate_fix"


def test_decide_validation_twice_rejected(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/x"])
    proposal = svc.gsc_reasons.propose_validation(pid, [reason_id])
    action_id = proposal["proposals"][0]["action_id"]
    svc.gsc_reasons.decide_validation(action_id, True)
    with pytest.raises(ReasonsError):
        svc.gsc_reasons.decide_validation(action_id, True)


def test_run_validation_clicks_once_and_records_result(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/x"])
    with svc.db.tx() as c:
        c.execute("UPDATE gsc_index_reasons SET item_key='KEY-404' WHERE id=?", (reason_id,))
    proposal = svc.gsc_reasons.propose_validation(pid, [reason_id])
    action_id = proposal["proposals"][0]["action_id"]
    svc.indexing.requester = FakeRequester(validations={"KEY-404": {"durum": "tamam"}})
    out = svc.gsc_reasons.run_validation(action_id)
    assert out["status"] == "tamam"
    assert svc.db.scalar("SELECT status FROM gsc_fix_actions WHERE id=?", (action_id,)) == "tamam"
    assert svc.db.scalar("SELECT pcc_state FROM gsc_index_reasons WHERE id=?", (reason_id,)) == "dogrulama_basladi"
    assert svc.indexing.requester.validate_calls == ["KEY-404"]


def test_run_validation_already_running(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/x"])
    with svc.db.tx() as c:
        c.execute("UPDATE gsc_index_reasons SET item_key='KEY-404' WHERE id=?", (reason_id,))
    proposal = svc.gsc_reasons.propose_validation(pid, [reason_id])
    action_id = proposal["proposals"][0]["action_id"]
    svc.indexing.requester = FakeRequester(validations={"KEY-404": {"durum": "zaten_suruyor"}})
    out = svc.gsc_reasons.run_validation(action_id)
    assert out["status"] == "zaten_suruyor"


def test_run_validation_without_item_key_learns_it_from_report(svc: Services) -> None:
    """2026-10-20, Örnek Tur: item_key'i bilinmeyen 5 neden Chrome'a hiç gitmeden "desteklenmiyor" düşüyordu.
    Artık rapordaki neden satırından öğrenilip tıklanıyor ve item_key kaydediliyor."""
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/x"])
    proposal = svc.gsc_reasons.propose_validation(pid, [reason_id])
    action_id = proposal["proposals"][0]["action_id"]
    svc.indexing.requester = FakeRequester(reasons={NOT_FOUND_TR: {"item_key": "KEY-404"}},
                                           validations={"KEY-404": {"durum": "tamam"}})
    out = svc.gsc_reasons.run_validation(action_id)
    assert out["status"] == "tamam"
    assert svc.indexing.requester.validate_calls == ["KEY-404"]
    assert svc.db.scalar("SELECT item_key FROM gsc_index_reasons WHERE id=?", (reason_id,)) == "KEY-404"


def test_run_validation_reason_missing_from_report_unsupported(svc: Services) -> None:
    pid = make_project(svc)
    reason_id = _seed_reason(svc, pid, key="not_found_404", text=NOT_FOUND_TR, urls=["https://ornek.com/x"])
    proposal = svc.gsc_reasons.propose_validation(pid, [reason_id])
    action_id = proposal["proposals"][0]["action_id"]
    svc.indexing.requester = FakeRequester()
    out = svc.gsc_reasons.run_validation(action_id)
    assert out["status"] == "desteklenmiyor"
    assert svc.db.scalar("SELECT item_key FROM gsc_index_reasons WHERE id=?", (reason_id,)) is None


@pytest.mark.parametrize("key", ["discovered_not_indexed", "crawled_not_indexed", "alternate_canonical",
                                 "duplicate_no_canonical"])
def test_reasons_with_live_validate_button_are_proposed(svc: Services, key: str) -> None:
    """2026-10-20 Örnek Tur salt-okunur kontrolü: bu nedenlerde Search Console'da 'Düzeltmeyi doğrula' düğmesi
    var; önceki "düğme yok" kararı düğme metninin eşleşmemesinden kaynaklanıyordu."""
    from pcc.indexing.reasons import _TEXT_TO_KEY

    pid = make_project(svc)
    text = next(t for t, k in _TEXT_TO_KEY.items() if k == key)
    reason_id = _seed_reason(svc, pid, key=key, text=text, urls=["https://ornek.com/x"])
    out = svc.gsc_reasons.propose_validation(pid, [reason_id])
    assert out["skipped"] == [] and len(out["proposals"]) == 1


VALIDATE_BUTTON_PAGE = """
const dugmeler = [
  {textContent: "help_outline", innerText: "HELP_OUTLINE", getAttribute: () => null, disabled: false},
  {textContent: " düzeltmeyi doğrula ", innerText: "DÜZELTMEYİ DOĞRULA", getAttribute: (a) => a === "aria-disabled"
    ? "false" : null, disabled: false, click() { globalThis.tiklandi = true; }},
];
globalThis.document = {querySelectorAll: () => dugmeler, body: {innerText: "Doğrulama\\nBaşlatılmadı"}};
"""


def test_validate_button_js_matches_uppercase_turkish_text() -> None:
    """Search Console düğmeyi "DÜZELTMEYİ DOĞRULA" diye büyük harfle gösteriyor; "İ" JS'in /i bayrağıyla "i"ye
    eşlenmediği için düğme hiç bulunamıyordu. Betikler gerçek bir JS motorunda denenir (node yoksa atlanır)."""
    import json
    import shutil
    import subprocess

    from pcc.indexing.chrome import BODY_STARTED_JS, VALIDATE_CLICK_JS, VALIDATION_STATE_JS

    node = shutil.which("node")
    if not node:
        pytest.skip("node yok")
    script = (VALIDATE_BUTTON_PAGE + f"const durum = {VALIDATION_STATE_JS};\n"
              f"const once = {BODY_STARTED_JS};\nconst tik = {VALIDATE_CLICK_JS};\n"
              "console.log(JSON.stringify({durum, once, tik, tiklandi: !!globalThis.tiklandi}));")
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30,
                         stdin=subprocess.DEVNULL, check=True)
    result = json.loads(out.stdout)
    assert result["durum"]["dugme_var"] and result["durum"]["dugme_etkin"]
    assert result["once"] is False  # "Başlatılmadı" başlatıldı sayılmaz
    assert result["tik"] is True and result["tiklandi"] is True


def test_store_reason_detail_strips_icon_glyphs_from_example_urls(svc: Services) -> None:
    """2026-12-17: Search Console örnek tablosundaki simge glifleri (Unicode özel alan) adresin sonuna karışıyordu."""
    pid = make_project(svc)
    glyphs = chr(0xE14D) + chr(0xE89E) + chr(0xE8B6)
    svc.indexing.requester = FakeRequester(
        reports={PROPERTY: _report([{"neden": NOT_FOUND_TR, "kaynak": "Web sitesi", "adet": 1}])},
        reasons={NOT_FOUND_TR: {"ornekler": [{"url": f" https://ornek.com/a{glyphs} ", "son_tarama": "1 Eki 2026"},
                                            {"url": glyphs, "son_tarama": None}],
                                "item_key": "KEY-404"}})
    svc.indexing.read_google_reports([pid])
    reason_id = svc.db.scalar("SELECT id FROM gsc_index_reasons WHERE project_id=?", (pid,))
    urls = svc.db.query("SELECT url FROM gsc_index_reason_urls WHERE reason_id=?", (reason_id,))
    assert [u["url"] for u in urls] == ["https://ornek.com/a"]


def test_migration_0066_cleans_glyph_suffixed_urls_without_deleting(svc: Services) -> None:
    from pcc.db.migrate import MIGRATIONS_DIR

    pid = make_project(svc)
    glyphs = chr(0xE14D) + chr(0xE89E) + chr(0xE8B6)
    svc.indexing.requester = FakeRequester(
        reports={PROPERTY: _report([{"neden": NOT_FOUND_TR, "kaynak": "Web sitesi", "adet": 2}])},
        reasons={NOT_FOUND_TR: {"ornekler": [{"url": "https://ornek.com/b", "son_tarama": None}],
                                "item_key": "KEY-404"}})
    svc.indexing.read_google_reports([pid])
    reason_id = svc.db.scalar("SELECT id FROM gsc_index_reasons WHERE project_id=?", (pid,))
    with svc.db.tx() as c:
        for url in (f"https://ornek.com/a{glyphs}", f"https://ornek.com/b{glyphs}"):
            c.execute("INSERT INTO gsc_index_reason_urls(reason_id, url, first_seen, last_seen, present)"
                      " VALUES (?, ?, 'x', 'x', 1)", (reason_id, url))
    lines = (MIGRATIONS_DIR / "0066_gsc_ornek_adres_temizle.sql").read_text(encoding="utf-8").splitlines()
    sql = " ".join(line for line in lines if not line.startswith("--"))
    with svc.db.tx() as c:
        for stmt in sql.split(";"):
            if stmt.strip():
                c.execute(stmt)
    rows = svc.db.query("SELECT url, present FROM gsc_index_reason_urls WHERE reason_id=? ORDER BY url",
                        (reason_id,))
    assert [(r["url"], r["present"]) for r in rows] == [
        ("https://ornek.com/a", 1), ("https://ornek.com/b", 1), (f"https://ornek.com/b{glyphs}", 0)]
