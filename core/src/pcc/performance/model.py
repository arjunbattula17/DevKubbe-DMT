# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Performans ölçümü sabitleri."""

from __future__ import annotations

DEVICES: tuple[str, ...] = ("mobile", "desktop")
SOURCE = "psi"

REPRESENTATIVE_LIMIT = 10           # sayfa tipi başına temsilci sayısı
TRAFFIC_TOP_N = 5                   # page_type dışında, trafiği en yüksek ek sayfa sayısı
TRAFFIC_WINDOW_DAYS = 28            # gsc_page_daily'den trafik toplamı için pencere
