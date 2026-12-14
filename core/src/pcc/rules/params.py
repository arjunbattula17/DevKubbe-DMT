# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Dedektör parametre şemaları.

Strateji belgesindeki 'params' sözlüğü olduğu gibi saklanır (belge özeti değişmez); bu modeller yalnızca
doğrulama (Türkçe, konumlu hata) ve motorun çalışma zamanı için kullanılır. Yeni alanlar her zaman varsayılan
değerlidir: eski belgelerdeki parametreler (ör. Faz 2 hazır stratejileri) geçerli kalmalıdır.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Literal

import regex
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from pcc.rules.page import SelectorError, check_selector

OnMissing = Literal["FAIL", "WARN", "NOT_APPLICABLE", "SKIPPED"]
SLOT_NAME = re.compile(r"^[a-z][a-z_]*$")
DURATION = re.compile(r"^\d+[smhd]$")
_ATTR = re.compile(r"^[a-zA-Z_:][-a-zA-Z0-9_:.]*$")

# Kaynak adları (text_length, url_resolves, regex için). Ayrıca: 'og:*', 'twitter:*', 'meta:<ad>', 'slot:<ad>',
# 'css-seçici' (metin) ve 'css-seçici@öznitelik'.
NAMED_SOURCES: dict[str, str] = {
    "title": "Title",
    "meta_description": "Meta description",
    "h1": "H1",
    "canonical": "Canonical",
    "html_lang": "<html lang>",
    "html_tag": "<html> etiketi",
    "html": "HTML kaynağı",
    "text": "Görünür metin",
}


def split_source(value: str) -> tuple[str, str | None]:
    """'meta[property="og:image"]@content' → ('meta[property="og:image"]', 'content'); köşeli parantez ve tırnak
    içindeki '@' bölmez."""
    depth, quote, at = 0, None, -1
    for i, ch in enumerate(value):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == "@" and depth == 0:
            at = i
    if at > 0 and _ATTR.match(value[at + 1:]):
        return value[:at].strip(), value[at + 1:]
    return value.strip(), None


def check_source(value: str) -> str:
    v = value.strip()
    if not v:
        raise ValueError("kaynak boş olamaz")
    if v in NAMED_SOURCES or v.startswith(("og:", "twitter:", "meta:")):
        return v
    if v.startswith("slot:"):
        if not SLOT_NAME.match(v[5:]):
            raise ValueError(f"slot adı geçersiz: '{v[5:]}' (küçük harf ve _)")
        return v
    selector, _ = split_source(v)
    try:
        check_selector(selector)
    except SelectorError as exc:
        raise ValueError(f"kaynak ne bilinen bir ad ne de geçerli bir CSS seçicisi: {exc}") from exc
    return v


def _selector(v: str | None) -> str | None:
    if v is not None:
        try:
            check_selector(v)
        except SelectorError as exc:
            raise ValueError(str(exc)) from exc
    return v


def _slot(v: str | None) -> str | None:
    if v is not None and not SLOT_NAME.match(v):
        raise ValueError(f"slot adı geçersiz: '{v}' (küçük harf ve _, ör. main_content)")
    return v


def _pattern(v: str) -> str:
    try:
        regex.compile(v)
    except regex.error as exc:
        raise ValueError(f"düzenli ifade geçersiz: {exc}") from exc
    return v


class P(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)


class _Target(P):
    selector: str | None = None
    slot: str | None = None
    exclude_hidden: bool = True

    @field_validator("selector")
    @classmethod
    def _v_selector(cls, v: Any) -> Any:
        return _selector(v)

    @field_validator("slot")
    @classmethod
    def _v_slot(cls, v: Any) -> Any:
        return _slot(v)

    @model_validator(mode="after")
    def _one(self) -> _Target:
        if bool(self.selector) == bool(self.slot):
            raise ValueError("'selector' ya da 'slot' alanlarından tam olarak biri verilmeli")
        return self


class ElementExistsParams(_Target):
    min: int = Field(1, ge=1)


class ElementCountParams(_Target):
    equals: int | None = Field(None, ge=0)
    min: int | None = Field(None, ge=0)
    max: int | None = Field(None, ge=0)

    @model_validator(mode="after")
    def _bounds(self) -> ElementCountParams:
        if self.equals is None and self.min is None and self.max is None:
            raise ValueError("'equals', 'min' ya da 'max' sınırlarından en az biri verilmeli")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("'min' değeri 'max' değerinden büyük olamaz")
        return self


class TextLengthParams(P):
    source: str
    unit: Literal["chars", "words"] = "chars"
    pass_: tuple[int, int] = Field(alias="pass")
    warn: tuple[int, int] | None = None
    on_missing: OnMissing = "FAIL"

    @field_validator("source")
    @classmethod
    def _v_source(cls, v: Any) -> Any:
        return check_source(v)

    @model_validator(mode="after")
    def _ranges(self) -> TextLengthParams:
        lo, hi = self.pass_
        if lo > hi:
            raise ValueError("'pass' aralığında alt sınır üst sınırdan büyük olamaz")
        if self.warn is not None and not (self.warn[0] <= lo and hi <= self.warn[1]):
            raise ValueError("'warn' aralığı 'pass' aralığını kapsamalı (ör. pass [30, 65], warn [20, 75])")
        return self


class AttributeCoverageParams(P):
    selector: str = "img"
    attribute: str = "alt"
    slot: str | None = None
    min_ratio: float = Field(0.9, ge=0, le=1)
    min_length: int = Field(1, ge=0)
    reject: list[str] = Field(default_factory=list)
    allow_decorative: bool = True

    @field_validator("selector")
    @classmethod
    def _v_selector(cls, v: Any) -> Any:
        return _selector(v)

    @field_validator("slot")
    @classmethod
    def _v_slot(cls, v: Any) -> Any:
        return _slot(v)

    @field_validator("attribute")
    @classmethod
    def _attr(cls, v: str) -> str:
        if not _ATTR.match(v):
            raise ValueError(f"öznitelik adı geçersiz: '{v}'")
        return v


class MetaPresentParams(P):
    name: str | None = None
    property: str | None = None
    http_equiv: str | None = None
    contains: str | None = None
    pattern: str | None = None
    min_length: int | None = Field(None, ge=0)
    max_length: int | None = Field(None, ge=1)
    allow_body: bool = False

    @field_validator("pattern")
    @classmethod
    def _pat(cls, v: str | None) -> str | None:
        return _pattern(v) if v is not None else v

    @model_validator(mode="after")
    def _one(self) -> MetaPresentParams:
        if sum(1 for x in (self.name, self.property, self.http_equiv) if x) != 1:
            raise ValueError("'name', 'property' ya da 'http_equiv' alanlarından tam olarak biri verilmeli")
        return self


class HeadingStructureParams(P):
    slot: str | None = None
    no_skipped_levels: bool = True
    min_h2: int = Field(0, ge=0)
    max_h1: int | None = Field(None, ge=0)
    require_h1: bool = False
    no_empty: bool = True

    @field_validator("slot")
    @classmethod
    def _v_slot(cls, v: Any) -> Any:
        return _slot(v)


class WordCountParams(P):
    slot: str | None = "main_content"
    min: int = Field(ge=0)
    warn_below: int | None = Field(None, ge=0)
    max: int | None = Field(None, ge=1)

    @field_validator("slot")
    @classmethod
    def _v_slot(cls, v: Any) -> Any:
        return _slot(v)

    @model_validator(mode="after")
    def _order(self) -> WordCountParams:
        if self.warn_below is not None and self.warn_below < self.min:
            raise ValueError("'warn_below' değeri 'min' değerinden küçük olamaz")
        return self


class RegexParams(P):
    target: str = "html"
    pattern: str
    must_match: bool = True
    min_count: int = Field(1, ge=1)
    timeout_ms: int = Field(250, ge=10, le=5000)

    @field_validator("target")
    @classmethod
    def _v_target(cls, v: Any) -> Any:
        return check_source(v)

    @field_validator("pattern")
    @classmethod
    def _v_pattern(cls, v: Any) -> Any:
        return _pattern(v)


class FaqDetectedParams(P):
    slot: str | None = "main_content"
    min_pairs: int = Field(3, ge=1, le=100)
    headings: list[str] = Field(default_factory=list)
    min_answer_chars: int = Field(20, ge=1)

    @field_validator("slot")
    @classmethod
    def _v_slot(cls, v: Any) -> Any:
        return _slot(v)

    @field_validator("headings")
    @classmethod
    def _pats(cls, v: list[str]) -> list[str]:
        for p in v:
            _pattern(p)
        return v


_TYPE_NAME = re.compile(r"^(\*|[A-Za-z][A-Za-z0-9]*)$")


def _type_names(v: list[str]) -> list[str]:
    for t in v:
        if not _TYPE_NAME.match(t):
            raise ValueError(f"şema tipi adı geçersiz: '{t}' (ör. Article, FAQPage ya da *)")
    return v


class SchemaTypePresentParams(P):
    types: list[str] = Field(min_length=1)
    mode: Literal["any", "all"] = "any"
    must_match_visible: bool = False
    require_valid_json: bool = False
    sources: list[Literal["jsonld", "microdata"]] = Field(default_factory=lambda: ["jsonld", "microdata"])

    @field_validator("types")
    @classmethod
    def _v_types(cls, v: list[str]) -> list[str]:
        return _type_names(v)


_FIELD_PATH = re.compile(r"^[A-Za-z@][\w@]*(\.[A-Za-z@][\w@]*)*$")


class FieldCheck(P):
    iso8601: list[str] | None = None
    iso8601_tz: list[str] | None = None
    order: list[str] | None = Field(None, min_length=2)
    non_empty: list[str] | None = None
    on_fail: Literal["FAIL", "WARN"] | None = None

    @model_validator(mode="after")
    def _one(self) -> FieldCheck:
        given = [k for k in ("iso8601", "iso8601_tz", "order", "non_empty") if getattr(self, k) is not None]
        if len(given) != 1:
            raise ValueError("her kontrol tam olarak bir tür içermeli: iso8601, iso8601_tz, order ya da non_empty")
        return self

    @property
    def kind(self) -> str:
        return next(k for k in ("iso8601", "iso8601_tz", "order", "non_empty") if getattr(self, k) is not None)

    @property
    def fields(self) -> list[str]:
        return list(getattr(self, self.kind))


class SchemaFieldPresentParams(P):
    types: list[str] = Field(min_length=1)
    fields: list[str] = Field(min_length=1)
    checks: list[FieldCheck] = Field(default_factory=list)

    @field_validator("types")
    @classmethod
    def _v_types(cls, v: Any) -> Any:
        return _type_names(v)

    @field_validator("fields")
    @classmethod
    def _paths(cls, v: list[str]) -> list[str]:
        for f in v:
            if not _FIELD_PATH.match(f):
                raise ValueError(f"alan yolu geçersiz: '{f}' (ör. author.name)")
        return v


class ExpectSpec(P):
    status: int = Field(200, ge=100, le=599)
    content_type: str | None = None


class ImageSpec(P):
    min_width: int | None = Field(None, ge=1)
    min_height: int | None = Field(None, ge=1)
    max_bytes: int | None = Field(None, ge=1)


class UrlResolvesParams(P):
    source: str
    absolute_https: bool = False
    expect: ExpectSpec = Field(default_factory=ExpectSpec)
    image: ImageSpec | None = None
    on_redirect: Literal["PASS", "WARN", "FAIL"] = "PASS"
    on_missing: OnMissing = "FAIL"

    @field_validator("source")
    @classmethod
    def _v_source(cls, v: Any) -> Any:
        return check_source(v)


class CanonicalValidParams(P):
    absolute: bool = True
    https: bool = True
    self_referencing: bool = True
    resolves: bool = False
    single: bool = True
    in_head: bool = True
    ignore_params: list[str] = Field(default_factory=lambda: ["utm_*", "gclid", "fbclid", "yclid", "msclkid"])


class LinkCountParams(P):
    slot: str | None = "main_content"
    min: int = Field(1, ge=0)
    warn_below: int | None = Field(None, ge=0)
    max: int | None = Field(None, ge=1)
    distinct: bool = True
    rel_ignore: list[str] = Field(default_factory=list)

    @field_validator("slot")
    @classmethod
    def _v_slot(cls, v: Any) -> Any:
        return _slot(v)


class FreshnessParams(P):
    source: Literal["dateModified", "datePublished", "any"] = "dateModified"
    warn_after_days: int | None = Field(None, ge=1)
    fail_after_days: int | None = Field(None, ge=1)
    on_missing: OnMissing = "WARN"

    @model_validator(mode="after")
    def _thresholds(self) -> FreshnessParams:
        if self.warn_after_days is None and self.fail_after_days is None:
            raise ValueError("'warn_after_days' ya da 'fail_after_days' verilmeli")
        if self.warn_after_days and self.fail_after_days and self.warn_after_days >= self.fail_after_days:
            raise ValueError("'warn_after_days' değeri 'fail_after_days' değerinden küçük olmalı")
        return self


_AGENT = re.compile(r"^[A-Za-z0-9_\-]+$")                    # robots.txt ürün adı (Googlebot, GPTBot)
_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~\-]+$")
IMAGE_FORMATS = ("jpeg", "png", "gif", "webp", "avif", "svg", "bmp", "ico", "heic")
_FORMAT_ALIASES = {"jpg": "jpeg", "svg+xml": "svg", "x-icon": "ico", "vnd.microsoft.icon": "ico", "heif": "heic"}


def image_format(value: str | None) -> str | None:
    """Biçim adını tek biçime indirger: 'JPG', 'image/jpeg' → 'jpeg'; 'image/svg+xml' → 'svg'."""
    if not value:
        return None
    v = value.strip().lower().split(";")[0]
    v = v.split("/", 1)[1] if "/" in v else v
    return _FORMAT_ALIASES.get(v, v) or None


def _agent(v: str) -> str:
    if not _AGENT.match(v):
        raise ValueError(f"tarayıcı adı geçersiz: '{v}' (ör. Googlebot, GPTBot)")
    return v


class IndexableParams(P):
    require_status: int = Field(200, ge=100, le=599)
    deny_noindex: bool = True
    respect_robots: bool = True
    user_agent: str = "Googlebot"
    # Faz 53: noindex olup sitemap'te OLMAYAN sayfa kasıtlı kapatılmış sayılır → UYARI, bulgu önemi "info".
    # Sitemap'teki noindex sayfa çelişkidir (KALDI, kuralın önemi); sitemap verisi yoksa eski davranış (KALDI).
    intentional_noindex: bool = False

    @field_validator("user_agent")
    @classmethod
    def _v_agent(cls, v: str) -> str:
        return _agent(v)


class InSitemapParams(P):
    only_indexable: bool = True          # noindex ya da başka adrese canonical veren sayfada UYGULANAMAZ


class HttpHeaderParams(P):
    name: str
    present: bool = True                 # False → başlık OLMAMALI
    equals: str | None = None
    contains: str | None = None
    pattern: str | None = None
    case_sensitive: bool = False
    on_missing: OnMissing = "FAIL"

    @field_validator("name")
    @classmethod
    def _v_name(cls, v: str) -> str:
        if not _HEADER_NAME.match(v):
            raise ValueError(f"başlık adı geçersiz: '{v}' (ör. X-Robots-Tag)")
        return v

    @field_validator("pattern")
    @classmethod
    def _v_pattern(cls, v: str | None) -> str | None:
        return _pattern(v) if v is not None else v

    @model_validator(mode="after")
    def _absent(self) -> HttpHeaderParams:
        if not self.present and (self.equals is not None or self.contains is not None or self.pattern is not None):
            raise ValueError("'present: false' iken 'equals', 'contains' ya da 'pattern' verilemez")
        return self


class HreflangValidParams(P):
    reciprocal: bool = True              # alternatif sayfalar bu sayfaya geri bağlantı vermeli
    self_reference: bool = True          # sayfa kendi dil sürümünü de listelemeli
    x_default: Literal["required", "recommended", "ignore"] = "recommended"
    max_alternates: int = Field(20, ge=1, le=100)


class ImagePropsParams(P):
    slot: str | None = "main_content"
    include_og: bool = False
    formats: list[str] | None = Field(None, min_length=1)
    min_width: int | None = Field(None, ge=1)
    min_height: int | None = Field(None, ge=1)
    max_bytes: int | None = Field(None, ge=1)
    require_size_attrs: bool = False     # <img width height> öznitelikleri (düzen kayması önlemi)

    @field_validator("slot")
    @classmethod
    def _v_slot(cls, v: Any) -> Any:
        return _slot(v)

    @field_validator("formats")
    @classmethod
    def _v_formats(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out = []
        for f in v:
            norm = image_format(f)
            if norm not in IMAGE_FORMATS:
                raise ValueError(f"bilinmeyen görsel biçimi: '{f}' (bilinenler: {', '.join(IMAGE_FORMATS)})")
            out.append(norm)
        return out

    @model_validator(mode="after")
    def _any(self) -> ImagePropsParams:
        if (self.formats is None and self.min_width is None and self.min_height is None and self.max_bytes is None
                and not self.require_size_attrs):
            raise ValueError("en az bir koşul verilmeli: formats, min_width, min_height, max_bytes ya da "
                             "require_size_attrs")
        return self


class GscMetricThresholdParams(P):
    metric: Literal["clicks", "impressions", "ctr", "position"]
    days: int = Field(28, ge=1, le=480)
    min: float | None = None             # metrik bunun altındaysa KALDI (ctr oran olarak: 0.02 = %2)
    max: float | None = None             # metrik bunun üstündeyse KALDI (ör. ortalama konum 20'den kötü)
    min_impressions: int = Field(0, ge=0)

    @model_validator(mode="after")
    def _bounds(self) -> GscMetricThresholdParams:
        if self.min is None and self.max is None:
            raise ValueError("'min' ya da 'max' sınırlarından en az biri verilmeli")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("'min' değeri 'max' değerinden büyük olamaz")
        given = [x for x in (self.min, self.max) if x is not None]
        if self.metric == "ctr" and any(not 0 <= x <= 1 for x in given):
            raise ValueError("ctr oran olarak yazılır: 0 ile 1 arası (ör. %2 için 0.02)")
        if self.metric == "position" and any(x < 1 for x in given):
            raise ValueError("ortalama konum 1 ya da daha büyük olmalı")
        if self.metric in ("clicks", "impressions") and any(x < 0 for x in given):
            raise ValueError(f"{self.metric} negatif olamaz")
        return self


class RobotsAiAccessParams(P):
    allow: list[str] = Field(default_factory=lambda: ["*"])   # erişebilmesi gerekenler ('*' → bilinen AI botları)
    block: list[str] = Field(default_factory=list)            # engellenmesi gerekenler
    scope: Literal["page", "site"] = "page"                   # page: bu sayfanın adresi · site: kök (/)

    @field_validator("allow", "block")
    @classmethod
    def _v_bots(cls, v: list[str]) -> list[str]:
        for b in v:
            if b != "*":
                _agent(b)
        return v

    @model_validator(mode="after")
    def _lists(self) -> RobotsAiAccessParams:
        if not self.allow and not self.block:
            raise ValueError("'allow' ya da 'block' listelerinden en az biri dolu olmalı")
        if "*" in self.block:
            raise ValueError("'block' listesinde '*' kullanılamaz; engellenmesi gereken botları tek tek yazın")
        both = {b.lower() for b in self.allow} & {b.lower() for b in self.block}
        if both:
            raise ValueError(f"aynı bot hem 'allow' hem 'block' listesinde: {', '.join(sorted(both))}")
        return self


class CompositeParams(P):
    all: list[dict[str, Any]] | None = None
    any: list[dict[str, Any]] | None = None

    @model_validator(mode="after")
    def _one(self) -> CompositeParams:
        if bool(self.all) == bool(self.any):
            raise ValueError("composite dedektörü 'all' ya da 'any' listelerinden tam olarak birini içermeli")
        return self


class ManualParams(P):
    question: str | None = None
    max_age: str = "180d"

    @field_validator("max_age")
    @classmethod
    def _dur(cls, v: str) -> str:
        if not DURATION.match(v):
            raise ValueError("süre 30d, 12h biçiminde olmalı")
        return v


class ProjectScriptParams(P):
    path: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    args: list[str] = Field(default_factory=list)
    timeout_s: int = Field(60, ge=1, le=600)
    parse: Literal["exit_code", "json"] = "exit_code"


AI_INPUTS = ("title", "h1", "meta_description", "headings", "intro_300w", "main_text_1500w", "gsc_top_queries_28d")


class AiJudgementParams(P):
    provider: Literal["ollama"] = "ollama"
    model: str | None = None
    inputs: list[Literal[AI_INPUTS]] = Field(default_factory=lambda: ["title", "h1", "intro_300w"])  # type: ignore[valid-type]
    samples: int = Field(1, ge=1, le=7)
    rubric: str = Field(min_length=10, max_length=2000)
    output: dict[str, Any] | None = None
    cache_by: list[str] = Field(default_factory=lambda: ["content_hash", "rubric_hash", "model"])


PARAM_MODELS: dict[str, type[P]] = {
    "element_exists": ElementExistsParams,
    "element_count": ElementCountParams,
    "text_length": TextLengthParams,
    "attribute_coverage": AttributeCoverageParams,
    "meta_present": MetaPresentParams,
    "heading_structure": HeadingStructureParams,
    "word_count": WordCountParams,
    "regex": RegexParams,
    "faq_detected": FaqDetectedParams,
    "schema_type_present": SchemaTypePresentParams,
    "schema_field_present": SchemaFieldPresentParams,
    "url_resolves": UrlResolvesParams,
    "canonical_valid": CanonicalValidParams,
    "internal_link_count": LinkCountParams,
    "external_link_count": LinkCountParams,
    "freshness": FreshnessParams,
    "indexable": IndexableParams,
    "in_sitemap": InSitemapParams,
    "http_header": HttpHeaderParams,
    "hreflang_valid": HreflangValidParams,
    "image_props": ImagePropsParams,
    "gsc_metric_threshold": GscMetricThresholdParams,
    "robots_ai_access": RobotsAiAccessParams,
    "composite": CompositeParams,
    "manual": ManualParams,
    "project_script": ProjectScriptParams,
    "ai_judgement": AiJudgementParams,
}


class ParamsInvalid(ValueError):
    def __init__(self, errors: list[dict[str, Any]]) -> None:
        super().__init__("; ".join(str(e.get("msg")) for e in errors))
        self.errors = errors


def validation_errors(detector_type: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Ham pydantic hata kayıtları (konum params içine görelidir); şema yoksa boş liste."""
    model = PARAM_MODELS.get(detector_type)
    if model is None:
        return []
    try:
        model.model_validate(params)
    except ValidationError as exc:
        return list(exc.errors())
    return []


@lru_cache(maxsize=2048)
def _cached(detector_type: str, key: str) -> P:
    try:
        return PARAM_MODELS[detector_type].model_validate(json.loads(key))
    except ValidationError as exc:
        raise ParamsInvalid(list(exc.errors())) from exc


def params_for(detector_type: str, params: dict[str, Any]) -> P:
    """Çalışma zamanı için doğrulanmış (ve önbelleğe alınmış) parametre nesnesi."""
    return _cached(detector_type, json.dumps(params, sort_keys=True, ensure_ascii=False))
