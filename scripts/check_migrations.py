# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Migration denetimi (Faz 46, CI ve scripts\\check.ps1).

1. Dosya adları `NNNN_ad.sql`, numaralar tekrarsız ve boşluksuz (iki kişi aynı anda `0035_...` açarsa yakalanır).
2. `--base <git-ref>` verilirse: o dala göre var olan migration dosyası DEĞİŞTİRİLMİŞ/SİLİNMİŞ/yeniden adlandırılmışsa
   hata (CLAUDE.md: uygulanmış migration asla düzenlenmez; değişiklik = yeni numara).

Çıkış kodu 0 = geçti. Çıktı Türkçedir.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIG = ROOT / "core" / "src" / "pcc" / "db" / "migrations"
NAME = re.compile(r"(\d{4})_[a-z0-9_]+\.sql")


def main() -> int:
    ap = argparse.ArgumentParser(description="Migration dosyalarını denetler")
    ap.add_argument("--base", help="karşılaştırılacak git dalı/commit (ör. origin/main)")
    args = ap.parse_args()
    errors: list[str] = []
    files = sorted(p.name for p in MIG.glob("*.sql"))
    nums: dict[int, list[str]] = {}
    for name in files:
        m = NAME.fullmatch(name)
        if not m:
            errors.append(f"Geçersiz migration adı: {name} (beklenen: 0001_kisa_ad.sql)")
            continue
        nums.setdefault(int(m.group(1)), []).append(name)
    for _n, names in sorted(nums.items()):
        if len(names) > 1:
            errors.append(f"Aynı numaralı migration'lar: {', '.join(names)} — birleştirmeden önce yeniden numaralayın")
    base = ROOT / "core" / "src" / "pcc" / "db" / "baseline.sql"
    head = None
    if base.is_file():
        head = re.search(r"^-- baseline-version: (\d+)", base.read_text(encoding="utf-8")[:300], re.M)
    covered = int(head.group(1)) if head else 0
    if head is None and base.is_file():
        errors.append("baseline.sql başlığında baseline-version satırı yok")
    if nums:
        # Baseline'ın kapsadığı eski dosyalar açık depoda bulunmaz: numaralar baseline'dan sonra boşluksuz sürer.
        start = 1 if 1 in nums else covered + 1
        missing = sorted(set(range(start, max(nums) + 1)) - set(nums))
        if missing:
            errors.append("Eksik migration numarası: " + ", ".join(f"{n:04d}" for n in missing))
    if args.base:
        out = subprocess.run(["git", "-C", str(ROOT), "diff", "--name-status", f"{args.base}...HEAD", "--",
                              "core/src/pcc/db/migrations"], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, check=False)
        if out.returncode != 0:
            errors.append(f"git diff çalışmadı: {out.stderr.strip()[:200]}")
        for line in out.stdout.splitlines():
            status, _, path = line.partition("\t")
            if status and status[0] != "A":
                errors.append(f"Uygulanmış migration değiştirilmiş ({status}): {path} — yeni numaralı migration açın")
    if errors:
        print("Migration denetimi BAŞARISIZ:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"Migration denetimi geçti: {len(files)} dosya, son numara {max(nums):04d}" if nums else "Migration yok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
