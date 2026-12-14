# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Etki ölçümü sabitleri ve Türkçe etiketler."""

from __future__ import annotations

WINDOW_DAYS = 28

CALENDAR_KIND_TR = {
    "deploy": "Deploy",
    "google_update": "Google güncellemesi",
    "ramadan": "Ramazan",
    "hajj": "Hac",
    "manual": "Not",
    "seo_work": "SEO çalışması",  # Faz 56: yalnız türetilir; elle eklenen notta kullanılamaz (tablo CHECK'i)
}

CALENDAR_SOURCE_TR = {
    "manual": "Elle girildi",
    "gitwatch": "Git izleme",
    "fixed": "Sabit (yaklaşık)",
    "seo_work": "SEO Çalışmaları",
}

# Hicri takvim Ay'ın gözlemine bağlıdır; bu tarihler yaklaşık Miladi karşılıklardır (±1 gün sapma olabilir).
# Kaynak: kamuya açık hicri-miladi dönüşüm tabloları. Yalnızca mevsimsel farkındalık notu amaçlıdır,
# kesin astronomik hesap değildir — UI'da "yaklaşık" olarak gösterilir.
FIXED_RAMADAN_HAJJ: tuple[dict[str, str], ...] = (
    {"kind": "ramadan", "date_start": "2024-03-11", "date_end": "2024-04-09", "title_tr": "Ramazan 1445"},
    {"kind": "hajj", "date_start": "2024-06-14", "date_end": "2024-06-19", "title_tr": "Hac 1445"},
    {"kind": "ramadan", "date_start": "2025-03-01", "date_end": "2025-03-29", "title_tr": "Ramazan 1446"},
    {"kind": "hajj", "date_start": "2025-06-04", "date_end": "2025-06-09", "title_tr": "Hac 1446"},
    {"kind": "ramadan", "date_start": "2026-02-18", "date_end": "2026-03-19", "title_tr": "Ramazan 1447"},
    {"kind": "hajj", "date_start": "2026-05-24", "date_end": "2026-05-29", "title_tr": "Hac 1447"},
    {"kind": "ramadan", "date_start": "2027-02-08", "date_end": "2027-03-09", "title_tr": "Ramazan 1448"},
    {"kind": "hajj", "date_start": "2027-05-13", "date_end": "2027-05-18", "title_tr": "Hac 1448"},
)
