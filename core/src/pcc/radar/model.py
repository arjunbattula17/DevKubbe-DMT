# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı (Faz 69): sabitler, varsayılan kaynaklar ve anahtar kelimeler, metin katlama, başlık benzerliği.

Saf fonksiyonlar: ağ, saat ve veritabanı yok (testler doğrudan dener).

- Katlama (`fold`): Türkçe büyük/küçük harf (I→ı, İ→i), şapka ve Türkçe harfler ASCII'ye (ç→c, ğ→g, ı→i, ö→o, ş→s,
  ü→u, â→a), Arapça harekeler atılır ve elif biçimleri birleşir. Anahtar kelime ve benzerlik hep katlanmış metinde.
- Anahtar kelime: 4 harf ve üstü kelime başında önek olarak aranır ("umre" → "umreye", "umrecilerin"); 4 harften
  kısa olan tam kelime ("hac" → "hacı"yı ya da "Hacettepe"yi yakalamaz). Arapça kelime metnin içinde aranır
  (önündeki "ال"/"و" ekleri yüzünden kelime başı aranamaz).
- Benzerlik: başlıktaki anlamlı kelimelerin ilk 5 harfi (Türkçe ekler için yaygın, basit kök yaklaşımı). Aynı olayın
  farklı kaynaklardaki haberleri bu köklerin örtüşmesiyle tek konuda birleşir.
"""

from __future__ import annotations

import html
import re
import unicodedata
from typing import Any

SOURCE_KINDS = ("rss", "sitemap", "page")
SOURCE_KIND_TR = {"rss": "RSS / Atom akışı", "sitemap": "Sitemap (yeni adresler)",
                  "page": "Duyuru sayfası (bağlantılar)"}
LANGS = ("tr", "ar", "en")
FILTERS = ("anahtar", "hepsi")
FILTER_TR = {"anahtar": "Yalnız anahtar kelimeye uyan haberler", "hepsi": "Kaynaktaki tüm haberler"}

STATUSES = ("yeni", "izleniyor", "yoksayildi", "yaziliyor", "taslak", "yayinda")
STATUS_TR = {
    "yeni": "Yeni",
    "izleniyor": "İzleniyor",
    "yoksayildi": "Yoksayıldı",
    "yaziliyor": "Yazılıyor",
    "taslak": "Yazıldı · taslak",
    "yayinda": "Yazıldı · yayında",
}
# Kullanıcının elle seçebildiği durumlar; "yaziliyor/taslak/yayinda" makale akışından gelir.
USER_STATUSES = ("yeni", "izleniyor", "yoksayildi", "taslak", "yayinda")
# Faz 75: yazısı yazılmış eşleşme (bağlı yazı: "Makale yazdır", depodaki .claude/gundem-radari.json ya da elle).
WRITTEN_STATUSES = ("taslak", "yayinda")
POST_KIND_TR = {"yeni": "Yeni yazı", "guncelleme": "Güncellenen yazı"}
POST_SOURCE_TR = {"claude": "Makale yazdır", "dosya": "Depodaki kayıt", "elle": "Elle bağlandı"}
URGENCIES = ("son_dakika", "guncel", "kalici")
URGENCY_TR = {"son_dakika": "Son dakika", "guncel": "Güncel", "kalici": "Kalıcı konu"}
EVAL_STATES = ("bekliyor", "degerlendirildi", "hata")
EVAL_STATE_TR = {"bekliyor": "Değerlendirilmedi", "degerlendirildi": "Değerlendirildi", "hata": "Değerlendirilemedi"}
CATEGORIES = ("vize", "ulasim", "kurallar", "fiyat", "saglik", "guvenlik", "duyuru", "etkinlik", "diger")
CATEGORY_TR = {"vize": "Vize", "ulasim": "Ulaşım / uçuş", "kurallar": "Kurallar / uygulama", "fiyat": "Fiyat / ücret",
               "saglik": "Sağlık", "guvenlik": "Güvenlik", "duyuru": "Resmî duyuru", "etkinlik": "Etkinlik / kafile",
               "diger": "Diğer"}
ACTIONS = ("yeni", "guncelle")
ACTION_TR = {"yeni": "Yeni yazı", "guncelle": "Mevcut yazıyı güncelle"}

# Sınırlar
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_ITEMS_PER_SOURCE = 200          # bir okumada kaynaktan alınan en çok haber
TITLE_MAX = 300
SUMMARY_MAX = 600
NOTE_MAX = 2000
FOCUS_MAX = 500
TITLE_TR_MAX = 160
TITLE_BATCH = 60  # başlık çevirisinde tek çağrıdaki konu sayısı
KEYWORDS_MAX = 60
KEYWORD_MAX_LEN = 60
TOPIC_WINDOW_DAYS = 7               # bu süreden eski konuya yeni haber eklenmez (yeni konu açılır)
FIRST_RUN_KEEP_DAYS = 3             # kaynağın ilk okumasında bundan eski haberler saklanmaz (eski arşiv yığılmasın)
EVAL_BATCH = 12                     # Claude'a tek istekte giden en çok konu
EVAL_MAX_ATTEMPTS = 3               # yanıtta bulunmayan konu bu kadar denemeden sonra "değerlendirilemedi"
EVAL_ITEMS_PER_TOPIC = 5            # istemde konu başına gösterilen en çok haber
EXISTING_PER_PROJECT = 3            # istemde proje başına gösterilen en çok benzer yazı
EXISTING_CLICK_DAYS = 90            # benzer yazının istemde yazılan GSC tıklama dönemi (Faz 71)
# Değerlendirme isteminin sürümü (Faz 72). 2 = stratejideki Gündem Radarı kuralı + benzer yazının tıkı (Faz 71).
# Yükseltilirse eski sürümle değerlendirilmiş açık konular bir kez yeniden değerlendirilir.
EVAL_VERSION = 2
# "Yeni makale yazılabilir": güncel sürümle değerlendirilmiş, öneri "yeni yazı", uygunluk en az bu kadar, durum açık.
WRITE_NEW_FIT_MIN = 60
OPEN_STATUSES = ("yeni", "izleniyor")

MODELS = ("haiku", "sonnet", "opus")

DEFAULT_KEYWORDS: tuple[str, ...] = (
    "umre", "umrah", "hac", "hacc", "hacı aday", "hajj", "nusuk", "mikat", "ihram", "kâbe", "mekke", "medine",
    "mescid-i haram", "mescid-i nebevi", "ravza", "tavaf", "suudi arabistan vize", "suudi vize",
    "makkah", "madinah", "pilgrim", "grand mosque", "prophet's mosque",
    "عمرة", "الحج", "نسك", "المسجد الحرام", "المسجد النبوي",
)

# Varsayılan kaynaklar (robots.txt'e uyar, yalnız GET). Google Haberler RSS'i robots.txt ile kapalıdır, eklenmez.
# Bing Haber aramaları kapalı başlar: Bing'in RSS kullanım koşulu "kişisel, ticari olmayan" kullanım diyor; açmak
# kullanıcının kararıdır (arayüzde not olarak görünür).
_BING_NOTE = ("Bing'in RSS kullanım koşulları kişisel ve ticari olmayan kullanımı öngörür; açmadan önce bu koşulu"
              " değerlendirin.")
DEFAULT_SOURCES: tuple[dict[str, Any], ...] = (
    {"builtin": "diyanet-hacumre", "name": "Diyanet Hac ve Umre Hizmetleri (duyurular)", "kind": "page",
     "url": "https://hacumre.diyanet.gov.tr/", "link_prefix": "/Detay/", "lang": "tr", "official": 1,
     "filter": "hepsi", "enabled": 1},
    {"builtin": "diyanet-haber", "name": "Diyanet Haber", "kind": "rss", "url": "https://www.diyanethaber.com.tr/rss",
     "lang": "tr", "official": 1, "filter": "anahtar", "enabled": 1},
    {"builtin": "aa-guncel", "name": "Anadolu Ajansı (güncel)", "kind": "rss",
     "url": "https://www.aa.com.tr/tr/rss/default?cat=guncel", "lang": "tr", "official": 0, "filter": "anahtar",
     "enabled": 1},
    {"builtin": "trt-haber", "name": "TRT Haber (gündem)", "kind": "rss",
     "url": "https://www.trthaber.com/gundem_articles.rss", "lang": "tr", "official": 0,
     "filter": "anahtar", "enabled": 1},
    {"builtin": "ntv-gundem", "name": "NTV (gündem)", "kind": "rss", "url": "https://www.ntv.com.tr/gundem.rss",
     "lang": "tr", "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "hurriyet-gundem", "name": "Hürriyet (gündem)", "kind": "rss",
     "url": "https://www.hurriyet.com.tr/rss/gundem", "lang": "tr", "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "sabah-gundem", "name": "Sabah (gündem)", "kind": "rss", "url": "https://www.sabah.com.tr/rss/gundem.xml",
     "lang": "tr", "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "yenisafak-gundem", "name": "Yeni Şafak (gündem)", "kind": "rss",
     "url": "https://www.yenisafak.com/rss?xml=gundem", "lang": "tr", "official": 0, "filter": "anahtar",
     "enabled": 1},
    # Faz 69b (2026-11-09): genel gündem akışlarında umre haberi seyrek; konu sayfaları (etiket) ve Suudi basını
    # eklendi. Her biri gerçek okuyucuyla denendi (robots.txt izinli, eşleşen haber var). Etiket sayfalarında haber
    # bağlantıları tek yol önekiyle seçilir; tarih taşımadıkları için ilk okuma temel çizgidir.
    {"builtin": "saudigazette", "name": "Saudi Gazette (Suudi Arabistan)", "kind": "rss",
     "url": "https://saudigazette.com.sa/rssFeed/74", "lang": "en", "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "trt-etiket-umre", "name": "TRT Haber: umre etiketi", "kind": "page",
     "url": "https://www.trthaber.com/etiket/umre/", "link_prefix": "/haber/", "lang": "tr", "official": 0,
     "filter": "anahtar", "enabled": 1},
    {"builtin": "trt-etiket-hac", "name": "TRT Haber: hac etiketi", "kind": "page",
     "url": "https://www.trthaber.com/etiket/hac/", "link_prefix": "/haber/", "lang": "tr", "official": 0,
     "filter": "anahtar", "enabled": 1},
    {"builtin": "ntv-umre", "name": "NTV: umre haberleri (dünya)", "kind": "page",
     "url": "https://www.ntv.com.tr/haberleri/umre", "link_prefix": "/dunya/", "lang": "tr", "official": 0,
     "filter": "anahtar", "enabled": 1},
    {"builtin": "milliyet-umre", "name": "Milliyet: umre haberleri", "kind": "page",
     "url": "https://www.milliyet.com.tr/haberleri/umre", "link_prefix": "/gundem/", "lang": "tr", "official": 0,
     "filter": "anahtar", "enabled": 1},
    {"builtin": "hurriyet-umre", "name": "Hürriyet: umre haberleri", "kind": "page",
     "url": "https://www.hurriyet.com.tr/haberleri/umre", "link_prefix": "/gundem/", "lang": "tr", "official": 0,
     "filter": "anahtar", "enabled": 1},
    # Turizm kaynakları (turizm sitesi odağı: Körfez'den Türkiye'ye gelen turistler). Yalnız anahtar kelimeye uyanlar.
    {"builtin": "turizmguncel", "name": "Turizm Güncel", "kind": "rss", "url": "https://www.turizmguncel.com/rss.xml",
     "lang": "tr", "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "turizmajansi", "name": "Turizm Ajansı", "kind": "rss", "url": "https://www.turizmajansi.com/rss",
     "lang": "tr", "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "dailysabah-tourism", "name": "Daily Sabah (turizm)", "kind": "rss",
     "url": "https://www.dailysabah.com/rss/business/tourism", "lang": "en", "official": 0, "filter": "anahtar",
     "enabled": 1},
    {"builtin": "hurriyet-arap-turist", "name": "Hürriyet: Arap turist haberleri", "kind": "page",
     "url": "https://www.hurriyet.com.tr/haberleri/arap-turist", "link_prefix": "/gundem/", "lang": "tr",
     "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "milliyet-arap-turist", "name": "Milliyet: Arap turist haberleri", "kind": "page",
     "url": "https://www.milliyet.com.tr/haberleri/arap-turist", "link_prefix": "/gundem/", "lang": "tr",
     "official": 0, "filter": "anahtar", "enabled": 1},
    {"builtin": "bing-umre", "name": "Bing Haberler: umre", "kind": "rss",
     "url": "https://www.bing.com/news/search?q=umre&format=rss", "lang": "tr", "official": 0, "filter": "hepsi",
     "enabled": 0, "note": _BING_NOTE},
    {"builtin": "bing-umre-vize", "name": "Bing Haberler: umre vizesi", "kind": "rss",
     "url": "https://www.bing.com/news/search?q=umre+vizesi&format=rss", "lang": "tr", "official": 0,
     "filter": "hepsi", "enabled": 0, "note": _BING_NOTE},
    {"builtin": "bing-nusuk", "name": "Bing Haberler: Nusuk", "kind": "rss",
     "url": "https://www.bing.com/news/search?q=nusuk&format=rss", "lang": "tr", "official": 0, "filter": "hepsi",
     "enabled": 0, "note": _BING_NOTE},
    {"builtin": "bing-umrah-ar", "name": "Bing Haberler: عمرة (Arapça)", "kind": "rss",
     "url": "https://www.bing.com/news/search?q=%D8%B9%D9%85%D8%B1%D8%A9&format=rss&setlang=ar",
     "lang": "ar", "official": 0, "filter": "hepsi", "enabled": 0, "note": _BING_NOTE},
)

SOURCE_PACKS: dict[str, tuple[dict[str, Any], ...]] = {"tr-hac-umre": DEFAULT_SOURCES}
# Projeye kelime girilmemişse kullanılan kelimeler pakete bağlıdır; paket seçili değilse kelime yoktur (proje
# kendi kelimelerini girer).
PACK_KEYWORDS: dict[str, tuple[str, ...]] = {"tr-hac-umre": DEFAULT_KEYWORDS}

# Faz 85: sitelere özel hazır radar ayarları (Faz 69b) koddan kurulum profiline taşındı (`pcc.profile`,
# `radar.presets`). Hazır haber kaynakları `SOURCE_PACKS` ile seçilir (`radar.source_pack` ayarı).

_TR_MAP = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u",
                         "\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627", "\u0671": "\u0627",
                         "\u0649": "\u064a", "\u2019": "'", "\u2018": "'"})
_HARAKAT = re.compile("[\u064b-\u0652\u0670\u0640]")  # harekeler, üstün elif, uzatma çizgisi
_ARABIC = re.compile("[\u0600-\u06ff]")
_WORD = re.compile("[a-z0-9\u0621-\u064a]+")
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_JOIN = re.compile("[-'\u2010\u2011]")
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u00ad]")

STOPWORDS = frozenset("""
ve ile icin bir bu da de mi mu ne gibi olan olarak daha en cok ki su o ya veya ama her tum kadar sonra once yeni
son dakika haber haberi oldu etti yapildi aciklandi icinde uzere diye kez yil yili gun bin milyon olacak olan
basladi var yok degil hem ise iste nasil neden niye hangi kim nerede bugun yarin dun the and for of to in on with
a an is are was be by at from as that this it its new news says said
في من على الى إلى عن مع هذا هذه التي الذي ذلك تلك بعد قبل كل عام
""".split())  # noqa: SIM905


def fold(text: str) -> str:
    """Karşılaştırma için katlanmış metin (bkz. modül açıklaması)."""
    text = text.replace("I", "ı").replace("İ", "i").lower()
    text = unicodedata.normalize("NFC", text).translate(_TR_MAP)
    text = _HARAKAT.sub("", text)
    # Kalan birleşik işaretler (ör. "kâbe" NFD ise) atılır.
    text = "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))
    return _SPACE.sub(" ", text).strip()


def clean_text(value: Any, limit: int) -> str | None:
    """HTML etiketleri ve varlıkları çözülmüş, görünmez karakterleri atılmış, kırpılmış düz metin."""
    if value is None:
        return None
    text = html.unescape(_TAG.sub(" ", html.unescape(str(value))))
    text = _SPACE.sub(" ", _CONTROL.sub("", text)).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text or None


def _stem(word: str) -> str:
    if _ARABIC.search(word):
        for prefix in ("وال", "بال", "لل", "ال"):
            if word.startswith(prefix) and len(word) - len(prefix) >= 3:
                word = word[len(prefix):]
                break
        return word[:5]
    return word[:5]


def tokens(text: str) -> list[str]:
    """Başlığın anlamlı kelime kökleri (sıralı, tekrarsız)."""
    out: list[str] = []
    for word in _WORD.findall(fold(text)):
        if word in STOPWORDS or (len(word) < 3 and not word.isdigit()) or (word.isdigit() and len(word) != 4):
            continue
        stem = _stem(word)
        if stem not in out:
            out.append(stem)
    return out


def same_topic(a: list[str] | set[str], b: list[str] | set[str]) -> float:
    """İki başlığın aynı olayı anlatma puanı (0 = farklı). En az 2 ortak kök gerekir; Jaccard ≥ 0,45 ya da en az 4
    ortak kökle kısa başlığın %70'i örtüşmeli."""
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    if inter < 2:
        return 0.0
    jaccard = inter / len(sa | sb)
    if jaccard >= 0.45:
        return jaccard
    if inter >= 4 and inter / min(len(sa), len(sb)) >= 0.7:
        return max(jaccard, 0.45)
    return 0.0


def overlap(a: list[str] | set[str], b: list[str] | set[str]) -> int:
    return len(set(a) & set(b))


def normalize_keywords(values: Any) -> list[str]:
    """Kullanıcı listesi: kırpılır, katlanmış hâline göre tekrarlar atılır, sınırlanır."""
    if not isinstance(values, list):
        raise ValueError("Anahtar kelimeler liste olmalı")
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        if not isinstance(raw, str):
            continue
        word = _SPACE.sub(" ", _CONTROL.sub("", raw)).strip()
        key = fold(word)
        if not key or key in seen:
            continue
        if len(word) > KEYWORD_MAX_LEN:
            raise ValueError(f"Anahtar kelime en çok {KEYWORD_MAX_LEN} karakter olabilir: {word[:20]}…")
        if len(key) < 3:
            raise ValueError(f"Anahtar kelime en az 3 harf olmalı: {word}")
        seen.add(key)
        out.append(word)
    if len(out) > KEYWORDS_MAX:
        raise ValueError(f"En çok {KEYWORDS_MAX} anahtar kelime eklenebilir")
    return out


def _match_form(text: str) -> str:
    """Eşleştirme biçimi: katlanmış metinden tire ve kesme atılır ("Mescid-i Haram" = "Mescidi Haram",
    "Arabistan'a" = "Arabistana"); kelime ve metin aynı biçime çevrildiği için önek araması bozulmaz."""
    return _JOIN.sub("", fold(text))


def compile_keywords(keywords: list[str] | tuple[str, ...]) -> list[tuple[str, re.Pattern[str]]]:
    """(özgün kelime, eşleştirme biçimindeki metinde arayan desen) listesi."""
    out: list[tuple[str, re.Pattern[str]]] = []
    for word in keywords:
        key = _match_form(word)
        if not key:
            continue
        body = re.escape(key)
        if _ARABIC.search(key):
            pattern = re.compile(body)
        elif len(key.replace(" ", "")) < 4:
            pattern = re.compile(rf"(?<![a-z0-9]){body}(?![a-z0-9])")
        else:
            pattern = re.compile(rf"(?<![a-z0-9]){body}")
        out.append((word, pattern))
    return out


def match_keywords(text: str, compiled: list[tuple[str, re.Pattern[str]]]) -> list[str]:
    folded = _match_form(text)
    return [word for word, pattern in compiled if pattern.search(folded)]
