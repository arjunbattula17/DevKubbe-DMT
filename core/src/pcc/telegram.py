# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Telegram bildirim istemcisi (opsiyonel; bkz. plan §8.16 "Bildirimler").

BU FAZDA GERÇEK TELEGRAM BOT API ÇAĞRISI YAPILMAZ (REAL_TELEGRAM_ENABLED kasıtlı olarak sabit kapalı —
`pcc.gsc.client.REAL_GSC_ENABLED`, `pcc.indexnow.client.REAL_INDEXNOW_ENABLED` ile aynı desen). Kullanıcı
bot token'ını (mevcut genel `pcc.credentials` deposuna, label='telegram.bot_token' ile, DPAPI üzerinden)
ve sohbet kimliğini (ayar: telegram.chat_id) girebilir; gerçek gönderim ayrı bir onay + kod değişikliği
gerektirir.
"""

from __future__ import annotations

from typing import Any, Protocol

TELEGRAM_BOT_TOKEN_LABEL = "telegram.bot_token"  # noqa: S105 - bu bir parola değil, credentials tablosundaki etiket
REAL_TELEGRAM_ENABLED = False  # kasıtlı olarak sabit kapalı; açılması ayrı kullanıcı onayı + kod değişikliği ister


class TelegramError(RuntimeError):
    pass


class TelegramClient(Protocol):
    def send(self, chat_id: str, text: str) -> None: ...


class DisabledTelegramClient:
    """Gerçek bağlantı açılana kadar varsayılan istemci: her çağrı açık bir hata verir (sahte gönderim yapmaz)."""

    def send(self, chat_id: str, text: str) -> None:
        raise TelegramError("Gerçek Telegram bağlantısı bu sürümde kapalı")


def default_client() -> Any:
    return DisabledTelegramClient()


def send_test(svc: Any) -> None:
    """Ayarlardan chat_id, credentials'tan bot token okur (varsa) ve her zaman kapalı hatası fırlatır."""
    chat_id = str(svc.settings.get("telegram.chat_id") or "")
    if not chat_id:
        raise TelegramError("Önce Telegram sohbet kimliği (chat id) girilmeli")
    try:
        svc.credentials.get_secret(TELEGRAM_BOT_TOKEN_LABEL)
    except Exception as exc:  # pcc.credentials.CredentialError
        raise TelegramError(f"Telegram bot token bulunamadı ya da okunamadı: {exc}") from exc
    svc.telegram_client.send(chat_id, "DevKubbe test bildirimi")
