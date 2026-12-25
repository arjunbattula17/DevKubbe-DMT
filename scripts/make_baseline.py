# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Baseline şemasını (`core/src/pcc/db/baseline.sql`) üretir / denetler.

    uv run --project core python scripts/make_baseline.py 64      # 0001..0064'ü birleştirip yaz
    uv run --project core python scripts/make_baseline.py --check # dosya migration'larla aynı şemayı mı veriyor

Boş veritabanında migration'lar sırayla uygulanır, ortaya çıkan şema (tablolar, sanal tablolar, indeksler, görünümler,
tetikleyiciler) ve tohum satırları tek dosyaya yazılır. Kurulum kişisel veri taşımasın diye `EXCLUDED_DATA`
tablolarının satırları alınmaz (ör. 0046'nın içe aktarma kaydı). FTS5'in gölge tabloları sanal tabloyla kendiliğinden
oluşur, ayrıca yazılmaz.
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core" / "src"))

from pcc.db.database import Database  # noqa: E402
from pcc.db.migrate import BASELINE_FILE, MIGRATIONS_DIR, baseline_version, migrate  # noqa: E402

EXCLUDED_DATA = {"schema_migrations", "seo_works", "seo_work_projects", "seo_work_history", "seo_work_links"}
_SHADOW = ("_data", "_idx", "_content", "_docsize", "_config")
_ORDER = {"table": 0, "index": 1, "view": 2, "trigger": 3}


def _migrated_db(work: Path, last: int) -> Path:
    part = work / "gecisler"
    part.mkdir()
    for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if int(f.name[:4]) <= last:
            shutil.copy(f, part / f.name)
    db = Database(work / "pcc.db")
    db.init()
    migrate(db, work / "yedek", part)
    db.close_all()
    return work / "pcc.db"


def schema_rows(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    rows = conn.execute("SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL"
                        " AND name NOT LIKE 'sqlite_%' AND name <> 'schema_migrations' ORDER BY rowid").fetchall()
    virtual = [n for t, n, s in rows if t == "table" and s.upper().startswith("CREATE VIRTUAL TABLE")]
    out = [(t, n, s) for t, n, s in rows
           if not (t == "table" and any(n == v + suf for v in virtual for suf in _SHADOW))]
    return sorted(out, key=lambda r: _ORDER.get(r[0], 9))


def _literal(v: object) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, bytes):
        return "X'" + v.hex() + "'"
    return "'" + str(v).replace("'", "''") + "'"


def render(db_path: Path, last: int) -> str:
    conn = sqlite3.connect(db_path)
    try:
        lines = [f"-- baseline-version: {last}",
                 f"-- 0001..{last:04d} migration'larının birleşik şeması.",
                 "-- scripts/make_baseline.py üretir; elle düzenlenmez. Boş veritabanında migrate() bunu çalıştırır",
                 f"-- ve 1..{last} sürümlerini uygulanmış yazar.", ""]
        tables = []
        for t, n, sql in schema_rows(conn):
            lines.append(sql.strip() + ";")
            if t == "table" and not sql.upper().startswith("CREATE VIRTUAL TABLE"):
                tables.append(n)
        for n in tables:
            if n in EXCLUDED_DATA:
                continue
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{n}")')]
            order = ", ".join(str(i + 1) for i in range(len(cols)))
            # Ad ve sütunlar sqlite_master/PRAGMA'dan gelir (dış girdi değil).
            for row in conn.execute(f'SELECT * FROM "{n}" ORDER BY {order}'):  # noqa: S608
                values = ", ".join(_literal(v) for v in row)
                lines.append(f'INSERT INTO "{n}"({", ".join(cols)}) VALUES ({values});')  # noqa: S608
        return "\n".join(lines) + "\n"
    finally:
        conn.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Baseline şemasını üretir/denetler")
    ap.add_argument("last", nargs="?", type=int, help="birleştirilecek son migration numarası")
    ap.add_argument("--check", action="store_true", help="baseline.sql güncel mi")
    args = ap.parse_args()
    last = args.last if args.last else baseline_version()
    if not last:
        print("HATA: baseline.sql yok; numara verin (ör. 64)")
        return 1
    have = {int(f.name[:4]) for f in MIGRATIONS_DIR.glob("*.sql")}
    if missing := [n for n in range(1, last + 1) if n not in have]:
        # Baseline yalnız bütün eski dosyalardan yeniden üretilebilir; açık depoda ilk açık sürümden öncekiler yok.
        print(f"{missing[0]:04d} ve öncesi bu ağaçta yok; denetim atlandı (açık depoda eski migration'lar bulunmaz).")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        text = render(_migrated_db(Path(tmp), last), last)
    if args.check:
        current = BASELINE_FILE.read_bytes().decode("utf-8") if BASELINE_FILE.is_file() else ""
        if current != text:
            print("HATA: baseline.sql migration'larla uyuşmuyor; `make_baseline.py` ile yeniden üretin")
            return 1
        print(f"baseline.sql güncel (0001..{last:04d})")
        return 0
    BASELINE_FILE.write_bytes(text.encode("utf-8"))
    print(f"baseline.sql yazıldı (0001..{last:04d}, {text.count(chr(10))} satır)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
