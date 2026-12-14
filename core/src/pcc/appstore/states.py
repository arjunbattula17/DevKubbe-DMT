# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Mağaza durum kataloğu (Faz 48): Apple/Google'ın ham durum kodları → Türkçe ad ve ton.

Ton: `ok` (yayında/kabul), `wait` (incelemede/bekliyor/işleniyor), `bad` (ret/hata), `neutral` (hazırlık, arşiv).
Katalogda olmayan kod "Bilinmeyen durum" olarak gösterilir, asla "yayında"/"uygun" sayılmaz (kural 6).
`notify` = bu duruma geçiş bildirim üretir (severity).
"""

from __future__ import annotations

from typing import Any

# (Türkçe ad, ton, bildirim önemi ya da None)
_IOS_VERSION: dict[str, tuple[str, str, str | None]] = {
    "PREPARE_FOR_SUBMISSION": ("Gönderime hazırlanıyor", "neutral", None),
    "READY_FOR_REVIEW": ("İncelemeye gönderilmeye hazır", "neutral", None),
    "WAITING_FOR_REVIEW": ("İnceleme sırasında (gönderildi)", "wait", "info"),
    "IN_REVIEW": ("Apple inceliyor", "wait", "info"),
    "WAITING_FOR_EXPORT_COMPLIANCE": ("İhracat uyumu bekleniyor", "wait", "warning"),
    "PENDING_CONTRACT": ("Sözleşme bekleniyor", "wait", "warning"),
    "PROCESSING_FOR_APP_STORE": ("Mağaza için işleniyor", "wait", None),
    "PROCESSING_FOR_DISTRIBUTION": ("Dağıtım için işleniyor", "wait", None),
    "PENDING_DEVELOPER_RELEASE": ("Onaylandı — yayına almanız bekleniyor", "ok", "success"),
    "PENDING_APPLE_RELEASE": ("Onaylandı — Apple yayına alacak", "ok", "success"),
    "ACCEPTED": ("Onaylandı", "ok", "success"),
    "READY_FOR_SALE": ("Yayında", "ok", "success"),
    "READY_FOR_DISTRIBUTION": ("Yayında", "ok", "success"),
    "PREORDER_READY_FOR_SALE": ("Ön siparişte", "ok", "success"),
    "REJECTED": ("Reddedildi", "bad", "error"),
    "METADATA_REJECTED": ("Mağaza bilgileri reddedildi", "bad", "error"),
    "INVALID_BINARY": ("Derleme geçersiz", "bad", "error"),
    "DEVELOPER_REJECTED": ("Gönderim geri çekildi", "neutral", "info"),
    "REMOVED_FROM_SALE": ("Satıştan kaldırıldı", "bad", "error"),
    "DEVELOPER_REMOVED_FROM_SALE": ("Satıştan kaldırıldı (sizin tarafınızdan)", "neutral", "warning"),
    "REPLACED_WITH_NEW_VERSION": ("Yeni sürümle değiştirildi", "neutral", None),
    "NOT_APPLICABLE": ("Uygulanamaz", "neutral", None),
}

_IOS_SUBMISSION: dict[str, tuple[str, str, str | None]] = {
    "READY_FOR_REVIEW": ("Gönderim hazırlanıyor", "neutral", None),
    "WAITING_FOR_REVIEW": ("Gönderildi, inceleme bekleniyor", "wait", None),
    "IN_REVIEW": ("İncelemede", "wait", None),
    "UNRESOLVED_ISSUES": ("Sorun bildirildi (ret)", "bad", "error"),
    "CANCELING": ("İptal ediliyor", "neutral", None),
    "COMPLETING": ("Tamamlanıyor", "wait", None),
    "COMPLETE": ("İnceleme tamamlandı", "ok", None),
}

_IOS_BUILD: dict[str, tuple[str, str, str | None]] = {
    "PROCESSING": ("Derleme işleniyor", "wait", None),
    "VALID": ("Derleme hazır", "ok", None),
    "FAILED": ("Derleme işlenemedi", "bad", "error"),
    "INVALID": ("Derleme geçersiz", "bad", "error"),
}

_PLAY_TRACK: dict[str, tuple[str, str, str | None]] = {
    "draft": ("Taslak", "neutral", None),
    "inProgress": ("Kademeli yayında", "ok", "success"),
    "halted": ("Yayın durduruldu", "bad", "warning"),
    "completed": ("Yayında", "ok", "success"),
}

_CATALOG = {
    ("ios", "version"): _IOS_VERSION,
    ("ios", "submission"): _IOS_SUBMISSION,
    ("ios", "build"): _IOS_BUILD,
    ("android", "track"): _PLAY_TRACK,
}

PLAY_TRACK_TR = {"production": "Üretim", "beta": "Açık test", "alpha": "Kapalı test", "internal": "Dahili test"}


def describe(platform: str, kind: str, state: str | None) -> dict[str, Any]:
    if state is None:
        return {"state_tr": "Ölçülmedi", "tone": "neutral", "notify": None}
    entry = _CATALOG.get((platform, kind), {}).get(state)
    if entry is None:
        return {"state_tr": f"Bilinmeyen durum ({state})", "tone": "neutral", "notify": None}
    return {"state_tr": entry[0], "tone": entry[1], "notify": entry[2]}


IOS_PLATFORM_TR = {"IOS": "iOS", "MAC_OS": "macOS", "TV_OS": "tvOS", "VISION_OS": "visionOS"}


def track_tr(track: str | None) -> str | None:
    if track is None:
        return None
    return PLAY_TRACK_TR.get(track, track)
