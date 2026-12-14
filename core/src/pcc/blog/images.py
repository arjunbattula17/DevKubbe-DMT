# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Blog Merkezi (Faz 70): taslağın kapak görseli gerekli mi ve taslağa görsel ekleme.

Kullanıcı kararı (2026-11-10): görselsiz makale yayınlanmaz. Claude görsel üretmez; taslağa yeni (slug'a dayalı) bir
kapak yolu yazar. Taslak şu durumlarda "görsel gerekli"dir:
- kapak alanı yok ya da dosya diskte yok,
- kapak dosyası başka bir yazıyla AYNI yolda (paylaşılan görsel),
- kapak dosyası başka bir yazının kapağıyla BİREBİR aynı içerikte (geçici kopya).
İçerik karşılaştırması masaüstünde dosya özetiyle (yalnız aynı boyuttaki dosyalar okunur), sunucuda ana dalın
kopyasındaki git nesne kimlikleriyle yapılır (`gitsnapshot.blob_index`; kopyada görselin içeriği yoktur).

Görsel ekleme yalnız taslakta ve yalnız kapak dosyasını yazar: kapak yazıya özgüyse aynı yola, başka yazıyla
paylaşılıyorsa yazının slug'ına dayalı yeni bir yola (kaynakta yalnız kapak değeri değişir). Üzerine yazılan eski
dosya önce yedeklenir (kural 2). Biçim dönüştürme arayüzde yapılır; burada yalnız dosya imzası denetlenir.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from pcc.blog import sources
from pcc.blog.model import DRAFT, BlogSourceError, SourcePost
from pcc.crawl import gitsnapshot
from pcc.timeutil import now_iso

MAX_IMAGE_BYTES = 2_500_000
# Uzantı → (MIME, dosya imzası denetimi)
FORMATS: dict[str, str] = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
NEED_TR = {
    "yok": "Kapak görseli alanı yok",
    "dosya_yok": "Kapak görseli dosyası yok",
    "paylasilan": "Kapak başka bir yazıyla aynı dosyayı kullanıyor",
    "ayni_icerik": "Kapak başka bir yazının görseliyle birebir aynı (geçici görsel)",
}


class ImageError(ValueError):
    """Kullanıcıya gösterilecek Türkçe hata."""


def sniff(data: bytes) -> str | None:
    """Dosya imzasından MIME türü (yalnız desteklenen biçimler)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def content_ids(repo: Path, rels: list[str]) -> dict[str, str]:
    """Görsel yolu → içerik kimliği. Aynı kimlik = aynı içerik. Kimliği bilinmeyen (okunamayan, boş) yol yoktur."""
    index = gitsnapshot.blob_index(repo)
    if index is not None:
        return {r: index[r] for r in rels if r in index}
    by_size: dict[int, list[str]] = defaultdict(list)
    for rel in set(rels):
        try:
            size = (repo / rel).stat().st_size
        except OSError:
            continue
        if size > 0:
            by_size[size].append(rel)
    out: dict[str, str] = {}
    for size, group in by_size.items():
        if len(group) == 1:
            out[group[0]] = f"tek:{size}:{group[0]}"
            continue
        for rel in group:
            try:
                out[rel] = "sha1:" + hashlib.sha1((repo / rel).read_bytes(), usedforsecurity=False).hexdigest()
            except OSError:
                continue
    return out


def needs(adapter: sources.Adapter, posts: list[SourcePost]) -> dict[str, dict[str, Any]]:
    """Taslak slug → {reason, reason_tr, cover_file}. Görseli tamam olan ya da yayındaki yazı listede yoktur;
    kapağı dış adreste olan taslak ölçülemez (listede `reason=None`, "tamam" sayılmaz)."""
    covers = {p.slug: adapter.cover_file(p) for p in posts}
    users: dict[str, set[str]] = defaultdict(set)
    for slug, rel in covers.items():
        if rel:
            users[rel].add(slug)
    # Sunucudaki kopyada görseller boş yer tutucudur (varlık kopyadan, içerik nesne kimliğinden); masaüstünde boş
    # dosya görsel değildir.
    snapshot = gitsnapshot.blob_index(adapter.repo) is not None
    present = [r for r in users if (adapter.repo / r).is_file()
               and (snapshot or (adapter.repo / r).stat().st_size > 0)]
    ids = content_ids(adapter.repo, present)
    same: dict[str, set[str]] = defaultdict(set)
    for rel, cid in ids.items():
        same[cid].add(rel)
    out: dict[str, dict[str, Any]] = {}
    for p in posts:
        if p.status != DRAFT:
            continue
        rel = covers[p.slug]
        reason: str | None
        folder = _folder_target(adapter, p)
        if folder:   # kapağı klasörden okuyan sitede klasör boş: dosya o yola konacak
            rel, reason = folder, "dosya_yok"
        elif not p.cover_image:
            reason = "yok"
        elif rel is None:
            out[p.slug] = {"reason": None, "reason_tr": "Kapak dış adreste; denetlenemedi", "cover_file": None}
            continue
        elif rel not in present:
            reason = "dosya_yok"
        elif len(users[rel]) > 1:
            reason = "paylasilan"
        elif rel in ids and len(same[ids[rel]]) > 1:
            reason = "ayni_icerik"
        else:
            continue
        out[p.slug] = {"reason": reason, "reason_tr": NEED_TR[reason], "cover_file": rel}
    return out


def _folder_target(adapter: sources.Adapter, post: SourcePost) -> str | None:
    """Kapağı klasörden okuyan sitede (ornekumre) kapak o klasörde değilse yazılacak yol; değilse None."""
    default = adapter.default_cover(post)
    if default is None:
        return None
    rel = adapter.cover_file(post)
    return None if rel and PurePosixPath(rel).parent == PurePosixPath(default).parent else default


def target_for(adapter: sources.Adapter, post: SourcePost, reason: str | None) -> tuple[str, bool]:
    """(görselin yazılacağı repo yolu, kapak yolu kaynakta değişecek mi)."""
    folder = _folder_target(adapter, post)
    if folder:
        return folder, False
    rel = adapter.cover_file(post)
    if rel is None:
        raise ImageError("Bu yazının kapak alanı yok ya da dış adreste; görsel eklenemez"
                         " (kapak alanını kaynağa ekleyin)")
    if reason != "paylasilan":
        return rel, False
    old = PurePosixPath(rel)
    ext = old.suffix.lower()
    base = old.parent / f"{post.slug}{ext}"
    candidate, n = base, 2
    while (adapter.repo / str(candidate)).exists():
        candidate = old.parent / f"{post.slug}-{n}{ext}"
        n += 1
    return str(candidate), True


def put_image_local(repo: Path, adapter_name: str, config: dict[str, Any], slug: str, data: bytes, *,
                    backup_dir: Path) -> dict[str, Any]:
    """Taslağın kapak görselini yazar (masaüstünde ya da ajanda). Doğrulama tutmazsa her şey geri alınır."""
    if adapter_name not in sources.ADAPTERS or not sources.ADAPTERS[adapter_name].can_publish:
        raise ImageError("Bu sitede yazılar dosyada değil; görsel DevKubbe'den eklenemez")
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ImageError("Görsel boş ya da çok büyük (en çok 2,5 MB)")
    adapter = sources.build(adapter_name, repo, config)
    try:
        posts = adapter.scan()
    except (OSError, UnicodeDecodeError, BlogSourceError) as exc:
        raise ImageError(f"Blog kaynağı okunamadı: {exc}") from exc
    post = next((p for p in posts if p.slug == slug), None)
    if post is None:
        raise ImageError("Yazı kaynakta bulunamadı")
    if post.status != DRAFT:
        raise ImageError("Görsel yalnız taslak yazıya eklenir")
    need = needs(adapter, posts).get(slug)
    target, relocate = target_for(adapter, post, need["reason"] if need else None)
    ext = PurePosixPath(target).suffix.lower()
    mime = FORMATS.get(ext)
    if mime is None:
        raise ImageError(f"Kapak dosyasının biçimi ({ext or 'uzantısız'}) desteklenmiyor; webp, jpg ya da png olmalı")
    if sniff(data) != mime:
        raise ImageError(f"Gönderilen dosya {ext} biçiminde değil")
    dest = (repo / target).resolve()
    if not dest.is_relative_to(repo.resolve()):
        raise ImageError("Geçersiz görsel yolu")
    edit = adapter.relocate_cover(post, target) if relocate else None
    if relocate and edit is None:
        raise ImageError("Kapak yolu kaynakta değiştirilemedi; görsel eklenmedi")

    backup: Path | None = None
    if dest.is_file() and dest.stat().st_size > 0:
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"{now_iso().replace(':', '').replace('-', '')}-{dest.name}"
        shutil.copy2(dest, backup)
    created = not dest.exists()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".pcc-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, dest)
    try:
        if edit is not None:
            if edit.path.read_bytes() != edit.before:
                raise ImageError(f"Dosya bu arada değişti, yeniden deneyin: {edit.path.name}")
            etmp = edit.path.with_name(edit.path.name + ".pcc-tmp")
            etmp.write_bytes(edit.after)
            os.replace(etmp, edit.path)
        after = next((p for p in adapter.scan() if p.slug == slug), None)
        if after is None or adapter.cover_file(after) != target:
            raise ImageError("Değişiklik doğrulanamadı; görsel geri alındı")
    except (ImageError, OSError, UnicodeDecodeError, BlogSourceError) as exc:
        if edit is not None and edit.path.read_bytes() == edit.after:
            edit.path.write_bytes(edit.before)
        if backup is not None:
            shutil.copy2(backup, dest)
        elif created:
            dest.unlink(missing_ok=True)
        raise exc if isinstance(exc, ImageError) else ImageError(f"Görsel yazılamadı: {type(exc).__name__}") from exc
    return {"path": target, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "relocated": relocate,
            "source_file": edit.path.relative_to(repo).as_posix() if edit is not None else None,
            "backup": backup.name if backup is not None else None}
