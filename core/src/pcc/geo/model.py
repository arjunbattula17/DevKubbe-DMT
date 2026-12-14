# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GEO sabitleri: AI tarayıcı listesi, temsilci sayfa limiti, bilinen log kaynağı türleri.

`llms.txt` yalnızca bilgi amaçlıdır — hiçbir puan/skor hesaplamasına girmez (plan §8.13).
"""

from __future__ import annotations

# Plan §8.13'te sabit olarak verilen tam liste; sıra ve yazım aynen korunur.
AI_BOTS: tuple[str, ...] = (
    "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User", "Claude-SearchBot",
    "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "CCBot", "Bytespider",
    "Amazonbot", "Meta-ExternalAgent",
)

# Aynı sunucuya iki prob arasında bekleme (onaylı tarama bütçesi: en az 1000 ms).
PROBE_GAP_S = 1.0

# Bot kimliğiyle gelen bu yanıtlar "yanıtta engellendi" sayılır (403 Cloudflare/WAF, 429 hız sınırı…).
# Not: istek PCC'nin adresinden gider; gerçek botun IP doğrulaması yapılan sitelerde sonuç farklı olabilir.
BLOCKED_STATUSES: tuple[int, ...] = (401, 403, 406, 429)

REPRESENTATIVE_LIMIT = 20  # entity/Q&A kontrolü için en fazla bu kadar temsilci sayfa örneklenir

# AI bot log kaynağı türleri — hiçbiri bu fazda gerçek bağlantı kurmaz (bkz. pcc.geo.botlogs).
LOG_SOURCE_KINDS: tuple[str, ...] = ("cloudflare", "app", "upload")
