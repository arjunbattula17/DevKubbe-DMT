# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Proje logosu: projenin kendi deposunda logo/simge görselini bulur (ana sayfa çekirdeği onu parçacıklarla çizer).

Kaynak: masaüstünde projenin yerel repo klasörü; sunucuda GitHub ana dalının salt-okunur kopyası
(`crawl/gitsnapshot`, logo adayları orada içerikle indirilir). Depoya hiçbir şey yazılmaz.

Seçim: dosya adına göre puan (logo > marka > uygulama simgesi > favicon), üçüncü taraf logoları (ödeme, sosyal ağ,
iş ortağı/referans klasörleri) elenir; SVG/PNG tercih edilir. Bulunamazsa proje listede yer almaz (uydurma görsel
yok). Tarama sınırlıdır (derinlik, dosya sayısı, boyut) ve sonuç kısa süre bellekte tutulur.
"""

from __future__ import annotations

import base64
import os
import re
import threading
import time
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pcc.services import Services

MIME = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".ico": "image/x-icon"}
EXT_BONUS = {".svg": 15, ".png": 10, ".webp": 8, ".jpg": 0, ".jpeg": 0, ".ico": -15}
SKIP_DIRS = frozenset({"node_modules", ".next", ".git", "dist", "build", ".turbo", ".vercel", "coverage", "out",
                       "vendor", ".cache", ".nuxt", ".svelte-kit", "__pycache__", ".venv", "venv", "tmp", "temp"})
# Üçüncü taraf logolarını taşıyan klasörler ve adlar (proje logosu değildir).
FOREIGN_DIRS = re.compile(r"partner|client|referans|reference|sponsor|payment|odeme|bank|brands|marka-logolari|"
                          r"social|sosyal|icons?/(social|brand)|flags?|bayrak|airline|havayolu|otel|hotel", re.I)
FOREIGN_NAMES = re.compile(r"visa|master|amex|troy|iyzico|paypal|stripe|google|facebook|instagram|whatsapp|"
                           r"twitter|tiktok|youtube|linkedin|telegram|apple-pay|app-?store|play-?store|"
                           r"tursab|etbis|partner|sponsor|client|placeholder|avatar", re.I)
MAX_DEPTH = 5
MAX_FILES = 25_000
MAX_BYTES = 1_000_000
MIN_BYTES = 64
CACHE_TTL = 600.0
MISS_TTL = 60.0  # "logo yok" kısa tutulur: kopya/depo yenilenince logo hemen görünsün


def score_name(rel: PurePosixPath, size: int | None = None) -> int:
    """Dosyanın proje logosu olma puanı; 0 ya da altı aday değildir."""
    ext = rel.suffix.lower()
    if ext not in MIME:
        return 0
    stem = rel.stem.lower()
    parent = "/".join(rel.parts[:-1]).lower()
    if FOREIGN_DIRS.search(parent) or FOREIGN_NAMES.search(stem):
        return 0
    if "logo" in stem:
        base = 100 + (20 if stem in ("logo", "site-logo", "brand-logo") else 0)
    elif "brand" in stem or "marka" in stem:
        base = 60
    elif stem.startswith(("apple-touch-icon", "android-chrome-512", "icon-512", "logo512")):
        base = 70
    elif stem.startswith(("android-chrome", "icon")) or stem in ("app-icon", "appicon"):
        base = 55
    elif stem.startswith("favicon"):
        base = 40
    else:
        return 0
    s = base + EXT_BONUS[ext] - 2 * len(rel.parts)
    if parent.split("/")[0] in ("public", "app", "static", "assets", "src"):
        s += 8
    if size is not None and ext in (".png", ".webp", ".jpg", ".jpeg"):
        s += min(10, size // 20_000)
    return s


def find_logo(root: Path) -> Path | None:
    """Klasördeki en iyi logo adayı (yoksa None). Sembolik bağlantılar izlenmez."""
    if not root.is_dir():
        return None
    best: tuple[int, str, Path] | None = None
    seen = 0
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath)
        if len(here.parts) - base_depth >= MAX_DEPTH:
            dirnames[:] = []
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in filenames:
            seen += 1
            if seen > MAX_FILES:
                return best[2] if best else None
            p = here / name
            if p.suffix.lower() not in MIME or p.is_symlink():
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if not MIN_BYTES <= size <= MAX_BYTES:
                continue  # sunucu kopyasındaki boş yer tutucu dahil
            rel = PurePosixPath(*p.relative_to(root).parts)
            s = score_name(rel, size)
            if s <= 0:
                continue
            key = (s, str(rel))
            if best is None or (key[0] > best[0]) or (key[0] == best[0] and key[1] < best[1]):
                best = (s, str(rel), p)
    return best[2] if best else None


class ProjectLogos:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._cache: dict[int, tuple[float, str, dict[str, Any] | None]] = {}
        self._lock = threading.Lock()

    def _roots(self, ids: frozenset[int] | None) -> list[dict[str, Any]]:
        if self.svc.cfg.server:
            rows = self.svc.db.query(
                "SELECT p.id, p.name, m.snapshot_path AS root,"
                " m.snapshot_sha || '@' || coalesce(m.snapshot_at, '') AS ver"
                " FROM projects p JOIN repo_mirrors m ON m.project_id=p.id"
                " WHERE p.status != 'archived' AND m.snapshot_sha IS NOT NULL AND m.snapshot_path IS NOT NULL"
                " ORDER BY p.name COLLATE TR")
        else:
            rows = self.svc.db.query(
                "SELECT p.id, p.name, coalesce(nullif(p.local_repo_path, ''),"
                " (SELECT json_extract(c.config_json, '$.path') FROM project_connections c"
                "  WHERE c.project_id=p.id AND c.kind='repo' ORDER BY c.id LIMIT 1)) AS root"
                " FROM projects p WHERE p.status != 'archived' ORDER BY p.name COLLATE TR")
            rows = [{**r, "ver": ""} for r in rows]
        return [r for r in rows if r["root"] and (ids is None or int(r["id"]) in ids)]

    def _one(self, project_id: int, root: str, ver: str = "") -> dict[str, Any] | None:
        """Önbellek anahtarı klasör + (sunucuda) kopyanın commit'i ve kuruluş anı: kopya yeniden kurulunca eski sonuç
        (özellikle "logo yok") hemen bırakılır."""
        now = time.monotonic()
        key = f"{root}|{ver}"
        with self._lock:
            hit = self._cache.get(project_id)
        if hit and hit[1] == key and now - hit[0] < (CACHE_TTL if hit[2] else MISS_TTL):
            return hit[2]
        out: dict[str, Any] | None = None
        path = find_logo(Path(root))
        if path is not None:
            try:
                data = path.read_bytes()
            except OSError:
                data = b""
            if MIN_BYTES <= len(data) <= MAX_BYTES:
                out = {"path": PurePosixPath(*path.relative_to(root).parts).as_posix(),
                       "mime": MIME[path.suffix.lower()], "data": base64.b64encode(data).decode("ascii")}
        with self._lock:
            self._cache[project_id] = (now, key, out)
        return out

    def list(self, ids: frozenset[int] | None) -> list[dict[str, Any]]:
        """Logosu bulunan projeler (görünür olanlar), ada göre sıralı."""
        out = []
        for r in self._roots(ids):
            logo = self._one(int(r["id"]), str(r["root"]), str(r.get("ver") or ""))
            if logo:
                out.append({"project_id": int(r["id"]), "name": r["name"], **logo})
        return out
