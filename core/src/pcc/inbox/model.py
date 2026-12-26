# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gelen Mesajlar (Faz 59): sabitler, alan sınırları ve siteden gelen kaydın doğrulanması."""

from __future__ import annotations

import json
import re
from datetime import UTC
from typing import Any

from pcc.timeutil import iso, parse_iso

KINDS = ("iletisim", "talep", "basvuru", "kurban", "bildirim", "diger")
KIND_TR = {
    "iletisim": "İletişim",
    "talep": "Talep / teklif",
    "basvuru": "Başvuru",
    "kurban": "Kurban talebi",
    "bildirim": "Bildirim / şikâyet",
    "diger": "Diğer",
}
STATUSES = ("yeni", "okundu", "yanitlandi", "kapandi", "spam")
STATUS_TR = {
    "yeni": "Yeni",
    "okundu": "Okundu",
    "yanitlandi": "Yanıtlandı",
    "kapandi": "Kapandı",
    "spam": "Spam",
}

DEFAULT_PATH = "/api/devkubbe/inbox"
TOKEN_MIN = 32
TOKEN_MAX = 200
PAGE_LIMIT = 200
MAX_PAGES = 50
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
NOTE_MAX = 4000
ERROR_NOTIFY_MINUTES = 30  # çalışan bağlantıda bundan kısa kesinti (site dağıtımı) bildirilmez
FIRST_SYNC_NEW_DAYS = 7  # ilk eşitlemede bundan eski kayıtlar "okundu" sayılır (yüzlerce eski kayıt "yeni" kalmasın)

LIMITS = {"id": 100, "form": 120, "name": 200, "email": 320, "phone": 60, "subject": 300, "message": 20000,
          "page": 500, "site_status": 60}
EXTRA_KEYS = 20
EXTRA_KEY_MAX = 60
EXTRA_VALUE_MAX = 500

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(value: Any, limit: int) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = _CONTROL.sub("", str(value)).strip()
    return text[:limit] or None


def _when(value: Any) -> str | None:
    """Sitenin `created_at` değeri → UTC ISO (milisaniye, aşağı yuvarlanır: `since >=` aynı kaydı yine kapsar)."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = parse_iso(value.strip())
    except ValueError:
        return None
    if dt.tzinfo is None:  # sözleşme saat dilimli ister; yoksa UTC kabul edilir
        dt = dt.replace(tzinfo=UTC)
    return iso(dt.replace(microsecond=dt.microsecond // 1000 * 1000))


def normalize(item: Any) -> dict[str, Any] | None:
    """Siteden gelen tek kaydı DevKubbe satırına çevirir; geçersizse None (sayılıp atlanır)."""
    if not isinstance(item, dict):
        return None
    remote_id = _clean(item.get("id"), LIMITS["id"])
    received = _when(item.get("created_at"))
    if not remote_id or not received:
        return None
    kind = str(item.get("kind") or "").strip().lower()
    extra_raw = item.get("extra")
    extra: dict[str, str] = {}
    if isinstance(extra_raw, dict):
        for key, value in list(extra_raw.items())[:EXTRA_KEYS]:
            k = _clean(key, EXTRA_KEY_MAX)
            v = _clean(value, EXTRA_VALUE_MAX) if not isinstance(value, bool) else ("Evet" if value else "Hayır")
            if k and v:
                extra[k] = v
    return {
        "remote_id": remote_id,
        "kind": kind if kind in KINDS else "diger",
        "form": _clean(item.get("form"), LIMITS["form"]),
        "name": _clean(item.get("name"), LIMITS["name"]),
        "email": _clean(item.get("email"), LIMITS["email"]),
        "phone": _clean(item.get("phone"), LIMITS["phone"]),
        "subject": _clean(item.get("subject"), LIMITS["subject"]),
        "body": _clean(item.get("message"), LIMITS["message"]),
        "page": _clean(item.get("page"), LIMITS["page"]),
        "site_status": _clean(item.get("site_status"), LIMITS["site_status"]),
        "extra_json": json.dumps(extra, ensure_ascii=False) if extra else None,
        "received_at": received,
    }
