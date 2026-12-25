# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Açık depo için temiz ağaç üretir (Faz 96).

    python scripts/export_public.py --out D:/devkubbe-export          # kopyala + denetle
    python scripts/export_public.py --out ... --commit "DevKubbe 0.9.0"            # + yeni depo, tek commit

Kaynak: bu deponun git'te izlenen dosyaları (önce commit edin). Dışarıda kalanlar `EXCLUDED`'dadır: deneme çıktıları,
iç kayıtlar ve faz raporları, kişisel takvim, baseline'a katlanmış eski migration'lar (0046/0047 kişisel kayıt taşır).
`CLAUDE.md` açık depoda kısa bir yönlendirmedir (`@AGENTS.md`); buradaki kişisel kurallar yeni klonda git dışı
`CLAUDE.local.md` olarak durur. Kopyadan sonra kişisel iz taraması (`check_personal_traces.py`) ve varsa gitleaks
çalışır; bulgu varsa betik durur, commit atılmaz.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_personal_traces as traces  # noqa: E402

EXCLUDED_PREFIXES = (
    "scratch/", ".claude/", "docs/phases/", "docs/plans/", "docs/internal/", "docs/deploy/", "docs/tasarim/",
    "docs/guvenlik-denetimi", "docs/ekip-ortak-kullanim.md",
)
EXCLUDED_FILES = {"CLAUDE.md"}
LEGACY_MIGRATION = re.compile(r"^core/src/pcc/db/migrations/(\d{4})_[a-z0-9_]+\.sql$")
# İlk açık sürümün (0.9.0) veritabanı numarası: sonrakiler baseline'a katlansa da açık depoda kalır, yoksa eski açık
# kurulumlar güncellenemez.
FIRST_PUBLIC_VERSION = 65
PUBLIC_CLAUDE_MD = "# DevKubbe — instructions for AI coding agents\n\n@AGENTS.md\n"
GITIGNORE_EXTRA = "\n# Local, never committed: personal agent rules and per-checkout calendar files\nCLAUDE.local.md\n.claude/\n"


def baseline_version() -> int:
    head = (ROOT / "core" / "src" / "pcc" / "db" / "baseline.sql").read_text(encoding="utf-8")[:300]
    m = re.search(r"^-- baseline-version: (\d+)", head, re.M)
    if not m:
        raise SystemExit("baseline.sql başlığı okunamadı")
    return int(m.group(1))


def tracked() -> list[str]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, encoding="utf-8",
                         check=True, stdin=subprocess.DEVNULL)
    return out.stdout.splitlines()


def dirty() -> list[str]:
    out = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True,
                         encoding="utf-8", check=True, stdin=subprocess.DEVNULL)
    return [ln for ln in out.stdout.splitlines() if not ln[3:].startswith(EXCLUDED_PREFIXES)]


def selected(files: list[str], last: int) -> list[str]:
    keep = []
    for rel in files:
        if rel.startswith(EXCLUDED_PREFIXES) or rel in EXCLUDED_FILES:
            continue
        m = LEGACY_MIGRATION.match(rel)
        if m and int(m.group(1)) <= last:
            continue
        keep.append(rel)
    return keep


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Açık depo ağacını üretir")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--commit", help="yeni git deposu açıp bu mesajla tek commit at")
    ap.add_argument("--allow-dirty", action="store_true", help="commit edilmemiş değişikliklere rağmen devam et")
    ap.add_argument("--base-remote", help="açık depo adresi; içinde commit varsa yeni commit onun üstüne atılır")
    ap.add_argument("--author-name", default="Kubilay Tınmaz")
    ap.add_argument("--author-email", default="74639775+kubilaytinmaz@users.noreply.github.com",
                    help="açık commit'in e-postası (varsayılan: GitHub noreply adresi)")
    args = ap.parse_args()
    out: Path = args.out.resolve()
    if out == ROOT or ROOT in out.parents:
        print("HATA: çıktı klasörü bu deponun içinde olamaz")
        return 1
    if dirty() and not args.allow_dirty:
        print("HATA: commit edilmemiş değişiklik var (yalnız git'teki hâl dışa aktarılır). Önce commit edin.")
        return 1
    if out.exists() and any(out.iterdir()):
        print(f"HATA: çıktı klasörü boş değil: {out}")
        return 1
    files = selected(tracked(), min(baseline_version(), FIRST_PUBLIC_VERSION))
    for rel in files:
        src = ROOT / rel
        if not src.is_file():
            continue
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    # Baseline sonrası migration yoksa klasör yine bulunmalı (paketleme ve migrate onu arar).
    mig = out / "core" / "src" / "pcc" / "db" / "migrations"
    mig.mkdir(parents=True, exist_ok=True)
    (mig / ".gitkeep").write_text("", encoding="utf-8")
    (out / "CLAUDE.md").write_text(PUBLIC_CLAUDE_MD, encoding="utf-8", newline="\n")
    gi = out / ".gitignore"
    gi.write_text(gi.read_text(encoding="utf-8") + GITIGNORE_EXTRA, encoding="utf-8", newline="\n")
    print(f"{len(files)} dosya kopyalandı → {out}")

    if traces.PATTERNS.is_file():
        pats, allow = traces.load_patterns()
        hits = traces.scan(out, pats, allow)
        if hits:
            print(f"DURDU: kişisel iz bulundu ({len(hits)} satır):")
            for rel, no, line in hits[:40]:
                print(f"  {rel}:{no}: {line}")
            return 1
        print("Kişisel iz taraması: temiz")
    else:
        print("UYARI: kişisel iz desen dosyası yok; tarama yapılmadı")

    if shutil.which("gitleaks"):
        res = subprocess.run(["gitleaks", "dir", str(out), "--no-banner", "--redact"], stdin=subprocess.DEVNULL)
        if res.returncode != 0:
            print("DURDU: gitleaks bulgu verdi")
            return 1
        print("gitleaks: temiz")
    else:
        print("UYARI: gitleaks kurulu değil; CI'da ilk push'ta taranır")

    if args.commit:
        # Açık commit'te kişisel e-posta görünmesin: GitHub'ın gizli (noreply) adresi kullanılır.
        ident = ["-c", f"user.name={args.author_name}", "-c", f"user.email={args.author_email}"]

        def git(*a: str) -> None:
            subprocess.run(["git", "-C", str(out), *ident, *a], check=True, stdin=subprocess.DEVNULL)

        git("init", "-b", "main")
        if args.base_remote:
            # GitHub depo açılırken ilk commit'i (LICENSE/README) koyduysa onun üstüne yazılır; force push gerekmez.
            git("fetch", "--depth", "1", args.base_remote, "main")
            git("reset", "-q", "FETCH_HEAD")
            git("remote", "add", "origin", args.base_remote)
        git("add", "-A")
        git("commit", "-q", "-s", "-m", args.commit)
        print(f"Yeni depo hazır (tek commit): {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
