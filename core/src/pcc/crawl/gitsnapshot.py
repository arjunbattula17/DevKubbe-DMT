# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GitHub ana dalının salt-okunur kopyası (Faz 43): sunucuda takvim ve blog kaynağı buradan okunur.

Sunucuda proje klasörü yoktur; `.claude/takvim.json` ve blog dosyaları git izlemenin bare kopyasından
(`data/git/<proje>.git`, blobsuz) çıkarılır:
- Metin dosyaları (md, ts, json, yaml…) tek seferde indirilir ve `data/git-snapshot/<proje>/` altına yazılır.
- Diğer dosyalar (görseller vb.) indirilmez; aynı yolda BOŞ yer tutucu dosya açılır: "görsel repoda var mı"
  sorusu doğru yanıtlanır, içerik indirilmez. Tek istisna proje logosu adayları (`pcc.projectlogo.score_name`,
  en çok `MAX_LOGOS` dosya, her biri ≤1 MB): ana sayfa çekirdeği logoyu çizebilsin diye içerikle indirilir.
  Bu kopyaya hiçbir şey yazılmaz/yayına alınmaz (sunucuda Blog Merkezi yayına alma kapalı); her yeni commit'te
  baştan kurulur (PCC'nin kendi önbelleği, kullanıcı verisi değil).
- Pushlanmamış değişiklik görünmez (bilinçli: ekipte doğruluk kaynağı ana daldır).
- Güvenlik: sembolik bağlantı/alt modül atlanır; yol `..`, mutlak yol ya da sürücü harfi içeremez; tar arşivi
  açılmaz, yalnız beklenen yollardaki düz dosyalar okunup tek tek yazılır.
"""

from __future__ import annotations

import io
import json
import shutil
import tarfile
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from pcc.crawl import gitwatch
from pcc.i18n import tr_int
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.services import Services

TEXT_EXT = frozenset({".md", ".mdx", ".markdown", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json", ".yaml",
                      ".yml", ".txt", ".html", ".htm", ".toml"})
SKIP_DIRS = frozenset({"node_modules", ".next", ".git", "dist", "build", ".turbo", ".vercel", "coverage", "out"})
SKIP_NAMES = frozenset({"package-lock.json", "pnpm-lock.yaml", "yarn.lock"})
# Çalışma artığı klasörleri kopyaya hiç girmez (ne içerik ne yer tutucu). 2026-11-20'den beri iki sitede
# (scratch/ altında ~6.700 dosya, 1,3 GB) ve ornekajans/_cache altında 15.000 dosya) sınırı aştığı için kopya
# hiç alınmıyordu; sunucudaki takvim/blog o tarihte donmuştu.
IGNORE_DIRS = frozenset({"scratch", "_cache", ".cache", "tmp", "temp"})
MAX_TEXT_FILES = 8000
MAX_PLACEHOLDERS = 50_000
MAX_FILE_BYTES = 20_000_000
MAX_TOTAL_BYTES = 300_000_000
FETCH_CHUNK = 250           # tek fetch çağrısındaki nesne sayısı (komut satırı sınırı)
ARCHIVE_ARG_CHARS = 20_000  # tek git archive çağrısındaki yol uzunluğu toplamı
MARKER = ".pcc-snapshot.json"
BLOBS = ".pcc-blobs.json"   # Faz 70: görsel dosyası → git nesne kimliği (içerik kopyada yok; aynı görsel denetimi)
IMAGE_EXT = frozenset({".webp", ".jpg", ".jpeg", ".png", ".avif", ".gif", ".svg"})
MAX_LOGOS = 24
# 2: logo adayları içerikle (eski kopya aynı commit'te de yeniden kurulur); 3: görsellerin nesne kimlikleri (BLOBS)
SNAPSHOT_FORMAT = 3


class SnapshotError(RuntimeError):
    pass


def snapshot_dir(svc: Services, slug: str) -> Path:
    return svc.paths.data / "git-snapshot" / slug


def safe_rel(path: str) -> PurePosixPath | None:
    p = PurePosixPath(path)
    if not path or p.is_absolute() or any(part in ("", ".", "..") or ":" in part or "\\" in part
                                          for part in p.parts):
        return None
    return p


def is_text(p: PurePosixPath) -> bool:
    if any(part in SKIP_DIRS for part in p.parts[:-1]) or p.name in SKIP_NAMES:
        return False
    return p.suffix.lower() in TEXT_EXT


def list_tree(mirror: Path, ref: str, env: dict[str, str]) -> list[tuple[str, str, PurePosixPath]]:
    """(mod, oid, yol) — yalnız düz dosyalar (sembolik bağlantı ve alt modül atlanır)."""
    code, out, err = gitwatch.git(["-C", str(mirror), "ls-tree", "-r", "-z", "--full-tree", ref], env=env)
    if code != 0:
        raise SnapshotError(gitwatch._error_tr(err))
    entries = []
    for rec in out.split("\0"):
        if not rec or "\t" not in rec:
            continue
        meta, path = rec.split("\t", 1)
        mode, kind, oid = [*meta.split(" "), "", "", ""][:3]
        rel = safe_rel(path)
        if kind != "blob" or mode not in ("100644", "100755") or rel is None:
            continue
        entries.append((mode, oid, rel))
    return entries


def _fetch_blobs(mirror: Path, oids: list[str], env: dict[str, str]) -> None:
    """Eksik içerikleri toplu indirir (git'in kendi kısmi kopya tamamlama yöntemi); var olanlar için ağ yok."""
    for i in range(0, len(oids), FETCH_CHUNK):
        code, _, err = gitwatch.git(["-C", str(mirror), "-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin",
                                     "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no",
                                     "--filter=blob:none", *oids[i:i + FETCH_CHUNK]], timeout=600, env=env)
        if code != 0:
            raise SnapshotError(gitwatch._error_tr(err))


def _chunks(paths: list[str]) -> list[list[str]]:
    out: list[list[str]] = [[]]
    size = 0
    for p in paths:
        if out[-1] and size + len(p) > ARCHIVE_ARG_CHARS:
            out.append([])
            size = 0
        out[-1].append(p)
        size += len(p) + 12
    return [c for c in out if c]


def _write(dest: Path, rel: PurePosixPath, data: bytes) -> None:
    target = dest.joinpath(*rel.parts)
    root = dest.resolve()
    if root not in target.resolve().parents:
        raise SnapshotError(f"Geçersiz yol: {rel}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def _logo_candidates(entries: list[tuple[str, str, PurePosixPath]]) -> set[PurePosixPath]:
    from pcc.projectlogo import score_name

    scored = [(score_name(rel), str(rel), rel) for _, _, rel in entries
              if not any(part in SKIP_DIRS for part in rel.parts[:-1])]
    scored = sorted((x for x in scored if x[0] > 0), key=lambda x: (-x[0], x[1]))
    return {rel for _, _, rel in scored[:MAX_LOGOS]}


def build(mirror: Path, ref: str, dest: Path, env: dict[str, str]) -> dict[str, Any]:
    """`ref`'in salt-okunur kopyasını `dest`'e kurar (önce geçici klasörde, sonra yer değiştirir)."""
    entries = [e for e in list_tree(mirror, ref, env) if not any(part in IGNORE_DIRS for part in e[2].parts[:-1])]
    logos = _logo_candidates(entries)
    text = [(oid, rel) for _, oid, rel in entries if is_text(rel) or rel in logos]
    other = [rel for _, _, rel in entries if not (is_text(rel) or rel in logos)]
    if len(text) > MAX_TEXT_FILES:
        raise SnapshotError(f"Depoda çok fazla metin dosyası var ({tr_int(len(text))}); kopya alınmadı")
    if len(other) > MAX_PLACEHOLDERS:
        raise SnapshotError(f"Depoda çok fazla dosya var ({tr_int(len(other))}); kopya alınmadı")
    _fetch_blobs(mirror, sorted({oid for oid, _ in text}), env)
    tmp = dest.with_name(dest.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    wanted = {str(rel) for _, rel in text}
    total = written = 0
    for chunk in _chunks(sorted(wanted)):
        code, data, err = gitwatch.git_bytes(["-C", str(mirror), "archive", "--format=tar", ref, "--",
                                              *[f":(literal){p}" for p in chunk]], env=env)
        if code != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            raise SnapshotError(gitwatch._error_tr(err))
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
            for m in tar:
                rel = safe_rel(m.name)
                if not m.isreg() or rel is None or str(rel) not in wanted or m.size > MAX_FILE_BYTES:
                    continue
                if rel in logos and m.size > 1_000_000:
                    _write(tmp, rel, b"")
                    continue
                total += m.size
                if total > MAX_TOTAL_BYTES:
                    shutil.rmtree(tmp, ignore_errors=True)
                    raise SnapshotError("Depodaki metin dosyaları çok büyük; kopya alınmadı")
                f = tar.extractfile(m)
                if f is not None:
                    _write(tmp, rel, f.read())
                    written += 1
    for rel in other:
        _write(tmp, rel, b"")
    blobs = {str(rel): oid for _, oid, rel in entries if rel.suffix.lower() in IMAGE_EXT}
    (tmp / BLOBS).write_text(json.dumps(blobs, ensure_ascii=False), encoding="utf-8")
    (tmp / MARKER).write_text(json.dumps({"ref": ref, "format": SNAPSHOT_FORMAT, "text_files": written,
                                          "placeholders": len(other),
                                          "built_at": now_iso()}, ensure_ascii=False), encoding="utf-8")
    old = dest.with_name(dest.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if dest.exists():
        dest.rename(old)
    tmp.rename(dest)
    shutil.rmtree(old, ignore_errors=True)
    return {"text_files": written, "placeholders": len(other)}


def refresh(svc: Services, project_id: int, slug: str, mirror: Path, head: str, env: dict[str, str]) -> str | None:
    """Kopya eskiyse yeniden kurar; durumu `repo_mirrors.snapshot_*`'a yazar. Hata metni döndürür (yoksa None)."""
    row = svc.db.one("SELECT snapshot_sha, snapshot_path FROM repo_mirrors WHERE project_id=?", (project_id,))
    dest = snapshot_dir(svc, slug)
    if row and row["snapshot_sha"] == head and _marker_format(dest) >= SNAPSHOT_FORMAT:
        return None
    error = None
    try:
        build(mirror, head, dest, env)
    except (SnapshotError, OSError, tarfile.TarError) as exc:
        error = str(exc) if isinstance(exc, SnapshotError) else f"Kopya yazılamadı: {type(exc).__name__}"
    with svc.db.tx() as c:
        if error is None:
            c.execute("UPDATE repo_mirrors SET snapshot_sha=?, snapshot_path=?, snapshot_at=?, snapshot_error=NULL"
                      " WHERE project_id=?", (head, str(dest), now_iso(), project_id))
        else:
            c.execute("UPDATE repo_mirrors SET snapshot_error=? WHERE project_id=?", (error, project_id))
    return error


def _marker_format(dest: Path) -> int:
    try:
        return int(json.loads((dest / MARKER).read_text(encoding="utf-8")).get("format", 1))
    except (OSError, ValueError, AttributeError):
        return 0


def blob_index(path: Path) -> dict[str, str] | None:
    """Kopyadaki görsellerin git nesne kimlikleri (aynı içerik = aynı kimlik). Kopya değilse None; eski biçimli
    kopyada boş sözlük (kimlik bilinmiyor)."""
    if not (path / MARKER).is_file():
        return None
    try:
        data = json.loads((path / BLOBS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def path_for(svc: Services, project_id: int) -> Path | None:
    """Projenin kullanılabilir salt-okunur kopyası (yoksa None)."""
    row = svc.db.one("SELECT snapshot_path FROM repo_mirrors WHERE project_id=? AND snapshot_sha IS NOT NULL",
                     (project_id,))
    if not row or not row["snapshot_path"]:
        return None
    path = Path(row["snapshot_path"])
    return path if (path / MARKER).is_file() else None
