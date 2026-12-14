# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""AI bot log kaynakları (plan §8.13): şu an gerçek veri kaynağı yok (sunucu erişim logu kapalı, önde
Cloudflare var). Üç seçenek modellenir:

1. Cloudflare GraphQL analitiği — gerçek API anahtarıyla ileride açılabilir; bu fazda
   REAL_CLOUDFLARE_LOGS_ENABLED kasıtlı olarak sabit kapalı (bkz. pcc.gsc.client.REAL_GSC_ENABLED ile
   aynı desen).
2. Uygulama içi kayıt (ör. bir sitedeki `ai-bot-hit` modeli) — kullanıcının kendi sitesine kod
   eklemesiyle oluşan veri; bu fazda sadece "bu kaynağı kullan" seçeneği ve veri şeması vardır, gerçek
   entegrasyon yoktur.
3. Kullanıcının dışa aktardığı log dosyası — YEREL dosya ayrıştırma, dış ağ isteği değildir, gerçektir.

PCC sunuculara SSH ile bağlanmaz (mutlak kural) — bu modülde hiçbir uzak kabuk/SSH kodu yoktur.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from pcc.geo.model import AI_BOTS

REAL_CLOUDFLARE_LOGS_ENABLED = False  # kasıtlı olarak sabit kapalı; açılması ayrı onay + kod değişikliği ister

_BOTS_LOWER = {b.lower(): b for b in AI_BOTS}


class CloudflareLogsError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class LogEntry:
    occurred_at: str
    bot_name: str
    path: str
    status: int | None


class LogParseError(ValueError):
    pass


def _match_bot(user_agent: str) -> str | None:
    ua = (user_agent or "").lower()
    for lower, original in _BOTS_LOWER.items():
        if lower in ua:
            return original
    return None


def parse_log_csv(content: str) -> list[LogEntry]:
    """Kullanıcının dışa aktardığı CSV log dosyasını ayrıştırır (yerel, ağ isteği yok).

    Beklenen sütunlar (büyük/küçük harf duyarsız, sırası serbest): timestamp/time, user_agent/ua, path/url,
    status/status_code. Eşleşmeyen satırlar (bilinen AI botu içermeyen) atlanır — sahte eşleşme üretilmez.
    """
    reader = csv.DictReader(io.StringIO(content))
    if reader.fieldnames is None:
        raise LogParseError("Dosya boş veya CSV başlığı okunamadı")
    cols = {name.lower().strip(): name for name in reader.fieldnames}

    def pick(*names: str) -> str | None:
        for n in names:
            if n in cols:
                return cols[n]
        return None

    ts_col = pick("timestamp", "time", "date")
    ua_col = pick("user_agent", "useragent", "ua")
    path_col = pick("path", "url", "request")
    status_col = pick("status", "status_code", "http_status")
    if ua_col is None:
        raise LogParseError("CSV'de user_agent/ua sütunu bulunamadı")
    out: list[LogEntry] = []
    for row in reader:
        bot = _match_bot(row.get(ua_col, ""))
        if bot is None:
            continue
        status_raw = row.get(status_col) if status_col else None
        try:
            status = int(status_raw) if status_raw else None
        except ValueError:
            status = None
        out.append(LogEntry(
            occurred_at=(row.get(ts_col) or "").strip() if ts_col else "",
            bot_name=bot,
            path=(row.get(path_col) or "").strip() if path_col else "",
            status=status,
        ))
    return out
