# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Dedektör kayıt defteri ve ortak yardımcılar.

Her dedektör (sayfa, doğrulanmış parametreler, bağlam) → Outcome üreten saf bir işlevdir: dosya yazmaz,
ağa ancak bağlamdaki Fetcher üzerinden çıkar, saati bağlamdan okur (deterministik).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from selectolax.lexbor import LexborNode

from pcc.rules import text as tx
from pcc.rules.model import Context, Outcome
from pcc.rules.page import DetectorError, Page, _css, is_hidden, split_selector_group
from pcc.rules.params import NAMED_SOURCES, split_source


@dataclass(frozen=True, slots=True)
class DetectorImpl:
    type: str
    run: Callable[[Page, Any, Context], Outcome]
    network: bool = False


REGISTRY: dict[str, DetectorImpl] = {}


def detector(name: str, *, needs_network: bool = False) -> Callable:
    def deco(fn: Callable[[Page, Any, Context], Outcome]) -> Callable:
        REGISTRY[name] = DetectorImpl(name, fn, needs_network)
        return fn
    return deco


_META_LABEL = re.compile(r"""meta\[(?:property|name)\s*=\s*["']?([^"'\]]+)""", re.I)


def source_label(source: str) -> str:
    s = source.strip()
    if s in NAMED_SOURCES:
        return NAMED_SOURCES[s]
    if s.startswith(("og:", "twitter:")):
        return s
    if s.startswith("meta:"):
        return f"meta {s[5:]}"
    if s.startswith("slot:"):
        return f"'{s[5:]}' alanı"
    m = _META_LABEL.search(s)
    return m.group(1) if m else s


def read_source(page: Page, source: str, ctx: Context) -> str | None:
    """Kaynağın değeri; öğe yoksa None, varsa ama boşsa ''."""
    s = source.strip()
    if s == "title":
        return page.title
    if s == "meta_description":
        found = page.find_meta(name="description")
        return tx.clean(found[0].content) if found else None
    if s == "h1":
        h1s = [h for h in page.headings(page.vdoc.body) if h.level == 1]
        return h1s[0].text if h1s else None
    if s == "canonical":
        return page.canonicals[0].href if page.canonicals else None
    if s == "html_lang":
        return page.html_attrs.get("lang")
    if s == "html_tag":
        return page.html_tag
    if s == "html":
        return page.html
    if s == "text":
        return page.visible_text(page.vdoc.body)
    if s.startswith(("og:", "twitter:")):
        found = page.find_meta(prop=s)
        return tx.clean(found[0].content) if found else None
    if s.startswith("meta:"):
        found = page.find_meta(name=s[5:])
        return tx.clean(found[0].content) if found else None
    if s.startswith("slot:"):
        nodes, info = page.resolve_slot(s[5:], ctx)
        if info.origin == "undefined":
            raise DetectorError(f"'{s[5:]}' slotu tanımlı değil", "slot_undefined")
        return page.visible_text(nodes[0]) if nodes else None
    selector, attr = split_source(s)
    nodes = _css(page.doc, selector)
    if not nodes:
        return None
    for node in nodes:
        if attr:
            value = node.attributes.get(attr)
            if value is not None and value.strip():
                return value.strip()
        elif not is_hidden(node):
            return tx.clean(node.text(separator=" ", strip=True))
    return ""


def slot_nodes(page: Page, slot: str, ctx: Context) -> tuple[list[LexborNode], str]:
    """Slotun TÜM seçeneklerindeki öğeler (tam ağaçta, belge sırasıyla, tekrarsız) ve okunur etiket."""
    group = ctx.slots.get(slot)
    if not group:
        raise DetectorError(f"'{slot}' slotu tanımlı değil (proje sayfa tipi ayarlarına ekleyin)", "slot_undefined")
    seen: set[int] = set()
    out: list[LexborNode] = []
    for alt in split_selector_group(group):
        for n in _css(page.doc, alt):
            if n.mem_id not in seen:
                seen.add(n.mem_id)
                out.append(n)
    kind = "proje seçicisi" if slot in ctx.slot_overrides else "varsayılan seçici"
    return out, f"'{slot}' ({kind}: {group})"


def describe(node: LexborNode) -> dict[str, Any]:
    a = node.attributes
    out: dict[str, Any] = {"tag": node.tag}
    text = tx.snippet(node.text(separator=" ", strip=True), 100)
    if text:
        out["text"] = text
    for key in ("id", "class", "src", "href", "alt"):
        if a.get(key):
            out[key] = tx.snippet(a[key], 120)
    return out


def scope_label(slot: str | None) -> str:
    if slot == "main_content":
        return "Ana içerikte"
    return f"'{slot}' alanında" if slot else "Sayfada"


# Dedektör modüllerini yükle (kayıt yan etkisi)
from pcc.rules.detectors import basic, content, network, schemaorg, special  # noqa: E402,F401
