# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kural motorunun ortak veri tipleri: sonuç durumları, dedektör çıktısı ve çalışma bağlamı."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.rules.ai import AiJudge
    from pcc.rules.fetch import Fetcher

# Motor sürümü: dedektör davranışı değişince yükseltilir. Öz-test kayıtları ve (Faz 5'te) kural sonuçları
# hangi motorla üretildiğini taşır; sürüm değişince aktif kuralların testleri yeniden çalıştırılır.
# 1.1.0: indexable, in_sitemap, http_header, hreflang_valid, image_props, gsc_metric_threshold ve
#        robots_ai_access dedektörleri çalışır hale geldi (bağlama site verisi alanları eklendi).
# 1.2.0: indexable `intentional_noindex` (Faz 53): noindex olup sitemap'te olmayan sayfa kasıtlı sayılır (UYARI,
#        önem "info"); Outcome.severity ile dedektör bulgunun önemini kuralınkinin altına indirebilir.
ENGINE_VERSION = "1.2.0"

PASS = "PASS"  # noqa: S105 — sonuç durumu adı, parola değil
FAIL = "FAIL"
WARN = "WARN"
NOT_APPLICABLE = "NOT_APPLICABLE"
ERROR = "ERROR"
SKIPPED = "SKIPPED"
STATUSES = (PASS, FAIL, WARN, NOT_APPLICABLE, ERROR, SKIPPED)
STATUS_TR = {PASS: "GEÇTİ", FAIL: "KALDI", WARN: "UYARI", NOT_APPLICABLE: "UYGULANAMAZ", ERROR: "HATA",
             SKIPPED: "ATLANDI"}

# Varsayılan bağlam değerleri (testler ve yapıştırılmış HTML için)
DEFAULT_PAGE_URL = "https://ornek.com/sayfa"
TEST_NOW = datetime(2026, 6, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class Outcome:
    """Tek bir dedektörün bir sayfa üzerindeki sonucu.

    message  : kullanıcıya gösterilen Türkçe açıklama ("Title 34 karakter (önerilen 30–65)")
    measured : karşılaştırılabilir ölçümler (testlerdeki 'evidence' alanı bunlarla eşleştirilir)
    evidence : örnek öğeler (seçici, metin kesiti, adres…) — en fazla birkaç tane
    reason   : makine için kısa neden kodu (ör. 'missing', 'network_disabled', 'phase_pending')
    severity : dedektörün önerdiği bulgu önemi (None → kuralın önemi). Bulgu Motoru bunu yalnız kuralın
               öneminden DÜŞÜKSE kullanır (dedektör önemi hiçbir zaman yükseltemez).
    """

    status: str
    message: str
    measured: dict[str, Any] = field(default_factory=dict)
    evidence: tuple[dict[str, Any], ...] = ()
    reason: str | None = None
    children: tuple[Outcome, ...] = ()
    severity: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"status": self.status, "message": self.message, "measured": self.measured,
                               "evidence": list(self.evidence)}
        if self.reason:
            out["reason"] = self.reason
        if self.severity:
            out["severity"] = self.severity
        if self.children:
            out["children"] = [c.to_dict() for c in self.children]
        return out


@dataclass(frozen=True, slots=True)
class HttpInfo:
    """Sayfanın HTTP yanıtı (tarayıcıdan ya da Laboratuvar'ın getirdiği sayfadan).

    headers      : küçük harfli başlık adları → değer
    header_scope : None → yanıtın TÜM başlıkları biliniyor (canlı istek, test). Küme → yalnızca bu başlıklar
                   kaydedildi (ör. tarayıcı anlık görüntüsünde yalnız X-Robots-Tag); kümede olmayan başlık
                   "yok" değil "bilinmiyor" sayılır.
    """

    status: int
    final_url: str
    headers: dict[str, str] = field(default_factory=dict)
    redirects: tuple[tuple[int, str], ...] = ()
    header_scope: frozenset[str] | None = None

    def knows(self, header: str) -> bool:
        return self.header_scope is None or header.lower() in self.header_scope


# --- site verisi (tarayıcının ve diğer merkezlerin veritabanına zaten yazdığı ölçümler) -------------------
@dataclass(frozen=True, slots=True)
class RobotsTxt:
    """Bir alan adının robots.txt yanıtı. status 0 → ulaşılamadı."""

    status: int
    body: str | None = None
    url: str | None = None
    fetched_at: str | None = None            # tarayıcı kaydının zamanı (bilgi)


@dataclass(frozen=True, slots=True)
class ImageProps:
    """İndirilip ölçülmüş görsel (Görsel Merkezi). Bilinmeyen değer None'dır, asla 0 değildir."""

    format: str | None
    width: int | None
    height: int | None
    bytes: int | None
    status: int | None                       # son indirme durumu (None → bilinmiyor)


@dataclass(frozen=True, slots=True)
class GscMetrics:
    clicks: int
    impressions: int
    position: float | None                   # gösterim yoksa None (ortalama konum tanımsız)

    @property
    def ctr(self) -> float | None:
        return self.clicks / self.impressions if self.impressions else None


@dataclass(frozen=True, slots=True)
class GscWindow:
    """Son veri gününde biten `days` günlük dönem [start, end] (Pasifik takvim günleri, ikisi de dahil)."""

    days: int
    start: str
    end: str
    pages: Mapping[str, GscMetrics]          # normalize edilmiş sayfa adresi → dönem toplamı


@dataclass(frozen=True, slots=True)
class GscData:
    """Projenin Search Console sayfa verisi. Sayfa dönemde hiç gösterim almadıysa listede yoktur (0 gösterim)."""

    property: str
    first_date: str                          # eldeki ilk veri günü
    last_date: str                           # eldeki son veri günü
    windows: Mapping[int, GscWindow]


@dataclass(frozen=True, slots=True)
class PeerPage:
    """hreflang karşılıklılığı için başka bir sayfanın son bilinen durumu (tarayıcı kaydı ya da canlı istek).

    state: ok | redirect | removed (4xx) — bilinmeyen sayfa için PeerPage oluşturulmaz.
    """

    state: str
    status: int | None
    hreflang: tuple[tuple[str, str], ...] = ()   # (dil kodu, mutlak adres)


@dataclass(slots=True)
class Context:
    """Bir sayfa değerlendirmesinin bağlamı. Saat, ağ ve AI dışarıdan verilir: motor deterministiktir.

    Site verisi alanları (robots, sitemap_urls, images, gsc, hreflang_peers) veritabanından doldurulur
    (pcc.rules.sitedata); veri yoksa boş kalır ve ilgili dedektör ATLANDI döner (asla GEÇTİ değil).
    """

    page_url: str = DEFAULT_PAGE_URL
    project_hosts: frozenset[str] = frozenset()
    slots: dict[str, str] = field(default_factory=dict)          # etkin slot seçicileri
    slot_overrides: frozenset[str] = frozenset()                  # kullanıcının tanımladığı slotlar (katı)
    now: datetime = TEST_NOW
    fetcher: Fetcher | None = None                                # None → ağ kontrolleri ATLANDI
    http: HttpInfo | None = None
    manual_verdicts: dict[str, dict[str, Any]] = field(default_factory=dict)
    ai: AiJudge | None = None                                     # None → AI değerlendirmesi kapalı
    rule_key: str | None = None
    robots: Mapping[str, RobotsTxt] = field(default_factory=dict)  # alan adı (küçük harf) → robots.txt
    sitemap_urls: frozenset[str] | None = None                    # sitemap'lerdeki adresler (normalize); None → yok
    images: Mapping[str, ImageProps] | None = None                # görsel adresi (normalize) → ölçüm
    gsc: GscData | None = None
    hreflang_peers: Mapping[str, PeerPage] | None = None          # sayfa adresi (normalize) → durum ve hreflang
