# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sürüm el sıkışması (Faz 46): sunucu, kendisiyle çalışabilen en eski masaüstü/ajan sürümünü ilan eder.

Uyumsuz bir değişiklikte (ör. ajan çağrı biçimi) `MIN_CLIENT_VERSION` yükseltilir; eski masaüstü uygulaması
arayüzde "güncelleyin" ekranı gösterir, eski ajan iş almaz (HTTP 426, Türkçe açıklama)."""

from __future__ import annotations

import re

MIN_CLIENT_VERSION = "0.6.0"
_NUM = re.compile(r"\d+")


def version_tuple(v: str | None) -> tuple[int, ...]:
    """'0.5.0', 'v0.5.1-beta' → (0, 5, 0) / (0, 5, 1); okunamayan sürüm (0,) sayılır (en eski)."""
    nums = [int(x) for x in _NUM.findall((v or "").split("-", 1)[0].split("+", 1)[0])[:4]]
    return tuple(nums) if nums else (0,)


def older(v: str | None, than: str) -> bool:
    return version_tuple(v) < version_tuple(than)


def outdated_tr(v: str | None) -> str:
    return (f"Bu bilgisayarın DevKubbe sürümü ({v or 'bilinmiyor'}) sunucu için eski; en az {MIN_CLIENT_VERSION} "
            "gerekli. DevKubbe masaüstü uygulamasını güncelleyin")
