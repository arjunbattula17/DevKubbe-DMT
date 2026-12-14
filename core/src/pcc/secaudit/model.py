# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Security (pasif) sabitleri: başlıklar, bilinen açık dosya/panel yolları, gizli anahtar desenleri.

Yapılmayacaklar (plan §8.14, harfiyen uygulanır): aktif saldırı yok, kaba kuvvet yok, yük testi yok.
Rate limit yalnızca yanıt başlıklarından pasif okunur, gerçek deneme yapılmaz.
"""

from __future__ import annotations

import re

PROBE_ORIGIN = "https://pcc-security-probe.invalid"  # CORS yansıtma testi için sabit, gerçek olmayan köken

SECURITY_HEADERS: tuple[str, ...] = (
    "strict-transport-security",
    "content-security-policy",
    "x-frame-options",
    "x-content-type-options",
    "referrer-policy",
    "permissions-policy",
)

RATE_LIMIT_HEADERS: tuple[str, ...] = (
    "retry-after", "x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset",
)

# Yalnızca durum kodu + boyut + hash saklanır; içerik asla saklanmaz.
EXPOSED_FILE_PATHS: tuple[str, ...] = (
    "/.env", "/.env.local", "/.env.production", "/.git/HEAD", "/.git/config",
    "/backup.zip", "/backup.sql", "/backup.tar.gz", "/dump.sql", "/.DS_Store",
    "/wp-config.php.bak", "/composer.json", "/package.json.bak",
)
ADMIN_PANEL_PATHS: tuple[str, ...] = ("/admin", "/horizon", ":8080")

# Gizli anahtar desenleri: dosya içeriğinde eşleşirse maskelenmiş önizleme + hash saklanır, ham değer asla.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
    ("generic_private_key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("slack_token", re.compile(r"xox[baprs]-[0-9A-Za-z\-]{10,}")),
    ("generic_secret_assignment", re.compile(
        r"""(?i)\b(secret|token|api[_-]?key|password)\b\s*[:=]\s*["']([^"'\s]{12,})["']""")),
)

DEPENDENCY_ECOSYSTEMS: tuple[str, ...] = ("npm",)


def mask(value: str) -> str:
    """İlk 4 ve son 2 karakter dışındaki her şeyi yıldızlar (log/depolama için güvenli önizleme)."""
    if len(value) <= 6:
        return "*" * len(value)
    return f"{value[:4]}{'*' * (len(value) - 6)}{value[-2:]}"
