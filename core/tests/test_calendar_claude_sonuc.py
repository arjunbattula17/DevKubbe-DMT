# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 77: Kontrol Takvimi'nde "Zamanı gelen tüm görevleri yap"ın bitmeyen döngüsü. Claude'un `[SONUÇ]` satırları
maddelere işlenir (yapıldı → kapanır, bitmeyen → sonraki deneme gününe kayar, kullanıcı işi → toplu gönderilmez);
çok maddeli proje oturumlara bölünür; işi kuyruktan kalkmış "kuyrukta" kayıt maddeyi tutmaz; takvim oturumu kirli
çalışma kopyasında da çalışır. Gerçek `claude` çalıştırılmaz (`FakeClaudeRunner`)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pcc.agenda.service import parse_claude_results
from pcc.claude.fix_service import CALENDAR_CHUNK, CALENDAR_ITEM_MINUTES, execute_local
from pcc.claude.runner import FakeClaudeRunner
from pcc.services import Services
from test_calendar_claude import TODAY, _by_ext, _item, _takvim
from test_calendar_claude import _fixed_today_and_cli as _fixed_today_and_cli
from test_calendar_claude import setup as setup
from test_claude_fix import _git, make_repo


def test_sonuc_satirlari_ayristirilir() -> None:
    text = "\n".join([
        "Özet: üç madde işlendi.",
        "[SONUÇ] a: yapıldı — yazı güncellendi.",
        "- **[SONUÇ]** `b`: bekliyor — D+28 ölçümü gelmedi. SONRAKİ: 2026-11-24",
        "[SONUÇ] c: kullanıcı — yayın adresini vermeli.",
        "[SONUÇ] d: kısmen yapıldı — 4 yazı yayına alındı, 1 görsel bekliyor.",
        "[SONUÇ] e: sorun bulundu — /x 404 veriyor (SONRAKİ: 2026-10-01)",
        "[SONUÇ] f: canlı kontrol: sorun yok — sayfa açılıyor.",
        "[SONUÇ] g: Gerek yok (henüz) — koşul sağlanmadı.",
        "[SONUÇ] baska: yapıldı — listede olmayan madde.",
        "[SONUÇ] a: yapılamadı — aynı kimliğin son satırı geçerli.",
    ])
    out = parse_claude_results(text, ["a", "b", "c", "d", "e", "f", "g"], date(2026, 11, 22))
    assert {k: v["verdict"] for k, v in out.items()} == {
        "a": "yapilamadi", "b": "bekliyor", "c": "kullanici", "d": "yapilamadi", "e": "sorun",
        "f": "yapilamadi", "g": "bekliyor"}
    assert out["b"]["next"] == "2026-11-24" and out["b"]["note"] == "bekliyor — D+28 ölçümü gelmedi."
    assert out["e"]["next"] == "2026-11-25"  # geçmiş gün yazılmış: varsayılan (+3)
    assert out["a"]["next"] == "2026-11-24" and out["c"]["next"] is None
    assert parse_claude_results("[SONUÇ] f: sorun yok — açılıyor", ["f"], TODAY)["f"]["verdict"] == "yapildi"
    assert parse_claude_results(None, ["a"], TODAY) == {}


def _run_with(svc: Services, item_exts: list[str], result_tr: str) -> int:
    out = svc.claude_fix.start_calendar_all()
    run_id = out["started"][0]["run_id"]
    assert sorted(_by_ext(svc, e)["id"] for e in item_exts) == sorted(svc.claude_fix.get_run(run_id)
                                                                     ["calendar_item_ids"])
    svc.claude_fix.runner = FakeClaudeRunner(edits={"content/makkah.md": "x\n"}, result_tr=result_tr)
    assert svc.claude_fix.run_job(run_id)["status"] == "tamam"
    return run_id


def test_claude_sonucu_maddeleri_kapatir_ve_erteler(svc: Services, setup: tuple[int, Path]) -> None:
    run_id = _run_with(svc, ["kod-isi", "canli"], "\n".join([
        "[SONUÇ] kod-isi: yapıldı — yazı güncellendi.",
        "[SONUÇ] canli: bekliyor — deploy henüz yapılmadı. SONRAKİ: 2026-10-30",
    ]))
    done = _by_ext(svc, "kod-isi")
    assert (done["status"], done["closed_by"], done["claude_verdict"]) == ("yapildi", "claude", "yapildi")
    wait = _by_ext(svc, "canli")
    assert (wait["status"], wait["due"], wait["group"], wait["late"]) == ("bekliyor", "2026-10-30", "week", False)
    assert wait["claude_next"] == "2026-10-30" and wait["claude_ready"] is False
    assert "deploy henüz" in wait["claude_note"]
    # İkinci tıklama aynı maddeleri yeniden göndermez (eskiden inceleme bekleyen/kapanmayan madde hep geri gelirdi).
    again = svc.claude_fix.start_calendar_all()
    assert again["started"] == [] and again["skipped"] == []
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='calendar.claude_result'"
                         " AND entity_id=?", (run_id,)) == 1


def test_satiri_olmayan_madde_yeniden_gonderilir_inceleme_beklenmez(svc: Services,
                                                                   setup: tuple[int, Path]) -> None:
    _run_with(svc, ["kod-isi", "canli"], "[SONUÇ] kod-isi: yapıldı — tamam.")
    out = svc.claude_fix.start_calendar_all()
    run = svc.claude_fix.get_run(out["started"][0]["run_id"])
    assert run["calendar_item_ids"] == [_by_ext(svc, "canli")["id"]]


def test_kullanici_isi_toplu_gonderilmez_tek_tek_denenebilir(svc: Services,
                                                            setup: tuple[int, Path]) -> None:
    _run_with(svc, ["kod-isi", "canli"], "\n".join([
        "[SONUÇ] kod-isi: kullanıcı — hangi yazının güncelleneceğine karar vermeli.",
        "[SONUÇ] canli: yapıldı — sorunsuz.",
    ]))
    item = _by_ext(svc, "kod-isi")
    assert item["claude_waiting"] is True and item["claude_ready"] is True and item["group"] == "overdue"
    out = svc.claude_fix.start_calendar_all()
    assert out["started"] == []
    single = svc.claude_fix.start_calendar(item["id"])
    assert single["run_id"] is not None and single["skipped_tr"] is None


def test_senin_isin_olanlar_toplu_yeniden_denenir(svc: Services, setup: tuple[int, Path]) -> None:
    """Faz 78: "senin işin" maddeleri tek düğmeyle birlikte yeniden denenir; Claude önceki notunu görür."""
    _run_with(svc, ["kod-isi", "canli"], "\n".join([
        "[SONUÇ] kod-isi: kullanıcı — hangi yazının güncelleneceğine karar vermeli.",
        "[SONUÇ] canli: yapıldı — sorunsuz.",
    ]))
    out = svc.claude_fix.start_calendar_all(waiting=True)
    assert [e["items"] for e in out["started"]] == [1]
    run = svc.db.one("SELECT prompt_tr FROM claude_fix_runs WHERE id=?", (out["started"][0]["run_id"],))
    assert "ÖNCEKİ DENEME" in run["prompt_tr"] and "hangi yazının güncelleneceğine" in run["prompt_tr"]


def test_dosyada_tarih_degisince_eski_sonuc_gecersiz(svc: Services, setup: tuple[int, Path]) -> None:
    _pid, repo = setup
    _run_with(svc, ["kod-isi", "canli"], "[SONUÇ] kod-isi: yapıldı — tamam.\n[SONUÇ] canli: yapıldı — tamam.")
    assert _by_ext(svc, "kod-isi")["status"] == "yapildi"
    data = json.loads((repo / ".claude" / "takvim.json").read_text(encoding="utf-8"))
    for it in data["isler"]:
        if it["id"] == "kod-isi":
            it["tarih"] = "2026-10-27"  # madde yeniden planlandı: yeni iş
    (repo / ".claude" / "takvim.json").write_text(_takvim(data["isler"]), encoding="utf-8")
    svc.agenda.sync_all()
    again = _by_ext(svc, "kod-isi")
    assert (again["status"], again["closed_by"], again["claude_verdict"]) == ("bekliyor", None, None)


def test_yeniden_acma_claude_kararini_siler(svc: Services, setup: tuple[int, Path]) -> None:
    _run_with(svc, ["kod-isi", "canli"], "[SONUÇ] kod-isi: yapıldı — tamam.")
    item = _by_ext(svc, "kod-isi")
    reopened = svc.agenda.set_status(item["id"], "bekliyor")
    assert (reopened["status"], reopened["closed_by"], reopened["claude_ready"]) == ("bekliyor", None, True)


def test_onceki_surumde_biten_calisma_taramada_islenir(svc: Services, setup: tuple[int, Path]) -> None:
    run_id = _run_with(svc, ["kod-isi", "canli"], "[SONUÇ] kod-isi: yapıldı — tamam.")
    with svc.db.tx() as c:  # bu sürümden önce bitmiş gibi: sonuç maddelere işlenmemiş
        c.execute("UPDATE calendar_items SET claude_verdict=NULL, claude_run_id=NULL")
        c.execute("UPDATE claude_fix_runs SET finished_at='2026-10-26T10:00:00.000Z' WHERE id=?", (run_id,))
    assert svc.agenda.apply_recent_claude_runs() == 1
    assert _by_ext(svc, "kod-isi")["closed_by"] == "claude"
    assert svc.agenda.apply_recent_claude_runs() == 0  # ikinci kez yazılmaz
    svc.agenda.set_status(_by_ext(svc, "kod-isi")["id"], "bekliyor")
    assert svc.agenda.apply_recent_claude_runs() == 0  # kullanıcının yeniden açtığı madde eski sonuçla kapanmaz
    assert _by_ext(svc, "kod-isi")["status"] == "bekliyor"


def test_hata_ile_biten_calisma_maddelere_dokunmaz(svc: Services, setup: tuple[int, Path]) -> None:
    out = svc.claude_fix.start_calendar_all()
    run_id = out["started"][0]["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(result_tr="[SONUÇ] kod-isi: yapıldı — tamam.", is_error=True)
    svc.claude_fix.run_job(run_id)
    assert _by_ext(svc, "kod-isi")["claude_verdict"] is None


def test_cok_madde_oturumlara_bolunur(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo / ".claude").mkdir()
    n = CALENDAR_CHUNK * 2 + 2
    (repo / ".claude" / "takvim.json").write_text(_takvim([_item(f"m{i:02d}", claude="kod") for i in range(n)]),
                                                  encoding="utf-8")
    pid = svc.projects.create({"name": "Örnek Umre", "primary_domain": "ornekumre.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    svc.agenda.sync_all()
    out = svc.claude_fix.start_calendar_all()
    assert [(e["items"], e["sessions"]) for e in out["started"]] == [(n, 3)]
    runs = svc.db.query("SELECT r.id, r.calendar_item_ids_json, j.dedupe_key, j.title_tr, j.status"
                        " FROM claude_fix_runs r JOIN jobs j ON j.id=r.job_id ORDER BY r.id")
    assert [len(json.loads(r["calendar_item_ids_json"])) for r in runs] == [CALENDAR_CHUNK, CALENDAR_CHUNK, 2]
    assert len({r["dedupe_key"] for r in runs}) == 3 and {r["status"] for r in runs} == {"queued"}
    assert runs[0]["dedupe_key"] == f"claude.fix:{pid}" and runs[2]["title_tr"].endswith("(3/3)")
    # Hepsi sırada: ikinci tıklama projeyi yeniden başlatmaz.
    again = svc.claude_fix.start_calendar_all()
    assert again["started"] == [] and "sürüyor" in again["skipped"][0]["text_tr"]
    # Oturum süresi madde sayısına göre (genel 30 dk ayarından uzun).
    svc.claude_fix.runner = FakeClaudeRunner()
    svc.claude_fix.run_job(int(runs[0]["id"]))
    assert svc.claude_fix.runner.calls[0]["timeout_s"] == CALENDAR_CHUNK * CALENDAR_ITEM_MINUTES * 60


def test_isi_kuyruktan_kalkmis_kayit_maddeyi_tutmaz(svc: Services, setup: tuple[int, Path]) -> None:
    first = svc.claude_fix.start_calendar_all()["started"][0]["run_id"]
    job_id = svc.claude_fix.get_run(first)["job_id"]
    with svc.db.tx() as c:  # 2026-11-20: iş iptal edildi, çalışma kaydı "kuyrukta" kaldı
        c.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (job_id,))
    out = svc.claude_fix.start_calendar_all()
    assert len(out["started"]) == 1 and out["started"][0]["run_id"] != first
    assert svc.claude_fix.get_run(first)["status"] == "iptal"


@pytest.mark.parametrize("dirty_ok", [False, True])
def test_takvim_kirli_kopyada_calisir(tmp_path: Path, dirty_ok: bool) -> None:
    repo = make_repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "takvim.json").write_text("{}\n", encoding="utf-8")  # önceki oturumdan, push edilmedi
    runner = FakeClaudeRunner(edits={"yeni.md": "x\n"})
    out = execute_local(runner, repo, "istem", timeout_s=60, check_cancel=lambda: False, team=True,
                        profile="fix", auto=True, dirty_ok=dirty_ok)
    if not dirty_ok:
        assert out["status"] == "hata" and out["precheck"] and runner.calls == []
        return
    assert out["status"] == "tamam" and len(runner.calls) == 1
    assert any("git pull --ff-only yapılamadı" in w for w in out["warnings"])  # uzak depo yok
    assert {f["path"] for f in out["changed_files"]} >= {"yeni.md"}
    _git(repo, "status")
