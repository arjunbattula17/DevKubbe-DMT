# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bulgu durumları, geçiş tablosu ve öncelik hesaplama — saf, veritabanına bağımlı değildir."""

from __future__ import annotations

from typing import Any

OPEN = "open"
REVIEWED = "reviewed"
IN_TASK = "in_task"
RESOLVED = "resolved"
REOPENED = "reopened"
SNOOZED = "snoozed"
IGNORED = "ignored"
FALSE_POSITIVE = "false_positive"
RULE_CHANGED = "rule_changed"

STATUSES = (OPEN, REVIEWED, IN_TASK, RESOLVED, REOPENED, SNOOZED, IGNORED, FALSE_POSITIVE, RULE_CHANGED)
STATUS_TR = {
    OPEN: "AÇIK", REVIEWED: "İNCELENDİ", IN_TASK: "GÖREVDE", RESOLVED: "ÇÖZÜLDÜ", REOPENED: "TEKRAR AÇILDI",
    SNOOZED: "ERTELENDİ", IGNORED: "YOK SAYILDI", FALSE_POSITIVE: "YANLIŞ POZİTİF", RULE_CHANGED: "KURAL DEĞİŞTİ",
}

# Bulgunun kural tarafından "artık yeniden açılabilir" sayıldığı durumlar (kapalı/pasif).
CLOSED_STATUSES = frozenset({RESOLVED, IGNORED, FALSE_POSITIVE, RULE_CHANGED, SNOOZED})
# Panoda "açık" sayılan durumlar (iş hâlâ sürüyor).
OPEN_STATUSES = frozenset({OPEN, REVIEWED, IN_TASK, REOPENED})

# Kullanıcının elle yapabileceği geçişler (otomatik motor geçişleri ayrı: _auto_transition).
MANUAL_TRANSITIONS: dict[str, frozenset[str]] = {
    OPEN: frozenset({REVIEWED, IN_TASK, SNOOZED, IGNORED, FALSE_POSITIVE}),
    REVIEWED: frozenset({IN_TASK, SNOOZED, IGNORED, FALSE_POSITIVE, OPEN}),
    IN_TASK: frozenset({RESOLVED, IGNORED, OPEN}),
    RESOLVED: frozenset({OPEN}),
    REOPENED: frozenset({REVIEWED, IN_TASK, SNOOZED, IGNORED, FALSE_POSITIVE}),
    SNOOZED: frozenset({OPEN, REVIEWED}),
    IGNORED: frozenset({OPEN}),
    FALSE_POSITIVE: frozenset({OPEN}),
    RULE_CHANGED: frozenset({OPEN}),
}


class InvalidTransition(ValueError):
    pass


def validate_manual_transition(current: str, target: str) -> None:
    if target not in STATUSES:
        raise InvalidTransition(f"Geçersiz bulgu durumu: {target}")
    allowed = MANUAL_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidTransition(
            f"{STATUS_TR.get(current, current)} → {STATUS_TR.get(target, target)} geçişi geçersiz")


_SEVERITY_WEIGHT = {"critical": 5.0, "high": 4.0, "medium": 3.0, "low": 2.0, "info": 1.0}
_EASE_WEIGHT = {"A": 3.0, "B": 2.0, "C": 1.0}  # kolaylık: A en kolay (risksiz) iş


# Önem sırası SQL'de (5 = kritik … 1 = bilgi). Faz 53'ten beri aynı kümede (kural × sayfa tipi) farklı önemde
# bulgu olabilir (kasıtlı noindex "info", çelişkili noindex "critical"); küme ve görev en ağır önemi taşır.
SEVERITY_RANK_SQL = ("(CASE f.severity WHEN 'critical' THEN 5 WHEN 'high' THEN 4 WHEN 'medium' THEN 3"
                     " WHEN 'low' THEN 2 ELSE 1 END)")
SEVERITY_FROM_RANK_SQL = ("CASE max" + SEVERITY_RANK_SQL + " WHEN 5 THEN 'critical' WHEN 4 THEN 'high'"
                          " WHEN 3 THEN 'medium' WHEN 2 THEN 'low' ELSE 'info' END")


def effective_severity(rule_severity: str, outcome_severity: str | None) -> str:
    """Bulgunun önemi: kuralın önemi; dedektör daha düşük bir önem önerdiyse o (Faz 53, ör. kasıtlı noindex →
    "info"). Dedektör önemi hiçbir zaman yükseltemez; bilinmeyen öneri yok sayılır."""
    if outcome_severity in _SEVERITY_WEIGHT and \
            _SEVERITY_WEIGHT[outcome_severity] < _SEVERITY_WEIGHT.get(rule_severity, 0.0):
        return outcome_severity
    return rule_severity
_RELIABILITY_WEIGHT = {"reliable": 1.0, "untested": 0.6, "unreliable": 0.2}


def priority(*, severity: str, risk: str, reliability: str, in_gsc: bool) -> dict[str, Any]:
    """Öncelik = önem × trafik × kural güvenilirliği × kolaylık. Trafik, GSC sayfa×sorgu verisi Faz 8'e kadar
    kaba bir ikili sinyaldir (sayfa GSC'de biliniyor mu); gerçek tıklama/gösterim ağırlığı Faz 8'de eklenir."""
    sev = _SEVERITY_WEIGHT.get(severity, 1.0)
    ease = _EASE_WEIGHT.get(risk, 1.0)
    rel = _RELIABILITY_WEIGHT.get(reliability, 0.6)
    traffic = 1.2 if in_gsc else 1.0
    score = sev * ease * rel * traffic
    return {
        "score": round(score, 3),
        "severity": severity, "severity_weight": sev,
        "risk": risk, "ease_weight": ease,
        "reliability": reliability, "reliability_weight": rel,
        "traffic_weight": traffic, "in_gsc": in_gsc,
        "formula_tr": "önem × trafik × kural güvenilirliği × kolaylık",
    }
