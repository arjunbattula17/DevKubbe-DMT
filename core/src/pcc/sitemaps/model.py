# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Üçgenleme kategorileri ve Türkçe etiketler.

Sitemap ağacı (sitemaps/sitemap_urls), ayrıştırma hataları ve robots.txt Faz 4'te zaten toplanıyor
(bkz. pcc.crawl.runner._read_sitemaps). Burada yalnızca bu veriyle `pages` (in_sitemap/in_gsc/state)
arasındaki üçgenleme ve IndexNow onay akışı sabitleri tanımlanır.
"""

from __future__ import annotations

INDEXNOW_SUBMISSION_STATUS_TR = {
    "pending_approval": "Onay bekliyor",
    "approved": "Onaylandı",
    "rejected": "Reddedildi",
    "submitted": "Gönderildi",
}

# Veri eksikse kesin "indekste değil/indekste" iddiası yapılmaz — GSC'nin bilinen URL listesi (in_gsc) yalnızca
# performans verisi görülmüş adresleri içerir, gerçek zamanlı indeks durumu değildir (bkz. URL Denetimi, Faz 8).
TRIANGULATION_KINDS = {
    "sitemap_unreachable": {
        "title_tr": "Sitemap'te var ama taranamıyor",
        "detail_tr": "Bu adresler sitemap'te listeli; ancak son taramada hata/engel/kaldırılmış durumunda.",
    },
    "crawled_not_sitemap": {
        "title_tr": "Taranıyor ama sitemap'te yok",
        "detail_tr": ("Bu adresler başarıyla tarandı ancak hiçbir sitemap'te listelenmiyor. noindex, canonical'ı"
                      " başka adresi gösteren ve sorgu parametreli adresler sayılmaz."),
    },
    "gsc_not_sitemap": {
        "title_tr": "GSC'nin bilinen adresleri arasında ama sitemap'te yok",
        "detail_tr": "Bu adresler Search Console performans verisinde görülmüş; sitemap'te değiller.",
    },
    "sitemap_not_gsc": {
        "title_tr": "Sitemap'te var, GSC'nin bilinen adresleri arasında yok",
        "detail_tr": ("Bu adresler sitemap'te listeli ve taranabiliyor; ancak Search Console performans "
                      "verisinde henüz görülmedi ve hiç URL Denetimi yapılmadı. Bu, indekste olmadığı anlamına "
                      "GELMEZ — indeks durumu bilinmiyor; İndeksleme sayfasından 'Denetle' ile kesinleştirin."),
    },
    "sitemap_not_indexed": {
        "title_tr": "Sitemap'te var, URL Denetimine göre dizinde değil",
        "detail_tr": ("Bu adresler sitemap'te listeli ve taranabiliyor; Google URL Denetimi (DevKubbe ya da gsc-panel) "
                      "'dizinde değil' dedi. Uygun olanlar İndeksleme sayfasından onaylı partiyle Google'a "
                      "istenebilir."),
    },
}
