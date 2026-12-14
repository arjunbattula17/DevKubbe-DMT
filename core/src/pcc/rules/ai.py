# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""AI değerlendirmesi: yerel Ollama (veri bilgisayardan çıkmaz). Varsayılan olarak kapalıdır.

- Sonuç deterministik değildir: sıcaklık 0 ve sabit tohumla istenir, birden çok örnekte çoğunluk alınır.
- Aynı girdi + kural mantığı + model için sonuç önbellekten gelir; böylece tekrar çalıştırmalar aynı kalır.
- Kalibre edilene kadar otomasyona kapalıdır (kural belgesinde automation: blocked).
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from typing import TYPE_CHECKING, Any

from pcc.rules import text as tx
from pcc.rules.model import ERROR, Context, Outcome

if TYPE_CHECKING:
    from pcc.rules.page import Page
    from pcc.rules.params import AiJudgementParams

log = logging.getLogger("pcc.rules.ai")

_FORMAT = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["PASS", "WARN", "FAIL"]},
        "confidence": {"type": "number"},
        "reasons": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "confidence", "reasons"],
}
_SYSTEM = ("Sen titiz bir SEO ve içerik denetçisisin. Yalnızca verilen ölçütü değerlendir; uydurma bilgi ekleme. "
           "Yanıtın yalnızca istenen JSON nesnesi olsun; gerekçeler kısa ve Türkçe olsun.")
_INPUT_LABELS = {"title": "Title", "h1": "H1", "meta_description": "Meta description", "headings": "Başlıklar",
                 "intro_300w": "Giriş (ilk 300 kelime)", "main_text_1500w": "Ana metin (ilk 1500 kelime)",
                 "gsc_top_queries_28d": "En çok gösterim alan sorgular (28 gün)"}


def build_inputs(page: Page, names: list[str], ctx: Context) -> tuple[dict[str, str], list[str]]:
    main, _ = page.scope("main_content", ctx)
    body_words = tx.words(page.visible_text(main))
    values: dict[str, str] = {}
    missing: list[str] = []
    for name in names:
        if name == "title":
            values[name] = page.title or ""
        elif name == "h1":
            values[name] = " | ".join(h.text for h in page.headings(page.vdoc.body) if h.level == 1)
        elif name == "meta_description":
            values[name] = page.meta_content(name="description") or ""
        elif name == "headings":
            values[name] = "\n".join(f"H{h.level}: {h.text}" for h in page.headings(main)[:40])
        elif name == "intro_300w":
            values[name] = " ".join(body_words[:300])
        elif name == "main_text_1500w":
            values[name] = " ".join(body_words[:1500])
        else:
            missing.append(name)  # ör. GSC sorguları Faz 8'de gelir
    return values, missing


class AiCache:
    def __init__(self, db: Any) -> None:
        self.db = db

    def get(self, key: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT result_json FROM ai_judgements WHERE cache_key=?", (key,))
        return json.loads(row["result_json"]) if row else None

    def put(self, key: str, rule_key: str | None, model: str, result: dict[str, Any]) -> None:
        from pcc.timeutil import now_iso

        with self.db.tx() as c:
            c.execute("INSERT INTO ai_judgements(cache_key, rule_key, model, verdict, result_json, created_at)"
                      " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(cache_key) DO NOTHING",
                      (key, rule_key or "", model, result["verdict"], json.dumps(result, ensure_ascii=False),
                       now_iso()))


class AiJudge:
    def __init__(self, *, client: Any, endpoint: str, model: str, cache: AiCache | None = None) -> None:
        self.client = client
        self.endpoint = endpoint.rstrip("/")
        self.model = model
        self.cache = cache

    def _ask(self, model: str, prompt: str, seed: int) -> dict[str, Any]:
        body = {"model": model, "stream": False, "format": _FORMAT, "think": False,
                "options": {"temperature": 0, "seed": seed},
                "messages": [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": prompt}]}
        r = self.client.post(f"{self.endpoint}/api/chat", json=body, timeout=180)
        if r.status_code == 400 and "think" in r.text:
            body.pop("think")
            r = self.client.post(f"{self.endpoint}/api/chat", json=body, timeout=180)
        r.raise_for_status()
        data = json.loads(r.json()["message"]["content"])
        verdict = str(data.get("verdict", "")).upper()
        if verdict not in ("PASS", "WARN", "FAIL"):
            raise ValueError(f"beklenmeyen karar: {verdict!r}")
        reasons = [tx.snippet(str(x), 240) for x in (data.get("reasons") or []) if str(x).strip()][:5]
        return {"verdict": verdict, "confidence": float(data.get("confidence") or 0), "reasons": reasons}

    def judge(self, page: Page, p: AiJudgementParams, ctx: Context) -> Outcome:
        model = p.model or self.model
        if not model:
            return Outcome(ERROR, "AI modeli seçilmedi (Ayarlar → Kural motoru)", reason="ai_no_model")
        inputs, missing = build_inputs(page, list(p.inputs), ctx)
        prompt = (f"Ölçüt: {p.rubric}\n\nSayfa ({ctx.page_url}):\n"
                  + "\n".join(f"- {_INPUT_LABELS[k]}: {v}" for k, v in inputs.items())
                  + "\n\nKarar: PASS (ölçüt karşılanıyor), WARN (kısmen), FAIL (karşılanmıyor).")
        key = hashlib.sha256(json.dumps({"rubric": p.rubric, "inputs": inputs, "model": model, "samples": p.samples},
                                        ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        result = self.cache.get(key) if self.cache else None
        cached = result is not None
        if result is None:
            try:
                samples = [self._ask(model, prompt, seed=42 + i) for i in range(p.samples)]
            except Exception as exc:
                log.warning("AI değerlendirmesi başarısız: %s", exc)
                return Outcome(ERROR, f"AI değerlendirmesi yapılamadı ({type(exc).__name__}); Ollama çalışıyor mu?",
                               reason="ai_unavailable")
            votes = Counter(s["verdict"] for s in samples)
            verdict, count = votes.most_common(1)[0]
            chosen = next(s for s in samples if s["verdict"] == verdict)
            result = {"verdict": verdict, "agreement": round(count / len(samples), 2),
                      "confidence": round(sum(s["confidence"] for s in samples) / len(samples), 2),
                      "reasons": chosen["reasons"], "samples": len(samples), "model": model}
            if self.cache:
                self.cache.put(key, ctx.rule_key, model, result)
        note = f" (eksik girdi: {', '.join(missing)})" if missing else ""
        reason_text = result["reasons"][0] if result["reasons"] else "gerekçe yok"
        return Outcome(result["verdict"], f"AI değerlendirmesi ({result['model']}): {reason_text}{note}",
                       {"verdict": result["verdict"], "agreement": result["agreement"],
                        "confidence": result["confidence"], "samples": result["samples"], "cached": cached},
                       tuple({"reason": r} for r in result["reasons"]), reason="ai")
