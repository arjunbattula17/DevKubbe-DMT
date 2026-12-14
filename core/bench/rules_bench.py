"""Kural motoru ölçümü — Faz 3 bitti tanımı: 50 kural × 2.000 sayfa < 2 dakika (tek süreç).

Çalıştırma: cd core && uv run python bench/rules_bench.py [sayfa_sayısı]
Sayfalar, PCC ile gelen ~820 kelimelik örnek makalenin 2.000 farklı türevidir (her biri ayrı ayrıştırılır).
Ağ gerektiren kontroller ölçüme katılmaz (ağ kapalı → ATLANDI); ağ süresi sunucuya bağlıdır, motora değil.
"""

from __future__ import annotations

import statistics
import sys
import time
from collections import Counter

from pcc.rules import fixtures
from pcc.rules.engine import evaluate_rules
from pcc.rules.model import Context, HttpInfo
from pcc.rules.page import Page
from pcc.strategy.pagetypes import DEFAULT_SLOTS
from pcc.strategy.schema import parse, to_document
from pcc.strategy.service import BUILTIN_DIR


def rules_50() -> list[dict]:
    base = []
    for name in ("blog-makale-1.0.0.yaml", "genel-seo-1.0.0.yaml"):
        base += to_document(parse((BUILTIN_DIR / name).read_text(encoding="utf-8"), "yaml"))["rules"]
    extra = [{**r, "id": f"{r['id'].split('-')[0]}X-{900 + i}"} for i, r in enumerate(base)]
    return (base + extra)[:50]


def variant(html: str, i: int) -> str:
    return html.replace("Umre Vizesi Rehberi 2026</h1>", f"Umre Vizesi Rehberi 2026 — bölüm {i}</h1>").replace(
        "<p>Vizeniz onaylandıktan", f"<p>Not {i}: " + "ek açıklama metni " * (i % 40) + "Vizeniz onaylandıktan")


def main(pages: int = 2000) -> None:
    rules = rules_50()
    base = fixtures.load("blog-tam")
    htmls = [variant(base, i) for i in range(pages)]
    statuses: Counter[str] = Counter()
    per_page: list[float] = []
    start = time.perf_counter()
    for i, html in enumerate(htmls):
        url = f"https://ornek.com/blog/sayfa-{i}"
        t0 = time.perf_counter()
        results = evaluate_rules(rules, Page(html, url), Context(page_url=url, slots=dict(DEFAULT_SLOTS),
                                                                 http=HttpInfo(200, url)))
        per_page.append(time.perf_counter() - t0)
        statuses.update(r.status for r in results)
    total = time.perf_counter() - start
    print(f"{len(rules)} kural × {pages} sayfa = {len(rules) * pages:,} değerlendirme".replace(",", "."))
    print(f"toplam {total:.1f} sn · sayfa başına ort. {1000 * statistics.mean(per_page):.2f} ms"
          f" · p95 {1000 * sorted(per_page)[int(0.95 * len(per_page))]:.2f} ms")
    print("durumlar:", dict(statuses))
    print("SONUÇ:", "hedef (< 120 sn) tuttu" if total < 120 else "HEDEF AŞILDI")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
