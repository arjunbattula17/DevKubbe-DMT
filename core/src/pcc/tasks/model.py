# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görev durumları, geçiş tablosu, aksiyon kanalları — saf, veritabanına bağımlı değildir."""

from __future__ import annotations

NEW = "new"
REVIEWED = "reviewed"
PLANNED = "planned"
IN_PROGRESS = "in_progress"
WAITING_APPROVAL = "waiting_approval"
DONE = "done"
DEPLOYED = "deployed"
VERIFYING = "verifying"
VERIFIED = "verified"
MONITORING = "monitoring"
COMPLETED = "completed"
FAILED = "failed"
REJECTED = "rejected"
IGNORED = "ignored"

STATUSES = (NEW, REVIEWED, PLANNED, IN_PROGRESS, WAITING_APPROVAL, DONE, DEPLOYED, VERIFYING, VERIFIED,
            MONITORING, COMPLETED, FAILED, REJECTED, IGNORED)
STATUS_TR = {
    NEW: "YENİ", REVIEWED: "İNCELENDİ", PLANNED: "PLANLANDI", IN_PROGRESS: "SÜRÜYOR",
    WAITING_APPROVAL: "ONAY BEKLİYOR", DONE: "TAMAMLANDI (İŞ)", DEPLOYED: "YAYINDA",
    VERIFYING: "DOĞRULANIYOR", VERIFIED: "DOĞRULANDI", MONITORING: "İZLENİYOR",
    COMPLETED: "BİTTİ", FAILED: "BAŞARISIZ", REJECTED: "REDDEDİLDİ", IGNORED: "YOK SAYILDI",
}

# Pano: 5 sütun (plan §15 Task Center).
BOARD_COLUMNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Yeni", (NEW, REVIEWED)),
    ("Planlı", (PLANNED, WAITING_APPROVAL)),
    ("Sürüyor", (IN_PROGRESS, DONE, DEPLOYED, VERIFYING)),
    ("Doğrulanıyor", (VERIFIED, MONITORING)),
    ("Bitti", (COMPLETED, FAILED, REJECTED, IGNORED)),
)

CLOSED_STATUSES = frozenset({COMPLETED, FAILED, REJECTED, IGNORED})
OPEN_STATUSES = frozenset(STATUSES) - CLOSED_STATUSES

# Aksiyon kanalları (içerik kaynağına göre; gerçek yürütme Faz 9/14).
CODE_CHANGE = "code_change"
CONTENT_CHANGE = "content_change"
CONTENT_SUGGESTION = "content_suggestion"
GSC_ACTION = "gsc_action"
INDEXNOW = "indexnow"
MANUAL = "manual"
ACTION_CHANNELS = (CODE_CHANGE, CONTENT_CHANGE, CONTENT_SUGGESTION, GSC_ACTION, INDEXNOW, MANUAL)
ACTION_CHANNEL_TR = {
    CODE_CHANGE: "Kod değişikliği (Claude)", CONTENT_CHANGE: "İçerik değişikliği (Claude)",
    CONTENT_SUGGESTION: "İçerik önerisi (AI taslak, insan uygular)", GSC_ACTION: "Search Console aksiyonu",
    INDEXNOW: "IndexNow bildirimi", MANUAL: "Elle yapılacak iş",
}

GSC_CLUSTER_PREFIX = "gsc."  # Faz 35: Search Console nedeni görevleri (`gsc.reason:<proje>:<neden>`)


def task_source(cluster_key: str | None) -> str:
    """Görevin kaynağı (arayüzde rozet): `gsc` = GSC "Sorunu çöz", `finding` = bulgu/küme, `manual` = elle."""
    if not cluster_key:
        return "manual"
    return "gsc" if cluster_key.startswith(GSC_CLUSTER_PREFIX) else "finding"


# Geçiş tablosu: hangi durumdan hangi duruma geçilebilir. Tanımsız geçiş reddedilir.
TRANSITIONS: dict[str, frozenset[str]] = {
    NEW: frozenset({REVIEWED, REJECTED, IGNORED}),
    REVIEWED: frozenset({PLANNED, NEW, REJECTED, IGNORED}),
    PLANNED: frozenset({WAITING_APPROVAL, IN_PROGRESS, REVIEWED, REJECTED, IGNORED}),
    WAITING_APPROVAL: frozenset({IN_PROGRESS, PLANNED, REJECTED}),
    IN_PROGRESS: frozenset({DONE, FAILED, PLANNED}),
    DONE: frozenset({DEPLOYED, FAILED, IN_PROGRESS}),
    DEPLOYED: frozenset({VERIFYING, FAILED}),
    VERIFYING: frozenset({VERIFIED, FAILED, DEPLOYED}),
    VERIFIED: frozenset({MONITORING, COMPLETED}),
    MONITORING: frozenset({COMPLETED, FAILED}),
    COMPLETED: frozenset(),
    FAILED: frozenset({NEW, PLANNED, IN_PROGRESS}),
    REJECTED: frozenset({NEW}),
    IGNORED: frozenset({NEW}),
}


class InvalidTransition(ValueError):
    pass


class ApprovalRequired(ValueError):
    pass


def validate_transition(current: str, target: str, *, risk: str, approved_at: str | None) -> None:
    """Geçersiz geçişleri ve onaysız risk C başlatmalarını reddeder."""
    if target not in STATUSES:
        raise InvalidTransition(f"Geçersiz görev durumu: {target}")
    allowed = TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidTransition(f"{STATUS_TR.get(current, current)} → {STATUS_TR.get(target, target)} geçişi geçersiz")
    if target == IN_PROGRESS and risk == "C" and not approved_at:
        raise ApprovalRequired("Risk C görevler yazılı onay olmadan başlatılamaz")
