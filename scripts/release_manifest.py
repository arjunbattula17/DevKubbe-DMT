# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GitHub Release için Tauri güncelleme manifesti (`latest.json`) ve sürüm notunu üretir (Faz 94).

    python scripts/release_manifest.py --repo sahip/depo --version 0.9.0 --dist dist

Okunan: `dist/DevKubbe-Setup-<sürüm>.exe.sig` (build-app.ps1 üretir) ve CHANGELOG.md'nin `## [<sürüm>]` bölümü.
Yazılan: `dist/latest.json` (Tauri statik biçimi; uygulama `releases/latest/download/latest.json` adresinden okur) ve
`dist/release-notes.md`. Paket dosyasının adı ve etiket (`v<sürüm>`) uygulamadaki `publicDownloadUrl` ile aynıdır.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def changelog_section(version: str, path: Path = ROOT / "CHANGELOG.md") -> str:
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    return m.group(1).strip() if m else ""


def build(repo: str, version: str, dist: Path) -> dict[str, object]:
    name = f"DevKubbe-Setup-{version}.exe"
    sig_file = dist / f"{name}.sig"
    if not (dist / name).is_file() or not sig_file.is_file():
        raise SystemExit(f"Paket ya da imza yok: {dist / name}(.sig)")
    notes = changelog_section(version) or f"DevKubbe {version}"
    return {
        "version": version,
        "notes": notes,
        "pub_date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {
            "windows-x86_64": {
                "signature": sig_file.read_text(encoding="ascii").strip(),
                "url": f"https://github.com/{repo}/releases/download/v{version}/{name}",
            }
        },
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tauri güncelleme manifesti üretir")
    ap.add_argument("--repo", required=True, help="sahip/depo")
    ap.add_argument("--version", required=True)
    ap.add_argument("--dist", type=Path, default=ROOT / "dist")
    args = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", args.repo):
        print(f"HATA: geçersiz depo: {args.repo}")
        return 1
    manifest = build(args.repo, args.version, args.dist)
    (args.dist / "latest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.dist / "release-notes.md").write_text(str(manifest["notes"]) + "\n", encoding="utf-8")
    print(f"latest.json yazıldı: {args.version} → {manifest['platforms']['windows-x86_64']['url']}")  # type: ignore[index]
    return 0


if __name__ == "__main__":
    sys.exit(main())
