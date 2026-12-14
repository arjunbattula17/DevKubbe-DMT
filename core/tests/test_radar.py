# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı (Faz 69): kaynak okuma (RSS/Atom/sitemap/duyuru sayfası), robots.txt, ilk okuma temel çizgisi,
konu kümeleme, proje eşleme, Claude değerlendirmesi (toplu, araçsız), acil bildirim, günlük rapor, "Makale yazdır",
üyelik süzgeci, API ve sunucu yetkileri. Gerçek siteye ve gerçek Claude'a çıkılmaz (MockTransport, FakeClaudeRunner).
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from pcc.claude.runner import DONE_MARKER, FakeClaudeRunner, build_ask_command
from pcc.radar import evaluate, feeds, model, posts, translate
from pcc.radar import service as radar_service
from pcc.server_guard import permitted
from pcc.services import Services
from pcc.team import access
from pcc.timeutil import now_iso, utcnow
from test_claude_fix import make_repo

H = {"X-PCC-Request": "1"}


def _rfc(**ago: float) -> str:
    return format_datetime(utcnow() - timedelta(**ago))


def _rss(items: list[tuple[str, str, str]]) -> bytes:
    rows = "".join(f"<item><title>{t}</title><link>{u}</link><pubDate>{d}</pubDate>"
                   f"<description>{t} ayrıntı</description></item>" for t, u, d in items)
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>{rows}</channel></rss>'.encode()


class FakeWeb:
    """Adres → (durum, gövde). robots.txt verilmemişse 404 (Google davranışı: serbest)."""

    def __init__(self, pages: dict[str, Any]) -> None:
        self.pages = pages
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        hit = self.pages.get(str(request.url))
        if hit is None:
            return httpx2.Response(404, content=b"yok")
        status, body = hit if isinstance(hit, tuple) else (200, hit)
        return httpx2.Response(status, content=body, headers={"etag": '"v1"'})


def _project(svc: Services, name: str = "Örnek Umre", domain: str = "ornekumre.com") -> int:
    return svc.projects.create({"name": name, "primary_domain": domain})["id"]


def _only_source(svc: Services, url: str, *, official: bool = False, kind: str = "rss",
                 link_prefix: str | None = None, filter_: str = "anahtar") -> int:
    """Varsayılan kaynaklar kapatılır (testte gerçek siteye gidilmesin), yalnız verilen kaynak açık kalır."""
    svc.radar.ensure_builtin()
    with svc.db.tx() as c:
        c.execute("UPDATE radar_sources SET enabled=0")
    return svc.radar.add_source({"name": "Deneme", "kind": kind, "url": url, "official": official,
                                 "link_prefix": link_prefix, "filter": filter_})["id"]


def _reply_all(prompt: str, **over: Any) -> str:
    """İstemdeki her KONU ve altındaki site için geçerli bir değerlendirme üretir."""
    out = []
    for block in re.split(r"\n(?=KONU \d+)", prompt):
        m = re.match(r"KONU (\d+)", block)
        if not m:
            continue
        sites = sorted({int(x) for x in re.findall(r"^  site (\d+) ", block, flags=re.M)})
        out.append({"topic_id": int(m.group(1)), "summary": "Nusuk umre izinlerini değiştirdi.",
                    "relevance": over.get("relevance", 90), "urgency": over.get("urgency", "son_dakika"),
                    "category": "kurallar",
                    "projects": [{"project_id": s, "fit": 85, "action": "yeni", "existing_url": None,
                                  "title": "Nusuk umre izni değişti", "keyword": "nusuk umre izni",
                                  "angle": "Tur katılımcısına etkisi", "outline": ["Ne değişti", "Kimleri etkiler"]}
                                 for s in sites]})
    return "```json\n" + json.dumps(out, ensure_ascii=False) + "\n```"


@pytest.fixture(autouse=True)
def _claude_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    real_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "claude" if n == "claude" else real_which(n, *a, **k))


# ==== saf fonksiyonlar ===============================================================================================
def test_anahtar_kelime_eslesmesi() -> None:
    compiled = model.compile_keywords(list(model.DEFAULT_KEYWORDS))
    assert "umre" in model.match_keywords("Umreye gidecekler dikkat", compiled)
    assert model.match_keywords("Hacettepe Üniversitesi açıklama yaptı", compiled) == []
    assert "hac" in model.match_keywords("Hac kayıtları başladı", compiled)
    assert "عمرة" in model.match_keywords("تأشيرة عمرة جديدة", compiled)
    bom = chr(0xFEFF)
    assert "nusuk" in model.match_keywords(f"{bom}NUSUK &amp; uygulaması", compiled)
    # Tire ve kesme yazımı fark etmez (Mescid-i / Mescidi, Arabistan'a / Arabistana).
    assert "mescid-i haram" in model.match_keywords("Mescidi Haram'da yeni dönem", compiled)
    assert "mescid-i nebevi" in model.match_keywords("Mescid-i Nebevi'de ziyaret", compiled)
    giris = model.compile_keywords(["suudi arabistan'a giriş"])
    assert model.match_keywords("Suudi Arabistan’a girişte yeni kural", giris) == ["suudi arabistan'a giriş"]
    assert model.normalize_keywords(["Umre", " umre ", "Mekke"]) == ["Umre", "Mekke"]
    with pytest.raises(ValueError):
        model.normalize_keywords(["ab"])
    with pytest.raises(ValueError):
        model.normalize_keywords("umre")


def test_ayni_olay_tek_konu() -> None:
    a = model.tokens("Suudi Arabistan umre vizesi kurallarını değiştirdi")
    b = model.tokens("Suudi Arabistan'dan umre vizesinde kural değişikliği")
    c = model.tokens("Diyanet hac kura sonuçlarını açıkladı")
    assert model.same_topic(a, b) > 0
    assert model.same_topic(a, c) == 0
    assert model.clean_text("<b>Umre</b> &amp; hac" + chr(0x200B), 50) == "Umre & hac"


def test_rss_atom_ve_bing_ayristirma() -> None:
    rss = _rss([("Nusuk yeni umre izni", "https://haber.test/a?utm_source=x", _rfc(hours=1))])
    got = feeds.parse("rss", rss, "https://haber.test/rss")
    assert len(got) == 1 and got[0].title == "Nusuk yeni umre izni" and got[0].published_at
    atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Umre duyurusu</title>'
            b'<link href="https://resmi.test/d/1"/><updated>2026-11-08T10:00:00Z</updated></entry></feed>')
    got = feeds.parse("rss", atom, "https://resmi.test/atom")
    assert got[0].url == "https://resmi.test/d/1" and got[0].published_at.startswith("2026-11-08T10:00")
    assert feeds.unwrap("https://www.bing.com/news/apiclick.aspx?url=https%3A%2F%2Fa.test%2Fx&c=1") == \
        "https://a.test/x"


def test_xml_varlik_bildirimi_reddedilir_bozuk_xml_gevsek_okunur() -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title>' \
           b'<link>https://x.test/1</link></item></channel></rss>'
    with pytest.raises(feeds.FeedError, match="varlık"):
        feeds.parse("rss", bomb, "https://x.test/")
    broken = b"<rss><channel><item><title>Umre haberi & kurallar</title><link>https://x.test/2</link></item>"
    got = feeds.parse("rss", broken, "https://x.test/")
    assert [e.url for e in got] == ["https://x.test/2"]
    with pytest.raises(feeds.FeedError):
        feeds.parse("sitemap", b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"/>',
                    "https://x.test/")
    with pytest.raises(feeds.FeedError):
        feeds.parse("rss", b"<html><body>sayfa</body></html>", "https://x.test/")


def test_duyuru_sayfasi_onekle_suzer() -> None:
    html = ('<a href="/Detay/123/umre-ucretleri-aciklandi">2027 Umre Ücretleri Açıklandı</a>'
            '<a href="/Hakkimizda">Hakkımızda</a><a href="https://baska.test/Detay/9">Başka site haberi uzun</a>'
            '<a href="/detay/124/hac-kayitlari">Kısa</a>').encode()
    got = feeds.parse("page", html, "https://hacumre.test/", "/Detay/")
    assert [e.url for e in got] == ["https://hacumre.test/Detay/123/umre-ucretleri-aciklandi",
                                    "https://hacumre.test/detay/124/hac-kayitlari"]
    assert got[1].title == "Hac kayitlari"  # kısa bağlantı metni yerine adresten


def test_robots_engeli() -> None:
    web = FakeWeb({"https://kapali.test/robots.txt": b"User-agent: *\nDisallow: /\n",
                   "https://kapali.test/rss": _rss([])})
    with feeds.Reader(transport=httpx2.MockTransport(web)) as reader, pytest.raises(feeds.FeedError):
        reader.fetch("https://kapali.test/rss")
    assert [str(r.url) for r in web.requests] == ["https://kapali.test/robots.txt"]
    assert web.requests[0].headers["user-agent"].startswith("Mozilla/5.0 (compatible; ProjectControlCenter/")


def test_degerlendirme_yaniti_okunur() -> None:
    allowed = {7: {1: {"https://umre.test/eski"}}}
    text = json.dumps([
        {"topic_id": 7, "summary": "Özet", "relevance": 120, "urgency": "acil", "category": "yok",
         "projects": [{"project_id": 1, "fit": "70", "action": "guncelle", "existing_url": "https://uydurma.test/x",
                       "title": "Başlık", "outline": ["A", 3, "B"]},
                      {"project_id": 99, "fit": 50}]},
        {"topic_id": 8, "relevance": 50},
    ])
    got = evaluate.parse_reply("Açıklama: " + text, allowed)
    assert list(got) == [7]
    t = got[7]
    assert (t["relevance"], t["urgency"], t["category"]) == (100, None, "diger")
    p = t["projects"][1]
    assert (p["fit"], p["action"], p["existing_url"], p["outline"]) == (70, "yeni", None, ["A", "B"])
    assert list(t["projects"]) == [1]
    with pytest.raises(ValueError):
        evaluate.parse_reply("JSON yok", allowed)


def test_ask_komutu_aracsiz_ve_istemi_stdinden_alir() -> None:
    cmd = build_ask_command("claude", model="sonnet", system_prompt="S")
    assert cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd and "--no-session-persistence" in cmd
    assert "--dangerously-skip-permissions" not in cmd and "-p" in cmd
    assert cmd[cmd.index("--model") + 1] == "sonnet"


# ==== servis akışı ===================================================================================================
@pytest.fixture
def radar(svc: Services) -> dict[str, Any]:
    pid = _project(svc)
    svc.radar.set_project(pid, enabled=True)
    url = "https://haber.test/rss"
    sid = _only_source(svc, url)
    web = FakeWeb({url: _rss([
        ("Nusuk umre izinlerinde yeni dönem başladı", "https://haber.test/1", _rfc(hours=2)),
        ("Eski umre haberi arşivden", "https://haber.test/eski", _rfc(days=30)),
        ("Futbol maçı sonucu", "https://haber.test/spor", _rfc(hours=1)),
    ])})
    svc.radar.transport = httpx2.MockTransport(web)
    svc.claude_fix.runner = FakeClaudeRunner()
    return {"pid": pid, "sid": sid, "url": url, "web": web}


def test_ilk_okuma_temel_cizgi_ve_kumeleme(svc: Services, radar: dict[str, Any]) -> None:
    out = svc.radar.fetch_all()
    assert out["new_items"] == 1 and out["new_topics"] == 1 and out["errors"] == []
    # Futbol haberi süzgeçte kalır; eski haber saklanır ama konu açmaz.
    assert svc.db.scalar("SELECT count(*) FROM radar_items") == 2
    assert svc.db.scalar("SELECT count(*) FROM radar_items WHERE topic_id IS NULL") == 1
    topic = svc.db.one("SELECT * FROM radar_topics")
    assert topic["eval_state"] == "bekliyor" and topic["relevance"] is None  # kural 6: puanlanmadı
    match = svc.db.one("SELECT * FROM radar_topic_projects")
    assert match["project_id"] == radar["pid"] and "nusuk" in json.loads(match["matched_json"])
    # İkinci okuma: aynı olayın başka haberi aynı konuya girer; ETag gönderilir.
    radar["web"].pages[radar["url"]] = _rss([
        ("Nusuk umre izinlerinde yeni dönem başladı", "https://haber.test/1", _rfc(hours=2)),
        ("Nusuk umre izinleri yeni dönemde nasıl alınır", "https://haber.test/2", _rfc(minutes=5)),
    ])
    out = svc.radar.fetch_all()
    assert out["new_items"] == 1 and out["new_topics"] == 0
    assert svc.db.scalar("SELECT item_count FROM radar_topics") == 2
    assert radar["web"].requests[-1].headers.get("if-none-match") == '"v1"'
    src = next(s for s in svc.radar.sources() if s["id"] == radar["sid"])
    assert src["last_error"] is None and src["last_new"] == 1 and "etag" not in src
    run = svc.radar.overview()["runs"]["fetch"]
    assert run["ok"] is True and "1 yeni haber" in run["summary_tr"]


def test_kaynak_hatasi_kaydedilir_veri_silinmez(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    radar["web"].pages[radar["url"]] = (403, b"bot")
    out = svc.radar.fetch_all()
    assert out["errors"] and "403" in out["errors"][0]
    assert svc.db.scalar("SELECT count(*) FROM radar_items") == 2
    src = next(s for s in svc.radar.sources() if s["id"] == radar["sid"])
    assert "403" in src["last_error"]


def test_degerlendirme_ve_acil_bildirim(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    svc.claude_fix.runner.ask_reply = _reply_all  # type: ignore[attr-defined]
    out = svc.radar.evaluate()
    assert out["evaluated"] == 1 and out["errors"] == []
    call = svc.claude_fix.runner.calls[-1]
    assert call["kind"] == "ask" and call["model"] == "sonnet" and "KONU" in call["prompt"]
    topic = svc.db.one("SELECT * FROM radar_topics")
    assert (topic["eval_state"], topic["relevance"], topic["urgency"]) == ("degerlendirildi", 90, "son_dakika")
    match = svc.db.one("SELECT * FROM radar_topic_projects")
    assert match["title_suggestion"] == "Nusuk umre izni değişti" and match["fit"] == 85
    note = svc.db.one("SELECT * FROM notifications WHERE kind='radar.hot'")
    assert note is not None and "Örnek Umre" in note["body_tr"]
    # Bildirim bir kez açılır.
    svc.radar.evaluate()
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='radar.hot'") == 1


def test_degerlendirme_strateji_kurali_ve_benzer_yazi_tiklari(svc: Services, radar: dict[str, Any],
                                                               tmp_path: Path) -> None:
    """Faz 71: değerlendirme istemi sitenin makale stratejisindeki Gündem Radarı kuralını ve benzer yazının son 90 gün
    Google tıklamasını içerir; GSC verisi olmayan projede tık yazılmaz (kural 6: bilinmiyor, 0 değil)."""
    repo = make_repo(tmp_path)
    (repo / "MAKALE-STRATEJISI.md").write_text(
        "# Strateji\n\n## Konu seçimi ve öncelik\n\nÖncelik listesi.\n\n**Gündem Radarı haberinden makale:**\n"
        "1. Protokol ziyareti haberi yazılmaz.\n2. Kural değişince mevcut yazı güncellenir.\n\n"
        "## Makale yapısı\n\nYapı.\n",
        encoding="utf-8")
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO blog_posts(project_id, slug, title, status, source_hash, url_path, first_seen_at,"
                  " last_seen_at) VALUES (?,?,?,?,?,?,?,?)",
                  (radar["pid"], "nusuk-umre-izni", "Nusuk umre izni nasıl alınır", "published", "h",
                   "/blog/nusuk-umre-izni", now, now))
    svc.radar.fetch_all()
    svc.claude_fix.runner.ask_reply = _reply_all  # type: ignore[attr-defined]
    svc.radar.evaluate()
    prompt = svc.claude_fix.runner.calls[-1]["prompt"]
    assert f"site {radar['pid']} haber kuralı (makale stratejisinden):" in prompt
    assert "Protokol ziyareti haberi yazılmaz." in prompt and "Öncelik listesi" not in prompt and "Yapı." not in prompt
    assert "sitede benzer yazı: Nusuk umre izni nasıl alınır <https://ornekumre.com/blog/nusuk-umre-izni>\n" in prompt
    assert "haber sitesi değildir" in svc.claude_fix.runner.calls[-1]["system_prompt"]

    day = (utcnow() - timedelta(days=3)).date().isoformat()
    with svc.db.tx() as c:
        for page, clicks in (("https://www.ornekumre.com/blog/nusuk-umre-izni/", 30),
                             ("https://ornekumre.com/blog/nusuk-umre-izni#ucret", 11),
                             ("https://ornekumre.com/blog/baska", 99)):
            c.execute("INSERT INTO gsc_page_daily(project_id, property, date, page, clicks, impressions, ctr, position,"
                      " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (radar["pid"], "sc-domain:ornekumre.com", day, page, clicks, 100, 0.1, 3.0, now, now))
        c.execute("UPDATE radar_topics SET eval_state='bekliyor'")
    svc.radar.evaluate()
    assert "nusuk-umre-izni> (son 90 günde Google'dan 41 tık)" in svc.claude_fix.runner.calls[-1]["prompt"]


def test_yeni_makale_yazilabilir_ve_eski_degerlendirme(svc: Services, radar: dict[str, Any],
                                                       client: TestClient) -> None:
    """Faz 72: "Yeni makale yazılabilir" yalnız güncel istemle (strateji kuralı + tık) verilen yüksek uygunlukta, öneri
    "yeni yazı" ve konu açıkken. Eski istemle değerlendirilmiş açık konu bir kez yeniden değerlendirilir."""
    svc.radar.fetch_all()
    svc.claude_fix.runner.ask_reply = _reply_all  # type: ignore[attr-defined]
    svc.radar.evaluate()
    tid = svc.db.scalar("SELECT id FROM radar_topics")
    assert svc.db.scalar("SELECT eval_version FROM radar_topics") == model.EVAL_VERSION
    topic = svc.radar.topic(tid)
    assert topic["write_new"] is True and topic["projects"][0]["write_new"] is True
    assert client.get("/api/radar").json()["counts"]["write_new"] == 1
    assert client.get("/api/radar/topics", params={"status": "yazilabilir"}).json()["total"] == 1

    # Eski istemin puanı (eval_version yok) bu kararı vermez; konu bir sonraki değerlendirmede yeniden puanlanır.
    with svc.db.tx() as c:
        c.execute("UPDATE radar_topics SET eval_version=NULL")
    assert svc.radar.topic(tid)["write_new"] is False
    assert client.get("/api/radar/topics", params={"status": "yazilabilir"}).json()["total"] == 0
    calls = len(svc.claude_fix.runner.calls)
    assert svc.radar.evaluate()["evaluated"] == 1 and len(svc.claude_fix.runner.calls) == calls + 1
    assert svc.radar.evaluate()["evaluated"] == 0    # güncel sürümle değerlendirilen konu yeniden gönderilmez

    # Güncelleme önerisi, düşük uygunluk ya da kapanmış eşleşme "yeni makale" değildir.
    for sql in ("UPDATE radar_topic_projects SET action='guncelle'",
                f"UPDATE radar_topic_projects SET fit={model.WRITE_NEW_FIT_MIN - 1}",
                "UPDATE radar_topic_projects SET status='yoksayildi'"):
        with svc.db.tx() as c:
            c.execute("UPDATE radar_topic_projects SET action='yeni', fit=85, status='yeni'")
            c.execute(sql)
        assert svc.radar.topic(tid)["write_new"] is False, sql
    # Kapanmış eşleşmesi olan eski konu yeniden değerlendirilmez.
    with svc.db.tx() as c:
        c.execute("UPDATE radar_topics SET eval_version=NULL")
    assert svc.radar.evaluate()["evaluated"] == 0


def test_yanitsiz_konu_yeniden_denenir_sonra_hata(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    svc.claude_fix.runner.ask_reply = "[]"  # type: ignore[attr-defined]
    for _ in range(model.EVAL_MAX_ATTEMPTS):
        svc.radar.evaluate()
    topic = svc.db.one("SELECT * FROM radar_topics")
    assert topic["eval_state"] == "hata" and topic["relevance"] is None
    assert svc.radar.evaluate()["evaluated"] == 0  # hata durumundaki konu yeniden gönderilmez


def test_claude_calismazsa_konu_bekler(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    svc.claude_fix.runner = FakeClaudeRunner(raise_error=RuntimeError("claude çöktü"))
    out = svc.radar.evaluate()
    assert out["evaluated"] == 0 and out["errors"]
    topic = svc.db.one("SELECT * FROM radar_topics")
    assert topic["eval_state"] == "bekliyor" and topic["eval_attempts"] == 0


def test_kill_switch_degerlendirmeyi_durdurur(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    svc.settings.update({"claude.automation_kill_switch": True})
    assert svc.radar.evaluate()["evaluated"] == 0
    assert not [c for c in svc.claude_fix.runner.calls if c.get("kind") == "ask"]


def test_resmi_kaynakta_yeni_konu_hemen_degerlendirilir(svc: Services) -> None:
    pid = _project(svc)
    svc.radar.set_project(pid, enabled=True)
    url = "https://resmi.test/rss"
    _only_source(svc, url, official=True)
    svc.radar.transport = httpx2.MockTransport(FakeWeb({url: _rss([
        ("Umre ziyaretlerinde yeni kural", "https://resmi.test/1", _rfc(hours=1))])}))
    assert svc.radar.fetch_all()["hot_queued"] is True
    job = svc.db.one("SELECT kind, payload_json FROM jobs WHERE kind='radar.evaluate'")
    assert json.loads(job["payload_json"]) == {"hot": True}


def test_gunluk_rapor(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    out = svc.radar.digest()
    assert out["topics"] == 1 and out["unevaluated"] == 1
    note = svc.db.one("SELECT * FROM notifications WHERE kind='radar.daily'")
    assert "1 yeni konu" in note["title_tr"] and "değerlendirilmedi" in note["title_tr"]
    reports = svc.radar.reports()
    assert reports[0]["counts"]["topics"] == 1
    assert len(svc.radar.report(reports[0]["day"])["topics"]) == 1


def test_durum_ve_uyelik_suzgeci(svc: Services, radar: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    pid = radar["pid"]
    got = svc.radar.set_status(tid, pid, "yoksayildi", note="Bize uymaz", set_note=True)
    assert got["projects"][0]["status"] == "yoksayildi" and got["projects"][0]["note"] == "Bize uymaz"
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='radar.status'") == 1
    with pytest.raises(radar_service.RadarError):
        svc.radar.set_status(tid, pid, "yaziliyor")
    assert svc.radar.topics(status="yoksayildi")["total"] == 1
    assert svc.radar.topics(status="acik")["total"] == 0
    other = frozenset({pid + 100})
    monkeypatch.setattr(radar_service, "visible_projects", lambda db: other)
    monkeypatch.setattr(access, "visible_projects", lambda db: other)
    assert svc.radar.topics()["total"] == 0
    with pytest.raises(radar_service.RadarNotFound):
        svc.radar.topic(tid)
    with pytest.raises(radar_service.RadarNotFound):
        svc.radar.set_status(tid, pid, "izleniyor")


def test_kaynak_dogrulama(svc: Services) -> None:
    with pytest.raises(radar_service.RadarError):
        svc.radar.add_source({"name": "Yerel", "kind": "rss", "url": "http://192.168.1.5/rss"})
    with pytest.raises(radar_service.RadarError):
        svc.radar.add_source({"name": "Sayfa", "kind": "page", "url": "https://a.test/"})
    with pytest.raises(radar_service.RadarError):
        svc.radar.add_source({"name": "Kötü", "kind": "rss", "url": "ftp://a.test/rss"})
    svc.radar.ensure_builtin()
    builtin = {s["builtin"]: s for s in svc.radar.sources()}
    assert builtin["bing-umre"]["enabled"] is False and builtin["trt-haber"]["enabled"] is True
    assert builtin["diyanet-hacumre"]["official"] is True
    svc.radar.update_source(builtin["trt-haber"]["id"], {"enabled": False})
    svc.radar.ensure_builtin()  # kullanıcının kararı geri alınmaz
    assert {s["builtin"]: s for s in svc.radar.sources()}["trt-haber"]["enabled"] is False


def test_proje_anahtar_kelimeleri_yeniden_esler(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    pid2 = _project(svc, "Örnek Vize", "ornekvize.com")
    p = svc.radar.set_project(pid2, enabled=True, keywords=["nusuk", "vize"])
    assert p["custom_keywords"] is True and p["keywords"] == ["nusuk", "vize"]
    assert svc.db.scalar("SELECT count(*) FROM radar_topic_projects WHERE project_id=?", (pid2,)) == 1
    p = svc.radar.set_project(pid2, reset_keywords=True)
    assert p["custom_keywords"] is False
    with pytest.raises(radar_service.RadarError):
        svc.radar.set_project(pid2, keywords=[])


# ==== makale =========================================================================================================
def test_makale_yazdir_taslak_hazir(svc: Services, radar: dict[str, Any], tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    svc.radar.fetch_all()
    svc.claude_fix.runner.ask_reply = _reply_all  # type: ignore[attr-defined]
    svc.radar.evaluate()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    res = svc.radar.start_article(tid, radar["pid"])
    run_id = res["run_id"]
    assert run_id is not None
    run = svc.db.one("SELECT kind, tool_profile, prompt_tr FROM claude_fix_runs WHERE id=?", (run_id,))
    assert (run["kind"], run["tool_profile"]) == ("article", "check")
    assert "Nusuk umre izni değişti" in run["prompt_tr"] and DONE_MARKER in run["prompt_tr"]
    assert "commit" in run["prompt_tr"] and "yüzü" in run["prompt_tr"]
    assert svc.db.scalar("SELECT status FROM radar_topic_projects") == "yaziliyor"
    with pytest.raises(radar_service.RadarError):
        svc.radar.start_article(tid, radar["pid"])  # aynı konu ikinci kez
    svc.claude_fix.runner = FakeClaudeRunner(edits={"content/blog/nusuk.md": "---\ndraft: true\n---\nMetin\n"})
    assert svc.claude_fix.run_job(run_id)["status"] == "tamam"
    assert svc.claude_fix.runner.calls[-1]["auto"] is True
    assert svc.db.scalar("SELECT status FROM radar_topic_projects") == "taslak"


def test_makale_dosya_degismezse_izlemeye_doner(svc: Services, radar: dict[str, Any], tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    run_id = svc.radar.start_article(tid, radar["pid"])["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner()
    svc.claude_fix.run_job(run_id)
    assert svc.db.scalar("SELECT status FROM radar_topic_projects") == "izleniyor"


def test_makale_klasor_yoksa_baslamaz(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    res = svc.radar.start_article(tid, radar["pid"])
    assert res["run_id"] is None and "klasör" in res["skipped_tr"]
    assert svc.db.scalar("SELECT status FROM radar_topic_projects") == "yeni"


# ==== işler, API, yetki ==============================================================================================
def test_isler_ve_zamanlama(svc: Services) -> None:
    for kind in ("radar.fetch", "radar.evaluate", "radar.digest", "radar.translate", "claude.article_run"):
        assert svc.registry.has(kind), kind
    svc.scheduler.ensure_defaults()
    assert svc.db.one("SELECT interval_s FROM schedules WHERE key='radar.fetch'") == {"interval_s": 3600}
    daily = {r["key"]: json.loads(r["params_json"])["at_tr"] for r in svc.db.query(
        "SELECT key, params_json FROM schedules WHERE key IN ('radar.evaluate', 'radar.digest')")}
    assert daily == {"radar.evaluate": "07:30", "radar.digest": "08:00"}
    svc.settings.update({"radar.enabled": False})
    svc.scheduler.ensure_defaults()
    assert svc.db.scalar("SELECT enabled FROM schedules WHERE key='radar.digest'") == 0


def test_zamanlanmis_okuma_acik_proje_yoksa_istek_atmaz(svc: Services) -> None:
    from pcc.radar.jobs import fetch_job

    class Ctx:
        payload: dict[str, Any] = {}  # noqa: RUF012

    Ctx.svc = svc  # type: ignore[attr-defined]
    out = fetch_job(Ctx())  # type: ignore[arg-type]
    assert "skipped_tr" in out
    assert svc.db.scalar("SELECT count(*) FROM radar_runs") == 0


def test_api(client: TestClient, svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    ov = client.get("/api/radar").json()
    assert ov["counts"]["total"] == 1 and ov["projects_enabled"] == 1 and ov["claude_ready"] is True
    topics = client.get("/api/radar/topics").json()
    assert topics["total"] == 1
    tid = topics["items"][0]["id"]
    detail = client.get(f"/api/radar/topics/{tid}").json()
    assert detail["items"][0]["url"] == "https://haber.test/1"
    r = client.post(f"/api/radar/topics/{tid}/status", json={"project_id": radar["pid"], "status": "izleniyor"},
                    headers=H)
    assert r.status_code == 200 and r.json()["projects"][0]["status_tr"] == "İzleniyor"
    assert client.post(f"/api/radar/topics/{tid}/status", json={"project_id": radar["pid"], "status": "x"},
                       headers=H).status_code == 422
    assert client.get("/api/radar/topics/9999").status_code == 404
    r = client.post("/api/radar/sources", json={"name": "İç", "kind": "rss", "url": "http://10.0.0.1/rss"},
                    headers=H)
    assert r.status_code == 400
    r = client.patch(f"/api/radar/sources/{radar['sid']}", json={"enabled": False}, headers=H)
    assert r.status_code == 200 and r.json()["enabled"] is False
    r = client.post(f"/api/radar/projects/{radar['pid']}", json={"keywords": ["umre", "nusuk"]}, headers=H)
    assert r.status_code == 200 and r.json()["keywords"] == ["umre", "nusuk"]
    assert client.post("/api/radar/fetch", json={}, headers=H).status_code == 202
    assert client.post("/api/radar/evaluate", headers=H).status_code == 202
    test = client.post("/api/radar/sources/test", json={"kind": "rss", "url": radar["url"]}, headers=H).json()
    assert test["ok"] is True and test["total"] == 3 and test["matching"] == 2


def test_sunucu_yetkileri() -> None:
    for path in ("/api/radar/topics/5/status", "/api/radar/topics/5/article", "/api/radar/fetch"):
        assert permitted("editor", "POST", path), path
        assert not permitted("viewer", "POST", path), path
    for path in ("/api/radar/sources", "/api/radar/sources/test", "/api/radar/projects/3", "/api/radar/evaluate"):
        assert not permitted("editor", "POST", path), path
        assert permitted("admin", "POST", path), path
    assert not permitted("editor", "PATCH", "/api/radar/sources/3")
    assert permitted("viewer", "GET", "/api/radar/topics")


def test_ajan_claude_ask_yontemi() -> None:
    from pcc.agents.executor import _METHODS

    assert "claude.ask" in _METHODS and "ollama.translate" in _METHODS


def test_migration_article_turu(svc: Services) -> None:
    pid = _project(svc)
    with svc.db.tx() as c:
        c.execute("INSERT INTO claude_fix_runs(project_id, status, task_ids_json, prompt_tr, repo_path, created_at,"
                  " kind) VALUES (?, 'kuyrukta', '[]', 'x', 'y', '2026-11-09T00:00:00Z', 'article')", (pid,))
    assert svc.db.scalar("SELECT kind FROM claude_fix_runs") == "article"


def test_hazir_site_ayarlari_yalniz_sunucuda_ve_bir_kez(svc: Services) -> None:
    """Faz 69b: kurulum profilindeki hazır site ayarı (Faz 85: `radar.presets`) yalnız sunucuda, ayarı hiç olmayan
    projeye bir kez yazılır; kullanıcının kapattığı site yeniden açılmaz."""
    from pcc.profile import parse

    svc.profile = parse(
        "radar:\n  presets:\n"
        "    blog-a: {focus: 'Seyahat rehberi', keywords: ['vize', 'uçuş iptali', 'عمرة']}\n"
        "    blog-b: {focus: 'Gezi blogu', keywords: ['otel', 'tatil']}\n", "yaml")
    presets = svc.profile.radar_presets
    slugs = list(presets)
    assert len(slugs) == 2
    ids = {s: svc.projects.create({"name": s.title(), "slug": s, "primary_domain": f"{s}.com"})["id"] for s in slugs}
    assert svc.radar.ensure_presets() == []  # masaüstü (ajan) kipinde uygulanmaz
    assert svc.db.scalar("SELECT count(*) FROM radar_project_settings") == 0
    svc.cfg.mode = "server"
    try:
        assert sorted(svc.radar.ensure_presets()) == sorted(slugs)
        for slug in slugs:
            words = model.normalize_keywords(list(presets[slug]["keywords"]))
            assert 0 < len(words) <= model.KEYWORDS_MAX
            row = svc.db.one("SELECT enabled, keywords_json, focus_tr, updated_by FROM radar_project_settings"
                             " WHERE project_id=?",
                             (ids[slug],))
            assert row["enabled"] == 1 and json.loads(row["keywords_json"]) == words and row["updated_by"] == "sistem"
            assert row["focus_tr"] == presets[slug]["focus"]
        assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='radar.preset'") == 2
        svc.radar.set_project(ids[slugs[0]], enabled=False)
        assert svc.radar.ensure_presets() == []
        assert svc.db.scalar("SELECT enabled FROM radar_project_settings WHERE project_id=?", (ids[slugs[0]],)) == 0
    finally:
        svc.cfg.mode = "desktop"


def test_site_odagi_yazilir_silinir_ve_isteme_girer(svc: Services) -> None:
    pid = svc.projects.create({"name": "Örnek Gezi", "slug": "ornekgezi", "primary_domain": "ornekgezi.com.tr"})["id"]
    svc.radar.set_project(pid, enabled=True, focus="  Körfez'den Türkiye'ye gelen turistler  ")
    row = next(p for p in svc.radar.projects() if p["id"] == pid)
    assert row["focus_tr"] == "Körfez'den Türkiye'ye gelen turistler"
    svc.radar.set_project(pid, enabled=True)  # odak verilmezse korunur
    assert svc.db.scalar("SELECT focus_tr FROM radar_project_settings WHERE project_id=?", (pid,)) is not None
    with pytest.raises(radar_service.RadarError):
        svc.radar.set_project(pid, focus="x" * (model.FOCUS_MAX + 1))
    svc.radar.set_project(pid, focus="")
    assert svc.db.scalar("SELECT focus_tr FROM radar_project_settings WHERE project_id=?", (pid,)) is None
    projects = {pid: {"name": "Örnek Gezi", "domain": "ornekgezi.com.tr", "focus": "Körfez turisti"}}
    assert "odak: Körfez turisti" in evaluate.build_prompt([], projects)
    assert "odak:" not in evaluate.build_prompt([], {pid: {"name": "Örnek Gezi", "domain": None}})


class FakeOllama:
    """Yerel Ollama yerine: `/api/tags` model listesi, `/api/chat` verilen başlık → çeviri eşlemesi."""

    def __init__(self, table: dict[str, str], *, models: bool = True, status: int = 200) -> None:
        self.table = table
        self.models = models
        self.status = status
        self.calls: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/tags":
            return httpx2.Response(200, json={"models": [{"name": "qwen3.5:9b"}] if self.models else []})
        body = json.loads(request.content)
        self.calls.append(body)
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": "model not found"})
        items = []
        for line in body["messages"][1]["content"].splitlines():
            tid, _, title = line.partition(": ")
            if title in self.table:
                items.append({"id": int(tid), "tr": self.table[title]})
        return httpx2.Response(200, json={"message": {"content": json.dumps({"items": items}, ensure_ascii=False)}})


def test_qwen_ceviri_yaniti_okunur() -> None:
    content = json.dumps({"items": [{"id": 3, "tr": "  Umre vizesi uzatıldı "}, {"id": 4, "tr": ""},
                                    {"id": 99, "tr": "Uydurma"}, {"id": 3, "tr": "İkinci"}, {"id": True, "tr": "x"}]})
    assert translate.parse(content, {1, 3, 4}) == {3: "Umre vizesi uzatıldı"}
    assert translate.parse("bozuk", {3}) == {}
    assert translate.build_user([{"id": 3, "title": "Saudi  Arabia extends\numrah visa"}]) == (
        "3: Saudi Arabia extends umrah visa")
    assert "Mekke" in translate.SYSTEM and "umre" in translate.SYSTEM
    assert '"title_tr"' in evaluate.build_prompt([], {})


def _foreign_topic(svc: Services) -> str:
    pid = _project(svc)
    svc.radar.set_project(pid, enabled=True)
    url = "https://gazette.test/rss"
    sid = _only_source(svc, url)
    with svc.db.tx() as c:
        c.execute("UPDATE radar_sources SET lang='en' WHERE id=?", (sid,))
    title = "Saudi Arabia extends umrah visa validity"
    svc.radar.transport = httpx2.MockTransport(FakeWeb({url: _rss([(title, "https://gazette.test/1", _rfc(hours=1))])}))
    return title


def test_yabanci_baslik_qwen_ile_hemen_cevrilir(svc: Services) -> None:
    """Faz 69d: yabancı başlık okunur okunmaz çeviri işi kuyruğa girer; çeviri yerel Qwen'le, Claude'a gitmeden."""
    title = _foreign_topic(svc)
    out = svc.radar.fetch_all()
    assert out["translate_queued"] is True
    assert svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='radar.translate'") == 1
    topic = svc.radar.topics()["items"][0]
    assert topic["title"] == title and topic["title_lang"] == "en" and topic["title_original"] is None

    svc.radar.ollama_transport = httpx2.MockTransport(FakeOllama({}, models=False))
    closed = svc.radar.translate_titles()
    assert closed["translated"] == 0 and "açık değil" in closed["summary_tr"]

    fake = FakeOllama({title: "Suudi Arabistan umre vizesinin süresini uzattı"})
    svc.radar.ollama_transport = httpx2.MockTransport(fake)
    svc.claude_fix.runner = FakeClaudeRunner()
    res = svc.radar.translate_titles()
    assert res["translated"] == 1 and "Qwen ile Türkçeleştirildi" in res["summary_tr"]
    assert fake.calls[0]["model"] == "qwen3.5:9b" and fake.calls[0]["think"] is False
    assert svc.claude_fix.runner.calls == []  # type: ignore[attr-defined]
    topic = svc.radar.topics()["items"][0]
    assert topic["title"] == "Suudi Arabistan umre vizesinin süresini uzattı"
    assert topic["title_original"] == title and topic["title_lang"] is None
    assert svc.radar.topics(q="umrah")["total"] == 1  # özgün başlıkla da bulunur
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='radar.translate'") == 1
    # Çevrilmiş konu yeniden gönderilmez, yeni okuma iş açmaz.
    assert svc.radar.translate_titles()["summary_tr"] == "Çevrilecek yabancı başlık yok"
    assert svc.radar.fetch_all()["translate_queued"] is False

    # Claude değerlendirmesi kendi başlığını yazsa da Qwen'in çevirisi değişmez; bildirim Türkçe başlıkla.
    def reply(prompt: str) -> str:
        data = json.loads(_reply_all(prompt).strip("`").removeprefix("json"))
        for row in data:
            row["title_tr"] = "Başka başlık"
        return json.dumps(data, ensure_ascii=False)

    svc.claude_fix.runner.ask_reply = reply  # type: ignore[attr-defined]
    assert svc.radar.evaluate()["evaluated"] == 1
    assert svc.radar.topics()["items"][0]["title"] == "Suudi Arabistan umre vizesinin süresini uzattı"
    note = svc.db.one("SELECT title_tr FROM notifications WHERE kind='radar.hot'")
    assert note is not None and "Suudi Arabistan umre" in note["title_tr"]


def test_ceviri_kapaliysa_is_acilmaz_ve_cevirmez(svc: Services) -> None:
    _foreign_topic(svc)
    svc.settings.update({"radar.translate_enabled": False})
    assert svc.radar.fetch_all()["translate_queued"] is False
    assert svc.radar.translate_titles()["translated"] == 0
    assert svc.db.scalar("SELECT count(*) FROM jobs WHERE kind='radar.translate'") == 0


def test_sunucuda_ceviri_ollamali_ajana_gider(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    from pcc.agents import caps

    _foreign_topic(svc)
    svc.radar.fetch_all()
    tid = svc.db.scalar("SELECT id FROM radar_topics")
    seen: dict[str, Any] = {}

    def call(method: str, args: dict[str, Any], **kw: Any) -> dict[str, Any]:
        seen.update(method=method, args=args, needs=kw.get("needs"))
        return {"titles": {str(tid): " Suudi Arabistan umre vizesini uzattı ", "999": "Uydurma", "x": "y"}}

    monkeypatch.setattr(svc.hub, "call", call)
    svc.cfg.mode = "server"
    try:
        res = svc.radar.translate_titles()
    finally:
        svc.cfg.mode = "desktop"
    assert seen["method"] == "ollama.translate" and seen["needs"] == (caps.OLLAMA,)
    assert seen["args"]["model"] == "qwen3.5:9b" and seen["args"]["titles"][0]["id"] == tid
    assert res["translated"] == 1
    assert svc.db.scalar("SELECT title_tr FROM radar_topics") == "Suudi Arabistan umre vizesini uzattı"


def test_ajan_ollama_yetenegi_ve_ceviri_yontemi(svc: Services) -> None:
    from pcc.agents import caps
    from pcc.agents.executor import AgentExecutor, AgentMethodError

    class Rep:
        def __init__(self) -> None:
            self.events: list[dict[str, Any]] = []

        def event(self, evt: dict[str, Any]) -> None:
            self.events.append(evt)

        def cancelled(self) -> bool:
            return False

    ex = AgentExecutor(svc)
    fake = FakeOllama({"Hajj minister: pilgrims doubled": "Hac bakanı: umre yolcuları iki katına çıktı"})
    ex.ollama_transport = httpx2.MockTransport(fake)
    assert caps.OLLAMA in ex.capabilities()
    out = ex.execute("ollama.translate", {"titles": [{"id": 5, "title": "Hajj minister: pilgrims doubled"}],
                                          "model": "qwen3.5:9b"}, Rep())
    assert out == {"titles": {"5": "Hac bakanı: umre yolcuları iki katına çıktı"}}
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='agent.ollama.translate'") == 1
    ex.ollama_transport = httpx2.MockTransport(FakeOllama({}, status=404))
    with pytest.raises(AgentMethodError, match="modeli yok"):
        ex.execute("ollama.translate", {"titles": [{"id": 5, "title": "x"}], "model": "qwen3.5:9b"}, Rep())
    ex.ollama_transport = httpx2.MockTransport(FakeOllama({}, models=False))
    assert caps.OLLAMA not in ex.capabilities()
    # Yöneticinin vermesi gerekmez (zararsız, yerel) ama bilgisayarın bildirmesi gerekir.
    assert caps.effective([caps.OLLAMA], []) == [caps.OLLAMA]
    assert caps.effective([], [caps.OLLAMA]) == []
    assert caps.OLLAMA not in caps.SELF_GRANTABLE


def test_degerlendirme_turkce_basligi_yazar(svc: Services, radar: dict[str, Any]) -> None:
    assert svc.radar.fetch_all()["translate_queued"] is False  # Türkçe kaynak çeviriye gitmez

    def reply(prompt: str) -> str:
        data = json.loads(_reply_all(prompt).strip("`").removeprefix("json"))
        for row in data:
            row["title_tr"] = "Nusuk umre izinlerinde yeni dönem"
        return json.dumps(data, ensure_ascii=False)

    svc.claude_fix.runner.ask_reply = reply  # type: ignore[attr-defined]
    svc.radar.evaluate()
    asks = [c for c in svc.claude_fix.runner.calls if c.get("kind") == "ask"]
    assert len(asks) == 1  # Türkçe başlık değerlendirmeyle geldi; ayrı çeviri çağrısı yok
    assert svc.db.scalar("SELECT title_tr FROM radar_topics") == "Nusuk umre izinlerinde yeni dönem"


# --- Faz 70: listeden kaldırma ve taslağın görsel durumu ---------------------------------------------------------
def test_listeden_kaldir_ve_geri_al(client: TestClient, svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    tid = client.get("/api/radar/topics").json()["items"][0]["id"]
    r = client.post(f"/api/radar/topics/{tid}/dismiss", json={}, headers=H)
    assert r.status_code == 200, r.text
    assert client.get("/api/radar/topics").json()["total"] == 0            # varsayılan listede yok
    gone = client.get("/api/radar/topics", params={"status": "kaldirildi"}).json()
    assert [t["id"] for t in gone["items"]] == [tid]
    ov = client.get("/api/radar").json()["counts"]
    assert ov["total"] == 0 and ov["dismissed"] == 1
    assert client.get(f"/api/radar/topics/{tid}").status_code == 200      # silinmez, kimlikle açılır
    # Kaldırılan konu Claude değerlendirmesine gitmez.
    svc.claude_fix.runner.ask_reply = _reply_all  # type: ignore[attr-defined]
    assert svc.radar.evaluate()["evaluated"] == 0
    assert svc.db.scalar("SELECT eval_state FROM radar_topics WHERE id=?", (tid,)) == "bekliyor"
    r = client.post(f"/api/radar/topics/{tid}/dismiss", json={"dismissed": False}, headers=H)
    assert r.status_code == 200 and client.get("/api/radar/topics").json()["total"] == 1
    actions = [a["action"] for a in svc.db.query("SELECT action FROM audit_logs WHERE action LIKE 'radar.%'"
                                                   " ORDER BY id")]
    assert actions[-2:] == ["radar.dismiss", "radar.restore"]
    assert client.post("/api/radar/topics/9999/dismiss", json={}, headers=H).status_code == 404
    assert permitted("editor", "POST", f"/api/radar/topics/{tid}/dismiss")
    assert not permitted("viewer", "POST", f"/api/radar/topics/{tid}/dismiss")


def test_taslak_gorsel_durumu(svc: Services, radar: dict[str, Any]) -> None:
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    with svc.db.tx() as c:
        c.execute("UPDATE radar_topic_projects SET status='taslak' WHERE topic_id=?", (tid,))

    def state() -> str | None:
        return svc.radar.topic(tid)["projects"][0]["image_state"]

    assert state() == "gerekli"   # yazı Blog Merkezi'nde henüz görünmüyor: Claude görsel üretmez
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("UPDATE radar_topic_projects SET post_slug='nusuk' WHERE topic_id=?", (tid,))
        c.execute("INSERT INTO blog_posts(project_id, slug, title, status, source_hash, analysis_json, first_seen_at,"
                  " last_seen_at) VALUES (?,?,?,?,?,?,?,?)",
                  (radar["pid"], "nusuk", "Nusuk", "draft", "h",
                   json.dumps({"image_need": {"reason": "dosya_yok"}}), now, now))
    assert state() == "gerekli"
    with svc.db.tx() as c:
        c.execute("INSERT INTO blog_image_uploads(project_id, slug, path, sha256, bytes, relocated, created_at,"
                  " created_by) VALUES (?,?,?,?,?,?,?,?)", (radar["pid"], "nusuk", "public/x.webp", "ab", 10, 0,
                                                            now, "test"))
    assert state() == "eklendi"   # sunucuda kopya push'tan sonra görür
    with svc.db.tx() as c:
        c.execute("UPDATE blog_posts SET analysis_json=? WHERE slug='nusuk'", (json.dumps({"image_need": None}),))
    assert state() == "tamam"


# ==== Faz 75: yazı bağlantıları ======================================================================================
def _post(svc: Services, pid: int, slug: str, *, status: str = "draft", title: str = "Yazı") -> None:
    now = now_iso()
    with svc.db.tx() as c:
        c.execute("INSERT INTO blog_posts(project_id, slug, title, status, url_path, source_hash, first_seen_at,"
                  " last_seen_at) VALUES (?, ?, ?, ?, ?, 'h', ?, ?) ON CONFLICT(project_id, slug) DO UPDATE SET"
                  " status=excluded.status", (pid, slug, title, status, f"/blog/{slug}", now, now))


def _posts_file(repo: Path, rows: list[dict[str, Any]] | str) -> None:
    (repo / ".claude").mkdir(parents=True, exist_ok=True)
    body = rows if isinstance(rows, str) else json.dumps({"surum": 1, "yazilar": rows}, ensure_ascii=False)
    (repo / ".claude" / "gundem-radari.json").write_text(body, encoding="utf-8")


def test_yazi_kaydi_ayristirma() -> None:
    rows, errors = posts.parse(json.dumps({"yazilar": [
        {"konu": 36, "yazi": "diyanet-sevval-umresi-2027"},
        {"konu": "#34", "yazi": " /blog/a ", "tur": "guncelleme", "not": "yok sayılır"},
        {"haber": "https://hacumre.diyanet.gov.tr/Detay/885/", "yazi": "b"},
        {"konu": 0, "yazi": "c"}, {"yazi": "d"}, {"konu": 3}, {"konu": 3, "yazi": "e", "tur": "taslak"},
        {"haber": "javascript:alert(1)", "yazi": "f"}, "metin",
    ]}))
    assert [(r["topic_id"], r["slug"], r["kind"]) for r in rows] == [
        (36, "diyanet-sevval-umresi-2027", "yeni"), (34, "/blog/a", "guncelleme"), (None, "b", "yeni")]
    assert len(errors) == 6 and all("kayıt" in e for e in errors)
    with pytest.raises(posts.PostsFileError, match="JSON okunamadı"):
        posts.parse("{bozuk")
    with pytest.raises(posts.PostsFileError):
        posts.parse(json.dumps({"surum": 1}))
    assert posts.news_key("https://www.a.test/Detay/885/#x") == posts.news_key("http://a.test/Detay/885")


def test_depodaki_kayit_yaziyi_baglar(svc: Services, radar: dict[str, Any], tmp_path: Path) -> None:
    """Elle/başka oturumda yazılan yazı: depodaki kayıtla konuya bağlanır, listede "yazıldı" görünür."""
    (tmp_path / "umre").mkdir()
    (tmp_path / "vize").mkdir()
    repo = make_repo(tmp_path / "umre")
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    other = _project(svc, "Örnek Vize", "ornekvize.com")   # anahtar kelimeyle eşleşmemiş site
    repo2 = make_repo(tmp_path / "vize")
    svc.projects.update(other, {"local_repo_path": str(repo2)})
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    _post(svc, radar["pid"], "nusuk-rehberi", title="Nusuk Rehberi")
    _post(svc, radar["pid"], "eski-yazi", status="published", title="Eski yazı")
    _post(svc, other, "nusuk-vize", status="published")
    _posts_file(repo, [{"konu": tid, "yazi": "nusuk-rehberi"},
                       {"haber": "https://haber.test/1/", "yazi": "/blog/eski-yazi", "tur": "guncelleme"},
                       {"konu": 999, "yazi": "x"}])
    _posts_file(repo2, [{"konu": tid, "yazi": "https://ornekvize.com/blog/nusuk-vize"}])
    svc.radar.fetch_all()
    rows = {r["project_id"]: r for r in svc.db.query("SELECT * FROM radar_topic_projects")}
    # Yeni yazı taslakta ama güncellenen yazı yayında: eşleşme "yazıldı · yayında".
    assert rows[radar["pid"]]["status"] == "yayinda" and rows[radar["pid"]]["post_slug"] == "nusuk-rehberi"
    assert rows[other]["status"] == "yayinda" and rows[other]["matched_json"] == "[]"
    topic = svc.radar.topic(tid)
    m = next(p for p in topic["projects"] if p["project_id"] == radar["pid"])
    assert m["status_tr"] == "Yazıldı · yayında"
    assert [(p["slug"], p["kind"], p["source"], p["post_status"]) for p in m["posts"]] == [
        ("nusuk-rehberi", "yeni", "dosya", "draft"), ("eski-yazi", "guncelleme", "dosya", "published")]
    assert m["posts"][0]["url"] == "https://ornekumre.com/blog/nusuk-rehberi" and m["posts"][0]["title"]
    ov = svc.radar.overview()
    assert ov["counts"]["written"] == 1
    assert ov["post_files"]["files"] == 2 and any("#999" in e for e in ov["post_files"]["errors"])
    assert svc.radar.topics(status="yazildi")["total"] == 1 and svc.radar.topics(status="acik")["total"] == 0
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='radar.post_link'") == 3
    # İkinci okuma yeni bağlantı/denetim kaydı açmaz; dosyadan kalkan kayıt bağlantıyı silmez (kural 2).
    _posts_file(repo, [])
    svc.radar.fetch_all()
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='radar.post_link'") == 3
    assert svc.db.scalar("SELECT count(*) FROM radar_topic_posts WHERE removed_at IS NULL") == 3


def test_veritabanli_sitede_taranmis_yazi_yayinda(client: TestClient, svc: Services, radar: dict[str, Any],
                                                  tmp_path: Path) -> None:
    """crawl_only sitede (Örnek Tur) yazı blog_posts'a girmez: sitede açılan taranmış yazı "yazıldı · yayında"dır,
    başlığı ve adresi taranmış sayfadan gelir; taranmamış yazı taslak kalır (uydurma "yayında" yok)."""
    repo = make_repo(tmp_path)
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    pid = radar["pid"]
    _posts_file(repo, [{"konu": tid, "yazi": "ramazan-2027"}])
    svc.blog.scan(pid)
    assert svc.db.scalar("SELECT adapter FROM blog_sources WHERE project_id=?", (pid,)) == "crawl_only"
    svc.radar.fetch_all()
    m = svc.radar.topic(tid)["projects"][0]
    assert m["status"] == "taslak" and m["posts"][0]["title"] is None   # henüz taranmadı
    now = now_iso()
    with svc.db.tx() as c:
        page_id = c.execute("INSERT INTO pages(project_id, url, path, page_type, state, last_status, first_seen_at,"
                            " last_seen_at, last_checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
                            (pid, "https://ornekumre.com/blog/ramazan-2027", "/blog/ramazan-2027", "blog_article",
                             "ok", 200, now, now, now)).lastrowid
        snap = c.execute("INSERT INTO page_snapshots(page_id, fetched_at, status, fields_json, hashes_json,"
                         " extractor_version) VALUES (?,?,?,?,?,?)",
                         (page_id, now, 200, json.dumps({"title": "Ramazan 2027 | Site"}), "{}", "1")).lastrowid
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap, page_id))
    svc.radar.fetch_all()
    m = svc.radar.topic(tid)["projects"][0]
    assert m["status"] == "yayinda" and m["status_tr"] == "Yazıldı · yayında"
    p = m["posts"][0]
    assert (p["title"], p["post_status"], p["url"]) == (
        "Ramazan 2027 | Site", "published", "https://ornekumre.com/blog/ramazan-2027")
    # "Yazıyı bağla" da taranmış yazıyı bulur.
    _page_path = "/blog/ikinci"
    with svc.db.tx() as c:
        c.execute("INSERT INTO pages(project_id, url, path, page_type, state, last_status, first_seen_at,"
                  " last_seen_at, last_checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
                  (pid, f"https://ornekumre.com{_page_path}", _page_path, "blog_article", "ok", 200, now, now, now))
    r = client.post(f"/api/radar/topics/{tid}/posts", json={"project_id": pid, "slug": _page_path,
                                                            "kind": "guncelleme"}, headers=H)
    assert r.status_code == 200 and [x["slug"] for x in r.json()["projects"][0]["posts"]] == ["ramazan-2027",
                                                                                              "ikinci"]


def test_bozuk_yazi_kaydi_digerlerini_bozmaz(svc: Services, radar: dict[str, Any], tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    _posts_file(repo, "{bozuk" + chr(0xFEFF))
    out = svc.radar.fetch_all()
    assert out["errors"] == []
    files = svc.radar.overview()["post_files"]
    assert files["linked"] == 0 and "JSON okunamadı" in files["errors"][0]


def test_elle_yazi_bagla_ve_kaldir(client: TestClient, svc: Services, radar: dict[str, Any], tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    pid = radar["pid"]
    r = client.post(f"/api/radar/topics/{tid}/posts", json={"project_id": pid, "slug": "yok"}, headers=H)
    assert r.status_code == 400 and "bulunamadı" in r.json()["detail"]
    _post(svc, pid, "nusuk-taslak")
    r = client.post(f"/api/radar/topics/{tid}/posts", json={"project_id": pid, "slug": "nusuk-taslak"}, headers=H)
    m = r.json()["projects"][0]
    assert r.status_code == 200 and m["status"] == "taslak" and m["posts"][0]["source"] == "elle"
    # Yazı Blog Merkezi'nde yayına girince sıradaki okumada "yazıldı · yayında".
    _post(svc, pid, "nusuk-taslak", status="published")
    svc.radar.fetch_all()
    assert svc.db.scalar("SELECT status FROM radar_topic_projects") == "yayinda"
    r = client.post(f"/api/radar/topics/{tid}/posts/remove", json={"project_id": pid, "slug": "nusuk-taslak"},
                    headers=H)
    m = r.json()["projects"][0]
    assert r.status_code == 200 and m["posts"] == [] and m["status"] == "izleniyor" and m["post_slug"] is None
    assert svc.db.scalar("SELECT removed_by FROM radar_topic_posts") is not None   # silinmez
    # Kullanıcının kaldırdığı bağlantıyı depodaki kayıt yeniden açmaz; elle yeniden bağlanabilir.
    _posts_file(repo, [{"konu": tid, "yazi": "nusuk-taslak"}])
    svc.radar.fetch_all()
    assert svc.db.scalar("SELECT status FROM radar_topic_projects") == "izleniyor"
    r = client.post(f"/api/radar/topics/{tid}/posts", json={"project_id": pid, "slug": "/blog/nusuk-taslak",
                                                            "kind": "guncelleme"}, headers=H)
    assert r.json()["projects"][0]["posts"][0]["kind"] == "guncelleme"
    assert client.post(f"/api/radar/topics/{tid}/posts/remove", json={"project_id": pid, "slug": "x"},
                       headers=H).status_code == 404
    assert permitted("editor", "POST", f"/api/radar/topics/{tid}/posts")
    assert permitted("editor", "POST", f"/api/radar/topics/{tid}/posts/remove")
    assert not permitted("viewer", "POST", f"/api/radar/topics/{tid}/posts")


def test_makale_yazdir_baglanti_satiri(svc: Services, radar: dict[str, Any], tmp_path: Path) -> None:
    """"Makale yazdır"ın yazdığı taslak da yazı listesine girer."""
    repo = make_repo(tmp_path)
    svc.projects.update(radar["pid"], {"local_repo_path": str(repo)})
    svc.radar.fetch_all()
    tid = int(svc.db.scalar("SELECT id FROM radar_topics"))
    run_id = svc.radar.start_article(tid, radar["pid"])["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"content/blog/nusuk.md": "---\ndraft: true\n---\nMetin\n"})
    svc.claude_fix.run_job(run_id)
    m = svc.radar.topic(tid)["projects"][0]
    assert m["status"] == "taslak"
    assert [p["source"] for p in m["posts"]] == (["claude"] if m["post_slug"] else [])
