# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Açık depo için temiz ağaç üretir (Faz 96).

    python scripts/export_public.py --out D:/cikti                    # kopyala + denetle, hiçbir şey gönderme
    python scripts/export_public.py --out D:/cikti --base-remote URL --commit "..." --push   # + açık depoya gönder
    python scripts/export_public.py --base-remote URL --import        # açık depodaki katkıları bu depoya al

Kaynak: bu deponun git'te izlenen dosyaları (önce commit edin). Dışarıda kalanlar `EXCLUDED`'dadır: deneme çıktıları,
iç kayıtlar ve faz raporları, kişisel takvim, baseline'a katlanmış eski migration'lar (0046/0047 kişisel kayıt taşır).
`CLAUDE.md` açık depoda kısa bir yönlendirmedir (`@AGENTS.md`); buradaki kişisel kurallar yeni klonda git dışı
`CLAUDE.local.md` olarak durur. Kopyadan sonra kişisel iz taraması (`check_personal_traces.py`), yasak dosya türü
denetimi ve gitleaks çalışır; bulgu varsa ya da bir denetim yapılamıyorsa betik durur, commit atılmaz.

Aktarım açık deponun ağacını bu deponunkiyle değiştirir. Orada birleştirilen katkılar (Pull Request) ezilmesin diye son
aktarılan commit `STATE` dosyasında tutulur: açık depo o zamandan beri ilerlediyse betik durur, önce `--import` istenir.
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
# Açık depoda işi olmayan türler: veritabanı, anahtar, ortam dosyası, kurulum dosyası, arşiv, günlük.
FORBIDDEN = re.compile(r"\.(db|db-wal|sqlite3?|p8|pem|key|p12|pfx|jks|keystore|exe|msi|zip|7z|bundle|log)$"
                       r"|(^|/)\.env(\.[^/]*)?$", re.I)
STATE = ROOT / "docs" / "internal" / "acik-depo-son.txt"
PUBLIC_REF = "refs/acik-depo/main"
PUBLIC_CLAUDE_MD = "# DevKubbe — instructions for AI coding agents\n\n@AGENTS.md\n"
GITIGNORE_EXTRA = ("\n# Local, never committed: personal agent rules and per-checkout calendar files\n"
                   "CLAUDE.local.md\n.claude/\n")


def baseline_version() -> int:
    head = (ROOT / "core" / "src" / "pcc" / "db" / "baseline.sql").read_text(encoding="utf-8")[:300]
    m = re.search(r"^-- baseline-version: (\d+)", head, re.M)
    if not m:
        raise SystemExit("baseline.sql başlığı okunamadı")
    return int(m.group(1))


def git(*args: str, root: Path | None = None) -> str:
    return subprocess.run(["git", "-C", str(root or ROOT), *args], capture_output=True, text=True, encoding="utf-8",
                          check=True, stdin=subprocess.DEVNULL).stdout


def dirty() -> list[str]:
    return [ln for ln in git("status", "--porcelain").splitlines() if not ln[3:].startswith(EXCLUDED_PREFIXES)]


def selected(files: list[str], last: int) -> list[str]:
    keep = []
    for rel in files:
        if rel.startswith(EXCLUDED_PREFIXES) or rel in EXCLUDED_FILES:
            continue
        m = traces.LEGACY_MIGRATION.match(rel)
        if m and int(m.group(1)) <= last:
            continue
        keep.append(rel)
    return keep


def public_head(remote: str) -> str:
    git("fetch", "-q", "--no-tags", remote, f"+refs/heads/main:{PUBLIC_REF}")
    return git("rev-parse", PUBLIC_REF).strip()


def last_exported() -> str:
    return STATE.read_text(encoding="utf-8").strip() if STATE.is_file() else ""


def save_state(sha: str) -> None:
    STATE.write_text(sha + "\n", encoding="utf-8", newline="\n")


def import_public(remote: str) -> int:
    """Son aktarımdan sonra açık depoya giren değişiklikleri çalışma ağacına ve indekse uygular; commit atmaz."""
    head, last = public_head(remote), last_exported()
    if head == last:
        print("Açık depoda alınacak yeni değişiklik yok.")
        return 0
    if not last:
        print(f"HATA: {STATE.name} yok; hangi açık commit'ten sonrasının alınacağı bilinmiyor")
        return 1
    if dirty():
        print("HATA: commit edilmemiş değişiklik var; önce commit edin")
        return 1
    # .gitignore ve CLAUDE.md açık depoda bilerek farklıdır.
    patch = subprocess.run(["git", "-C", str(ROOT), "diff", "--binary", last, head, "--", ".", ":!CLAUDE.md",
                            ":!.gitignore"], capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
    print(git("log", "--format=%h %an: %s", f"{last}..{head}"))
    if patch:
        res = subprocess.run(["git", "-C", str(ROOT), "apply", "--3way", "--index"], input=patch)
        if res.returncode != 0:
            print("Yama temiz uygulanamadı. `git status` ile bakın: çakışma işaretlerini çözün; hiçbir dosya"
                  f" değişmediyse farkı elle alın (git diff {last[:8]} {head[:8]})."
                  f" Bitince {STATE.name} içine {head} yazın.")
            return 1
    save_state(head)
    print("Alındı. Farkı inceleyin, testleri çalıştırıp commit edin.")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Açık depo ağacını üretir")
    ap.add_argument("--out", type=Path, help="boş çıktı klasörü")
    ap.add_argument("--import", dest="import_", action="store_true", help="açık depodaki yeni commit'leri buraya al")
    ap.add_argument("--commit", help="yeni git deposu açıp bu mesajla tek commit at")
    ap.add_argument("--push", action="store_true", help="--commit ile: açık deponun main dalına gönder")
    ap.add_argument("--allow-dirty", action="store_true", help="commit edilmemiş değişikliklere rağmen devam et")
    ap.add_argument("--base-remote", help="açık depo adresi; yeni commit oradaki son commit'in üstüne atılır")
    ap.add_argument("--author-name", default="Kubilay Tınmaz")
    ap.add_argument("--author-email", default="74639775+kubilaytinmaz@users.noreply.github.com",
                    help="açık commit'in e-postası (varsayılan: GitHub noreply adresi)")
    args = ap.parse_args()
    if (args.import_ or args.push) and not args.base_remote:
        ap.error("--import ve --push için --base-remote gerekir")
    if args.push and not args.commit:
        ap.error("--push için --commit gerekir")
    if args.import_:
        return import_public(args.base_remote)
    if args.out is None:
        ap.error("--out gerekir")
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
    if args.base_remote and (head := public_head(args.base_remote)) != (last := last_exported()):
        print("DURDU: açık depoda bu depoya alınmamış değişiklik var; aktarım onları silerdi.")
        print("Önce --import ile alın, sonra commit edin.")
        if last:
            print(git("log", "--format=  %h %an: %s", f"{last}..{head}"))
        return 1
    # İlk açık sürümden sonraki migration'lar baseline'a katlansa da açık depoda kalır, yoksa eski açık kurulumlar
    # güncellenemez.
    files = selected(git("ls-files").splitlines(), min(baseline_version(), traces.FIRST_PUBLIC_VERSION))
    if bad := [f for f in files if FORBIDDEN.search(f)]:
        print("DURDU: açık depoya girmemesi gereken dosya türü: " + ", ".join(bad))
        return 1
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

    if not traces.PATTERNS.is_file():
        print(f"DURDU: kişisel iz desen dosyası yok ({traces.PATTERNS.name}); tarama yapılamadı")
        return 1
    pats, allow = traces.load_patterns()
    if hits := traces.scan(out, pats, allow):
        print(f"DURDU: kişisel iz bulundu ({len(hits)} satır):")
        for rel, no, line in hits[:40]:
            print(f"  {rel}:{no}: {line}")
        return 1
    print("Kişisel iz taraması: temiz")

    # CI'daki tarama push'tan SONRA çalışır; o anda gizli değer herkese açılmış olur. Bu yüzden burada zorunludur.
    if not shutil.which("gitleaks"):
        print("DURDU: gitleaks kurulu değil (winget install Gitleaks.Gitleaks)")
        return 1
    # Klasörün içinden çalışır: .gitleaks.toml'daki istisna yolları köke göredir.
    res = subprocess.run(["gitleaks", "dir", ".", "--no-banner", "--redact"], cwd=out, stdin=subprocess.DEVNULL)
    if res.returncode != 0:
        print("DURDU: gitleaks bulgu verdi")
        return 1
    print("gitleaks: temiz")

    if args.commit:
        # Açık commit'te kişisel e-posta görünmesin: GitHub'ın gizli (noreply) adresi kullanılır.
        ident = ["-c", f"user.name={args.author_name}", "-c", f"user.email={args.author_email}"]

        def out_git(*a: str) -> None:
            subprocess.run(["git", "-C", str(out), *ident, *a], check=True, stdin=subprocess.DEVNULL)

        out_git("init", "-q", "-b", "main")
        if args.base_remote:
            # GitHub depo açılırken ilk commit'i (LICENSE/README) koyduysa onun üstüne yazılır; force push gerekmez.
            out_git("fetch", "-q", "--depth", "1", args.base_remote, "main")
            out_git("reset", "-q", "FETCH_HEAD")
            out_git("remote", "add", "origin", args.base_remote)
        out_git("add", "-A")
        out_git("commit", "-q", "-s", "-m", args.commit)
        print(f"Yeni depo hazır (tek commit): {out}")
        if args.push:
            out_git("push", "-q", "origin", "HEAD:main")
            sha = git("rev-parse", "HEAD", root=out).strip()
            save_state(sha)
            print(f"Gönderildi: {sha[:8]}. {STATE.name} güncellendi; bu depoda commit edin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
