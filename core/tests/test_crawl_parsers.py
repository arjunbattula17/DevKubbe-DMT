# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tarayıcı ayrıştırıcıları: robots.txt (Google kuralları) ve toleranslı sitemap."""

from __future__ import annotations

import gzip
from datetime import UTC, datetime

from pcc.crawl.robots import Robots, from_response
from pcc.crawl.sitemap import parse_sitemap

NOW = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)


# --- robots.txt ---------------------------------------------------------------------------------------------
def test_robots_disallow_all_and_allow_wins_ties() -> None:
    r = Robots.parse("User-agent: *\nDisallow: /\n")
    assert r.blocks_all("googlebot") and not r.allowed("pcc", "/blog/umre")
    assert r.allowed("pcc", "/robots.txt")  # robots.txt her zaman serbest
    tie = Robots.parse("User-agent: *\nAllow: /\nDisallow: /\n")
    assert tie.allowed("pcc", "/sayfa")  # eşit uzunlukta Allow kazanır


def test_robots_longest_match_wins() -> None:
    r = Robots.parse("User-agent: *\nDisallow: /\nAllow: /p\nAllow: /folder\nDisallow: /folder\n"
                     "Allow: /page\nDisallow: /*.htm\n")
    assert r.allowed("pcc", "/page")
    assert r.allowed("pcc", "/folder/x")
    assert not r.allowed("pcc", "/page.htm")       # '/*.htm' (6) > '/page' (5)
    assert not r.allowed("pcc", "/admin")


def test_robots_wildcards_and_end_anchor() -> None:
    r = Robots.parse("User-agent: *\nDisallow: /*.php$\nDisallow: /fish*\nDisallow: /*?utm_\n")
    assert not r.allowed("pcc", "/index.php")
    assert r.allowed("pcc", "/index.php?x=1")
    assert not r.allowed("pcc", "/fish.html") and not r.allowed("pcc", "/fishheads/x")
    assert r.allowed("pcc", "/Fish.asp")            # yol büyük/küçük harf duyarlı
    assert not r.allowed("pcc", "https://www.ornek.com/umre?utm_source=x")
    assert r.allowed("pcc", "https://www.ornek.com/umre?sayfa=2")


def test_robots_groups_specific_agent_and_merging() -> None:
    text = """# yorum
User-agent: Googlebot
User-agent: Bingbot
Disallow: /gizli/

User-agent: *
Disallow: /

User-agent: googlebot
Disallow: /taslak/
Sitemap: https://www.ornek.com/sitemap.xml
"""
    r = Robots.parse("\ufeff" + text)
    assert r.allowed("googlebot", "/blog") and not r.allowed("googlebot", "/gizli/a")
    assert not r.allowed("googlebot", "/taslak/x")   # aynı adlı gruplar birleşir
    assert not r.allowed("bingbot", "/gizli/a") and r.allowed("bingbot", "/taslak/x")
    assert not r.allowed("pcc", "/blog")              # özel grup yok → '*'
    assert r.sitemaps == ["https://www.ornek.com/sitemap.xml"]
    assert not r.blocks_all("googlebot") and r.blocks_all("pcc")


def test_robots_empty_disallow_and_encoding() -> None:
    assert Robots.parse("User-agent: *\nDisallow:\n").allowed("pcc", "/her-sey")
    r = Robots.parse("User-agent: *\nDisallow: /ümre\n")
    assert not r.allowed("pcc", "/%C3%BCmre-turlari")
    assert not r.allowed("pcc", "/ümre-turlari")


def test_robots_http_status_semantics() -> None:
    assert from_response(404, None).allowed("pcc", "/a")
    assert not from_response(503, None).allowed("pcc", "/a")
    assert not from_response(429, None).allowed("pcc", "/a")
    assert from_response(200, "User-agent: *\nDisallow: /x\n").allowed("pcc", "/y")


# --- sitemap ------------------------------------------------------------------------------------------------
VALID = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"
        xmlns:xhtml="http://www.w3.org/1999/xhtml">
  <url>
    <loc>https://www.ornek.com/</loc>
    <lastmod>2026-09-30</lastmod>
    <xhtml:link rel="alternate" hreflang="ar" href="https://www.ornek.com/ar"/>
  </url>
  <url>
    <loc>https://www.ornek.com/blog/umre-rehberi</loc>
    <lastmod>2026-09-28T10:00:00+03:00</lastmod>
    <image:image><image:loc>https://www.ornek.com/kapak.webp</image:loc></image:image>
  </url>
</urlset>"""


def test_sitemap_valid_urlset_with_images_and_alternates() -> None:
    p = parse_sitemap(VALID, url="https://www.ornek.com/sitemap.xml", now=NOW)
    assert p.strict_ok and p.kind == "urlset" and not p.issues
    assert [e.loc for e in p.entries] == ["https://www.ornek.com/", "https://www.ornek.com/blog/umre-rehberi"]
    assert p.entries[0].alternates == [("ar", "https://www.ornek.com/ar")]
    assert p.entries[1].images == ["https://www.ornek.com/kapak.webp"]
    assert p.entries[1].lastmod == "2026-09-28T10:00:00+03:00"


def test_sitemap_index() -> None:
    data = b"""<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://www.ornek.com/sitemap-1.xml</loc></sitemap>
<sitemap><loc>https://www.ornek.com/sitemap-2.xml.gz</loc><lastmod>2026-09-01</lastmod></sitemap>
</sitemapindex>"""
    p = parse_sitemap(data, url="https://www.ornek.com/sitemap.xml", now=NOW)
    assert p.kind == "index" and p.children == ["https://www.ornek.com/sitemap-1.xml",
                                                "https://www.ornek.com/sitemap-2.xml.gz"]


def test_broken_xml_reports_line_column_and_recovers_all_urls() -> None:
    # ornekseyahat vakası (A1): başlıkta kaçışlanmamış '&' → Google sitemap'i okuyamaz
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for i in range(30):
        lines.append(f"<url><loc>https://www.ornekseyahat.com/blog/yazi-{i}</loc></url>")
    lines.append('<url><loc>https://www.ornekseyahat.com/blog/umre-&-hac</loc></url>')
    lines.append("<url><loc>https://www.ornekseyahat.com/blog/son</loc></url>")
    lines.append("</urlset>")
    p = parse_sitemap("\n".join(lines).encode(), url="https://www.ornekseyahat.com/sitemap.xml", now=NOW)
    assert not p.strict_ok
    err = p.errors[0]
    assert err.line == 33 and err.column is not None and err.column > 40
    assert "XML ayrıştırılamadı" in err.message_tr and "&" in err.message_tr
    assert "umre-&-hac" in (err.excerpt or "")
    assert len(p.entries) == 32  # bozuk satırdan sonrakiler dahil tamamı kurtarıldı
    assert p.entries[-1].loc.endswith("/son")


def test_gzip_bom_cdata_and_leading_whitespace() -> None:
    body = ('\ufeff<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            "<url><loc><![CDATA[https://www.ornek.com/a?x=1&y=2]]></loc></url></urlset>").encode()
    p = parse_sitemap(gzip.compress(body), url="https://www.ornek.com/s.xml.gz", now=NOW)
    assert p.strict_ok and p.entries[0].loc == "https://www.ornek.com/a?x=1&y=2"
    padded = parse_sitemap(b"\n  " + body[3:], url="https://www.ornek.com/s.xml", now=NOW)
    assert not padded.strict_ok and "en başında değil" in padded.errors[0].message_tr
    assert padded.entries[0].loc == "https://www.ornek.com/a?x=1&y=2"


def test_entity_declarations_are_not_expanded() -> None:
    bomb = b"""<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.ornek.com/&lol2;</loc></url></urlset>"""
    p = parse_sitemap(bomb, url="https://www.ornek.com/sitemap.xml", now=NOW)
    assert not p.strict_ok and "DOCTYPE" in p.errors[0].message_tr
    assert "lollol" not in p.entries[0].loc


def test_sitemap_validation_warnings() -> None:
    data = b"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.ornek.com/a</loc><lastmod>2030-01-01</lastmod></url>
<url><loc>https://www.ornek.com/a</loc></url>
<url><loc>/goreli</loc></url>
<url><loc>https://baska.com/b</loc><lastmod>dun</lastmod></url>
</urlset>"""
    p = parse_sitemap(data, url="https://www.ornek.com/sitemap.xml", now=NOW)
    messages = " | ".join(i.message_tr for i in p.issues)
    assert "1 adres geçersiz" in messages and "1 adres birden fazla" in messages
    assert "farklı bir alan adında" in messages and "W3C" in messages and "gelecekte" in messages
    assert [e.loc for e in p.entries] == ["https://www.ornek.com/a", "https://baska.com/b"]


def test_sitemap_limits_and_empty() -> None:
    many = "".join(f"<url><loc>https://www.ornek.com/p{i}</loc></url>" for i in range(50_001))
    p = parse_sitemap(('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + many + "</urlset>").encode(),
                      url="https://www.ornek.com/sitemap.xml", now=NOW)
    assert p.truncated and len(p.entries) == 50_000 and "50.000" in p.errors[0].message_tr
    empty = parse_sitemap(b"", url="https://www.ornek.com/sitemap.xml", now=NOW)
    assert not empty.strict_ok and empty.errors
    wrong_root = parse_sitemap(b"<html><body>404</body></html>", url="https://www.ornek.com/sitemap.xml", now=NOW)
    assert wrong_root.kind == "unknown" and any("Kök etiket" in i.message_tr for i in wrong_root.issues)


# --- paket öz-testi -----------------------------------------------------------------------------------------
def test_crawl_selftest_passes() -> None:
    from pcc.crawl.selftest import run

    result = run()
    assert result["failed"] == [] and result["passed"] == result["total"] == 8
