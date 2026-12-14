# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ağ ya da site verisi gerektirebilen dedektörler: bağlantılı kaynak (ör. OG görseli), canonical, dizine
eklenebilirlik, sitemap, HTTP başlığı, hreflang ve AI tarayıcılarının robots.txt erişimi.

Ağ kontrolü yapılamıyorsa (bağlamda Fetcher yok ya da adres güvenlik nedeniyle engellendi) sonuç ATLANDI olur;
biçim kontrolleri yine de yapılır ve başarısızsa KALDI döner (ağsız kesin sonuç).
Site verisi (robots.txt, sitemap, hreflang için diğer sayfalar) önce bağlamdan (bulgu taramasında veritabanı,
pcc.rules.sitedata) okunur; yoksa ve bağlamda Fetcher varsa (Laboratuvar) canlı getirilir; ikisi de yoksa ATLANDI.
"""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from functools import lru_cache
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

import regex

from pcc.crawl.robots import Robots
from pcc.crawl.robots import Rule as RobotsRule
from pcc.geo.model import AI_BOTS
from pcc.rules import text as tx
from pcc.rules.detectors import detector, read_source, source_label
from pcc.rules.fetch import Resource
from pcc.rules.model import ERROR, FAIL, NOT_APPLICABLE, PASS, SKIPPED, WARN, Context, Outcome, PeerPage
from pcc.rules.page import Page
from pcc.rules.params import (
    CanonicalValidParams,
    HreflangValidParams,
    HttpHeaderParams,
    IndexableParams,
    InSitemapParams,
    RobotsAiAccessParams,
    UrlResolvesParams,
)
from pcc.rules.urls import normalize


def _redirect_text(res: Resource) -> str:
    return " → ".join(f"{code} {url}" for code, url in res.redirects[:3])


def _resource_failure(res: Resource, label: str) -> Outcome | None:
    """Kaynak alınamadıysa uygun sonuç; alınabildiyse None."""
    if not res.error:
        return None
    if res.error_kind == "blocked":
        return Outcome(SKIPPED, f"{label}: {res.error}", {"url": res.url}, reason="blocked")
    if res.error_kind == "undefined":
        return Outcome(ERROR, f"{label}: {res.error}", {"url": res.url}, reason="mock_missing")
    return Outcome(FAIL, f"{label} erişilemiyor ({res.error})", {"url": res.url}, reason="unreachable")


@detector("url_resolves", needs_network=True)
def url_resolves(page: Page, p: UrlResolvesParams, ctx: Context) -> Outcome:
    label = source_label(p.source)
    raw = (read_source(page, p.source, ctx) or "").strip()
    if not raw:
        return Outcome(p.on_missing, f"{label} yok", reason="missing")
    if p.absolute_https and not raw.lower().startswith("https://"):
        return Outcome(FAIL, f"{label} mutlak https adresi değil: {tx.snippet(raw, 120)}", {"url": raw},
                       reason="not_absolute_https")
    url = page.resolve(raw)
    if url is None:
        return Outcome(FAIL, f"{label} geçerli bir http(s) adresi değil: {tx.snippet(raw, 120)}", {"url": raw},
                       reason="invalid_url")
    if ctx.fetcher is None:
        return Outcome(SKIPPED, f"{label} adresi biçim olarak doğru; erişilebilirliği kontrol edilmedi (ağ kapalı)",
                       {"url": url}, reason="network_disabled")
    res = ctx.fetcher.resource(url, want_image=p.image is not None)
    failure = _resource_failure(res, label)
    if failure:
        return failure
    measured = {"url": res.url, "status": res.status, "content_type": res.content_type, "width": res.width,
                "height": res.height, "redirects": len(res.redirects)}
    evidence = ({"requested": url, "final": res.url, "redirects": _redirect_text(res)},) if res.redirects else ()
    if res.status != p.expect.status:
        return Outcome(FAIL, f"{label} {res.status} döndü (beklenen {p.expect.status})", measured, evidence,
                       reason="status")
    if p.expect.content_type and not fnmatchcase(res.content_type or "", p.expect.content_type):
        return Outcome(FAIL, f"{label} içerik türü {res.content_type or 'belirsiz'} (beklenen {p.expect.content_type})",
                       measured, evidence, reason="content_type")
    size_text = ""
    if p.image:
        if res.width is None or res.height is None:
            return Outcome(WARN, f"{label} erişilebilir ama görsel boyutu okunamadı", measured, evidence,
                           reason="unknown_size")
        size_text = f" {res.width}×{res.height}"
        need_w, need_h = p.image.min_width or 0, p.image.min_height or 0
        if res.width < need_w or res.height < need_h:
            return Outcome(FAIL, f"{label} {res.width}×{res.height} (en az {need_w}×{need_h})", measured, evidence,
                           reason="too_small")
        if p.image.max_bytes and res.size and res.size > p.image.max_bytes:
            return Outcome(WARN, f"{label} dosyası büyük: {res.size // 1024} KB", measured, evidence,
                           reason="too_large")
    ok = f"{label} erişilebilir: {res.status} {res.content_type or ''}{size_text}".rstrip()
    if res.redirects and p.on_redirect != PASS:
        return Outcome(p.on_redirect, f"{ok}, ancak yönlendiriliyor ({_redirect_text(res)})", measured, evidence,
                       reason="redirect")
    return Outcome(PASS, ok, measured, evidence)


@detector("canonical_valid", needs_network=True)
def canonical_valid(page: Page, p: CanonicalValidParams, ctx: Context) -> Outcome:
    cans = page.canonicals
    if not cans:
        return Outcome(FAIL, "Canonical etiketi yok", {"count": 0}, reason="missing")
    page_url = ctx.http.final_url if ctx.http else page.url
    distinct = sorted({c.href for c in cans})
    first = cans[0]
    href = first.href
    measured = {"count": len(cans), "href": href}
    problems: list[str] = []
    warns: list[str] = []
    if p.single and len(distinct) > 1:
        problems.append(f"{len(distinct)} farklı canonical var (Google hepsini yok sayabilir)")
    elif len(cans) > 1:
        warns.append(f"canonical {len(cans)} kez tekrarlanmış")
    if p.in_head and not first.in_head:
        problems.append("canonical <head> dışında (head geçersiz bir öğeyle erken kapanmış olabilir; Google yok sayar)")
    if not href:
        problems.append("canonical boş")
    parts = urlsplit(href)
    if href and p.absolute and not (parts.scheme and parts.netloc):
        problems.append(f"göreli adres: {href}")
    absolute = urljoin(page.base_url, href) if href else ""
    if href and p.https and urlsplit(absolute).scheme != "https":
        problems.append("https değil")
    same = bool(href) and normalize(absolute, p.ignore_params) == normalize(page_url, p.ignore_params)
    if href and p.self_referencing and not same:
        problems.append(f"sayfanın kendisini göstermiyor ({href})")
    evidence = ({"canonical": href, "page": page_url},)
    if problems:
        return Outcome(FAIL, "Canonical sorunlu: " + "; ".join(problems), measured, evidence, reason="invalid")
    if p.resolves:
        if same and ctx.http is not None and ctx.http.status == 200:
            pass  # canonical sayfanın kendisi ve sayfa 200 döndü: ayrıca istek gerekmez
        elif ctx.fetcher is None:
            return Outcome(SKIPPED, "Canonical biçimi doğru; adresin erişilebilirliği kontrol edilmedi (ağ kapalı)",
                           measured, evidence, reason="network_disabled")
        else:
            res = ctx.fetcher.resource(absolute)
            failure = _resource_failure(res, "Canonical adresi")
            if failure:
                return failure
            if res.redirects:
                return Outcome(FAIL, f"Canonical adresi yönlendiriyor ({_redirect_text(res)})", measured, evidence,
                               reason="redirect")
            if res.status != 200:
                return Outcome(FAIL, f"Canonical adresi {res.status} döndürüyor", measured, evidence, reason="status")
    if warns:
        return Outcome(WARN, "Canonical: " + "; ".join(warns), measured, evidence, reason="duplicate")
    return Outcome(PASS, f"Canonical doğru: {href}", measured, evidence)


# --- ortak: sayfa adresi, noindex, robots.txt ---------------------------------------------------------------
_NOINDEX = frozenset({"noindex", "none"})
# Değerinde iki nokta olan yönergeler: 'unavailable_after: …' tarayıcı adı öneki sanılmasın.
_COLON_DIRECTIVES = frozenset({"unavailable_after", "max-snippet", "max-image-preview", "max-video-preview"})
_AGENT_PREFIX = re.compile(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$")


def _page_url(page: Page, ctx: Context) -> str:
    return ctx.http.final_url if ctx.http else page.url


def _self_keys(page: Page, ctx: Context) -> set[str]:
    return {normalize(_page_url(page, ctx)), normalize(page.url)}


def meta_noindex(page: Page, agent: str) -> list[str]:
    """noindex/none içeren meta etiketleri: 'robots' ve tarayıcıya özel ad (ör. googlebot)."""
    names = ["robots"] + ([agent.lower()] if agent.lower() != "robots" else [])
    out = []
    for name in names:
        for m in page.find_meta(name=name):
            if {t.strip().lower() for t in (m.content or "").split(",")} & _NOINDEX:
                out.append(f'<meta name="{m.name or name}" content="{tx.snippet(m.content or "", 80)}">')
    return out


def header_noindex(value: str, agent: str) -> bool:
    """X-Robots-Tag noindex/none içeriyor mu? 'googlebot: noindex' yalnız o tarayıcıya uygulanır ve ad öneki
    sonraki yönergeler için de geçerlidir (aynı başlık birden çok kez gelmişse değerler virgülle birleşir)."""
    current: str | None = None
    for raw in value.split(","):
        part = raw.strip()
        m = _AGENT_PREFIX.match(part)
        if m and m.group(1).lower() not in _COLON_DIRECTIVES:
            current, part = m.group(1).lower(), m.group(2).strip()
        if part.lower() in _NOINDEX and current in (None, agent.lower()):
            return True
    return False


def _header_noindex_value(ctx: Context, agent: str) -> tuple[str | None, bool]:
    """(noindex içeren X-Robots-Tag değeri, başlık biliniyor mu)."""
    if ctx.http is None or not ctx.http.knows("x-robots-tag"):
        return None, False
    value = ctx.http.headers.get("x-robots-tag")
    return (value if value and header_noindex(value, agent) else None), True


@lru_cache(maxsize=32)
def _parsed_robots(body: str) -> Robots:
    return Robots.parse(body)


def _rule_text(rule: RobotsRule | None) -> str | None:
    return f"{'Allow' if rule.allow else 'Disallow'}: {rule.pattern}" if rule else None


def robots_for(url: str, ctx: Context) -> tuple[Robots | None, Outcome | None, dict[str, Any]]:
    """Adresin alan adı için robots.txt: önce bağlamdaki kayıt (bulgu taraması), yoksa Fetcher (Laboratuvar).

    Dönüş (robots, sorun, bilgi). robots None ise 'sorun' ATLANDI (bilinmiyor) ya da HATA (test taklidi eksik)
    sonucudur. 4xx (429 hariç) → robots.txt yok, her şey serbest; 5xx/429/ulaşılamadı → bilinmiyor (Google bu
    durumda taramayı durdurur; sayfanın erişimi kesin değerlendirilemez).
    """
    parts = urlsplit(url)
    robots_url = f"{parts.scheme or 'https'}://{parts.netloc}/robots.txt"
    info: dict[str, Any] = {"robots_url": robots_url}
    record = ctx.robots.get((parts.hostname or "").lower())
    if record is not None:
        status, body = record.status, record.body
        info["robots_source"] = "tarama kaydı"
    elif ctx.fetcher is not None:
        res = ctx.fetcher.text(robots_url, accept="text/plain,*/*;q=0.5")
        if res.error:
            if res.error_kind == "undefined":
                return None, Outcome(ERROR, f"robots.txt: {res.error}", info, reason="mock_missing"), info
            reason = "blocked" if res.error_kind == "blocked" else "robots_unavailable"
            return None, Outcome(SKIPPED, f"robots.txt alınamadı ({res.error})", info, reason=reason), info
        status, body = res.status, res.text
        info["robots_source"] = "canlı"
    else:
        return None, Outcome(SKIPPED, "robots.txt bilgisi yok (tarama kaydı yok, ağ kapalı)", info,
                             reason="robots_unknown"), info
    info["robots_status"] = status
    if 200 <= status < 300:
        return _parsed_robots(body or ""), None, info
    if 400 <= status < 500 and status != 429:
        return Robots.allow_all(), None, info
    what = f"{status} döndü" if status else "ulaşılamadı"
    return None, Outcome(SKIPPED, f"robots.txt {what}: Google bu durumda taramayı durdurur; erişim kesin "
                                  "değerlendirilemedi", info, reason="robots_unavailable"), info


# --- dizine eklenebilirlik ve sitemap ---------------------------------------------------------------------
@detector("indexable", needs_network=True)
def indexable(page: Page, p: IndexableParams, ctx: Context) -> Outcome:
    url = _page_url(page, ctx)
    problems: list[tuple[str, str]] = []      # (neden kodu, açıklama)
    unknown: list[tuple[str, str]] = []
    evidence: list[dict[str, Any]] = []
    measured: dict[str, Any] = {}
    if ctx.http is None:
        unknown.append(("no_http", "HTTP durumu bilinmiyor"))
    else:
        measured["status"] = ctx.http.status
        if ctx.http.status != p.require_status:
            problems.append(("status", f"HTTP {ctx.http.status} döndü (beklenen {p.require_status})"))
    if p.deny_noindex:
        metas = meta_noindex(page, p.user_agent)
        header, known = _header_noindex_value(ctx, p.user_agent)
        if ctx.http is not None and not known:
            unknown.append(("header_unknown", "X-Robots-Tag başlığı kaydedilmemiş"))
        measured["noindex"] = bool(metas or header)
        if metas:
            problems.append(("noindex", "meta robots noindex"))
            evidence += [{"meta": m} for m in metas[:3]]
        if header:
            problems.append(("noindex", f"X-Robots-Tag: {tx.snippet(header, 80)}"))
            evidence.append({"header": f"X-Robots-Tag: {tx.snippet(header, 120)}"})
    if p.respect_robots:
        robots, failure, info = robots_for(url, ctx)
        if failure is not None and failure.status == ERROR:
            return failure
        if robots is None:
            unknown.append((failure.reason or "robots_unknown", failure.message) if failure else
                           ("robots_unknown", "robots.txt bilinmiyor"))
        else:
            allowed = robots.allowed(p.user_agent, url)
            measured["robots_allowed"] = allowed
            if not allowed:
                rule = _rule_text(robots.decisive_rule(p.user_agent, url))
                problems.append(("robots_blocked", f"robots.txt {p.user_agent} için engelliyor"
                                                   + (f" ({rule})" if rule else "")))
                evidence.append({"robots": info["robots_url"], "user_agent": p.user_agent,
                                 "rule": rule or "robots.txt alınamadı"})
    if problems:
        if p.intentional_noindex and all(code == "noindex" for code, _ in problems):
            intentional = _intentional_noindex(page, ctx, problems, measured, evidence)
            if intentional is not None:
                return intentional
        return Outcome(FAIL, "Dizine eklenemez: " + "; ".join(t for _, t in problems), measured, tuple(evidence),
                       reason=problems[0][0])
    if unknown:
        return Outcome(SKIPPED, "Dizine eklenebilirlik doğrulanamadı: " + "; ".join(t for _, t in unknown), measured,
                       reason=unknown[0][0])
    checks = [f"HTTP {ctx.http.status}" if ctx.http else "", "noindex yok" if p.deny_noindex else "",
              "robots.txt izinli" if p.respect_robots else ""]
    return Outcome(PASS, "Dizine eklenebilir: " + ", ".join(c for c in checks if c), measured)


def _intentional_noindex(page: Page, ctx: Context, problems: list[tuple[str, str]], measured: dict[str, Any],
                         evidence: list[dict[str, Any]]) -> Outcome | None:
    """Tek sorun noindex ise sitemap'e bakar (Faz 53). Sayfa sitemap'te yoksa site onu tutarlı biçimde kapatmıştır:
    kasıtlı sayılır (UYARI, önem "info"). Sitemap'teyse çelişkidir; sitemap verisi yoksa kasıtlı olup olmadığı
    bilinmez — ikisinde de None döner ve eski sonuç (KALDI, kuralın önemi) korunur."""
    if ctx.sitemap_urls is None:
        measured["in_sitemap"] = None
        problems.append(("noindex", "sitemap verisi yok, kasıtlı olup olmadığı anlaşılamadı"))
        return None
    in_map = bool(_self_keys(page, ctx) & ctx.sitemap_urls)
    measured["in_sitemap"] = in_map
    if in_map:
        problems.append(("noindex", "sayfa sitemap'te olduğu hâlde noindex (çelişki)"))
        return None
    measured["intentional"] = True
    return Outcome(WARN, "Kasıtlı kapatılmış görünüyor (sitemap'te yok): " + "; ".join(t for _, t in problems),
                   measured, tuple(evidence), reason="noindex_intentional", severity="info")


def _not_indexable(page: Page, ctx: Context) -> str | None:
    """Sayfa dizine girmemesi gereken (ya da giremeyen) bir sayfa mı? Öyleyse Türkçe nedeni."""
    if ctx.http is not None and ctx.http.status != 200:
        return f"Sayfa HTTP {ctx.http.status} döndürüyor"
    if meta_noindex(page, "googlebot"):
        return "Sayfada noindex var"
    if _header_noindex_value(ctx, "googlebot")[0]:
        return "Sayfada X-Robots-Tag noindex var"
    if page.canonicals:
        target = page.resolve(page.canonicals[0].href)
        if target and normalize(target) not in _self_keys(page, ctx):
            return f"Canonical başka adresi gösteriyor ({tx.snippet(target, 100)})"
    return None


@detector("in_sitemap")
def in_sitemap(page: Page, p: InSitemapParams, ctx: Context) -> Outcome:
    if p.only_indexable:
        why = _not_indexable(page, ctx)
        if why:
            return Outcome(NOT_APPLICABLE, f"{why}; sitemap'te yer alması gerekmez", reason="not_indexable")
    if ctx.sitemap_urls is None:
        return Outcome(SKIPPED, "Sitemap verisi yok (projede başarıyla okunmuş sitemap yok ya da henüz taranmadı)",
                       reason="no_sitemap_data")
    found = bool(_self_keys(page, ctx) & ctx.sitemap_urls)
    measured = {"in_sitemap": found, "sitemap_urls": len(ctx.sitemap_urls)}
    if found:
        return Outcome(PASS, "Sayfa sitemap'te var", measured)
    return Outcome(FAIL, "Sayfa sitemap'te yok", measured, ({"url": _page_url(page, ctx)},), reason="missing")


# --- HTTP başlığı -------------------------------------------------------------------------------------------
@lru_cache(maxsize=256)
def _header_rx(pattern: str, ignore_case: bool) -> regex.Pattern:
    return regex.compile(pattern, regex.IGNORECASE if ignore_case else 0)


def _fold(value: str, case_sensitive: bool) -> str:
    return value if case_sensitive else value.lower()


@detector("http_header")
def http_header(page: Page, p: HttpHeaderParams, ctx: Context) -> Outcome:
    name = p.name
    if ctx.http is None:
        return Outcome(SKIPPED, f"{name}: HTTP yanıt başlıkları bilinmiyor (sayfa canlı getirilmedi)", {"name": name},
                       reason="no_http")
    if not ctx.http.knows(name):
        return Outcome(SKIPPED, f"{name} başlığı tarama kaydında tutulmuyor; Kural Laboratuvarı'nda canlı adresle "
                                "deneyin", {"name": name}, reason="header_unknown")
    value = ctx.http.headers.get(name.lower())
    measured = {"name": name, "value": value}
    shown = f"{name}: {tx.snippet(value or '', 120)}"
    if not p.present:
        if value is None:
            return Outcome(PASS, f"{name} başlığı yok (beklendiği gibi)", measured)
        return Outcome(FAIL, f"{name} başlığı olmamalı ({shown})", measured, ({"header": shown},), reason="present")
    if value is None:
        return Outcome(p.on_missing, f"{name} başlığı yok", measured, reason="missing")
    cs = p.case_sensitive
    wrong: list[str] = []
    if p.equals is not None and _fold(value.strip(), cs) != _fold(p.equals.strip(), cs):
        wrong.append(f"'{p.equals}' olmalı")
    if p.contains is not None and _fold(p.contains, cs) not in _fold(value, cs):
        wrong.append(f"'{p.contains}' içermeli")
    if p.pattern is not None and not _header_rx(p.pattern, not cs).search(value):
        wrong.append(f"/{p.pattern}/ desenine uymalı")
    if wrong:
        return Outcome(FAIL, f"{shown} — " + ", ".join(wrong), measured, ({"header": shown},), reason="mismatch")
    return Outcome(PASS, shown, measured)


# --- hreflang -----------------------------------------------------------------------------------------------
# ISO 639 dil kodu, isteğe bağlı ISO 15924 yazı (zh-Hant) ve ISO 3166-1 alpha-2 / UN M.49 bölge (en-GB, es-419)
_LANG_CODE = re.compile(r"^[a-z]{2,3}(?:-[a-z]{4})?(?:-(?:[a-z]{2}|\d{3}))?$", re.I)


def _alternates(page: Page) -> tuple[tuple[str, str], ...]:
    return tuple((t.hreflang.strip().lower(), page.resolve(t.href) or t.href) for t in page.link_tags
                 if "alternate" in t.rel and t.hreflang)


def _peer(url: str, key: str, ctx: Context) -> tuple[PeerPage | None, Outcome | None, str | None]:
    """Alternatif sayfanın durumu: (sayfa, HATA sonucu, bilinmeme nedeni). Önce site verisi, sonra Fetcher."""
    if ctx.hreflang_peers is not None:
        found = ctx.hreflang_peers.get(key)
        if found is not None:
            return found, None, None
    if ctx.fetcher is None:
        return None, None, "taranmamış" if ctx.hreflang_peers is not None else "ağ kapalı"
    res = ctx.fetcher.text(url, accept="text/html,application/xhtml+xml")
    if res.error:
        if res.error_kind == "undefined":
            return None, Outcome(ERROR, f"hreflang alternatifi: {res.error}", {"url": url}, reason="mock_missing"), None
        return None, None, res.error
    if res.redirects:
        return PeerPage("redirect", res.redirects[0][0]), None, None
    if 400 <= res.status < 500:
        return PeerPage("removed", res.status), None, None
    if not 200 <= res.status < 300:
        return None, None, f"HTTP {res.status}"
    return PeerPage("ok", res.status, _alternates(Page(res.text or "", res.url))), None, None


def _hreflang_tags(page: Page, problems: list[tuple[str, str]]) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """Biçim kontrolü. Dönüş: (dil kodu → normalize adres, normalize adres → (ilk dil kodu, mutlak adres))."""
    codes: dict[str, str] = {}
    targets: dict[str, tuple[str, str]] = {}
    for t in page.link_tags:
        if "alternate" not in t.rel or not t.hreflang:
            continue
        code = t.hreflang.strip()
        low = code.lower()
        if low != "x-default" and ("_" in code or not _LANG_CODE.match(code)):
            hint = " (alt çizgi yerine tire kullanın: en-GB)" if "_" in code else ""
            problems.append(("bad_code", f"geçersiz dil kodu '{code}'{hint}"))
            continue
        if low.endswith("-uk"):
            problems.append(("bad_code", f"geçersiz bölge kodu '{code}' (Birleşik Krallık için GB: en-GB)"))
            continue
        if not t.in_head:
            problems.append(("outside_head", f"'{code}' bağlantısı <head> dışında (Google yok sayar)"))
        absolute = page.resolve(t.href)
        if absolute is None:
            problems.append(("bad_url", f"'{code}' için adres geçersiz: {tx.snippet(t.href, 80) or '(boş)'}"))
            continue
        parts = urlsplit(t.href)
        if not (parts.scheme and parts.netloc):
            problems.append(("relative", f"'{code}' göreli adres: {tx.snippet(t.href, 80)} (tam adres gerekli)"))
        key = normalize(absolute)
        if low in codes:
            if codes[low] != key:
                problems.append(("conflict", f"'{code}' dil kodu birden çok farklı adrese işaret ediyor"))
            continue
        codes[low] = key
        targets.setdefault(key, (low, absolute))
    return codes, targets


@detector("hreflang_valid", needs_network=True)
def hreflang_valid(page: Page, p: HreflangValidParams, ctx: Context) -> Outcome:
    if not _alternates(page):
        return Outcome(NOT_APPLICABLE, "Sayfada hreflang bağlantısı yok (tek dilli sayfa)", {"alternates": 0},
                       reason="none")
    self_keys = _self_keys(page, ctx)
    problems: list[tuple[str, str]] = []
    warns: list[str] = []
    codes, targets = _hreflang_tags(page, problems)
    if p.self_reference and not any(k != "x-default" and v in self_keys for k, v in codes.items()):
        problems.append(("no_self", "sayfa kendi dil sürümünü listelemiyor (kendine işaret eden hreflang yok)"))
    if "x-default" not in codes:
        if p.x_default == "required":
            problems.append(("no_x_default", "x-default yok"))
        elif p.x_default == "recommended":
            warns.append("x-default yok (önerilir)")
    others = [(code, url, key) for key, (code, url) in targets.items() if key not in self_keys]
    unknown: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    checked = 0
    if p.reciprocal:
        for code, url, key in others[:p.max_alternates]:
            peer, failure, why = _peer(url, key, ctx)
            if failure is not None:
                return failure
            if peer is None:
                unknown.append({"alternate": url, "language": code, "why": why})
                continue
            checked += 1
            short = tx.snippet(url, 80)
            if peer.state == "redirect":
                problems.append(("redirect", f"'{code}' alternatifi yönlendiriyor ({short}); hreflang son adresi "
                                             "göstermeli"))
            elif peer.state == "removed":
                problems.append(("removed", f"'{code}' alternatifi {peer.status or '4xx'} döndürüyor ({short})"))
            elif not {normalize(u) for _, u in peer.hreflang} & self_keys:
                problems.append(("not_reciprocal", f"'{code}' alternatifi bu sayfaya hreflang ile geri bağlantı "
                                                   f"vermiyor ({short})"))
                evidence.append({"alternate": url, "language": code, "its_hreflang": len(peer.hreflang)})
        unknown += [{"alternate": url, "language": code, "why": "max_alternates sınırı"}
                    for code, url, _ in others[p.max_alternates:]]
    measured = {"alternates": len(codes), "languages": sorted(codes), "checked": checked, "unknown": len(unknown)}
    if problems:
        more = f" (+{len(problems) - 4} sorun daha)" if len(problems) > 4 else ""
        return Outcome(FAIL, "hreflang sorunlu: " + "; ".join(t for _, t in problems[:4]) + more, measured,
                       tuple(evidence[:5]), reason=problems[0][0])
    pending = f"; {len(unknown)} alternatifin karşılıklılığı kontrol edilemedi" if unknown else ""
    if warns:
        return Outcome(WARN, "hreflang: " + "; ".join(warns) + pending, measured, tuple(unknown[:5]),
                       reason="no_x_default")
    if unknown:
        return Outcome(SKIPPED, f"hreflang biçimi doğru; {len(unknown)} alternatif sayfanın karşılıklılığı kontrol "
                                "edilemedi (taranmamış sayfa ya da ağ kapalı)", measured, tuple(unknown[:5]),
                       reason="peers_unknown")
    tail = ", karşılıklı" if p.reciprocal and others else ""
    return Outcome(PASS, f"hreflang doğru: {len(codes)} dil ({', '.join(sorted(codes))}){tail}", measured)


# --- AI tarayıcılarının robots.txt erişimi -----------------------------------------------------------------
def _unique(names: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for n in names:
        if n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


def _bot_evidence(robots: Robots, bot: str, url: str, expected: str) -> dict[str, Any]:
    rule = _rule_text(robots.decisive_rule(bot, url))
    return {"bot": bot, "expected": expected, "group": bot if robots.has_group(bot) else "*",
            "rule": rule or "eşleşen kural yok"}


@detector("robots_ai_access", needs_network=True)
def robots_ai_access(page: Page, p: RobotsAiAccessParams, ctx: Context) -> Outcome:
    url = _page_url(page, ctx)
    robots, failure, _ = robots_for(url, ctx)
    if robots is None:
        return failure or Outcome(SKIPPED, "robots.txt bilinmiyor", reason="robots_unknown")
    target = url if p.scope == "page" else urljoin(url, "/")
    path = urlsplit(target).path or "/"
    block = _unique(p.block)
    blocked = {b.lower() for b in block}
    allow = _unique([x for b in p.allow for x in (AI_BOTS if b == "*" else (b,)) if x.lower() not in blocked])
    problems: list[str] = []
    evidence: list[dict[str, Any]] = []
    for bot in allow:
        if not robots.allowed(bot, target):
            problems.append(f"{bot} engelli")
            evidence.append(_bot_evidence(robots, bot, target, "izinli olmalı"))
    for bot in block:
        if robots.allowed(bot, target):
            problems.append(f"{bot} erişebiliyor (engellenmeli)")
            evidence.append(_bot_evidence(robots, bot, target, "engelli olmalı"))
    measured = {"path": path, "allow_checked": len(allow), "block_checked": len(block), "mismatches": len(problems)}
    where = "site kökünde (/)" if p.scope == "site" else f"bu sayfada ({tx.snippet(unquote(path), 60)})"
    if problems:
        more = f" (+{len(problems) - 6} daha)" if len(problems) > 6 else ""
        return Outcome(FAIL, f"AI tarayıcı erişimi {where} beklenenden farklı: " + "; ".join(problems[:6]) + more,
                       measured, tuple(evidence[:8]), reason="mismatch")
    parts = ([f"{len(allow)} AI tarayıcısı izinli"] if allow else []) + (
        [f"{len(block)} AI tarayıcısı engelli"] if block else [])
    return Outcome(PASS, f"AI tarayıcı erişimi {where} beklendiği gibi: " + ", ".join(parts), measured)
