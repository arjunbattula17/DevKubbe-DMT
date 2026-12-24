# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Çekirdeğin kullanıcıya dönen Türkçe metin kalıplarını çıkarır (Faz 92).

    uv run --project core python scripts/extract_core_messages.py            # yeni kalıpları en.json'a boş ekler
    uv run --project core python scripts/extract_core_messages.py --check    # çevrilmemiş kalıp varsa hata (CI)

Kalıp: kaynakta Türkçe harf içeren dize sabitleri ve f-string'ler; f-string ifadeleri `{}` olur. Çeviri kataloğu
`core/src/pcc/locales/en.json` ({"tr kalıbı": "en kalıbı"}); çalışma anında `pcc.i18n.translate` kalıbı eşleyip
`{}` yerlerini aynı sırayla doldurur. Docstring, yorum, log ve test dizeleri alınmaz.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "core" / "src" / "pcc"
CATALOG = SRC / "locales" / "en.json"
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]|\b(ve|ile|için|yok|bulunamadı|gerekli|geçersiz|değil|olmalı)\b")
SKIP_DIRS = {"locales", "rules/suite", "strategy/builtin"}
LOG_FUNCS = {"debug", "info", "warning", "error", "exception", "critical", "log"}


def _template(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value.replace("{", "{{").replace("}", "}}"))
            else:
                parts.append("{}")
        return "".join(parts)
    return None


class _Collector(ast.NodeVisitor):
    def __init__(self) -> None:
        self.found: set[str] = set()
        self._skip: set[int] = set()

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
        if "prompt" in node.name.lower() or "istem" in node.name.lower():
            # Claude/Ollama istemleri çevrilmez; dil yönergesi istemin başına eklenir (pcc.i18n.prompt_language).
            self._skip_tree(node)
            return
        body = getattr(node, "body", [])
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            self._skip.add(id(body[0].value))
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def visit_Module(self, node: ast.Module) -> None:
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            self._skip.add(id(node.body[0].value))
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        # İstemler ve model çıktısı kalıpları (ör. Whisper'ın uydurma cümleleri) kullanıcı metni değildir.
        skip = ("PROMPT", "HALLUCINATION")
        if any(any(k in n.upper() for k in skip) or n.upper().strip("_") == "SYSTEM" for n in names):
            self._skip_tree(node)
            return
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr in LOG_FUNCS and isinstance(f.value, ast.Name) and \
                f.value.id in {"log", "logger", "logging", "_log"}:
            for a in node.args:
                self._skip_tree(a)
        self.generic_visit(node)

    def _skip_tree(self, node: ast.AST) -> None:
        for n in ast.walk(node):
            self._skip.add(id(n))

    def visit_JoinedStr(self, node: ast.JoinedStr) -> None:
        if id(node) not in self._skip:
            t = _template(node)
            if t and TURKISH.search(t) and t.strip("{} "):
                self.found.add(t)
        for v in node.values:
            self._skip.add(id(v))
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if id(node) in self._skip or not isinstance(node.value, str):
            return
        t = node.value.replace("{", "{{").replace("}", "}}")
        if TURKISH.search(t) and "\n" not in t.strip() and len(t) < 600:
            self.found.add(t)


def collect() -> set[str]:
    out: set[str] = set()
    for p in SRC.rglob("*.py"):
        rel = p.relative_to(SRC).as_posix()
        if any(rel.startswith(d) for d in SKIP_DIRS):
            continue
        c = _Collector()
        c.visit(ast.parse(p.read_text(encoding="utf-8")))
        out |= c.found
    return {s for s in out if s.strip()}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Çekirdek metin kalıplarını çıkarır")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    found = collect()
    catalog: dict[str, str] = json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.is_file() else {}
    missing = sorted(t for t in found if not catalog.get(t))
    if args.check:
        if missing:
            print(f"Çevrilmemiş çekirdek metni: {len(missing)} (scripts/extract_core_messages.py ile ekleyin)")
            for t in missing[:20]:
                print("  ", t[:120])
            return 1
        print(f"Çekirdek metinleri çevrili: {len(found)} kalıp")
        return 0
    for t in missing:
        catalog.setdefault(t, "")
    CATALOG.parent.mkdir(parents=True, exist_ok=True)
    CATALOG.write_text(json.dumps(dict(sorted(catalog.items())), ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8", newline="\n")
    print(f"{len(found)} kalıp bulundu, {len(missing)} yeni (boş) eklendi → {CATALOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
