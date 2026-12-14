# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görsel Merkezi filtre tanımları ve Türkçe etiketler.

Dokuz filtre: eksik, doğrulanamadı (dış site engeli), kopya, yanlış format, büyük, alt yok, OG yok, kapak yok,
referanssız.
"Kapak yok" (Faz 54) yalnız kendi cover_image seçicisini tanımlayan sayfa tiplerine bakar (genel varsayılan
seçici "article img, main img" kapak sayılmaz: yanlış "kapak yok" üretir); tarayıcının bu seçiciyle ölçmediği
sayfalar "ölçülmedi"dir, kapak yok sayılmaz (kural 6). Bkz. docs/phases/faz-54.md.
"""

from __future__ import annotations

LARGE_BYTES = 300 * 1024          # "büyük" eşiği: 300 KB üzeri
FORMAT_SUGGESTION_BYTES = 150 * 1024  # bu boyutun üzerinde png/jpeg → webp/avif önerisi
HEAVY_RASTER_FORMATS = ("png", "jpeg", "bmp")
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024  # bundan büyük görseller yerel önbellekte saklanmaz (yalnızca ölçü denenir)

FILTER_TITLES_TR: dict[str, str] = {
    "missing": "Eksik (erişilemiyor)",
    "blocked": "Doğrulanamadı (dış site engelledi)",
    "duplicate": "Kopya (aynı içerik)",
    "wrong_format": "Yanlış format (sıkıştırma önerisi)",
    "large": "Büyük dosya",
    "missing_alt": "Alt metni yok",
    "missing_og": "OG görseli yok",
    "no_cover": "Kapak yok",
    "orphan": "Kullanılmayan (artık hiçbir sayfada geçmiyor)",
}

FILTER_DETAILS_TR: dict[str, str] = {
    "missing": "Son indirme denemesinde erişilemedi (404/5xx/ağ hatası).",
    "blocked": ("Başka bir sitedeki görsel DevKubbe'nin isteğini reddetti (401/403/429). Ziyaretçinin tarayıcısında"
                " çoğu zaman açılır (ör. Wikimedia); eksik sayılmaz ama doğrulanmadı. Kalıcı çözüm görseli sitenin"
                " kendi sunucusuna almaktır."),
    "duplicate": ("Sayfada kullanılan aynı içerik baytı (SHA-256) birden fazla farklı dosyada duruyor; aynı dosyanın"
                  " http/https ya da önbellek sorgulu adresleri kopya sayılmaz."),
    "wrong_format": (f"Sayfada gösterilen PNG/JPEG/BMP ve {FORMAT_SUGGESTION_BYTES // 1024} KB üzeri; WebP/AVIF ile"
                     " küçülebilir. og:image paylaşım görselleri hariç (sosyal ağlar JPEG/PNG bekler)."),
    "large": f"Bir sayfada kullanılan ve {LARGE_BYTES // 1024} KB üzeri.",
    "missing_alt": "İçerik görseli olarak kullanılıyor ama alt metni boş.",
    "missing_og": "Bu sayfada og:image etiketi/görseli yok.",
    "no_cover": ("Sayfa tipinin kapak görseli seçicisi (cover_image) sayfada görsel bulamadı. Yalnız bu seçiciyi"
                 " tanımlayan sayfa tiplerine bakılır; yeni sürümle henüz taranmamış sayfalar ölçülmedi sayılır."),
    "orphan": ("Daha önce görülmüş ama artık hiçbir sayfadan kullanılmıyor (bilgi amaçlı; diğer sorun filtrelerine"
               " girmez)."),
}
