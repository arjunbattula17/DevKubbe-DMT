# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""SEO Çalışmaları sabitleri ve Türkçe etiketler."""

from __future__ import annotations

# Hücrede satır yoksa durum "yapilmadi"dır: hiç işaretlenmemiş proje ile bilerek "yapılmadı"ya döndürülen aynı görünür.
STATUSES = ("yapilmadi", "planlandi", "suruyor", "yapildi", "gerekmez")
STATUS_TR = {
    "yapilmadi": "Yapılmadı",
    "planlandi": "Planlandı",
    "suruyor": "Sürüyor",
    "yapildi": "Yapıldı",
    "gerekmez": "Gerekmez",
}

CATEGORIES = ("backlink", "teknik", "icerik", "yapisal_veri", "hiz", "yerel", "geo", "diger")
CATEGORY_TR = {
    "backlink": "Backlink",
    "teknik": "Teknik SEO",
    "icerik": "İçerik",
    "yapisal_veri": "Yapısal veri",
    "hiz": "Hız",
    "yerel": "Yerel SEO",
    "geo": "GEO",
    "diger": "Diğer",
}

# Faz 56b: yayın yerleri (çalışmanın bağlantısının durduğu dış sayfalar). Silinmez; kalkan bağlantı "kaldırıldı".
LINK_KINDS = ("yazi", "profil", "baglanti_sayfasi", "belge", "tanitim", "forum", "dizin", "diger")
LINK_KIND_TR = {
    "yazi": "Yazı",
    "profil": "Profil / hakkında",
    "baglanti_sayfasi": "Bağlantı sayfası",
    "belge": "Belge",
    "tanitim": "Tanıtım yazısı",
    "forum": "Forum",
    "dizin": "Dizin",
    "diger": "Diğer",
}
LINK_STATUSES = ("yayinda", "dogrulandi", "sorunlu", "kaldirildi")
LINK_STATUS_TR = {
    "yayinda": "Yayında",
    "dogrulandi": "Doğrulandı",
    "sorunlu": "Sorunlu",
    "kaldirildi": "Kaldırıldı",
}
LINK_RELS = ("takipli", "takipsiz", "bilinmiyor")
LINK_REL_TR = {"takipli": "Takipli (dofollow)", "takipsiz": "Takipsiz (nofollow)", "bilinmiyor": "Bilinmiyor"}
LINK_SOURCES = ("elle", "backlink_bot", "web_arama")
LINK_SOURCE_TR = {"elle": "Elle", "backlink_bot": "Backlink botu", "web_arama": "Web araması"}

TITLE_MAX = 200
DESCRIPTION_MAX = 20000
REFERENCE_MAX = 1000
NOTE_MAX = 4000
EVIDENCE_MAX = 1000
URL_MAX = 2000
LINK_TEXT_MAX = 500
IMPORT_MAX = 1024 * 1024  # takip.csv metni (bot dosyaları ~60 KB)
IMPORT_ROWS_MAX = 2000
