# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sürüm numarasını bütün dosyalarda birlikte değiştirir / denetler.

    python scripts/bump_version.py 0.9.0      # yaz
    python scripts/bump_version.py --check    # hepsi aynı mı (CI)

Dosyalar: kök ve masaüstü package.json, tauri.conf.json, Cargo.toml + Cargo.lock (yalnız uygulama paketi),
pyproject.toml + uv.lock (yalnız pcc-core), pcc/__init__.py, docker-compose.yml. Satır sonları ve kodlama korunur.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?$")
V = r"(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)"

# (dosya, desen) — desenin 1. grubu sürümün önü, 2. grubu sürüm, 3. grubu arkası; her desen dosyada tam bir kez eşleşir.
TARGETS: list[tuple[str, str]] = [
    ("package.json", r'(\n  "version": ")' + V + r'(")'),
    ("apps/desktop/package.json", r'(\n  "version": ")' + V + r'(")'),
    ("apps/desktop/src-tauri/tauri.conf.json", r'(\n  "version": ")' + V + r'(")'),
    ("apps/desktop/src-tauri/Cargo.toml", r'(\[package\][^\[]*?\nversion = ")' + V + r'(")'),
    ("apps/desktop/src-tauri/Cargo.lock", r'(name = "project-control-center"\r?\nversion = ")' + V + r'(")'),
    ("core/pyproject.toml", r'(\[project\][^\[]*?\nversion = ")' + V + r'(")'),
    ("core/uv.lock", r'(name = "pcc-core"\r?\nversion = ")' + V + r'(")'),
    ("core/src/pcc/__init__.py", r'(__version__ = ")' + V + r'(")'),
    ("docker-compose.yml", r'(image: pcc-sunucu:\$\{PCC_VERSION:-)' + V + r'(\})'),
]


def read(rel: str) -> str:
    return (ROOT / rel).read_bytes().decode("utf-8")


def current() -> dict[str, str]:
    out: dict[str, str] = {}
    for rel, pat in TARGETS:
        found = re.findall(pat, read(rel), flags=re.S)
        if len(found) != 1:
            raise SystemExit(f"{rel}: sürüm satırı bulunamadı ya da birden çok ({len(found)})")
        out[rel] = found[0][1]
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Sürüm numarasını bütün dosyalarda eşler")
    ap.add_argument("version", nargs="?", help="yeni sürüm (ör. 0.9.0)")
    ap.add_argument("--check", action="store_true", help="yalnız denetle: bütün dosyalar aynı sürümde mi")
    args = ap.parse_args()
    now = current()
    if args.check or not args.version:
        values = set(now.values())
        if len(values) == 1:
            print(f"Sürüm tutarlı: {values.pop()}")
            return 0
        for rel, v in now.items():
            print(f"  {v}  {rel}")
        print("HATA: dosyalardaki sürümler farklı")
        return 1
    if not VERSION.fullmatch(args.version):
        print(f"HATA: geçersiz sürüm: {args.version} (beklenen: 1.2.3)")
        return 1
    for rel, pat in TARGETS:
        text = read(rel)
        new = re.sub(pat, lambda m: m.group(1) + args.version + m.group(3), text, count=1, flags=re.S)
        (ROOT / rel).write_bytes(new.encode("utf-8"))
    print(f"Sürüm {', '.join(sorted(set(now.values())))} → {args.version} ({len(TARGETS)} dosya)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
