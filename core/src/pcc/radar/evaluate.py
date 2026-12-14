# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı (Faz 69): Claude değerlendirmesi — istem, yanıtın okunması ve araçsız tek tur çalıştırma.

Konular tek istekte toplu gider (en çok `model.EVAL_BATCH`): sabit istem yükü (~14K token) günde bir kez ödenir.
Claude yalnız verilen haberlerden özet çıkarır; yanıtı katı JSON olarak okunur, tanınmayan alan atılır, sınır dışı
sayı kırpılır. Yanıtta olmayan konu "değerlendirilmedi" kalır (kural 6: puanlanmamış konu düşük sayılmaz).
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from pcc.i18n import prompt_language
from pcc.radar import model

if TYPE_CHECKING:
    from pcc.services import Services

SYSTEM_PROMPT = (
    "Sen Türkiye'deki umre, hac ve seyahat sitelerinin içerik editörüsün. Sana haber kümeleri verilir; her biri"
    " için okuyucular (çoğunlukla umreye/hacca gitmek isteyen Türk Müslümanlar) açısından önemini puanlar ve her"
    " sitenin kendi odağına göre bloga yazılacak makale önerisi çıkarırsın. Siteler haber sitesi değildir: haber"
    " aynen aktarılmaz; yalnız okurun bir kararını değiştiren haber (yeni kural, ücret, tarih, zorunluluk, yasak)"
    " kalıcı bir rehber yazısına ya da mevcut yazının güncellenmesine dönüşür. Yalnız verilen haberlere dayanırsın,"
    " bilgi uydurmazsın. Yanıtın yalnız istenen JSON"
    " dizisidir; açıklama, markdown ya da kod bloğu yazmazsın."
)


def _clip(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = model.clean_text(value, limit)
    return text or None


def build_prompt(topics: list[dict[str, Any]], projects: dict[int, dict[str, Any]]) -> str:
    """`topics`: [{id, title, official, items: [{title, publisher, published_at, summary, url}], matches: [{project_id,
    keywords, existing: [{title, url}]}]}]; `projects`: {id: {name, domain, focus?}}."""
    lines = [
        "Aşağıdaki haber kümelerini (KONU) değerlendir. Her konu aynı olayı anlatan bir ya da daha çok haberdir.",
        "",
        "SİTELER (yalnız konunun altında adı geçen sitelere öneri yaz):",
    ]
    for pid, p in sorted(projects.items()):
        focus = f" — odak: {p['focus']}" if p.get("focus") else ""
        lines.append(f"- site {pid}: {p['name']} ({p.get('domain') or 'alan adı yok'}){focus}")
        if p.get("rules"):
            # Sitenin makale stratejisindeki Gündem Radarı kuralı: fit ve action bu kurala göre verilir.
            lines.append(f"  site {pid} haber kuralı (makale stratejisinden):")
            lines += [f"    {ln}" if ln.strip() else "" for ln in str(p["rules"]).splitlines()]
    for t in topics:
        lines += ["", f"KONU {t['id']}{' (resmî kaynak)' if t.get('official') else ''}: {t['title']}"]
        for it in t["items"][: model.EVAL_ITEMS_PER_TOPIC]:
            meta = ", ".join(x for x in (it.get("publisher"), (it.get("published_at") or "")[:10]) if x)
            lines.append(f"  - {it['title']}" + (f" [{meta}]" if meta else "") + f" <{it['url']}>")
            if it.get("summary"):
                lines.append(f"    {it['summary'][:300]}")
        for m in t["matches"]:
            p = projects.get(m["project_id"])
            if p is None:
                continue
            lines.append(f"  site {m['project_id']} ({p['name']}) eşleşen kelimeler: {', '.join(m['keywords'][:6])}")
            for ex in m.get("existing") or []:
                clicks = f" (son 90 günde Google'dan {ex['clicks']} tık)" if ex.get("clicks") is not None else ""
                lines.append(f"    sitede benzer yazı: {ex['title']} <{ex['url']}>{clicks}")
    lines += [
        "",
        "PUANLAMA:",
        "- relevance (0-100): konunun umre/hac yolcuları için önemi. Kural, vize, uçuş, ücret, sağlık, güvenlik ve"
        " resmî duyurular yüksek (70+); bir belediyenin kafile uğurlaması, yerel seminer gibi haberler düşük (0-30);"
        " umreyle ilgisi olmayan haber 0-10.",
        "- urgency: son_dakika (birkaç gün içinde etkili yeni kural/duyuru/olay), guncel (zamanlı ama acil değil),"
        " kalici (her zaman okunan konu).",
        f"- category: {', '.join(model.CATEGORIES)} içinden biri.",
        "- title_tr: konunun Türkçe başlığı (en çok 120 karakter). KONU başlığı Türkçeyse aynen yaz; İngilizce ya da"
        " Arapçaysa anlamını koruyarak doğal Türkçeye çevir (özel adlar Türkçe yazımıyla: Mecca → Mekke).",
        "- summary: konunun 1-2 cümlelik Türkçe özeti (yalnız haberlerde yazanlar).",
        "- projects: konunun altında adı geçen her site için bir öneri. fit (0-100) bu sitenin okuruna uygunluk;"
        " odağı yazılan sitede fit o odağa göre verilir (umre dışı odaklı bir sitede relevance düşük olsa da fit"
        " yüksek olabilir; odağıyla ilgisiz konuda fit 0-20). Sitenin haber kuralı yazılıysa fit ve action o kurala"
        " göre verilir; kural bu habere yazı açılmayacağını söylüyorsa fit 0-20. Okurun kararını değiştirmeyen"
        " haber (kafile uğurlama, protokol ziyareti, istatistik, birkaç günlük geçici durum) fit 0-20."
        " Sitede aynı konuyu işleyen bir yazı listelendiyse ve yeni bilgi onu güncellemeye yetiyorsa action=guncelle"
        " ve existing_url o yazının adresi (yalnız listedeki adreslerden); değilse action=yeni, existing_url=null."
        " Google'dan tık alan yazı varsa güncelleme yeni yazıya tercih edilir (sıralamasını korur, iki yazı aynı"
        " sorguda yarışmaz)."
        " title: Türkçe, en çok 65 karakter SEO başlığı; haber dili değil, okurun arayacağı kalıcı soru/konu (\"son"
        " dakika\", \"flaş\", \"açıklandı\" gibi ifadeler yok; yıl yazılabilir). keyword: hedef arama sorgusu (okurun"
        " Google'a yazacağı soru). angle: bu sitenin konuya"
        " nasıl yaklaşacağı (tek cümle; aynı konu birden çok siteye öneriliyorsa her siteye farklı açı ver ki"
        " siteler birbirinin kopyası olmasın). outline: 4-7 ara başlık.",
        "",
        "YANIT: yalnız şu biçimde bir JSON dizisi, her konu için bir nesne:",
        '[{"topic_id": 1, "title_tr": "...", "summary": "...", "relevance": 0, "urgency": "guncel",'
        ' "category": "diger",'
        ' "projects": [{"project_id": 1, "fit": 0, "action": "yeni", "existing_url": null, "title": "...",'
        ' "keyword": "...", "angle": "...", "outline": ["..."]}]}]',
    ]
    return "\n".join(lines)


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return max(0, min(100, round(value)))
    if isinstance(value, str) and value.strip().isdigit():
        return max(0, min(100, int(value.strip())))
    return None


def _json_array(text: str) -> list[Any]:
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip(), flags=re.IGNORECASE)
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        raise ValueError("Yanıtta JSON dizisi yok")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, list):
        raise ValueError("Yanıt bir JSON dizisi değil")
    return data


def parse_reply(text: str, allowed: dict[int, dict[int, set[str]]]) -> dict[int, dict[str, Any]]:
    """Yanıt → {konu: değerlendirme}. `allowed`: {konu: {proje: sitede listelenen mevcut adresler}} — istemde
    olmayan konu/proje ve listede olmayan mevcut adres atılır."""
    out: dict[int, dict[str, Any]] = {}
    for row in _json_array(text):
        if not isinstance(row, dict):
            continue
        try:
            tid = int(row.get("topic_id"))
        except (TypeError, ValueError):
            continue
        if tid not in allowed or tid in out:
            continue
        relevance = _int(row.get("relevance"))
        if relevance is None:
            continue
        urgency = row.get("urgency") if row.get("urgency") in model.URGENCIES else None
        category = row.get("category") if row.get("category") in model.CATEGORIES else "diger"
        projects: dict[int, dict[str, Any]] = {}
        for prow in row.get("projects") or []:
            if not isinstance(prow, dict):
                continue
            try:
                pid = int(prow.get("project_id"))
            except (TypeError, ValueError):
                continue
            if pid not in allowed[tid] or pid in projects:
                continue
            existing = prow.get("existing_url") if isinstance(prow.get("existing_url"), str) else None
            if existing not in allowed[tid][pid]:
                existing = None
            action = prow.get("action") if prow.get("action") in model.ACTIONS else "yeni"
            if action == "guncelle" and existing is None:
                action = "yeni"
            outline = [s for s in (_clip(x, 160) for x in (prow.get("outline") or [])
                                   if isinstance(prow.get("outline"), list)) if s][:8]
            projects[pid] = {"fit": _int(prow.get("fit")), "action": action, "existing_url": existing,
                             "title": _clip(prow.get("title"), 120), "keyword": _clip(prow.get("keyword"), 120),
                             "angle": _clip(prow.get("angle"), 400), "outline": outline}
        out[tid] = {"title_tr": _clip(row.get("title_tr"), model.TITLE_TR_MAX),
                    "summary": _clip(row.get("summary"), 800), "relevance": relevance, "urgency": urgency,
                    "category": category, "projects": projects}
    return out


def ask_local(svc: Services, prompt: str, *, model: str, timeout_s: int, check_cancel: Any = None) -> dict[str, Any]:
    """Bu bilgisayarda araçsız tek tur. Çalışma klasörü boş bir klasördür (hiçbir proje deposu açılmaz)."""
    work = svc.paths.data / "radar-claude"
    system = prompt_language(svc.settings.get("app.language")) + SYSTEM_PROMPT
    res = svc.claude_fix.runner.ask(work, prompt, model=model, system_prompt=system, timeout_s=timeout_s,
                                    check_cancel=check_cancel)
    return {"text": res.get("result_tr") or "", "is_error": bool(res.get("is_error")), "cost_usd": res.get("cost_usd"),
            "duration_ms": res.get("duration_ms")}
