# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80 ek (2026-11-23, kullanıcı isteği "sıra düşmesin, gerçekten fayda sağlasın"): aday seçimini ve kararı
gerçek arama sonuç sayfasına göre düzelten korumalar.

1. **Siteye özel tıklama eğrisi** (`site_curve`): sektör ortalaması eğri, Google'ın yapay zekâ özeti / öne çıkan
   snippet gösterdiği sorgularda tıklamayı olduğundan yüksek bekler. Sitenin kendi Search Console verisinden "bu
   sırada gerçekte ne kadar tıklanıyor" hesaplanır (az veride sektör eğrisine çekilir). Böylece AI özetinin genel
   etkisi beklentiye kendiliğinden girer.
2. **Soru sorgusu payı** (`question_share`): "nedir, ne zaman, kaç, nasıl…" bilgi sorguları yapay zekâ özetine en açık
   sorgulardır; cevap arama sayfasında verildiği için başlık değişikliği tıklamayı az değiştirir. Başlık denemesinin
   beklenen kazancı bu payla indirilir (sorgu başına AI özeti bilgisini Search Console vermez).
3. **Mevsimsellik** (`seasonal_block`): Ramazan/Hac-Kurban'a bağlı sorgular dönem yaklaşırken kendiliğinden artar;
   ölçüm (önce 28 + sonra 28 gün) dönemin yükselişine denk gelirse sonuç yanıltır. Bu yazılar o dönemde denenmez.
4. **Dalgalı sayfa** (`volatile`): son 28 gün önceki 28 güne göre site genelinden çok farklı oynayan sayfa (haber
   etkisi, yeni dizine girme) deneme için güvenilir taban değildir.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from pcc.gsc.opportunities import benchmark_ctr

if TYPE_CHECKING:
    from pcc.db.database import Database

CURVE_MAX_POSITION = 20
CURVE_PRIOR_IMPRESSIONS = 500.0     # sitenin verisi bu kadar gösterimden azsa sektör eğrisine yakın kalır
QUESTION_DISCOUNT = 0.5             # soru sorgularında başlık denemesinin beklenen kazancı bu oranda iner
VOLATILE_LOW, VOLATILE_HIGH = 0.6, 1.67
VOLATILE_MIN_IMPRESSIONS = 100
MEASURE_SPAN_DAYS = 56              # deneme + ölçüm süresi (önce 28 + sonra 28)
SEASON_LEAD_DAYS = {"ramadan": 60, "hajj": 120}   # talebin yükselmeye başladığı süre (gün)
SEASON_AFTER_DAYS = 30

# Türkçe, Arapça ve İngilizce soru kalıpları (çok dilli siteler için). `str` deseni Unicode'dur: `\b` ve `\w`
# Arapça harfleri de kelime harfi sayar. İngilizce yardımcı fiiller (is/are/can…) yalnız sorgunun başında soru sayılır
# ("umrah package is cheap" soru değildir). `؟`: Arapça soru işareti.
_QUESTION = re.compile(
    r"\b(nedir|ne demek|ne zaman|nerede|nereye|nasıl|nasil|neden|niçin|kaç|kac|hangi|kimdir|kim|ne kadar|ne kadardır)\b"
    r"|\b(mı|mi|mu|mü|mıdır|midir|mudur|müdür)\b"
    r"|(?<!\w)(ما|ماذا|كيف|كيفية|كم|هل|متى|أين|اين|لماذا)(?!\w)"
    r"|\b(what|how|when|where|why|which|who)\b"
    r"|^\s*(is|are|can|does|do|should|will)\b"
    r"|[?؟]", re.IGNORECASE)
# Arapça "حج" önek alabilir (الحج, للحج) ama "حجز" (rezervasyon) eşleşmemeli: harf sınırı açıkça yazılır. Umre (عمرة,
# umrah) bilerek yoktur: yıl boyu sürer; eklenirse umre sitelerinin neredeyse tüm yazıları mevsimsel sayılır.
_SEASON = {
    "ramadan": re.compile(r"ramazan|oruç|oruc|iftar|sahur|teravih|kadir gecesi|fitre"
                          r"|رمضان|إفطار|افطار|سحور|تراويح|ليلة القدر|عيد الفطر|زكاة الفطر"
                          r"|\bramadan\b|\bsuhoor\b|\btaraweeh\b|\beid (al|ul)[- ]?fitr\b", re.IGNORECASE),
    "hajj": re.compile(r"kurban|\bhac\b|\bhacc|haccı|arefe|bayram"
                       r"|(?<!\w)(ال|لل|و)?حج(?!\w)|عيد الأضحى|عيد الاضحى|أضحية|اضحية|عرفة"
                       r"|(?<!\w)(ال)?عيد(?!\w)(?!\s*الفطر)"
                       r"|\bhajj\b|\beid\b(?!\s*(al|ul)?[- ]?fitr)|\bqurbani\b|\barafat\b", re.IGNORECASE),
}
SEASONAL_SHARE = 0.3                # sorgu gösterimlerinin en az bu kadarı mevsimselse yazı mevsimseldir


def site_curve(db: Database, project_id: int, property_: str, start: str, end: str) -> dict[int, float]:
    """Sıra (1–20) → sitenin bu dönemdeki tıklama oranı, sektör eğrisiyle küçültülmüş."""
    rows = db.query("SELECT clicks, impressions, position FROM gsc_page_query WHERE project_id=? AND property=?"
                    " AND period_start=? AND period_end=?", (project_id, property_, start, end))
    agg: dict[int, list[float]] = {}
    for r in rows:
        b = max(1, min(CURVE_MAX_POSITION, round(float(r["position"] or 0))))
        a = agg.setdefault(b, [0.0, 0.0])
        a[0] += float(r["clicks"] or 0)
        a[1] += float(r["impressions"] or 0)
    curve = {}
    for b in range(1, CURVE_MAX_POSITION + 1):
        clicks, imps = agg.get(b, [0.0, 0.0])
        prior = benchmark_ctr(b) if b <= 10 else 0.01
        curve[b] = (clicks + CURVE_PRIOR_IMPRESSIONS * prior) / (imps + CURVE_PRIOR_IMPRESSIONS)
    return curve


def ctr_at(curve: dict[int, float] | None, position: float) -> float:
    if not curve:
        return benchmark_ctr(position)
    return curve.get(max(1, min(CURVE_MAX_POSITION, round(position))), 0.01)


def question_share(queries: list[dict[str, Any]]) -> float:
    total = sum(q["impressions"] for q in queries) or 0
    if not total:
        return 0.0
    return round(sum(q["impressions"] for q in queries if _QUESTION.search(q["query"] or "")) / total, 3)


def season_of(queries: list[dict[str, Any]]) -> str | None:
    total = sum(q["impressions"] for q in queries) or 0
    if not total:
        return None
    for kind, rx in _SEASON.items():
        if sum(q["impressions"] for q in queries if rx.search(q["query"] or "")) / total >= SEASONAL_SHARE:
            return kind
    return None


def seasonal_block(queries: list[dict[str, Any]], today: date) -> str | None:
    """Mevsimsel yazının ölçüm süresi dönemin yükselişine ya da kendisine denk geliyorsa Türkçe neden."""
    from pcc.impact.model import FIXED_RAMADAN_HAJJ

    kind = season_of(queries)
    if kind is None:
        return None
    end_of_measure = today + timedelta(days=MEASURE_SPAN_DAYS)
    for ev in FIXED_RAMADAN_HAJJ:
        if ev["kind"] != kind:
            continue
        rise = date.fromisoformat(ev["date_start"]) - timedelta(days=SEASON_LEAD_DAYS[kind])
        calm = date.fromisoformat(ev["date_end"]) + timedelta(days=SEASON_AFTER_DAYS)
        if rise <= end_of_measure and today <= calm:
            return f"{ev['title_tr']} dönemine bağlı yazı; ölçüm dönemin etkisine denk gelir"
    return None


def page_ratios(db: Database, project_id: int, property_: str, start: str, end: str) -> dict[str, float]:
    """Sayfa anahtarı → (son 28 gün / önceki 28 gün gösterim) ÷ site geneli aynı oran. Önceki dönemde az gösterimi
    olan sayfa yer almaz (oran güvenilmez)."""
    from pcc.growth import measure

    prev_start = (date.fromisoformat(start) - timedelta(days=28)).isoformat()
    cur: dict[str, float] = {}
    prev: dict[str, float] = {}
    for r in db.query("SELECT page, SUM(CASE WHEN date>=? THEN impressions ELSE 0 END) AS cur,"
                      " SUM(CASE WHEN date<? THEN impressions ELSE 0 END) AS prev FROM gsc_page_daily"
                      " WHERE project_id=? AND property=? AND date>=? AND date<? GROUP BY page",
                      (start, start, project_id, property_, prev_start, end)):
        k = measure.page_key(r["page"])
        cur[k] = cur.get(k, 0.0) + float(r["cur"] or 0)
        prev[k] = prev.get(k, 0.0) + float(r["prev"] or 0)
    site_cur, site_prev = sum(cur.values()), sum(prev.values())
    site_ratio = site_cur / site_prev if site_prev else 1.0
    out = {}
    for k, pv in prev.items():
        if pv >= VOLATILE_MIN_IMPRESSIONS and site_ratio > 0:
            out[k] = round((cur.get(k, 0.0) / pv) / site_ratio, 3)
    return out


def volatile(ratio: float | None) -> bool:
    return ratio is not None and not (VOLATILE_LOW <= ratio <= VOLATILE_HIGH)
