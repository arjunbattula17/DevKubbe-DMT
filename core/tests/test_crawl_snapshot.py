# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sayfa anlık görüntüsü ve değişim algılama: gürültüye bağışıklık ve gerçek değişikliklerin yakalanması."""

from __future__ import annotations

import random

from pcc.crawl.diff import MINOR_TEXT_SIMILARITY, compare, state_for
from pcc.crawl.extract import extract, image_url, is_optimized_src, similarity
from pcc.rules.page import Page

URL = "https://www.ornek.com/blog/umre-rehberi"
RELATED = [f"İlgili yazı {i}: Umre hazırlığında {i}. adım" for i in range(12)]
PARAGRAPHS = [
    "Umre ziyareti için yola çıkmadan önce pasaportunuzun en az altı ay geçerli olduğundan emin olun.",
    "Mekke'ye varışta ihrama girilir; ihram yasakları hakkında bilgi almak ziyaretin sağlıklı geçmesini sağlar.",
    "Medine'de Mescid-i Nebevi ziyareti için sabah erken saatler daha sakindir ve kalabalıktan uzak durulur.",
    "Seyahat sağlık sigortası, olası tedavi giderlerine karşı sizi ve ailenizi korur.",
] * 3


def page_html(*, build: str = "abc123", nonce: str = "n1", title: str = "Umre Rehberi 2026", seed: int = 1,
              paragraphs: list[str] | None = None, canonical: str = URL, robots: str = "index,follow",
              og_image: str = "/kapak.webp") -> str:
    rnd = random.Random(seed)
    related = rnd.sample(RELATED, 5)
    paras = "".join(f"<p>{p}</p>" for p in (paragraphs or PARAGRAPHS))
    rel = "".join(f'<li><a href="/blog/yazi-{abs(hash(t)) % 1000}">{t}</a></li>' for t in related)
    return f"""<!doctype html><html lang="tr"><head>
<title>{title}</title><meta name="description" content="Umre için adım adım rehber.">
<meta name="robots" content="{robots}"><link rel="canonical" href="{canonical}">
<meta property="og:image" content="{og_image}">
<link rel="alternate" hreflang="ar" href="https://www.ornek.com/ar/blog/umre-rehberi">
<script nonce="{nonce}" src="/_next/static/{build}/main.js"></script>
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"BlogPosting",
"headline":"Umre Rehberi","datePublished":"2026-09-01","author":{{"@type":"Person","name":"Ali"}}}}</script>
</head><body>
<header><nav><a href="/">Ana sayfa</a><a href="/blog">Blog</a></nav></header>
<main><article><h1>Umre Rehberi</h1>
<img src="/_next/image?url=%2Fgorseller%2Fkabe.webp&amp;w=1200&amp;q=75" alt="Kâbe">
<h2>Hazırlık</h2>{paras}
<section class="ilgili"><h3>İlgili yazılar</h3><ul>{rel}</ul></section>
<input type="hidden" name="csrf" value="{nonce}-token">
</article></main>
<footer><a href="/iletisim">İletişim</a> © 2026</footer>
<script id="__NEXT_DATA__" type="application/json">{{"buildId":"{build}","t":{seed}}}</script>
</body></html>"""


def snap(html: str):
    s = extract(html, URL, project_hosts=frozenset({"www.ornek.com"}))
    return s, {"status": 200, "final_url": URL, "hashes": s.hashes}


def diff(a: str, b: str):
    sa, pa = snap(a)
    sb, pb = snap(b)
    return compare("ok", pa, "ok", pb, lambda: similarity(sa.main_text, sb.main_text))


def test_snapshot_canonical_root_gets_trailing_slash() -> None:
    # Next.js gibi çerçeveler trailingSlash=false ile kök adresin canonical href'inden sondaki
    # "/"yi kırpar ("https://www.ornek.com"); own_url (pages.url, GSC) hep "/" ile tutulduğundan
    # normalize edilmezse kendine işaret eden kök sayfa "kanonik başka adrese işaret ediyor"
    # diye hatalı kritik bulgu üretir. extract() bunu normalize() ile düzeltmeli.
    home = "https://www.ornek.com/"
    html = page_html(canonical="https://www.ornek.com")
    s = extract(html, home, project_hosts=frozenset({"www.ornek.com"}))
    assert s.fields["canonical"] == [home]


def test_snapshot_fields() -> None:
    s, _ = snap(page_html())
    f = s.fields
    assert f["title"] == "Umre Rehberi 2026" and f["description"] == "Umre için adım adım rehber."
    assert f["canonical"] == [URL] and f["lang"] == "tr" and f["h1"] == ["Umre Rehberi"]
    assert f["hreflang"] == [["ar", "https://www.ornek.com/ar/blog/umre-rehberi"]]
    assert f["schema"][0]["types"] == ["BlogPosting"] and f["schema"][0]["author"] == "Ali"
    assert [i.url for i in s.images if i.role == "content"] == ["https://www.ornek.com/gorseller/kabe.webp"]
    assert any(i.role == "og" and i.url == "https://www.ornek.com/kapak.webp" for i in s.images)
    # ilgili yazılar (bağlantı yoğun) ana metinde yok; paragraflar var
    assert "hazırlığında" not in s.main_text and "pasaportunuzun" in s.main_text
    assert any(x.internal and x.in_content for x in s.links) and any(not x.in_content for x in s.links)
    assert "Ana sayfa" not in s.main_text and "©" not in s.main_text


def test_deploy_noise_is_not_a_change() -> None:
    """Derleme kimliği, nonce, CSRF belirteci ve rastgele 'ilgili yazılar' sahte değişiklik üretmez."""
    base = page_html()
    for seed in range(2, 12):
        c = diff(base, page_html(build=f"build{seed}", nonce=f"n{seed}", seed=seed))
        assert not c.important, (seed, c)
        assert set(c.fields) <= {"links"}  # yalnızca ikincil: iç bağlantı kümesi


def test_real_changes_are_detected() -> None:
    base = page_html()
    c = diff(base, page_html(title="Umre Rehberi 2027"))
    assert c.kind == "changed" and c.important and c.fields == ["title"]
    c = diff(base, page_html(robots="noindex"))
    assert c.important and "robots" in c.fields
    c = diff(base, page_html(canonical="https://www.ornek.com/blog/baska"))
    assert c.important and "canonical" in c.fields
    rewritten = [p.replace("Umre", "Hac").replace("ziyaret", "yolculuk") + " Yeni bilgi eklendi." for p in PARAGRAPHS]
    c = diff(base, page_html(paragraphs=rewritten))
    assert c.important and "main_text" in c.fields and c.similarity is not None
    assert c.similarity < MINOR_TEXT_SIMILARITY


def test_small_text_edit_is_minor() -> None:
    edited = list(PARAGRAPHS)
    edited[3] = edited[3].replace("ailenizi", "sevdiklerinizi")
    c = diff(page_html(), page_html(paragraphs=edited))
    assert c.kind == "changed" and not c.important and c.minor == ["main_text"]
    assert "küçük değişiklik" in c.summary_tr


def test_og_image_change_is_secondary() -> None:
    c = diff(page_html(), page_html(og_image="/yeni-kapak.webp"))
    assert c.kind == "changed" and not c.important and "og" in c.fields


def test_state_transitions() -> None:
    _, p = snap(page_html())
    assert compare(None, None, "ok", p).kind == "new"
    removed = compare("ok", p, "removed", {"status": 404, "final_url": URL, "hashes": {}})
    assert removed.kind == "removed" and removed.important and "404" in removed.summary_tr
    assert compare("removed", p, "ok", p).kind == "returned"
    red = compare("ok", p, "redirect", {"status": 301, "final_url": "https://www.ornek.com/yeni", "hashes": {}})
    assert red.kind == "redirected" and "yeni" in red.summary_tr
    # geçici hatalar ve bot koruma sayfası değişiklik sayılmaz
    assert compare("ok", p, "error", {"status": 503, "hashes": {}}).kind is None
    assert compare("ok", p, "blocked", {"status": 403, "hashes": {}}).kind is None
    assert compare("ok", p, "ok", p).kind is None


def test_state_for_and_image_url() -> None:
    assert state_for(200, URL, URL, html=True, challenge=False) == "ok"
    assert state_for(200, URL, URL, html=False, challenge=False) == "excluded"
    assert state_for(301, "https://www.ornek.com/x", URL, html=False, challenge=False) == "redirect"
    assert state_for(200, "https://www.ornek.com/x", URL, html=True, challenge=False) == "redirect"
    assert state_for(410, None, URL, html=False, challenge=False) == "removed"
    assert state_for(503, None, URL, html=False, challenge=False) == "error"
    assert state_for(403, None, URL, html=True, challenge=True) == "blocked"
    page = Page("<html></html>", URL)
    assert image_url(page, "/_next/image?url=%2Fa.webp&w=640") == "https://www.ornek.com/a.webp"
    assert image_url(page, "data:image/png;base64,AAA") is None
    assert image_url(page, "kapak.webp 1x, kapak@2x.webp 2x") == "https://www.ornek.com/blog/kapak.webp"


def test_optimized_src_is_marked() -> None:
    """/_next/image?url=… kaynağa indirgenir ama ziyaretçiye küçültülmüş görsel gittiği işaretlenir."""
    assert is_optimized_src("/_next/image?url=%2Fa.jpg&w=640&q=75")
    assert is_optimized_src("https://www.ornek.com/_next/image?url=%2Fa.jpg&w=1080 1080w, /x 2x")
    assert not is_optimized_src("/images/a.jpg")
    assert not is_optimized_src("/api/img-proxy?url=a.jpg&w=400")
    assert not is_optimized_src("/_next/image")


TOURS = [f"{d} Kasım 2026 | {n} Günlük Umre Turu | Firma {d}" for d, n in
         zip(range(1, 13), (7, 8, 10, 14, 15, 20, 7, 9, 10, 12, 14, 21), strict=True)]


def tour_html(cards: list[str], *, h2: str = "Program", paragraphs: list[str] | None = None) -> str:
    paras = "".join(f"<p>{p}</p>" for p in (paragraphs or PARAGRAPHS))
    blocks = "".join(f'<div class="kart"><h3>{t}</h3><p>Kalkış tarihi ve fiyat bilgisi için ayrıntılara bakın,'
                     f' {i + 4} koltuk kaldı.</p><a href="/tur/{i}">İncele</a></div>' for i, t in enumerate(cards))
    return (f'<!doctype html><html lang="tr"><head><title>Tur</title></head><body><main><h1>Örnek Turizm 4 Günlük'
            f' Umre</h1><h2>{h2}</h2>{paras}<h2>Benzer turlar</h2>{blocks}</main></body></html>')


def test_rotating_listing_cards_are_minor() -> None:
    """Benzer tur kartları her gece döner (alt başlıklar + kart metni); H1/H2 ve sayfa uzunluğu aynı kalır: önemli
    değişiklik değil (Örnek Umre tur sayfalarında her gece binlerce kayıt üretiyordu)."""
    from pcc.crawl.diff import is_listing_note, listing_churn

    sa, pa = snap(tour_html(TOURS[:5]))
    sb, pb = snap(tour_html(TOURS[3:8]))
    c = compare("ok", pa, "ok", pb, lambda: similarity(sa.main_text, sb.main_text),
                lambda: listing_churn(sa.fields, sb.fields))
    assert c.kind == "changed" and not c.important, c
    assert {"headings", "main_text"} <= set(c.minor) and is_listing_note(c.summary_tr)
    # H2 değişirse (bölüm yapısı) yine önemli
    sc, pc = snap(tour_html(TOURS[3:8], h2="Fiyatlar"))
    c = compare("ok", pa, "ok", pc, lambda: similarity(sa.main_text, sc.main_text),
                lambda: listing_churn(sa.fields, sc.fields))
    assert c.important and "headings" in c.fields
    # Aynı uzunlukta ama metnin çoğu yeniden yazılmışsa yine önemli
    rewritten = [" ".join(reversed(p.split())) for p in PARAGRAPHS]
    sd, pd = snap(tour_html(TOURS[3:8], paragraphs=rewritten))
    c = compare("ok", pa, "ok", pd, lambda: similarity(sa.main_text, sd.main_text),
                lambda: listing_churn(sa.fields, sd.fields))
    assert c.important and "main_text" in c.fields
