# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Blog Merkezi kaynak adaptörleri: sitelerin gerçek biçimlerinin küçük örnekleri (BOM, CRLF, Türkçe, Arapça),
okuma, analiz ve yayına alma düzenlemesi (yalnız gerekli alan değişir, geri kalan bayt bayt aynı kalır)."""

from __future__ import annotations

from pathlib import Path

from pcc.blog import sources
from pcc.blog.model import DRAFT, PUBLISHED, analyze, link_target

TODAY = "2026-10-15"

UMRE_TS = (
    "export const blogPostsMetadata: BlogPostMetadata[] = [\r\n"
    "  {\r\n"
    "    slug: 'kabe-ortusu',\r\n"
    "    title: 'Kâbe Örtüsü (Kisve): Ne Zaman Değiştirilir?',\r\n"
    "    metaDescription: 'Kâbe örtüsü hakkında',\r\n"
    "    publishedAt: '2026-10-05T00:00:00.000Z',\r\n"
    "    lastUpdated: '2026-10-10',\r\n"
    "    status: 'PUBLISHED',\r\n"
    "  },\r\n"
    "  {\r\n"
    "    slug: 'medine-rehberi',\r\n"
    "    title: 'Medine Rehberi \\'26',\r\n"
    "    publishedAt: '2026-09-01T00:00:00.000Z',\r\n"
    "    lastUpdated: '2026-09-02',\r\n"
    "    status: 'DRAFT',\r\n"
    "  },\r\n"
    "  {\r\n"
    "    slug: 'eski-yazi',\r\n"
    "    title: 'Eski yazı (status yok)',\r\n"
    "    publishedAt: '2025-01-01T00:00:00.000Z',\r\n"
    "  },\r\n"
    "]\r\n"
)


def _ts_metadata_repo(root: Path) -> Path:
    data = root / "apps" / "web" / "src" / "data"
    (data / "blog-content").mkdir(parents=True)
    (data / "blog-posts.ts").write_bytes(UMRE_TS.encode("utf-8"))
    (data / "blog-content" / "kabe-ortusu.md").write_text(
        "---\ntitle: x\ndraft: false\n---\n# Kâbe\n\nلبيك اللهم لبيك metni [medine](/blog/medine-rehberi) ve"
        " [yok](/blog/olmayan-yazi) ile [dış](https://ornek.org).\n\n![Kâbe görseli](/images/blog/kabe.webp)\n",
        encoding="utf-8")
    (data / "blog-content" / "medine-rehberi.md").write_text(
        "---\ntitle: y\ndraft: true\npublished: false\n---\n## Medine\n\nMescid-i Nebevî ziyareti.\n"
        "![](/images/blog/medine.webp)\n\n## Sıkça Sorulan Sorular\n", encoding="utf-8")
    pub = root / "apps" / "web" / "public" / "images" / "blog"
    pub.mkdir(parents=True)
    (pub / "kabe.webp").write_bytes(b"x")
    (pub / "medine.webp").write_bytes(b"x")
    return root


def test_ts_metadata_okuma_ve_analiz(tmp_path: Path) -> None:
    repo = _ts_metadata_repo(tmp_path)
    name, cfg = sources.detect(repo)
    assert name == "ts_metadata"
    posts = {p.slug: p for p in sources.build(name, repo, cfg).scan()}
    assert {s: p.status for s, p in posts.items()} == {"kabe-ortusu": PUBLISHED, "medine-rehberi": DRAFT,
                                                       "eski-yazi": PUBLISHED}
    assert posts["medine-rehberi"].title == "Medine Rehberi '26"
    assert posts["kabe-ortusu"].published_at == "2026-10-05T00:00:00.000Z"
    known = {p.url_path or "": p.status for p in posts.values()}
    a = analyze(posts["kabe-ortusu"], hosts=frozenset({"www.ornek.com"}), known_paths=known,
                public_dir=repo / "apps" / "web" / "public")
    assert a["image_count"] == 1 and a["images_missing_alt"] == 0 and a["images_missing_file"] == []
    assert a["internal_links"] == 2 and a["external_links"] == 1
    reasons = {b["target"]: b["certain"] for b in a["broken_links"]}
    assert reasons == {"/blog/medine-rehberi": True, "/blog/olmayan-yazi": False}
    # Canlıda 404 veren hedef kesin kırık sayılır; canlıda sağlam olan hiç sayılmaz.
    a404 = analyze(posts["kabe-ortusu"], hosts=frozenset(), known_paths=known, public_dir=None,
                   live_paths={"/blog/olmayan-yazi": 404})
    assert [b["certain"] for b in a404["broken_links"] if b["target"] == "/blog/olmayan-yazi"] == [True]
    a200 = analyze(posts["kabe-ortusu"], hosts=frozenset(), known_paths=known, public_dir=None,
                   live_paths={"/blog/olmayan-yazi": 200})
    assert all(b["target"] != "/blog/olmayan-yazi" for b in a200["broken_links"])
    assert a["word_count"] and a["word_count"] > 5


def test_ts_metadata_yayina_alma_yalniz_gerekli_alanlar(tmp_path: Path) -> None:
    repo = _ts_metadata_repo(tmp_path)
    name, cfg = sources.detect(repo)
    adapter = sources.build(name, repo, cfg)
    edits, refused = adapter.plan_publish(["medine-rehberi", "kabe-ortusu", "yok"], TODAY)
    assert refused == {"kabe-ortusu": "Yazı zaten yayında", "yok": "Yazı kaynakta bulunamadı"}
    ts_edit = next(e for e in edits if e.path.name == "blog-posts.ts")
    after = ts_edit.after.decode("utf-8")
    expected = (UMRE_TS.replace("status: 'DRAFT'", "status: 'PUBLISHED'")
                .replace("publishedAt: '2026-09-01T00:00:00.000Z'", f"publishedAt: '{TODAY}T00:00:00.000Z'")
                .replace("lastUpdated: '2026-09-02'", f"lastUpdated: '{TODAY}'"))
    assert after == expected   # CRLF ve diğer kayıtlar bayt bayt aynı
    md_edit = next(e for e in edits if e.path.name == "medine-rehberi.md")
    assert b"draft: false" in md_edit.after and b"published: true" in md_edit.after
    for e in edits:
        e.path.write_bytes(e.after)
    assert {p.slug: p.status for p in adapter.scan()}["medine-rehberi"] == PUBLISHED


def test_ts_metadata_gorseli_eksik_yazi_yayina_alinmaz(tmp_path: Path) -> None:
    repo = _ts_metadata_repo(tmp_path)
    (repo / "apps" / "web" / "public" / "images" / "blog" / "medine.webp").unlink()
    name, cfg = sources.detect(repo)
    edits, refused = sources.build(name, repo, cfg).plan_publish(["medine-rehberi"], TODAY)
    assert edits == [] and "görsel diskte yok" in refused["medine-rehberi"]


ORNEKSEYAHAT_MD = (
    "\ufeff---\r\n"
    'title: "Umre Duaları — Telbiye"\r\n'
    'slug: "umre-dualari"\r\n'
    'date: "2026-04-12"\r\n'
    'last_updated: "2026-09-20"\r\n'
    'image: "/images/blog/umre.webp"\r\n'
    "draft: true\r\n"
    "---\r\n"
    "![Telbiye](/images/blog/umre.webp)\r\n\r\nلَبَّيْكَ اللَّهُمَّ لَبَّيْكَ &amp; dualar.\r\n"
)


def _frontmatter_repo(root: Path, loader: str) -> Path:
    app = root / "site-web"
    (app / "blogs").mkdir(parents=True)
    (app / "src" / "lib" / "blog").mkdir(parents=True)
    (app / "src" / "lib" / "blog" / "blog-markdown.ts").write_text(loader, encoding="utf-8")
    (app / "blogs" / "umre-dualari.md").write_bytes(ORNEKSEYAHAT_MD.encode("utf-8"))
    (app / "blogs" / "gorselsiz.md").write_text('---\ntitle: "Görselsiz"\npublished: true\n---\nMetin.\n',
                                               encoding="utf-8")
    (app / "blogs" / "RAPOR.md").write_text("# Rapor (ön bilgi yok)\n", encoding="utf-8")
    (app / "public" / "images" / "blog").mkdir(parents=True)
    (app / "public" / "images" / "blog" / "umre.webp").write_bytes(b"x")
    return root


def test_frontmatter_ornekseyahat_kurali_ve_yayina_alma(tmp_path: Path) -> None:
    repo = _frontmatter_repo(tmp_path, "isActive: hasImage && (fm.published === true || fm.draft !== true)")
    name, cfg = sources.detect(repo)
    assert name == "frontmatter_md" and cfg["rule"] == "draft_or_published"
    adapter = sources.build(name, repo, cfg)
    posts = {p.slug: p for p in adapter.scan()}
    assert set(posts) == {"umre-dualari", "gorselsiz"}   # ön bilgisi olmayan rapor dosyası yazı değildir
    assert posts["umre-dualari"].status == DRAFT
    assert posts["gorselsiz"].status == DRAFT and "Kapak görseli" in posts["gorselsiz"].notes[0]
    edits, refused = adapter.plan_publish(["umre-dualari", "gorselsiz"], TODAY)
    assert "Kapak görseli" in refused["gorselsiz"]
    (edit,) = edits
    expected = (ORNEKSEYAHAT_MD.replace("draft: true", "draft: false")
                .replace('date: "2026-04-12"', f'date: "{TODAY}"')
                .replace('last_updated: "2026-09-20"', f'last_updated: "{TODAY}"')
                .replace("draft: false\r\n---", "draft: false\r\npublished: true\r\n---"))
    assert edit.after.decode("utf-8") == expected   # BOM ve CRLF korunur
    edit.path.write_bytes(edit.after)
    assert {p.slug: p.status for p in adapter.scan()}["umre-dualari"] == PUBLISHED


def test_frontmatter_yalniz_published_kurali(tmp_path: Path) -> None:
    repo = _frontmatter_repo(tmp_path, "return posts.filter((p) => p.published === true)")
    name, cfg = sources.detect(repo)
    assert cfg["rule"] == "published_only"
    posts = {p.slug: p.status for p in sources.build(name, repo, cfg).scan()}
    assert posts == {"umre-dualari": DRAFT, "gorselsiz": PUBLISHED}


KURBAN_JSON = (
    'import coverImage from "@/assets/blog/adina-bagis.jpg";\n'
    'export const adinaBagis: BlogPost = {\n'
    '  "slug": "adina-bagis",\n'
    '  "category": "sadaka-ve-hayir",\n'
    '  "draft": true,\n'
    '  "title": "Birinin Adına Bağış Yapmak",\n'
    '  "published": "2026-10-03",\n'
    '  "updated": "2026-10-03",\n'
    '  "image": { "src": coverImage, "alt": "Bağış" },\n'
    '  "sections": [\n'
    '    { "id": "a", "draft": true, "title": "Bölüm başlığı", "blocks": [\n'
    '      { "kind": "paragraph", "text": "Bağış [vekâlet](blog:kurban-vekaleti) ile yapılır ve kabul edilir." },\n'
    '      { "kind": "figure", "src": "/images/blog/bagis.webp", "alt": "" },\n'
    '    ] },\n'
    '  ],\n'
    '};\n'
)
KURBAN_INLINE = (
    'import coverImage from "@/assets/blog/aile.jpg";\n'
    'export const aile: BlogPost = {\n'
    '  slug: "aile", category: "hukum", keyword: "aile kurbanı", draft: true,\n'
    '  title: "Aile Adına Kurban",\n'
    '  published: "2026-10-03", updated: "2026-10-04",\n'
    '  image: { src: coverImage, alt: "Aile" },\n'
    '  sections: [{ id: "x", title: "Başlık", blocks: [{ kind: "paragraph", text: "Kısa bir metin burada." }] }],\n'
    '};\n'
)


def _kurban_repo(root: Path) -> Path:
    posts = root / "src" / "data" / "blog" / "posts"
    posts.mkdir(parents=True)
    (root / "src" / "data" / "blog" / "types.ts").write_text("draft?: boolean;", encoding="utf-8")
    (root / "src" / "data" / "blog" / "index.ts").write_text(
        'import { adinaBagis } from "@/data/blog/posts/adina-bagis";\n', encoding="utf-8")
    (posts / "adina-bagis.ts").write_bytes(KURBAN_JSON.encode("utf-8"))
    (posts / "aile.ts").write_bytes(KURBAN_INLINE.encode("utf-8"))
    (root / "src" / "assets" / "blog").mkdir(parents=True)
    (root / "src" / "assets" / "blog" / "adina-bagis.jpg").write_bytes(b"x")
    (root / "src" / "assets" / "blog" / "aile.jpg").write_bytes(b"y")
    (root / "public" / "images" / "blog").mkdir(parents=True)
    (root / "public" / "images" / "blog" / "bagis.webp").write_bytes(b"x")
    return root


def test_ts_post_files_iki_yazim_bicimi(tmp_path: Path) -> None:
    repo = _kurban_repo(tmp_path)
    name, cfg = sources.detect(repo)
    assert name == "ts_post_files"
    adapter = sources.build(name, repo, cfg)
    posts = {p.slug: p for p in adapter.scan()}
    assert posts["adina-bagis"].status == DRAFT and posts["aile"].status == DRAFT
    assert "index.ts" in posts["aile"].notes[0]
    a = analyze(posts["adina-bagis"], hosts=frozenset(), known_paths={}, public_dir=adapter.public_dir())
    assert a["image_count"] == 2 and a["images_missing_alt"] == 1 and a["internal_links"] == 1
    edits, refused = adapter.plan_publish(["adina-bagis", "aile"], TODAY)
    assert refused == {}
    by = {e.path.name: e.after.decode("utf-8") for e in edits}
    # Yalnız yazı düzeyindeki draft kalkar; bölümdeki "draft": true korunur.
    assert by["adina-bagis.ts"] == (KURBAN_JSON.replace('  "draft": true,\n', "", 1)
                                    .replace('"published": "2026-10-03"', f'"published": "{TODAY}"')
                                    .replace('"updated": "2026-10-03"', f'"updated": "{TODAY}"'))
    assert '{ "id": "a", "draft": true' in by["adina-bagis.ts"]
    assert by["aile.ts"] == (KURBAN_INLINE.replace(' draft: true,', "")
                             .replace('published: "2026-10-03", updated: "2026-10-04"',
                                      f'published: "{TODAY}", updated: "{TODAY}"'))
    for e in edits:
        e.path.write_bytes(e.after)
    assert {p.slug: p.status for p in adapter.scan()} == {"adina-bagis": PUBLISHED, "aile": PUBLISHED}


VIZE_MAIN = (
    "\ufeffexport const posts = [\n  {\n    slug: 'vize-rehberi',\n    title: 'Suudi Vizesi',\n"
    "    coverImage: '/img/vize.webp',\n    date: '2026-07-22',\n"
    "    content: [{ type: 'paragraph', text: 'Vize başvurusu adım adım anlatılır.' }],\n  },\n]\n")
VIZE_UMRE = (
    "export const umrePosts = [\r\n  {\r\n    slug: 'umre-vizesi',\r\n    draft: true,\r\n"
    "    title: 'Umre Vizesi',\r\n    coverImage: '/img/umre.webp',\r\n    date: '2026-09-16',\r\n"
    "    lastUpdated: '2026-09-20',\r\n"
    "    content: [{ type: 'paragraph', text: 'Mekke draft: true ifadesi metindedir; \ufeffمكة' }],\r\n  },\r\n"
    "  {\r\n    slug: 'umre-sss',\r\n    draft: true,\r\n    title: 'Umre SSS',\r\n"
    "    coverImage: '/img/eksik.webp',\r\n    date: '2026-09-16',\r\n"
    "    content: [{ type: 'paragraph', text: 'Sık sorulan sorular &amp; cevaplar.' }],\r\n  },\r\n]\r\n")


def _vize_repo(tmp_path: Path) -> Path:
    lib = tmp_path / "src" / "lib"
    lib.mkdir(parents=True)
    (lib / "blog-data.ts").write_bytes(VIZE_MAIN.encode("utf-8"))
    (lib / "blog-posts-umre.ts").write_bytes(VIZE_UMRE.encode("utf-8"))
    (tmp_path / "public" / "img").mkdir(parents=True)
    (tmp_path / "public" / "img" / "vize.webp").write_bytes(b"x")
    (tmp_path / "public" / "img" / "umre.webp").write_bytes(b"x")
    (tmp_path / "blogs").mkdir()
    (tmp_path / "blogs" / "rapor.md").write_text("# rapor\n", encoding="utf-8")
    return tmp_path


def test_ts_array_taslak_okunur(tmp_path: Path) -> None:
    repo = _vize_repo(tmp_path)
    name, cfg = sources.detect(repo)
    assert name == "ts_array"
    adapter = sources.build(name, repo, cfg)
    by = {p.slug: p for p in adapter.scan()}
    assert by["vize-rehberi"].status == PUBLISHED and by["vize-rehberi"].published_at == "2026-07-22"
    assert by["umre-vizesi"].status == DRAFT and by["umre-sss"].status == DRAFT
    assert by["umre-vizesi"].source_file == "src/lib/blog-posts-umre.ts" and adapter.can_publish


def test_ts_array_yayina_alma(tmp_path: Path) -> None:
    repo = _vize_repo(tmp_path)
    name, cfg = sources.detect(repo)
    adapter = sources.build(name, repo, cfg)
    edits, refused = adapter.plan_publish(["umre-vizesi", "umre-sss", "vize-rehberi", "yok"], TODAY)
    assert refused == {"umre-sss": "1 görsel diskte yok (ör. /img/eksik.webp)", "vize-rehberi": "Yazı zaten yayında",
                       "yok": "Yazı kaynakta bulunamadı"}
    (edit,) = edits
    # Yalnız taslağın kendi satırları değişir; CRLF, metindeki "draft: true" ve diğer taslak korunur.
    assert edit.after.decode("utf-8") == (
        VIZE_UMRE.replace("    draft: true,\r\n", "", 1)
        .replace("date: '2026-09-16',\r\n    lastUpdated: '2026-09-20'",
                 f"date: '{TODAY}',\r\n    lastUpdated: '{TODAY}'", 1))
    edit.path.write_bytes(edit.after)
    by = {p.slug: p.status for p in adapter.scan()}
    assert by == {"vize-rehberi": PUBLISHED, "umre-vizesi": PUBLISHED, "umre-sss": DRAFT}
    assert (repo / "src" / "lib" / "blog-data.ts").read_bytes() == VIZE_MAIN.encode("utf-8")


def test_tanimsiz_repo_canli_siteye_duser(tmp_path: Path) -> None:
    assert sources.detect(tmp_path)[0] == "crawl_only"
    assert sources.detect(None)[0] == "crawl_only"


def test_baglanti_hedefi() -> None:
    hosts = frozenset({"www.ornek.com"})
    assert link_target("https://ornek.com/blog/a/?x=1", hosts) == ("internal", "/blog/a")
    assert link_target("blog:kurban", hosts) == ("internal", "/blog/kurban")
    assert link_target("https://baska.org/a", hosts)[0] == "external"
    assert link_target("#bolum", hosts)[0] == "other"


def test_kapak_gorseli_sayilir_ve_diskte_yoksa_bildirilir(tmp_path: Path) -> None:
    from pcc.blog.model import SourcePost

    pub = tmp_path / "public"
    (pub / "images").mkdir(parents=True)
    (pub / "images" / "govde.webp").write_bytes(b"x")
    post = SourcePost(slug="a", title="Başlık", status=PUBLISHED, source_file="a.md",
                      cover_image="/images/kapak.webp", images=[{"src": "/images/govde.webp", "alt": "g"}])
    a = analyze(post, hosts=frozenset(), known_paths={}, public_dir=pub)
    assert a["image_count"] == 2 and a["images_missing_alt"] == 0     # kapak (canlıda da sayılır) + gövde
    assert a["images_missing_file"] == ["/images/kapak.webp"]
    adapter = sources.Adapter(tmp_path, {"public": "public"})
    assert adapter.missing_images(post) == ["/images/kapak.webp"]      # yayına alma da aynı denetimi yapar
    same = SourcePost(slug="b", title="B", status=PUBLISHED, source_file="b.md", cover_image="/images/govde.webp",
                      images=[{"src": "/images/govde.webp", "alt": "g"}])
    assert analyze(same, hosts=frozenset(), known_paths={}, public_dir=pub)["image_count"] == 1


def test_ts_metadata_sitenin_okudugu_icerigi_analiz_eder(tmp_path: Path) -> None:
    repo = _ts_metadata_repo(tmp_path)
    data = repo / "apps" / "web" / "src" / "data"
    (data / "blog-content.json").write_text(
        '{"kabe-ortusu": "## Bir\\n\\n## İki\\n\\nJSON gövdesi [iç](/blog/eski-yazi) metni."}', encoding="utf-8")
    folder = repo / "apps" / "web" / "public" / "images" / "blog" / "posts" / "kabe-ortusu"
    folder.mkdir(parents=True)
    (folder / "kabe-ortusu-detail-1.webp").write_bytes(b"x")
    (folder / "kabe-ortusu-hero.webp").write_bytes(b"x")
    name, cfg = sources.detect(repo)
    # .md önce okunur (ornekturlar): JSON yok sayılır.
    md_first = {p.slug: p for p in sources.build(name, repo, cfg).scan()}["kabe-ortusu"]
    assert "Kâbe" in md_first.body and md_first.headings == 1
    # ornekumre: lib/hybrid-blog.ts içeriği önce blog-content.json'dan alır; düz "\n" satır sonudur.
    (repo / "apps" / "web" / "src" / "lib").mkdir(parents=True)
    (repo / "apps" / "web" / "src" / "lib" / "hybrid-blog.ts").write_text(
        "import blogContentData from '@/data/blog-content.json';\n", encoding="utf-8")
    post = {p.slug: p for p in sources.build(name, repo, cfg).scan()}["kabe-ortusu"]
    assert "JSON gövdesi" in post.body and post.headings == 2 and post.links == ["/blog/eski-yazi"]
    assert post.cover_image == "/images/blog/posts/kabe-ortusu/kabe-ortusu-detail-1.webp"   # klasördeki ilk dosya
    assert sources.build(name, repo, {**cfg, "prefer": "md"}).scan()[0].headings == 1
    # Klasör boşsa site gövdedeki ilk /images/ görselini kapak yapar (og:image yine kategori varsayılanı).
    for f in folder.iterdir():
        f.unlink()
    (data / "blog-content.json").write_text(
        '{"kabe-ortusu": "Metin ![dış](https://cdn.ornek.org/a.webp) ![Kâbe](/images/blog/kabe.webp)"}',
        encoding="utf-8")
    post = {p.slug: p for p in sources.build(name, repo, cfg).scan()}["kabe-ortusu"]
    assert post.cover_image == "/images/blog/kabe.webp"
    assert any("Kapak klasörü boş" in n for n in post.notes)


def test_ts_post_files_tirnakli_ara_basliklar(tmp_path: Path) -> None:
    repo = _kurban_repo(tmp_path)
    f = repo / "src" / "data" / "blog" / "posts" / "adina-bagis.ts"
    f.write_bytes(f.read_bytes().replace(
        b'  "sections": [\n',
        b'  "sections": [\n    {\n      "id": "giris",\n      "blocks": [{ "kind": "subheading", "text": "Alt"'
        b' }],\n    },\n'))
    name, cfg = sources.detect(repo)
    posts = {p.slug: p for p in sources.build(name, repo, cfg).scan()}
    assert posts["adina-bagis"].headings == 2      # "id" satırı (bölüm) + "kind": "subheading"


def test_ts_array_icerik_sayilari_kaynakta_olculmez() -> None:
    assert sources.TsArray.content_complete is False and sources.FrontmatterMd.content_complete is True
