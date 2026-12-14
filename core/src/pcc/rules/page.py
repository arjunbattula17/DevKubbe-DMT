# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sayfa modeli: HTML bir kez ayrıştırılır (Lexbor, HTML5 uyumlu — tarayıcı ve Google ile aynı ağaç);
dedektörlerin kullandığı özellikler ilk istendiğinde hesaplanıp saklanır.

İki ağaç tutulur:
- doc   : tam ağaç (head bilgileri, JSON-LD, gizli öğe kontrolü)
- vdoc  : görünür ağaç (script/style/template/noscript ile hidden ve satır içi display:none öğeleri atılmış);
          içerik ölçümleri (kelime, bağlantı, başlık, SSS, görsel) bunun üzerinde yapılır.
CSS sınıflarıyla gizleme (ör. Tailwind 'hidden') stil dosyası olmadan anlaşılamaz; görünür sayılır.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode, SelectolaxError

from pcc.rules import text as tx

if TYPE_CHECKING:
    from pcc.rules.model import Context

MAX_HTML_CHARS = 5_000_000
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_HEADING_SEL = "h1, h2, h3, h4, h5, h6"
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_QUESTION_END = ("?", "؟")
_CONTENT_STRIP = "header, nav, footer, aside"


class SelectorError(ValueError):
    """Geçersiz CSS seçicisi."""


class DetectorError(Exception):
    """Dedektör çalışamadı (yapılandırma ya da girdi sorunu) → sonuç HATA."""

    def __init__(self, message: str, reason: str = "error") -> None:
        super().__init__(message)
        self.reason = reason


# --- seçiciler -------------------------------------------------------------------------------------
def split_selector_group(selector: str) -> list[str]:
    """'a, b[x="1,2"], :is(c, d)' → ['a', 'b[x="1,2"]', ':is(c, d)'] — üst düzey virgüllerden böler."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote: str | None = None
    for ch in selector:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    parts.append("".join(buf).strip())
    return [p for p in parts if p]


def check_selector(selector: str) -> None:
    if not selector or not selector.strip():
        raise SelectorError("CSS seçicisi boş olamaz")
    try:
        LexborHTMLParser("<p></p>").css(selector)
    except SelectolaxError as exc:
        raise SelectorError(f"geçersiz CSS seçicisi: {selector}") from exc


def _css(node: LexborNode | LexborHTMLParser, selector: str) -> list[LexborNode]:
    try:
        return node.css(selector)
    except SelectolaxError as exc:
        raise DetectorError(f"geçersiz CSS seçicisi: {selector}", "bad_selector") from exc


def _ancestors(node: LexborNode):
    p = node.parent
    while p is not None and p.tag != "#document":
        yield p
        p = p.parent


def inside(node: LexborNode, tag: str) -> bool:
    return any(a.tag == tag for a in _ancestors(node))


def _hidden_attr(node: LexborNode) -> bool:
    attrs = node.attributes
    if "hidden" in attrs and (attrs.get("hidden") or "").strip().lower() != "until-found":
        return True
    style = attrs.get("style")
    return bool(style and _HIDDEN_STYLE.search(style))


def is_hidden(node: LexborNode) -> bool:
    """Öğe ya da atalarından biri gizli mi (hidden özniteliği, satır içi display:none/visibility:hidden,
    <template>/<noscript> içinde)."""
    if node.tag in ("template", "noscript", "script", "style") or _hidden_attr(node):
        return True
    return any(a.tag in ("template", "noscript") or _hidden_attr(a) for a in _ancestors(node))


def _remove_tops(tree: LexborHTMLParser, nodes: list[LexborNode]) -> None:
    """Düğümleri güvenle siler: yalnızca en üsttekiler silinir (alt düğüm iki kez silinmez)."""
    ids = {n.mem_id for n in nodes}
    tops = [n for n in nodes if not any(a.mem_id in ids for a in _ancestors(n))]
    for n in tops:
        n.decompose()


def _visible_tree(html: str, *, strip_chrome: bool = False) -> LexborHTMLParser:
    t = LexborHTMLParser(html)
    targets = list(t.css("script, style, template, noscript"))
    targets += [n for n in t.css("[hidden], [style]") if _hidden_attr(n)]
    if strip_chrome:
        targets += list(t.css(_CONTENT_STRIP))
    if targets:
        _remove_tops(t, targets)
    return t


# --- veri tipleri ----------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class MetaTag:
    name: str | None
    property: str | None
    http_equiv: str | None
    content: str | None
    in_head: bool


@dataclass(frozen=True, slots=True)
class LinkTag:
    rel: frozenset[str]
    href: str
    hreflang: str | None
    in_head: bool


@dataclass(frozen=True, slots=True)
class Link:
    href: str           # özgün değer
    url: str | None     # mutlak adres (http/https değilse None)
    internal: bool
    rel: frozenset[str]
    text: str


@dataclass(frozen=True, slots=True)
class Image:
    src: str
    alt: str | None     # None → öznitelik yok
    width: str | None
    height: str | None
    role: str | None


@dataclass(frozen=True, slots=True)
class Heading:
    level: int
    text: str


@dataclass(frozen=True, slots=True)
class TypedNode:
    """Şema düğümü (JSON-LD ya da microdata)."""

    types: tuple[str, ...]
    data: dict[str, Any]
    source: str          # 'jsonld' | 'microdata'
    path: str


@dataclass(frozen=True, slots=True)
class JsonLdBlock:
    index: int
    ok: bool
    error: str | None
    in_head: bool


@dataclass(frozen=True, slots=True)
class SlotInfo:
    name: str
    selector: str | None     # eşleşen seçenek
    origin: str              # override | default | fallback | missing | undefined | body
    configured: str | None   # yapılandırılmış seçici grubu

    def describe(self) -> str:
        if self.origin == "body":
            return "tüm sayfa gövdesi"
        if self.origin == "fallback":
            return f"'{self.name}' bulunamadı; üst bilgi/menü/alt bilgi dışındaki gövde kullanıldı"
        if self.origin in ("missing", "undefined"):
            return f"'{self.name}' bulunamadı"
        kind = "proje seçicisi" if self.origin == "override" else "varsayılan seçici"
        return f"{self.name}: {self.selector} ({kind})"


@dataclass(frozen=True, slots=True)
class FaqPair:
    question: str
    answer: str
    via: str


def schema_type(value: str) -> str:
    """'https://schema.org/FAQPage', 'schema:FAQPage' → 'FAQPage'."""
    v = value.strip()
    v = v.rsplit("/", 1)[-1]
    return v.rsplit(":", 1)[-1]


def _types_of(obj: dict[str, Any]) -> tuple[str, ...]:
    t = obj.get("@type")
    if isinstance(t, str):
        return (schema_type(t),)
    if isinstance(t, list):
        return tuple(schema_type(x) for x in t if isinstance(x, str))
    return ()


def host_key(host: str | None) -> str:
    h = (host or "").lower().rstrip(".")
    return h[4:] if h.startswith("www.") else h


# --- sayfa -----------------------------------------------------------------------------------------
class Page:
    def __init__(self, html: str, url: str) -> None:
        self.truncated = len(html) > MAX_HTML_CHARS
        self.html = tx.strip_bom(html[:MAX_HTML_CHARS])
        self.url = url
        self.doc = LexborHTMLParser(self.html)

    # --- ağaçlar ve adresler ---
    @cached_property
    def vdoc(self) -> LexborHTMLParser:
        return _visible_tree(self.html)

    @cached_property
    def content_doc(self) -> LexborHTMLParser:
        """Görünür ağaç, üst bilgi/menü/alt bilgi/yan sütun olmadan (ana içerik bulunamazsa yedek)."""
        return _visible_tree(self.html, strip_chrome=True)

    @cached_property
    def base_url(self) -> str:
        b = self.doc.css_first("base[href]")
        href = (b.attributes.get("href") or "").strip() if b else ""
        return urljoin(self.url, href) if href else self.url

    @cached_property
    def host(self) -> str:
        return host_key(urlsplit(self.url).hostname)

    def resolve(self, href: str | None) -> str | None:
        """Göreli adresi mutlak yapar; http/https dışı (mailto:, tel:, javascript:) → None."""
        if not href:
            return None
        href = href.strip()
        if not href or href.startswith("#"):
            return None
        absolute = urljoin(self.base_url, href)
        return absolute if urlsplit(absolute).scheme in ("http", "https") else None

    def is_internal(self, url: str, ctx: Context | None = None) -> bool:
        h = host_key(urlsplit(url).hostname)
        if h == self.host:
            return True
        return bool(ctx and h in {host_key(x) for x in ctx.project_hosts})

    # --- head ---
    @cached_property
    def title(self) -> str | None:
        for n in self.doc.css("title"):
            if not inside(n, "svg"):
                return tx.clean(n.text())
        return None

    @cached_property
    def title_count(self) -> int:
        return sum(1 for n in self.doc.css("title") if not inside(n, "svg"))

    @cached_property
    def metas(self) -> list[MetaTag]:
        out = []
        for n in self.doc.css("meta"):
            a = n.attributes
            out.append(MetaTag(
                name=(a.get("name") or "").strip().lower() or None,
                property=(a.get("property") or "").strip().lower() or None,
                http_equiv=(a.get("http-equiv") or "").strip().lower() or None,
                content=a.get("content"),
                in_head=inside(n, "head")))
        return out

    def find_meta(self, *, name: str | None = None, prop: str | None = None,
                  http_equiv: str | None = None) -> list[MetaTag]:
        # Ad alanlı anahtarlar (og:*, twitter:*) sitelerde hem name hem property ile yazılır; ikisi de kabul edilir.
        name, prop, http_equiv = (x.lower() if x else None for x in (name, prop, http_equiv))
        return [m for m in self.metas
                if (name and (m.name == name or (":" in name and m.property == name)))
                or (prop and (m.property == prop or m.name == prop))
                or (http_equiv and m.http_equiv == http_equiv)]

    def meta_content(self, *, name: str | None = None, prop: str | None = None) -> str | None:
        for m in self.find_meta(name=name, prop=prop):
            value = tx.clean(m.content)
            if value:
                return value
        return None

    @cached_property
    def html_attrs(self) -> dict[str, str]:
        node = self.doc.css_first("html")
        return {k: (v or "") for k, v in (node.attributes if node else {}).items()}

    @cached_property
    def html_tag(self) -> str:
        """<html> açılış etiketi, öznitelikler normalleştirilmiş: <html lang="tr" dir="ltr">."""
        attrs = "".join(f' {k}="{v}"' for k, v in self.html_attrs.items())
        return f"<html{attrs}>"

    @cached_property
    def link_tags(self) -> list[LinkTag]:
        out = []
        for n in self.doc.css("link[rel]"):
            a = n.attributes
            rel = frozenset((a.get("rel") or "").lower().split())
            out.append(LinkTag(rel=rel, href=(a.get("href") or "").strip(),
                               hreflang=(a.get("hreflang") or "").strip() or None, in_head=inside(n, "head")))
        return out

    @cached_property
    def canonicals(self) -> list[LinkTag]:
        return [t for t in self.link_tags if "canonical" in t.rel]

    @cached_property
    def robots(self) -> str | None:
        values = [tx.clean(m.content) for m in self.find_meta(name="robots") + self.find_meta(name="googlebot")]
        values = [v for v in values if v]
        return ", ".join(values) if values else None

    # --- yapılandırılmış veri ---
    @cached_property
    def _jsonld(self) -> tuple[list[JsonLdBlock], list[TypedNode]]:
        blocks: list[JsonLdBlock] = []
        nodes: list[TypedNode] = []
        for i, n in enumerate(self.doc.css("script[type]")):
            if (n.attributes.get("type") or "").strip().lower() != "application/ld+json":
                continue
            raw = (n.text() or "").strip()
            in_head = inside(n, "head")
            try:
                # Katı JSON: Google geçersiz bloğu (ör. sondaki virgül) okumaz; burada da onarılmaz, hata bildirilir.
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                hint = " (sondaki virgül)" if _TRAILING_COMMA.search(raw) else ""
                blocks.append(JsonLdBlock(len(blocks), False,
                                          f"geçersiz JSON{hint}: satır {exc.lineno}, sütun {exc.colno}", in_head))
                continue
            blocks.append(JsonLdBlock(len(blocks), True, None, in_head))
            _walk_jsonld(data, f"jsonld[{i}]", nodes, depth=0)
        return blocks, nodes

    @property
    def jsonld_blocks(self) -> list[JsonLdBlock]:
        return self._jsonld[0]

    @cached_property
    def microdata(self) -> list[TypedNode]:
        out = []
        for i, n in enumerate(self.doc.css("[itemscope][itemtype]")):
            types = tuple(schema_type(t) for t in (n.attributes.get("itemtype") or "").split())
            if types:
                out.append(TypedNode(types, _microdata_props(n), "microdata", f"microdata[{i}]"))
        return out

    @cached_property
    def schema_nodes(self) -> list[TypedNode]:
        return self._jsonld[1] + self.microdata

    def nodes_of(self, types: list[str] | tuple[str, ...]) -> list[TypedNode]:
        if "*" in types:
            return list(self.schema_nodes)
        wanted = {schema_type(t) for t in types}
        return [n for n in self.schema_nodes if wanted & set(n.types)]

    # --- slotlar ve kapsam ---
    def resolve_slot(self, name: str, ctx: Context, *, visible: bool = True) -> tuple[list[LexborNode], SlotInfo]:
        group = ctx.slots.get(name)
        if not group:
            return [], SlotInfo(name, None, "undefined", None)
        origin = "override" if name in ctx.slot_overrides else "default"
        tree = self.vdoc if visible else self.doc
        for alt in split_selector_group(group):
            nodes = _css(tree, alt)
            if nodes:
                return nodes, SlotInfo(name, alt, origin, group)
        return [], SlotInfo(name, None, "missing", group)

    def scope(self, slot: str | None, ctx: Context) -> tuple[LexborNode | None, SlotInfo]:
        """İçerik ölçümü kapsamı. Proje seçicisi eşleşmezse HATA (yapılandırma sorunu); varsayılan eşleşmezse
        ana içerik için üst bilgi/menü/alt bilgi dışındaki gövde kullanılır."""
        if not slot:
            return self.vdoc.body, SlotInfo("body", None, "body", None)
        nodes, info = self.resolve_slot(slot, ctx)
        if nodes:
            return nodes[0], info
        if info.origin == "undefined":
            raise DetectorError(f"'{slot}' slotu tanımlı değil (proje sayfa tipi ayarlarına ekleyin)", "slot_undefined")
        if slot in ctx.slot_overrides:
            raise DetectorError(f"'{slot}' için proje seçicisi sayfada eşleşmedi: {info.configured}", "slot_no_match")
        if slot == "main_content":
            return self.content_doc.body, SlotInfo(slot, None, "fallback", info.configured)
        return None, info

    # --- içerik ---
    def visible_text(self, node: LexborNode | None) -> str:
        return tx.clean(node.text(separator=" ", strip=True)) if node is not None else ""

    def headings(self, node: LexborNode | None) -> list[Heading]:
        if node is None:
            return []
        return [Heading(int(h.tag[1]), tx.clean(h.text(separator=" ", strip=True))) for h in node.css(_HEADING_SEL)]

    def links(self, node: LexborNode | None, ctx: Context | None = None) -> list[Link]:
        if node is None:
            return []
        out = []
        for a in node.css("a[href]"):
            href = (a.attributes.get("href") or "").strip()
            url = self.resolve(href)
            out.append(Link(href=href, url=url, internal=bool(url and self.is_internal(url, ctx)),
                            rel=frozenset((a.attributes.get("rel") or "").lower().split()),
                            text=tx.clean(a.text(separator=" ", strip=True))))
        return out

    def images(self, node: LexborNode | None) -> list[Image]:
        if node is None:
            return []
        out = []
        for img in node.css("img"):
            a = img.attributes
            src = (a.get("src") or a.get("data-src") or "").strip()
            out.append(Image(src=src, alt=a.get("alt") if "alt" in a else None, width=a.get("width"),
                             height=a.get("height"), role=(a.get("role") or "").lower() or None))
        return out

    def faq_pairs(self, node: LexborNode | None, section_patterns: list[Any], min_answer_chars: int) -> list[FaqPair]:
        return _faq_pairs(node, section_patterns, min_answer_chars) if node is not None else []

    # --- özet (Laboratuvar) ---
    def summary(self, ctx: Context) -> dict[str, Any]:
        main: LexborNode | None = self.vdoc.body
        info: SlotInfo | None = None
        if ctx.slots.get("main_content"):
            try:
                main, info = self.scope("main_content", ctx)
            except DetectorError:
                main, info = self.vdoc.body, SlotInfo("main_content", None, "missing", ctx.slots["main_content"])
        links = self.links(main, ctx)
        imgs = self.images(main)
        return {
            "title": self.title, "title_length": tx.visible_len(self.title or ""),
            "meta_description": self.meta_content(name="description"),
            "h1": [h.text for h in self.headings(self.vdoc.body) if h.level == 1],
            "canonical": [c.href for c in self.canonicals], "robots": self.robots,
            "lang": self.html_attrs.get("lang"),
            "og": {m.property: m.content for m in self.metas if m.property and m.property.startswith("og:")},
            "headings": [{"level": h.level, "text": tx.snippet(h.text, 90)} for h in self.headings(main)][:40],
            "schema_types": sorted({t for n in self.schema_nodes for t in n.types}),
            "jsonld_errors": [b.error for b in self.jsonld_blocks if not b.ok],
            "main_content": info.describe() if info else None,
            "word_count": tx.word_count(self.visible_text(main)),
            "links": {"internal": sum(1 for x in links if x.internal),
                      "external": sum(1 for x in links if x.url and not x.internal)},
            "images": {"total": len(imgs), "missing_alt": sum(1 for i in imgs if i.alt is None)},
            "truncated": self.truncated,
        }


def _walk_jsonld(data: Any, path: str, out: list[TypedNode], depth: int) -> None:
    if depth > 12:
        return
    if isinstance(data, list):
        for i, item in enumerate(data):
            _walk_jsonld(item, f"{path}[{i}]", out, depth + 1)
        return
    if not isinstance(data, dict):
        return
    types = _types_of(data)
    if types:
        out.append(TypedNode(types, data, "jsonld", path))
    for k, v in data.items():
        if k in ("@context", "@type", "@id"):
            continue
        if isinstance(v, dict | list):
            _walk_jsonld(v, f"{path}.{k}", out, depth + 1)


def _microdata_props(scope: LexborNode) -> dict[str, Any]:
    props: dict[str, Any] = {}
    for el in scope.css("[itemprop]"):
        # Yalnızca bu kapsama ait özellikler (daha içteki itemscope'un özellikleri o kapsama aittir)
        owner = next((a for a in _ancestors(el) if "itemscope" in a.attributes), None)
        if owner is None or owner.mem_id != scope.mem_id:
            continue
        a = el.attributes
        if "itemscope" in a:
            value: Any = {"@type": [schema_type(t) for t in (a.get("itemtype") or "").split()],
                          **_microdata_props(el)}
        else:
            value = (a.get("content") or a.get("datetime") or a.get("href") or a.get("src")
                     or tx.clean(el.text(separator=" ", strip=True)))
        for name in (a.get("itemprop") or "").split():
            props.setdefault(name, value)
    return props


# --- SSS algılama ------------------------------------------------------------------------------------
def _is_question(text: str) -> bool:
    return 8 <= len(text) <= 250 and text.endswith(_QUESTION_END)


def _answer_after(node: LexborNode, stop_level: int) -> str:
    """Soru öğesinden sonraki kardeşlerin metni (bir sonraki soru/başlığa kadar); kardeş yoksa bir üst düzeye çıkar."""
    for start in (node, node.parent):
        if start is None:
            break
        parts: list[str] = []
        sib = start.next
        while sib is not None:
            if sib.is_element_node:
                tag = sib.tag
                if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and int(tag[1]) <= stop_level:
                    break
                if tag in ("summary", "dt", "details"):
                    break
                parts.append(sib.text(separator=" ", strip=True))
            elif sib.is_text_node:
                parts.append(sib.text() or "")
            sib = sib.next
        answer = tx.clean(" ".join(parts))
        if answer:
            return answer
    return ""


def _faq_pairs(scope: LexborNode, section_patterns: list[Any], min_answer_chars: int) -> list[FaqPair]:
    pairs: list[FaqPair] = []
    seen: set[str] = set()

    def add(q: str, a: str, via: str) -> None:
        key = tx.fold(q)
        if key and key not in seen and len(a) >= min_answer_chars:
            seen.add(key)
            pairs.append(FaqPair(q, tx.snippet(a, 200), via))

    for d in scope.css("details"):
        s = d.css_first("summary")
        if s is None:
            continue
        q = tx.clean(s.text(separator=" ", strip=True))
        a = tx.clean(d.text(separator=" ", strip=True))
        a = a[len(q):].strip() if a.startswith(q) else a
        if q:
            add(q, a, "details")
    for dt in scope.css("dt"):
        q = tx.clean(dt.text(separator=" ", strip=True))
        dd = dt.next
        while dd is not None and not dd.is_element_node:
            dd = dd.next
        if q and dd is not None and dd.tag == "dd":
            add(q, tx.clean(dd.text(separator=" ", strip=True)), "dl")

    # SSS bölümü başlıkları ("Sıkça Sorulan Sorular"): bölüm içindeki alt başlıklar '?' olmasa da sorudur.
    in_section_level: int | None = None
    for h in scope.css(_HEADING_SEL + ", button, [itemprop=name]"):
        tag = h.tag
        q = tx.clean(h.text(separator=" ", strip=True))
        if not q:
            continue
        level = int(tag[1]) if tag in ("h1", "h2", "h3", "h4", "h5", "h6") else 7
        if level <= 6:
            if any(p.search(v, timeout=0.1) for p in section_patterns for v in tx.lower_variants(q)):
                in_section_level = level
                continue
            if in_section_level is not None and level <= in_section_level:
                in_section_level = None
        if _is_question(q) or (in_section_level is not None and level > in_section_level and len(q) >= 8):
            add(q, _answer_after(h, min(level, 6)), "heading" if level <= 6 else tag)
    return pairs
