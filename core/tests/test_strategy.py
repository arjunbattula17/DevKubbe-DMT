# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 2 — Strateji Motoru: doğrulama, kayıpsız içe/dışa aktarma, değiştirilemezlik, sürümleme,
kural kütüphanesi, fark, atamalar, sayfa tipleri ve API."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import legacy_migrations
from pcc.db.database import Database
from pcc.db.migrate import MIGRATIONS_DIR, migrate
from pcc.services import Services
from pcc.strategy.pagetypes import PageTypeError, matches, normalize_path
from pcc.strategy.schema import StrategyValidationError, digest, parse, to_document
from pcc.strategy.service import StrategyError

YAML_V1 = """# Deneme stratejisi — yorumlar korunmalı
schema: pcc.strategy/v1
key: deneme
name: Deneme Stratejisi
version: 1.0.0
category: seo
applies_to:
  page_types: [blog_article]
rules:
  - id: DEN-001
    name: Title mevcut
    severity: high
    risk: B
    detector: {type: text_length, params: {source: title, pass: [30, 65]}}
    tests:
      - {kind: GOOD, html: "<title>Yeterince uzun bir başlık örneği burada</title>", expect: PASS}
  - id: DEN-002
    name: Tek H1
    detector: {type: element_count, params: {selector: h1, equals: 1}}
"""


def _err_paths(exc: StrategyValidationError) -> dict[str, str]:
    return {e["path"]: e["message"] for e in exc.errors}


# --- hazır stratejiler ---------------------------------------------------------------------------
def test_hazir_stratejiler_taslak_olarak_bir_kez_yuklenir(svc: Services) -> None:
    by_key = {s["key"]: s for s in svc.strategies.list()}
    assert {"blog-makale", "genel-seo"} <= by_key.keys()
    blog = by_key["blog-makale"]
    assert blog["builtin"] == 1 and blog["draft_version"] == "1.0.0" and blog["active_version"] is None
    assert blog["rule_count"] == 20
    assert svc.strategies.ensure_builtins() == []  # ikinci kez eklenmez
    # Kullanıcı taslağı silerse hazır strateji geri getirilmez
    svc.strategies.delete_draft("genel-seo", "1.1.0")
    assert svc.strategies.ensure_builtins() == []
    assert "genel-seo" not in {s["key"] for s in svc.strategies.list()}


# --- doğrulama ------------------------------------------------------------------------------------
@pytest.mark.parametrize(("mutation", "path", "fragment"), [
    (lambda t: t.replace("key: deneme\n", ""), "key", "zorunlu alan eksik"),
    (lambda t: t.replace("version: 1.0.0", "version: 1.0"), "version", "1.0.0 biçiminde"),
    (lambda t: t.replace("id: DEN-002", "id: DEN-001"), "(belge)", "tekrar ediyor"),
    (lambda t: t.replace("type: element_count", "type: yok_boyle"), "rules[1].detector.type", "bilinmeyen dedektör"),
    (lambda t: t.replace("severity: high", "severity: cok-yuksek"), "rules[0].severity", "izin verilenler"),
    (lambda t: t.replace("id: DEN-001", "id: den-1"), "rules[0].id", "BLOG-001 biçiminde"),
    (lambda t: t.replace("risk: B", "riks: B"), "rules[0].riks", "bilinmeyen alan"),
])
def test_dogrulama_turkce_ve_konumlu_hata(mutation, path: str, fragment: str) -> None:
    with pytest.raises(StrategyValidationError) as exc:
        parse(mutation(YAML_V1), "yaml")
    paths = _err_paths(exc.value)
    assert path in paths, paths
    assert fragment in paths[path]


def test_yaml_soz_dizimi_hatasi_satir_sutun() -> None:
    with pytest.raises(StrategyValidationError) as exc:
        parse("schema: pcc.strategy/v1\nkey: [kapanmamis\n", "yaml")
    assert exc.value.errors[0]["path"].startswith("satır")
    assert "YAML okunamadı" in exc.value.errors[0]["message"]


# 9 seviye × 10 takma ad = 10⁹ öğeye açılır ("billion laughs"); metin yalnızca ~300 bayt.
_TAKMA_AD_PATLAMASI = "a: &a [x, x, x, x, x, x, x, x, x, x]\n" + "".join(
    f"{chr(98 + i)}: &{chr(98 + i)} [{', '.join(['*' + chr(97 + i)] * 10)}]\n" for i in range(8))


@pytest.mark.parametrize(("text", "fmt", "fragment"), [
    (_TAKMA_AD_PATLAMASI, "yaml", "çok büyük"),
    ("a: &a [*a]\n", "yaml", "çok derin"),                    # kendine başvuran (döngüsel) belge
    ("[" * 50_000 + "]" * 50_000, "yaml", "çok derin"),        # libyaml yapı kurarken süreci düşürürdü
    ("a:\n" + "".join(f"{' ' * (i + 1)}b{i}:\n" for i in range(60)), "yaml", "çok derin"),
    ("[" * 100_000 + "]" * 100_000, "json", "çok derin"),      # Python özyineleme sınırı
    ('{"a": ' * 60 + "1" + "}" * 60, "json", "çok derin"),
    ("x" * 1_000_001, "yaml", "çok büyük"),
], ids=["takma-ad-patlamasi", "dongusel", "yaml-akis-derin", "yaml-girinti-derin", "json-cok-derin",
        "json-derin", "metin-cok-uzun"])
def test_asiri_buyuk_ya_da_derin_belge_reddedilir(text: str, fmt: str, fragment: str) -> None:
    with pytest.raises(StrategyValidationError) as exc:
        parse(text, fmt)
    assert fragment in exc.value.errors[0]["message"], exc.value.errors


def test_hazir_stratejiler_boyut_sinirlarinin_cok_altinda() -> None:
    from pcc.strategy.schema import MAX_DEPTH, MAX_NODES, _check_shape, load_text
    from pcc.strategy.service import BUILTIN_DIR

    for path in BUILTIN_DIR.glob("*.yaml"):
        _check_shape(load_text(path.read_text(encoding="utf-8"), "yaml"))
    assert MAX_NODES >= 50_000 and MAX_DEPTH >= 40


def test_ai_degerlendirmesi_varsayilan_otomasyona_kapali() -> None:
    text = YAML_V1.replace("type: element_count, params: {selector: h1, equals: 1}",
                           "type: ai_judgement, params: {rubric: Giriş arama niyetine cevap veriyor mu?}")
    doc = to_document(parse(text, "yaml"))
    assert doc["rules"][1]["automation"] == "blocked"
    # Dedektör parametreleri de Türkçe ve konumlu doğrulanır (Faz 3)
    with pytest.raises(StrategyValidationError) as exc:
        parse(YAML_V1.replace("type: element_count, params: {selector: h1, equals: 1}",
                              "type: ai_judgement, params: {rubric: x}"), "yaml")
    assert _err_paths(exc.value) == {"rules[1].detector.params.rubric": "en az 10 karakter olmalı"}


# --- kayıpsız içe/dışa aktarma ----------------------------------------------------------------------
def test_ice_disa_aktarma_kayipsiz_gidis_donus(svc: Services) -> None:
    v = svc.strategies.import_text(YAML_V1, "yaml")
    original_hash = v["content_hash"]
    out_yaml = svc.strategies.export("deneme", "1.0.0", "yaml")
    assert out_yaml["text"] == YAML_V1, "özgün YAML (yorumlar dahil) aynen dönmeli"
    assert svc.strategies.validate_text(out_yaml["text"], "yaml")["content_hash"] == original_hash
    out_json = svc.strategies.export("deneme", "1.0.0", "json")
    assert svc.strategies.validate_text(out_json["text"], "json")["content_hash"] == original_hash
    # JSON'dan alınan bir sürümün YAML dışa aktarımı da aynı özeti verir
    svc.strategies.delete_draft("deneme", "1.0.0")
    svc.strategies.import_text(out_json["text"].replace('"deneme"', '"deneme-json"'), "json")
    y = svc.strategies.export("deneme-json", "1.0.0", "yaml")["text"]
    j = svc.strategies.export("deneme-json", "1.0.0", "json")["text"]
    hash_y = svc.strategies.validate_text(y, "yaml")["content_hash"]
    assert hash_y == svc.strategies.validate_text(j, "json")["content_hash"]


def test_hazir_strateji_gidis_donus(svc: Services) -> None:
    v = svc.strategies.version("blog-makale", "1.0.0")
    for fmt in ("yaml", "json"):
        text = svc.strategies.export("blog-makale", "1.0.0", fmt)["text"]
        assert digest(to_document(parse(text, fmt))) == v["content_hash"]


# --- değiştirilemezlik ve sürümleme -----------------------------------------------------------------
def test_aktif_surum_degistirilemez_servis_ve_veritabani(svc: Services) -> None:
    svc.strategies.import_text(YAML_V1, "yaml")
    svc.strategies.activate("deneme", "1.0.0")
    with pytest.raises(StrategyError, match="Yalnızca taslak"):
        svc.strategies.update_draft("deneme", "1.0.0", YAML_V1.replace("Title mevcut", "Değişti"), "yaml")
    with pytest.raises(StrategyError, match="Yalnızca taslak"):
        svc.strategies.delete_draft("deneme", "1.0.0")
    # Kod hatası olsa bile veritabanı reddeder (tetikleyiciler)
    conn = svc.db.conn()
    with pytest.raises(sqlite3.IntegrityError, match="değiştirilemez"):
        conn.execute("UPDATE strategy_versions SET document_json='{}' WHERE version='1.0.0'")
    with pytest.raises(sqlite3.IntegrityError, match="silinemez"):
        conn.execute("DELETE FROM strategy_versions WHERE version='1.0.0' AND status='active'")
    with pytest.raises(sqlite3.IntegrityError, match="taslak → aktif → emekli"):
        conn.execute("UPDATE strategy_versions SET status='draft' WHERE status='active'")


def test_yeni_surum_tek_aktif_ve_surum_kurallari(svc: Services) -> None:
    svc.strategies.import_text(YAML_V1, "yaml")
    svc.strategies.activate("deneme", "1.0.0")
    v11 = svc.strategies.new_version("deneme", "1.0.0", "1.1.0")
    assert v11["status"] == "draft"
    assert svc.strategies.export("deneme", "1.1.0", "yaml")["text"].startswith("# Deneme stratejisi")  # yorum korunur
    with pytest.raises(StrategyError, match="zaten bir taslağı"):
        svc.strategies.new_version("deneme", "1.0.0", "1.2.0")
    svc.strategies.activate("deneme", "1.1.0")
    versions = {v["version"]: v["status"] for v in svc.strategies.get("deneme")["versions"]}
    assert versions == {"1.1.0": "active", "1.0.0": "retired"}
    with pytest.raises(StrategyError, match="büyük olmalı"):
        svc.strategies.import_text(YAML_V1.replace("version: 1.0.0", "version: 1.0.5"), "yaml")
    with pytest.raises(StrategyError, match="zaten var"):
        svc.strategies.import_text(YAML_V1.replace("version: 1.0.0", "version: 1.1.0"), "yaml")
    actions = [a["action"] for a in svc.audit.list(limit=50)]
    assert actions.count("strategy.activate") == 2 and "strategy.import" in actions


def test_taslak_duzenleme_anahtar_ve_surum_sabit(svc: Services) -> None:
    svc.strategies.import_text(YAML_V1, "yaml")
    with pytest.raises(StrategyError, match="aynı kalmalı"):
        svc.strategies.update_draft("deneme", "1.0.0", YAML_V1.replace("version: 1.0.0", "version: 2.0.0"), "yaml")
    v = svc.strategies.update_draft("deneme", "1.0.0", YAML_V1.replace("Title mevcut", "Title var mı"), "yaml")
    assert v["document"]["rules"][0]["name"] == "Title var mı"


# --- kural kütüphanesi ve fark -------------------------------------------------------------------------
def test_kural_kimligi_korunur_degisen_kural_yeni_surum(svc: Services) -> None:
    svc.strategies.import_text(YAML_V1, "yaml")
    svc.strategies.activate("deneme", "1.0.0")
    lib1 = {(r["rule_key"], r["rule_version_id"]) for r in svc.strategies.rules_library()}
    assert {k for k, _ in lib1} >= {"DEN-001", "DEN-002"}
    new_rule = "  - id: DEN-003\n    name: Yeni kural\n    detector: {type: word_count, params: {min: 300}}\n"
    text2 = YAML_V1.replace("version: 1.0.0", "version: 1.1.0").replace("equals: 1", "equals: 2") \
        .replace("  - id: DEN-002", new_rule + "  - id: DEN-002")
    svc.strategies.import_text(text2, "yaml")
    d = svc.strategies.diff("deneme", "1.0.0", "1.1.0")
    assert [r["id"] for r in d["added"]] == ["DEN-003"] and d["removed"] == []
    assert [c["id"] for c in d["changed"]] == ["DEN-002"] and d["changed"][0]["logic_changed"] is True
    assert d["unchanged"] == 1
    svc.strategies.activate("deneme", "1.1.0")
    lib = svc.strategies.rules_library()
    den001 = [r for r in lib if r["rule_key"] == "DEN-001"]
    den002 = [r for r in lib if r["rule_key"] == "DEN-002"]
    assert len(den001) == 1, "değişmeyen kural aynı kural sürümünü kullanır"
    assert len(den002) == 2, "mantığı değişen kural yeni kural sürümü alır"
    assert any("deneme@1.1.0:active" in r["used_in"] for r in den001)


# --- atamalar ---------------------------------------------------------------------------------------
def test_atamalar_ve_projeye_uygulanan_surum(svc: Services) -> None:
    p = svc.projects.create({"name": "Örnek Site", "primary_domain": "ornek.com"})
    svc.strategies.import_text(YAML_V1, "yaml")
    with pytest.raises(StrategyError, match="Taslak sürüme sabitlenemez"):
        svc.strategies.add_assignment("deneme", project_id=p["id"], pinned_version="1.0.0")
    a = svc.strategies.add_assignment("deneme", project_id=None, page_type_key="blog_article", schedule="daily")
    assert a["project_name"] is None and a["schedule"] == "daily"
    applied = svc.strategies.applicable(p["id"])
    assert applied[0]["resolved_version"] is None, "aktif sürüm yokken hiçbir sürüm uygulanmaz"
    svc.strategies.activate("deneme", "1.0.0")
    assert svc.strategies.applicable(p["id"])[0]["resolved_version"] == "1.0.0"
    svc.strategies.update_assignment(a["id"], enabled=False)
    assert svc.strategies.applicable(p["id"]) == []
    assert svc.strategies.remove_assignment(a["id"]) == {"removed": True}
    with pytest.raises(StrategyError, match="'/' ile başlamalı"):
        svc.strategies.add_assignment("deneme", project_id=p["id"], url_pattern="blog/*")


# --- sayfa tipleri ------------------------------------------------------------------------------------
@pytest.mark.parametrize(("url", "expected"), [
    ("https://www.ornek.com/", "home"),
    ("/blog", "blog_index"),
    ("/blog/", "blog_index"),
    ("/blog/umre-vizesi", "blog_article"),
    ("/blog/umre-vizesi/?utm=x", "blog_article"),
    ("/en/blog/umrah-visa", "blog_article"),
    ("/blog/kategori/umre", "other"),
    ("/blog/sayfa/2", "blog_index"),
    ("/oteller/mekke", "other"),
])
def test_varsayilan_sayfa_tipleri_siniflandirma(svc: Services, url: str, expected: str) -> None:
    p = svc.projects.create({"name": "Sınıflandırma", "primary_domain": "ornek.com"})
    assert svc.page_types.classify(p["id"], url)["key"] == expected


def test_ozel_sayfa_tipi_ve_slotlar(svc: Services) -> None:
    p = svc.projects.create({"name": "Oteller", "primary_domain": "otel.com"})
    svc.page_types.upsert(p["id"], "hotel", name_tr="Otel", match={"patterns": ["/oteller/*"]},
                          slots={"main_content": ".otel-detay"}, priority=25)
    r = svc.page_types.classify(p["id"], "/oteller/mekke-ornek-otel")
    assert r["key"] == "hotel" and r["slots"]["main_content"] == ".otel-detay" and r["slots"]["title"] == "h1"
    with pytest.raises(PageTypeError, match="'/' ile başlamalı"):
        svc.page_types.upsert(p["id"], "x", name_tr="X", match={"patterns": ["oteller/*"]})
    with pytest.raises(PageTypeError, match="kaldırılamaz"):
        svc.page_types.remove(p["id"], "other")


def test_desen_sozdizimi() -> None:
    assert matches({"patterns": ["/blog/**"]}, "/blog/a/b/c")
    assert not matches({"patterns": ["/blog/*"]}, "/blog/a/b")
    assert matches({"patterns": ["/**"]}, "/")
    assert normalize_path("https://x.com/a/b/?q=1#h") == "/a/b"


@legacy_migrations
def test_migration_mevcut_projelere_sayfa_tipi_ekler(tmp_path: Path) -> None:
    only_first = tmp_path / "m1"
    only_first.mkdir()
    (only_first / "0001_temel.sql").write_bytes((MIGRATIONS_DIR / "0001_temel.sql").read_bytes())
    db = Database(tmp_path / "x.db")
    db.init()
    migrate(db, tmp_path / "yedek", only_first)
    with db.tx() as c:
        c.execute("INSERT INTO projects(slug, name, created_at, updated_at) VALUES ('eski', 'Eski', 'x', 'x')")
    migrate(db, tmp_path / "yedek")  # 0002 uygulanır
    keys = {r["key"] for r in db.query("SELECT key FROM page_types WHERE project_id=1")}
    assert keys == {"home", "blog_index", "blog_article", "other"}


# --- API -------------------------------------------------------------------------------------------
def test_api_strateji_akisi(client: TestClient) -> None:
    keys = {s["key"] for s in client.get("/api/strategies").json()}
    assert {"blog-makale", "genel-seo"} <= keys
    bad = client.post("/api/strategies/validate", json={"text": "schema: pcc.strategy/v1\n", "format": "yaml"}).json()
    assert bad["ok"] is False and any(e["path"] == "key" for e in bad["errors"])
    assert client.post("/api/strategies/import", json={"text": YAML_V1, "format": "yaml"}).status_code == 201
    r = client.put("/api/strategies/deneme/versions/1.0.0",
                   json={"text": YAML_V1.replace("type: element_count", "type: yok"), "format": "yaml"})
    assert r.status_code == 422 and "rules[1].detector.type" in r.json()["problems"][0]
    assert client.post("/api/strategies/deneme/versions/1.0.0/activate").status_code == 200
    r = client.put("/api/strategies/deneme/versions/1.0.0", json={"text": YAML_V1, "format": "yaml"})
    assert r.status_code == 400 and "değiştirilemez" in r.json()["detail"]
    exp = client.get("/api/strategies/deneme/export", params={"version": "1.0.0", "format": "yaml"}).json()
    assert exp["filename"] == "deneme-1.0.0.yaml" and exp["text"] == YAML_V1
    assert client.get("/api/strategies/yok").status_code == 404
    cat = client.get("/api/strategy-catalog").json()
    assert any(d["type"] == "faq_detected" and d["phase"] == 3 for d in cat["detectors"])
    hits = client.get("/api/search", params={"q": "BLOG-006"}).json()
    assert any(h["entity_type"] == "strategy" for h in hits)


def test_api_istek_hatalari_turkce(client: TestClient) -> None:
    def problems(**kwargs) -> list[str]:
        r = client.post("/api/strategies/validate", **kwargs)
        assert r.status_code == 422 and r.json()["detail"] == "Geçersiz istek"
        return r.json()["problems"]

    assert problems(json={"text": "x" * 500_001}) == ["text: en fazla 500.000 karakter olmalı"]
    assert problems(json={"text": "a: 1", "format": "xml"}) == [
        "format: geçersiz değer 'xml'; izin verilenler: 'yaml' ya da 'json'"]
    assert problems(json={}) == ["text: zorunlu alan eksik"]
    assert problems(content=b"{bozuk", headers={"Content-Type": "application/json"}) == [
        "(istek): istek gövdesi geçerli JSON değil"]
