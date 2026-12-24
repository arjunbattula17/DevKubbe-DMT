# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Strateji belgesi şeması (pcc.strategy/v1), Türkçe doğrulama hataları ve kanonik özet (hash).

Bir strateji belgesi YAML ya da JSON olarak yazılır; kurallar KODDA DEĞİL, bu belgededir.
Kuralların algılama mantığı dedektör kütüphanesindeki adlandırılmış dedektörlerle (DETECTORS) tanımlanır.
Dedektör parametreleri ikinci bir geçişte doğrulanır (pcc.rules.params); belgedeki 'params' sözlüğü olduğu gibi
saklanır, böylece belge özeti (hash) parametre şemalarından bağımsız kalır.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from pcc.i18n import error_message, error_path, tr_int

SCHEMA_ID = "pcc.strategy/v1"
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
SEMVER = re.compile(r"^(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")
DURATION = re.compile(r"^\d+[smhd]$")

SEVERITIES = ("critical", "high", "medium", "low", "info")
RISKS = ("A", "B", "C")
FIX_SCOPES = ("template", "content", "either")
CATEGORIES = ("general", "seo", "content", "geo", "media", "social", "performance", "ui", "security", "gsc",
              "indexing", "technical")
EXPECTATIONS = ("PASS", "FAIL", "WARN", "NOT_APPLICABLE", "SKIPPED")

# Dedektör kataloğu: ad → (Türkçe açıklama, çalışır hale geleceği faz)
DETECTORS: dict[str, tuple[str, int]] = {
    "element_exists": ("Belirtilen öğe sayfada var mı (CSS seçici ya da slot)", 3),
    "element_count": ("Öğe sayısı belirtilen aralıkta mı (ör. tek H1)", 3),
    "text_length": ("Metin uzunluğu aralıkta mı (title, meta description…)", 3),
    "attribute_coverage": ("Öğelerin yeterli oranı bir özniteliğe sahip mi (ör. görsellerde alt)", 3),
    "meta_present": ("Meta etiketi var ve dolu mu (og:*, twitter:*, robots…)", 3),
    "heading_structure": ("Başlık hiyerarşisi düzgün mü (seviye atlama yok, yeterli H2)", 3),
    "word_count": ("Ana içerik kelime sayısı yeterli mi", 3),
    "regex": ("Metin ya da HTML bir düzenli ifadeyle eşleşiyor mu", 3),
    "faq_detected": ("Görünür soru-cevap (SSS) bölümü var mı", 3),
    "schema_type_present": ("JSON-LD/microdata'da belirtilen şema tipi var mı (@graph dahil)", 3),
    "schema_field_present": ("Şema tipinde zorunlu alanlar ve tarih biçimleri doğru mu", 3),
    "url_resolves": ("Bağlantılı kaynak (ör. OG görseli) erişilebilir ve beklenen nitelikte mi", 3),
    "canonical_valid": ("Canonical mutlak, https, kendine işaret eden ve erişilebilir mi", 3),
    "internal_link_count": ("Ana içerikte yeterli iç bağlantı var mı", 3),
    "external_link_count": ("Ana içerikte dış kaynak bağlantıları var mı", 3),
    "indexable": ("Sayfa dizine eklenebilir mi (200, noindex yok, robots izinli)", 3),
    "in_sitemap": ("Sayfa sitemap'te var mı", 3),
    "http_header": ("HTTP yanıt başlığı beklenen değerde mi", 3),
    "hreflang_valid": ("hreflang bağlantıları karşılıklı ve tutarlı mı", 3),
    "freshness": ("Güncellenme tarihi belirtilen süreden yeni mi", 3),
    "image_props": ("Görsel biçimi, boyutu ve dosya boyutu uygun mu", 3),
    "gsc_metric_threshold": ("Search Console metriği eşiğin üstünde/altında mı", 3),
    "robots_ai_access": ("AI tarayıcılarının erişimi robots.txt'de nasıl", 3),
    "composite": ("Birden çok dedektörün VE/VEYA birleşimi", 3),
    "manual": ("İnsan kontrolü gerekir; işaretlenene kadar KONTROL EDİLMEDİ kalır", 3),
    "project_script": ("Onaylı, salt-okunur bir repo betiğinin sonucu (hash ile sabitlenir; izole klon gerekir)", 14),
    "ai_judgement": ("AI değerlendirmesi (deterministik değildir; kalibre edilene kadar otomasyona kapalı)", 3),
}


class StrategyValidationError(ValueError):
    def __init__(self, errors: list[dict[str, str]]) -> None:
        super().__init__("; ".join(f"{e['path']}: {e['message']}" for e in errors) or "Geçersiz strateji")
        self.errors = errors


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Detector(_Model):
    model_config = ConfigDict(extra="forbid")
    type: str
    params: dict[str, Any] = Field(default_factory=dict)
    on_fail: Literal["FAIL", "WARN"] | None = None

    @field_validator("type")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in DETECTORS:
            raise ValueError(f"bilinmeyen dedektör '{v}'")
        return v

    @model_validator(mode="after")
    def _composite(self) -> Detector:
        if self.type == "composite":
            parts = (self.params.get("all") or []) + (self.params.get("any") or [])
            if not parts:
                raise ValueError("composite dedektörü 'all' ya da 'any' altında en az bir dedektör içermeli")
            for p in parts:
                Detector.model_validate(p)
        return self


class TestCase(_Model):
    """Kural öz-testi. Girdi: 'html' (parça ya da tam sayfa), 'fixture' (PCC'nin hazır örnek sayfası) ya da
    'url' (canlı test — etkinleştirme kapısında çalıştırılmaz). 'mocks' ağ yanıtlarını taklit eder;
    'evidence' beklenen ölçümleri (ör. {length: 34}) belirtir. Bağlam: page_url, slots, now, http ve 'site'
    (tarayıcının kaydettiği site verisinin taklidi: robots, sitemap, images, gsc, peers — pcc.rules.sitedata)."""

    kind: Literal["GOOD", "BAD", "EDGE"]
    expect: Literal["PASS", "FAIL", "WARN", "NOT_APPLICABLE", "SKIPPED"]
    html: str | None = None
    fixture: str | None = None
    url: str | None = None
    mocks: dict[str, Any] = Field(default_factory=dict)
    evidence: dict[str, Any] = Field(default_factory=dict)
    note: str | None = None
    # Yeni alanlar varsayılan olarak None: kanonik belgeye girmezler, eski belgelerin özeti değişmez.
    page_url: str | None = Field(default=None, pattern=r"^https?://[^\s/]+")
    slots: dict[str, str] | None = None
    now: str | None = None
    http: dict[str, Any] | None = None
    site: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _input(self) -> TestCase:
        if not (self.html or self.fixture or self.url):
            raise ValueError("test için 'html', 'fixture' ya da 'url' verilmeli")
        if self.now is not None:
            try:
                datetime.fromisoformat(self.now)
            except ValueError as exc:
                raise ValueError(f"'now' ISO 8601 tarih olmalı: {self.now}") from exc
        if self.http is not None and not isinstance(self.http.get("status", 200), int):
            raise ValueError("'http.status' tam sayı olmalı")
        if self.http is not None and not isinstance(self.http.get("header_scope") or [], list):
            raise ValueError("'http.header_scope' başlık adı listesi olmalı")
        if self.site is not None:
            from pcc.rules.sitedata import from_case  # geç içe aktarma: şema motoru yüklemeden de kullanılır

            from_case(self.site)
        return self


class Verification(_Model):
    method: Literal["recheck", "manual", "gsc", "inspection"] = "recheck"
    after: Literal["deploy", "immediate"] = "deploy"
    retries: list[str] = Field(default_factory=list)

    @field_validator("retries")
    @classmethod
    def _durations(cls, v: list[str]) -> list[str]:
        for d in v:
            if not DURATION.match(d):
                raise ValueError(f"süre biçimi hatalı: '{d}' (ör. 5m, 2h, 14d)")
        return v


class Rule(_Model):
    id: str = Field(pattern=r"^[A-Z][A-Z0-9]*-\d{3,}$")
    version: str | None = Field(default=None, pattern=SEMVER.pattern)
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None
    category: Literal[CATEGORIES] = "seo"  # type: ignore[valid-type]
    severity: Literal[SEVERITIES] = "medium"  # type: ignore[valid-type]
    risk: Literal[RISKS] = "A"  # type: ignore[valid-type]
    enabled: bool = True
    required: bool = True
    fix_scope: Literal[FIX_SCOPES] = "either"  # type: ignore[valid-type]
    detector: Detector
    recommendation: str | None = None
    verification: Verification | None = None
    max_age: str | None = Field(default=None, pattern=DURATION.pattern)
    automation: Literal["allowed", "blocked"] | None = None
    calibration: dict[str, Any] | None = None
    depends_on: list[str] = Field(default_factory=list)
    note: str | None = None
    tests: list[TestCase] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ai_blocked(self) -> Rule:
        # AI değerlendirmesi deterministik değildir: açıkça izin verilmedikçe otomasyona kapalıdır.
        if self.detector.type == "ai_judgement" and self.automation is None:
            self.automation = "blocked"
        return self


class AppliesTo(_Model):
    page_types: list[str] = Field(default_factory=list)
    url_patterns: list[str] = Field(default_factory=list)

    @field_validator("page_types")
    @classmethod
    def _keys(cls, v: list[str]) -> list[str]:
        for k in v:
            if not re.match(r"^[a-z][a-z_]*$", k):
                raise ValueError(f"sayfa tipi anahtarı geçersiz: '{k}' (küçük harf ve _)")
        return v


class Defaults(_Model):
    max_age: str | None = Field(default=None, pattern=DURATION.pattern)
    verification: Verification | None = None


class Strategy(_Model):
    schema_: Literal["pcc.strategy/v1"] = Field(alias="schema")
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,59}$")
    name: str = Field(min_length=2, max_length=120)
    version: str = Field(pattern=SEMVER.pattern)
    description: str | None = None
    category: Literal[CATEGORIES] = "general"  # type: ignore[valid-type]
    applies_to: AppliesTo = Field(default_factory=AppliesTo)
    requires_slots: list[str] = Field(default_factory=list)
    defaults: Defaults | None = None
    changelog: str | None = None
    rules: list[Rule] = Field(min_length=1)

    model_config = ConfigDict(extra="forbid", populate_by_name=True, str_strip_whitespace=True)

    @field_validator("version", mode="before")
    @classmethod
    def _version_text(cls, v: Any) -> Any:
        # YAML 'version: 1.0' değerini sayı okur; metne çevrilir ki doğru Türkçe biçim mesajı görünsün.
        return str(v) if isinstance(v, int | float) and not isinstance(v, bool) else v

    @model_validator(mode="after")
    def _unique_rules(self) -> Strategy:
        seen: set[str] = set()
        for r in self.rules:
            if r.id in seen:
                raise ValueError(f"kural kimliği tekrar ediyor: {r.id}")
            seen.add(r.id)
        return self


# --- Türkçe hata çevirisi (genel tipler pcc.i18n'de; burada yalnızca desen ipuçları) ---------------
PATTERN_HINTS = {
    SEMVER.pattern: "sürüm 1.0.0 biçiminde olmalı",
    DURATION.pattern: "süre 5m, 2h, 14d biçiminde olmalı",
    r"^[A-Z][A-Z0-9]*-\d{3,}$": "kural kimliği BLOG-001 biçiminde olmalı",
    r"^[a-z0-9][a-z0-9-]{1,59}$": "anahtar küçük harf, rakam ve '-' içermeli (ör. blog-makale)",
}


def translate(exc: ValidationError) -> list[dict[str, str]]:
    return [{"path": error_path(e.get("loc", ())), "message": error_message(e, PATTERN_HINTS)}
            for e in exc.errors()]


# --- ayrıştırma ve kanonik biçim -------------------------------------------------------------------
# Boyut sınırları (hazır stratejiler ~15 KB, ~1.500 öğe, derinlik ~10). YAML takma ad patlaması
# ("billion laughs"), kendine başvuran (döngüsel) ya da aşırı derin bir belge çekirdeği kilitleyemesin.
MAX_TEXT_CHARS = 1_000_000
MAX_NODES = 50_000
MAX_DEPTH = 40


def _too_large(message: str) -> StrategyValidationError:
    return StrategyValidationError([{"path": "(belge)", "message": message}])


def _check_shape(data: Any) -> None:
    """Belgeyi açılmış hâliyle sayar: takma adlar aynı nesneyi paylaşsa da her kullanım ayrı sayılır."""
    stack: list[tuple[Any, int]] = [(data, 1)]
    count = 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > MAX_NODES:
            raise _too_large(f"belge çok büyük: en fazla {tr_int(MAX_NODES)} öğe olabilir "
                             "(YAML takma adları açılmış hâliyle sayılır)")
        if depth > MAX_DEPTH:
            raise _too_large(f"belge çok derin: en fazla {MAX_DEPTH} iç içe seviye olabilir")
        if isinstance(node, dict):
            count += len(node)
            stack.extend((v, depth + 1) for v in node.values())
        elif isinstance(node, list):
            stack.extend((v, depth + 1) for v in node)


def _check_yaml_depth(text: str) -> None:
    """libyaml'ın yapı kurma adımı özyinelemelidir: ~5.000 seviye iç içe 10 KB'lık bir metin süreci
    yakalanamayan bir yığın taşmasıyla düşürür (denendi). Olay akışı ise yinelemelidir; derinlik,
    yapı kurulmadan önce bu akışta ölçülür."""
    depth = 0
    for event in yaml.parse(text, Loader=_SAFE_LOADER):
        if isinstance(event, (yaml.SequenceStartEvent, yaml.MappingStartEvent)):
            depth += 1
            if depth > MAX_DEPTH:
                raise _too_large(f"belge çok derin: en fazla {MAX_DEPTH} iç içe seviye olabilir")
        elif isinstance(event, (yaml.SequenceEndEvent, yaml.MappingEndEvent)):
            depth -= 1


def load_text(text: str, fmt: str) -> Any:
    if fmt not in ("yaml", "json"):
        raise StrategyValidationError([{"path": "(belge)", "message": "biçim 'yaml' ya da 'json' olmalı"}])
    if len(text) > MAX_TEXT_CHARS:
        raise _too_large(f"belge çok büyük: en fazla {tr_int(MAX_TEXT_CHARS)} karakter olabilir")
    try:
        if fmt == "json":
            data = json.loads(text)
        else:
            _check_yaml_depth(text)
            # CSafeLoader / SafeLoader: yalnızca temel YAML tipleri; nesne oluşturma YOK (güvenli).
            data = yaml.load(text, Loader=_SAFE_LOADER)  # noqa: S506
    except StrategyValidationError:
        raise
    except RecursionError as exc:
        raise _too_large(f"belge çok derin: en fazla {MAX_DEPTH} iç içe seviye olabilir") from exc
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f"satır {mark.line + 1}, sütun {mark.column + 1}" if mark else "(belge)"
        problem = getattr(exc, "problem", exc)
        raise StrategyValidationError([{"path": where, "message": f"YAML okunamadı: {problem}"}]) from exc
    except json.JSONDecodeError as exc:
        raise StrategyValidationError([{"path": f"satır {exc.lineno}, sütun {exc.colno}",
                                        "message": f"JSON okunamadı: {exc.msg}"}]) from exc
    except ValueError as exc:  # binlerce basamaklı sayı, YAML'da olmayan tarih (2026-13-45)
        raise StrategyValidationError([{"path": "(belge)",
                                        "message": "belgede okunamayan bir sayı ya da tarih var"}]) from exc
    _check_shape(data)
    return data


def _detector_errors(spec: dict[str, Any], path: str, out: list[dict[str, str]]) -> None:
    """Dedektör parametrelerinin ikinci geçiş doğrulaması (composite alt dedektörleri dahil)."""
    from pcc.rules.params import validation_errors

    dtype = spec.get("type", "")
    params = spec.get("params") or {}
    for e in validation_errors(dtype, params):
        loc = tuple(e.get("loc", ()))
        sub = error_path(loc, root="")
        out.append({"path": f"{path}.params" + (("" if sub.startswith("[") else ".") + sub if sub else ""),
                    "message": error_message(e, PATTERN_HINTS)})
    if dtype == "composite":
        for key in ("all", "any"):
            for j, child in enumerate(params.get(key) or []):
                if isinstance(child, dict):
                    _detector_errors(child, f"{path}.params.{key}[{j}]", out)


def _rule_errors(rule: Rule, path: str, out: list[dict[str, str]]) -> None:
    from pcc.rules import fixtures

    _detector_errors(rule.detector.model_dump(), f"{path}.detector", out)
    known = fixtures.names()
    for j, t in enumerate(rule.tests):
        if t.fixture and t.fixture not in known:
            out.append({"path": f"{path}.tests[{j}].fixture",
                        "message": f"hazır örnek sayfa bulunamadı: '{t.fixture}' (mevcut: {', '.join(known)})"})


def parse(text: str, fmt: str) -> Strategy:
    data = load_text(text, fmt)
    if not isinstance(data, dict):
        raise StrategyValidationError([{"path": "(belge)", "message": "belge bir nesne (anahtar: değer) olmalı"}])
    try:
        model = Strategy.model_validate(data)
    except ValidationError as exc:
        raise StrategyValidationError(translate(exc)) from exc
    errors: list[dict[str, str]] = []
    for i, rule in enumerate(model.rules):
        _rule_errors(rule, f"rules[{i}]", errors)
    if errors:
        raise StrategyValidationError(errors)
    return model


def parse_rule(text: str, fmt: str) -> Rule:
    """Tek bir kural (Kural Laboratuvarı'nda deneme için): strateji belgesindeki kural maddesiyle aynı biçim."""
    data = load_text(text, fmt)
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict):
        raise StrategyValidationError([{"path": "(kural)", "message": "kural bir nesne (anahtar: değer) olmalı"}])
    try:
        rule = Rule.model_validate(data)
    except ValidationError as exc:
        raise StrategyValidationError([{"path": f"kural.{e['path']}" if e["path"] != "(belge)" else "kural",
                                        "message": e["message"]} for e in translate(exc)]) from exc
    errors: list[dict[str, str]] = []
    _rule_errors(rule, "kural", errors)
    if errors:
        raise StrategyValidationError(errors)
    return rule


def to_document(model: Strategy) -> dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(obj: Any) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def rule_hashes(rule: dict[str, Any]) -> tuple[str, str]:
    """(tanım özeti, mantık özeti). Mantık özeti yalnızca algılamayı etkileyen alanları içerir."""
    return digest(rule), digest({"detector": rule.get("detector"), "max_age": rule.get("max_age")})


def semver_tuple(v: str) -> tuple[int, int, int]:
    m = SEMVER.match(v)
    if not m:
        raise StrategyValidationError([{"path": "version", "message": "sürüm 1.0.0 biçiminde olmalı"}])
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def dump_yaml(doc: dict[str, Any]) -> str:
    return yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=110)
