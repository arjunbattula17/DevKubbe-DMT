# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80: blog biçimini DevKubbe'nin tanımadığı (`crawl_only`) sitelerde yazının kaynak dosyasını depoda bulur.

Bu siteler yazılarını yine dosyada tutabilir: statik HTML (`blog/<kısa-ad>.html`, ornekkurye), Markdown
(`content/articles/<kısa-ad>.md`, ornekziyaret) ya da birçok yazının ortak TS dosyası (`src/content/articles/*.ts`,
ornekrehber / ornek360). Yazı gerçekten veritabanındaysa (ornekgezi'nin Türkçe yazıları) dosya bulunmaz ve sayfa aday
olmaz.

Eşleme sırası: (1) dosya adı yazının kısa adı (ya da `<kısa-ad>/index.*`) ve tek dosya; (2) Markdown ön bilgisindeki
`slug:` satırı ya da veri dosyasındaki kayıt (`slug: 'x'`); (3) içerikte kısa adın tırnaklı geçtiği tek dosya. Birden
çok dosya eşleşirse belirsizdir, yazı atlanır — tahminle dosya seçilmez.

Faz 81 — çok dilli siteler: aynı kısa ad her dilin kendi dosyasındadır (ornekgezi:
`src/lib/semrush/articles-ar/ar-<ad>.md`, `articles-en/en-<ad>.md`; adres `/blog/<ad>` Arapça, `/en/blog/<ad>`
İngilizce). Sayfanın dili adres önekinden, dosyanın dili klasör/dosya adındaki dil işaretinden (`articles-en`, `en/`,
`x.en.md`) okunur; başka dilin dosyası seçilmez. Öneksiz adres (varsayılan dil) sitede önek olarak kullanılan
dillerin dosyasıyla eşlenmez.
"""

from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

EXTS = {".md", ".mdx", ".html", ".htm", ".ts", ".tsx", ".js", ".jsx", ".json", ".yaml", ".yml"}
SKIP_DIRS = {"node_modules", ".git", ".next", "dist", "build", "out", "coverage", "docs", ".claude",
             "scratch", "graphify-out", "__tests__", "tests", "test", ".turbo", ".vercel", ".cache", "admin",
             # Plan, rapor, taslak ve araç klasörleri yazının kaynağı değildir (ör. `plans/editoryal-kayit/*.md`).
             "plans", "plan", "reports", "rapor", "raporlar", "notes", "notlar", "taslak", "taslaklar", "drafts",
             "backup", "backups", "yedek", "archive", "arsiv", "tmp", "temp", "scripts", "tools", "seed", "fixtures"}
# Yalnız depo kökünde atlanır: kökteki `semrush/` araştırma verisidir, yazılar ise `src/lib/semrush/`'tedir.
ROOT_SKIP_DIRS = {"semrush"}
DATA_EXTS = {".ts", ".tsx", ".js", ".jsx", ".json", ".yaml", ".yml"}
MAX_FILES = 20_000
MAX_BYTES = 3_000_000
CACHE_SECONDS = 600

_cache: dict[str, tuple[float, list[Path]]] = {}
_lock = threading.Lock()


def _files(repo: Path) -> list[Path]:
    key = str(repo.resolve())
    with _lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
    out: list[Path] = []
    for root, dirs, names in os.walk(repo):
        top = Path(root) == repo
        # Arşiv klasörleri (`articles-archive/`: birleştirilip yönlendirilen yazıları) kaynak değildir.
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")
                   and not (top and d in ROOT_SKIP_DIRS) and "archive" not in d.lower()]
        for n in names:
            p = Path(root) / n
            if p.suffix.lower() in EXTS:
                out.append(p)
                if len(out) >= MAX_FILES:
                    break
        if len(out) >= MAX_FILES:
            break
    with _lock:
        _cache[key] = (time.monotonic(), out)
    return out


def clear_cache() -> None:
    with _lock:
        _cache.clear()


BODY_EXTS = {".md", ".mdx", ".html", ".htm"}
# Aynı adlı birden çok dosyada yazının kaynağını gösteren klasör adları (ör. bir sitede yazı
# `src/data/blog-content/` altında, aynı adlı görsel istemi `seoicerik/gorsel-promptlari/` altında).
CONTENT_HINTS = ("content", "blog", "posts", "articles", "makale", "yazilar")


# Adreste dil öneki sayılan kodlar (`/en/blog/x`). Liste bilinçli olarak dardır: `/ai/…`, `/uk/…` gibi iki harfli
# başka klasörler dil sanılmasın.
LOCALES = frozenset({"ar", "en", "tr", "de", "fr", "ru", "es", "it", "nl", "fa", "ur", "id", "ms", "az", "pt", "ja",
                     "zh", "ko", "bs", "sq", "uz", "kk", "ky", "tk", "ka", "pl", "sv", "hi", "bn"})
_TAG = re.compile(r"(?:^|[-_.])([a-z]{2})$")


def url_locale(key: str) -> str | None:
    """Sayfa adresinin dil öneki (`/en/blog/x` → en); öneksiz adres None (sitenin varsayılan dili)."""
    parts = [x for x in key.split("/") if x]
    return parts[0].lower() if len(parts) >= 3 and parts[0].lower() in LOCALES else None


def path_locale(rel: str | Path) -> str | None:
    """Dosya yolundaki dil işareti: klasör (`en`, `articles-en`, `posts_ar`) ya da dosya adı sonu (`x.en.md`)."""
    parts = Path(rel).parts
    for name in [*parts[:-1], Path(parts[-1]).stem if parts else ""]:
        m = _TAG.search(name.lower())
        if m and m.group(1) in LOCALES:
            return m.group(1)
    return None


def _for_locale(hits: list[Path], repo: Path, locale: str | None, prefixed: frozenset[str]) -> list[Path]:
    """Sayfanın diline uymayan dosyaları atar. Yazının dil kopyaları ayrı dosyalardaysa (en az biri dil işaretli) dil
    işaretsiz dosya (yazı listesi, manifest) kaynak sayılmaz — o dilin dosyası yoksa sonuç boştur. Dil bilgisi yoksa
    (tek dilli site) liste aynen döner."""
    if locale is None and not prefixed:
        return hits
    tags = {h: path_locale(h.relative_to(repo)) for h in hits}
    if any(tags.values()):
        return [h for h in hits if tags[h] is not None and (tags[h] == locale if locale else tags[h] not in prefixed)]
    return hits


def _pick(hits: list[Path], repo: Path, locale: str | None = None,
          prefixed: frozenset[str] = frozenset()) -> Path | None:
    """Tek aday varsa o; birden çoksa yalnız biri içerik klasöründeyse o; yoksa belirsiz (None). Çok dilli sitede önce
    sayfanın diline göre süzülür."""
    hits = _for_locale(hits, repo, locale, prefixed)
    if len(hits) == 1:
        return hits[0]
    preferred = [h for h in hits
                 if any(hint in part.lower() for part in h.relative_to(repo).parts[:-1] for hint in CONTENT_HINTS)]
    return preferred[0] if len(preferred) == 1 else None


def find_by_name(repo: Path | None, slugs: list[str]) -> dict[str, str]:
    """Kısa adla aynı adlı tek gövde dosyası (Markdown/HTML) — ortak kayıt dosyasında duran yazının gövdesi için."""
    if repo is None or not repo.is_dir() or not slugs:
        return {}
    by_stem: dict[str, list[Path]] = {}
    for f in _files(repo):
        if f.suffix.lower() in BODY_EXTS:
            by_stem.setdefault(f.stem.lower(), []).append(f)
    out = {}
    for s in slugs:
        hit = _pick(by_stem.get(s.lower(), []), repo)
        if hit is not None:
            out[s] = hit.relative_to(repo).as_posix()
    return out


_FRONT_SLUG = re.compile(r"""^slug:[ \t]*["']?([^"'\r\n]+?)["']?[ \t]*\r?$""", re.M)


def _front_slug(path: Path) -> str | None:
    """Markdown ön bilgisindeki `slug:` değeri (dosyanın yalnız başı okunur)."""
    try:
        with path.open("rb") as fh:
            head = fh.read(4096).decode("utf-8", errors="ignore").lstrip("\ufeff")
    except OSError:
        return None
    if not head.startswith("---"):
        return None
    end = head.find("\n---", 3)
    m = _FRONT_SLUG.search(head[: end if end > 0 else len(head)])
    return m.group(1).strip() if m else None


def find_sources(repo: Path | None, slugs: list[str], *, locale: str | None = None,
                 prefixed: frozenset[str] = frozenset()) -> dict[str, str]:
    """Kısa ad → depo köküne göre dosya yolu (`/` ile). Bulunamayan ya da belirsiz kısa ad sonuçta yer almaz.
    `locale`: sayfaların dil öneki (öneksizse None); `prefixed`: sitede adres öneki olarak kullanılan diller."""
    if repo is None or not repo.is_dir() or not slugs:
        return {}
    files = _files(repo)
    by_stem: dict[str, list[Path]] = {}
    for f in files:
        stem = f.stem.lower()
        by_stem.setdefault(stem, []).append(f)
        if stem == "index":
            by_stem.setdefault(f.parent.name.lower(), []).append(f)
    out: dict[str, str] = {}
    pending: list[str] = []
    for slug in slugs:
        hits = by_stem.get(slug.lower(), [])
        hit = _pick(hits, repo, locale, prefixed)
        if hit is not None:
            out[slug] = hit.relative_to(repo).as_posix()
        elif not hits:
            pending.append(slug)
    if not pending:
        return out
    found: dict[str, list[Path]] = {s: [] for s in pending}
    # Güçlü eşleşme: yazının kendi kaydı (`slug: 'x'`, `"slug": "x"`); zayıf: kısa adın tırnaklı geçmesi (ilgili yazı
    # listesi, yönlendirme haritası gibi dosyalarda da geçebilir — yalnız tek dosyadaysa kabul edilir).
    strong: dict[str, list[Path]] = {s: [] for s in pending}
    wanted = set(pending)
    for f in files:
        if f.suffix.lower() in (".md", ".mdx"):
            # Dosya adı kısa addan farklı olabilir (ör. `ar-<kısa-ad>.md`); ön bilgideki slug güçlü eşleşmedir.
            front = _front_slug(f)
            if front in wanted:
                strong[front].append(f)
            continue
        if f.suffix.lower() not in DATA_EXTS or f.parent == repo:
            # HTML yazı dosya adıyla bulunur; içerik araması yalnız veri/kod dosyalarında. Depo kökündeki veri dosyaları
            # rapor/ayar dosyasıdır (ör. `audit-report.json` yazıların kısa adlarını `"slug": …` ile listeler).
            continue
        try:
            if f.stat().st_size > MAX_BYTES:
                continue
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for s in pending:
            if s not in text:
                continue
            if any(n in text for n in (f"slug: '{s}'", f'slug: "{s}"', f'"slug": "{s}"', f"slug: {s}\n")):
                strong[s].append(f)
            elif any(n in text for n in (f'"{s}"', f"'{s}'", f"`{s}`")):
                found[s].append(f)
    multilingual = locale is not None or bool(prefixed)
    for s in pending:
        hits = _for_locale(strong[s] or found[s], repo, locale, prefixed)
        if multilingual and not strong[s]:
            # Çok dilli sitede yalnız tırnaklı geçiş, dil işareti olmayan dosyada (kökteki denetim raporu gibi) yazının
            # hangi dil kopyası olduğunu göstermez.
            hits = [h for h in hits if path_locale(h.relative_to(repo))]
        if len(hits) == 1:
            out[s] = hits[0].relative_to(repo).as_posix()
    return out
