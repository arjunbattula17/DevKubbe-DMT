# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı (Faz 69d): yabancı dildeki konu başlıklarının yerel yapay zekâyla (Ollama / Qwen) Türkçeye çevrilmesi.

Kullanıcı kararı (2026-11-09): başlık çevirisi Claude'a gitmez; haber okunur okunmaz bu bilgisayardaki Ollama ile
çevrilir. Sunucu kipinde Ollama ajandadır (`ollama.translate`, yetenek `caps.OLLAMA`); sunucu iç ağa çıkamaz. Yalnız
başlık metni gönderilir, yanıt katı JSON okunur; istemde olmayan konu ve boş çeviri atılır.
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, Any

import httpx2

from pcc.radar import model

if TYPE_CHECKING:
    from pcc.services import Services

CHUNK = 20                  # tek Ollama isteğindeki başlık sayısı (9B modelde ~2-10 sn)
TIMEOUT_S = 180.0
_READY_TTL = 300.0          # Ollama'nın açık olup olmadığı bu süre önbellekte tutulur (ajan her yoklamada sorar)
_ready_cache: dict[str, tuple[float, bool]] = {}

SYSTEM = (
    "Sen haber başlığı çevirmenisin. Verilen her başlığı anlamını koruyarak doğal Türkçeye çevir; ekleme, yorum ya da"
    " açıklama yapma, başlığı kısaltma. Başlık zaten Türkçeyse aynen yaz. Terimler: Umrah/عمرة → umre,"
    " Hajj/حج → hac, pilgrims/Umrah pilgrims/المعتمرين → umre yolcuları (hac haberinde hacılar),"
    " Mecca/Makkah/مكة → Mekke, Madinah/Medina/المدينة → Medine, Grand Mosque/المسجد الحرام → Mescid-i Haram,"
    " Prophet's Mosque/المسجد النبوي → Mescid-i Nebevi, Ministry of Hajj and Umrah → Hac ve Umre Bakanlığı,"
    " GACA/هيئة الطيران المدني → Sivil Havacılık Genel Otoritesi, Saudi Arabia/السعودية → Suudi Arabistan,"
    " Nusuk → Nusuk. Kurum adlarını değiştirme, başka kurumla karıştırma. Yanıt yalnız istenen JSON."
)
FORMAT: dict[str, Any] = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "properties": {"id": {"type": "integer"}, "tr": {"type": "string"}},
        "required": ["id", "tr"]}}},
    "required": ["items"],
}


def build_user(titles: list[dict[str, Any]]) -> str:
    return "\n".join(f"{int(t['id'])}: {' '.join(str(t['title']).split())}" for t in titles)


def parse(content: str, allowed: set[int]) -> dict[int, str]:
    """Ollama yanıtı (`{"items": [{"id", "tr"}]}`) → {konu: Türkçe başlık}."""
    try:
        data = json.loads(content)
    except ValueError:
        return {}
    rows = data.get("items") if isinstance(data, dict) else data
    out: dict[int, str] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or isinstance(row.get("id"), bool):
            continue
        try:
            tid = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        text = row.get("tr")
        title = model.clean_text(text, model.TITLE_TR_MAX) if isinstance(text, str) else ""
        if tid in allowed and tid not in out and title:
            out[tid] = title
    return out


def ask(client: httpx2.Client, endpoint: str, model_name: str, titles: list[dict[str, Any]],
        check_cancel: Any = None) -> dict[int, str]:
    """Başlıkları `CHUNK`'lık partilerle çevirir. Ollama yanıt vermezse `RuntimeError` (Türkçe)."""
    out: dict[int, str] = {}
    base = endpoint.rstrip("/")
    for start in range(0, len(titles), CHUNK):
        if check_cancel is not None and check_cancel():
            break
        part = titles[start:start + CHUNK]
        body: dict[str, Any] = {
            "model": model_name, "stream": False, "format": FORMAT, "think": False,
            "options": {"temperature": 0, "seed": 42},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": build_user(part)}]}
        try:
            r = client.post(f"{base}/api/chat", json=body, timeout=TIMEOUT_S)
            if r.status_code == 400 and "think" in r.text:
                body.pop("think")
                r = client.post(f"{base}/api/chat", json=body, timeout=TIMEOUT_S)
        except httpx2.HTTPError as exc:
            raise RuntimeError(f"Yerel yapay zekâya (Ollama) ulaşılamadı: {type(exc).__name__}") from exc
        if r.status_code == 404:
            raise RuntimeError(f"Ollama'da '{model_name}' modeli yok (ollama pull {model_name})")
        if r.status_code >= 400:
            raise RuntimeError(f"Ollama hata döndürdü (HTTP {r.status_code})")
        try:
            content = str(r.json()["message"]["content"])
        except (ValueError, KeyError, TypeError) as exc:
            raise RuntimeError("Ollama yanıtı okunamadı") from exc
        out.update(parse(content, {int(t["id"]) for t in part}))
    return out


def endpoint_of(svc: Services) -> str:
    return str(svc.settings.get("rules.ai.endpoint") or "http://127.0.0.1:11434")


def ask_local(svc: Services, titles: list[dict[str, Any]], *, model_name: str, transport: Any = None,
              check_cancel: Any = None) -> dict[int, str]:
    with httpx2.Client(transport=transport, timeout=TIMEOUT_S) as client:
        return ask(client, endpoint_of(svc), model_name, titles, check_cancel=check_cancel)


def ready(svc: Services, *, transport: Any = None) -> bool:
    """Bu bilgisayarda Ollama açık ve en az bir modeli var mı (5 dk önbellekli; ağ hatası = yok)."""
    endpoint = endpoint_of(svc)
    now = time.monotonic()
    hit = _ready_cache.get(endpoint)
    if transport is None and hit is not None and now - hit[0] < _READY_TTL:
        return hit[1]
    try:
        with httpx2.Client(transport=transport, timeout=2.0) as client:
            r = client.get(f"{endpoint.rstrip('/')}/api/tags")
        ok = r.status_code == 200 and bool((r.json() or {}).get("models"))
    except (httpx2.HTTPError, ValueError, AttributeError):
        ok = False
    if transport is None:
        _ready_cache[endpoint] = (now, ok)
    return ok
