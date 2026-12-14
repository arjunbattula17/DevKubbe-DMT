"""PCC ile gelen hazır örnek sayfalar: kural testlerinde 'fixture: <ad>' ile ve Laboratuvar'da kullanılır."""

from __future__ import annotations

import re
from pathlib import Path

FIXTURE_DIR = Path(__file__).parent
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_DESC = re.compile(r"<!--\s*açıklama:\s*(.*?)\s*-->", re.S)
_URL = re.compile(r"<!--\s*adres:\s*(\S+)\s*-->")


def names() -> list[str]:
    return sorted(p.stem for p in FIXTURE_DIR.glob("*.html"))


def load(name: str) -> str:
    if not _NAME.match(name) or name not in names():
        raise KeyError(f"hazır örnek sayfa bulunamadı: {name}")
    return (FIXTURE_DIR / f"{name}.html").read_text(encoding="utf-8")


def info(name: str) -> dict[str, str | None]:
    head = load(name)[:2000]
    d, u = _DESC.search(head), _URL.search(head)
    return {"name": name, "description": d.group(1) if d else None, "url": u.group(1) if u else None}


def catalog() -> list[dict[str, str | None]]:
    return [info(n) for n in names()]
