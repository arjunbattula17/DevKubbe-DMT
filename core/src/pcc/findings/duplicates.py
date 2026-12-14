# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Aynı sorunu söyleyen kural çiftleri: Genel SEO ve Blog Makale stratejileri blog yazısında aynı konuyu iki kez
ölçer (ör. title uzunluğu SEO-001 ve BLOG-001). Hızlı kurulum Genel SEO'yu tüm sayfa tiplerine, Blog Makale'yi
blog yazılarına atar; aynı sayfada ikisi de kalınca bulgu listesinde aynı sorun iki satır olur.

Listeleme kuralı: eşdeğeri BLOG kuralı aynı sayfada AÇIK olan SEO bulgusu listede ve kümelerde gösterilmez (blog
kuralı daha ayrıntılıdır ve Blog Merkezi'nde de görünür). Bulgu silinmez, durumu değişmez; `include_duplicates`
ile yine görülebilir. Eşdeğerlik tablosu yalnız buradadır (`tests/test_findings_duplicates.py` strateji
dosyalarındaki kural anahtarlarıyla doğrular).
"""

from __future__ import annotations

from pcc.findings import model

# SEO kuralı → aynı sayfada aynı konuyu ölçen Blog Makale kuralları.
EQUIVALENTS: dict[str, tuple[str, ...]] = {
    "SEO-001": ("BLOG-001",),              # title mevcut ve uzunluğu uygun
    "SEO-002": ("BLOG-004",),              # meta description
    "SEO-003": ("BLOG-002", "BLOG-003"),   # tek H1 (H1 yok / birden çok H1)
    "SEO-004": ("BLOG-011",),              # canonical doğru
    "SEO-005": ("BLOG-016",),              # dizine eklenebilir
    "SEO-006": ("BLOG-017",),              # sitemap'te mevcut
    "SEO-012": ("BLOG-010",),              # görsellerde alt metin
}


def pairs() -> list[tuple[str, str]]:
    return [(seo, blog) for seo, blogs in EQUIVALENTS.items() for blog in blogs]


def twin_exists_sql(alias: str = "f") -> tuple[str, list[str]]:
    """SQL: `alias` bulgusunun aynı sayfada açık bir BLOG eşdeğeri var mı (EXISTS koşulu + parametreler)."""
    rows = pairs()
    values = ",".join("(?, ?)" for _ in rows)
    statuses = sorted(model.OPEN_STATUSES)
    sql = (f"EXISTS (SELECT 1 FROM findings dup WHERE dup.page_id={alias}.page_id"  # noqa: S608
           f" AND dup.project_id={alias}.project_id AND dup.id<>{alias}.id"
           f" AND dup.status IN ({','.join('?' * len(statuses))})"
           f" AND dup.rule_key IN (SELECT column2 FROM (VALUES {values}) WHERE column1={alias}.rule_key))")
    params: list[str] = [*statuses]
    for seo, blog in rows:
        params += [seo, blog]
    return sql, params


def hidden_sql(alias: str = "f") -> tuple[str, list[str]]:
    """SQL: listede gösterilmeyecek yinelenen bulguyu dışlayan koşul (`NOT EXISTS …`)."""
    sql, params = twin_exists_sql(alias)
    return f"NOT {sql}", params
