# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80 — Büyüme Deneyleri: sabitler, durumlar ve saf karar kuralları.

Karar kuralları bilerek bu dosyada ve saf fonksiyonlardır (`decide`): eşikler değişirse `test_growth.py` örnekleri
birlikte güncellenir. Dil nedensellik iddia etmez: "değişiklik sonrası dönemde ölçülen" (bkz. impact/service.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pcc.i18n import tr_dec

ACTIONS = ("snippet", "content")
ACTION_TR = {"snippet": "Başlık ve açıklama", "content": "İçerik güçlendirme"}

# Durumlar (migration 0059 CHECK kısıtıyla aynı).
PREPARING = "hazirlaniyor"      # Claude oturumu kuyrukta/çalışıyor
REVIEW = "inceleme"             # değişiklik hazır, kullanıcı onayı bekliyor
PUSH_WAIT = "push_bekliyor"     # onaylandı, commit + push + deploy bekleniyor
MEASURING = "olculuyor"         # canlıda; önce/sonra penceresi doluyor
WATCHING = "izleniyor"          # kazandı; 90 güne kadar kazancın sürdüğü izlenir
REVERT_READY = "geri_alma_hazir"  # zararlı; eski hâl depoya yazıldı, push bekleniyor
RECOVERY = "toparlanma"         # geri alma canlıda; toparlanma ölçülüyor
CLOSED = "kapandi"
REJECTED = "reddedildi"
CANCELLED = "iptal"

ACTIVE_STATES = (PREPARING, REVIEW, PUSH_WAIT, MEASURING, WATCHING, REVERT_READY, RECOVERY)
# Otomatik pilotun "aynı anda en çok deney" sınırına giren durumlar (izleme ve toparlanma girmez).
LIMITED_STATES = (PREPARING, REVIEW, PUSH_WAIT, MEASURING, REVERT_READY)
STATE_TR = {
    PREPARING: "Hazırlanıyor", REVIEW: "İnceleme bekliyor", PUSH_WAIT: "Push bekliyor", MEASURING: "Ölçülüyor",
    WATCHING: "Kazandı · izleniyor", REVERT_READY: "Geri alma hazır · push bekliyor",
    RECOVERY: "Geri alındı · izleniyor",
    CLOSED: "Kapandı", REJECTED: "Reddedildi", CANCELLED: "İptal",
}

VERDICTS = ("kazandi", "notr", "zararli", "yetersiz", "karisik")
VERDICT_TR = {"kazandi": "Kazandı", "notr": "Etkisiz", "zararli": "Zararlı", "yetersiz": "Yetersiz veri",
              "karisik": "Karışık"}

# --- ölçüm pencereleri (gün) ----------------------------------------------------------------------------------------
WINDOW_DAYS = 28            # önce penceresi ve karar penceresi
EARLY_DAYS = 14             # ilk bakış: yalnız güçlü zarar
EXTENDED_DAYS = 56          # yetersiz veride pencere bu kadara uzar; kazandıysa ikinci izleme noktası
WATCH_DAYS = 90             # kazanç izlemesinin sonu
RECOVERY_DAYS = 28          # geri almadan sonra toparlanma ölçümü
OWN_CHANGE_GRACE_DAYS = 3   # ortak dosyalı yazıda deneyin kendi değişikliğinin taramada görülme payı

# --- karar eşikleri ---------------------------------------------------------------------------------------------------
MIN_BEFORE_CLICKS = 10
MIN_BEFORE_IMPRESSIONS = 300
MIN_AFTER_IMPRESSIONS = 100
WIN_REL_PCT = 15.0          # göreli tık değişimi (sayfa − site) en az bu kadar artmalı
WIN_MIN_CLICKS = 5.0        # ve 28 güne oranlı en az bu kadar ek tık
HARM_REL_PCT = -20.0
HARM_MIN_CLICKS = 5.0
EARLY_HARM_REL_PCT = -35.0  # 14. gün: yalnız bu kadar güçlü düşüş geri alma hazırlatır
CTR_INDEX_DROP = -15.0      # snippet: tık kazandı ama konuma göre CTR endeksi bu kadar düştüyse "karışık"
RANK_HARM_POSITIONS = 2.0   # ana sorgularda ortalama sıra bu kadar kötüleşirse (tık artmadıysa) zararlı
EARLY_RANK_HARM_POSITIONS = 3.0
LOST_GAIN_REL_PCT = 0.0     # izlemede göreli fark bunun altına inerse kazanç kaybolmuş sayılır

# --- aday seçimi ------------------------------------------------------------------------------------------------------
CANDIDATE_MIN_IMPRESSIONS = 200     # 28 günde
SNIPPET_MAX_POSITION = 10.5
SNIPPET_CTR_RATIO = 0.7             # CTR < 0,7 × beklenen
SNIPPET_TARGET_RATIO = 0.8          # beklenen ek tık: hedef CTR = 0,8 × beklenen
CONTENT_MIN_POSITION = 4.0
CONTENT_MAX_POSITION = 20.0
CONTENT_POSITION_GAIN = 3.0         # içerik güçlendirmede varsayılan konum kazancı (tahmin)
COOLDOWN_DAYS = 90                  # aynı sayfa + aynı eylem yeniden denenmeden önce
STABLE_DAYS = 28                    # dosyası son bu kadar günde commit almış sayfa aday olmaz (taban oynak)
MIN_EXPECTED_CLICKS = 3.0           # 28 günde bundan az beklenen kazanç aday sayılmaz
TOP_QUERIES = 10
PROTECTED_CLICK_SHARE = 0.05        # sitenin tıklamasının en az bu payını alan sayfa içerik deneyine girmez

# --- öğrenme ----------------------------------------------------------------------------------------------------------
PRIOR_STRENGTH = 2.0                # önselin (genel deneyim) ağırlığı, deney sayısı cinsinden
DEFAULT_WIN_PROB = 0.5              # hiç deney yokken
AUTOPILOT_BLOCK_HARM_RATE = 0.4     # bu oranda zarar ve
AUTOPILOT_BLOCK_MIN_RUNS = 3        # en az bu kadar sonuçlanmış deney → eylem otomatik pilottan çıkar
CONFOUNDED_WEIGHT = 0.5
# Beklenen ek tıkın ne kadarının gerçekleştiği (ölçülen / beklenen). Önsel: başlık değişikliği tahmine yakın, içerik
# güçlendirmede varsayılan 3 sıra yükselme iyimser olduğundan yarısı. Sonuçlanan deneylerle güncellenir.
GAIN_RATIO_PRIOR = {"snippet": 1.0, "content": 0.5}
GAIN_RATIO_MIN = 0.05
GAIN_RATIO_MAX = 2.0

# --- otomatik pilot ---------------------------------------------------------------------------------------------------
AUTOPILOT_MAX_WAITING = 2           # incelemede/push'ta bu kadar deney bekliyorsa yenisi hazırlanmaz
DIRTY_WARNING = ("Yazının dosyasında Claude'dan önce de commit edilmemiş değişiklik vardı; ölçüm yalnız bu deneyi"
                 " yansıtmayabilir")
NO_CHANGE_NOTE = "Claude dosya değiştirmedi"  # bu iptal bekleme süresi doğurur (aynı adayı her gün yeniden açmasın)
DEFAULT_MAX_ACTIVE = 5              # proje başına aynı anda sürmekte olan (hazırlanan…ölçülen) en çok deney


@dataclass(frozen=True)
class Totals:
    clicks: int
    impressions: int
    position: float | None
    days: int

    @property
    def ctr(self) -> float | None:
        return self.clicks / self.impressions if self.impressions else None

    def as_dict(self) -> dict[str, Any]:
        return {"clicks": self.clicks, "impressions": self.impressions,
                "position": round(self.position, 2) if self.position is not None else None,
                "ctr": round(self.ctr, 4) if self.ctr is not None else None, "days": self.days}


def pct(before: float, after: float) -> float | None:
    if not before:
        return None
    return round((after - before) / before * 100, 1)


def per_window(value: float, days: int, window: int = WINDOW_DAYS) -> float:
    """Kısmi pencerede sayıyı tam pencereye oranlar (14 günlük ilk bakışta ek tık 28 güne çevrilir)."""
    return value * window / days if days else 0.0


@dataclass(frozen=True)
class Decision:
    verdict: str | None      # None: henüz karar yok (veri birikiyor)
    reason_tr: str
    relative_pct: float | None
    extra_clicks: float | None


def decide(*, action: str, page_before: Totals, page_after: Totals, site_before: Totals, site_after: Totals,
           after_days: int, final: bool, ctr_index_before: float | None = None,
           ctr_index_after: float | None = None, confounded: bool = False, rank_before: float | None = None,
           rank_after: float | None = None) -> Decision:
    """Önce/sonra toplamlarından karar. `after_days`: sonra penceresinin istenen uzunluğu; `final`: karar noktası mı
    (False → yalnız güçlü zarar aranır). Ek tık 28 güne oranlanır ve site genelindeki değişim kadar düzeltilir."""
    if page_before.clicks < MIN_BEFORE_CLICKS and page_before.impressions < MIN_BEFORE_IMPRESSIONS:
        return Decision("yetersiz" if final else None,
                        f"Önce penceresinde veri az ({page_before.clicks} tık, {page_before.impressions} gösterim)",
                        None, None)
    if page_after.impressions < MIN_AFTER_IMPRESSIONS:
        return Decision("yetersiz" if final else None,
                        f"Sonra penceresinde gösterim az ({page_after.impressions})", None, None)
    page_pct = pct(page_before.clicks, per_window(page_after.clicks, after_days))
    site_pct = pct(site_before.clicks, per_window(site_after.clicks, after_days))
    if page_pct is None:
        # Önce tık yok (yalnız gösterim vardı): tık sayısının kendisi karar verir.
        extra = per_window(page_after.clicks, after_days) - page_before.clicks
        relative = None
    else:
        relative = round(page_pct - (site_pct or 0.0), 1)
        # Site geneli kadar değişim "beklenen"dir; ek tık bunun üstündeki kısımdır.
        expected_after = page_before.clicks * (1 + (site_pct or 0.0) / 100)
        extra = per_window(page_after.clicks, after_days) - expected_after
    extra = round(extra, 1)
    rank_drop = round(rank_after - rank_before, 2) if rank_before is not None and rank_after is not None else None
    if not final:
        if rank_drop is not None and rank_drop >= EARLY_RANK_HARM_POSITIONS:
            return Decision("zararli", f"İlk {after_days} günde ana sorgularda sıra düştü"
                                       f" ({tr_dec(rank_before or 0)} → {tr_dec(rank_after or 0)})", relative, extra)
        if relative is not None and relative <= EARLY_HARM_REL_PCT and -extra >= HARM_MIN_CLICKS:
            return Decision("zararli", f"İlk {after_days} günde güçlü düşüş (site geneline göre"
                                       f" %{tr_dec(relative)})", relative, extra)
        return Decision(None, "Veri birikiyor", relative, extra)
    win = (relative is None or relative >= WIN_REL_PCT) and extra >= WIN_MIN_CLICKS
    harm = (relative is None or relative <= HARM_REL_PCT) and -extra >= HARM_MIN_CLICKS
    if rank_drop is not None and rank_drop >= RANK_HARM_POSITIONS:
        rank_tr = f"ana sorgularda sıra {tr_dec(rank_before or 0)} → {tr_dec(rank_after or 0)}"
        # Faz 80 belgesi: sıra düştüyse tık artmadıysa zararlı (geri alınır), tık arttıysa karışık. "Arttı" = kazanç
        # eşiği kadar ek tık (göreli eşik tutmasa da); bir iki tıklık oynama artış sayılmaz.
        if win or extra >= WIN_MIN_CLICKS:
            return Decision("karisik", f"Tık arttı ama {rank_tr}; izlenmeli", relative, extra)
        return Decision("zararli", f"Sıra düştü: {rank_tr}", relative, extra)
    if win and action == "snippet" and ctr_index_before and ctr_index_after is not None:
        ctr_change = pct(ctr_index_before, ctr_index_after)
        if ctr_change is not None and ctr_change <= CTR_INDEX_DROP:
            return Decision("karisik", "Tık arttı ama konuma göre tıklama oranı düştü; artış başlıktan değil",
                            relative, extra)
    rel_tr = f"Site geneline göre %{tr_dec(relative)} fark, " if relative is not None else ""
    if win:
        verdict, reason = "kazandi", f"{rel_tr}28 günde ~{extra:.0f} ek tık"
    elif harm:
        verdict, reason = "zararli", f"{rel_tr}28 günde ~{-extra:.0f} tık kaybı"
    else:
        verdict, reason = "notr", "Fark eşiklerin altında (anlamlı artış ya da düşüş yok)"
    if confounded and verdict in ("kazandi", "zararli"):
        reason += " — ölçüm penceresinde başka değişiklik de var"
    return Decision(verdict, reason, relative, extra)


def decisive_point(points: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Deneyin kararını veren ölçüm noktası. `_apply_point` kararı veren noktayı `decisive` ile işaretler; eski
    kayıtlarda işaret yoktur: kararı olan ve "yetersiz" olmayan ilk nokta (14. gün erken zarar dahil) alınır. 28. günde
    "yetersiz" çıkıp 56. günde karara bağlanan deneyde ek tık 56. gün noktasındandır."""
    marked = next((m for m in points if m.get("decisive")), None)
    if marked is not None:
        return marked
    return next((m for m in points if m.get("verdict") and m.get("verdict") != "yetersiz"), None)
