# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""PDF üretimi: yerel rapor HTML'inden (bkz. pcc.reports.render.to_html) Playwright ile PDF.

BU FAZDA GERÇEK TARAYICI OTOMASYONU ÇALIŞTIRILMAZ (REAL_PDF_RENDER_ENABLED kasıtlı olarak sabit
kapalı). Fark, Faz 11'deki `REAL_UI_TEST_ENABLED`'dan farklı bir sebeple: burada dış siteye erişim
riski yok (HTML tamamen yerel/kendi üretilen veridir) — sorun, gerçek Playwright/Chromium
bağımlılığının (~300 MB tarayıcı ikili dosyası) pcc-core.exe paketine eklenmesinin paketleme
boyutuna büyük etkisi (bkz. docs/phases/faz-11.md'deki aynı tespit). Bu nedenle gerçek PDF render
ayrı bir kullanıcı onayı + bağımlılık kararı gerektirir; o zamana kadar CSV/JSON/Excel kullanılır.
"""

from __future__ import annotations

from typing import Protocol


class PdfError(RuntimeError):
    pass


REAL_PDF_RENDER_ENABLED = False  # kasıtlı olarak sabit kapalı; açılması ayrı onay + bağımlılık kararı ister


class PdfRenderer(Protocol):
    def render(self, html: str) -> bytes: ...


class DisabledPdfRenderer:
    """Gerçek bağlantı/bağımlılık onaylanana kadar varsayılan: her çağrı açık bir hata verir."""

    def render(self, html: str) -> bytes:
        raise PdfError(
            "PDF raporu bu sürümde kapalı — Playwright/Chromium "
            "bağımlılığı paketleme boyutu nedeniyle ayrı onay gerektirir; bu arada CSV, JSON ya da "
            "Excel biçimini kullanın"
        )


class FakePdfRenderer:
    """Test ve arayüz geliştirmesi için deterministik sahte PDF baytı; gerçek tarayıcı kullanmaz."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def render(self, html: str) -> bytes:
        self.calls.append(html)
        return b"%PDF-1.4 sahte-rapor\n" + html.encode("utf-8")[:64]


def default_renderer() -> PdfRenderer:
    return DisabledPdfRenderer()
