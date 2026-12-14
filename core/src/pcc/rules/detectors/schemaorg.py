# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yapılandırılmış veri dedektörleri (JSON-LD — @graph ve iç içe düğümler dahil — ve microdata)."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

from pcc.rules import text as tx
from pcc.rules.detectors import detector
from pcc.rules.model import FAIL, PASS, WARN, Context, Outcome
from pcc.rules.page import Page, TypedNode, schema_type
from pcc.rules.params import FieldCheck, SchemaFieldPresentParams, SchemaTypePresentParams

_VISIBLE_TYPES = ("FAQPage", "QAPage")


def _faq_questions(node: TypedNode) -> list[str]:
    entities = node.data.get("mainEntity") or []
    if isinstance(entities, dict):
        entities = [entities]
    out = []
    for e in entities if isinstance(entities, list) else []:
        if isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"].strip():
            out.append(tx.clean(e["name"]))
    return out


@detector("schema_type_present")
def schema_type_present(page: Page, p: SchemaTypePresentParams, ctx: Context) -> Outcome:
    blocks = page.jsonld_blocks
    invalid = [b for b in blocks if not b.ok]
    nodes = [n for n in page.schema_nodes if n.source in p.sources]
    present = sorted({t for n in nodes for t in n.types})
    measured: dict[str, Any] = {"types": present, "invalid_jsonld": len(invalid)}
    if p.require_valid_json and invalid:
        return Outcome(FAIL, f"{len(invalid)} JSON-LD bloğu geçersiz ({invalid[0].error})", measured,
                       reason="invalid_json")
    if "*" in p.types:
        if not present:
            return Outcome(FAIL, "Yapılandırılmış veri (JSON-LD/microdata) yok", measured, reason="missing")
        return Outcome(PASS, f"Şema tipleri: {', '.join(present[:8])}", measured)
    wanted = [schema_type(t) for t in p.types]
    missing = [t for t in wanted if t not in present]
    ok = not missing if p.mode == "all" else len(missing) < len(wanted)
    if not ok:
        found = f" (bulunan: {', '.join(present[:6])})" if present else ""
        return Outcome(FAIL, f"{' / '.join(missing)} şeması yok{found}", measured, reason="missing")
    if p.must_match_visible:
        visible = tx.fold(page.visible_text(page.vdoc.body))
        for node in page.nodes_of([t for t in wanted if t in _VISIBLE_TYPES]):
            questions = _faq_questions(node)
            if not questions:
                return Outcome(FAIL, f"{node.types[0]} şemasında soru yok", measured, reason="empty")
            hidden = [q for q in questions if tx.fold(q) not in visible]
            measured["questions"] = len(questions)
            if hidden:
                return Outcome(FAIL, f"Şemadaki {len(hidden)}/{len(questions)} soru sayfada görünmüyor "
                                     "(Google görünmeyen işaretlemeyi kabul etmez)", measured,
                               tuple({"question": q} for q in hidden[:5]), reason="not_visible")
        return Outcome(PASS, f"{', '.join(t for t in wanted if t in present)} şeması var ve sorular sayfada görünüyor",
                       measured)
    return Outcome(PASS, f"{', '.join(t for t in wanted if t in present)} şeması var", measured)


def _get(data: Any, path: list[str]) -> Any:
    """'author.name' gibi yolları izler. Listede ilk uygun öğeyi alır; metin değer (ör. author: 'Ad')
    ad/adres olarak kabul edilir."""
    if not path:
        return data
    if isinstance(data, list):
        for item in data:
            v = _get(item, path)
            if _present(v):
                return v
        return None
    if isinstance(data, dict):
        return _get(data.get(path[0]), path[1:])
    if isinstance(data, str) and path == ["name"]:
        return data
    if isinstance(data, str) and path == ["url"]:
        return data
    return None


def _present(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, list | dict):
        return bool(v)
    return True


_DEFAULT_SEVERITY = {"iso8601": FAIL, "iso8601_tz": WARN, "order": FAIL, "non_empty": FAIL}


def _check(node: TypedNode, check: FieldCheck) -> list[str]:
    problems: list[str] = []
    kind = check.kind
    if kind == "order":
        parsed = []
        for f in check.fields:
            v = _get(node.data, f.split("."))
            parsed.append((f, tx.parse_datetime(v) if isinstance(v, str) else None))
        for (fa, a), (fb, b) in pairwise(parsed):
            if a and b and a[0] > b[0]:
                problems.append(f"{fa} ({a[0].date()}) {fb} ({b[0].date()}) tarihinden sonra")
        return problems
    for f in check.fields:
        v = _get(node.data, f.split("."))
        if kind == "non_empty":
            if not _present(v):
                problems.append(f"{f} boş")
            continue
        if not _present(v):
            continue  # eksik alan zaten ayrıca bildirilir
        parsed = tx.parse_datetime(v) if isinstance(v, str) else None
        if parsed is None:
            problems.append(f"{f} ISO 8601 tarih değil: {tx.snippet(str(v), 40)}")
        elif kind == "iso8601_tz" and not parsed[1]:
            problems.append(f"{f} saat dilimi belirtilmemiş ({v})")
    return problems


@detector("schema_field_present")
def schema_field_present(page: Page, p: SchemaFieldPresentParams, ctx: Context) -> Outcome:
    nodes = page.nodes_of(p.types)
    if not nodes:
        return Outcome(FAIL, f"{' / '.join(p.types)} şeması yok", {"missing": list(p.fields)}, reason="no_node")

    def score(n: TypedNode) -> int:
        return sum(1 for f in p.fields if _present(_get(n.data, f.split("."))))

    node = max(nodes, key=score)  # birden çok düğümde en eksiksiz olanı
    missing = [f for f in p.fields if not _present(_get(node.data, f.split(".")))]
    fails: list[str] = []
    warns: list[str] = []
    for check in p.checks:
        problems = _check(node, check)
        if problems:
            (fails if (check.on_fail or _DEFAULT_SEVERITY[check.kind]) == FAIL else warns).extend(problems)
    name = node.types[0]
    measured = {"type": name, "missing": missing, "nodes": len(nodes)}
    fields = sorted(k for k in node.data if not k.startswith("@"))[:20]
    evidence = ({"type": name, "source": node.source, "fields": fields},)
    if missing or fails:
        parts = ([f"eksik alanlar: {', '.join(missing)}"] if missing else []) + fails
        return Outcome(FAIL, f"{name} şeması: " + "; ".join(parts), measured, evidence, reason="fields")
    if warns:
        return Outcome(WARN, f"{name} şeması: " + "; ".join(warns), measured, evidence, reason="checks")
    return Outcome(PASS, f"{name} şemasında gerekli alanlar var ({', '.join(p.fields)})", measured, evidence)
