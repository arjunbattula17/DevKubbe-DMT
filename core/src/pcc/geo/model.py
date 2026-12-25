# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GEO sabitleri: AI tarayıcı listesi, temsilci sayfa limiti, bilinen log kaynağı türleri.

`llms.txt` yalnızca bilgi amaçlıdır — hiçbir puan/skor hesaplamasına girmez (plan §8.13).
"""

from __future__ import annotations

from pcc import __version__

# Plan §8.13'te sabit olarak verilen tam liste; sıra ve yazım aynen korunur.
AI_BOTS: tuple[str, ...] = (
    "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User", "Claude-SearchBot",
    "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "CCBot", "Bytespider",
    "Amazonbot", "Meta-ExternalAgent",
)

# Bot kimliğiyle gelen bu yanıtlar "yanıtta engellendi" sayılır (403 Cloudflare/WAF, 429 hız sınırı…).
# Not: istek PCC'nin adresinden gider; gerçek botun IP doğrulaması yapılan sitelerde sonuç farklı olabilir.
BLOCKED_STATUSES: tuple[int, ...] = (401, 403, 406, 429)

REPRESENTATIVE_LIMIT = 20  # entity/Q&A kontrolü için en fazla bu kadar temsilci sayfa örneklenir

# AI bot log kaynağı türleri — hiçbiri bu fazda gerçek bağlantı kurmaz (bkz. pcc.geo.botlogs).
LOG_SOURCE_KINDS: tuple[str, ...] = ("cloudflare", "app", "upload")


def bot_user_agent(bot: str) -> str:
    """Erişim denemesinin User-Agent'ı: sunucu kuralları bot adını arar, bu yüzden ad başta kalır; isteğin gerçek
    bottan değil DevKubbe'den geldiği aynı satırda açıkça yazar (dürüst kimlik)."""
    return f"{bot} (simulated by ProjectControlCenter/{__version__})"
