# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İndeksleme sabitleri ve Türkçe etiketler."""

from __future__ import annotations

from typing import Any

from pcc.i18n import tr_int

ENGINES = ("google", "bing", "yandex")
ENGINE_TR = {"google": "Google", "bing": "Bing", "yandex": "Yandex"}

BATCH_STATUS_TR = {
    "pending_approval": "Onay bekliyor",
    "approved": "Onaylandı (sırada)",
    "rejected": "Reddedildi",
    "running": "Gönderiliyor",
    "done": "Bitti",
    "failed": "Hata",
}

RESULT_TR = {
    "gonderildi": "Gönderildi",
    "dizinde": "Zaten dizinde",
    "kota": "Kota doldu",
    "reddedildi": "Google reddetti",
    "hata": "Hata",
    "yetki": "Mülke erişim yok",
    "kuyrukta": "Zaten kuyrukta",
    "atlandi": "Gönderilmedi",
}

# Google URL Denetimi kapsam metinleri (tr-TR ve İngilizce): istek gönderilebilecek dizin dışı durumlar.
# Faz 63: "Tarandı - şu anda dizine eklenmemiş" (crawled) bilerek yok — Google sayfayı görmüş ve almamış; istek
# göndermek bunu çözmez, günlük hakkı boşa harcar. O sayfalar içerik görevine gider (reasons.py crawled_not_indexed).
COVERAGE_PATTERNS = ("%bilinmiyor%", "%unknown to google%", "%keşfedildi%", "%discovered%")
# Google'ın eski bir hata yüzünden almadığı sayfa (404, noindex, 5xx): yalnız DevKubbe sayfayı Google'ın son
# taramasından SONRA açık ve noindex'siz gördüyse sıraya girer (service.google_candidates). robots.txt engeli yok:
# tarayıcı Googlebot kurallarını ayrıca ölçmediği için kalktığı doğrulanamaz.
RECOVERED_PATTERNS = ("%(404)%", "%not found%", "%noindex%", "%5xx%")
LOW_PRIORITY_PATHS = ("%/etiket/%", "%/tag/%", "%/sayfa/%", "%/page/%")

CREDENTIAL_BING_PREFIX = "bing:"
CREDENTIAL_YANDEX = "yandex"
SPARE_CANDIDATES = 20     # zaten dizinde çıkan ya da reddedilen adreslerin yerine denenecek ek aday
STALE_INSPECTION_DAYS = 2  # adayın denetimi bundan eskiyse göndermeden önce yeniden denetlenir (API bağlıysa)
LEGACY_FRESH_MINUTES = 30  # gsc-panel kopyası bundan eskiyse gönderim/aday hazırlığı öncesi tazelenir

# Faz 63: Google "Dizine eklenmesini iste" günlük düzeni (Faz 49 deneyinin ölçümüyle: hak hesap başına ~11/gün,
# kotadan sonra ~24 saatte açılır). Son parti "kota" ile bittiyse bu kadar dakika sonra yeniden sorulur (kota
# yanıtı hak harcamaz); kotasız bittiyse (hata, aday tükendi) en az bu kadar beklenir.
GOOGLE_KOTA_RETRY_MINUTES = 180
GOOGLE_BATCH_GAP_MINUTES = 60
# "Hata" veren adres (ör. Search Console sonucu gelmedi) bu kadar gün yeniden partiye girmez.
GOOGLE_ERROR_COOLDOWN_DAYS = 3
# Onaylanmayı/reddedilmeyi unutulmuş eski bir Google partisi otomatik gönderimi sonsuza dek durdurmasın: bu
# süreden eski "pending_approval" partiler "meşgul" sayılmaz (onaylanmış/çalışan partiler hâlâ engeller).
GOOGLE_PENDING_STALE_MINUTES = 16 * 60


def engine_sync_line(engine: str, res: dict[str, Any]) -> str:
    """Motor eşitlemesi sonucunu tek satır Türkçe özete çevirir (iş günlüğü ve Etkinlik paneli)."""
    name = ENGINE_TR.get(engine, engine)
    if res.get("skipped"):
        return f"{name}: atlandı ({res['skipped']})"
    parts = []
    if res.get("sites") is not None:
        # Motorda projeye bağlanmamış mülk de olabilir; sayılar farklıysa ikisi de yazılır (tablodaki site sayısı).
        linked = res.get("projects")
        parts.append(f"{tr_int(res['sites'])} site" + (f" (projeye bağlı: {tr_int(linked)})"
                                                       if linked is not None and linked != res["sites"] else ""))
    if res.get("sitemaps") is not None:
        parts.append(f"{tr_int(res['sitemaps'])} sitemap")
    errors = len(res.get("errors") or [])
    text = f"{name}: " + (", ".join(parts) + " eşitlendi" if parts else "eşitlenemedi" if errors else "eşitlendi")
    return f"{text} · {errors} hata" if errors else text
