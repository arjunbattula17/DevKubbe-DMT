# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kişisel iz denetimi (açık kaynak hazırlığı, Faz 90).

Desenler `docs/internal/kisisel-desenler.txt`'tedir (müşteri adları içerdiği için açık depoya girmez); dosya yoksa
denetim atlanır. Bu bilgisayardaki DevKubbe veritabanında kayıtlı projelerin adı, kısa adı ve alan adı da (salt okunur
okunarak) desene eklenir: listeye yazılması unutulan yeni proje açık depoya sızmaz. Taranan: git'in izlediği metin
dosyaları; bu depoda dışa aktarılmayan yollar taranmaz, dışa aktarma çıktısında (`--root`) her dosya taranır.

    python scripts/check_personal_traces.py            # özet + ilk bulgular
    python scripts/check_personal_traces.py --all      # tüm bulgular
    python scripts/check_personal_traces.py --root DIR # git deposu olmayan bir ağacı (dışa aktarma çıktısı) tara
"""

from __future__ import annotations

import argparse
import contextlib
import fnmatch
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = ROOT / "docs" / "internal" / "kisisel-desenler.txt"
# Açık depoya hiç girmeyen yollar (scripts/export_public.py ile aynı liste).
EXCLUDED = ("scratch/", ".claude/", "docs/phases/", "docs/plans/", "docs/internal/", "docs/guvenlik-denetimi",
            "DEVKUBBE_", "CLAUDE.md")
# İlk açık sürümün (0.9.0) veritabanı numarası: bundan sonraki migration'lar açık depoya girer, yani taranır.
FIRST_PUBLIC_VERSION = 65
LEGACY_MIGRATION = re.compile(r"^core/src/pcc/db/migrations/(\d{4})_[a-z0-9_]+\.sql$")
BINARY = {".png", ".jpg", ".jpeg", ".webp", ".ico", ".icns", ".gif", ".woff", ".woff2", ".ttf", ".exe", ".zip",
          ".db", ".lock"}


# Satır sonu + sonraki satırın yorum işareti: iki satıra bölünmüş ad satır satır taramada görünmez.
WRAP = re.compile(r"\s*\n\s*(?:#+|//+|\*+|--|<!--)?\s*")


def project_patterns() -> list[re.Pattern[str]]:
    """Yerel DevKubbe'de kayıtlı projelerin adları; veritabanı yoksa ya da okunamazsa boş liste."""
    base = os.environ.get("LOCALAPPDATA")
    db = Path(base) / "ProjectControlCenter" / "data" / "pcc.db" if base else None
    if db is None or not db.is_file():
        return []
    names: set[str] = set()
    with contextlib.suppress(sqlite3.Error):
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        with contextlib.closing(conn):
            for row in conn.execute("SELECT name, slug, primary_domain FROM projects"):
                names |= {str(v).strip() for v in row if v and len(str(v).strip()) >= 5}
    return [re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])", re.I) for n in sorted(names)]


def load_patterns(path: Path = PATTERNS) -> tuple[list[re.Pattern[str]], list[str]]:
    pats: list[re.Pattern[str]] = []
    allow: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("## izin:"):
            allow.append(s.removeprefix("## izin:").split("#")[0].strip())
        elif s and not s.startswith("#"):
            pats.append(re.compile(s, re.I))
    return pats + project_patterns(), allow


def skipped(rel: str) -> bool:
    m = LEGACY_MIGRATION.match(rel)
    return rel.startswith(EXCLUDED) or bool(m and int(m.group(1)) <= FIRST_PUBLIC_VERSION)


def tracked(root: Path) -> list[str]:
    if (root / ".git").exists():
        out = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, check=True,
                             stdin=subprocess.DEVNULL, encoding="utf-8")
        return out.stdout.splitlines()
    return [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def scan(root: Path, pats: list[re.Pattern[str]], allow: list[str]) -> list[tuple[str, int, str]]:
    """Bulgular (dosya, satır, metin). Dosya adları da taranır (satır 0)."""
    hits: list[tuple[str, int, str]] = []
    for rel in tracked(root):
        if (root == ROOT and skipped(rel)) or Path(rel).suffix.lower() in BINARY or "node_modules/" in rel:
            continue
        if any(fnmatch.fnmatch(rel, a) for a in allow):
            continue
        if any(p.search(rel) for p in pats):
            hits.append((rel, 0, "(dosya adı)"))
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        found: set[int] = set()
        for no, line in enumerate(text.splitlines(), 1):
            for i, p in enumerate(pats):
                if p.search(line):
                    hits.append((rel, no, line.strip()[:160]))
                    found.add(i)
                    break
        joined = WRAP.sub(" ", text)
        for i, p in enumerate(pats):
            if i not in found and (m := p.search(joined)):
                hits.append((rel, 0, f"(iki satıra bölünmüş) {joined[max(0, m.start() - 40):m.end() + 40]}"))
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
