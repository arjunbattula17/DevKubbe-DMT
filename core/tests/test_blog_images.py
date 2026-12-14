# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 70: taslağın kapak görseli gerekli mi (alan yok, dosya yok, paylaşılan yol, birebir aynı içerik) ve taslağa
görsel ekleme (aynı yola yazma + yedek, paylaşılan kapakta yeni yol, klasörden okuyan site, imza denetimi, geri alma).
Görselsiz yazı yayına alınmaz; kullanıcı açıkça "görselsiz yayınla" derse alınır."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.blog import images, sources
from pcc.blog.service import publish_local
from pcc.crawl import gitsnapshot
from pcc.services import Services
from test_blog_api import _git
from test_blog_sources import TODAY, _kurban_repo, _ts_metadata_repo, _vize_repo

JPG = b"\xff\xd8\xff\xe0" + b"yeni-jpg" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"yeni-webp" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"png" * 20


def _needs(repo: Path) -> dict[str, dict]:
    name, cfg = sources.detect(repo)
    adapter = sources.build(name, repo, cfg)
    return images.needs(adapter, adapter.scan())


def test_imza() -> None:
    assert images.sniff(JPG) == "image/jpeg" and images.sniff(WEBP) == "image/webp"
    assert images.sniff(PNG) == "image/png" and images.sniff(b"<svg") is None


def test_gerekli_nedenleri(tmp_path: Path) -> None:
    repo = _kurban_repo(tmp_path / "a")
    assert _needs(repo) == {}   # iki taslağın da kendine özgü kapağı var
    (repo / "src" / "assets" / "blog" / "aile.jpg").write_bytes(b"x")   # diğer kapağın birebir kopyası
    got = _needs(repo)
    assert {s: n["reason"] for s, n in got.items()} == {"adina-bagis": "ayni_icerik", "aile": "ayni_icerik"}
    (repo / "src" / "assets" / "blog" / "aile.jpg").unlink()
    got = _needs(repo)
    assert got["aile"] == {"reason": "dosya_yok", "reason_tr": images.NEED_TR["dosya_yok"],
                           "cover_file": "src/assets/blog/aile.jpg"}
    assert "adina-bagis" not in got
    (repo / "src" / "assets" / "blog" / "aile.jpg").write_bytes(b"")   # boş dosya görsel değildir
    assert _needs(repo)["aile"]["reason"] == "dosya_yok"


def test_paylasilan_kapak_ve_yayindaki_yazi(tmp_path: Path) -> None:
    repo = _vize_repo(tmp_path)
    f = repo / "src" / "lib" / "blog-posts-umre.ts"
    f.write_bytes(f.read_bytes().replace(b"/img/eksik.webp", b"/img/vize.webp"))
    got = _needs(repo)
    assert got["umre-sss"]["reason"] == "paylasilan"   # yayındaki yazının kapağını kullanıyor
    assert "vize-rehberi" not in got   # yayındaki yazı listelenmez
    assert got["umre-vizesi"]["reason"] == "ayni_icerik"   # umre.webp, vize.webp ile aynı içerikte


def test_kopyada_nesne_kimligiyle_karsilastirir(tmp_path: Path) -> None:
    repo = _kurban_repo(tmp_path / "kopya")
    for rel in ("src/assets/blog/adina-bagis.jpg", "src/assets/blog/aile.jpg"):
        (repo / rel).write_bytes(b"")   # kopyada görsel içeriği yok, yer tutucu
    (repo / gitsnapshot.MARKER).write_text("{}", encoding="utf-8")
    (repo / gitsnapshot.BLOBS).write_text(json.dumps({"src/assets/blog/adina-bagis.jpg": "aa",
                                                      "src/assets/blog/aile.jpg": "bb"}), encoding="utf-8")
    assert _needs(repo) == {}
    (repo / gitsnapshot.BLOBS).write_text(json.dumps({"src/assets/blog/adina-bagis.jpg": "aa",
                                                      "src/assets/blog/aile.jpg": "aa"}), encoding="utf-8")
    assert {s: n["reason"] for s, n in _needs(repo).items()} == {"adina-bagis": "ayni_icerik",
                                                                  "aile": "ayni_icerik"}


def test_ayni_yola_yazar_ve_eskisini_yedekler(tmp_path: Path) -> None:
    repo = _kurban_repo(tmp_path / "r")
    cover = repo / "src" / "assets" / "blog" / "aile.jpg"
    cover.write_bytes(b"x")
    source = repo / "src" / "data" / "blog" / "posts" / "aile.ts"
    before = source.read_bytes()
    out = images.put_image_local(repo, "ts_post_files", sources.detect(repo)[1], "aile", JPG,
                                 backup_dir=tmp_path / "yedek")
    assert out["path"] == "src/assets/blog/aile.jpg" and out["relocated"] is False and out["source_file"] is None
    assert cover.read_bytes() == JPG and source.read_bytes() == before
    assert (tmp_path / "yedek" / out["backup"]).read_bytes() == b"x"   # üzerine yazılan dosya silinmez
    assert _needs(repo) == {}


def test_imza_tutmazsa_dosyaya_dokunmaz(tmp_path: Path) -> None:
    repo = _kurban_repo(tmp_path / "r")
    cfg = sources.detect(repo)[1]
    with pytest.raises(images.ImageError, match="jpg biçiminde değil"):
        images.put_image_local(repo, "ts_post_files", cfg, "aile", PNG, backup_dir=tmp_path / "y")
    assert (repo / "src" / "assets" / "blog" / "aile.jpg").read_bytes() == b"y"
    with pytest.raises(images.ImageError, match="büyük"):
        images.put_image_local(repo, "ts_post_files", cfg, "aile", b"\xff\xd8\xff" + b"0" * images.MAX_IMAGE_BYTES,
                               backup_dir=tmp_path / "y")
    with pytest.raises(images.ImageError, match="bulunamadı"):
        images.put_image_local(repo, "ts_post_files", cfg, "yok", JPG, backup_dir=tmp_path / "y")
    with pytest.raises(images.ImageError, match="dosyada değil"):
        images.put_image_local(repo, "crawl_only", {}, "aile", JPG, backup_dir=tmp_path / "y")


def test_paylasilan_kapakta_yeni_yol_ve_yalniz_kapak_degeri_degisir(tmp_path: Path) -> None:
    repo = _vize_repo(tmp_path)
    f = repo / "src" / "lib" / "blog-posts-umre.ts"
    shared = f.read_bytes().replace(b"/img/eksik.webp", b"/img/vize.webp")
    f.write_bytes(shared)
    with pytest.raises(images.ImageError, match="taslak"):
        images.put_image_local(repo, "ts_array", sources.detect(repo)[1], "vize-rehberi", WEBP,
                               backup_dir=tmp_path / "y")
    out = images.put_image_local(repo, "ts_array", sources.detect(repo)[1], "umre-sss", WEBP,
                                 backup_dir=tmp_path / "y")
    assert out["path"] == "public/img/umre-sss.webp" and out["relocated"] is True
    assert out["source_file"] == "src/lib/blog-posts-umre.ts" and out["backup"] is None
    # Yalnız bu taslağın kapak değeri değişir (CRLF ve diğer yazılar aynı); paylaşılan dosyaya dokunulmaz.
    assert f.read_bytes() == shared.replace(b"coverImage: '/img/vize.webp'", b"coverImage: '/img/umre-sss.webp'")
    assert (repo / "public" / "img" / "vize.webp").read_bytes() == b"x"
    assert (repo / "public" / "img" / "umre-sss.webp").read_bytes() == WEBP
    assert "umre-sss" not in _needs(repo)


def test_paylasilan_kapak_frontmatter_ve_ts_import(tmp_path: Path) -> None:
    # Ön bilgideki image ile gövdedeki aynı görsel: yalnız ön bilgi değişir.
    from test_blog_sources import _frontmatter_repo
    repo = _frontmatter_repo(tmp_path / "s", "isActive: hasImage && (fm.published === true || fm.draft !== true)")
    blogs = repo / "site-web" / "blogs"
    (blogs / "ikinci.md").write_text('---\ntitle: "İkinci"\nimage: "/images/blog/umre.webp"\ndraft: true\n---\nM.\n',
                                     encoding="utf-8")
    cfg = sources.detect(repo)[1]
    out = images.put_image_local(repo, "frontmatter_md", cfg, "umre-dualari", WEBP, backup_dir=tmp_path / "y")
    text = (blogs / "umre-dualari.md").read_bytes().decode("utf-8")
    assert out["relocated"] and 'image: "/images/blog/umre-dualari.webp"' in text
    assert "![Telbiye](/images/blog/umre.webp)" in text   # gövde görseline dokunulmaz
    assert text.startswith("\ufeff") and "\r\n" in text
    # TS import (ornekbagis): import yolu "@/..." yazılışıyla değişir.
    krepo = _kurban_repo(tmp_path / "k")
    post = krepo / "src" / "data" / "blog" / "posts" / "aile.ts"
    post.write_bytes(post.read_bytes().replace(b"@/assets/blog/aile.jpg", b"@/assets/blog/adina-bagis.jpg"))
    out = images.put_image_local(krepo, "ts_post_files", sources.detect(krepo)[1], "aile", JPG,
                                 backup_dir=tmp_path / "y")
    assert out["path"] == "src/assets/blog/aile-2.jpg"   # aile.jpg dolu: sıradaki boş ad
    assert b'import coverImage from "@/assets/blog/aile-2.jpg";' in post.read_bytes()


def test_kapagi_klasorden_okuyan_site(tmp_path: Path) -> None:
    repo = _ts_metadata_repo(tmp_path)
    lib = repo / "apps" / "web" / "src" / "lib"
    lib.mkdir(parents=True)
    (lib / "hybrid-blog.ts").write_text("import data from '../data/blog-content.json'", encoding="utf-8")
    hero = "apps/web/public/images/blog/posts/medine-rehberi/medine-rehberi-01-hero.webp"
    got = _needs(repo)
    assert got["medine-rehberi"]["reason"] == "dosya_yok" and got["medine-rehberi"]["cover_file"] == hero
    out = images.put_image_local(repo, "ts_metadata", sources.detect(repo)[1], "medine-rehberi", WEBP,
                                 backup_dir=tmp_path / "y")
    assert out["path"] == hero and out["relocated"] is False and (repo / hero).read_bytes() == WEBP
    assert "medine-rehberi" not in _needs(repo)
    # Klasörden okumayan site (ornekturlar) için varsayılan yol yok.
    (lib / "hybrid-blog.ts").unlink()
    assert "medine-rehberi" not in _needs(repo)


def test_gorselsiz_taslak_yayina_alinmaz_acik_onayla_alinir(tmp_path: Path) -> None:
    repo = _kurban_repo(tmp_path / "r")
    (repo / "src" / "assets" / "blog" / "aile.jpg").write_bytes(b"x")
    cfg = sources.detect(repo)[1]
    out = publish_local(repo, "ts_post_files", cfg, ["aile"], TODAY, confirm=False)
    assert out["publishable"] == [] and "Görsel gerekli" in out["refused"]["aile"]
    assert out["image_blocked"] == ["aile"]
    out = publish_local(repo, "ts_post_files", cfg, ["aile"], TODAY, confirm=False, allow_no_image=True)
    assert out["publishable"] == ["aile"]


# --- API -------------------------------------------------------------------------------------------------------
@pytest.fixture
def site(svc: Services, tmp_path: Path) -> tuple[int, Path]:
    repo = _kurban_repo(tmp_path / "ornekbagis")
    (repo / "src" / "assets" / "blog" / "aile.jpg").write_bytes(b"x")   # adina-bagis kapağının kopyası
    _git(repo, "init", "-b", "main")
    pid = svc.projects.create({"name": "Kurban", "primary_domain": "ornekbagis.com"})["id"]
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    return pid, repo


def test_api_gorsel_gerekli_ve_gorsel_ekle(client: TestClient, svc: Services, site: tuple[int, Path]) -> None:
    pid, repo = site
    assert client.post(f"/api/blog/{pid}/refresh").status_code == 200
    body = client.get(f"/api/blog/{pid}/posts").json()
    by = {p["slug"]: p for p in body["posts"]}
    assert by["aile"]["image"]["state"] == "gerekli" and by["aile"]["image"]["ext"] == ".jpg"
    assert "needs_image" in by["aile"]["flags"]
    pre = client.post(f"/api/blog/{pid}/publish", json={"slugs": ["aile"]}).json()
    assert pre["publishable"] == [] and pre["image_blocked"]
    pre = client.post(f"/api/blog/{pid}/publish", json={"slugs": ["aile"], "allow_no_image": True}).json()
    assert pre["publishable"] == ["aile"]

    bad = client.post(f"/api/blog/{pid}/posts/aile/image", json={"data": "!!!!-not-base64"})
    assert bad.status_code == 400
    r = client.post(f"/api/blog/{pid}/posts/aile/image", json={"data": base64.b64encode(JPG).decode()})
    assert r.status_code == 200, r.text
    assert (repo / "src" / "assets" / "blog" / "aile.jpg").read_bytes() == JPG
    by = {p["slug"]: p for p in client.get(f"/api/blog/{pid}/posts").json()["posts"]}
    assert by["aile"]["image"]["state"] == "tamam" and by["aile"]["image"]["uploaded"]["path"].endswith("aile.jpg")
    assert "needs_image" not in by["aile"]["flags"]
    assert svc.db.scalar("SELECT count(*) FROM audit_logs WHERE action='blog.image'") == 1
    assert list((svc.paths.data / "blog-image-backups").rglob("*aile.jpg"))   # eski kopya yedeklendi
