# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Değişiklik ayrıntısı: bir `page_changes` kaydının iki anlık görüntüsünden alan alan ESKİ → YENİ değerler.

Değerler arayüzde satır satır karşılaştırılsın diye düz metin satırlarına çevrilir (başlık yapısı "H2 …",
hreflang "tr → adres", OG "og:title: …"). `None` = o görüntüde ölçülmedi (görüntü yok ya da o sürümün çıkarıcısı
alanı tutmuyordu); boş liste = ölçüldü, değer yok. Ana metin tam gösterilmez: kelime sayısı ve iki metnin
benzerliği verilir (metin dosyası saklanmıyorsa benzerlik "—" kalır, uydurulmaz).
"""

from __future__ import annotations

import json
from typing import Any

from pcc.crawl.blobstore import BlobStore
from pcc.crawl.extract import similarity

MAX_LINES = 40
MAX_LINE_CHARS = 300
# "Yeni sayfa" kaydında karşılaştırılacak eski değer yoktur; ilk görülen değerler gösterilir.
NEW_PAGE_FIELDS = ("title", "description", "h1", "canonical")
_STATUS_KINDS = ("removed", "returned", "redirected")


def _clip(s: str) -> str:
    return s if len(s) <= MAX_LINE_CHARS else s[: MAX_LINE_CHARS - 1] + "…"


def _num(n: Any) -> str:
    return f"{int(n):,}".replace(",", ".") if isinstance(n, int) else str(n)


def _schema_line(item: dict[str, Any]) -> str:
    types = ", ".join(item.get("types") or []) or "?"
    rest = [f"{k}: {v}" for k, v in item.items() if k != "types" and isinstance(v, str) and v]
    return " · ".join([types, *rest])


def _lines(field: str, value: Any) -> list[str]:
    """Bir alan değerini karşılaştırılabilir metin satırlarına çevirir."""
    if value is None or value == "":
        return []
    if field == "headings":
        return [f"H{h[0]} {h[1]}" for h in value if isinstance(h, list | tuple) and len(h) == 2]
    if field == "hreflang":
        return [f"{h[0]} → {h[1]}" for h in value if isinstance(h, list | tuple) and len(h) == 2]
    if field == "schema":
        return [_schema_line(item) for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        return [f"{k}: {v}" for k, v in sorted(value.items()) if v not in (None, "")]
    if isinstance(value, list):
        return [str(v) for v in value if v not in (None, "")]
    return [str(value)]


def _value(field: str, snap: dict[str, Any] | None) -> list[str] | None:
    if snap is None:
        return None
    fields = snap["fields"]
    if field == "status":
        raw: Any = snap["status"]
    elif field == "final_url":
        raw = snap["final_url"]
    elif field == "links":
        count = fields.get("links_count")
        if not isinstance(count, dict):
            return None
        raw = f"{_num(count.get('internal', 0))} iç bağlantı"
    elif field == "images":
        count = fields.get("images_count")
        if not isinstance(count, dict):
            return None
        raw = f"{_num(count.get('total', 0))} görsel"
    else:
        if field not in fields:
            return None
        raw = fields[field]
    return [_clip(line) for line in _lines(field, raw)]


def _snapshot(db: Any, snapshot_id: int | None) -> dict[str, Any] | None:
    if not snapshot_id:
        return None
    row = db.one("SELECT id, fetched_at, status, final_url, fields_json, text_blob FROM page_snapshots WHERE id=?",
                 (snapshot_id,))
    if row is None:
        return None
    row["fields"] = json.loads(row.pop("fields_json") or "{}")
    return row


def _field_list(change: dict[str, Any], to: dict[str, Any] | None) -> list[str]:
    # Ana metin satır satır gösterilmez; kelime sayısı ve benzerlik `text` alanındadır.
    fields = [f for f in dict.fromkeys(change["fields"]) if f != "main_text"]
    if change["kind"] == "new" and to is not None and 200 <= int(to["status"] or 0) < 300:
        fields = [*NEW_PAGE_FIELDS, *[f for f in fields if f not in NEW_PAGE_FIELDS]]
    if change["kind"] in _STATUS_KINDS and "status" not in fields:
        fields.insert(0, "status")
    return fields


def build(db: Any, blobs: BlobStore, change: dict[str, Any]) -> dict[str, Any]:
    """`change`: page_changes satırı (fields_json çözülmüş, `fields` listesi). Ayrıntıyı döndürür."""
    old = _snapshot(db, change.get("from_snapshot_id"))
    new = _snapshot(db, change.get("to_snapshot_id"))
    diffs = []
    for field in _field_list(change, new):
        before, after = _value(field, old), _value(field, new)
        truncated = any(v is not None and len(v) > MAX_LINES for v in (before, after))
        diffs.append({"field": field, "old": before[:MAX_LINES] if before is not None else None,
                      "new": after[:MAX_LINES] if after is not None else None, "truncated": truncated})
    text = None
    if "main_text" in change["fields"]:
        old_text = blobs.get_text("text", old["text_blob"]) if old else None
        new_text = blobs.get_text("text", new["text_blob"]) if new else None
        text = {
            "old_words": old["fields"].get("word_count") if old else None,
            "new_words": new["fields"].get("word_count") if new else None,
            "similarity": (round(similarity(old_text, new_text), 4)
                           if old_text is not None and new_text is not None else None),
        }

    def meta(s: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if s is None else {k: s[k] for k in ("id", "fetched_at", "status", "final_url")}

    return {**change, "before": meta(old), "after": meta(new), "diffs": diffs, "text": text}
