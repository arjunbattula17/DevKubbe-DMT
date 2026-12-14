# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kişisel iz denetimi (açık kaynak hazırlığı, Faz 90).

Desenler `docs/internal/kisisel-desenler.txt`'tedir (müşteri adları içerdiği için açık depoya girmez); dosya yoksa
denetim atlanır. Taranan: git'in izlediği metin dosyaları; dışa aktarılmayan klasörler (EXCLUDED) taranmaz.

    python scripts/check_personal_traces.py            # özet + ilk bulgular
    python scripts/check_personal_traces.py --all      # tüm bulgular
    python scripts/check_personal_traces.py --root DIR # git deposu olmayan bir ağacı (dışa aktarma çıktısı) tara
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = ROOT / "docs" / "internal" / "kisisel-desenler.txt"
# Açık depoya hiç girmeyen yollar (scripts/export_public.py ile aynı liste).
EXCLUDED = ("scratch/", ".claude/", "docs/phases/", "docs/plans/", "docs/internal/", "docs/guvenlik-denetimi",
            "core/src/pcc/db/migrations/0", "DEVKUBBE_", "CLAUDE.md")
BINARY = {".png", ".jpg", ".jpeg", ".webp", ".ico", ".icns", ".gif", ".woff", ".woff2", ".ttf", ".exe", ".zip",
          ".db", ".lock"}


def load_patterns(path: Path = PATTERNS) -> tuple[list[re.Pattern[str]], list[str]]:
    pats: list[re.Pattern[str]] = []
    allow: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("## izin:"):
            allow.append(s.removeprefix("## izin:").split("#")[0].strip())
        elif s and not s.startswith("#"):
            pats.append(re.compile(s, re.I))
    return pats, allow


def tracked(root: Path) -> list[str]:
    if (root / ".git").exists():
        out = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, check=True,
                             stdin=subprocess.DEVNULL, encoding="utf-8")
        return out.stdout.splitlines()
    return [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def scan(root: Path, pats: list[re.Pattern[str]], allow: list[str]) -> list[tuple[str, int, str]]:
    hits: list[tuple[str, int, str]] = []
    for rel in tracked(root):
        if rel.startswith(EXCLUDED) or Path(rel).suffix.lower() in BINARY or "node_modules/" in rel:
            continue
        if any(fnmatch.fnmatch(rel, a) for a in allow):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for no, line in enumerate(text.splitlines(), 1):
            for p in pats:
                if p.search(line):
                    hits.append((rel, no, line.strip()[:160]))
                    break
    return hits


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Kişisel iz denetimi")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args()
    if not PATTERNS.is_file():
        print("Desen dosyası yok; kişisel iz denetimi atlandı.")
        return 0
    pats, allow = load_patterns()
    hits = scan(args.root, pats, allow)
    if not hits:
        print("Kişisel iz yok.")
        return 0
    files: dict[str, int] = {}
    for rel, _, _ in hits:
        files[rel] = files.get(rel, 0) + 1
    print(f"Kişisel iz: {len(hits)} satır, {len(files)} dosya")
    for rel, n in sorted(files.items(), key=lambda x: -x[1])[: None if args.all else 40]:
        print(f"  {n:4d}  {rel}")
    if args.all:
        for rel, no, line in hits:
            print(f"{rel}:{no}: {line}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
