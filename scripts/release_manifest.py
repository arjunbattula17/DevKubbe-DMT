# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GitHub Release için Tauri güncelleme manifesti (`latest.json`) ve sürüm notunu üretir (Faz 94).

    python scripts/release_manifest.py --repo sahip/depo --version 0.9.0 --dist dist

Okunan: `dist/DevKubbe-Setup-<sürüm>.exe.sig` (sürüm iş akışında `tauri signer sign`, yerelde build-app.ps1 üretir) ve
CHANGELOG.md'nin `## [<sürüm>]` bölümü. Kurulu uygulamaların reddedeceği imzada (sürümsüz, başka sürüme ait ya da
tauri.conf.json'dakinden başka anahtarla atılmış) durur; imzanın kendisini uygulama doğrular.
Yazılan: `dist/latest.json` (Tauri statik biçimi; uygulama `releases/latest/download/latest.json` adresinden okur) ve
`dist/release-notes.md`. Paket dosyasının adı ve etiket (`v<sürüm>`) uygulamadaki `publicDownloadUrl` ile aynıdır.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAURI_CONF = ROOT / "apps/desktop/src-tauri/tauri.conf.json"


def changelog_section(version: str, path: Path = ROOT / "CHANGELOG.md") -> str:
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    return m.group(1).strip() if m else ""


def _minisign(value: str, size: int) -> tuple[bytes, list[str]]:
    """Tauri'nin base64 içine koyduğu minisign metni: ikinci satırın baytları (2 algoritma, 8 anahtar kimliği, …)."""
    lines = base64.b64decode(value, validate=True).decode("utf-8").splitlines()
    raw = base64.b64decode(lines[1], validate=True)
    if len(raw) != size:
        raise ValueError("uzunluk")
    return raw, lines


def signature_problem(signature: str, version: str, pubkey: str) -> str | None:
    """Kurulu uygulama bu imzayı neden reddederdi (`requireSignedVersion` ve gömülü genel anahtar); sorun yoksa None."""
    try:
        raw, lines = _minisign(signature, 74)
        fields = lines[2].removeprefix("trusted comment: ").split("\t")
    except (ValueError, IndexError):
        return "imza biçimi geçersiz"
    signed = next((f.removeprefix("version:") for f in fields if f.startswith("version:")), None)
    if signed != version:
        return f"imzadaki sürüm {signed or 'yok'}, beklenen {version} (tauri signer sign --app-version)"
    if raw[2:10] != _minisign(pubkey, 42)[0][2:10]:
        return "imza anahtarı tauri.conf.json içindeki genel anahtarla (plugins.updater.pubkey) eşleşmiyor"
    return None


def build(repo: str, version: str, dist: Path) -> dict[str, object]:
    name = f"DevKubbe-Setup-{version}.exe"
    sig_file = dist / f"{name}.sig"
    if not (dist / name).is_file() or not sig_file.is_file():
        raise SystemExit(f"Paket ya da imza yok: {dist / name}(.sig)")
    signature = sig_file.read_text(encoding="ascii").strip()
    pubkey = json.loads(TAURI_CONF.read_text(encoding="utf-8"))["plugins"]["updater"]["pubkey"]
    if problem := signature_problem(signature, version, pubkey):
        raise SystemExit(f"HATA: {name}.sig: {problem}")
    notes = changelog_section(version) or f"DevKubbe {version}"
    return {
        "version": version,
        "notes": notes,
        "pub_date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": {
            "windows-x86_64": {
                "signature": signature,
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
