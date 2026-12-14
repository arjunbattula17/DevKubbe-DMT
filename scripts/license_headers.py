# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kaynak dosyalarda lisans başlığı (SPDX) — ekler ya da denetler.

    python scripts/license_headers.py           # eksik başlığı ekle
    python scripts/license_headers.py --check   # eksik varsa hata (CI, scripts/check.ps1)

Başlık (yorum biçimi dosya türüne göre):
    SPDX-License-Identifier: MIT
    Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors

SPDX satırı lisansın makinece okunan resmî kimliğidir; kod kopyalansa da her dosyada lisans ve telif sahibi görünür.
Shebang (`#!`) ilk satırda kalır, başlık ondan sonra gelir. Üretilmiş dosyalar (`worldDots.ts`) ve migration'lar hariç.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPDX = "SPDX-License-Identifier: MIT"
COPYRIGHT = "Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors"
STYLE = {".py": "#", ".ts": "//", ".tsx": "//", ".rs": "//", ".mjs": "//", ".js": "//"}
ROOTS = ("core/src/", "core/tests/", "apps/desktop/src/", "apps/desktop/src-tauri/src/", "apps/desktop/tests/",
         "update-server/src/", "update-server/tests/", "scripts/")
SKIP = ("apps/desktop/src/features/dashboard/map/worldDots.ts",)


def files() -> list[Path]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, encoding="utf-8",
                         check=True, stdin=subprocess.DEVNULL).stdout.splitlines()
    return [ROOT / f for f in out if f.startswith(ROOTS) and Path(f).suffix in STYLE and f not in SKIP
            and "/fixtures/" not in f]


def has_header(text: str) -> bool:
    return SPDX in "\n".join(text.splitlines()[:5])


def add_header(path: Path) -> bool:
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw[3:].decode("utf-8") if bom else raw.decode("utf-8")
    if has_header(text):
        return False
    nl = "\r\n" if "\r\n" in text[:2000] else "\n"
    mark = STYLE[path.suffix]
    header = f"{mark} {SPDX}{nl}{mark} {COPYRIGHT}{nl}"
    if text.startswith("#!"):
        first, _, rest = text.partition(nl)
        text = f"{first}{nl}{header}{rest}"
    else:
        text = header + text
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    return True


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Kaynak dosyalarda SPDX lisans başlığı")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    targets = files()
    if args.check:
        missing = [p.relative_to(ROOT).as_posix() for p in targets if not has_header(p.read_text(encoding="utf-8-sig"))]
        if missing:
            print(f"Lisans başlığı eksik: {len(missing)} dosya (python scripts/license_headers.py ile ekleyin)")
            for m in missing[:20]:
                print("  ", m)
            return 1
        print(f"Lisans başlığı tamam: {len(targets)} dosya")
        return 0
    added = sum(add_header(p) for p in targets)
    print(f"{added} dosyaya lisans başlığı eklendi ({len(targets)} dosya tarandı)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
