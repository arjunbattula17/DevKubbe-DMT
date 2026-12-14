# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Search Console "Sayfa dizine ekleme" nedenlerinin kataloğu (Faz 35).

Google'ın verdiği Türkçe/İngilizce neden metinleri sabit anahtarlara eşlenir. Her anahtar için: beklenen bir
durum mu (kasıtlı noindex gibi — kural 6: "sağlıklı" denmez ama "kritik" de sayılmaz), PCC'nin kendi
yapabileceği işlem ve kod gerektiren düzeltme için Claude Code'a verilecek Türkçe talimat.

Katalogda olmayan bir neden metni geldiğinde `match_reason` None döner; arayan taraf bunu "bilinmeyen neden"
olarak işaretler ve "uygun" göstermez (kural 6) — bkz. `UNKNOWN_INSTRUCTION`.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReasonCatalogEntry:
    key: str
    expected: bool  # Kasıtlı/beklenen bir durum mu (ör. noindex ile hariç tutulan sayfalar)
    pcc_action: str  # PCC'nin kendi yapabileceği işlem: "index_candidate" | "live_check" | "sitemap_check" | ""
    instruction_tr: str  # Kod gerektiren düzeltme için Claude Code'a verilecek talimat
    # Search Console'da bu neden için "Düzeltmeyi doğrula" düğmesi sunuluyor mu. İlk canlı denemede (Umre
    # Dünyası) birçok nedende düğme "yok" sanılmıştı; asıl sebep düğme metninin büyük harfle ("DÜZELTMEYİ")
    # gelmesi ve eşleşmemesiydi. 2026-10-20 bir sitenin salt-okunur kontrolünde Keşfedildi/Tarandı, alternatif
    # sayfa ve kopya (standart seçilmemiş) dahil 10 nedenin hepsinde düğme vardı; yalnız "Google farklı bir
    # standart seçti" satırında doğrulama sütunu "Yok" ve düğme yoktu.
    validatable: bool = True


CATALOG: dict[str, ReasonCatalogEntry] = {
    "discovered_not_indexed": ReasonCatalogEntry(
        key="discovered_not_indexed", expected=False, pcc_action="index_candidate",
        instruction_tr=("Sayfa Google tarafından keşfedildi ama henüz dizine alınmadı. Sayfa canlıda 200,"
                        " indekslenebilir ve sitemap'teyse içerik zayıflığı ya da iç bağlantı eksikliği"
                        " olabilir: ilgili sayfaya başka sayfalardan bağlantı eklenmesi, içerik derinliği"
                        " ve tekillik kontrol edilmeli.")),
    # Faz 63: dizine ekleme isteği bu nedeni çözmez (Google sayfayı görüp almamış) ve günlük hakkı (~11) boşa
    # harcar; istek kuyruğuna girmez (model.COVERAGE_PATTERNS), "Sorunu çöz" içerik görevi açar.
    "crawled_not_indexed": ReasonCatalogEntry(
        key="crawled_not_indexed", expected=False, pcc_action="",
        instruction_tr=("Sayfa tarandı ama Google dizine almadı; dizine ekleme isteği bunu çözmez, sayfanın"
                        " değeri artırılmalı. Her adres için: sitedeki benzer sayfalarla karşılaştır (aynı konuyu"
                        " işleyen, şablonu aynı, metni çok benzer sayfa var mı); içeriği özgün ve doyurucu hâle"
                        " getir (konuya özel bilgi, güncel tarih/fiyat, sık sorulanlar, ince ya da kopya bölümleri"
                        " yeniden yaz); başlık ve meta açıklama sayfaya özel olsun; ilgili sayfalardan ve"
                        " kategori/ana sayfadan bu adrese anlamlı iç bağlantı ekle. Adres değiştirilmez, sayfa"
                        " silinmez; iki sayfa gerçekten aynıysa birleştirme önerisini rapora yaz, kendin yapma.")),
    "not_found_404": ReasonCatalogEntry(
        key="not_found_404", expected=False, pcc_action="live_check",
        instruction_tr=("Sayfa 404 dönüyor. Hâlâ hatalıysa: adres kalıcı olarak kaldırıldıysa sitemap'ten"
                        " çıkarılmalı ve ilgili iç bağlantılar güncellenmeli/kaldırılmalı; adres taşındıysa"
                        " 308/301 yönlendirme eklenmeli.")),
    "server_error_5xx": ReasonCatalogEntry(
        key="server_error_5xx", expected=False, pcc_action="live_check",
        instruction_tr=("Sayfa sunucu hatası (5xx) veriyor. Hâlâ hatalıysa sayfanın veri kaynağı (SSR/veri"
                        " çekme) incelenmeli; geçici hata ise tekrar denenmeli.")),
    "redirect_error": ReasonCatalogEntry(
        key="redirect_error", expected=False, pcc_action="live_check",
        instruction_tr="Yönlendirme zinciri hatalı/döngüsel. Yönlendirme hedefi düzeltilmeli (tek atlama).",
    ),
    "redirect_page": ReasonCatalogEntry(
        key="redirect_page", expected=True, pcc_action="sitemap_check",
        instruction_tr=("Sayfa başka bir adrese yönlendiriyor; bu genelde beklenen bir durumdur. Adres"
                        " sitemap'te duruyorsa (yönlendiren adresin sitemap'te kalması çelişki) sitemap'ten"
                        " çıkarılmalı.")),
    "excluded_noindex": ReasonCatalogEntry(
        key="excluded_noindex", expected=True, pcc_action="sitemap_check",
        instruction_tr=("Sayfa 'noindex' etiketiyle kasıtlı olarak hariç tutulmuş. Adres sitemap'te"
                        " duruyorsa bu bir çelişkidir: ya noindex kaldırılmalı ya da sitemap'ten"
                        " çıkarılmalı.")),
    "blocked_robots": ReasonCatalogEntry(
        key="blocked_robots", expected=True, pcc_action="sitemap_check",
        instruction_tr=("robots.txt tarafından engellenmiş. Adres sitemap'te duruyorsa aynı çelişki geçerli:"
                        " robots.txt kuralı ya da sitemap kaydı düzeltilmeli.")),
    "alternate_canonical": ReasonCatalogEntry(
        key="alternate_canonical", expected=True, pcc_action="",
        instruction_tr=("Sayfanın doğru bir standart (canonical) etiketi var ve Google başka bir sayfayı"
                        " standart seçti. Genelde beklenen bir durumdur; yalnız canonical hedefi yanlış bir"
                        " sayfayı gösteriyorsa düzeltilmeli.")),
    "duplicate_no_canonical": ReasonCatalogEntry(
        key="duplicate_no_canonical", expected=False, pcc_action="",
        instruction_tr=("Kopya içerik, standart sayfa seçilmemiş. Sayfaya açık bir canonical etiketi"
                        " eklenmeli ya da içerik özgünleştirilmeli.")),
    "duplicate_google_chose": ReasonCatalogEntry(
        key="duplicate_google_chose", expected=False, pcc_action="", validatable=False,
        instruction_tr=("Kopya içerik, Google kullanıcıdan farklı bir standart sayfa seçti. canonical etiketi"
                        " ile Google'ın seçtiği sayfanın örtüşüp örtüşmediği kontrol edilmeli.")),
    "blocked_other_4xx": ReasonCatalogEntry(
        key="blocked_other_4xx", expected=False, pcc_action="live_check",
        instruction_tr=("Sayfa 404 dışında bir 4xx kodu (401/403/410/429…) döndürüyor. Hâlâ hatalıysa: sayfa"
                        " herkese açık olmalıysa erişim engeli (yetki, bot koruması, hız sınırı) kaldırılmalı;"
                        " kasıtlı olarak kapalıysa sitemap'ten ve iç bağlantılardan çıkarılmalı.")),
    "soft_404": ReasonCatalogEntry(
        key="soft_404", expected=False, pcc_action="live_check",
        instruction_tr=("Google sayfayı içerik olarak boş/hata sayfası gibi görüyor (soft 404). Sayfa"
                        " gerçekten boşsa 404 döndürülmeli ya da içerik eklenmeli.")),
}

# Google'ın Türkçe/İngilizce arayüz metinlerinden katalog anahtarına eşleme. Büyük/küçük harf ve sondaki
# noktalama göz ardı edilir (bkz. normalize_reason_text).
_TEXT_TO_KEY: dict[str, str] = {
    "keşfedildi - şu anda dizine eklenmemiş": "discovered_not_indexed",
    # Google'ın gerçek Türkçe arayüz metni "eklenmemiş" değil "eklenmiş değil" imiş (2026-10-19 canlı
    # denemede büyük bir sitede 2390 sayfalık bu neden eski metinle eşleşmediği için "bilinmiyor" sayılmıştı).
    "keşfedildi - şu anda dizine eklenmiş değil": "discovered_not_indexed",
    "discovered - currently not indexed": "discovered_not_indexed",
    "tarandı - şu anda dizine eklenmemiş": "crawled_not_indexed",
    "tarandı - şu anda dizine eklenmiş değil": "crawled_not_indexed",
    "crawled - currently not indexed": "crawled_not_indexed",
    "bulunamadı (404)": "not_found_404",
    "not found (404)": "not_found_404",
    "sunucu hatası (5xx)": "server_error_5xx",
    "server error (5xx)": "server_error_5xx",
    "yeniden yönlendirme hatası": "redirect_error",
    "redirect error": "redirect_error",
    "yönlendirmeli sayfa": "redirect_page",
    "page with redirect": "redirect_page",
    "\"noindex\" etiketi tarafından hariç tutuldu": "excluded_noindex",
    "excluded by \"noindex\" tag": "excluded_noindex",
    "robots.txt tarafından engellendi": "blocked_robots",
    "blocked by robots.txt": "blocked_robots",
    "doğru standart etikete sahip alternatif sayfa": "alternate_canonical",
    "alternate page with proper canonical tag": "alternate_canonical",
    "kopya, google kullanıcıdan farklı bir standart sayfa seçti": "duplicate_google_chose",
    "duplicate, google chose different canonical than user": "duplicate_google_chose",
    "kopya - standart sayfa seçilmedi": "duplicate_no_canonical",
    # Google'ın gerçek Türkçe arayüz metni (2026-10-20, bir sitede "bilinmiyor" düşmüştü).
    "kullanıcı tarafından seçilen standart sayfa olmadan kopya": "duplicate_no_canonical",
    "duplicate without user-selected canonical": "duplicate_no_canonical",
    "başka bir 4xx sorunu nedeniyle engellendi": "blocked_other_4xx",
    "blocked due to other 4xx issue": "blocked_other_4xx",
    "soft 404": "soft_404",
}


def normalize_reason_text(text: str) -> str:
    return " ".join(text.strip().lower().split())


def reason_key_for(text: str) -> str | None:
    """Google'ın verdiği neden metnini katalog anahtarına çevirir; bilinmiyorsa None."""
    return _TEXT_TO_KEY.get(normalize_reason_text(text))


def catalog_entry(text: str) -> ReasonCatalogEntry | None:
    key = reason_key_for(text)
    return CATALOG.get(key) if key else None


UNKNOWN_INSTRUCTION_TR = ("Bu neden DevKubbe'nin kataloğunda yok; otomatik işlem yapılmadı. Örnek adresler ve"
                          " Search Console'daki 'Doğrulama' sütunu elle incelenmeli.")
