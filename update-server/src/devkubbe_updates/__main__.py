# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucuyu başlatır: `python -m devkubbe_updates`. Erişim logu kapalıdır (istemci adresi kaydedilmez)."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "devkubbe_updates.app:create_app",
        factory=True,
        host=os.environ.get("UPDATE_HOST", "0.0.0.0"),  # noqa: S104 — konteyner içinde; dışarıya vekil açar
        port=int(os.environ.get("UPDATE_PORT", "8080")),
        access_log=False,
        proxy_headers=True,
        # Yalnız Docker iç ağlarındaki vekile (Coolify/Traefik) güvenilir; '*' kullanılmaz.
        forwarded_allow_ips=os.environ.get("UPDATE_FORWARDED_ALLOW_IPS", "172.16.0.0/12,10.0.0.0/8,192.168.0.0/16"),
        log_level="warning",
    )


if __name__ == "__main__":
    main()
