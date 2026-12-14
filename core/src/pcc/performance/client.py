# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""PageSpeed Insights (PSI) / CrUX istemci arayüzü.

BU FAZDA GERÇEK GOOGLE API ÇAĞRISI YAPILMAZ (REAL_PSI_ENABLED kasıtlı olarak sabit kapalı — bkz.
`pcc.gsc.client.REAL_GSC_ENABLED` ile aynı desen). Gerçek PSI API anahtarı ve ağ çağrısı ayrı bir
kullanıcı onayıyla eklenecek.
"""

from __future__ import annotations

from typing import Any, Protocol

REAL_PSI_ENABLED = False  # kasıtlı olarak sabit kapalı; açılması ayrı kullanıcı onayı + kod değişikliği ister


class PerformanceError(RuntimeError):
    pass


class PsiClient(Protocol):
    def measure(self, url: str, device: str) -> dict[str, Any]: ...


class DisabledPsiClient:
    """Gerçek bağlantı açılana kadar varsayılan istemci: her çağrı açık bir hata verir (sahte veri üretmez)."""

    def measure(self, url: str, device: str) -> dict[str, Any]:
        raise PerformanceError(
            "Gerçek PageSpeed Insights/CrUX bağlantısı bu sürümde kapalı"
        )


class FakePsiClient:
    """Test ve arayüz geliştirmesi için deterministik sahte veri; gerçek ağ çağrısı yapmaz."""

    def __init__(self, values: dict[tuple[str, str], dict[str, Any]] | None = None) -> None:
        self.values = values or {}
        self.calls: list[tuple[str, str]] = []

    def measure(self, url: str, device: str) -> dict[str, Any]:
        self.calls.append((url, device))
        return dict(self.values.get((url, device), {
            "lcp_ms": 2000.0, "inp_ms": 150.0, "cls": 0.05, "page_bytes": 500_000, "image_bytes": 200_000,
        }))


def default_client() -> Any:
    return DisabledPsiClient()
