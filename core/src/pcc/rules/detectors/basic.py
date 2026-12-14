# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yapı dedektörleri: öğe varlığı/sayısı, metin uzunluğu, öznitelik kapsamı, meta etiketleri,
başlık hiyerarşisi, kelime sayısı ve düzenli ifade."""

from __future__ import annotations

from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

import regex

from pcc.rules import text as tx
from pcc.rules.detectors import describe, detector, read_source, scope_label, slot_nodes, source_label
from pcc.rules.model import FAIL, NOT_APPLICABLE, PASS, WARN, Context, Outcome
from pcc.rules.page import DetectorError, Page, _css, is_hidden
from pcc.rules.params import (
    AttributeCoverageParams,
    ElementCountParams,
    ElementExistsParams,
    HeadingStructureParams,
    MetaPresentParams,
    RegexParams,
    TextLengthParams,
    WordCountParams,
)


def _targets(page: Page, p: ElementExistsParams | ElementCountParams, ctx: Context):
    if p.selector:
        nodes, label = _css(page.doc, p.selector), f"'{p.selector}'"
    else:
        nodes, label = slot_nodes(page, p.slot or "", ctx)
    hidden = [n for n in nodes if is_hidden(n)] if p.exclude_hidden else []
    hidden_ids = {n.mem_id for n in hidden}
    return [n for n in nodes if n.mem_id not in hidden_ids], hidden, label


@detector("element_exists")
def element_exists(page: Page, p: ElementExistsParams, ctx: Context) -> Outcome:
    nodes, hidden, label = _targets(page, p, ctx)
    measured = {"count": len(nodes), "hidden": len(hidden)}
    evidence = tuple(describe(n) for n in nodes[:3])
    if len(nodes) >= p.min:
        return Outcome(PASS, f"{label} bulundu ({len(nodes)})", measured, evidence)
    if not nodes and hidden:
        return Outcome(FAIL, f"{label} yalnızca gizli öğe olarak var (görünür değil)", measured,
                       tuple(describe(n) for n in hidden[:3]), reason="hidden_only")
    if not nodes:
        return Outcome(FAIL, f"{label} bulunamadı", measured, reason="missing")
    return Outcome(FAIL, f"{label} yetersiz: {len(nodes)} (en az {p.min})", measured, evidence, reason="too_few")


@detector("element_count")
def element_count(page: Page, p: ElementCountParams, ctx: Context) -> Outcome:
    nodes, hidden, label = _targets(page, p, ctx)
    n = len(nodes)
    measured = {"count": n, "hidden": len(hidden)}
    evidence = tuple(describe(x) for x in nodes[:5])
    if p.equals is not None and n != p.equals:
        return Outcome(FAIL, f"{label} sayısı {n} (beklenen {p.equals})", measured, evidence, reason="count")
    if p.min is not None and n < p.min:
        return Outcome(FAIL, f"{label} sayısı {n} (en az {p.min})", measured, evidence, reason="too_few")
    if p.max is not None and n > p.max:
        return Outcome(FAIL, f"{label} sayısı {n} (en fazla {p.max})", measured, evidence, reason="too_many")
    return Outcome(PASS, f"{label} sayısı {n}", measured, evidence)


@detector("text_length")
def text_length(page: Page, p: TextLengthParams, ctx: Context) -> Outcome:
    label = source_label(p.source)
    raw = read_source(page, p.source, ctx)
    value = tx.clean(raw)
    if not value:
        return Outcome(p.on_missing, f"{label} {'bulunamadı' if raw is None else 'boş'}", {"length": 0},
                       reason="missing")
    n = tx.visible_len(value) if p.unit == "chars" else tx.word_count(value)
    unit = "karakter" if p.unit == "chars" else "kelime"
    lo, hi = p.pass_
    measured = {"length": n}
    evidence = ({"text": tx.snippet(value, 200)},)
    if lo <= n <= hi:
        return Outcome(PASS, f"{label} {n} {unit} (önerilen {lo}–{hi})", measured, evidence)
    status = WARN if p.warn and p.warn[0] <= n <= p.warn[1] else FAIL
    side = "kısa" if n < lo else "uzun"
    return Outcome(status, f"{label} çok {side}: {n} {unit} (önerilen {lo}–{hi})", measured, evidence,
                   reason="too_short" if n < lo else "too_long")


def _rejected(value: str, src: str, rejects: list[str]) -> bool:
    folded = tx.fold(value)
    for r in rejects:
        if r == "{filename}":
            stem = PurePosixPath(unquote(urlsplit(src).path)).stem
            if stem and folded == tx.fold(stem.replace("-", " ").replace("_", " ")):
                return True
        elif folded == tx.fold(r):
            return True
    return False


@detector("attribute_coverage")
def attribute_coverage(page: Page, p: AttributeCoverageParams, ctx: Context) -> Outcome:
    scope, _ = page.scope(p.slot, ctx)
    where = scope_label(p.slot)
    if scope is None:
        return Outcome(NOT_APPLICABLE, f"'{p.slot}' alanı sayfada yok", reason="scope_missing")
    label = "alt metin" if p.attribute == "alt" else f"'{p.attribute}' özniteliği"
    considered = covered = decorative = 0
    failing: list[dict] = []
    for el in _css(scope, p.selector):
        a = el.attributes
        w, h = (a.get("width") or "").strip(), (a.get("height") or "").strip()
        if el.tag == "img" and (w in ("0", "1") or h in ("0", "1")):
            continue  # izleme pikseli
        if (a.get("role") or "").lower() in ("presentation", "none") or (a.get("aria-hidden") or "") == "true":
            decorative += 1
            continue
        present = p.attribute in a
        value = tx.clean(a.get(p.attribute)) if present else None
        if present and value == "" and p.allow_decorative:
            decorative += 1
            continue
        considered += 1
        src = a.get("src") or a.get("data-src") or ""
        if value is None:
            failing.append({"src": tx.snippet(src, 120), "problem": f"{label} yok"})
        elif tx.visible_len(value) < p.min_length:
            failing.append({"src": tx.snippet(src, 120), "value": value, "problem": f"çok kısa (en az {p.min_length})"})
        elif _rejected(value, src, p.reject):
            failing.append({"src": tx.snippet(src, 120), "value": value, "problem": "anlamsız/dosya adı"})
        else:
            covered += 1
    measured = {"covered": covered, "total": considered, "decorative": decorative}
    if considered == 0:
        return Outcome(NOT_APPLICABLE, f"{where} değerlendirilecek öğe yok ('{p.selector}')", measured,
                       reason="nothing_to_check")
    ratio = covered / considered
    measured["ratio"] = round(ratio, 3)
    pct, need = round(ratio * 100), round(p.min_ratio * 100)
    if ratio >= p.min_ratio:
        return Outcome(PASS, f"{where} {covered}/{considered} öğede {label} uygun (%{pct})", measured)
    return Outcome(FAIL, f"{where} {label} eksik ya da yetersiz: {covered}/{considered} uygun (%{pct}; en az %{need})",
                   measured, tuple(failing[:5]), reason="coverage")


@detector("meta_present")
def meta_present(page: Page, p: MetaPresentParams, ctx: Context) -> Outcome:
    label = p.name or p.property or p.http_equiv or ""
    metas = page.find_meta(name=p.name, prop=p.property, http_equiv=p.http_equiv)
    if not metas:
        return Outcome(FAIL, f"'{label}' meta etiketi yok", {"found": 0}, reason="missing")
    usable = [m for m in metas if m.in_head] or (metas if p.allow_body else [])
    if not usable:
        return Outcome(FAIL, f"'{label}' meta etiketi <head> dışında; arama motorları yok sayabilir",
                       {"found": len(metas)}, reason="outside_head")
    values = [v for v in (tx.clean(m.content) for m in usable) if v]
    if not values:
        return Outcome(FAIL, f"'{label}' meta etiketi boş", {"found": len(metas)}, reason="empty")
    v = values[0]
    measured = {"found": len(metas), "length": tx.visible_len(v)}
    evidence = ({"content": tx.snippet(v, 200)},)
    if p.contains and tx.tr_lower(p.contains) not in tx.tr_lower(v):
        return Outcome(FAIL, f"'{label}' beklenen ifadeyi içermiyor ('{p.contains}')", measured, evidence,
                       reason="contains")
    if p.pattern and not regex.search(p.pattern, v, timeout=0.25):
        return Outcome(FAIL, f"'{label}' beklenen desene uymuyor", measured, evidence, reason="pattern")
    if p.min_length is not None and measured["length"] < p.min_length:
        return Outcome(FAIL, f"'{label}' çok kısa ({measured['length']} < {p.min_length})", measured, evidence,
                       reason="too_short")
    if p.max_length is not None and measured["length"] > p.max_length:
        return Outcome(FAIL, f"'{label}' çok uzun ({measured['length']} > {p.max_length})", measured, evidence,
                       reason="too_long")
    return Outcome(PASS, f"'{label}': {tx.snippet(v, 90)}", measured, evidence)


@detector("heading_structure")
def heading_structure(page: Page, p: HeadingStructureParams, ctx: Context) -> Outcome:
    scope, _ = page.scope(p.slot, ctx)
    if scope is None:
        return Outcome(NOT_APPLICABLE, f"'{p.slot}' alanı sayfada yok", reason="scope_missing")
    hs = page.headings(scope)
    h1s = [h for h in page.headings(page.vdoc.body) if h.level == 1]
    h2 = sum(1 for h in hs if h.level == 2)
    problems: list[str] = []
    if p.require_h1 and not h1s:
        problems.append("H1 yok")
    if p.max_h1 is not None and len(h1s) > p.max_h1:
        problems.append(f"{len(h1s)} adet H1 (en fazla {p.max_h1})")
    if h2 < p.min_h2:
        problems.append(f"{h2} adet H2 (en az {p.min_h2})")
    skips: list[str] = []
    if p.no_skipped_levels:
        prev = 1 if h1s else 0
        for h in hs:
            if h.level > prev + 1:
                skips.append(f"H{prev}→H{h.level} ('{tx.snippet(h.text, 50)}')" if prev else
                             f"H1 olmadan H{h.level} ('{tx.snippet(h.text, 50)}')")
            prev = h.level
        if skips:
            problems.append("seviye atlanmış: " + ", ".join(skips[:3]))
    empties = sum(1 for h in hs if not h.text) if p.no_empty else 0
    if empties:
        problems.append(f"{empties} boş başlık")
    measured = {"headings": len(hs), "h1": len(h1s), "h2": h2, "skipped": len(skips)}
    evidence = tuple({"level": h.level, "text": tx.snippet(h.text, 80)} for h in hs[:12])
    if problems:
        return Outcome(FAIL, "Başlık yapısı sorunlu: " + "; ".join(problems), measured, evidence, reason="structure")
    return Outcome(PASS, f"Başlık yapısı düzgün ({len(hs)} başlık, {h2} H2)", measured, evidence)


@detector("word_count")
def word_count(page: Page, p: WordCountParams, ctx: Context) -> Outcome:
    scope, info = page.scope(p.slot, ctx)
    if scope is None:
        return Outcome(NOT_APPLICABLE, f"'{p.slot}' alanı sayfada yok", reason="scope_missing")
    n = tx.word_count(page.visible_text(scope))
    measured = {"words": n}
    evidence = ({"scope": info.describe()},)
    if n < p.min:
        return Outcome(FAIL, f"İçerik {n} kelime (en az {p.min})", measured, evidence, reason="too_short")
    if p.warn_below is not None and n < p.warn_below:
        return Outcome(WARN, f"İçerik {n} kelime (önerilen en az {p.warn_below})", measured, evidence,
                       reason="thin")
    if p.max is not None and n > p.max:
        return Outcome(WARN, f"İçerik {n} kelime (en fazla {p.max} önerilir)", measured, evidence, reason="too_long")
    return Outcome(PASS, f"İçerik {n} kelime", measured, evidence)


@detector("regex")
def regex_detector(page: Page, p: RegexParams, ctx: Context) -> Outcome:
    label = source_label(p.target)
    value = read_source(page, p.target, ctx)
    if value is None:
        return Outcome(FAIL if p.must_match else PASS, f"{label} bulunamadı", {"matches": 0}, reason="missing")
    try:
        count = 0
        first = None
        for m in regex.finditer(p.pattern, value, timeout=p.timeout_ms / 1000):
            count += 1
            first = first or m.group(0)
            if count >= 1000:
                break
    except TimeoutError as exc:
        raise DetectorError(f"düzenli ifade {p.timeout_ms} ms içinde bitmedi (desen çok karmaşık)", "timeout") from exc
    measured = {"matches": count}
    evidence = ({"match": tx.snippet(first, 160)},) if first else ()
    if p.must_match:
        if count >= p.min_count:
            return Outcome(PASS, f"{label} desene uyuyor ({count} eşleşme)", measured, evidence)
        return Outcome(FAIL, f"{label} beklenen desene uymuyor", measured, evidence, reason="no_match")
    if count == 0:
        return Outcome(PASS, f"{label} istenmeyen deseni içermiyor", measured)
    return Outcome(FAIL, f"{label} istenmeyen deseni içeriyor ({count} eşleşme)", measured, evidence,
                   reason="unwanted_match")
