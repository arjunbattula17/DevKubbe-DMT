# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Doğrulama kararı — saf, veritabanına bağımsız.

Takvim: ilk deneme hemen (görev YAYINDA'ya geçince), başarısız olursa +5dk/+30dk/+2sa/+24sa sonra tekrar.
Art arda 2 taze (önbellek kırılmış) geçiş = DOĞRULANDI. Takvim tükenip hâlâ geçmiyorsa BAŞARISIZ.
Hiçbir denemede canlı sayfaya erişilemediyse (ağ/HTTP tamamen başarısız) "kanıt yok" — görev BAŞARISIZ
sayılmaz, kullanıcıya sorulur.
"""

from __future__ import annotations

RETRY_SCHEDULE_SECONDS: tuple[int, ...] = (300, 1800, 7200, 86400)  # +5dk, +30dk, +2sa, +24sa
MAX_ATTEMPTS = len(RETRY_SCHEDULE_SECONDS) + 1  # ilk deneme + 4 tekrar


def next_delay_seconds(attempt_no: int) -> int | None:
    """attempt_no'inci deneme başarısız oldu; bir sonraki denemeye kaç saniye var (yoksa takvim tükendi)."""
    idx = attempt_no - 1
    if 0 <= idx < len(RETRY_SCHEDULE_SECONDS):
        return RETRY_SCHEDULE_SECONDS[idx]
    return None


def decide(results: list[bool | None]) -> str:
    """results: her denemenin geçti/geçmedi/erişilemedi (None) sırası, zaman sırayla. Döner:
    'verified' (art arda son 2 deneme taze geçti) | 'retry' (takvimde deneme kaldı) |
    'exhausted' (takvim tükendi, en az bir kez canlıya erişildi ama geçmedi) |
    'no_evidence' (takvim tükendi, hiçbir denemede canlı sayfaya erişilemedi)."""
    if len(results) >= 2 and results[-1] is True and results[-2] is True:
        return "verified"
    if len(results) >= MAX_ATTEMPTS:
        return "exhausted" if any(r is not None for r in results) else "no_evidence"
    return "retry"
