# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Rapor sabitleri: desteklenen biçimler ve bölüm başlıkları."""

from __future__ import annotations

REPORT_FORMATS = ("csv", "json", "excel", "pdf")

CONTENT_TYPES = {
    "csv": "text/csv",
    "json": "application/json",
    "excel": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}

EXTENSIONS = {"csv": "csv", "json": "json", "excel": "xlsx", "pdf": "pdf"}

SECTION_TITLES_TR = {
    "proje": "Proje",
    "tarama": "Tarama",
    "bulgular": "Bulgular",
    "gorevler": "Görevler",
    "gsc": "Search Console",
    "sitemap": "Sitemap / İndeksleme",
    "gorseller": "Görseller",
    "performans": "Performans",
    "guvenlik": "Güvenlik",
    "geo": "GEO",
    "etki": "Etki Ölçümü",
}
