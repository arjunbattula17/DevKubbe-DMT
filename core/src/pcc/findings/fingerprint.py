# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgu parmak izi ve kümeleme anahtarı — saf fonksiyonlar, veritabanına bağımlı değildir.

Parmak izi = sha256(proje | kural anahtarı | hedef anahtarı). Strateji adı/sürümü bilerek GİRMEZ:
iki strateji aynı kuralı aynı sayfada kullansa bile tek bulgu üretilir; sürüm yükseltmesi tek başına
yeni bulgu doğurmaz. Granülerlik "sayfa × kural"dır (bir kuralın bir sayfadaki tüm örnekleri tek bulguda
`evidence` listesi olarak toplanır).
"""

from __future__ import annotations

import hashlib


def page_target_key(page_id: int) -> str:
    return f"page:{page_id}"


def fingerprint(project_id: int, rule_key: str, target_key: str) -> str:
    raw = f"{project_id}|{rule_key}|{target_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cluster_key(project_id: int, rule_key: str, page_type: str | None) -> str:
    """Kök neden kümeleme anahtarı: aynı projede aynı kuraldan aynı sayfa tipinde gelen bulgular bir kümeye
    düşer (ör. 900 blog makalesinde aynı eksik alan → tek şablon kümesi)."""
    raw = f"{project_id}|{rule_key}|{page_type or '-'}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
