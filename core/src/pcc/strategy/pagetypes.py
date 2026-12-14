# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje başına sayfa tipleri: URL deseniyle sınıflandırma ve seçici slotları.

Desen sözdizimi (yol üzerinde, sorgu dizesi yok sayılır, sondaki '/' kırpılır — kök hariç):
  *   tek bir yol parçası içinde herhangi bir karakter dizisi ('/' içermez)
  **  herhangi bir derinlik ('/' dahil, boş olabilir)
Örnek: '/blog/*' → /blog/umre-vizesi ✓, /blog/kategori/umre ✗ ;  '/blog/**' → ikisi de ✓
Slotlar: stratejilerin kuralları 'main_content', 'cover_image' gibi adlarla yazılır; her proje bu adları kendi
HTML yapısına uygun CSS seçicilere bağlar (yoksa genel varsayılanlar kullanılır).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

DEFAULT_SLOTS: dict[str, str] = {
    "main_content": "article, main, [role=main], .post-content, .entry-content, .prose",
    "title": "h1",
    "cover_image": "article img, main img",
    "breadcrumb": "nav[aria-label*=breadcrumb i], .breadcrumb, .breadcrumbs, [itemtype*=BreadcrumbList]",
    "author": "[rel=author], .author, [itemprop=author]",
    "faq": "[itemtype*=FAQPage], .faq, section[id*=sss], section[id*=faq], details",
    "cta": "a[href*='wa.me'], a[href^='tel:'], .cta, [data-cta]",
}

DEFAULT_PAGE_TYPES: list[dict[str, Any]] = [
    {"key": "home", "name_tr": "Ana sayfa", "match": {"patterns": ["/"]}, "priority": 10},
    {"key": "blog_index", "name_tr": "Blog listesi", "match": {"patterns": ["/blog", "/blog/sayfa/*", "/*/blog"]},
     "priority": 20},
    {"key": "blog_article", "name_tr": "Blog makalesi",
     "match": {"patterns": ["/blog/*", "/*/blog/*"],
               "exclude": ["/blog/sayfa/*", "/blog/kategori/**", "/blog/etiket/**"]}, "priority": 30},
    {"key": "other", "name_tr": "Diğer sayfalar", "match": {"patterns": ["/**"]}, "priority": 1000},
]

# Sık kullanılan sayfa tipi anahtarları (stratejiler ve arayüz için öneri listesi).
KNOWN_KEYS: dict[str, str] = {
    "home": "Ana sayfa", "blog_index": "Blog listesi", "blog_article": "Blog makalesi", "landing": "Açılış sayfası",
    "category": "Kategori", "product": "Ürün", "hotel": "Otel", "tour": "Tur", "service": "Hizmet",
    "location": "Konum / şehir", "legal": "Yasal metin", "contact": "İletişim", "other": "Diğer sayfalar",
}


class PageTypeError(ValueError):
    pass


@lru_cache(maxsize=512)
def _compile(pattern: str) -> re.Pattern[str]:
    if not pattern.startswith("/"):
        raise PageTypeError(f"Desen '/' ile başlamalı: {pattern}")
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(f"^{out}$")


def normalize_path(url_or_path: str) -> str:
    path = urlsplit(url_or_path).path if "://" in url_or_path else url_or_path.split("?", 1)[0].split("#", 1)[0]
    path = path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    return path


def matches(match: dict[str, Any], path: str) -> bool:
    if not any(_compile(p).match(path) for p in match.get("patterns", [])):
        return False
    return not any(_compile(p).match(path) for p in match.get("exclude", []))


def _validate(match: dict[str, Any], slots: dict[str, Any]) -> None:
    if not isinstance(match.get("patterns", []), list) or not match.get("patterns"):
        raise PageTypeError("En az bir URL deseni gerekli")
    for p in [*match.get("patterns", []), *match.get("exclude", [])]:
        if not isinstance(p, str):
            raise PageTypeError("Desenler metin olmalı")
        _compile(p)
    for k, v in slots.items():
        if not re.match(r"^[a-z][a-z_]*$", k) or not isinstance(v, str) or not v.strip():
            raise PageTypeError(f"Slot geçersiz: {k}")


class PageTypes:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def ensure_defaults(self, project_id: int) -> None:
        now = now_iso()
        with self.svc.db.tx() as c:
            for t in DEFAULT_PAGE_TYPES:
                c.execute(
                    "INSERT INTO page_types(project_id, key, name_tr, match_json, priority, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, key) DO NOTHING",
                    (project_id, t["key"], t["name_tr"], json.dumps(t["match"], ensure_ascii=False), t["priority"],
                     now, now),
                )

    def list(self, project_id: int) -> list[dict[str, Any]]:
        rows = self.svc.db.query(
            "SELECT * FROM page_types WHERE project_id=? ORDER BY priority, key", (project_id,))
        for r in rows:
            r["match"] = json.loads(r.pop("match_json"))
            r["slots"] = json.loads(r.pop("slots_json"))
            r["effective_slots"] = {**DEFAULT_SLOTS, **r["slots"]}
        return rows

    def upsert(self, project_id: int, key: str, *, name_tr: str, match: dict[str, Any],
               slots: dict[str, str] | None = None, priority: int = 100) -> list[dict[str, Any]]:
        if not re.match(r"^[a-z][a-z_]*$", key):
            raise PageTypeError("Sayfa tipi anahtarı küçük harf ve _ içermeli (ör. blog_article)")
        slots = slots or {}
        _validate(match, slots)
        now = now_iso()
        with self.svc.db.tx() as c:
            if c.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise PageTypeError("Proje bulunamadı")
            c.execute(
                "INSERT INTO page_types(project_id, key, name_tr, match_json, slots_json, priority, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, key) DO UPDATE SET"
                " name_tr=excluded.name_tr, match_json=excluded.match_json, slots_json=excluded.slots_json,"
                " priority=excluded.priority, updated_at=excluded.updated_at",
                (project_id, key, name_tr, json.dumps(match, ensure_ascii=False), json.dumps(slots, ensure_ascii=False),
                 priority, now, now),
            )
        self.svc.audit.record("page_type.upsert", f"Sayfa tipi kaydedildi: {name_tr}", actor_type="user",
                              actor="kullanici", entity_type="project", entity_id=project_id, project_id=project_id,
                              details={"key": key, "match": match, "slots": slots, "priority": priority})
        return self.list(project_id)

    def remove(self, project_id: int, key: str) -> list[dict[str, Any]]:
        if key == "other":
            raise PageTypeError("'Diğer sayfalar' tipi kaldırılamaz (her URL bir tipe düşmeli)")
        with self.svc.db.tx() as c:
            n = c.execute("DELETE FROM page_types WHERE project_id=? AND key=?", (project_id, key)).rowcount
        if n:
            self.svc.audit.record("page_type.remove", f"Sayfa tipi kaldırıldı: {key}", actor_type="user",
                                  actor="kullanici", entity_type="project", entity_id=project_id,
                                  project_id=project_id, details={"key": key})
        return self.list(project_id)

    def classify(self, project_id: int, url: str) -> dict[str, Any]:
        path = normalize_path(url)
        for t in self.list(project_id):
            if matches(t["match"], path):
                return {"path": path, "key": t["key"], "name_tr": t["name_tr"], "slots": t["effective_slots"]}
        return {"path": path, "key": None, "name_tr": None, "slots": DEFAULT_SLOTS}
