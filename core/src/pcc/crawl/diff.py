# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Değişim algılama: iki anlık görüntü arasında hangi anlamlı alanların değiştiği.

Sayfa durumları: ok (2xx HTML) · redirect (başka adrese yönlendiriyor) · removed (404/410) · error (5xx, zaman aşımı;
geçici sayılır) · blocked (bot koruma sayfası; geçersiz) · excluded (robots.txt engeli, HTML değil).
Değişim türleri: new · changed (alanlar) · removed · returned · redirected.
- Geçici hatalar (5xx, zaman aşımı) "kaldırıldı" sayılmaz; değişim kaydı üretmez.
- Ana metin özeti farklıysa benzerlik ölçülür: küçük oynamalar (ör. tarih, sayaç) "küçük değişiklik" olarak ayrılır,
  önemli değişiklik sayılmaz.
- Liste kartı dönüşümü: H1/H2 aynı, kelime sayısı neredeyse aynı, yalnız alt başlıklar (H3+) ve metnin bir kısmı
  değiştiyse sayfadaki "benzer turlar / son yazılar" kartları dönmüştür; başlık yapısı ve ana metin küçük değişiklik
  sayılır. Büyük bir sitenin tur sayfalarında her gece binlerce "önemli değişiklik" bundan çıkıyordu (2026-11-11).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MINOR_TEXT_SIMILARITY = 0.85
LISTING_TEXT_SIMILARITY = 0.6     # liste kartı dönüşümünde ana metnin en az bu kadarı aynı kalmalı
LISTING_WORD_DELTA = 0.03         # ve kelime sayısı en çok bu oranda değişmeli
LISTING_NOTE = "liste kartlarında küçük değişiklik"
PRIMARY_FIELDS = ("title", "description", "robots", "x_robots", "canonical", "lang", "h1", "headings", "schema",
                  "hreflang", "main_text")
SECONDARY_FIELDS = ("og", "links", "images")
FIELD_TR = {
    "status": "durum kodu", "final_url": "son adres", "title": "title etiketi", "description": "meta açıklama",
    "robots": "meta robots", "x_robots": "X-Robots-Tag", "canonical": "canonical", "lang": "dil",
    "h1": "H1", "headings": "başlık yapısı", "schema": "yapılandırılmış veri", "hreflang": "hreflang",
    "main_text": "ana metin", "og": "sosyal paylaşım (OG)", "links": "iç bağlantılar", "images": "görseller",
}


def state_for(status: int, final_url: str | None, url: str, *, html: bool, challenge: bool) -> str:
    if challenge:
        return "blocked"
    if status == 0 or status >= 500 or status == 429:
        return "error"
    if status in (404, 410):
        return "removed"
    if 300 <= status < 400 or (final_url and final_url != url):
        return "redirect"
    if 200 <= status < 300:
        return "ok" if html else "excluded"
    return "error"


@dataclass(slots=True)
class Change:
    kind: str | None = None             # None → değişiklik yok
    fields: list[str] = field(default_factory=list)
    minor: list[str] = field(default_factory=list)
    important: bool = False
    similarity: float | None = None
    summary_tr: str = ""


def is_listing_note(summary: str | None) -> bool:
    """Değişiklik özeti liste kartı dönüşümünü mü anlatıyor (kuyruk ve arayüz başlıkları küçük sayar)."""
    return LISTING_NOTE in (summary or "").lower()


def listing_churn(prev_fields: dict[str, Any] | None, new_fields: dict[str, Any] | None) -> bool:
    """H1 ve H1/H2 başlık dizisi aynı, kelime sayısı en çok %3 oynamış: değişen yalnız alt başlıklar/kartlar."""
    if not prev_fields or not new_fields:
        return False

    def top(f: dict[str, Any]) -> list[Any]:
        return [list(h) for h in f.get("headings") or [] if h and int(h[0]) <= 2]

    old_wc, new_wc = int(prev_fields.get("word_count") or 0), int(new_fields.get("word_count") or 0)
    return (prev_fields.get("h1") == new_fields.get("h1") and top(prev_fields) == top(new_fields)
            and old_wc > 0 and abs(new_wc - old_wc) <= old_wc * LISTING_WORD_DELTA)


def compare(prev_state: str | None, prev: dict[str, Any] | None, new_state: str, new: dict[str, Any],
            text_similarity: Any = None, churn: Any = None) -> Change:
    """prev/new: {'status', 'final_url', 'hashes'} ; text_similarity(): yalnızca ana metin özeti farklıysa çağrılır;
    churn(): başlık ya da ana metin değiştiyse çağrılır, `listing_churn` sonucunu döner."""
    if new_state in ("error", "blocked"):
        return Change()                                  # geçici/geçersiz: karar verilmez
    if prev_state is None or prev is None:
        if new_state == "ok":
            return Change("new", important=True, summary_tr="Yeni sayfa bulundu")
        if new_state == "redirect":
            return Change("new", ["final_url"], important=False,
                          summary_tr=f"Yeni adres bulundu; yönlendiriyor: {new.get('final_url')}")
        return Change()
    if new_state == "removed" and prev_state != "removed":
        return Change("removed", ["status"], important=True,
                      summary_tr=f"Sayfa kaldırıldı ({new.get('status')}); önceden {_state_tr(prev_state)}")
    if new_state == "ok" and prev_state in ("removed", "redirect", "excluded"):
        return Change("returned", ["status"], important=True,
                      summary_tr=f"Sayfa yeniden yayında; önceden {_state_tr(prev_state)}")
    if new_state == "redirect":
        if prev_state != "redirect":
            return Change("redirected", ["final_url"], important=True,
                          summary_tr=f"Sayfa artık yönlendiriyor: {new.get('final_url')}")
        if prev.get("final_url") != new.get("final_url"):
            return Change("changed", ["final_url"], important=True,
                          summary_tr=f"Yönlendirme hedefi değişti: {prev.get('final_url')} → {new.get('final_url')}")
        return Change()
    if new_state != "ok" or prev_state != "ok":
        return Change()

    old_h, new_h = prev.get("hashes") or {}, new.get("hashes") or {}
    changed = [f for f in (*PRIMARY_FIELDS, *SECONDARY_FIELDS) if old_h.get(f) != new_h.get(f)]
    if not changed:
        return Change()
    result = Change("changed")
    is_churn = bool(churn is not None and ({"headings", "main_text"} & set(changed)) and churn())
    sim: float | None = None
    if "main_text" in changed and text_similarity is not None:
        sim = float(text_similarity())
        result.similarity = round(sim, 4)
    text_minor = sim is not None and (sim >= MINOR_TEXT_SIMILARITY or (is_churn and sim >= LISTING_TEXT_SIMILARITY))
    if text_minor:
        changed.remove("main_text")
        result.minor.append("main_text")
    listing = is_churn and "headings" in changed and "main_text" not in changed
    if listing:
        changed.remove("headings")
        result.minor.insert(0, "headings")
    result.fields = changed
    result.important = any(f in PRIMARY_FIELDS for f in changed)
    note = f"{LISTING_NOTE}: başlık yapısı, ana metin" if listing else "ana metinde küçük değişiklik"
    if not changed:
        result.kind = "changed"
        result.important = False
        result.summary_tr = note[:1].upper() + note[1:]
        return result
    names = ", ".join(FIELD_TR.get(f, f) for f in changed)
    result.summary_tr = f"Değişti: {names}" + (f" ({note})" if result.minor else "")
    return result


def _state_tr(state: str) -> str:
    return {"ok": "yayındaydı", "redirect": "yönlendiriyordu", "removed": "kaldırılmıştı", "excluded": "taranmıyordu",
            "error": "hata veriyordu", "blocked": "engelleniyordu", "new": "yeniydi"}.get(state, state)
