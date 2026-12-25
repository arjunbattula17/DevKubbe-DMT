# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 51/51b: Kontrol Takvimi'nde zamanı gelen madde için "Görevi yap" ve "Zamanı gelen tüm görevleri yap"
(Claude terminali; kod işi ya da canlı kontrol). Gerçek `claude` çalıştırılmaz — `FakeClaudeRunner` geçici git
deposunda dosya değiştirir (bkz. test_claude_fix.py)."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import legacy_migrations
from pcc.agenda import service as agenda_mod
from pcc.agenda.service import AgendaError, guess_mode, panel_hint, parse_file
from pcc.claude.package import build_calendar_prompt
from pcc.claude.runner import (
    DISALLOWED_TOOLS,
    DONE_MARKER,
    FakeClaudeRunner,
    build_command,
    build_interactive_command,
)
from pcc.db.database import Database
from pcc.db.migrate import MIGRATIONS_DIR, migrate
from pcc.services import Services
from test_claude_fix import _git, make_repo

TODAY = date(2026, 10, 27)


@pytest.fixture(autouse=True)
def _fixed_today_and_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agenda_mod, "tr_today", lambda: TODAY)
    real_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "claude" if n == "claude" else real_which(n, *a, **k))


def _takvim(items: list[dict]) -> str:
    return json.dumps({"surum": 1, "proje": "umre", "isler": items}, ensure_ascii=False, indent=2) + "\n"


def _item(ext_id: str, **over) -> dict:
    return {"id": ext_id, "baslik": "Örnek Otel yazısındaki yenileme bilgisini güncelle", "tur": "kontrol",
            "tarih": "2026-10-26", "durum": "bekliyor", "aciklama": "Otel yenilemesi bitti mi, yazıya işle.",
            **over}


@pytest.fixture
def setup(svc: Services, tmp_path: Path) -> tuple[int, Path]:
    repo = make_repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "takvim.json").write_text(_takvim([
        _item("kod-isi", istem="Yalnız content/ornek-otel.md dosyasına bak."),
        _item("olcum", baslik="28 günlük GSC ölçümü", tur="olcum"),
        _item("ileride", tarih="2026-11-20"),
        _item("canli", baslik="Yeni otel sayfaları: deploy sonrası canlı kontrol", tarih="2026-10-27"),
        _item("dosya-yok", claude="yok"),
    ]), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "takvim")  # gerçek projelerde takvim dosyası depoda izlenir
    pid = svc.projects.create({"name": "Örnek Umre", "primary_domain": "ornekumre.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    svc.agenda.sync_all()
    return pid, repo


def _by_ext(svc: Services, ext_id: str) -> dict:
    return next(i for i in svc.agenda.list()["items"] if i["ext_id"] == ext_id)


def test_dosyadaki_claude_kod_ve_istem_alanlari() -> None:
    items, errors, _ = parse_file(_takvim([_item("a", kod=True, istem="Şunu yap"), _item("b"),
                                           _item("c", claude="kontrol")]))
    assert errors == []
    assert items[0]["file_code"] == 1 and items[0]["file_prompt"] == "Şunu yap" and items[0]["file_mode"] is None
    assert items[1]["file_code"] is None and items[1]["file_prompt"] is None
    assert items[2]["file_mode"] == "kontrol"
    _, errors, broken = parse_file(_takvim([_item("d", kod="evet"), _item("e", claude="belki")]))
    assert broken == {"d", "e"}
    assert any("'kod' true ya da false" in e for e in errors)
    assert any("'claude' şunlardan biri" in e for e in errors)


@pytest.mark.parametrize(("kind", "title", "expected"), [
    ("uygulama", "Örnek Bağış: Kadir gecesi taslaklarını yayına al", "kod"),
    ("kontrol", "Örnek Vize: pasaport harç tablosunu 2027 tarifesine göre güncelle", "kod"),
    ("kontrol", "Örnek sınav sonuçlarını yazılara işle", "kod"),
    ("olcum", "TO/başlık 1. dalga D+14 ölçümü", "yok"),
    ("hatirlatma", "Aralık yıl devri kontrolü", "yok"),
    ("kontrol", "Örnek Vize 22.10 güncellemeleri: canlı ve GSC kontrolü", "kontrol"),
    ("kontrol", "Yeşil pasaport vize muafiyeti yürürlük duyurusunu kontrol et", "kontrol"),
    ("kontrol", "15 yeni blog yazısı: push + deploy sonrası canlı kontrol", "yok"),  # push kullanıcının işi
    ("kontrol", "Görseller 2. tur: deploy sonrası PCC'de yeniden ölç", "kontrol"),
    ("olcum", "Trafik site ayrıntısı: gerçek veriyle canlı doğrulama", "kontrol"),
    ("kontrol", "Search Console mülkünü PCC'ye bağla", "yok"),
    ("uygulama", "Örnek hesabın şifresini yeniden değiştir", "yok"),
    ("uygulama", "Masaüstü kendiliğinden güncelleme: Tauri imza anahtarı", "yok"),
    ("uygulama", "IndexNow: aç ya da kaldır kararı", "yok"),
    ("uygulama", "5 yeni blog yazısını IndexNow'a bildir", "yok"),  # Türkçe küçültme "ındexnow" yapar
    ("kontrol", "Fiyat/vize yazı kümeleri birleştirme kararı", "yok"),
    ("kontrol", "ÖRNEK SMS UÇTAN UCA TESTİ", "yok"),
    ("kontrol", "Faz 51: kurulu pakette ilk canlı deneme", "yok"),
    ("kontrol", "Aylık yedek dosyası boyutu", "kontrol"),
])
def test_kip_tahmini(kind: str, title: str, expected: str) -> None:
    assert guess_mode(kind, title) == expected


@pytest.mark.parametrize(("kind", "title", "step", "expected"), [
    ("uygulama", "Örnek site: GSC dizine ekleme isteği 1/3 (10 adres)", None, "panel"),
    ("hatirlatma", "GSC: dizin dışı 6 sitemap URL'si için 'Dizine eklenmesini iste'", None, "panel"),
    ("uygulama", "Push sonrası güncel yazılar için yeniden tarama", "Search Console'da kandil yazısını URL"
     " Denetimi'ne yazıp 'Dizine eklenmesini iste'ye bas.", "panel"),  # push sonrası: Claude önce canlıya bakar
    ("uygulama", "Güncel yazılar için Google'dan yeniden tarama", "Search Console'da kandil yazısını URL"
     " Denetimi'ne yazıp 'Dizine eklenmesini iste'ye bas.", "panel"),
    ("hatirlatma", "Aralık yıl devri kontrolü", "1-2 Ocak'ta Coolify'da siteyi bir kez yeniden dağıt.", "panel"),
    ("olcum", "Dizine ekleme isteğinin etkisi", None, "yok"),  # ölçüm panel işi değildir
    ("uygulama", "Sign in with Apple anahtarı (.p8) oluştur", "Coolify'da APPLE_PRIVATE_KEY ekle.", "yok"),
    ("hatirlatma", "Firma paneli: e-posta açma kararı", "Coolify'da açmak isteyip istemediğine karar ver.", "yok"),
    ("uygulama", "Semrush Site Audit projesini aç", "Yönetim Chrome'da Semrush'a giriş yap.", "yok"),
    ("kontrol", "Search Console mülkünü PCC'ye bağla", None, "yok"),
])
def test_panel_kipi_tahmini(kind: str, title: str, step: str | None, expected: str) -> None:
    """Faz 97: Yönetim Chrome'da Claude'un yapabileceği panel işi; karar/parola/giriş gerektiren iş panel değildir."""
    assert guess_mode(kind, title, user_step=step) == expected


@pytest.mark.parametrize(("title", "step"), [
    # push kullanıcıda, Coolify yalnız "yapma" diye geçiyor
    ("Push sonrası uygulamanın kendiliğinden canlıya çıktığını kontrol et",
     "ornek-uygulama'daki son değişiklikleri GitHub'a gönder (push); bu sefer Coolify'da elle yeniden dağıtma yapma."),
    # ödeme ayarının değeri kullanıcının bilgisidir
    ("Deploy öncesi Coolify ortam değişkeni kontrolü",
     "Coolify'da ornek-uygulama'nın ORNEK_POS_URL değişkenine bankanın verdiği sanal pos adresini yaz."),
])
def test_panel_degil_kullanici_adimi(title: str, step: str) -> None:
    """Faz 97: push ya da ödeme değeri gerektiren kullanıcı adımı panel işi sayılmaz."""
    assert not panel_hint(title, step)
    assert guess_mode("kontrol", title, user_step=step) != "panel"


def test_panel_isi_claude_yapar(svc: Services, tmp_path: Path) -> None:
    """Faz 97: dosyada "yok"/"kontrol" yazılmış panel işi "panel" sayılır, "Senin işin" değil Claude'un işidir ve
    "Görevi yap" web paneli kurallı istemle web araçlı profilde açılır. Kod/kontrol kilidi korunur."""
    repo = make_repo(tmp_path)
    (repo / ".claude").mkdir()
    step = "Google Search Console'da turistik vize sayfasını URL Denetimi'ne yaz ve 'Dizine eklenmesini iste'ye bas."
    (repo / ".claude" / "takvim.json").write_text(_takvim([
        _item("gsc", baslik="Turistik vize sayfası dizinde yok", claude="yok", kullanici_adimi=step),
        _item("kilitli", claude="kontrol"),
        _item("karar", baslik="IndexNow: aç ya da kaldır kararı", kullanici_adimi="Kararını Claude'a söyle."),
    ]), encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "takvim")
    pid = svc.projects.create({"name": "Örnek Vize", "primary_domain": "ornekvize.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    svc.agenda.sync_all()
    gsc = _by_ext(svc, "gsc")
    assert (gsc["mode"], gsc["mode_source"], gsc["owner"], gsc["claude_ready"]) == ("panel", "guess", "claude", True)
    karar = _by_ext(svc, "karar")
    assert (karar["mode"], karar["owner"]) == ("yok", "kullanici")
    with pytest.raises(AgendaError, match="proje dosyasında"):
        svc.agenda.set_mode(_by_ext(svc, "kilitli")["id"], "kod")
    assert agenda_mod.owner_of("panel", "uygulama", user_step=step, waiting=True) == "kullanici"
    run = svc.claude_fix.get_run(svc.claude_fix.start_calendar(gsc["id"])["run_id"])
    assert run["tool_profile"] == "check"  # tıklama izin listesinde değil; auto kipte sınıflandırıcı karar verir
    prompt = run["prompt_tr"]
    assert "NASIL: WEB PANELİ İŞİ" in prompt and step in prompt
    assert "SİLME" in prompt and "parola girme" in prompt and "Kota aşıldı" in prompt
    # İstem tek bir bilgisayarın düzenini anlatmaz (port, kısayol, belirli bir MCP sunucusu); araç ya da oturum yoksa
    # Claude durur ve kullanıcıya bırakır.
    assert not any(x in prompt for x in ("brave-canli", "9222", "Yonetim Chrome", "Yönetim Chrome", "kısayol"))
    assert "chrome-devtools" in prompt and "tarayıcı aracı yoksa" in prompt and "oturum açık değilse dur" in prompt
    assert "KOD İŞİ:" not in prompt and "CANLI KONTROL:" not in prompt


def test_panel_isi_deneysel_ayar_kapaliyken_baslamaz(svc: Services, setup: tuple[int, Path]) -> None:
    """Panel işi Google arayüzünü otomatik kullandırır: deneysel tarayıcı otomasyonu kapalıysa tek tek, toplu ya da
    otomatik başlatmada gönderilmez ve nereden açılacağı söylenir; diğer maddeler başlar. Ayar açılınca çalışır."""
    from pcc.claude.fix_service import PANEL_OFF_TR, calendar_auto_job
    from pcc.i18n import translate

    pid, _repo = setup
    panel = svc.agenda.set_mode(_by_ext(svc, "dosya-yok")["id"], "panel")
    svc.settings.update({"experimental.chrome_automation": False, "calendar.auto_run": True})
    assert svc.claude_fix.start_calendar(panel["id"]) == {"run_id": None, "skipped_tr": PANEL_OFF_TR}
    assert "Ayarlar > Genel > Deneysel özellikler" in PANEL_OFF_TR
    assert "Settings > General > Experimental features" in translate(PANEL_OFF_TR, "en")

    out = svc.claude_fix.start_calendar_all()
    assert [(e["project_id"], e["items"]) for e in out["started"]] == [(pid, 2)]  # kod-isi + canli
    assert [(e["project_id"], e["items"], e["text_tr"]) for e in out["skipped"]] == [(pid, 1, PANEL_OFF_TR)]
    run = svc.claude_fix.get_run(out["started"][0]["run_id"])
    assert panel["id"] not in run["calendar_item_ids"] and "WEB PANELİ İŞİ" not in run["prompt_tr"]

    # Projenin diğer maddeleri de atlandıysa (oturum sürüyor) tek satırda iki gerekçe yazar.
    again = svc.claude_fix.start_calendar_all()
    assert again["started"] == [] and len(again["skipped"]) == 1 and again["skipped"][0]["items"] == 3
    assert "sürüyor" in again["skipped"][0]["text_tr"] and PANEL_OFF_TR in again["skipped"][0]["text_tr"]
    assert "already" in translate(again["skipped"][0]["text_tr"], "en")
    assert calendar_auto_job(_Ctx(svc))["started"] == 0
    body = svc.db.scalar("SELECT body_tr FROM notifications WHERE kind='calendar.auto_run'")
    assert "Deneysel özellikler" in body
    assert svc.db.scalar("SELECT count(*) FROM claude_fix_runs") == 1

    with svc.db.tx() as c:
        c.execute("DELETE FROM claude_fix_runs")
    svc.settings.update({"experimental.chrome_automation": True})
    run = svc.claude_fix.get_run(svc.claude_fix.start_calendar(panel["id"])["run_id"])
    assert run["calendar_item_ids"] == [panel["id"]] and "WEB PANELİ İŞİ" in run["prompt_tr"]


def test_eski_kod_false_yalniz_kod_isini_disarida_birakir() -> None:
    assert guess_mode("kontrol", "Yazıyı güncelle", allow_code=False) == "kontrol"
    assert guess_mode("uygulama", "Yazıyı güncelle", allow_code=False) == "yok"


def test_karar_sirasi_dosya_pcc_tahmin(svc: Services, setup: tuple[int, Path]) -> None:
    olcum = _by_ext(svc, "olcum")
    assert (olcum["mode"], olcum["mode_source"], olcum["claude_ready"]) == ("yok", "guess", False)
    kod = _by_ext(svc, "kod-isi")
    assert (kod["mode"], kod["mode_source"], kod["claude_ready"]) == ("kod", "guess", True)
    assert kod["prompt_hint"] == "Yalnız content/ornek-otel.md dosyasına bak."
    canli = _by_ext(svc, "canli")
    assert (canli["mode"], canli["claude_ready"]) == ("kontrol", True)
    assert _by_ext(svc, "ileride")["claude_ready"] is False  # kod işi ama zamanı gelmedi
    # Kullanıcı düzeltmesi tahmini ezer; None tahmine döndürür.
    fixed = svc.agenda.set_mode(olcum["id"], "kontrol")
    assert (fixed["mode"], fixed["mode_source"], fixed["claude_ready"]) == ("kontrol", "pcc", True)
    assert svc.agenda.set_mode(olcum["id"], None)["mode_source"] == "guess"
    with pytest.raises(AgendaError, match="geçersiz"):
        svc.agenda.set_mode(olcum["id"], "belki")
    # Dosyadaki "yok" Faz 97'den beri DevKubbe'den değiştirilebilir (eskiden "dış panel" anlamında da yazıldı).
    yok = _by_ext(svc, "dosya-yok")
    assert (yok["mode"], yok["mode_source"], yok["claude_ready"]) == ("yok", "file", False)
    changed = svc.agenda.set_mode(yok["id"], "panel")
    assert (changed["mode"], changed["mode_source"], changed["claude_ready"]) == ("panel", "pcc", True)
    assert svc.agenda.set_mode(yok["id"], None)["mode_source"] == "file"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='calendar.mode'") == 4


def test_claude_isi_olmayan_ya_da_zamani_gelmeyen_madde_is_acmaz(svc: Services, setup: tuple[int, Path]) -> None:
    for ext_id, word in (("olcum", "Claude işi değil"), ("ileride", "henüz gelmedi"),
                         ("dosya-yok", "Claude işi değil")):
        out = svc.claude_fix.start_calendar(_by_ext(svc, ext_id)["id"])
        assert out["run_id"] is None and word in out["skipped_tr"]
    item = _by_ext(svc, "kod-isi")
    svc.agenda.set_status(item["id"], "yapildi")
    assert "kapanmış" in svc.claude_fix.start_calendar(item["id"])["skipped_tr"]
    assert svc.db.scalar("SELECT count(*) FROM claude_fix_runs") == 0


def test_genel_madde_projeye_bagli_degil(svc: Services) -> None:
    item = svc.agenda.create({"title": "Başlıkları güncelle", "kind": "uygulama", "due_date": "2026-10-27"})
    assert item["claude_ready"] is False
    from pcc.claude.fix_service import ClaudeFixError
    with pytest.raises(ClaudeFixError):
        svc.claude_fix.start_calendar(item["id"])


def test_gorevi_yap_istemi_ve_kuyruk(svc: Services, setup: tuple[int, Path]) -> None:
    item = _by_ext(svc, "kod-isi")
    out = svc.claude_fix.start_calendar(item["id"])
    assert out["skipped_tr"] is None
    run = svc.claude_fix.get_run(out["run_id"])
    assert (run["kind"], run["calendar_item_id"], run["calendar_item_ids"], run["task_ids"], run["tool_profile"]) \
        == ("calendar", item["id"], [item["id"]], [], "fix")
    prompt = run["prompt_tr"]
    assert "Örnek Otel yazısındaki yenileme bilgisini güncelle" in prompt
    assert "Otel yenilemesi bitti mi" in prompt
    assert "Yalnız content/ornek-otel.md dosyasına bak." in prompt
    assert '"kod-isi"' not in prompt and "KİMLİK: kod-isi" in prompt and ".claude/takvim.json" in prompt
    assert "git commit" in prompt and "silme" in prompt and "KOD İŞİ" in prompt
    assert "CANLI KONTROL:" not in prompt  # yalnız kod işi; canlı kontrol kuralları eklenmez
    job = svc.db.one("SELECT kind, dedupe_key, resource_key FROM jobs WHERE id=?", (run["job_id"],))
    assert (job["kind"], job["dedupe_key"], job["resource_key"]) == \
        ("claude.calendar_run", f"claude.fix:{setup[0]}", "claude-calendar")
    assert _by_ext(svc, "kod-isi")["claude_run"] == {"id": run["id"], "status": "kuyrukta", "review_state": "bekliyor"}
    # Aynı klasörde ikinci Claude terminali açılmaz.
    again = svc.claude_fix.start_calendar(item["id"])
    assert again["run_id"] == run["id"] and "zaten" in again["skipped_tr"]


def test_canli_kontrol_istemi_ve_arac_profili(svc: Services, setup: tuple[int, Path]) -> None:
    item = _by_ext(svc, "canli")
    run = svc.claude_fix.get_run(svc.claude_fix.start_calendar(item["id"])["run_id"])
    assert run["tool_profile"] == "check"
    prompt = run["prompt_tr"]
    assert "SİTE: https://ornekumre.com" in prompt and "NASIL: CANLI KONTROL" in prompt
    assert "brave-canli" in prompt and "WebFetch" in prompt and "tıklama" in prompt
    assert "sorun yok" in prompt  # görülmeyen değer "sorun yok" diye raporlanmaz (kural 6)
    # Oturum kendiliğinden kapanır: Claude işi bitirince son satıra bitiş işaretini yazar.
    assert DONE_MARKER in prompt and "cevap bekleme" in prompt
    svc.claude_fix.runner = FakeClaudeRunner()
    svc.claude_fix.run_job(run["id"])
    assert svc.claude_fix.runner.calls[0]["profile"] == "check"
    assert svc.claude_fix.runner.calls[0]["auto"] is True  # takvim: temiz oturum, auto kip, kendiliğinden kapanır


def test_tasarim_kontrolunde_sinirli_tiklama() -> None:
    """Sınırlı tıklama yalnız `-tasarim-kontrolu` kimlikli canlı kontrolde; diğer maddelerin yasağı değişmez."""
    def item(ext_id: str, mode: str = "kontrol") -> dict[str, Any]:
        return {"ext_id": ext_id, "title": "Başlık", "kind": "kontrol", "mode": mode, "due": "2026-12-23"}

    ban = "Sayfadaki hiçbir düğmeye tıklama"
    plain = build_calendar_prompt("Örnek", [item("2026-12-23-canli")])
    assert ban in plain and "TASARIM KONTROLÜ" not in plain
    # Kimlik tutsa da kod işi tasarım kontrolü sayılmaz.
    assert "TASARIM KONTROLÜ" not in build_calendar_prompt("Örnek", [item("2026-12-23-tasarim-kontrolu", "kod")])

    mixed = build_calendar_prompt("Örnek", [item("2026-12-23-canli"), item("2026-12-23-tasarim-kontrolu")])
    assert ban in mixed and "diğer maddelerde tıklama yine yasak" in mixed
    assert mixed.count("NASIL: CANLI KONTROL + TASARIM KONTROLÜ") == 1
    never = mixed.split("ASLA basma:")[1].split(".")[0]
    assert all(w in never for w in ("Gönder", "Öde", "Satın Al", "Sil", "Kaydol", "Giriş", "WhatsApp", "dosya yükleme"))
    assert "Forma bilgi yazma" in mixed and "bakılamadı" in mixed


def test_arac_profilleri() -> None:
    def flag(cmd: list[str], name: str) -> list[str]:
        i = cmd.index(name)
        out = []
        for v in cmd[i + 1:]:
            if v.startswith("--"):
                break
            out.append(v)
        return out

    fix = build_interactive_command("claude", "istem")
    check = build_interactive_command("claude", "istem", "check")
    assert "WebFetch" not in flag(fix, "--tools")[0] and "WebFetch" in flag(check, "--tools")[0]
    allowed = flag(check, "--allowedTools")
    assert {"WebFetch", "WebSearch", "mcp__brave-canli__navigate_page", "mcp__chrome-devtools__take_snapshot"} \
        <= set(allowed)
    # Sayfayı değiştirebilecek tarayıcı araçları sorulmadan çalışmaz.
    assert not any(t.endswith(("__click", "__fill", "__fill_form", "__evaluate_script", "__upload_file"))
                   for t in allowed)
    assert not any(t.startswith("mcp__") for t in flag(fix, "--allowedTools"))
    # Takvim oturumu: yeni oturum kimliği (önceki konuşma taşınmaz) ve auto izin kipi; bypass yine yok.
    auto = build_interactive_command("claude", "istem", "check", session_id="0f8c2a4e-1111-4222-8333-944455556666")
    assert auto[1] == "istem"  # istem ilk pozisyonel argüman olarak kalır
    assert flag(auto, "--session-id") == ["0f8c2a4e-1111-4222-8333-944455556666"]
    assert flag(auto, "--permission-mode") == ["auto"]
    assert "--permission-mode" not in fix and "--session-id" not in fix
    for cmd in (fix, check, auto, build_command("claude", "istem")):
        assert flag(cmd, "--disallowedTools") == list(DISALLOWED_TOOLS)
        assert "--dangerously-skip-permissions" not in cmd and "bypassPermissions" not in cmd
        # `git -C . push` gibi, alt komuttan önce seçenek yazarak yasak kalıpları atlamak da engellidir.
        assert {"Bash(git -C:*)", "Bash(git -c:*)", "Bash(git --git-dir:*)", "Bash(git --work-tree:*)"} \
            <= set(flag(cmd, "--disallowedTools"))
        # ToolSearch yoksa tüm MCP araç tanımları bağlama yüklenir (bağlam dolar, sıkıştırma döngüsü).
        assert "ToolSearch" in flag(cmd, "--tools")[0].split(",")


def test_zamani_gelen_tum_gorevler(svc: Services, setup: tuple[int, Path], tmp_path: Path) -> None:
    pid, _repo = setup
    # İkinci proje: depo ana dalda değil → atlanır, gerekçesi döner (PCC dal değiştirmez).
    (tmp_path / "ikinci").mkdir()
    other = make_repo(tmp_path / "ikinci", branch="taslak")
    (other / ".claude").mkdir()
    (other / ".claude" / "takvim.json").write_text(_takvim([_item("diger-kod")]), encoding="utf-8")
    pid2 = svc.projects.create({"name": "Örnek Ziyaret", "primary_domain": "ornekziyaret.com"})["id"]
    svc.projects.update(pid2, {"local_repo_path": str(other)})
    svc.agenda.sync_all()
    out = svc.claude_fix.start_calendar_all()
    assert [(e["project_id"], e["items"]) for e in out["started"]] == [(pid, 2)]
    assert [(e["project_id"], e["items"]) for e in out["skipped"]] == [(pid2, 1)]
    assert "Ana dalda değil" in out["skipped"][0]["text_tr"]
    run = svc.claude_fix.get_run(out["started"][0]["run_id"])
    ids = sorted([_by_ext(svc, "kod-isi")["id"], _by_ext(svc, "canli")["id"]])
    assert sorted(run["calendar_item_ids"]) == ids and run["tool_profile"] == "check"
    assert "şu 2 işi sırayla yap" in run["prompt_tr"] and "1. MADDE" in run["prompt_tr"]
    assert "KOD İŞİ:" in run["prompt_tr"] and "CANLI KONTROL:" in run["prompt_tr"]
    # İki madde de bu çalışmayı gösterir; ikinci tıklama aynı projede yeni çalışma açmaz.
    assert _by_ext(svc, "canli")["claude_run"]["id"] == run["id"]
    again = svc.claude_fix.start_calendar_all()
    assert again["started"] == [] and "sürüyor" in next(e for e in again["skipped"]
                                                       if e["project_id"] == pid)["text_tr"]
    only = svc.claude_fix.start_calendar_all(project_id=pid2)  # takvimdeki proje süzgeci
    assert [e["project_id"] for e in only["started"] + only["skipped"]] == [pid2]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='claude.calendar.run_all'") == 3


def test_tumu_incelemeyi_beklemez(svc: Services, setup: tuple[int, Path]) -> None:
    """Faz 77: biten takvim çalışmasının incelemesi toplu başlatmayı tutmaz (eskiden "önce onu sonuçlandırın"
    deyip maddeyi hiç göndermiyordu). [SONUÇ] satırı olmayan madde açık kaldığı için yeniden gönderilir."""
    run_id = svc.claude_fix.start_calendar(_by_ext(svc, "kod-isi")["id"])["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"content/ornek-otel.md": "Yenilendi.\n"})
    assert svc.claude_fix.run_job(run_id)["status"] == "tamam"  # madde açık kaldı, inceleme bekliyor
    out = svc.claude_fix.start_calendar_all()
    run = svc.claude_fix.get_run(out["started"][0]["run_id"])
    assert sorted(run["calendar_item_ids"]) == sorted([_by_ext(svc, "kod-isi")["id"], _by_ext(svc, "canli")["id"]])


def test_claude_maddeyi_dosyada_kapatinca_takvimde_kapanir(svc: Services, setup: tuple[int, Path]) -> None:
    _pid, repo = setup
    item = _by_ext(svc, "kod-isi")
    run_id = svc.claude_fix.start_calendar(item["id"])["run_id"]
    data = json.loads((repo / ".claude" / "takvim.json").read_text(encoding="utf-8"))
    for it in data["isler"]:
        if it["id"] == "kod-isi":
            it.update(durum="yapildi", kapandi="2026-10-27", sonuc="Yazı güncellendi.")
    svc.claude_fix.runner = FakeClaudeRunner(edits={
        "content/ornek-otel.md": "Yenileme 2026'da bitti.\n",
        ".claude/takvim.json": _takvim(data["isler"]),
    })
    assert svc.claude_fix.run_job(run_id)["status"] == "tamam"
    run = svc.claude_fix.get_run(run_id)
    assert ".claude/takvim.json" in {f["path"] for f in run["changed_files"]}
    after = _by_ext(svc, "kod-isi")
    assert (after["status"], after["closed_by"], after["result"]) == ("yapildi", "file", "Yazı güncellendi.")
    assert after["claude_run"]["status"] == "tamam"
    note = svc.db.one("SELECT title_tr FROM notifications WHERE kind='claude.fix_done'")
    assert note["title_tr"] == "Örnek Umre: Takvim görevi tamam, incelemenizi bekliyor"


def test_api(client: TestClient, svc: Services, setup: tuple[int, Path]) -> None:
    h = {"X-PCC-Request": "1"}
    olcum = _by_ext(svc, "olcum")
    r = client.post(f"/api/calendar/items/{olcum['id']}/mode", json={"mode": "kod"}, headers=h)
    assert r.status_code == 200 and r.json()["mode_source"] == "pcc"
    assert client.post(f"/api/calendar/items/{olcum['id']}/mode", json={"mode": "x"}, headers=h).status_code == 422
    r = client.post(f"/api/claude/calendar-items/{olcum['id']}/fix-runs", json={}, headers=h)
    assert r.status_code == 200 and r.json()["run_id"] is not None
    yok = _by_ext(svc, "dosya-yok")
    # Faz 97: dosyadaki "yok" değiştirilebilir; geçersiz kip yine 422.
    assert client.post(f"/api/calendar/items/{yok['id']}/mode", json={"mode": "panel"}, headers=h).status_code == 200
    assert client.post(f"/api/calendar/items/{yok['id']}/mode", json={"mode": "belki"}, headers=h).status_code == 422
    assert client.post("/api/claude/calendar-items/99999/fix-runs", json={}, headers=h).status_code == 404
    r = client.post("/api/claude/calendar/run-all", json={}, headers=h)
    assert r.status_code == 200 and set(r.json()) == {"started", "skipped"}


@legacy_migrations
def test_migration_eski_calismalari_tasir(tmp_path: Path) -> None:
    """0042 claude_fix_runs'ı yeniden kurar: önceki satırlar olduğu gibi kalmalı (kural 2). 0043 PCC'deki eski
    "kod işi" düzeltmesini kipe, çalışmanın tek maddesini madde listesine taşır."""
    old = tmp_path / "eski"
    old.mkdir()
    for f in MIGRATIONS_DIR.glob("*.sql"):
        if int(f.name[:4]) < 42:
            (old / f.name).write_bytes(f.read_bytes())
    db = Database(tmp_path / "pcc.db")
    migrate(db, tmp_path / "yedek", old)
    with db.tx() as c:
        c.execute("INSERT INTO projects(id, slug, name, primary_domain, created_at, updated_at)"
                  " VALUES (1, 'pp', 'P', 'p.com', 'x', 'x')")
        c.execute("INSERT INTO claude_fix_runs(project_id, status, prompt_tr, repo_path, created_at, kind,"
                  " deployment_uuid, review_state) VALUES (1, 'tamam', 'istem', 'C:/depo', 'x', 'deploy', 'u1',"
                  " 'onaylandi')")
    (old / "0042_takvim_claude_gorev.sql").write_bytes((MIGRATIONS_DIR / "0042_takvim_claude_gorev.sql").read_bytes())
    migrate(db, tmp_path / "yedek", old)
    row = db.one("SELECT * FROM claude_fix_runs")
    assert (row["kind"], row["deployment_uuid"], row["review_state"], row["calendar_item_id"]) == \
        ("deploy", "u1", "onaylandi", None)
    with db.tx() as c:
        for n, code in ((1, 1), (2, 0), (3, None)):
            c.execute("INSERT INTO calendar_items(id, project_id, source, ext_id, title, kind, override_code,"
                      " created_at, updated_at) VALUES (?, 1, 'file', ?, 'Başlık', 'kontrol', ?, 'x', 'x')",
                      (n, f"m{n}", code))
        c.execute("INSERT INTO claude_fix_runs(project_id, status, prompt_tr, repo_path, created_at, kind,"
                  " calendar_item_id) VALUES (1, 'tamam', 'istem', 'C:/depo', 'x', 'calendar', 1)")
    migrate(db, tmp_path / "yedek")
    assert [r["override_mode"] for r in db.query("SELECT override_mode FROM calendar_items ORDER BY id")] == \
        ["kod", "yok", None]
    assert [(r["calendar_item_ids_json"], r["tool_profile"]) for r in
            db.query("SELECT calendar_item_ids_json, tool_profile FROM claude_fix_runs ORDER BY id")] == \
        [("[]", "fix"), ("[1]", "fix")]
    assert db.scalar("SELECT count(*) FROM sqlite_master WHERE name='ix_claude_fix_runs_project'") == 1


class _Ctx:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def progress(self, *_a, **_k) -> None:
        pass


def test_otomatik_gorevler_ayari_plan_ve_is(svc: Services, setup: tuple[int, Path]) -> None:
    """Faz 98: "Otomatik yap" açıkken zamanı gelen Claude görevleri her gün ayarlı saatte kendiliğinden başlar;
    kapalıyken ya da Claude durdurulmuşken hiçbir şey başlamaz. Açma/kapama denetim kaydına yazılır."""
    from pcc.claude.fix_service import ClaudeFixError, calendar_auto_job

    svc.scheduler.ensure_defaults()
    plan = svc.db.one("SELECT enabled, json_extract(params_json, '$.at_tr') AS at FROM schedules"
                      " WHERE key='calendar.auto_run'")
    assert (plan["enabled"], plan["at"]) == (0, "11:30")  # varsayılan kapalı
    assert calendar_auto_job(_Ctx(svc)) == {"skipped": "kapalı"}
    assert svc.db.scalar("SELECT count(*) FROM claude_fix_runs") == 0

    cur = svc.claude_fix.set_calendar_auto(enabled=True, at="09:15")
    assert (cur["enabled"], cur["at"]) == (True, "09:15") and cur["next_run_at"]
    plan = svc.db.one("SELECT enabled, json_extract(params_json, '$.at_tr') AS at FROM schedules"
                      " WHERE key='calendar.auto_run'")
    assert (plan["enabled"], plan["at"]) == (1, "09:15")
    with pytest.raises(ClaudeFixError, match="SS:DD"):
        svc.claude_fix.set_calendar_auto(at="25:99")

    svc.claude.set_kill_switch(True)
    out = calendar_auto_job(_Ctx(svc))
    assert out["started"] == 0 and svc.db.scalar("SELECT count(*) FROM claude_fix_runs") == 0
    svc.claude.set_kill_switch(False)

    out = calendar_auto_job(_Ctx(svc))
    assert (out["started"], out["items"]) == (1, 2)  # kod-isi + canli; ölçüm, ileride ve "yok" gönderilmez
    run = svc.db.one("SELECT started_by FROM claude_fix_runs")
    assert run["started_by"] == "otomatik-takvim"
    notes = svc.db.query("SELECT title_tr, body_tr FROM notifications WHERE kind='calendar.auto_run' ORDER BY id")
    assert len(notes) == 2 and "durduruldu" in notes[0]["body_tr"]  # Claude durdurulmuşken: başlatılamadı
    note = notes[1]
    assert "2 görev" in note["title_tr"] and "Örnek Umre: 2 madde" in note["body_tr"]
    # Aynı gün ikinci çalıştırma süren oturumu yeniden göndermez.
    again = calendar_auto_job(_Ctx(svc))
    assert again["started"] == 0 and svc.db.scalar("SELECT count(*) FROM claude_fix_runs") == 1

    assert svc.claude_fix.set_calendar_auto(enabled=False)["enabled"] is False
    assert svc.db.scalar("SELECT enabled FROM schedules WHERE key='calendar.auto_run'") == 0
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='calendar.auto_run'") == 2


def test_otomatik_gorevler_api(client: TestClient, svc: Services) -> None:
    h = {"X-PCC-Request": "1"}
    r = client.get("/api/claude/calendar/auto")
    assert r.status_code == 200 and r.json()["enabled"] is False
    r = client.post("/api/claude/calendar/auto", json={"enabled": True, "at": "10:45"}, headers=h)
    assert r.status_code == 200 and (r.json()["enabled"], r.json()["at"]) == (True, "10:45")
    assert client.post("/api/claude/calendar/auto", json={"at": "x"}, headers=h).status_code == 400
