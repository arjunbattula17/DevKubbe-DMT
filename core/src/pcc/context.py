# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İstek bağlamı: sunucu kipinde isteği yapan kullanıcı ya da yerel ajan (denetim kaydında gerçek ad görünür).

Arka plan işleri isteğin dışında çalışır; işi başlatan kullanıcı `jobs.created_by`'da saklanır ve iş çalışırken
`job_actor`'a konur. Böylece iş içinde yazılan onay/karar kayıtları da başlatan kişinin adını taşır.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pcc.auth import AgentInfo, SessionInfo
    from pcc.jobs.context import JobContext

current_user: ContextVar[SessionInfo | None] = ContextVar("pcc_current_user", default=None)
current_agent: ContextVar[AgentInfo | None] = ContextVar("pcc_current_agent", default=None)
job_actor: ContextVar[str | None] = ContextVar("pcc_job_actor", default=None)
# Faz 44: çalışan iş (ajan çağrıları işi "X'in bilgisayarında" diye işaretler ve iptali izler).
current_job: ContextVar[JobContext | None] = ContextVar("pcc_current_job", default=None)

# Kod içinde "kullanıcı yaptı" anlamında kullanılan yer tutucular (masaüstünde tek kullanıcı olduğu için).
USER_PLACEHOLDERS = frozenset({"kullanici", "kullanıcı", "user"})


def actor_name() -> str | None:
    """Şu an işlemi yapan gerçek kişi: istekte oturum sahibi, ajan isteğinde ajanın sahibi, işte başlatan."""
    user = current_user.get()
    if user is not None:
        return user.username
    agent = current_agent.get()
    if agent is not None:
        return agent.username
    return job_actor.get()


def resolve_actor(actor: str | None) -> str | None:
    """Yer tutucu ('kullanici') ya da boş değeri gerçek kişiye çevirir; bilinmiyorsa olduğu gibi bırakır."""
    if actor is None or actor.strip().lower() in USER_PLACEHOLDERS:
        return actor_name() or actor
    return actor
