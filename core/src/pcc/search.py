# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Global arama (SQLite FTS5).

Türkçe karakterler hem indekslenirken hem aranırken katlanır (İ/I/ı→i, ş→s, ğ→g, ü→u, ö→o, ç→c),
böylece "istanbul" araması "İstanbul Turları"nı, "ozet" araması "özet"i bulur.
"""

from __future__ import annotations

import re
from typing import Any

from pcc.db.database import Database

_FOLD = str.maketrans({
    "İ": "i", "I": "i", "ı": "i", "Ş": "s", "ş": "s", "Ğ": "g", "ğ": "g", "Ü": "u", "ü": "u",
    "Ö": "o", "ö": "o", "Ç": "c", "ç": "c", "Â": "a", "â": "a", "Î": "i", "î": "i", "Û": "u", "û": "u",
})
_TOKEN = re.compile(r"[\w.\-/:]+", re.UNICODE)


def fold(text: str | None) -> str:
    return (text or "").translate(_FOLD).lower()


class SearchIndex:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert(self, entity_type: str, entity_id: int | str, *, title: str, body: str = "",
               project_id: int | None = None) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM search_index WHERE entity_type=? AND entity_id=?", (entity_type, str(entity_id)))
            c.execute(
                "INSERT INTO search_index(title_norm, body_norm, entity_type, entity_id, project_id, title, preview)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (fold(title), fold(body), entity_type, str(entity_id), project_id, title, body[:200]),
            )

    def remove(self, entity_type: str, entity_id: int | str) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM search_index WHERE entity_type=? AND entity_id=?", (entity_type, str(entity_id)))

    def search(self, query: str, *, limit: int = 30,
               allowed: frozenset[int] | None = None) -> list[dict[str, Any]]:
        """`allowed` (Faz 42): verilirse yalnız bu projelerin ve projesiz kayıtların sonuçları."""
        from pcc.team.access import project_filter

        tokens = [t for t in _TOKEN.findall(fold(query)) if t]
        if not tokens:
            return []
        # Her kelime önek olarak aranır; FTS5 sözdizimi için tırnaklanır.
        match = " AND ".join('"' + t.replace('"', '""') + '"*' for t in tokens[:8])
        member, ids = project_filter("project_id", allowed)
        return self.db.query(
            "SELECT entity_type, entity_id, project_id, title, preview, bm25(search_index, 4.0, 1.0) AS score"  # noqa: S608
            f" FROM search_index WHERE search_index MATCH ?{' AND ' + member if member else ''}"
            " ORDER BY score LIMIT ?",
            (match, *ids, max(1, min(limit, 100))),
        )
