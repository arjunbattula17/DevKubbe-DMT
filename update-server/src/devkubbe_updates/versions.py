# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sürüm karşılaştırması (çekirdekteki `pcc.compat` ile aynı kural; bu servis çekirdeğe bağlı değildir)."""

from __future__ import annotations

import re

_NUM = re.compile(r"\d+")


def version_tuple(v: str | None) -> tuple[int, ...]:
    """'0.5.0', 'v0.5.1-beta' -> (0, 5, 0) / (0, 5, 1); okunamayan sürüm (0,) sayılır (en eski)."""
    nums = [int(x) for x in _NUM.findall((v or "").split("-", 1)[0].split("+", 1)[0])[:4]]
    return tuple(nums) if nums else (0,)


def older(v: str | None, than: str) -> bool:
    return version_tuple(v) < version_tuple(than)
