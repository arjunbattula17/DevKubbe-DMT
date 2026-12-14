# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""UI test çalıştırıcısı (cihaz × tema).

Gerçek çalıştırıcı bilgisayarda kurulu Microsoft Edge'i (yoksa Chrome) görünmez kipte kullanır
(`pcc.uitest.browser.EdgeUiTestRunner`; ek paket/indirme yok). Tarayıcı bulunmayan ortamda (ör. sunucu kipi
konteyneri) motor kapalıdır: düğme devre dışıdır, çağrı açık bir Türkçe hata verir; sonuç asla "geçti" sayılmaz.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class UiCheckResult:
    __slots__ = ("console_errors", "contrast_issues", "details", "has_overflow", "screenshot", "screenshot_hash")

    def __init__(self, screenshot_hash: str, has_overflow: bool, contrast_issues: list[str],
                console_errors: list[str], *, screenshot: bytes | None = None,
                details: dict[str, Any] | None = None) -> None:
        self.screenshot_hash = screenshot_hash
        self.has_overflow = has_overflow
        self.contrast_issues = contrast_issues
        self.console_errors = console_errors
        self.screenshot = screenshot      # ilk ekranın JPEG'i (yalnız gerçek çalıştırıcıda)
        self.details = details or {}      # taşan öğeler, sayfa/görüntü genişliği, ölçülen metin sayısı, HTTP durumu


class UiTestError(RuntimeError):
    pass


class BrowserUnavailable(UiTestError):
    """Tarayıcı yok ya da açılamıyor: çalıştırmanın geri kalanı denenmez."""


class UiTestRunner(Protocol):
    def run(self, url: str, device: str, theme: str) -> UiCheckResult: ...


def real_ui_test_enabled() -> bool:
    """Gerçek UI testi bu ortamda çalışabilir mi (Edge ya da Chrome kurulu mu)?"""
    from pcc.uitest.browser import browser_path

    return browser_path() is not None


class DisabledUiTestRunner:
    """Tarayıcı bulunmayan ortamda: her çağrı açık bir hata verir."""

    def run(self, url: str, device: str, theme: str) -> UiCheckResult:
        raise BrowserUnavailable("UI testi için bu bilgisayarda Microsoft Edge ya da Google Chrome bulunamadı")


class FakeUiTestRunner:
    """Test ve arayüz geliştirmesi için deterministik sahte sonuç; gerçek tarayıcı/ağ kullanmaz."""

    def __init__(self, results: dict[tuple[str, str, str], UiCheckResult] | None = None) -> None:
        self.results = results or {}
        self.calls: list[tuple[str, str, str]] = []

    def run(self, url: str, device: str, theme: str) -> UiCheckResult:
        self.calls.append((url, device, theme))
        key = (url, device, theme)
        if key in self.results:
            return self.results[key]
        return UiCheckResult(screenshot_hash=f"sahte:{url}:{device}:{theme}", has_overflow=False,
                            contrast_issues=[], console_errors=[])


def default_runner(cfg: dict[str, Any] | None = None, work_dir: Path | None = None) -> Any:
    from pcc.uitest.browser import EdgeUiTestRunner, browser_path

    if browser_path() is None:
        return DisabledUiTestRunner()
    cfg = cfg or {}
    return EdgeUiTestRunner(dark_method=cfg.get("dark_mode_method") or "prefers-color-scheme",
                            dark_selector=cfg.get("dark_mode_selector"), work_dir=work_dir)
