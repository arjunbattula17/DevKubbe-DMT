# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje üyeliği (Faz 42): sunucu kipinde düzenleyici/izleyici yalnız üyesi olduğu projeleri görür.

Yönetici, masaüstü kipi ve ajan istekleri kısıtsızdır (`None` = tüm projeler). Kullanıcı varsayılan olarak tüm
projeleri görür (`users.all_projects=1`); yönetici kişiyi belirli projelere daraltabilir.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import parse_qs

from pcc.context import current_user

if TYPE_CHECKING:
    from pcc.db.database import Database


def visible_projects(db: Database) -> frozenset[int] | None:
    user = current_user.get()
    if user is None:
        return None
    return visible_projects_for(db, user.user_id, getattr(user, "role", None))


def visible_projects_for(db: Database, user_id: int, role: str | None) -> frozenset[int] | None:
    if role == "admin":
        return None
    row = db.one("SELECT role, all_projects FROM users WHERE id=?", (user_id,))
    if row is None or row["role"] == "admin" or row["all_projects"]:
        return None
    return frozenset(int(r["project_id"]) for r in
                     db.query("SELECT project_id FROM project_members WHERE user_id=?", (user_id,)))


_PROJECT_PATH = re.compile(r"/api/projects/([^/]+)(?:/|$)")
_CANONICAL_ID = re.compile(r"[0-9]+")
MALFORMED_ID = -1  # hiçbir projenin kimliği değil: üyelik denetiminde her zaman "izinsiz" sayılır


def _project_id(value: str) -> int | None:
    """Kanonik kimlik → sayı. FastAPI/pydantic'in yine de tamsayı sayacağı biçimler (`+2`, ` 2`, `٢`, `2.0`…)
    MALFORMED_ID döner: denetim bunları atlamasın (üyelik aşımı). Sayı olmayan bölüm (`/api/projects/import`) None."""
    if _CANONICAL_ID.fullmatch(value):
        return int(value)
    from pydantic import TypeAdapter, ValidationError

    try:
        TypeAdapter(int).validate_python(value)
    except (ValidationError, ValueError, TypeError):
        return None
    return MALFORMED_ID


def requested_projects(path: str, query_string: bytes) -> set[int]:
    """İstek adresinde geçen proje kimlikleri (`/api/projects/<id>/…` ve `?project_id=`)."""
    ids = set()
    if (m := _PROJECT_PATH.match(path)) and (pid := _project_id(m.group(1))) is not None:
        ids.add(pid)
    for value in parse_qs(query_string.decode("latin-1"), keep_blank_values=True).get("project_id", []):
        if (pid := _project_id(value)) is not None:
            ids.add(pid)
    return ids


def can_see(db: Database, project_id: int | None) -> bool:
    allowed = visible_projects(db)
    return allowed is None or project_id is None or int(project_id) in allowed


def project_filter(column: str, allowed: frozenset[int] | None, *, allow_null: bool = True) -> tuple[str, list[int]]:
    """SQL koşulu: kısıt yoksa boş; varsa `column` izinli projelerden biri (projesiz kayıt `allow_null` ile)."""
    if allowed is None:
        return "", []
    ids = sorted(allowed)
    inner = f"{column} IN ({','.join('?' * len(ids))})" if ids else "0"
    return (f"({column} IS NULL OR {inner})" if allow_null else f"({inner})"), ids
