# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI test matrisi sabitleri."""

from __future__ import annotations

DEVICES: tuple[str, ...] = ("mobile", "mobile-landscape", "tablet", "desktop")
THEMES: tuple[str, ...] = ("light", "dark")

DARK_MODE_METHODS: dict[str, str] = {
    "prefers-color-scheme": "Tarayıcı/OS tercihi (prefers-color-scheme media query)",
    "class-localstorage": "CSS sınıfı + localStorage anahtarı (JS ile değiştirilir)",
}
DEFAULT_DARK_MODE_METHOD = "prefers-color-scheme"

DEVICE_LABELS: dict[str, str] = {"mobile": "Mobil", "mobile-landscape": "Mobil (yatay)", "tablet": "Tablet",
                                 "desktop": "Masaüstü"}
THEME_LABELS: dict[str, str] = {"light": "açık tema", "dark": "koyu tema"}

# Çalıştırma başına en çok sayfa: her sayfa cihaz sayısı kadar açılır (temalar aynı açılışta ölçülür).
UI_PAGE_LIMIT = 8
