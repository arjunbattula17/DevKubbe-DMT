# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Dizine ekleme sekmesi geniş açılır: simge durumundaki Chrome'da arka plan sekmesi ~500 px olur ve Search Console
o genişlikte URL denetimi kutusunu gizler ("URL denetimi sonucu gelmedi", 2026-11-05 – 2026-11-12)."""

from pathlib import Path
from typing import Any

from pcc.indexing import chrome


class FakeCdp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def cmd(self, method: str, params: dict[str, Any] | None = None, session: str | None = None,
            timeout: float = 60) -> dict[str, Any]:
        self.calls.append((method, params or {}))
        if method == "Target.createTarget":
            return {"targetId": "t1"}
        if method == "Target.attachToTarget":
            return {"sessionId": "s1"}
        return {}

    def close(self) -> None:
        pass


def test_request_tab_uses_wide_viewport_before_first_url(monkeypatch: Any) -> None:
    fake = FakeCdp()
    req = chrome.ChromeRequester(9333, Path("yok"))
    monkeypatch.setattr(req, "_connect", lambda: (False, fake))
    monkeypatch.setattr(req, "_finish", lambda t, tab, opened: None)
    seen: list[list[str]] = []

    def one(t: Any, session: str, prop: str, url: str, account: int) -> tuple[str, str | None]:
        seen.append([m for m, _ in fake.calls])
        return "gonderildi", None

    monkeypatch.setattr(chrome, "request_one", one)
    results: list[str] = []
    req.request([("sc-domain:ornek.com", "https://ornek.com/a")], lambda p, u, r, m: results.append(r),
                target=1, accounts={}, stop=lambda: False)
    assert results == ["gonderildi"]
    assert "Emulation.setDeviceMetricsOverride" in seen[0]
    metrics = next(p for m, p in fake.calls if m == "Emulation.setDeviceMetricsOverride")
    assert metrics["width"] >= 1280 and metrics["mobile"] is False
