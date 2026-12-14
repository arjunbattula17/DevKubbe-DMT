# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Site kaynak adaptörleri: her sitenin blog yazılarını kendi reposundan okur ve taslağı yayına alacak
minimal metin düzenlemesini hesaplar.

Kurallar:
- Dosyalar bayt olarak okunur ve UTF-8 ile (BOM karakteri korunarak) çözülür; satır sonları (CRLF/LF/karışık)
  ve tırnak biçimi aynen kalır, yalnız gerekli alanın değeri değişir.
- Yayına alma yalnız düzenlemeyi HESAPLAR (FileEdit); dosyaya yazma ve doğrulama servis katmanındadır.
- Sitenin kendi yayın kuralı adaptörde taklit edilir (ör. ornekseyahat'ta kapak görseli olmayan yazı listelenmez).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, ClassVar

from pcc.blog.model import (
    DRAFT,
    PUBLISHED,
    BlogSourceError,
    FileEdit,
    SourcePost,
    is_image_path,
    markdown_parts,
    same_format_date,
)
from pcc.strategy.schema import StrategyValidationError, load_text

MAX_FILE_BYTES = 20_000_000


def read_text(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise BlogSourceError(f"Dosya çok büyük: {path.name}")
    return path.read_bytes().decode("utf-8")


def encode(text: str) -> bytes:
    return text.encode("utf-8")


# --- ortak yardımcılar ---------------------------------------------------------------------------------------
_FRONT = re.compile(r"\A(\ufeff?)---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def split_front(text: str) -> tuple[dict[str, Any], str, tuple[int, int] | None]:
    """(ön bilgi sözlüğü, gövde, ön bilginin metindeki aralığı). Ön bilgi okunamazsa boş sözlük."""
    m = _FRONT.match(text)
    if not m:
        return {}, text, None
    try:
        data = load_text(m.group(2), "yaml")
    except StrategyValidationError:
        data = None
    return (data if isinstance(data, dict) else {}), text[m.end():], (m.start(2), m.end(2))


def _str(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return str(value).strip()


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), value)


def ts_field(block: str, key: str) -> str | None:
    """TS nesne alanının dize değeri: key: '...', key: "...", "key": "..." (ilk eşleşme)."""
    m = re.search(rf"""(?:^|[\s,{{])["']?{key}["']?\s*:\s*(['"`])((?:\\.|(?!\1).)*)\1""", block, re.DOTALL)
    return _unescape(m.group(2)) if m else None


def ts_bool(block: str, key: str) -> bool | None:
    m = re.search(rf"""(?:^|[\s,{{])["']?{key}["']?\s*:\s*(true|false)\b""", block)
    return None if not m else m.group(1) == "true"


_TS_STRING = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1(\s*:)?""", re.DOTALL)
_TS_KEY_VALUE = re.compile(r"""["']?(\w+)["']?\s*:\s*(['"`])((?:\\.|(?!\2).)*)\2""", re.DOTALL)
_NON_PROSE_KEYS = {"src", "href", "id", "kind", "route", "level", "position", "slug", "category", "type",
                   "url", "icon", "cluster", "serviceTarget", "ctaUrl", "image", "coverImage", "width",
                   "height", "variant", "tone", "anchor"}


def ts_prose(code: str) -> tuple[str, list[str]]:
    """TS kaynak parçasındaki okunur metin (dize sabitleri) ve içlerindeki markdown bağlantı hedefleri."""
    skip_spans: list[tuple[int, int]] = []
    for m in _TS_KEY_VALUE.finditer(code):
        if m.group(1) in _NON_PROSE_KEYS:
            skip_spans.append(m.span(3))
    parts: list[str] = []
    links: list[str] = []
    for m in _TS_STRING.finditer(code):
        if m.group(3):   # nesne anahtarı ("draft": ...)
            continue
        if any(a <= m.start(2) and m.end(2) <= b for a, b in skip_spans):
            continue
        value = _unescape(m.group(2))
        if " " not in value.strip() or value.startswith(("/", "http", "@/")):
            continue
        links.extend(re.findall(r"\]\(\s*([^)\s]+)", value))
        parts.append(re.sub(r"\]\([^)]*\)", "]", value).replace("[", " ").replace("]", " "))
    return "\n".join(parts), links


def ts_figures(code: str) -> list[dict[str, Any]]:
    """{ kind: "figure", src: "...", alt: "..." } ve benzeri görsel nesneleri."""
    out = []
    for m in re.finditer(r"\{[^{}]*\}", code):
        obj = m.group(0)
        src = ts_field(obj, "src")
        if src and is_image_path(src):
            out.append({"src": src, "alt": ts_field(obj, "alt") or ""})
    return out


def _set_value(text: str, start: int, end: int, key_re: str, new: str) -> tuple[str, bool]:
    """text[start:end] içinde 'key: <tırnaklı değer>' değerini değiştirir (tırnak biçimi korunur)."""
    region = text[start:end]
    pat = re.compile(rf"""((?:^|[\s,{{])["']?{key_re}["']?\s*:\s*)(['"]?)([^'"\r\n,}}]*)(\2)""", re.MULTILINE)
    m = pat.search(region)
    if not m:
        return text, False
    region = region[:m.start(3)] + new + region[m.end(3):]
    return text[:start] + region + text[end:], True


# --- adaptör tabanı -----------------------------------------------------------------------------------------
class Adapter:
    name: ClassVar[str] = ""
    label_tr: ClassVar[str] = ""
    can_publish: ClassVar[bool] = False
    # Gövde dosyadan eksiksiz okunabiliyor mu? Okunamıyorsa içerik sayıları kaynakta ölçülmemiş (None) sayılır.
    content_complete: ClassVar[bool] = True

    def __init__(self, repo: Path, config: dict[str, Any]) -> None:
        self.repo = repo
        self.config = config

    @classmethod
    def detect(cls, repo: Path) -> dict[str, Any] | None:
        return None

    def path(self, key: str) -> Path | None:
        rel = self.config.get(key)
        return (self.repo / rel) if rel else None

    def public_dir(self) -> Path | None:
        p = self.path("public")
        return p if p and p.is_dir() else None

    def scan(self) -> list[SourcePost]:
        return []

    def plan_publish(self, slugs: list[str], today: str) -> tuple[list[FileEdit], dict[str, str]]:
        """(dosya düzenlemeleri, yayına alınamayan slug → Türkçe neden)."""
        return [], dict.fromkeys(slugs, "Bu sitede yayına alma desteklenmiyor")

    def missing_images(self, post: SourcePost) -> list[str]:
        pub = self.public_dir()
        if pub is None:
            return []
        srcs = [str(i.get("src") or "") for i in post.images]
        if post.cover_image and post.cover_image not in srcs:
            srcs.insert(0, post.cover_image)
        return [s for s in srcs
                if s.startswith("/") and not s.startswith("//") and not (pub / s.lstrip("/").split("?")[0]).is_file()]

    # --- kapak görseli (Faz 70: görsel gerekli mi, görsel ekleme) ----------------------------------------------
    def cover_file(self, post: SourcePost) -> str | None:
        """Kapak görselinin repo içindeki yolu. Dış adres ya da public klasörü yoksa None."""
        src = (post.cover_image or "").split("?")[0].split("#")[0]
        pub = str(self.config.get("public") or "").strip("/")
        if not pub or not src.startswith("/") or src.startswith("//") or ".." in src.split("/"):
            return None
        return f"{pub}/{src.lstrip('/')}"

    def cover_value(self, rel: str) -> str | None:
        """Repo yolunu kaynaktaki kapak değerine çevirir (`cover_file`'ın tersi)."""
        pub = str(self.config.get("public") or "").strip("/")
        return "/" + rel[len(pub) + 1:] if pub and rel.startswith(pub + "/") else None

    def cover_literal(self, value: str) -> str:
        """Kapak değerinin kaynak dosyada yazılışı."""
        return value

    def default_cover(self, post: SourcePost) -> str | None:
        """Kapak alanı olmayan yazıda kapağın kendiliğinden bulunduğu yol (site klasörden okuyorsa). Yoksa None."""
        return None

    def cover_span(self, post: SourcePost) -> tuple[str, int, int] | None:
        """Kapak değerinin kaynakta arandığı bölge: (dosya, başlangıç, bitiş). Desteklenmiyorsa None."""
        return None

    def relocate_cover(self, post: SourcePost, new_rel: str) -> FileEdit | None:
        """Kapak yolunu kaynakta `new_rel`'e çevirir (yalnız o değer değişir). Yapılamıyorsa None."""
        span = self.cover_span(post)
        new_value = self.cover_value(new_rel)
        if span is None or new_value is None or not post.cover_image:
            return None
        rel, a, b = span
        path = self.repo / rel
        before = path.read_bytes()
        text = before.decode("utf-8")
        literal = re.compile(r"(?<![\w./@-])" + re.escape(self.cover_literal(post.cover_image)) + r"(?![\w./-])")
        m = literal.search(text, a, b)
        if m is None:
            return None
        after = text[:m.start()] + self.cover_literal(new_value) + text[m.end():]
        return FileEdit(path, before, encode(after))


def _rel(repo: Path, path: Path) -> str:
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return str(path)


# --- ts_metadata: ornekumre, ornekturlar -----------------------------------------------------------------------
_TS_SLUG = re.compile(r"""^[ \t]*slug:\s*(['"])([^'"]+)\1\s*,""", re.MULTILINE)


class TsMetadata(Adapter):
    name = "ts_metadata"
    label_tr = "blog-posts.ts (status: DRAFT/PUBLISHED)"
    can_publish = True

    @classmethod
    def detect(cls, repo: Path) -> dict[str, Any] | None:
        for ts in [*repo.glob("apps/*/src/data/blog-posts.ts"), *repo.glob("src/data/blog-posts.ts")]:
            try:
                if "blogPostsMetadata" not in read_text(ts):
                    continue
            except (OSError, UnicodeDecodeError, BlogSourceError):
                continue
            app = ts.parents[2]
            data = ts.parent
            cfg = {"ts": _rel(repo, ts), "content_dir": _rel(repo, data / "blog-content"),
                   "content_json": _rel(repo, data / "blog-content.json"), "public": _rel(repo, app / "public")}
            if (data / "otel-blog-slugs.ts").is_file():
                cfg["unlisted_file"] = _rel(repo, data / "otel-blog-slugs.ts")
            return cfg
        return None

    def _blocks(self, src: str) -> list[tuple[str, int, int]]:
        anchors = list(_TS_SLUG.finditer(src))
        out = []
        for i, m in enumerate(anchors):
            nxt = anchors[i + 1].start() if i + 1 < len(anchors) else len(src)
            close = re.compile(r"\r?\n[ \t]{0,2}\}").search(src, m.start(), nxt)
            out.append((m.group(2), m.start(), close.start() if close else nxt))
        return out

    def _unlisted(self) -> set[str]:
        p = self.path("unlisted_file")
        if not p or not p.is_file():
            return set()
        return set(re.findall(r"""^\s*['"]([^'"]+)['"],?""", read_text(p), re.MULTILINE))

    def _json_bodies(self) -> dict[str, str]:
        p = self.path("content_json")
        if not p or not p.is_file():
            return {}
        try:
            data = json.loads(read_text(p))
        except (ValueError, RecursionError, BlogSourceError):
            return {}
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}

    def scan(self) -> list[SourcePost]:
        ts = self.path("ts")
        if not ts or not ts.is_file():
            raise BlogSourceError(f"Blog kayıt dosyası bulunamadı: {self.config.get('ts')}")
        src = read_text(ts)
        unlisted = self._unlisted()
        content_dir = self.path("content_dir")
        json_bodies: dict[str, str] | None = None
        json_first = self._json_first(ts)
        pub = self.public_dir()
        posts = []
        for slug, a, b in self._blocks(src):
            block = src[a:b]
            status = (ts_field(block, "status") or "PUBLISHED").upper()
            post = SourcePost(slug=slug, title=ts_field(block, "title") or slug,
                              status=DRAFT if status == "DRAFT" else PUBLISHED,
                              source_file=_rel(self.repo, ts), published_at=ts_field(block, "publishedAt"),
                              updated_at=ts_field(block, "lastUpdated"), url_path=f"/blog/{slug}",
                              description=ts_field(block, "metaDescription") or ts_field(block, "excerpt"))
            md_path = content_dir / f"{slug}.md" if content_dir else None
            front: dict[str, Any] = {}
            md_body = ""
            if md_path and md_path.is_file():
                front, md_body, _ = split_front(read_text(md_path))
            json_body = ""
            if json_first or not md_body:
                if json_bodies is None:
                    json_bodies = self._json_bodies()
                # Site JSON'daki düz "\n" dizilerini satır sonuna çeviriyor (app/blog/[slug]/page.tsx).
                json_body = json_bodies.get(slug, "").replace("\\n", "\n")
            # Site hangi içeriği gösteriyorsa o analiz edilir (ornekumre: önce JSON, yoksa .md).
            if json_first and json_body:
                body = json_body
                post.notes.append(f"İçerik: {self.config.get('content_json')}")
            elif md_body:
                body = md_body
                post.notes.append(f"İçerik: {_rel(self.repo, md_path)}" if md_path else "İçerik: .md")
            else:
                body = json_body
                if body:
                    post.notes.append(f"İçerik: {self.config.get('content_json')}")
                else:
                    post.notes.append("İçerik dosyası bulunamadı (blog-content/<slug>.md ya da blog-content.json)")
            parts = markdown_parts(body)
            post.body, post.images, post.links = body, parts["images"], parts["links"]
            post.headings, post.faq = parts["headings"], parts["faq"]
            # ornekumre (JSON öncelikli) kapağı klasördeki ilk dosyadan seçer, .md ön bilgisindeki image'a bakmaz.
            folder_cover = self._cover_dir(pub, slug)
            post.cover_image = folder_cover if json_first and folder_cover else (
                _str(front.get("image")) or folder_cover)
            # ornekumre (hybrid-blog.ts findFeaturedImageForPost): klasör boşsa gövdedeki ilk /images/ ya da
            # /blog-images/ görseli kapak olur. Paylaşım görseli (og:image) yalnız klasörden seçilir.
            body_cover = next((str(i["src"]) for i in post.images
                               if re.match(r"/(?:images|blog-images)/", str(i.get("src") or ""))), None)
            if json_first and not folder_cover and body_cover:
                post.cover_image = body_cover
                post.notes.append("Kapak klasörü boş: sayfada gövdedeki ilk görsel kapak olarak görünüyor; "
                                  "paylaşım görseli (og:image) kategori varsayılanı")
            hero = _str(front.get("image"))
            if json_first and hero and folder_cover and hero != folder_cover:
                post.notes.append(f"Sayfada kapak olarak {folder_cover.rsplit('/', 1)[-1]} görünüyor (klasördeki "
                                  f"alfabetik ilk dosya); {hero.rsplit('/', 1)[-1]} sayfada gösterilmiyor")
            if slug in unlisted:
                post.notes.append("Otel rehberi: ana blog listesinde görünmez")
            posts.append(post)
        return posts

    def default_cover(self, post: SourcePost) -> str | None:
        # ornekumre (JSON öncelikli): kapak images/blog/posts/<slug>/ klasöründeki ilk görseldir.
        if not hasattr(self, "_folder_covers"):   # yazı başına hybrid-blog.ts yeniden okunmasın
            ts = self.path("ts")
            self._folder_covers = bool(ts and ts.is_file() and self._json_first(ts))
        pub = str(self.config.get("public") or "").strip("/")
        if not self._folder_covers or not pub:
            return None
        return f"{pub}/images/blog/posts/{post.slug}/{post.slug}-01-hero.webp"

    def cover_span(self, post: SourcePost) -> tuple[str, int, int] | None:
        """Kapak .md ön bilgisindeki `image` ise orası; değilse kayıt dosyasındaki yazı bloğu."""
        content_dir = self.path("content_dir")
        md = content_dir / f"{post.slug}.md" if content_dir else None
        if md and md.is_file():
            front, _, rng = split_front(read_text(md))
            if rng and _str(front.get("image")) == post.cover_image:
                return _rel(self.repo, md), rng[0], rng[1]
        ts = self.path("ts")
        if not ts or not ts.is_file():
            return None
        for slug, a, b in self._blocks(read_text(ts)):
            if slug == post.slug:
                return _rel(self.repo, ts), a, b
        return None

    def _json_first(self, ts: Path) -> bool:
        """Site içeriği önce blog-content.json'dan mı okuyor? (ornekumre lib/hybrid-blog.ts: JSON, yoksa .md;
        ornekturlar yalnız .md). Elle ayar: config 'prefer' = 'json' | 'md'."""
        prefer = self.config.get("prefer")
        if prefer in ("json", "md"):
            return prefer == "json"
        hybrid = ts.parents[1] / "lib" / "hybrid-blog.ts"
        try:
            return hybrid.is_file() and "blog-content.json" in read_text(hybrid)
        except (OSError, UnicodeDecodeError, BlogSourceError):
            return False

    @staticmethod
    def _cover_dir(pub: Path | None, slug: str) -> str | None:
        d = pub / "images" / "blog" / "posts" / slug if pub else None
        if d and d.is_dir():
            for f in sorted(d.iterdir()):
                if is_image_path(f.name):
                    return f"/images/blog/posts/{slug}/{f.name}"
        return None

    def plan_publish(self, slugs: list[str], today: str) -> tuple[list[FileEdit], dict[str, str]]:
        ts = self.path("ts")
        assert ts is not None
        before = ts.read_bytes()
        src = before.decode("utf-8")
        posts = {p.slug: p for p in self.scan()}
        content_dir = self.path("content_dir")
        refused: dict[str, str] = {}
        edits: list[FileEdit] = []
        for slug in slugs:
            post = posts.get(slug)
            if post is None:
                refused[slug] = "Yazı kaynakta bulunamadı"
                continue
            if post.status != DRAFT:
                refused[slug] = "Yazı zaten yayında"
                continue
            if not post.body:
                refused[slug] = "Yazının içerik dosyası yok"
                continue
            missing = self.missing_images(post)
            if missing:
                refused[slug] = f"{len(missing)} görsel diskte yok (ör. {missing[0]})"
                continue
            block = next((x for x in self._blocks(src) if x[0] == slug), None)
            assert block is not None
            _, a, b = block
            region = src[a:b]
            new_region, n = re.subn(r"""(status:\s*)(['"])DRAFT\2""", r"\1\2PUBLISHED\2", region, count=1)
            if not n:
                refused[slug] = "status alanı değiştirilemedi"
                continue
            src = src[:a] + new_region + src[b:]
            b += len(new_region) - len(region)
            src, _ = _set_value(src, a, b, "publishedAt", same_format_date(post.published_at, today))
            if post.updated_at is not None:
                src, _ = _set_value(src, a, b, "lastUpdated", same_format_date(post.updated_at, today))
            md_path = content_dir / f"{slug}.md" if content_dir else None
            if md_path and md_path.is_file():
                md_edit = _front_publish(md_path, today, mirror_only=True)
                if md_edit:
                    edits.append(md_edit)
        after = encode(src)
        if after != before:
            edits.insert(0, FileEdit(ts, before, after))
        return edits, refused


def _front_publish(path: Path, today: str, *, mirror_only: bool = False,
                   set_published: bool = True, set_draft: bool = True) -> FileEdit | None:
    """Ön bilgide draft→false, published→true (yoksa eklenir); mirror_only değilse tarih alanları bugüne."""
    before = path.read_bytes()
    text = before.decode("utf-8")
    m = _FRONT.match(text)
    if not m:
        return None
    a, b = m.start(2), m.end(2)
    region = text[a:b]
    nl = "\r\n" if "\r\n" in region else "\n"
    if set_draft:
        region = re.sub(r"^(draft:\s*)true\b", r"\1false", region, flags=re.MULTILINE)
    if set_published:
        region, n = re.subn(r"^(published:\s*)false\b", r"\1true", region, flags=re.MULTILINE)
        if not n and not mirror_only and re.search(r"^published:", region, re.MULTILINE) is None:
            region = region + nl + "published: true"
    if not mirror_only:
        for key in ("date", "last_updated"):
            region = re.sub(rf"""^({key}:\s*)(['"]?)[^'"\r\n]*(\2)""",
                            lambda mm: f"{mm.group(1)}{mm.group(2)}{today}{mm.group(3)}", region, count=1,
                            flags=re.MULTILINE)
    after = encode(text[:a] + region + text[b:])
    return FileEdit(path, before, after) if after != before else None


# --- frontmatter_md: ornekseyahat, ornekajans-web ---------------------------------------------------------------
class FrontmatterMd(Adapter):
    name = "frontmatter_md"
    label_tr = "Markdown ön bilgi (published/draft)"
    can_publish = True

    @classmethod
    def detect(cls, repo: Path) -> dict[str, Any] | None:
        for d in [repo / "blogs", *sorted(repo.glob("*/blogs"))]:
            if not d.is_dir():
                continue
            # Rapor/not dosyaları blog değildir: en az bir dosyanın ön bilgisinde title olmalı.
            sample = sorted(d.glob("*.md"))[:20]
            if not any(split_front(read_text(f))[0].get("title") for f in sample):
                continue
            app = d.parent
            rule = "published_only"
            for loader in [*app.glob("src/lib/blog/*.ts"), *app.glob("src/lib/blog*.ts")]:
                try:
                    if "draft !== true" in read_text(loader):
                        rule = "draft_or_published"
                        break
                except (OSError, UnicodeDecodeError, BlogSourceError):
                    continue
            return {"dir": _rel(repo, d), "public": _rel(repo, app / "public"), "rule": rule}
        return None

    def cover_span(self, post: SourcePost) -> tuple[str, int, int] | None:
        path = self.repo / post.source_file
        _, _, rng = split_front(read_text(path)) if path.is_file() else ({}, "", None)
        return (post.source_file, rng[0], rng[1]) if rng else None

    def _status(self, front: dict[str, Any]) -> tuple[str, str | None]:
        if self.config.get("rule") == "draft_or_published":
            active = front.get("published") is True or front.get("draft") is not True
            if active and not _str(front.get("image")):
                return DRAFT, "Kapak görseli (image) yok: site bu yazıyı listelemez"
            return (PUBLISHED, None) if active else (DRAFT, None)
        return (PUBLISHED, None) if front.get("published") is True else (DRAFT, None)

    def scan(self) -> list[SourcePost]:
        d = self.path("dir")
        if not d or not d.is_dir():
            raise BlogSourceError(f"Blog klasörü bulunamadı: {self.config.get('dir')}")
        posts = []
        for f in sorted(d.glob("*.md")):
            front, body, _ = split_front(read_text(f))
            if not front:
                continue
            slug = _str(front.get("slug")) or f.stem
            status, note = self._status(front)
            parts = markdown_parts(body)
            post = SourcePost(slug=slug, title=_str(front.get("title")) or slug, status=status,
                              source_file=_rel(self.repo, f), published_at=_str(front.get("date")),
                              updated_at=_str(front.get("last_updated")), url_path=f"/blog/{slug}",
                              cover_image=_str(front.get("image")), body=body, images=parts["images"],
                              links=parts["links"], headings=parts["headings"], faq=parts["faq"],
                              description=_str(front.get("meta_description")) or _str(front.get("description")))
            if note:
                post.notes.append(note)
            posts.append(post)
        return posts

    def plan_publish(self, slugs: list[str], today: str) -> tuple[list[FileEdit], dict[str, str]]:
        posts = {p.slug: p for p in self.scan()}
        refused: dict[str, str] = {}
        edits = []
        for slug in slugs:
            post = posts.get(slug)
            if post is None:
                refused[slug] = "Yazı kaynakta bulunamadı"
            elif post.status != DRAFT:
                refused[slug] = "Yazı zaten yayında"
            elif self.config.get("rule") == "draft_or_published" and not post.cover_image:
                refused[slug] = "Kapak görseli (image) yok: site görselsiz yazıyı yayınlamaz"
            elif missing := self.missing_images(post):
                refused[slug] = f"{len(missing)} görsel diskte yok (ör. {missing[0]})"
            else:
                edit = _front_publish(self.repo / post.source_file, today,
                                      set_draft=self.config.get("rule") == "draft_or_published")
                if edit is None:
                    refused[slug] = "Ön bilgi değiştirilemedi"
                else:
                    edits.append(edit)
        return edits, refused


# --- ts_post_files: ornekbagis ----------------------------------------------------------------------------------
class TsPostFiles(Adapter):
    name = "ts_post_files"
    label_tr = "Yazı başına TS dosyası (draft: true)"
    can_publish = True

    @classmethod
    def detect(cls, repo: Path) -> dict[str, Any] | None:
        posts = repo / "src" / "data" / "blog" / "posts"
        types = repo / "src" / "data" / "blog" / "types.ts"
        if posts.is_dir() and types.is_file() and any(posts.glob("*.ts")):
            return {"dir": _rel(repo, posts), "index": _rel(repo, posts.parent / "index.ts"), "public": "public",
                    "assets": "src/assets"}
        return None

    @staticmethod
    def _header(text: str) -> tuple[int, int]:
        """Yazı düzeyindeki alanların aralığı: nesnenin başından 'sections' anahtarına kadar."""
        start = text.find("= {")
        start = start + 3 if start >= 0 else 0
        m = re.compile(r"""["']?sections["']?\s*:""").search(text, start)
        return start, m.start() if m else len(text)

    def _cover(self, text: str, header: str) -> tuple[str | None, str]:
        m = re.search(r"""import\s+coverImage\s+from\s+["']@/([^"']+)["']""", text)
        alt = ""
        im = re.search(r"""image["']?\s*:\s*\{([^}]*)\}""", header)
        if im:
            alt = ts_field(im.group(1), "alt") or ""
        return (f"src/{m.group(1)}" if m else None), alt

    def scan(self) -> list[SourcePost]:
        d = self.path("dir")
        if not d or not d.is_dir():
            raise BlogSourceError(f"Blog klasörü bulunamadı: {self.config.get('dir')}")
        index = self.path("index")
        index_text = read_text(index) if index and index.is_file() else ""
        posts = []
        for f in sorted(d.glob("*.ts")):
            text = read_text(f)
            a, b = self._header(text)
            header = text[a:b]
            slug = ts_field(header, "slug") or f.stem
            body_code = text[b:]
            prose, links = ts_prose(body_code)
            lead = ts_field(header, "lead") or ""
            cover, cover_alt = self._cover(text, header)
            images = ([{"src": cover, "alt": cover_alt, "cover": True}] if cover else []) + ts_figures(body_code)
            post = SourcePost(slug=slug, title=ts_field(header, "title") or slug,
                              status=DRAFT if ts_bool(header, "draft") else PUBLISHED,
                              source_file=_rel(self.repo, f), published_at=ts_field(header, "published"),
                              updated_at=ts_field(header, "updated"), url_path=f"/blog/{slug}",
                              cover_image=cover, body=f"{lead}\n{prose}", body_kind="prose", images=images,
                              links=links,
                              headings=len(re.findall(r"""["']?kind["']?\s*:\s*["']subheading["']""", body_code))
                              + len(re.findall(r"""^\s*["']?id["']?\s*:\s*["']""", body_code, re.MULTILINE)),
                              faq=bool(re.search(r"""["']?faq["']?\s*:\s*\[\s*\{""", text)),
                              description=ts_field(header, "seoDescription"))
            if index_text and f"/posts/{f.stem}\"" not in index_text and f"/posts/{f.stem}'" not in index_text:
                post.notes.append("index.ts içinde içe aktarılmamış: sitede görünmez")
            posts.append(post)
        return posts

    def cover_file(self, post: SourcePost) -> str | None:
        # Kapak `import coverImage from "@/assets/..."` ile içe aktarılır; değer zaten repo yoludur (src/...).
        src = post.cover_image or ""
        return src if src.startswith("src/") and ".." not in src.split("/") else None

    def cover_value(self, rel: str) -> str | None:
        return rel if rel.startswith("src/") else None

    def cover_literal(self, value: str) -> str:
        return "@/" + value[4:] if value.startswith("src/") else value

    def cover_span(self, post: SourcePost) -> tuple[str, int, int] | None:
        path = self.repo / post.source_file
        if not path.is_file():
            return None
        text = read_text(path)
        m = re.search(r"""import\s+coverImage\s+from\s+["'][^"']+["']""", text)
        return (post.source_file, m.start(), m.end()) if m else None

    def missing_images(self, post: SourcePost) -> list[str]:
        missing = []
        for img in post.images:
            src = str(img.get("src") or "")
            if img.get("cover"):
                if not (self.repo / src).is_file():
                    missing.append(src)
            elif src.startswith("/") and self.public_dir() is not None:
                pub = self.public_dir()
                assert pub is not None
                if not (pub / src.lstrip("/")).is_file():
                    missing.append(src)
        return missing

    def plan_publish(self, slugs: list[str], today: str) -> tuple[list[FileEdit], dict[str, str]]:
        posts = {p.slug: p for p in self.scan()}
        refused: dict[str, str] = {}
        edits = []
        for slug in slugs:
            post = posts.get(slug)
            if post is None:
                refused[slug] = "Yazı kaynakta bulunamadı"
                continue
            if post.status != DRAFT:
                refused[slug] = "Yazı zaten yayında"
                continue
            if missing := self.missing_images(post):
                refused[slug] = f"{len(missing)} görsel diskte yok (ör. {missing[0]})"
                continue
            path = self.repo / post.source_file
            before = path.read_bytes()
            text = before.decode("utf-8")
            a, b = self._header(text)
            header = text[a:b]
            line = re.compile(r"""^[ \t]*["']?draft["']?\s*:\s*true\s*,?[ \t]*\r?\n""", re.MULTILINE)
            new_header, n = line.subn("", header, count=1)
            if not n:
                new_header, n = re.subn(r"""[ \t]*["']?draft["']?\s*:\s*true\s*,""", "", header, count=1)
            if not n:
                refused[slug] = "draft alanı kaldırılamadı"
                continue
            text = text[:a] + new_header + text[b:]
            b += len(new_header) - len(header)
            for key in ("published", "updated"):
                text, _ = _set_value(text, a, b, key, today)
            edits.append(FileEdit(path, before, encode(text)))
        return edits, refused


# --- ts_array: ornekvize ---------------------------------------------------------------------------------------
# Taslak = yazı nesnesinde 'draft: true' satırı (site src/lib/blog-data.ts bunu her yerden süzer). Yalnız nesnenin
# üst düzeyindeki satır sayılır (en çok 6 boşluk girinti); içerik metnindeki "draft: true" taslak yapmaz.
_TS_ARRAY_DRAFT = re.compile(r"""^[ \t]{0,6}["']?draft["']?\s*:\s*true\s*,?[ \t]*\r?\n""", re.MULTILINE)


class TsArray(Adapter):
    name = "ts_array"
    label_tr = "TS dizileri (draft: true)"
    can_publish = True
    content_complete = False

    def _blocks(self) -> list[tuple[str, str, int, int]]:
        """(slug, dosya, başlangıç, bitiş): yazı nesnesi 'slug:' satırından sonraki yazının 'slug:' satırına kadar.
        Aynı slug ikinci kez geçerse ilki geçerlidir (site de ilkini bulur)."""
        out: list[tuple[str, str, int, int]] = []
        seen: set[str] = set()
        for rel in self.config.get("files") or []:
            f = self.repo / rel
            if not f.is_file():
                continue
            src = read_text(f)
            anchors = list(_TS_SLUG.finditer(src))
            for i, m in enumerate(anchors):
                if m.group(2) in seen:
                    continue
                seen.add(m.group(2))
                out.append((m.group(2), rel, m.start(), anchors[i + 1].start() if i + 1 < len(anchors) else len(src)))
        return out

    def cover_span(self, post: SourcePost) -> tuple[str, int, int] | None:
        return next(((rel, a, b) for slug, rel, a, b in self._blocks() if slug == post.slug), None)

    @classmethod
    def detect(cls, repo: Path) -> dict[str, Any] | None:
        main = repo / "src" / "lib" / "blog-data.ts"
        if not main.is_file():
            return None
        files = [main, *sorted((repo / "src" / "lib").glob("blog-posts-*.ts"))]
        return {"files": [_rel(repo, f) for f in files], "public": "public"}

    def scan(self) -> list[SourcePost]:
        posts: list[SourcePost] = []
        texts: dict[str, str] = {}
        for slug, rel, a, b in self._blocks():
            if rel not in texts:
                texts[rel] = read_text(self.repo / rel)
            block = texts[rel][a:b]
            prose, links = ts_prose(block)
            cover = ts_field(block, "coverImage")
            posts.append(SourcePost(
                slug=slug, title=ts_field(block, "title") or slug,
                status=DRAFT if _TS_ARRAY_DRAFT.search(block) else PUBLISHED, source_file=rel,
                published_at=ts_field(block, "date"), updated_at=ts_field(block, "lastUpdated"),
                url_path=f"/blog/{slug}", cover_image=cover, body=prose, body_kind="prose",
                images=([{"src": cover, "alt": ts_field(block, "title") or ""}] if cover else [])
                + ts_figures(block), links=links, description=ts_field(block, "excerpt"),
                notes=["İçerik sitede kodla genişletiliyor (blog-batch-*.ts); kelime, görsel ve bağlantı "
                       "sayıları canlı sayfadan alınır"]))
        return posts

    def plan_publish(self, slugs: list[str], today: str) -> tuple[list[FileEdit], dict[str, str]]:
        """'draft: true' satırı silinir, date (ve varsa lastUpdated) aynı biçimde bugüne çekilir."""
        posts = {p.slug: p for p in self.scan()}
        refused: dict[str, str] = {}
        before: dict[str, bytes] = {}
        texts: dict[str, str] = {}
        for slug in slugs:
            post = posts.get(slug)
            if post is None:
                refused[slug] = "Yazı kaynakta bulunamadı"
                continue
            if post.status != DRAFT:
                refused[slug] = "Yazı zaten yayında"
                continue
            if not post.cover_image:
                refused[slug] = "Kapak görseli (coverImage) yok"
                continue
            if missing := self.missing_images(post):
                refused[slug] = f"{len(missing)} görsel diskte yok (ör. {missing[0]})"
                continue
            rel = post.source_file
            if rel not in texts:
                before[rel] = (self.repo / rel).read_bytes()
                texts[rel] = before[rel].decode("utf-8")
            # Önceki düzenlemeler dosyadaki konumları kaydırır: blok her seferinde yeniden bulunur.
            src = texts[rel]
            anchors = list(_TS_SLUG.finditer(src))
            idx = next(i for i, m in enumerate(anchors) if m.group(2) == slug)
            a, b = anchors[idx].start(), anchors[idx + 1].start() if idx + 1 < len(anchors) else len(src)
            region, n = _TS_ARRAY_DRAFT.subn("", src[a:b], count=1)
            if not n:
                refused[slug] = "draft alanı kaldırılamadı"
                continue
            src = src[:a] + region + src[b:]
            b = a + len(region)
            fields = [("date", post.published_at)] + ([("lastUpdated", post.updated_at)] if post.updated_at else [])
            for key, old in fields:
                size = len(src)
                src, _ = _set_value(src, a, b, key, same_format_date(old, today))
                b += len(src) - size
            texts[rel] = src
        edits = [FileEdit(self.repo / rel, before[rel], encode(texts[rel]))
                 for rel in texts if encode(texts[rel]) != before[rel]]
        return edits, refused


# --- crawl_only: kaynak veritabanında ---------------------------------------------------------------------------
class CrawlOnly(Adapter):
    name = "crawl_only"
    label_tr = "Yalnız canlı site (yazılar sitenin veritabanında)"
    can_publish = False


ADAPTERS: dict[str, type[Adapter]] = {a.name: a for a in (TsMetadata, TsPostFiles, FrontmatterMd, TsArray, CrawlOnly)}
_DETECT_ORDER: list[type[Adapter]] = [TsMetadata, TsPostFiles, TsArray, FrontmatterMd]


def detect(repo: Path | None) -> tuple[str, dict[str, Any]]:
    if repo is None or not repo.is_dir():
        return CrawlOnly.name, {}
    for cls in _DETECT_ORDER:
        try:
            cfg = cls.detect(repo)
        except OSError:
            cfg = None
        if cfg is not None:
            return cls.name, cfg
    return CrawlOnly.name, {}


def build(name: str, repo: Path | None, config: dict[str, Any]) -> Adapter:
    cls = ADAPTERS.get(name, CrawlOnly)
    return cls(repo or Path("."), config)

