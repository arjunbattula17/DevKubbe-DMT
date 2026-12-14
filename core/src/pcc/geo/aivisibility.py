# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""AI Görünürlüğü istemci arayüzü (Perplexity/OpenAI/Gemini/Anthropic sorguları).

BU FAZDA GERÇEK ÜÇÜNCÜ TARAF AI API ÇAĞRISI YAPILMAZ (REAL_AI_VISIBILITY_ENABLED kasıtlı olarak sabit
kapalı — bkz. `pcc.gsc.client.REAL_GSC_ENABLED` ile aynı desen). Bu çağrılar ücretlidir ve kullanıcının
ayrı onayı + API anahtarı girişi olmadan asla tetiklenmez. Sonuçlar deterministik değildir; açıldığında da
bu uyarı her zaman gösterilecektir.
"""

from __future__ import annotations

from typing import Any, Protocol

REAL_AI_VISIBILITY_ENABLED = False  # kasıtlı olarak sabit kapalı; açılması ayrı kullanıcı onayı + kod değişikliği ister

PROVIDERS: tuple[str, ...] = ("perplexity", "openai", "gemini", "anthropic")


class AiVisibilityError(RuntimeError):
    pass


class AiVisibilityClient(Protocol):
    def query(self, provider: str, prompt: str, *, samples: int) -> list[dict[str, Any]]: ...


class DisabledAiVisibilityClient:
    """Gerçek bağlantı açılana kadar varsayılan istemci: her çağrı açık bir hata verir (sahte veri üretmez)."""

    def query(self, provider: str, prompt: str, *, samples: int) -> list[dict[str, Any]]:
        raise AiVisibilityError(
            "Gerçek AI Görünürlüğü sorgusu bu sürümde kapalı")


class FakeAiVisibilityClient:
    """Test ve arayüz geliştirmesi için; gerçek ağ çağrısı yapmaz."""

    def __init__(self, canned: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.canned = canned or {}
        self.calls: list[tuple[str, str, int]] = []

    def query(self, provider: str, prompt: str, *, samples: int) -> list[dict[str, Any]]:
        self.calls.append((provider, prompt, samples))
        return self.canned.get(provider, [])


def default_client() -> Any:
    return DisabledAiVisibilityClient()
