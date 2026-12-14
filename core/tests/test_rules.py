# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 3 — Kural Motoru: dedektör paketi, parametre doğrulama, öz-test kapısı, güvenilirlik, Laboratuvar,
AI (taklit), ağ katmanı, determinizm ve performans."""

from __future__ import annotations

import json
import random
import struct
import time
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient

from pcc.rules import fixtures, imagesize
from pcc.rules import text as tx
from pcc.rules.ai import AiCache, AiJudge
from pcc.rules.detectors import REGISTRY
from pcc.rules.engine import evaluate_rules, spec_executable
from pcc.rules.fetch import LiveFetcher
from pcc.rules.model import ENGINE_VERSION, Context, HttpInfo
from pcc.rules.page import Page
from pcc.rules.params import PARAM_MODELS, params_for
from pcc.rules.selftest import load_suite, run_rule_tests, run_suite
from pcc.services import Services
from pcc.strategy.pagetypes import DEFAULT_SLOTS
from pcc.strategy.schema import DETECTORS, StrategyValidationError, digest, parse, to_document
from pcc.strategy.service import BUILTIN_DIR

FAZ2 = Path(__file__).parent / "fixtures" / "faz2"
V050 = Path(__file__).parent / "fixtures" / "v050"   # 0.5.0 ile gelen hazır içerik (sitemap/hreflang testsiz)
_PNG_1200X630 = (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 1200, 630)
                 + b"\x08\x02\x00\x00\x00")
TEXT_DETECTORS = ("text_length", "word_count", "faq_detected", "attribute_coverage", "meta_present", "regex",
                  "heading_structure", "schema_type_present")


def _builtin(name: str) -> dict:
    return to_document(parse((BUILTIN_DIR / name).read_text(encoding="utf-8"), "yaml"))


# --- motor paketi ---------------------------------------------------------------------------------
def test_motor_paketi_tum_ornekler_geciyor() -> None:
    r = run_suite()
    assert r["failed"] == 0, r["failures"]
    assert r["total"] >= 150 and r["engine_version"] == ENGINE_VERSION


def test_her_calisan_dedektorde_en_az_uc_ornek_ve_dil_kapsami() -> None:
    cases = load_suite()
    per: dict[str, list[dict]] = {}
    for c in cases:
        per.setdefault(c["detector"], []).append(c)
    executable = [d for d in DETECTORS if d == "composite" or d in REGISTRY]
    for d in executable:
        assert len(per.get(d, [])) >= 3, f"{d}: en az 3 örnek gerekli"
    tags = {t for c in cases for t in c.get("tags", [])}
    assert {"tr", "ar", "bom", "entity"} <= tags
    for d in TEXT_DETECTORS:
        dtags = {t for c in per[d] for t in c.get("tags", [])}
        assert "tr" in dtags and dtags & {"ar", "bom", "entity"}, f"{d}: Türkçe + (Arapça/BOM/varlık) örneği gerekli"


def test_katalog_ve_uygulama_tutarli() -> None:
    for dtype in REGISTRY:
        assert dtype in DETECTORS
        assert dtype in PARAM_MODELS
    for dtype, (_, phase) in DETECTORS.items():
        if phase <= 3 and dtype != "composite":
            assert dtype in REGISTRY, f"Faz 3 dedektörü uygulanmamış: {dtype}"
    assert DETECTORS["project_script"][1] == 14  # izole klon gerektirir


# --- parametre doğrulama --------------------------------------------------------------------------
@pytest.mark.parametrize(("detector", "path", "fragment"), [
    ("{type: text_length, params: {source: 'a[', pass: [30, 65]}}", "rules[0].detector.params.source", "CSS seçicisi"),
    ("{type: text_length, params: {source: title, pass: [70, 30]}}", "rules[0].detector.params", "alt sınır"),
    ("{type: element_exists, params: {selector: h1, slot: cta}}", "rules[0].detector.params", "tam olarak biri"),
    ("{type: regex, params: {pattern: '(a'}}", "rules[0].detector.params.pattern", "düzenli ifade geçersiz"),
    ("{type: word_count, params: {min: 800, fazla: 1}}", "rules[0].detector.params.fazla", "bilinmeyen alan"),
    ("{type: composite, params: {all: [{type: word_count, params: {min: -1}}]}}",
     "rules[0].detector.params.all[0].params.min", "en az 0"),
])
def test_parametreler_turkce_ve_konumlu_dogrulanir(detector: str, path: str, fragment: str) -> None:
    text = ("schema: pcc.strategy/v1\nkey: deneme\nname: Deneme\nversion: 1.0.0\nrules:\n"
            f"  - id: DEN-001\n    name: Deneme kuralı\n    detector: {detector}\n")
    with pytest.raises(StrategyValidationError) as exc:
        parse(text, "yaml")
    errors = {e["path"]: e["message"] for e in exc.value.errors}
    assert path in errors, errors
    assert fragment in errors[path]


def test_bilinmeyen_hazir_ornek_sayfa_reddedilir() -> None:
    text = ("schema: pcc.strategy/v1\nkey: deneme\nname: Deneme\nversion: 1.0.0\nrules:\n"
            "  - id: DEN-001\n    name: Deneme kuralı\n    detector: {type: element_exists, params: {selector: h1}}\n"
            "    tests: [{kind: GOOD, fixture: yok-boyle, expect: PASS}]\n")
    with pytest.raises(StrategyValidationError) as exc:
        parse(text, "yaml")
    assert "hazır örnek sayfa bulunamadı" in exc.value.errors[0]["message"]


def test_faz2_belgelerinin_ozeti_degismedi() -> None:
    expected = {"blog-makale-1.0.0.yaml": "f506956e2aa15b2bcc6e948dddcf70a5b6c4e468aa67f3707555e994d23f287f",
                "genel-seo-1.0.0.yaml": "58a18692e43421062659aa048cf521fed838a5fbc3b46aab08f26c4f426dcd20"}
    for name, h in expected.items():
        assert digest(to_document(parse((FAZ2 / name).read_text(encoding="utf-8"), "yaml"))) == h


# --- hazır stratejiler ve kapı --------------------------------------------------------------------
def test_hazir_stratejilerin_calisan_kurallari_guvenilir() -> None:
    for name in ("blog-makale-1.0.0.yaml", "genel-seo-1.0.0.yaml", "genel-seo-1.1.0.yaml"):
        for rule in _builtin(name)["rules"]:
            report = run_rule_tests(rule)
            executable, _ = spec_executable(rule["detector"])
            if rule["detector"]["type"] == "ai_judgement" or not executable:
                assert report.verdict == "untested", rule["id"]
            else:
                assert report.verdict == "reliable", (rule["id"], report.reason_tr,
                                                      [r.to_dict() for r in report.results if not r.ok])


def test_hazir_strateji_onizlemesi_etkinlestirilebilir(svc: Services) -> None:
    preview = svc.rules.preview(svc.strategies.version("blog-makale", "1.0.0")["document"])
    assert preview["can_activate"] is True and preview["problems"] == []
    assert preview["counts"]["reliable"] >= 18 and preview["counts"]["unreliable"] == 0
    preview = svc.rules.preview(svc.strategies.version("genel-seo", "1.1.0")["document"])
    assert preview["can_activate"] is True and preview["problems"] == []
    assert preview["counts"]["unreliable"] == 0 and preview["counts"]["untested"] == 0


_GATE_YAML = """schema: pcc.strategy/v1
key: kapi
name: Kapı Denemesi
version: 1.0.0
rules:
  - id: KAP-001
    name: Title uzunluğu
    detector: {type: text_length, params: {source: title, pass: [30, 65]}}
    tests:
      - {kind: GOOD, html: "<title>Yeterince uzun bir başlık örneği burada</title>", expect: PASS}
      - {kind: BAD, html: "<title>Kısa</title>", expect: PASS}
  - id: KAP-002
    name: Testsiz kural
    detector: {type: element_exists, params: {selector: h1}}
"""


def test_basarisiz_test_etkinlestirmeyi_engeller(svc: Services, client: TestClient) -> None:
    svc.strategies.import_text(_GATE_YAML, "yaml")
    r = client.post("/api/strategies/kapi/versions/1.0.0/activate")
    assert r.status_code == 422
    body = r.json()
    assert "etkinleştirilemez" in body["detail"]
    assert body["problems"] == ["KAP-001 · BAD örneği #2: beklenen GEÇTİ, sonuç KALDI — Title çok kısa: 4 karakter "
                                "(önerilen 30–65)"]
    assert svc.strategies.version("kapi", "1.0.0")["status"] == "draft"
    preview = client.post("/api/strategies/kapi/versions/1.0.0/selftest").json()
    assert preview["can_activate"] is False and preview["counts"] == {"reliable": 0, "unreliable": 2, "untested": 0}


def test_etkinlestirme_guvenilirligi_kaydeder(svc: Services, client: TestClient) -> None:
    fixed = _GATE_YAML.replace('{kind: BAD, html: "<title>Kısa</title>", expect: PASS}',
                               '{kind: BAD, html: "<title>Kısa</title>", expect: FAIL}')
    svc.strategies.import_text(fixed, "yaml")
    assert client.post("/api/strategies/kapi/versions/1.0.0/activate").status_code == 200
    lib = {r["rule_key"]: r for r in client.get("/api/rules").json()}
    assert lib["KAP-001"]["reliability"] == "reliable" and lib["KAP-001"]["last_test"]["passed"] == 2
    assert lib["KAP-002"]["reliability"] == "unreliable"
    assert lib["KAP-002"]["last_test"]["reason_tr"].startswith("Test örneği yok")
    v = svc.strategies.version("kapi", "1.0.0")
    assert {r["id"]: r["reliability"] for r in v["rules"]} == {"KAP-001": "reliable", "KAP-002": "unreliable"}
    detail = client.get("/api/rules/KAP-001").json()
    assert detail["versions"][0]["used_in"][0]["key"] == "kapi"
    rid = detail["versions"][0]["id"]
    rerun = client.post(f"/api/rules/KAP-001/versions/{rid}/selftest").json()
    assert rerun["verdict"] == "reliable" and rerun["verdict_tr"] == "Güvenilir"
    assert svc.db.scalar("SELECT count(*) FROM rule_test_runs WHERE rule_key='KAP-001'") == 2
    health = {c["key"]: c for c in svc.health.report()["checks"]}
    assert health["rules"]["status"] == "warning" and "1 güvenilmez" in health["rules"]["detail_tr"]


def test_motor_surumu_degisince_testler_yeniden_calisir(svc: Services) -> None:
    fixed = _GATE_YAML.replace("expect: PASS}\n  - id: KAP-002", "expect: FAIL}\n  - id: KAP-002")
    svc.strategies.import_text(fixed, "yaml")
    svc.strategies.activate("kapi", "1.0.0")
    assert svc.rules.engine_upgrade()["rules_tested"] == 0  # bu motorla zaten test edildi
    with svc.db.tx() as c:
        c.execute("UPDATE rule_test_runs SET engine_version='0.9.0'")
    assert svc.rules.engine_upgrade()["rules_tested"] == 2
    assert svc.db.scalar("SELECT count(*) FROM rule_test_runs WHERE trigger='engine_upgrade'") == 2


def test_degistirilmemis_hazir_taslak_yerinde_guncellenir(svc: Services) -> None:
    # Faz 2 (0.2.0) kurulumunu taklit et: eski hazır içerik taslak olarak duruyor
    for key, version in _LATEST.items():
        svc.strategies.delete_draft(key, version)
    with svc.db.tx() as c:
        c.execute("DELETE FROM app_meta WHERE key='builtin_strategies_seeded'")
    old_blog = (FAZ2 / "blog-makale-1.0.0.yaml").read_text(encoding="utf-8")
    svc.strategies.import_text(old_blog, "yaml", actor="sistem", actor_type="system", builtin=True)
    edited = (FAZ2 / "genel-seo-1.0.0.yaml").read_text(encoding="utf-8").replace("İlk sürüm.", "Benim notum.")
    svc.strategies.import_text(edited, "yaml", actor="sistem", actor_type="system", builtin=True)
    svc.strategies.ensure_builtins()
    blog = svc.strategies.version("blog-makale", "1.0.0")
    assert blog["content_hash"] == digest(_builtin("blog-makale-1.0.0.yaml"))  # güncellendi
    seo = svc.strategies.version("genel-seo", "1.0.0")
    assert "Benim notum." in seo["source_text"]  # kullanıcı değiştirdiği için dokunulmadı
    # Kullanıcının düzenlediği taslak varken yeni hazır sürüm (1.1.0) eklenemez; sonraki açılışa kalır
    assert {v["version"] for v in svc.strategies.get("genel-seo")["versions"]} == {"1.0.0"}
    assert "genel-seo@1.1.0" not in json.loads(svc.db.scalar(
        "SELECT value FROM app_meta WHERE key='builtin_strategies_seeded'"))
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='strategy.builtin.refresh'") == 1


def test_v050_hazir_taslaklari_yerinde_guncellenir(svc: Services) -> None:
    # 0.5.0 kurulumunu taklit et: hiç değiştirilmemiş hazır taslaklar (sitemap ve hreflang kurallarının testi yoktu)
    old_hashes = {"blog-makale": "e12cf9cd6c7c7ccec68378289dba7b58e89c3e6b56801808ae7d38db73ce168f",
                  "genel-seo": "fa0bb3ebad3c121a68a540672dae91db2c5e38eaf487e7b5786bbcb3cde614b6"}
    for key in old_hashes:
        svc.strategies.delete_draft(key, _LATEST[key])
    with svc.db.tx() as c:
        c.execute("DELETE FROM app_meta WHERE key='builtin_strategies_seeded'")
    for key, h in old_hashes.items():
        text = (V050 / f"{key}-1.0.0.yaml").read_text(encoding="utf-8")
        assert digest(to_document(parse(text, "yaml"))) == h
        svc.strategies.import_text(text, "yaml", actor="sistem", actor_type="system", builtin=True)
        before = svc.rules.preview(svc.strategies.version(key, "1.0.0")["document"])
        assert before["counts"]["unreliable"] >= 1  # testsiz sitemap kuralı artık çalışıyor: güvenilmez
    svc.strategies.ensure_builtins()
    for key, latest in _LATEST.items():
        # değiştirilmemiş eski taslak önce 1.0.0 içeriğine, sonra en yeni hazır sürüme yükseltilir (Faz 53)
        v = svc.strategies.version(key, latest)
        assert v["status"] == "draft" and v["content_hash"] == digest(_builtin(f"{key}-{latest}.yaml"))
        preview = svc.rules.preview(v["document"])
        assert preview["can_activate"] is True and preview["counts"]["unreliable"] == 0
    assert {v["version"] for v in svc.strategies.get("genel-seo")["versions"]} == {"1.1.0"}
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='strategy.builtin.refresh'") == 3


def test_yeni_hazir_surum_aktif_stratejiye_taslak_olarak_eklenir(svc: Services) -> None:
    # Faz 53 öncesi kurulum: genel-seo 1.0.0 aktif, 1.1.0 hiç görülmemiş
    svc.strategies.delete_draft("genel-seo", "1.1.0")
    with svc.db.tx() as c:
        c.execute("DELETE FROM app_meta WHERE key='builtin_strategies_seeded'")
    svc.strategies.import_text((BUILTIN_DIR / "genel-seo-1.0.0.yaml").read_text(encoding="utf-8"), "yaml",
                               actor="sistem", actor_type="system", builtin=True)
    svc.strategies.activate("genel-seo", "1.0.0")
    assert svc.strategies.ensure_builtins() == ["genel-seo@1.1.0"]
    versions = {v["version"]: v["status"] for v in svc.strategies.get("genel-seo")["versions"]}
    assert versions == {"1.0.0": "active", "1.1.0": "draft"}  # etkinleştirmek kullanıcının kararı
    assert svc.strategies.ensure_builtins() == []
    svc.strategies.activate("genel-seo", "1.1.0")
    diff = svc.strategies.diff("genel-seo", "1.0.0", "1.1.0")
    assert "SEO-005" in json.dumps(diff, ensure_ascii=False)
    # Kullanıcı sildiyse (arşiv) yeni sürüm geri getirilmez
    with svc.db.tx() as c:
        c.execute("DELETE FROM app_meta WHERE key='builtin_strategies_seeded'")
        c.execute("UPDATE strategies SET archived_at='2026-01-01T00:00:00Z' WHERE key='blog-makale'")
    assert svc.strategies.ensure_builtins() == []


_LATEST = {"blog-makale": "1.0.0", "genel-seo": "1.1.0"}   # temiz kurulumda yüklenen hazır sürümler


# --- determinizm ve performans ----------------------------------------------------------------------
def _all_builtin_rules() -> list[dict]:
    return _builtin("blog-makale-1.0.0.yaml")["rules"] + _builtin("genel-seo-1.0.0.yaml")["rules"]


def _ctx(url: str) -> Context:
    return Context(page_url=url, slots=dict(DEFAULT_SLOTS), http=HttpInfo(200, url))


def test_sonuclar_deterministik_kural_sirasindan_bagimsiz() -> None:
    rules = _all_builtin_rules()
    for name in fixtures.names():
        url = fixtures.info(name)["url"]
        a = {r.rule_id: {k: v for k, v in r.to_dict().items() if k != "duration_ms"}
             for r in evaluate_rules(rules, Page(fixtures.load(name), url), _ctx(url))}
        shuffled = rules[:]
        random.Random(7).shuffle(shuffled)
        b = {r.rule_id: {k: v for k, v in r.to_dict().items() if k != "duration_ms"}
             for r in evaluate_rules(shuffled, Page(fixtures.load(name), url), _ctx(url))}
        assert json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def _variant(i: int) -> str:
    html = fixtures.load("blog-tam")
    return html.replace("Umre Vizesi Rehberi 2026</h1>", f"Umre Vizesi Rehberi 2026 — bölüm {i}</h1>").replace(
        "<p>Vizeniz onaylandıktan", f"<p>Not {i}: " + "ek açıklama metni " * (i % 40) + "Vizeniz onaylandıktan")


def test_performans_50_kural_200_sayfa() -> None:
    """Bitti tanımı: 50 kural × 2.000 sayfa < 2 dk. Test 1/10 ölçekte (< 12 sn) çalışır;
    tam ölçek bench/rules_bench.py ile ölçülür ve faz raporuna yazılır."""
    base = _all_builtin_rules()
    rules = base + [{**r, "id": f"{r['id'].split('-')[0]}X-{900 + i}"} for i, r in enumerate(base)][: 50 - len(base)]
    assert len(rules) == 50
    start = time.perf_counter()
    for i in range(200):
        url = f"https://ornek.com/blog/sayfa-{i}"
        evaluate_rules(rules, Page(_variant(i), url), _ctx(url))
    assert time.perf_counter() - start < 12.0


# --- metin, görsel, ağ ------------------------------------------------------------------------------
def test_metin_yardimcilari() -> None:
    assert tx.visible_len(tx.clean("دَلِيلُ العُمْرَةِ")) == 11
    assert tx.word_count("Umre'ye gidecekler Mekke'de kalır") == 4
    assert tx.tr_lower("IĞDIR İSTANBUL") == "ığdır istanbul"
    assert tx.parse_tr_date("Son güncelleme: 12 Mart 2026").date().isoformat() == "2026-03-12"
    assert tx.parse_datetime("2026-03-12")[1] is False and tx.parse_datetime("2026-03-12T10:00:00+03:00")[1] is True


def test_gorsel_boyutu_okunur() -> None:
    png = _PNG_1200X630
    gif = b"GIF89a" + struct.pack("<HH", 640, 480)
    assert imagesize.sniff(png) == ("png", 1200, 630)
    assert imagesize.sniff(gif) == ("gif", 640, 480)
    assert imagesize.sniff(b"rastgele") is None


def _mock_site(handler_log: list[str]) -> httpx2.Client:
    png = _PNG_1200X630

    def handler(req: httpx2.Request) -> httpx2.Response:
        handler_log.append(f"{req.method} {req.url}")
        url = str(req.url)
        if url == "https://ornek.com/blog/umre-vizesi-rehberi":
            return httpx2.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                                   content=fixtures.load("blog-tam").encode("utf-8"))
        if url == "https://ornek.com/eski-adres":
            return httpx2.Response(301, headers={"location": "/blog/umre-vizesi-rehberi"})
        if url == "https://ornek.com/gorseller/umre-vizesi-og.webp":
            if req.method == "HEAD":
                return httpx2.Response(405)
            return httpx2.Response(206, headers={"content-type": "image/png", "content-range": "bytes 0-30/48211"},
                                   content=png)
        if url == "https://korumali.com/":
            return httpx2.Response(503, headers={"server": "cloudflare", "content-type": "text/html"},
                                   content=b"<title>Just a moment...</title><div id='challenge-platform'></div>")
        return httpx2.Response(404)

    return httpx2.Client(transport=httpx2.MockTransport(handler))


def test_canli_getirici_head_405_sonra_range_get_ve_boyut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pcc.rules.fetch.is_private_host", lambda host: False)
    log: list[str] = []
    f = LiveFetcher(_mock_site(log))
    res = f.resource("https://ornek.com/gorseller/umre-vizesi-og.webp", want_image=True)
    assert (res.status, res.content_type, res.width, res.height, res.size) == (200, "image/png", 1200, 630, 48211)
    assert log == ["HEAD https://ornek.com/gorseller/umre-vizesi-og.webp",
                   "GET https://ornek.com/gorseller/umre-vizesi-og.webp"]
    page = f.page("https://ornek.com/eski-adres")
    assert page.status == 200 and page.final_url == "https://ornek.com/blog/umre-vizesi-rehberi"
    assert page.redirects == ((301, "https://ornek.com/blog/umre-vizesi-rehberi"),)


def test_icerikten_gelen_ozel_ag_adresi_engellenir() -> None:
    res = LiveFetcher(httpx2.Client()).resource("http://127.0.0.1:8787/api/ayarlar")
    assert res.error_kind == "blocked" and "özel/yerel ağ" in (res.error or "")


# --- Laboratuvar ----------------------------------------------------------------------------------
def test_laboratuvar_hazir_ornek_sayfa(client: TestClient) -> None:
    r = client.post("/api/rule-lab/run", json={"source": "fixture", "fixture": "blog-zayif",
                                                "strategy_key": "blog-makale", "network": False}).json()
    assert r["ok"] is True and r["counts"]["FAIL"] >= 15
    by = {x["rule"]: x for x in r["results"]}
    assert by["BLOG-011"]["status"] == "FAIL" and "<head> dışında" in by["BLOG-011"]["message"]
    assert by["BLOG-009"]["status_tr"] == "KALDI"
    assert r["page"]["title"] == "Umre" and r["page"]["word_count"] == 24


def test_laboratuvar_canli_adres_ve_cloudflare(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pcc.rules.fetch.is_private_host", lambda host: False)
    log: list[str] = []
    monkeypatch.setattr("pcc.rules.lab.http_client", lambda: _mock_site(log))
    r = client.post("/api/rule-lab/run", json={"source": "url", "url": "https://ornek.com/eski-adres",
                                                "strategy_key": "blog-makale"}).json()
    assert r["ok"] is True and r["fetch"]["redirects"] == [[301, "https://ornek.com/blog/umre-vizesi-rehberi"]]
    by = {x["rule"]: x for x in r["results"]}
    assert by["BLOG-009"]["status"] == "PASS" and "1200×630" in by["BLOG-009"]["message"]
    assert by["BLOG-011"]["status"] == "PASS"  # canonical = son adres ve sayfa 200 döndü
    blocked = client.post("/api/rule-lab/run", json={"source": "url", "url": "https://korumali.com/",
                                                      "strategy_key": "blog-makale"}).json()
    assert blocked["ok"] is False and "bot koruması" in blocked["error"]
    audit = client.get("/api/audit", params={"action": "rule_lab.fetch"}).json()
    items = audit["items"] if isinstance(audit, dict) else audit
    assert any("ornek.com/eski-adres" in a["summary_tr"] for a in items)


def test_laboratuvar_deneme_kurali_ve_proje_secicisi(client: TestClient, svc: Services) -> None:
    p = svc.projects.create({"name": "Deneme Sitesi", "hosts": ["ornek.com"]})
    svc.page_types.upsert(p["id"], "blog_article", name_tr="Blog makalesi",
                          match={"patterns": ["/blog/*"]}, slots={"main_content": ".kaynaklar"})
    rule = "id: LAB-001\nname: Kelime\ndetector: {type: word_count, params: {slot: main_content, min: 100}}\n"
    r = client.post("/api/rule-lab/run", json={"source": "fixture", "fixture": "blog-tam", "project_id": p["id"],
                                                "rule_text": rule, "network": False}).json()
    assert r["context"]["page_type"] == "blog_article"
    assert r["results"][0]["status"] == "FAIL" and "proje seçicisi" in r["results"][0]["evidence"][0]["scope"]
    bad_rule = "id: LAB-002\nname: Eksik parametre\ndetector: {type: word_count, params: {}}\n"
    bad = client.post("/api/rule-lab/run", json={"source": "html", "html": "<p>x</p>", "rule_text": bad_rule})
    assert bad.status_code == 422 and bad.json()["problems"] == ["kural.detector.params.min: zorunlu alan eksik"]
    short = client.post("/api/rule-lab/run", json={"source": "html", "html": "<p>x</p>",
                                                    "rule_text": bad_rule.replace("Eksik parametre", "X")})
    assert short.json()["problems"][0] == "kural.name: en az 2 karakter olmalı"


def test_motor_durumu_ve_katalog(client: TestClient) -> None:
    e = client.get("/api/rule-engine").json()
    assert e["suite"]["failed"] == 0 and e["engine_version"] == ENGINE_VERSION
    cat = {d["type"]: d for d in e["detectors"]}
    assert cat["text_length"]["executable"] and cat["text_length"]["params_schema"]["properties"]["pass"]
    for dtype in ("indexable", "in_sitemap", "http_header", "hreflang_valid", "image_props", "gsc_metric_threshold",
                  "robots_ai_access"):
        assert cat[dtype]["executable"] is True, dtype
    assert cat["project_script"]["executable"] is False and cat["project_script"]["phase"] == 14
    assert [d for d, x in cat.items() if not x["executable"]] == ["project_script"]
    assert {f["name"] for f in e["fixtures"]} == {"arapca-makale", "blog-tam", "blog-zayif"}
    # AI ayarı kapalıyken (varsayılan) dedektör "çalışıyor" gösterilmez; neden metni gelir.
    assert "Ayarlar'da kapalı" in cat["ai_judgement"]["disabled_tr"]
    assert cat["text_length"]["disabled_tr"] is None
    f = client.get("/api/rule-engine/fixtures/blog-tam").json()
    assert f["url"] == "https://ornek.com/blog/umre-vizesi-rehberi" and "<article>" in f["html"]


# --- AI değerlendirmesi (yerel Ollama taklidi) --------------------------------------------------------
def test_ai_degerlendirmesi_cogunluk_ve_onbellek(svc: Services) -> None:
    calls: list[dict] = []
    answers = iter(["PASS", "FAIL", "PASS"])

    def handler(req: httpx2.Request) -> httpx2.Response:
        body = json.loads(req.content)
        calls.append(body)
        content = json.dumps({"verdict": next(answers), "confidence": 0.8, "reasons": ["Giriş soruya cevap veriyor"]})
        return httpx2.Response(200, json={"message": {"role": "assistant", "content": content}})

    judge = AiJudge(client=httpx2.Client(transport=httpx2.MockTransport(handler)), endpoint="http://ollama.test",
                    model="deneme:1b", cache=AiCache(svc.db))
    params = params_for("ai_judgement", {"rubric": "Giriş arama niyetine cevap veriyor mu?", "samples": 3})
    page = Page(fixtures.load("blog-tam"), "https://ornek.com/blog/umre-vizesi-rehberi")
    ctx = _ctx(page.url)
    ctx.rule_key = "BLOG-013"
    out = judge.judge(page, params, ctx)
    assert out.status == "PASS" and out.measured["agreement"] == 0.67 and out.measured["cached"] is False
    assert len(calls) == 3 and calls[0]["options"] == {"temperature": 0, "seed": 42} and calls[0]["format"]["required"]
    again = judge.judge(page, params, ctx)
    assert again.status == "PASS" and again.measured["cached"] is True and len(calls) == 3


def test_ai_ayarlari_varsayilan_kapali(svc: Services) -> None:
    assert svc.settings.get("rules.ai.enabled") is False
    from pcc.settings import SettingsError
    with pytest.raises(SettingsError):
        svc.settings.update({"rules.ai.endpoint": "ollama:11434"})


def test_kutuphanede_olmayan_kural_taslak_stratejiyi_gosterir(svc: Services, client: TestClient) -> None:
    svc.strategies.import_text(_GATE_YAML, "yaml")
    assert client.get("/api/rules/KAP-001").status_code == 404
    assert client.get("/api/rules/KAP-001/drafts").json() == [{"key": "kapi", "name": "Kapı Denemesi",
                                                                "version": "1.0.0"}]
    assert client.get("/api/rules/YOK-001/drafts").json() == []
