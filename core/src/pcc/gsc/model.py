# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console sabitleri ve Türkçe etiketler."""

from __future__ import annotations

OPPORTUNITY_STATUSES = ("open", "resolved", "ignored")

OPPORTUNITY_STATUS_TR = {
    "open": "Açık",
    "resolved": "Çözüldü",
    "ignored": "Yok sayıldı",
}

OPPORTUNITY_KIND_TR = {
    "low_ctr": "Yüksek gösterim, düşük CTR",
    "position_4_10": "Pozisyon 4-10 fırsatı",
    "position_11_20": "Pozisyon 11-20 fırsatı",
    "traffic_drop": "Trafik düşüşü",
    "rank_drop": "Sıralama düşüşü",
    "new_query": "Yeni sorgu",
    "lost_query": "Kaybolan sorgu",
    "cannibalization": "Sorgu yamyamlaşması",
    "index_anomaly": "İndeks anomalisi",
}

SITEMAP_SUBMISSION_STATUS_TR = {
    "pending_approval": "Onay bekliyor",
    "approved": "Onaylandı (gönderilemedi, yeniden denenebilir)",
    "rejected": "Reddedildi",
    "submitted": "Google'a gönderildi",
}

DIMENSIONS = ("country", "device", "searchAppearance")
