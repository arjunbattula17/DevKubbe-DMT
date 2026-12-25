# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
# ruff: noqa: E501 — the invented texts and SQL rows read better on one line
"""Fills an empty data folder with an invented portfolio, so you can try DevKubbe or work on the UI without real sites.

    uv run --project core python scripts/demo_data.py C:/src/devkubbe-demo            # English content
    uv run --project core python scripts/demo_data.py C:/src/devkubbe-demo --lang tr  # Turkish content
    scripts/dev-web.ps1 -DataDir C:/src/devkubbe-demo                                 # open it in the browser

Everything is made up: the domains end in `.example` (reserved, never resolves), nothing is downloaded and every
schedule is switched off. The six sites are crawled through a fake in-process server, so findings, tasks and page lists
are produced by the real crawler and rules engine. Small Git repositories are created under `<folder>/repos`.
The README screenshots are taken from this data (`apps/desktop/tests/e2e/readme-shots.mjs`).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2

from pcc.crawl.polite import Budgets
from pcc.crawl.runner import CrawlRun
from pcc.paths import AppPaths
from pcc.services import RuntimeConfig, Services

RNG = random.Random(20260914)  # noqa: S311 — same numbers on every run, not a secret
NOW = datetime.now(UTC).replace(microsecond=0)
TODAY = NOW.date()

# slug, (English name, Turkish name), daily clicks, yearly growth, blog, apps, (English topics, Turkish topics)
SITES: list[dict[str, Any]] = [
    {
        "slug": "northtrail",
        "name": ("Northtrail Outdoors", "Patika Rehberi"),
        "clicks": 1480,
        "growth": 0.55,
        "topics": (
            [
                "Choosing hiking boots",
                "Layering for cold weather",
                "Reading a trail map",
                "First overnight hike",
                "Packing a 40 litre backpack",
                "Water filters compared",
                "Hiking with children",
                "Leave no trace",
            ],
            [
                "Yürüyüş ayakkabısı seçimi",
                "Soğuk havada kat kat giyinme",
                "Patika haritası okuma",
                "İlk çadırlı yürüyüş",
                "40 litrelik çanta hazırlama",
                "Su filtreleri karşılaştırması",
                "Çocukla doğa yürüyüşü",
                "Doğada iz bırakmama",
            ],
        ),
    },
    {
        "slug": "lumenrecipes",
        "name": ("Lumen Recipes", "Lezzet Defteri"),
        "clicks": 960,
        "growth": 0.35,
        "app": 9200,
        "topics": (
            [
                "Overnight sourdough",
                "Lentil soup in 30 minutes",
                "Meal prep for a week",
                "Baking without sugar",
                "Olive oil: which one when",
                "Freezing fresh herbs",
                "Five breakfast ideas",
            ],
            [
                "Gece mayalanan ekmek",
                "30 dakikada mercimek çorbası",
                "Bir haftalık yemek hazırlığı",
                "Şekersiz tarifler",
                "Hangi yemeğe hangi zeytinyağı",
                "Taze otları dondurma",
                "Beş kahvaltı fikri",
            ],
        ),
    },
    {
        "slug": "quietdesk",
        "name": ("Quiet Desk", "Sakin Masa"),
        "clicks": 540,
        "growth": 0.8,
        "app": 4100,
        "topics": (
            [
                "Planning a calm week",
                "Inbox zero, realistically",
                "Focus timers explained",
                "Notes that you find again",
                "Working across time zones",
                "Meeting-free Wednesdays",
            ],
            [
                "Sakin bir hafta planlama",
                "Gelen kutusunu boşaltmak",
                "Odak zamanlayıcıları",
                "Kaybolmayan notlar",
                "Farklı saat dilimlerinde çalışma",
                "Toplantısız çarşamba",
            ],
        ),
    },
    {
        "slug": "littleatlas",
        "name": ("Little Atlas", "Küçük Atlas"),
        "clicks": 390,
        "growth": -0.18,
        "app": 1700,
        "topics": (
            [
                "Train trips with toddlers",
                "Rainy day museums",
                "Packing list for families",
                "Picnic spots by the sea",
                "Reading maps with kids",
            ],
            [
                "Küçük çocukla tren yolculuğu",
                "Yağmurlu gün müzeleri",
                "Aileler için bavul listesi",
                "Deniz kenarında piknik",
                "Çocuklarla harita okuma",
            ],
        ),
    },
    {
        "slug": "cedarandclay",
        "name": ("Cedar & Clay", "Toprak Atölye"),
        "clicks": 210,
        "growth": 0.22,
        "topics": (
            ["Caring for stoneware", "How a glaze is made", "Choosing a teapot", "Our autumn firing"],
            ["Seramik bakımı", "Sır nasıl hazırlanır", "Çaydanlık seçimi", "Sonbahar fırınımız"],
        ),
    },
    {
        "slug": "harbourdental",
        "name": ("Harbour Dental", "Liman Diş Kliniği"),
        "clicks": 64,
        "growth": 0.05,
        "topics": (
            ["First visit: what to expect", "Brushing with braces", "When a filling is enough"],
            ["İlk muayenede neler olur", "Diş teliyle fırçalama", "Dolgu ne zaman yeterli"],
        ),
    },
]
LANG = 0


def tx(en: str, tr: str) -> str:
    return tr if LANG else en


def ts(**ago: float) -> str:
    return (NOW - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def day(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def slugify(title: str) -> str:
    table = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return "-".join("".join(c if c.isalnum() else " " for c in title.translate(table).lower()).split())


# --- fake sites -------------------------------------------------------------------------------------------------
class FakeSite:
    """One invented site: address → (status, type, body). Some pages have deliberate, typical mistakes."""

    def __init__(self, site: dict[str, Any], release: int) -> None:
        self.base = f"https://www.{site['slug']}.example"
        self.pages: dict[str, tuple[int, str, str]] = {}
        name = site["name"][LANG]
        posts = [(slugify(t), t) for t in site["topics"][LANG]]
        nav = "".join(f'<a href="/blog/{s}">{t}</a> ' for s, t in posts)
        k = SITES.index(site)  # every site gets its own mix of mistakes
        self.add(
            "/",
            f"{name} | {tx('Guides and tools', 'Rehberler ve araçlar')}",
            tx("Guides, tools and stories.", "Rehberler, araçlar ve hikâyeler.") * 12,
            nav=nav,
        )
        for path, title in (("/about", tx("About us", "Hakkımızda")), ("/contact", tx("Contact", "İletişim"))):
            self.add(
                path,
                f"{title} | {name}" if k % 3 else title,
                tx("We answer within one working day. ", "Bir iş günü içinde yanıtlarız. ") * 9,
                nav=nav,
                description=k % 2 == 0,
                canonical=k != 3,
            )
        for i, (slug, title) in enumerate(posts, start=k):
            body = tx("Practical advice, tested by our own team. ", "Ekibimizin denediği uygulanabilir öneriler. ") * (
                70 if i % 4 else 8
            )
            if release and i == k + 1:
                body += tx("Updated for the new season.", "Yeni sezon için güncellendi.")
            self.add(
                f"/blog/{slug}",
                title if i % 3 else f"{title} – {title} – {name} – {name}",
                body,
                nav=nav,
                description=i % 5 != 2,
                h1=2 if i % 6 == 4 else 1,
                alt=i % 4 != 3,
                canonical=i % 7 != 5,
            )
        self.pages["/old-offer"] = (301, "text/html", "/about")
        self.pages["/sale"] = (404 if release else 200, "text/html; charset=utf-8", "<h1>Sale</h1>")
        urls = "".join(f"<url><loc>{self.base}{p}</loc></url>" for p in self.pages)
        self.pages["/sitemap.xml"] = (
            200,
            "application/xml",
            f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
        )
        self.pages["/robots.txt"] = (200, "text/plain", f"User-agent: *\nAllow: /\nSitemap: {self.base}/sitemap.xml\n")

    def add(
        self,
        path: str,
        title: str,
        body: str,
        *,
        nav: str,
        description: bool = True,
        h1: int = 1,
        alt: bool = True,
        canonical: bool = True,
    ) -> None:
        meta = f'<meta name="description" content="{title}: {body[:110]}">' if description else ""
        link = f'<link rel="canonical" href="{self.base}{path}">' if canonical else ""
        img = f'<img src="/img/{abs(hash(path)) % 90}.webp"' + (f' alt="{title}">' if alt else ">")
        heads = f"<h1>{title}</h1>" * h1
        html = (
            f'<!doctype html><html lang="{tx("en", "tr")}"><head><title>{title}</title>{meta}{link}'
            '<meta name="viewport" content="width=device-width, initial-scale=1"></head><body>'
            f"<header><nav>{nav}</nav></header><main><article>{heads}<p>{body}</p>{img}</article></main></body></html>"
        )
        self.pages[path] = (200, "text/html; charset=utf-8", html)

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        status, kind, body = self.pages.get(request.url.path, (404, "text/html", "not found"))
        if status == 301:
            return httpx2.Response(301, headers={"location": self.base + body})
        return httpx2.Response(status, headers={"content-type": kind}, content=body.encode())


def crawl(svc: Services, project_id: int, site: dict[str, Any], release: int) -> None:
    fake = FakeSite(site, release)
    run = CrawlRun(
        svc,
        kind="full",
        project_ids=[project_id],
        reason_tr=tx("Demo data", "Örnek veri"),
        client=httpx2.Client(transport=httpx2.MockTransport(fake.handler)),
        trusted_hosts=frozenset({fake.base.removeprefix("https://")}),
    )
    run.budgets = Budgets(concurrency=2, min_interval_ms=0)  # no network: the fake server answers in memory
    run.run()


# --- Git repositories: blog posts, calendar, pending pushes --------------------------------------------------------
def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=demo@example.com",
            "-c",
            "core.autocrlf=false",
            *args,
        ],
        check=True,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return done.stdout.strip()


# One human task per site: days until due, English title and step, Turkish title and step.
USER_TASKS = [
    (
        0,
        "Choose one of the three logo drafts",
        "Open the drafts, pick one and tell the designer.",
        "Üç logo taslağından birini seç",
        "Taslakları aç, birini seç ve tasarımcıya haber ver.",
    ),
    (
        -1,
        "Renew the photo licence",
        "Open the licence page and confirm the yearly renewal.",
        "Fotoğraf lisansını yenile",
        "Lisans sayfasını açıp yıllık yenilemeyi onayla.",
    ),
    (
        0,
        "Decide on the price of the yearly plan",
        "Compare the three options in the note and choose one.",
        "Yıllık planın fiyatına karar ver",
        "Nottaki üç seçeneği karşılaştırıp birini seç.",
    ),
    (
        2,
        "Send the new privacy text to the lawyer",
        "Attach the draft and ask for a reply by Friday.",
        "Yeni gizlilik metnini avukata gönder",
        "Taslağı ekleyip cuma gününe kadar yanıt iste.",
    ),
    (
        5,
        "Photograph the autumn collection",
        "Ten products on a white background are enough.",
        "Sonbahar koleksiyonunu fotoğrafla",
        "Beyaz zeminde on ürün yeterli.",
    ),
    (
        8,
        "Confirm the holiday opening hours",
        "Tell the team which days the clinic is closed.",
        "Tatil günlerindeki çalışma saatlerini onayla",
        "Kliniğin kapalı olduğu günleri ekibe bildir.",
    ),
]
COUNTRIES = {
    "usa": 0.29,
    "gbr": 0.16,
    "deu": 0.09,
    "can": 0.08,
    "aus": 0.07,
    "tur": 0.07,
    "nld": 0.05,
    "fra": 0.05,
    "ind": 0.04,
    "bra": 0.04,
    "jpn": 0.03,
    "zaf": 0.03,
}


def calendar(site: dict[str, Any], index: int) -> list[dict[str, Any]]:
    name = site["name"][LANG]
    first, second = site["topics"][LANG][:2]
    pool = [
        (
            "olcum",
            0,
            "yok",
            tx(f"Measure clicks after the new title: {first}", f"Yeni başlığın tık etkisini ölç: {first}"),
            tx(
                "Compare 28 days before and after in Search Console.",
                "Search Console'da 28 gün öncesi ve sonrası karşılaştırılır.",
            ),
        ),
        (
            "kontrol",
            0,
            "kontrol",
            tx("Check the menu on phones after the redesign", "Yeni tasarımdan sonra telefonda menüyü kontrol et"),
            tx("Six screen sizes, dark and light.", "Altı ekran ölçüsü, koyu ve açık tema."),
        ),
        (
            "uygulama",
            1,
            "kod",
            tx(f"Update the prices in “{second}”", f"“{second}” yazısındaki fiyatları güncelle"),
            tx(
                "The supplier changes its list on the first of the month.",
                "Tedarikçi listesini ayın ilk günü değiştiriyor.",
            ),
        ),
        (
            "kontrol",
            4,
            "kontrol",
            tx("Confirm the old campaign page redirects", "Eski kampanya sayfasının yönlendiğini doğrula"),
            tx("Should answer 301 to the new page.", "Yeni sayfaya 301 ile gitmeli."),
        ),
        (
            "olcum",
            9,
            "yok",
            tx(f"{name}: page speed after image compression", f"{name}: görsel sıkıştırma sonrası sayfa hızı"),
            tx("LCP on the three busiest pages.", "En çok ziyaret edilen üç sayfada LCP."),
        ),
        (
            "uygulama",
            16,
            "kod",
            tx("Add the FAQ block to the contact page", "İletişim sayfasına soru-cevap bölümü ekle"),
            tx("Questions collected from the inbox.", "Sorular gelen mesajlardan toplandı."),
        ),
    ]
    wait, title_en, step_en, title_tr, step_tr = USER_TASKS[index]
    due = (TODAY + timedelta(days=wait)).isoformat()
    items = [
        {
            "id": f"{due}-demo-user",
            "baslik": tx(title_en, title_tr),
            "aciklama": tx("Only a person can decide this.", "Buna yalnız bir insan karar verebilir."),
            "tur": "hatirlatma",
            "tarih": due,
            "durum": "bekliyor",
            "eklendi": day(12),
            "kapandi": None,
            "sonuc": None,
            "claude": "yok",
            "kullanici_adimi": tx(step_en, step_tr),
        }
    ]
    for n, (kind, after, mode, title, text) in enumerate(pool):
        if (n + index) % 3 == 2:
            continue
        due = (TODAY + timedelta(days=after + (index if after > 1 else 0))).isoformat()
        item = {
            "id": f"{due}-demo-{n}",
            "baslik": title,
            "aciklama": text,
            "tur": kind,
            "tarih": due,
            "durum": "bekliyor",
            "eklendi": day(20),
            "kapandi": None,
            "sonuc": None,
            "claude": mode,
        }
        items.append(item)
    return items


def make_repo(root: Path, site: dict[str, Any], index: int) -> Path:
    repo, remote = root / site["slug"], root / ".remotes" / f"{site['slug']}.git"
    (repo / "blogs").mkdir(parents=True)
    (repo / ".claude").mkdir()
    (repo / "public" / "covers").mkdir(parents=True)
    topics = site["topics"][LANG]
    for i, title in enumerate(topics):
        slug, draft = slugify(title), i >= len(topics) - 1 - index % 2
        cover = f"/covers/{slug}.webp"
        (repo / "public" / "covers" / f"{slug}.webp").write_bytes(b"RIFF\x1a\x00\x00\x00WEBPVP8L")
        links = "\n\n".join(f"[{t}](/blog/{slugify(t)})" for t in topics[:3] if t != title)
        text = tx("Practical advice, tested by our own team. ", "Ekibimizin denediği uygulanabilir öneriler. ") * 60
        (repo / "blogs" / f"{slug}.md").write_text(
            f'---\ntitle: "{title}"\nslug: {slug}\npublished: {"false" if draft else "true"}\ndate: {day(12 * i + 3)}\n'
            f'image: {cover}\ndescription: "{title}: {text[:90]}"\n---\n\n## {title}\n\n{text}\n\n{links}\n',
            encoding="utf-8",
            newline="\n",
        )
    doc = {"surum": 1, "proje": site["slug"], "isler": calendar(site, index)}
    (repo / ".claude" / "takvim.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (repo / "README.md").write_text(f"# {site['name'][LANG]}\n", encoding="utf-8", newline="\n")
    remote.mkdir(parents=True)
    git(remote, "init", "-q", "--bare", "-b", "main")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", tx("Site content", "Site içeriği"))
    git(repo, "remote", "add", "origin", remote.as_posix())
    git(repo, "push", "-q", "-u", "origin", "main")
    for n in range((index * 2) % 5):  # commits waiting for a push
        with (repo / "README.md").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"\n- {topics[n % len(topics)]}\n")
        git(
            repo,
            "commit",
            "-q",
            "-am",
            tx(f"Improve “{topics[n % len(topics)]}”", f"“{topics[n % len(topics)]}” iyileştirildi"),
        )
    if index == 1:
        (repo / "notes.md").write_text("draft\n", encoding="utf-8")
    return repo


# --- measured data -------------------------------------------------------------------------------------------------
def traffic(c: Any, pid: int, site: dict[str, Any]) -> None:
    prop, bing = f"sc-domain:{site['slug']}.example", f"https://www.{site['slug']}.example/"
    for engine, name in (("google", prop), ("bing", bing)):
        c.execute(
            "INSERT INTO engine_sites(engine, site, project_id, last_sync_at) VALUES (?, ?, ?, ?)",
            (engine, name, pid, ts(minutes=40)),
        )
    phase = RNG.random() * 6
    for ago in range(2, 480):
        when = date.fromisoformat(day(ago))
        trend = 1 + site["growth"] * (1 - ago / 480) - site["growth"] / 2
        season = 1 + 0.10 * math.sin(ago / 23 + phase)
        week = 0.80 if when.weekday() >= 5 else 1.05
        clicks = max(0, round(site["clicks"] * trend * season * week * RNG.uniform(0.92, 1.08)))
        imps = round(clicks * RNG.uniform(27, 32)) + 40
        pos = 11.5 - 3 * (1 - ago / 480) + RNG.uniform(-0.3, 0.3)
        stamp = ts(days=max(0, ago - 2))
        c.execute(
            "INSERT INTO gsc_site_totals(project_id, property, date, clicks, impressions, ctr, position, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, prop, day(ago), clicks, imps, clicks / imps, pos, stamp, stamp),
        )
        c.execute(
            "INSERT INTO engine_traffic_daily(project_id, engine, site, date, clicks, impressions, fetched_at)"
            " VALUES (?, 'bing', ?, ?, ?, ?, ?)",
            (pid, bing, day(ago), clicks // 14, imps // 18, stamp),
        )
        if ago < 95:
            for value, share in COUNTRIES.items():
                part = round(clicks * share * RNG.uniform(0.85, 1.15))
                c.execute(
                    "INSERT INTO gsc_dim_daily(project_id, property, dimension, date, value, clicks, impressions, ctr,"
                    " position, created_at, updated_at) VALUES (?, ?, 'country', ?, ?, ?, ?, ?, ?, ?, ?)",
                    (pid, prop, day(ago), value, part, part * 29 + 3, part / (part * 29 + 3), pos, stamp, stamp),
                )


def index_status(c: Any, pid: int, site: dict[str, Any], urls: list[str]) -> None:
    prop, host = f"sc-domain:{site['slug']}.example", f"https://www.{site['slug']}.example"
    c.execute(
        "INSERT INTO engine_sitemaps(project_id, engine, path, type, last_submitted, last_downloaded, url_count,"
        " fetched_at) VALUES (?, 'google', ?, 'sitemap', ?, ?, ?, ?)",
        (pid, f"{host}/sitemap.xml", ts(days=40), ts(hours=9), len(urls), ts(minutes=40)),
    )
    out = 0
    for i, url in enumerate(urls):
        ok = i % 6 != 4
        out += not ok
        c.execute(
            "INSERT INTO url_inspection_latest(project_id, url, property, source, inspected_at, verdict,"
            " coverage_state, last_crawl_time, indexed_at) VALUES (?, ?, ?, 'pcc', ?, ?, ?, ?, ?)",
            (
                pid,
                url,
                prop,
                ts(hours=5 + i),
                "PASS" if ok else "NEUTRAL",
                "Submitted and indexed" if ok else "Crawled - currently not indexed",
                ts(days=1 + i % 9),
                ts(days=i % 20) if ok else None,
            ),
        )
    for ago in range(60, -1, -1):
        total = len(urls) - (ago // 20)
        c.execute(
            "INSERT INTO gsc_index_history(project_id, date, indexed, inspected, total, recorded_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (pid, day(ago), max(1, total - out - ago // 15), total, total, ts(days=ago)),
        )
    reasons = [
        ("crawled_not_indexed", "Tarandı - şu anda dizine eklenmiş değil", "Google sistemleri", out, "acik"),
        ("not_found_404", "Bulunamadı (404)", "Web sitesi", 1, "acik"),
        ("redirect_page", "Yönlendirmeli sayfa", "Web sitesi", 1, "beklenen"),
    ]
    for key, text, source, count, state in reasons:
        rid = c.execute(
            "INSERT INTO gsc_index_reasons(project_id, property, reason_key, reason_tr, source, page_count,"
            " report_date, read_at, pcc_state, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, prop, key, text, source, count, day(3), ts(hours=6), state, ts(days=9), ts(hours=6)),
        ).lastrowid
        sample = {
            "crawled_not_indexed": [u for i, u in enumerate(urls) if i % 6 == 4],
            "not_found_404": [f"{host}/sale"],
            "redirect_page": [f"{host}/old-offer"],
        }[key]
        for url in sample[:5]:
            c.execute(
                "INSERT INTO gsc_index_reason_urls(reason_id, url, last_crawled, first_seen, last_seen)"
                " VALUES (?, ?, ?, ?, ?)",
                (rid, url, day(6), ts(days=9), ts(hours=6)),
            )


REVIEWS = [
    (
        5,
        "Exactly what I needed",
        "Simple, fast and it works offline.",
        "Tam aradığım uygulama",
        "Sade, hızlı ve internetsiz çalışıyor.",
    ),
    (
        2,
        "Sync stopped after the update",
        "My lists no longer appear on the tablet.",
        "Güncellemeden sonra eşitleme durdu",
        "Listelerim tablette artık görünmüyor.",
    ),
    (
        4,
        "Very good, one wish",
        "Please add a home-screen widget.",
        "Çok iyi, bir isteğim var",
        "Ana ekran aracı da eklenirse harika olur.",
    ),
    (5, "Great support", "I got an answer on the same day.", "Destek çok iyi", "Aynı gün yanıt aldım."),
    (3, "Good but heavy", "Uses more battery than before.", "Güzel ama ağır", "Eskisinden fazla pil harcıyor."),
]


def apps(c: Any, pid: int, site: dict[str, Any], index: int, accounts: dict[str, int]) -> None:
    for platform in ("android", "ios"):
        name, base = site["name"][LANG], site["app"] * (1.0 if platform == "android" else 0.45)
        store = f"example.{site['slug']}.app" if platform == "android" else str(9000000100 + index)
        lid = c.execute(
            "INSERT INTO app_store_listings(project_id, platform, store_id, label, account_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (pid, platform, store, name, accounts[platform], ts(days=300)),
        ).lastrowid
        c.execute(
            "INSERT INTO app_store_snapshots(listing_id, checked_at, source, published, name, version, last_updated,"
            " rating, rating_count) VALUES (?, ?, 'public', 1, ?, ?, ?, ?, ?)",
            (lid, ts(hours=3), name, f"3.{index}.2", day(11 + index), 4.7 - index * 0.2, int(base / 11)),
        )
        for ago in range(2, 360):
            grow = 1 + 0.7 * (1 - ago / 360)
            value = round(base / 320 * grow * RNG.uniform(0.75, 1.25))
            c.execute(
                "INSERT INTO app_store_metrics VALUES (?, ?, 'installs', ?, 'demo', ?)",
                (lid, day(ago), value, ts(hours=3)),
            )
            if platform == "android" and ago < 40:
                for metric, v in (
                    ("active_devices", round(base * 0.31 * grow)),
                    ("user_crash_rate", 0.013 if index == 2 else 0.004),
                    ("user_anr_rate", 0.0018),
                ):
                    c.execute(
                        "INSERT INTO app_store_metrics VALUES (?, ?, ?, ?, 'demo', ?)",
                        (lid, day(ago), metric, v, ts(hours=3)),
                    )
        states = (
            [("completed", 11), ("inProgress", 1)]
            if platform == "android"
            else [("READY_FOR_SALE", 11), ("REJECTED" if index == 3 else "IN_REVIEW", 1)]
        )
        for n, (state, ago) in enumerate(states):
            kind, track = ("track", "production" if n == 0 else "beta") if platform == "android" else ("version", "IOS")
            rid = c.execute(
                "INSERT INTO app_store_releases(listing_id, kind, external_key, track, version, state, state_at,"
                " first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    lid,
                    kind,
                    f"{track}-{n}",
                    track,
                    f"3.{index}.{2 + n}",
                    state,
                    ts(days=ago),
                    ts(days=ago + 2),
                    ts(hours=3),
                ),
            ).lastrowid
            c.execute(
                "INSERT INTO app_store_release_events(release_id, listing_id, at, from_state, to_state)"
                " VALUES (?, ?, ?, NULL, ?)",
                (rid, lid, ts(days=ago, hours=index), state),
            )
        for n, (rating, title, body, title_tr, body_tr) in enumerate(REVIEWS):
            if (n + index + (platform == "ios")) % 2:
                continue
            c.execute(
                "INSERT INTO app_store_reviews(listing_id, review_id, rating, title, body, author, territory, app_version,"
                " created_at, reply_body, reply_at, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    lid,
                    f"r{n}",
                    rating,
                    tx(title, title_tr),
                    tx(body, body_tr),
                    None,
                    None,
                    f"3.{index}.2",
                    ts(days=1 + n, hours=index),
                    tx("Thank you!", "Teşekkür ederiz!") if rating == 5 else None,
                    ts(days=n) if rating == 5 else None,
                    ts(days=1 + n),
                    ts(hours=3),
                ),
            )
        for section in ("status", "reviews", "installs", "vitals" if platform == "android" else "analytics"):
            c.execute(
                "INSERT INTO app_store_sync_state(listing_id, section, last_attempt_at, last_ok_at) VALUES (?, ?, ?, ?)",
                (lid, section, ts(hours=3), ts(hours=3)),
            )


def deployments(c: Any, server: int, pid: int, site: dict[str, Any], index: int, live: str) -> None:
    app = c.execute(
        "INSERT INTO coolify_apps(server_id, uuid, name, fqdn, git_repository, git_branch, status, project_id,"
        " match_reason, first_seen_at, last_seen_at, link_mode) VALUES (?, ?, ?, ?, ?, 'main', ?, ?, 'domain', ?, ?,"
        " 'manual')",
        (
            server,
            f"demo{index}",
            site["slug"],
            f"https://www.{site['slug']}.example",
            f"demo/{site['slug']}",
            "running:healthy",
            pid,
            ts(days=200),
            ts(minutes=2),
        ),
    ).lastrowid
    for n in range(3):
        ago = n * 31 + index * 5 + 2
        status = "failed" if (index, n) == (3, 0) else "finished"
        c.execute(
            "INSERT INTO coolify_deployments(app_id, deployment_uuid, status, commit_sha, commit_message, created_at,"
            " finished_at, first_seen_at, updated_at, notified_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                app,
                f"d{index}-{n}",
                status,
                live if n == 0 else f"{RNG.getrandbits(160):040x}",
                site["topics"][LANG][n],
                ts(hours=ago),
                ts(hours=ago, minutes=-2),
                ts(hours=ago),
                ts(hours=ago, minutes=-2),
                status,
            ),
        )


def health(c: Any, pid: int, site: dict[str, Any], index: int) -> None:
    host = f"www.{site['slug']}.example"
    for i in range(288):
        c.execute(
            "INSERT INTO uptime_checks(project_id, checked_at, url, status, ok, elapsed_ms) VALUES (?, ?, ?, 200, 1, ?)",
            (pid, ts(minutes=5 * i + 1), f"https://{host}/", 180 + index * 25 + RNG.randint(0, 60)),
        )
    c.execute(
        "INSERT OR REPLACE INTO tls_status(project_id, host, checked_at, not_after, issuer) VALUES (?, ?, ?, ?, ?)",
        (
            pid,
            host,
            ts(hours=4),
            (NOW + timedelta(days=9 if index == 4 else 60 + index)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "Example CA",
        ),
    )


MESSAGES = [
    (
        "iletisim",
        "Alex Morgan",
        "Workshop in spring?",
        "Hello, do you plan another beginners' workshop in April?",
        "Elif Yılmaz",
        "Baharda atölye var mı?",
        "Merhaba, nisan ayında yeni başlayanlar için atölye olacak mı?",
    ),
    (
        "talep",
        "Sam Rivera",
        "Quote for 40 mugs",
        "We would like 40 mugs with our logo. What would the price be?",
        "Can Demir",
        "40 kupa için fiyat",
        "Logomuzla 40 kupa yaptırmak istiyoruz, fiyat alabilir miyim?",
    ),
    (
        "iletisim",
        "Robin Lee",
        "Thank you",
        "The packing list saved our holiday!",
        "Deniz Kaya",
        "Teşekkürler",
        "Bavul listeniz tatilimizi kurtardı!",
    ),
]


def inbox(svc: Services, pids: list[int]) -> None:
    svc.credentials.put("inbox:demo", "inbox", "demo-only")
    with svc.db.tx() as c:
        for n, m in enumerate(MESSAGES):
            pid = pids[(4, 4, 3)[n]]
            c.execute(
                "INSERT OR IGNORE INTO inbox_sources(project_id, endpoint_url, credential_label, last_ok_at, created_at,"
                " updated_at) VALUES (?, 'https://www.site.example/api/devkubbe/inbox', 'inbox:demo', ?, ?, ?)",
                (pid, ts(minutes=6), ts(days=30), ts(minutes=6)),
            )
            c.execute(
                "INSERT INTO inbox_messages(project_id, remote_id, kind, form, name, email, subject, body, page, received_at,"
                " fetched_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '/contact', ?, ?, ?)",
                (
                    pid,
                    f"m{n}",
                    m[0],
                    tx("Contact form", "İletişim formu"),
                    tx(m[1], m[4]),
                    f"visitor{n}@example.com",
                    tx(m[2], m[5]),
                    tx(m[3], m[6]),
                    ts(hours=2 + 9 * n),
                    ts(minutes=6),
                    "yeni" if n < 2 else "yanitlandi",
                ),
            )


def main() -> int:
    global LANG
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="new or empty data folder")
    ap.add_argument("--lang", choices=("en", "tr"), default="en")
    args = ap.parse_args()
    LANG = int(args.lang == "tr")
    root: Path = args.folder.resolve()
    if root.exists() and any(root.iterdir()):
        print(f"ERROR: the folder is not empty: {root}")
        return 1
    paths = AppPaths(root)
    paths.ensure()
    svc = Services(paths, RuntimeConfig(boot_id="demo00000001", token="demo", dev=True, port=0))  # noqa: S106
    svc.init_storage()
    svc.settings.update({"app.language": args.lang})
    pids = []
    for site in SITES:
        p = svc.projects.create(
            {
                "name": site["name"][LANG],
                "slug": site["slug"],
                "server_ref": "demo-server",
                "primary_domain": f"www.{site['slug']}.example",
                "connections": [{"kind": "gsc", "config": {"property": f"sc-domain:{site['slug']}.example"}}],
            }
        )
        pids.append(int(p["id"]))
    svc.strategies.quick_setup()
    svc.credentials.put("coolify:demo", "coolify", "demo-only")
    with svc.db.tx() as c:
        accounts = {
            platform: c.execute(
                "INSERT INTO app_store_accounts(platform, label, credential_label, last_test_at,"
                " last_test_ok, created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
                (
                    platform,
                    tx("Demo account", "Örnek hesap"),
                    f"appstore:demo-{platform}",
                    ts(hours=3),
                    ts(days=300),
                    ts(hours=3),
                ),
            ).lastrowid
            for platform in ("android", "ios")
        }
        server = c.execute(
            "INSERT INTO coolify_servers(name, base_url, credential_label, version, last_ok_at, synced_once,"
            " created_at, updated_at) VALUES (?, 'https://deploy.example', 'coolify:demo', '4', ?, 1, ?, ?)",
            (tx("Demo server", "Örnek sunucu"), ts(minutes=2), ts(days=200), ts(minutes=2)),
        ).lastrowid
    for index, (pid, site) in enumerate(zip(pids, SITES, strict=True)):
        print(f"  {site['name'][LANG]}")
        crawl(svc, pid, site, 0)
        crawl(svc, pid, site, 1)
        svc.findings.run_project(pid)
        repo = make_repo(root / "repos", site, index)
        live = git(repo, "rev-parse", "origin/main")
        urls = [
            r["url"]
            for r in svc.db.query("SELECT url FROM pages WHERE project_id=? AND in_sitemap=1 ORDER BY id", (pid,))
        ]
        with svc.db.tx() as c:
            c.execute("UPDATE projects SET local_repo_path=? WHERE id=?", (str(repo), pid))
            traffic(c, pid, site)
            index_status(c, pid, site, urls)
            health(c, pid, site, index)
            deployments(c, server, pid, site, index, live)
            if "app" in site:
                apps(c, pid, site, index, accounts)
    inbox(svc, pids)
    svc.agenda.sync_all()
    svc.blog.scan_all()
    svc.scheduler.ensure_defaults()
    with svc.db.tx() as c:  # the demo must never send a request
        c.execute("UPDATE schedules SET enabled=0")
        c.execute("DELETE FROM jobs WHERE status='queued'")
    svc.db.close_all()
    print(f"Demo data is ready: {root}\nOpen it:  scripts/dev-web.ps1 -DataDir {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
