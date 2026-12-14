# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İş türleri kaydı. Her iş türü bir işleyici fonksiyon ve davranış ayarlarıyla tanımlanır."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services


@dataclass(frozen=True)
class AgentNeed:
    """Sunucu kipinde işin yürümesi için gereken ajan (Faz 44): yetenekler + (varsa) kimin/hangi bilgisayarın."""

    needs: tuple[str, ...]
    user_id: int | None = None
    agent_id: int | None = None


@dataclass(frozen=True)
class JobSpec:
    kind: str
    title_tr: str
    handler: Callable[[JobContext], dict[str, Any] | None]
    requires_network: bool = False
    max_attempts: int = 3
    idempotent: bool = True          # uygulama kapanırsa güvenle yeniden denenebilir mi?
    resource: str | None = None      # aynı kaynakta aynı anda tek iş (ör. "legacy-gsc")
    manual: bool = False             # arayüzden elle başlatılabilir mi?
    agent_capability: str | None = None  # sunucu kipinde bu işi yalnızca bu yeteneği olan yerel ajan yürütür
    # Faz 44: sunucu kipinde iş sunucuda çalışır ama bir adımı ajana çağrı olarak gider (agents/hub.py). Uygun ajan
    # çevrimiçi değilse iş kuyrukta "ajan bekleniyor" olarak kalır (hata sayılmaz).
    agent_needs: Callable[[Services, dict[str, Any], int | None], AgentNeed | None] | None = None
    # Yeniden denemeden önceki ilk bekleme (sn; her denemede iki katı). Boşsa genel üstel bekleme (30 sn'den).
    # Günlük salt-okunur işler (GSC/motor eşitlemesi) geçici ağ/sunucu hatasında dakikalar sonra yeniden dener.
    retry_base_s: float | None = None


class JobRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, JobSpec] = {}

    def register(self, spec: JobSpec) -> None:
        if spec.kind in self._specs:
            raise ValueError(f"İş türü zaten kayıtlı: {spec.kind}")
        self._specs[spec.kind] = spec

    def get(self, kind: str) -> JobSpec:
        try:
            return self._specs[kind]
        except KeyError:
            raise KeyError(f"Bilinmeyen iş türü: {kind}") from None

    def has(self, kind: str) -> bool:
        return kind in self._specs

    def all(self) -> list[JobSpec]:
        return list(self._specs.values())

    def network_kinds(self) -> set[str]:
        return {s.kind for s in self._specs.values() if s.requires_network}
