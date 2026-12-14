# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Blog Merkezi servisi: kaynak taraması, canlı veriyle birleştirme, akıllı canlı kontrol ve yayına alma.

- Kaynak her çağrıda yeniden okunur (dosya imzası değişmeyen repo için bellek önbelleği kullanılır).
- Canlı kontrol mevcut 'crawl.pages' işiyle yapılır: tarama bütçesi, robots ve gece penceresi kuralları
  aynen geçerlidir.
- Yayına alma yalnız yerel dosyadaki taslak işaretini ve tarih alanlarını değiştirir; commit/push yapmaz.
  Ölçülmemiş canlı değer None döner (asla 0/uygun gösterilmez).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from pcc.agents import caps
from pcc.agents.hub import AgentCallError, AgentUnavailable, user_id_of
from pcc.blog import images, sources, staging
from pcc.blog import strategy as article_strategy
from pcc.blog.model import DRAFT, PUBLISHED, BlogSourceError, FileEdit, SourcePost, analyze, today_iso
from pcc.context import actor_name, resolve_actor
from pcc.crawl import gitsnapshot
from pcc.localrepo import dirty_paths
from pcc.projects import ProjectError
from pcc.team.access import can_see, visible_projects
from pcc.timeutil import TR_TZ, iso, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

LIVE_MAX_AGE = timedelta(hours=24)
MAX_LIVE_URLS = 2000
MAX_PUBLISH = 200

# Satır rozetleri (arayüz tr.blog.state.* ile eşleşir).
LIVE = "live"
DRAFT_STATE = "draft"
PUSH_PENDING = "push_pending"
MISSING_LIVE = "missing_live"
LIVE_BUT_DRAFT = "live_but_draft"
UNCHECKED = "unchecked"
REDIRECT = "redirect"
LIVE_ERROR = "live_error"
REMOVED = "removed"


def _hash(post: SourcePost) -> str:
    raw = json.dumps([post.status, post.title, post.published_at, post.updated_at, post.cover_image, post.body,
                      post.images, post.links], ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _after(source_date: str | None, checked: Any) -> bool:
    """Kaynaktaki güncelleme tarihi son canlı kontrolden sonra mı? (YYYY-MM-DD ya da ISO; okunamazsa hayır)
    Saatsiz tarih ve PCC'nin yazdığı gece yarısı damgası (`same_format_date`) yalnız günü bildirir: Türkiye takvim
    günüyle karşılaştırılır, aynı gün yapılmış kontrol güncel sayılır (24 saatlik yenileme ayrıca var). UTC gece
    yarısı sayılırsa Türkiye'de 00:00–03:00 arası yapılan kontrol her seferinde eski görünürdü."""
    if not source_date or checked is None:
        return False
    try:
        if "T" not in source_date or source_date[10:] in ("T00:00:00Z", "T00:00:00.000Z"):
            return date.fromisoformat(source_date[:10]) > checked.astimezone(TR_TZ).date()
        when = parse_iso(source_date)
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return bool(when > checked)


SHORT_WORDS = 600
# Filtre/sayaç anahtarları: site kartı, sayfa içi kutucuklar ve tablo filtresi AYNI hesaptan beslenir
# (arayüz tr.blog.tiles.* ve features/blog/blog.ts BlogFilter ile eşleşir).
FLAGS = ("live", "draft", "problem", "push_pending", "missing_live", "broken", "images", "needs_image", "short",
         "orphan", "unchecked")


def _first(*values: Any) -> Any:
    return next((v for v in values if v is not None), None)


def post_flags(x: dict[str, Any]) -> list[str]:
    """Yazının girdiği gruplar. İçerik sayıları önce kaynaktan (yazının kendi içeriği), yoksa canlıdan;
    ölçülmemiş (None) değer hiçbir sorunlu gruba girmez."""
    src = x.get("source") or {}
    live = x.get("live") or {}
    state = x["state"]
    words = _first(src.get("word_count"), live.get("word_count"))
    images = _first(src.get("image_count"), live.get("images"))
    missing_alt = _first(src.get("images_missing_alt"), live.get("images_missing_alt"))
    missing_file = src.get("images_missing_file") or 0
    broken_vals = [v for v in (src.get("broken_links"), live.get("broken_links")) if v is not None]
    flags = []
    if state == LIVE:
        flags.append("live")
    if x["status"] == DRAFT:
        flags.append("draft")
    if state == PUSH_PENDING:
        flags.append("push_pending")
    missing = state in (MISSING_LIVE, LIVE_BUT_DRAFT, LIVE_ERROR)
    if missing:
        flags.append("missing_live")
    if state == UNCHECKED:
        flags.append("unchecked")
    broken = bool(broken_vals) and max(broken_vals) > 0
    if broken:
        flags.append("broken")
    if images == 0 or (missing_alt or 0) > 0 or missing_file > 0:
        flags.append("images")
    if (x.get("image") or {}).get("state") == "gerekli":
        flags.append("needs_image")
    if words is not None and words < SHORT_WORDS:
        flags.append("short")
    if x["status"] == PUBLISHED and live.get("inlinks") == 0:
        flags.append("orphan")
    # Taslağın canlı sayfasındaki noindex beklenen durumdur (site taslağı önizleme olarak gizliyor); sorun değildir.
    if missing or broken or missing_file > 0 or (x["status"] == PUBLISHED and live.get("noindex")):
        flags.append("problem")
    return flags


def _image_info(row: dict[str, Any], analysis: dict[str, Any], upload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Taslağın kapak görseli durumu (Faz 70): `gerekli` / `eklendi` (DevKubbe'den eklendi; sunucuda kopya push'tan
    sonra görür) / `tamam` / `bilinmiyor`. Yayındaki yazı için None. Faz 70'ten önce taranmış yazı bilinmiyor."""
    if row["status"] != DRAFT:
        return None
    if "image_need" not in analysis:
        return {"state": "bilinmiyor", "reason": None, "reason_tr": None, "cover_file": None, "ext": None,
                "uploaded": upload}
    need = analysis["image_need"] or {}
    if not need:
        state = "tamam"
    elif need.get("reason") is None:
        state = "bilinmiyor"
    else:
        state = "eklendi" if upload is not None else "gerekli"
    cover = need.get("cover_file") or row.get("cover_image")
    ext = Path(str(cover)).suffix.lower() if cover else ""
    return {"state": state, "reason": need.get("reason"), "reason_tr": need.get("reason_tr"),
            "cover_file": need.get("cover_file"), "ext": ext or None, "uploaded": upload}


def count_flags(posts: list[dict[str, Any]]) -> dict[str, int]:
    counts = dict.fromkeys(FLAGS, 0)
    for x in posts:
        for f in x["flags"]:
            counts[f] += 1
    return {"all": len(posts), "published": sum(1 for x in posts if x["status"] == PUBLISHED), **counts}


def _norm(path: str | None) -> str | None:
    if not path:
        return None
    return path.rstrip("/") or "/"


def classify_links(analysis: dict[str, Any], live_targets: set[str] | None) -> list[dict[str, Any]]:
    """Kaynaktaki sorunlu bağlantılar, canlı sayfayla karşılaştırılmış hâliyle.

    Siteler yayında olmayan yazıya verilen bağlantıyı çoğu zaman düz metin gösterir (ornekturlar
    `isBlogLinkLive`, ornekbagis `blog:` sözdizimi). Canlı sayfa kontrol edilmiş ve hedefe bağlantı içermiyorsa
    ziyaretçi kırık bağlantı görmez: kayıt `pending` olur (hedef yayına alınınca bağlantı olur) ve kırık sayılmaz.
    Canlı sayfa kontrol edilmemişse (live_targets None) kaynaktaki sınıf olduğu gibi kalır."""
    out = []
    for b in analysis.get("broken_links") or []:
        pending = live_targets is not None and _norm(b.get("target")) not in live_targets
        out.append({**b, "pending": pending})
    return out


class Blog:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._lock = threading.Lock()
        self._cache: dict[int, tuple[tuple[Any, ...], list[SourcePost]]] = {}
        self._staging_cache: dict[int, tuple[tuple[Any, ...], dict[str, Any] | None]] = {}

    # --- proje ve kaynak ---------------------------------------------------------------------------------------
    def _project(self, project_id: int) -> dict[str, Any]:
        row = self.svc.db.one(self.svc.localrepo._SELECT + " WHERE p.id=?", (project_id,))
        if row is None:
            raise ProjectError("Proje bulunamadı")
        extra = self.svc.db.one("SELECT primary_domain, status FROM projects WHERE id=?", (project_id,)) or {}
        hosts = {r["host"].lower() for r in self.svc.db.query(
            "SELECT host FROM project_hosts WHERE project_id=?", (project_id,))}
        primary = (extra.get("primary_domain") or next(iter(sorted(hosts)), "")).lower()
        if primary:
            hosts.add(primary)
        return {**row, "primary_domain": primary, "status": extra.get("status"), "hosts": frozenset(hosts)}

    def _repo(self, p: dict[str, Any]) -> Path | None:
        if self.svc.cfg.server:
            # Sunucuda GitHub ana dalının salt-okunur kopyası okunur (Faz 43); yayına alma isteyenin ajanında (Faz 44).
            return gitsnapshot.path_for(self.svc, p["id"])
        path = p.get("local_repo_path")
        return Path(path) if path and Path(path).is_dir() else None

    def source(self, project_id: int, *, p: dict[str, Any] | None = None, redetect: bool = False) -> dict[str, Any]:
        """Kayıtlı kaynak; yoksa ya da otomatik kipte repo yolu değiştiyse yeniden algılanır. `redetect` (kaynak
        taraması) otomatik kipte her seferinde yeniden algılar: sonradan eklenen dosya (ör. yeni `blog-posts-*.ts`)
        dosya listesine girer. Elle seçilmiş biçimde yalnız o biçimin dosya listesi tazelenir."""
        p = p or self._project(project_id)
        repo = self._repo(p)
        row = self.svc.db.one("SELECT * FROM blog_sources WHERE project_id=?", (project_id,))
        repo_s = str(repo) if repo else None
        if row is not None and redetect and row["mode"] == "manual" and repo and row["adapter"] != "crawl_only":
            cls = sources.ADAPTERS.get(row["adapter"])
            try:
                cfg = cls.detect(repo) if cls else None
            except OSError:
                cfg = None
            if cfg is not None and json.loads(row["config_json"]) != cfg:
                with self.svc.db.tx() as c:
                    c.execute("UPDATE blog_sources SET config_json=?, detected_at=? WHERE project_id=?",
                              (json.dumps(cfg, ensure_ascii=False), now_iso(), project_id))
                row = self.svc.db.one("SELECT * FROM blog_sources WHERE project_id=?", (project_id,))
        if row is None or (row["mode"] == "auto" and (redetect or row["repo_path"] != repo_s
                                                       or row["adapter"] == "crawl_only")):
            adapter, cfg = sources.detect(repo)
            if row is None or row["adapter"] != adapter or json.loads(row["config_json"]) != cfg \
                    or row["repo_path"] != repo_s:
                now = now_iso()
                with self.svc.db.tx() as c:
                    c.execute("INSERT INTO blog_sources(project_id, adapter, config_json, mode, repo_path, detected_at)"
                              " VALUES (?,?,?,'auto',?,?) ON CONFLICT(project_id) DO UPDATE SET"
                              " adapter=excluded.adapter, config_json=excluded.config_json,"
                              " repo_path=excluded.repo_path, detected_at=excluded.detected_at",
                              (project_id, adapter, json.dumps(cfg, ensure_ascii=False), repo_s, now))
                row = self.svc.db.one("SELECT * FROM blog_sources WHERE project_id=?", (project_id,))
        assert row is not None
        row["config"] = json.loads(row.pop("config_json"))
        return row

    def _adapter(self, src: dict[str, Any], p: dict[str, Any]) -> sources.Adapter:
        return sources.build(src["adapter"], self._repo(p), src["config"])

    def set_source(self, project_id: int, adapter: str, *, actor: str = "kullanici") -> dict[str, Any]:
        """Kullanıcının seçtiği biçim ('auto' = yeniden otomatik algıla)."""
        p = self._project(project_id)
        repo = self._repo(p)
        if adapter == "auto":
            with self.svc.db.tx() as c:
                c.execute("DELETE FROM blog_sources WHERE project_id=?", (project_id,))
            self._cache.pop(project_id, None)
            src = self.source(project_id, p=p)
        else:
            cls = sources.ADAPTERS.get(adapter)
            if cls is None:
                raise ProjectError("Bilinmeyen kaynak biçimi")
            cfg: dict[str, Any] | None = {} if cls is sources.CrawlOnly else (cls.detect(repo) if repo else None)
            if cfg is None:
                raise ProjectError("Projenin klasöründe bu biçimde blog dosyaları bulunamadı")
            with self.svc.db.tx() as c:
                c.execute("INSERT INTO blog_sources(project_id, adapter, config_json, mode, repo_path, detected_at)"
                          " VALUES (?,?,?,'manual',?,?) ON CONFLICT(project_id) DO UPDATE SET adapter=excluded.adapter,"
                          " config_json=excluded.config_json, mode='manual', repo_path=excluded.repo_path,"
                          " detected_at=excluded.detected_at",
                          (project_id, adapter, json.dumps(cfg, ensure_ascii=False), str(repo) if repo else None,
                           now_iso()))
            self._cache.pop(project_id, None)
            src = self.source(project_id, p=p)
        self.svc.audit.record("blog.source", f"{p['name']}: blog kaynağı ayarlandı ({src['adapter']})",
                              actor_type="user", actor=actor, entity_type="project", entity_id=project_id,
                              project_id=project_id, details={"adapter": src["adapter"], "mode": src["mode"]})
        return src

    # --- kaynak taraması -----------------------------------------------------------------------------------------
    def _fingerprint(self, adapter: sources.Adapter) -> tuple[Any, ...]:
        """Kaynak dosyaların (yol, boyut, mtime) özeti: değişmediyse önceki ayrıştırma kullanılır."""
        out: list[Any] = [adapter.name, json.dumps(adapter.config, sort_keys=True)]
        for key in ("ts", "dir", "content_dir", "index", "content_json", "unlisted_file", "files"):
            val = adapter.config.get(key)
            for rel in (val if isinstance(val, list) else [val] if val else []):
                path = adapter.repo / rel
                try:
                    if path.is_dir():
                        with os.scandir(path) as it:
                            out.extend((e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in it)
                    elif path.is_file():
                        st = path.stat()
                        out.append((rel, st.st_size, st.st_mtime_ns))
                except OSError:
                    out.append((rel, None))
        return tuple(out)

    def _scan_source(self, project_id: int, adapter: sources.Adapter) -> list[SourcePost]:
        fp = self._fingerprint(adapter)
        cached = self._cache.get(project_id)
        if cached and cached[0] == fp:
            return cached[1]
        posts = adapter.scan()
        self._cache[project_id] = (fp, posts)
        return posts

    def _live_paths(self, project_id: int) -> dict[str, dict[str, Any]]:
        rows = self.svc.db.query(
            "SELECT p.id, p.url, p.path, p.state, p.last_status, p.last_checked_at, p.first_seen_at, p.inlinks,"
            " p.in_sitemap, p.in_gsc, p.page_type, p.last_error, s.fields_json, s.fetched_at FROM pages p"
            " LEFT JOIN page_snapshots s ON s.id=p.current_snapshot_id WHERE p.project_id=?", (project_id,))
        # Aynı yolun birden çok adresi olabilir (/blog/x ve /blog/x/ → 308). Çalışan sayfa yönlendirme
        # kaydından, sonunda eğik çizgi olmayan adres olandan önce gelir; sıra veritabanına bağlı kalmaz.
        rank = {"ok": 0, "error": 1, "removed": 2, "redirect": 3}
        out: dict[str, dict[str, Any]] = {}
        for r in sorted(rows, key=lambda r: (rank.get(r["state"], 4), r["path"] != _norm(r["path"]), r["id"])):
            out.setdefault(_norm(r["path"]) or "/", r)
        return out

    def scan(self, project_id: int) -> dict[str, Any]:
        """Kaynağı okur, analiz eder, blog_posts'u günceller. Ağ kullanmaz."""
        with self._lock:
            p = self._project(project_id)
            src = self.source(project_id, p=p, redetect=True)
            adapter = self._adapter(src, p)
            now = now_iso()
            if adapter.name == "crawl_only":
                with self.svc.db.tx() as c:
                    c.execute("UPDATE blog_sources SET last_scan_at=?, last_error=NULL WHERE project_id=?",
                              (now, project_id))
                return {"adapter": adapter.name, "posts": 0, "error": None}
            try:
                posts = self._scan_source(project_id, adapter)
            except (OSError, UnicodeDecodeError, BlogSourceError) as exc:
                msg = str(exc) if isinstance(exc, BlogSourceError) else f"Kaynak okunamadı: {type(exc).__name__}"
                with self.svc.db.tx() as c:
                    c.execute("UPDATE blog_sources SET last_scan_at=?, last_error=? WHERE project_id=?",
                              (now, msg, project_id))
                return {"adapter": adapter.name, "posts": 0, "error": msg}
            known = {_norm(x.url_path) or "": x.status for x in posts}
            live = {k: v["last_status"] for k, v in self._live_paths(project_id).items()
                    if v["state"] in ("ok", "removed", "error")}
            public = adapter.public_dir()
            need = images.needs(adapter, posts)   # Faz 70: taslağın kapak görseli gerekli mi (her taramada)
            existing = {r["slug"]: r for r in self.svc.db.query(
                "SELECT slug, status, source_hash, removed_at FROM blog_posts WHERE project_id=?", (project_id,))}
            seen: set[str] = set()
            with self.svc.db.tx() as c:
                for post in posts:
                    if post.slug in seen:
                        continue
                    seen.add(post.slug)
                    a = analyze(post, hosts=p["hosts"], known_paths=known, public_dir=public, live_paths=live)
                    # Görsel dosya denetimi yayına almadaki denetimle aynı olsun (kapak ve src/assets dahil).
                    a["images_missing_file"] = adapter.missing_images(post)
                    a["image_need"] = need.get(post.slug)
                    if not adapter.content_complete:
                        for k in ("word_count", "image_count", "images_missing_alt", "internal_links",
                                  "internal_unique", "external_links", "headings", "has_faq"):
                            a[k] = None
                    old = existing.get(post.slug)
                    changed_at = now if old is None or old["status"] != post.status else None
                    c.execute(
                        "INSERT INTO blog_posts(project_id, slug, title, status, published_at, updated_at, url_path,"
                        " source_file, cover_image, source_hash, word_count, image_count, internal_links, broken_links,"
                        " analysis_json, notes_json, first_seen_at, last_seen_at, status_changed_at, removed_at)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)"
                        " ON CONFLICT(project_id, slug) DO UPDATE SET title=excluded.title, status=excluded.status,"
                        " published_at=excluded.published_at, updated_at=excluded.updated_at,"
                        " url_path=excluded.url_path, source_file=excluded.source_file,"
                        " cover_image=excluded.cover_image, source_hash=excluded.source_hash,"
                        " word_count=excluded.word_count, image_count=excluded.image_count,"
                        " internal_links=excluded.internal_links, broken_links=excluded.broken_links,"
                        " analysis_json=excluded.analysis_json, notes_json=excluded.notes_json,"
                        " last_seen_at=excluded.last_seen_at, removed_at=NULL,"
                        " status_changed_at=coalesce(?, blog_posts.status_changed_at)",
                        (project_id, post.slug, post.title, post.status, post.published_at, post.updated_at,
                         post.url_path, post.source_file, post.cover_image, _hash(post), a["word_count"],
                         a["image_count"], a["internal_links"], sum(1 for b in a["broken_links"] if b["certain"]),
                         json.dumps(a, ensure_ascii=False), json.dumps(post.notes, ensure_ascii=False), now, now,
                         None if old is None else changed_at, changed_at if old is not None else None))
                gone = [s for s, r in existing.items() if s not in seen and not r["removed_at"]]
                for slug in gone:
                    c.execute("UPDATE blog_posts SET removed_at=? WHERE project_id=? AND slug=?",
                              (now, project_id, slug))
                c.execute("UPDATE blog_sources SET last_scan_at=?, last_error=NULL WHERE project_id=?",
                          (now, project_id))
            return {"adapter": adapter.name, "posts": len(seen), "error": None, "removed": len(gone)}

    # --- hazırlık taslakları (sitenin blog sistemi dışında) ------------------------------------------------------
    def staging(self, project_id: int, *, p: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Hazırlık klasöründeki yazılar ve mükerrerlik denetimi (bkz. pcc.blog.staging). Klasör yoksa None.
        Taslak dosyaları, taranmış sayfalar ve kaynak yazılar değişmedikçe önceki sonuç kullanılır."""
        p = p or self._project(project_id)
        repo = self._repo(p)
        dirs = staging.find_dirs(repo)
        if repo is None or not dirs:
            self._staging_cache.pop(project_id, None)
            return None
        marker = self.svc.db.one(
            "SELECT (SELECT count(*) FROM pages WHERE project_id=:p) AS n, (SELECT max(last_checked_at) FROM pages"
            " WHERE project_id=:p) AS c, (SELECT count(*) FROM blog_posts WHERE project_id=:p) AS b,"
            " (SELECT max(status_changed_at) FROM blog_posts WHERE project_id=:p) AS s", {"p": project_id}) or {}
        key = (str(repo), staging.fingerprint(repo, dirs), tuple(marker.values()))
        cached = self._staging_cache.get(project_id)
        if cached and cached[0] == key:
            return cached[1]
        drafts = staging.scan(repo, dirs)
        existing: list[dict[str, Any]] = []
        for r in self.svc.db.query(
                "SELECT p.url, p.path, p.state, s.fields_json FROM pages p LEFT JOIN page_snapshots s"
                " ON s.id=p.current_snapshot_id WHERE p.project_id=? AND p.state IN ('ok', 'redirect', 'removed')",
                (project_id,)):
            f = json.loads(r["fields_json"]) if r["fields_json"] else {}
            existing.append({"url": r["url"], "path": r["path"], "title": f.get("title") or f.get("h1"),
                             "kind": {"ok": "live", "redirect": "redirect", "removed": "removed"}[r["state"]]})
        base = f"https://{p['primary_domain']}" if p["primary_domain"] else ""
        for r in self.svc.db.query("SELECT title, url_path, status FROM blog_posts WHERE project_id=?"
                                   " AND removed_at IS NULL AND url_path IS NOT NULL", (project_id,)):
            existing.append({"url": f"{base}{r['url_path']}" if base else None, "path": r["url_path"],
                             "title": r["title"], "kind": "source_draft" if r["status"] == DRAFT else "source"})
        # Canlı sayfa aynı yolun kaynak kaydından önce gelsin (eşleşmede canlı adres ve başlık görünür).
        existing.sort(key=lambda e: e["kind"] not in ("live", "redirect", "removed"))
        checks = staging.compare(drafts, existing)
        items = []
        counts = {"all": len(drafts), "same_slug": 0, "similar": 0, "new": 0, "unchecked": 0}
        for d in drafts:
            check = checks.get(d.slug)
            counts[check["kind"] if check else "unchecked"] += 1
            items.append({"slug": d.slug, "title": d.title, "titles": d.titles, "langs": d.langs, "files": d.files,
                          "word_count": d.word_count, "keyword": d.keyword, "notes": d.notes,
                          "modified_at": iso(datetime.fromtimestamp(d.modified_at, UTC)) if d.modified_at else None,
                          "check": check})
        result = {"dirs": dirs, "counts": counts, "items": items}
        self._staging_cache[project_id] = (key, result)
        return result

    def _staging_safe(self, project_id: int, p: dict[str, Any]) -> dict[str, Any] | None:
        """Hazırlık klasörü okunamazsa yazı listesi bozulmaz; hata bölümde gösterilir."""
        try:
            return self.staging(project_id, p=p)
        except (OSError, UnicodeDecodeError, BlogSourceError) as exc:
            msg = str(exc) if isinstance(exc, BlogSourceError) else f"Hazırlık klasörü okunamadı: {type(exc).__name__}"
            return {"dirs": [], "counts": None, "items": [], "error": msg}

    # --- listeleme -----------------------------------------------------------------------------------------------
    def _git_state(self, p: dict[str, Any]) -> dict[str, Any]:
        if self.svc.cfg.server:
            # Kopya ana dalın son push'udur: kopyadan sonra ajanda yayına alınan yazı kopyada hâlâ taslaktır.
            row = self.svc.db.one("SELECT snapshot_at FROM repo_mirrors WHERE project_id=?"
                                  " AND snapshot_sha IS NOT NULL", (p["id"],))
            return {"dirty": set(), "ahead": 0, "snapshot_at": row["snapshot_at"] if row else None}
        if not self._repo(p):
            return {"dirty": set(), "ahead": 0}
        st = self.svc.localrepo.status(p)
        return {"dirty": {f.strip('"').split(" -> ")[-1] for f in st.get("dirty_files") or []},
                "ahead": int(st.get("ahead") or 0), "dirty_count": st.get("dirty_count", 0)}

    @staticmethod
    def _live_info(page: dict[str, Any] | None) -> dict[str, Any] | None:
        if page is None:
            return None
        f = json.loads(page["fields_json"]) if page.get("fields_json") else {}
        schema = f.get("schema") or []
        published = next((s.get("datePublished") for s in schema if isinstance(s, dict) and s.get("datePublished")),
                          None)
        imgs = f.get("images_count") or {}
        links = f.get("links_count") or {}
        robots = f"{f.get('robots') or ''} {f.get('x_robots') or ''}".lower()
        checked = bool(page["last_checked_at"] and page.get("fields_json"))
        return {
            "page_id": page["id"], "url": page["url"], "state": page["state"], "status": page["last_status"],
            "last_checked_at": page["last_checked_at"], "first_seen_at": page["first_seen_at"],
            "inlinks": page["inlinks"] if checked else None, "in_sitemap": bool(page["in_sitemap"]),
            "in_gsc": bool(page["in_gsc"]), "error": page["last_error"],
            "word_count": f.get("word_count"), "images": imgs.get("total"),
            "images_missing_alt": imgs.get("missing_alt"),
            "internal_links": links.get("internal"), "external_links": links.get("external"),
            "title": f.get("title"), "description": f.get("description"), "h1": f.get("h1"),
            "canonical": f.get("canonical"), "date_published": published, "noindex": "noindex" in robots,
            "headings": len(f.get("headings") or []) if f else None,
        }

    def _broken_live(self, page_ids: list[int]) -> dict[int, int]:
        if not page_ids:
            return {}
        out: dict[int, int] = {}
        for i in range(0, len(page_ids), 500):
            chunk = page_ids[i:i + 500]
            marks = ",".join("?" * len(chunk))
            for r in self.svc.db.query(
                    f"SELECT l.source_page_id AS pid, count(*) AS n FROM links l JOIN pages t ON t.id=l.target_page_id"  # noqa: S608
                    f" WHERE l.source_page_id IN ({marks}) AND l.internal=1 AND (t.state='removed'"
                    f" OR t.last_status BETWEEN 400 AND 499) GROUP BY l.source_page_id", chunk):
                # 5xx geçici sunucu hatasıdır: hedef "kaldırıldı" sayılmaz, bağlantı kırık sayılmaz.
                out[r["pid"]] = r["n"]
        return out

    def _live_link_targets(self, page_ids: list[int]) -> dict[int, set[str]]:
        """Canlı sayfaların iç bağlantı hedefleri (normalleştirilmiş yol)."""
        out: dict[int, set[str]] = {pid: set() for pid in page_ids}
        for i in range(0, len(page_ids), 500):
            chunk = page_ids[i:i + 500]
            marks = ",".join("?" * len(chunk))
            for r in self.svc.db.query(
                    f"SELECT source_page_id AS pid, target_url FROM links WHERE source_page_id IN ({marks})"  # noqa: S608
                    " AND internal=1", chunk):
                path = _norm(unquote(urlsplit(r["target_url"]).path))
                if path:
                    out[r["pid"]].add(path)
        return out

    def _state(self, post: dict[str, Any], live: dict[str, Any] | None, git: dict[str, Any],
               published_by_pcc: str | None) -> str:
        ok = live is not None and live["state"] == "ok" and 200 <= (live["status"] or 0) < 400
        if post.get("removed_at"):
            return REMOVED
        if post["status"] == DRAFT:
            snapshot_at = git.get("snapshot_at")
            if published_by_pcc and snapshot_at and parse_iso(published_by_pcc) > parse_iso(snapshot_at):
                return PUSH_PENDING
            # Canlıda açılan ama noindex taslak sitenin önizlemesidir (Google'a çıkmaz): "canlıda taslak" değildir.
            return LIVE_BUT_DRAFT if ok and live is not None and not live.get("noindex") else DRAFT_STATE
        if ok:
            return LIVE
        if live is not None and live["state"] == "redirect":
            return REDIRECT
        if live is not None and live["last_checked_at"] and ((live["status"] or 0) >= 500
                                                             or not live["status"]):
            return LIVE_ERROR   # geçici sunucu hatası: "canlıda yok" sayılmaz
        if post.get("source_file") and (post["source_file"] in git["dirty"]
                                        or (published_by_pcc and git["ahead"] > 0)):
            return PUSH_PENDING
        if published_by_pcc and (live is None or not live["last_checked_at"]
                                 or parse_iso(live["last_checked_at"]) < parse_iso(published_by_pcc)):
            return PUSH_PENDING if git["dirty"] or git["ahead"] else UNCHECKED
        if live is None or not live["last_checked_at"]:
            return UNCHECKED
        return MISSING_LIVE

    def crawl_rows(self, project_id: int, *, include_removed: bool = False,
                   pages: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """Veritabanlı sitenin (crawl_only) yazıları: kaynak okunamaz, taranmış blog sayfalarından çıkarılır."""
        if pages is None:
            pages = self._live_paths(project_id)
        rows: list[dict[str, Any]] = []
        taken: set[str] = set()
        # Kısa yol önce: /blog/x "x" adını alır, dil kopyası /en/blog/x "en/blog/x" olur (ad benzersiz kalır).
        for path, pg in sorted(pages.items(), key=lambda kv: (kv[0].count("/"), kv[0])):
            if pg["page_type"] != "blog_article" or pg["state"] in ("excluded", "redirect"):
                continue
            # Sitede kaldırılmış (404/410) yazı kaynak sitede de yoktur: "Kaldırıldı", sorun sayılmaz.
            removed_at = (pg["last_checked_at"] or pg["first_seen_at"]) if pg["state"] == "removed" else None
            slug = path.rsplit("/", 1)[-1]
            if slug in taken:
                slug = path.strip("/")
            taken.add(slug)   # ad, kaldırılanlar listelenmese de aynı kalsın (ayrıntı penceresi aynı yazıyı açar)
            if removed_at and not include_removed:
                continue
            f = json.loads(pg["fields_json"]) if pg.get("fields_json") else {}
            rows.append({"slug": slug, "title": f.get("title") or path, "status": PUBLISHED,
                         "published_at": None, "updated_at": None, "url_path": path, "source_file": None,
                         "cover_image": None, "word_count": None, "image_count": None, "internal_links": None,
                         "broken_links": None, "analysis_json": "{}", "notes_json": "[]",
                         "first_seen_at": pg["first_seen_at"], "status_changed_at": None, "removed_at": removed_at})
        return rows

    def posts(self, project_id: int, *, include_removed: bool = False) -> dict[str, Any]:
        p = self._project(project_id)
        src = self.source(project_id, p=p)
        pages = self._live_paths(project_id)
        base = f"https://{p['primary_domain']}" if p["primary_domain"] else ""
        rows: list[dict[str, Any]]
        if src["adapter"] == "crawl_only":
            rows = self.crawl_rows(project_id, include_removed=include_removed, pages=pages)
        else:
            rows = self.svc.db.query("SELECT * FROM blog_posts WHERE project_id=? AND (? OR removed_at IS NULL)",
                                     (project_id, int(include_removed)))
        log = {r["slug"]: r["at"] for r in self.svc.db.query(
            "SELECT slug, max(created_at) AS at FROM blog_publish_log WHERE project_id=? GROUP BY slug", (project_id,))}
        git = self._git_state(p) if src["adapter"] != "crawl_only" else {"dirty": set(), "ahead": 0}
        live_by_post = {r["slug"]: self._live_info(pages.get(_norm(r["url_path"]) or "")) for r in rows}
        checked_ids = [v["page_id"] for v in live_by_post.values() if v and v["last_checked_at"]]
        broken = self._broken_live(checked_ids)
        targets = self._live_link_targets(checked_ids) if src["adapter"] != "crawl_only" else {}
        uploads = self._uploads(project_id)
        out = []
        for r in rows:
            live = live_by_post[r["slug"]]
            if live is not None:
                live["broken_links"] = broken.get(live["page_id"], 0) if live["last_checked_at"] else None
            analysis = json.loads(r.pop("analysis_json") or "{}")
            links = classify_links(analysis, targets.get(live["page_id"]) if live else None)
            out.append({
                **{k: r[k] for k in ("slug", "title", "status", "published_at", "updated_at", "url_path",
                                     "source_file", "cover_image", "first_seen_at", "status_changed_at", "removed_at")},
                "url": f"{base}{r['url_path']}" if base and r["url_path"] else None,
                "notes": json.loads(r.pop("notes_json") or "[]"),
                "source": {"word_count": r["word_count"], "image_count": r["image_count"],
                           "internal_links": r["internal_links"],
                           "broken_links": sum(1 for b in links if b.get("certain") and not b["pending"]),
                           "images_missing_alt": analysis.get("images_missing_alt"),
                           "images_missing_file": len(analysis.get("images_missing_file") or []),
                           "broken_uncertain": sum(1 for b in links if not b.get("certain") and not b["pending"]),
                           "pending_links": sum(1 for b in links if b["pending"]),
                           "external_links": analysis.get("external_links"), "headings": analysis.get("headings"),
                           "has_faq": analysis.get("has_faq"), "title_len": analysis.get("title_len"),
                           "description_len": analysis.get("description_len")} if src["adapter"] != "crawl_only"
                else None,
                "live": live,
                "image": _image_info(r, analysis, uploads.get(r["slug"])) if src["adapter"] != "crawl_only" else None,
                "published_by_pcc_at": log.get(r["slug"]),
                "state": self._state(r, live, git, log.get(r["slug"])),
            })
        out.sort(key=lambda x: (x["published_at"] or x["first_seen_at"] or ""), reverse=True)
        for x in out:
            x["flags"] = post_flags(x)
        return {"project": {"id": p["id"], "name": p["name"], "domain": p["primary_domain"]},
                "source": {k: src[k] for k in ("adapter", "mode", "repo_path", "last_scan_at", "last_error",
                                               "last_live_check_at", "last_live_job_id")}
                | {"can_publish": self._can_publish_here(p, src["adapter"]),
                   "label": sources.ADAPTERS[src["adapter"]].label_tr, "config": src["config"]},
                "live_job": self._job(src.get("last_live_job_id")),
                "git": {"dirty_count": git.get("dirty_count", 0), "ahead": git["ahead"]},
                "counts": count_flags(out), "posts": out, "staging": self._staging_safe(project_id, p)}

    # --- görsel ekleme (Faz 70) -----------------------------------------------------------------------------------
    def _uploads(self, project_id: int) -> dict[str, dict[str, Any]]:
        """Yazı → DevKubbe'den eklenen son görsel."""
        rows = self.svc.db.query(
            "SELECT slug, path, created_at, created_by, agent_name FROM blog_image_uploads WHERE project_id=?"
            " ORDER BY id", (project_id,))
        return {r["slug"]: r for r in rows}

    def put_image(self, project_id: int, slug: str, data_b64: str, *, actor: str = "kullanici") -> dict[str, Any]:
        """Taslağın kapak görselini yazar (yalnız görsel dosyası; kapak başka yazıyla paylaşılıyorsa kapak değeri).
        Sunucuda isteyenin bilgisayarındaki çalışma kopyasına ajanla yazılır; push kullanıcıdadır."""
        try:
            data = base64.b64decode(data_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ProjectError("Görsel okunamadı") from exc
        if not data or len(data) > images.MAX_IMAGE_BYTES:
            raise ProjectError("Görsel boş ya da çok büyük (en çok 2,5 MB)")
        p = self._visible_project(project_id)
        src = self.source(project_id, p=p)
        if not sources.ADAPTERS[src["adapter"]].can_publish:
            raise ProjectError("Bu sitede yazılar dosyada değil; görsel DevKubbe'den eklenemez")
        info: dict[str, Any] = {}
        if self.svc.cfg.server:
            try:
                out = self.svc.hub.call(
                    "blog.put_image", {"slug": p["slug"], "adapter": src["adapter"], "config": src["config"],
                                       "post": slug, "data": data_b64},
                    needs=(caps.repo_cap(p["slug"]),), user_id=self._agent_user(),
                    title_tr=f"{p['name']}: taslağa görsel ekleme", timeout=120, claim_wait=20,
                    on_claimed=info.update)
            except (AgentUnavailable, AgentCallError) as exc:
                raise ProjectError(str(exc)) from exc
        else:
            repo = self._repo(p)
            if repo is None:
                raise ProjectError("Projenin klasörü bulunamadı")
            try:
                out = images.put_image_local(repo, src["adapter"], src["config"], slug, data,
                                             backup_dir=self.svc.paths.data / "blog-image-backups" / p["slug"])
            except images.ImageError as exc:
                raise ProjectError(str(exc)) from exc
        now = now_iso()
        with self.svc.db.tx() as c:
            c.execute("INSERT INTO blog_image_uploads(project_id, slug, path, sha256, bytes, relocated, created_at,"
                      " created_by, agent_name) VALUES (?,?,?,?,?,?,?,?,?)",
                      (project_id, slug, str(out["path"]), str(out["sha256"]), int(out["bytes"]),
                       int(bool(out["relocated"])), now, resolve_actor(actor), info.get("name")))
        where = f" ({info['name']} bilgisayarında)" if info.get("name") else ""
        self.svc.audit.record("blog.image",
                              f"{p['name']}: {slug} taslağına kapak görseli eklendi{where} (push bekliyor)",
                              actor_type="user", actor=actor, entity_type="project", entity_id=project_id,
                              project_id=project_id, risk="B",
                              details={"slug": slug, "path": out["path"], "bytes": out["bytes"],
                                       "relocated": out["relocated"], "source_file": out.get("source_file"),
                                       "backup": out.get("backup"), "ajan": info.get("name")})
        self._cache.pop(project_id, None)
        self.scan(project_id)
        self.svc.bus.publish("blog.refreshed", {"project_id": project_id})
        return {**out, "agent_name": info.get("name"), "created_at": now}

    # --- makale stratejisi (Faz 70) ------------------------------------------------------------------------------
    def _strategy_state(self, p: dict[str, Any]) -> dict[str, Any]:
        repo = self._repo(p)
        text = article_strategy.read_file(repo) if repo else None
        draft = self.svc.db.one("SELECT * FROM blog_strategy_drafts WHERE project_id=?", (p["id"],))
        if draft is not None and text is not None and article_strategy.sha(text) == draft["sha256"]:
            with self.svc.db.tx() as c:   # push edildi: kopya aynı içeriği gösteriyor
                c.execute("DELETE FROM blog_strategy_drafts WHERE project_id=? AND sha256=?",
                          (p["id"], draft["sha256"]))
            draft = None
        content = draft["content"] if draft is not None else text
        chk = article_strategy.check(content) if content is not None else None
        state = chk["quality"] if chk is not None else "repo_yok" if repo is None else "yok"
        return {"project_id": p["id"], "name": p["name"], "slug": p["slug"], "domain": p["primary_domain"],
                "state": state, "content": content, "check": chk, "pending": draft is not None,
                "pending_at": draft["saved_at"] if draft else None, "pending_by": draft["saved_by"] if draft else None,
                "source": "kopya" if self.svc.cfg.server else "yerel", "can_edit": self._can_edit_strategy(p)}

    def strategy_text(self, project_id: int) -> str | None:
        """Projenin geçerli makale stratejisi metni (push bekleyen kayıt önce); yoksa None. Üyelik denetimi yapmaz:
        yalnız çekirdek içi kullanım (Gündem Radarı değerlendirmesi)."""
        try:
            return self._strategy_state(self._project(project_id))["content"]
        except ProjectError:
            return None

    def _can_edit_strategy(self, p: dict[str, Any]) -> bool:
        if not self.svc.cfg.server:
            return self._repo(p) is not None
        uid = self._agent_user()
        return uid is not None and self.svc.hub.can_serve((caps.repo_cap(p["slug"]),), user_id=uid)

    def strategies(self) -> list[dict[str, Any]]:
        """Görünür tüm etkin projelerin makale stratejisi durumu (içerik olmadan)."""
        allowed = visible_projects(self.svc.db)
        out = []
        for pr in self.svc.db.query("SELECT id FROM projects WHERE status != 'archived' ORDER BY name COLLATE TR"):
            if allowed is not None and int(pr["id"]) not in allowed:
                continue
            try:
                st = self._strategy_state(self._project(pr["id"]))
            except ProjectError:
                continue
            chk = st.pop("check")
            st.pop("content")
            st["missing"] = len(chk["missing"]) if chk else None
            st["words"] = chk["words"] if chk else None
            st["updated"] = chk["updated"] if chk else None
            out.append(st)
        return out

    def _visible_project(self, project_id: int) -> dict[str, Any]:
        """Faz 70 uç noktaları: proje üyeliği (Faz 42) — görmediği projeyi kullanıcı bulamaz."""
        if not can_see(self.svc.db, project_id):
            raise ProjectError("Proje bulunamadı")
        return self._project(project_id)

    def strategy(self, project_id: int) -> dict[str, Any]:
        p = self._visible_project(project_id)
        return {**self._strategy_state(p), "filename": article_strategy.FILENAME,
                "sections": list(article_strategy.SECTIONS), "min_words": article_strategy.MIN_WORDS,
                "template": strategy_template(p["name"])}

    def save_strategy(self, project_id: int, content: str, *, actor: str = "kullanici") -> dict[str, Any]:
        """MAKALE-STRATEJISI.md'yi yazar (masaüstünde proje klasörüne, sunucuda kaydedenin ajanıyla). Commit yok."""
        try:
            text = article_strategy.validate(content)
        except article_strategy.StrategyError as exc:
            raise ProjectError(str(exc)) from exc
        p = self._visible_project(project_id)
        info: dict[str, Any] = {}
        if self.svc.cfg.server:
            try:
                out = self.svc.hub.call(
                    "blog.write_strategy", {"slug": p["slug"], "content": text},
                    needs=(caps.repo_cap(p["slug"]),), user_id=self._agent_user(),
                    title_tr=f"{p['name']}: makale stratejisi kaydı", timeout=60, claim_wait=20,
                    on_claimed=info.update)
            except (AgentUnavailable, AgentCallError) as exc:
                raise ProjectError(str(exc)) from exc
            with self.svc.db.tx() as c:
                c.execute("INSERT INTO blog_strategy_drafts(project_id, content, sha256, saved_at, saved_by,"
                          " agent_name) VALUES (?,?,?,?,?,?) ON CONFLICT(project_id) DO UPDATE SET"
                          " content=excluded.content,"
                          " sha256=excluded.sha256, saved_at=excluded.saved_at, saved_by=excluded.saved_by,"
                          " agent_name=excluded.agent_name",
                          (project_id, text, article_strategy.sha(text), now_iso(), resolve_actor(actor),
                           info.get("name")))
        else:
            repo = self._repo(p)
            if repo is None:
                raise ProjectError("Projenin klasörü bulunamadı")
            try:
                out = article_strategy.write_local(repo, text,
                                                   backup_dir=self.svc.paths.data / "strategy-backups" / p["slug"])
            except article_strategy.StrategyError as exc:
                raise ProjectError(str(exc)) from exc
        chk = article_strategy.check(text)
        where = f" ({info['name']} bilgisayarında)" if info.get("name") else ""
        self.svc.audit.record("blog.strategy", f"{p['name']}: makale stratejisi kaydedildi{where} (push bekliyor)",
                              actor_type="user", actor=actor, entity_type="project", entity_id=project_id,
                              project_id=project_id,
                              details={"sha256": out.get("sha256"), "changed": out.get("changed"),
                                       "words": chk["words"], "missing": chk["missing"],
                                       "backup": out.get("backup"), "ajan": info.get("name")})
        return self.strategy(project_id)

    def _job(self, job_id: int | None) -> dict[str, Any] | None:
        if not job_id:
            return None
        return self.svc.db.one("SELECT id, status, created_at, started_at, finished_at FROM jobs WHERE id=?", (job_id,))

    def detail(self, project_id: int, slug: str) -> dict[str, Any]:
        data = self.posts(project_id, include_removed=True)
        post = next((x for x in data["posts"] if x["slug"] == slug), None)
        if post is None:
            raise ProjectError("Yazı bulunamadı")
        row = self.svc.db.one("SELECT analysis_json FROM blog_posts WHERE project_id=? AND slug=?", (project_id, slug))
        post["analysis"] = json.loads(row["analysis_json"]) if row else {}
        live = post["live"]
        checked = bool(live and live["last_checked_at"])
        post["analysis"]["broken_links"] = classify_links(
            post["analysis"], self._live_link_targets([live["page_id"]])[live["page_id"]] if checked else None)
        post["outlinks"], post["images"], post["inlinks"] = [], [], []
        if live:
            pid = live["page_id"]
            post["outlinks"] = self.svc.db.query(
                "SELECT l.target_url, l.internal, l.in_content, l.nofollow, l.anchor, t.state AS target_state,"
                " t.last_status AS target_status FROM links l LEFT JOIN pages t ON t.id=l.target_page_id"
                " WHERE l.source_page_id=? ORDER BY l.internal DESC, l.in_content DESC, l.id LIMIT 400", (pid,))
            post["images"] = self.svc.db.query(
                "SELECT i.url, u.alt, u.role FROM image_usages u JOIN images i ON i.id=u.image_id WHERE u.page_id=?"
                " ORDER BY u.role, i.url", (pid,))
            post["inlinks"] = self.svc.db.query(
                "SELECT s.url, l.anchor, l.in_content FROM links l JOIN pages s ON s.id=l.source_page_id"
                " WHERE l.target_page_id=? AND l.internal=1 ORDER BY s.url LIMIT 200", (pid,))
        post["publish_log"] = self.svc.db.query(
            "SELECT created_at, actor, files_json FROM blog_publish_log WHERE project_id=? AND slug=?"
            " ORDER BY id DESC", (project_id, slug))
        post["project"], post["source_info"] = data["project"], data["source"]
        return post

    def overview(self) -> list[dict[str, Any]]:
        """Tüm etkin projeler. Sayılar sitenin yazı listesiyle AYNI hesaptan gelir (count_flags); site kartı ile
        site sayfasındaki kutucuklar birbirini tutmak zorundadır."""
        projects = self.svc.db.query("SELECT id, name, primary_domain FROM projects WHERE status != 'archived'"
                                     " ORDER BY name COLLATE TR")
        out = []
        for pr in projects:
            try:
                data = self.posts(pr["id"])
            except ProjectError:
                continue
            src = data["source"]
            counts = data["counts"]
            out.append({"project_id": pr["id"], "name": pr["name"], "domain": pr["primary_domain"],
                        "adapter": src["adapter"], "can_publish": src["can_publish"],
                        "last_scan_at": src["last_scan_at"], "last_error": src["last_error"],
                        "last_live_check_at": src["last_live_check_at"],
                        # Veritabanlı sitelerde taslak görülemez: None ("0 taslak" denmez).
                        "drafts_visible": src["adapter"] != "crawl_only", "counts": counts,
                        "staging": data["staging"]["counts"] if data["staging"] else None})
        return out

    # --- akıllı canlı kontrol ------------------------------------------------------------------------------------
    def _live_targets(self, project_id: int, *, everything: bool) -> list[str]:
        data = self.posts(project_id)
        cutoff = utcnow() - LIVE_MAX_AGE
        picked: list[tuple[str, str]] = []
        for x in data["posts"]:
            if x["status"] != PUBLISHED or not x["url"]:
                continue
            live = x["live"]
            checked = parse_iso(live["last_checked_at"]) if live and live["last_checked_at"] else None
            stale = (checked is None or checked < cutoff
                     or bool(x["status_changed_at"] and checked < parse_iso(x["status_changed_at"]))
                     or bool(x["published_by_pcc_at"] and checked < parse_iso(x["published_by_pcc_at"]))
                     or _after(x["updated_at"], checked)
                     or x["state"] == LIVE_ERROR)   # geçici sunucu hatası: bir sonraki kontrolde yeniden denenir
            if everything or stale:
                picked.append((live["last_checked_at"] if live and live["last_checked_at"] else "", x["url"]))
        # Hiç kontrol edilmemiş ve en eski kontrol edilmiş yazılar önce (iş yarıda kalsa da en gerekli olanlar biter).
        return [u for _, u in sorted(picked)][:MAX_LIVE_URLS]

    def refresh(self, project_id: int, *, everything: bool = False, actor: str = "kullanici") -> dict[str, Any]:
        """Kaynağı yeniden okur; canlıda kontrol gerektiren yazılar için 'crawl.pages' işi kuyruğa alınır."""
        scan = self.scan(project_id)
        p = self._project(project_id)
        urls = self._live_targets(project_id, everything=everything)
        job_id = None
        if urls:
            job_id, _ = self.svc.queue.enqueue(
                "crawl.pages", project_id=project_id, dedupe_key=f"blog.live:{project_id}",
                payload={"project_id": project_id, "urls": urls, "reason_tr": "Blog Merkezi canlı kontrolü"},
                title_tr=f"{p['name']}: {len(urls)} blog yazısı canlı kontrol")
            with self.svc.db.tx() as c:
                c.execute("UPDATE blog_sources SET last_live_check_at=?, last_live_job_id=? WHERE project_id=?",
                          (now_iso(), job_id, project_id))
        if everything:
            self.svc.audit.record("blog.recheck_all", f"{p['name']}: tüm blog yazıları canlı kontrole alındı",
                                  actor_type="user", actor=actor, project_id=project_id, entity_type="project",
                                  entity_id=project_id, details={"urls": len(urls), "job_id": job_id})
        self.svc.bus.publish("blog.refreshed", {"project_id": project_id})
        return {"scan": scan, "queued": len(urls), "job_id": job_id}

    def refresh_all(self) -> list[dict[str, Any]]:
        out = []
        for pr in self.svc.db.query("SELECT id FROM projects WHERE status != 'archived' ORDER BY name COLLATE TR"):
            try:
                out.append({"project_id": pr["id"], **self.refresh(pr["id"])})
            except ProjectError as exc:
                out.append({"project_id": pr["id"], "error": str(exc)})
        return out

    def scan_all(self) -> list[dict[str, Any]]:
        """Tüm etkin projelerin kaynağını okur (ağ yok, canlı kontrol kuyruğa alınmaz): taslak/yayında sayıları
        açılışta ve saatte bir güncel kalır. Değişmeyen kaynak parmak iziyle atlanır (bkz. `_scan_source`)."""
        out = []
        for pr in self.svc.db.query("SELECT id FROM projects WHERE status != 'archived' ORDER BY name COLLATE TR"):
            try:
                res = self.scan(pr["id"])
                st = self._staging_safe(pr["id"], self._project(pr["id"]))   # önbellek ısınır: ekran hızlı açılır
                out.append({"project_id": pr["id"], **res, "staging": st["counts"] if st else None})
            except ProjectError as exc:
                out.append({"project_id": pr["id"], "error": str(exc)})
        self.svc.bus.publish("blog.refreshed", {"project_id": None})
        return out

    # --- yayına alma ----------------------------------------------------------------------------------------------
    def publish(self, project_id: int, slugs: list[str], *, confirm: bool, allow_no_image: bool = False,
                actor: str = "kullanici") -> dict[str, Any]:
        """confirm=False: yalnız önizleme (hangi dosyalar değişecek, hangi yazılar neden alınamaz).
        confirm=True: dosyalar atomik yazılır, kaynak yeniden okunup doğrulanır; doğrulama başarısızsa
        tüm dosyalar eski hâline döndürülür. Sunucu kipinde (Faz 44) dosya isteği yapan kişinin bilgisayarındaki
        çalışma kopyasında, o bilgisayarın ajanıyla değiştirilir; kayıt ve denetim sunucuda tutulur."""
        slugs = list(dict.fromkeys(slugs))
        if not slugs:
            raise ProjectError("Yayına alınacak yazı seçilmedi")
        if len(slugs) > MAX_PUBLISH:
            raise ProjectError(f"Tek seferde en çok {MAX_PUBLISH} yazı yayına alınabilir")
        with self._lock:
            p = self._project(project_id)
            src = self.source(project_id, p=p)
            today = today_iso()
            if not sources.ADAPTERS[src["adapter"]].can_publish:
                raise ProjectError("Bu sitede yayına alma desteklenmiyor (yazılar dosyada değil)")
            if self.svc.cfg.server:
                out = self._publish_on_agent(p, src, slugs, today, confirm=confirm, allow_no_image=allow_no_image)
            else:
                repo = self._repo(p)
                if repo is None:
                    raise ProjectError("Bu sitede yayına alma desteklenmiyor (yazılar dosyada değil)")
                out = publish_local(repo, src["adapter"], src["config"], slugs, today, confirm=confirm,
                                    allow_no_image=allow_no_image)
            preview = {"project_id": project_id, "date": today, "publishable": out["publishable"],
                       "refused": out["refused"], "files": out["files"],
                       "image_blocked": out.get("image_blocked", [])}
            if not out.get("applied"):
                return {**preview, "applied": False}
            self._cache.pop(project_id, None)
            ok_slugs = out["publishable"]
            files = out["files"]
            now = now_iso()
            with self.svc.db.tx() as c:
                for s in ok_slugs:
                    c.execute("INSERT INTO blog_publish_log(project_id, slug, files_json, actor, created_at)"
                              " VALUES (?,?,?,?,?)",
                              (project_id, s, json.dumps([f["path"] for f in files]), resolve_actor(actor), now))
        where = f" ({out['agent_name']} bilgisayarında)" if out.get("agent_name") else ""
        self.svc.audit.record("blog.publish", f"{p['name']}: {len(ok_slugs)} blog yazısı yerel dosyada yayına alındı"
                              f"{where} (push bekliyor)", actor_type="user", actor=actor, entity_type="project",
                              entity_id=project_id, project_id=project_id, risk="B",
                              details={"slugs": ok_slugs, "refused": out["refused"],
                                       "files": [f["path"] for f in files], "ajan": out.get("agent_name"),
                                       "gorselsiz": allow_no_image})
        self.scan(project_id)
        self.svc.bus.publish("blog.published", {"project_id": project_id, "count": len(ok_slugs)})
        return {**preview, "applied": True, "published_at": now}

    def _agent_user(self) -> int | None:
        return user_id_of(self.svc, actor_name())

    def _can_publish_here(self, p: dict[str, Any], adapter: str) -> bool:
        if not sources.ADAPTERS[adapter].can_publish:
            return False
        if not self.svc.cfg.server:
            return True
        uid = self._agent_user()
        return uid is not None and self.svc.hub.can_serve((caps.repo_cap(p["slug"]),), user_id=uid)

    def _publish_on_agent(self, p: dict[str, Any], src: dict[str, Any], slugs: list[str], today: str, *,
                          confirm: bool, allow_no_image: bool = False) -> dict[str, Any]:
        info: dict[str, Any] = {}
        try:
            out = self.svc.hub.call(
                "blog.publish", {"slug": p["slug"], "adapter": src["adapter"], "config": src["config"],
                                 "slugs": slugs, "today": today, "confirm": confirm,
                                 "allow_no_image": allow_no_image},
                needs=(caps.repo_cap(p["slug"]),), user_id=self._agent_user(),
                title_tr=f"{p['name']}: blog yazısı yayına alma", timeout=180, claim_wait=20,
                on_claimed=info.update)
        except (AgentUnavailable, AgentCallError) as exc:
            raise ProjectError(str(exc)) from exc
        return {**out, "agent_name": info.get("name")}

    @staticmethod
    def _apply(edits: list[FileEdit]) -> None:
        for e in edits:
            if e.path.read_bytes() != e.before:
                raise ProjectError(f"Dosya bu arada değişti, yeniden deneyin: {e.path.name}")
        done: list[FileEdit] = []
        try:
            for e in edits:
                tmp = e.path.with_name(e.path.name + ".pcc-tmp")
                tmp.write_bytes(e.after)
                os.replace(tmp, e.path)
                done.append(e)
        except OSError as exc:
            Blog._revert(done)
            raise ProjectError(f"Dosya yazılamadı: {type(exc).__name__}") from exc

    @staticmethod
    def _revert(edits: list[FileEdit]) -> None:
        for e in edits:
            tmp = e.path.with_name(e.path.name + ".pcc-tmp")
            tmp.write_bytes(e.before)
            os.replace(tmp, e.path)


def publish_local(repo: Path, adapter_name: str, config: dict[str, Any], slugs: list[str], today: str, *,
                  confirm: bool, allow_no_image: bool = False) -> dict[str, Any]:
    """Yazı dosyalarında yalnız taslak işareti ve yayın tarihi değişir (veritabanına dokunmaz; masaüstünde ya
    da ajanda çalışır). Yazdıktan sonra kaynak yeniden okunur; tutmazsa dosyalar geri alınır. Faz 70: kapak görseli
    gerekli olan taslak, kullanıcı "görselsiz yayınla" demedikçe yayına alınmaz (çalışma kopyasında denetlenir)."""
    if adapter_name not in sources.ADAPTERS or not sources.ADAPTERS[adapter_name].can_publish:
        raise ProjectError("Bu sitede yayına alma desteklenmiyor (yazılar dosyada değil)")
    adapter = sources.build(adapter_name, repo, config)
    blocked: dict[str, str] = {}
    if not allow_no_image:
        try:
            need = images.needs(adapter, adapter.scan())
        except (OSError, UnicodeDecodeError, BlogSourceError) as exc:
            raise ProjectError(f"Blog kaynağı okunamadı: {type(exc).__name__}") from exc
        blocked = {s: f"Görsel gerekli: {need[s]['reason_tr']}" for s in slugs if (need.get(s) or {}).get("reason")}
    edits, refused = adapter.plan_publish([s for s in slugs if s not in blocked], today)
    refused = {**blocked, **refused}
    dirty = dirty_paths(repo)
    files = [{"path": e.path.relative_to(repo).as_posix(),
              "dirty": e.path.relative_to(repo).as_posix() in dirty} for e in edits]
    ok_slugs = [s for s in slugs if s not in refused]
    out = {"publishable": ok_slugs, "refused": refused, "files": files, "applied": False,
           "image_blocked": list(blocked)}
    if not confirm or not ok_slugs:
        return out
    Blog._apply(edits)
    try:
        after = {x.slug: x.status for x in adapter.scan()}
    except (OSError, UnicodeDecodeError, BlogSourceError):
        after = {}
    failed = [s for s in ok_slugs if after.get(s) != PUBLISHED]
    if failed:
        Blog._revert(edits)
        raise ProjectError(f"Değişiklik doğrulanamadı, dosyalar geri alındı ({', '.join(failed[:5])})")
    return {**out, "applied": True}


def strategy_template(site: str) -> str:
    """Yeni strateji için zorunlu bölümleri içeren boş şablon."""
    head = [f"# {site} — Makale Stratejisi", f"> Sürüm: 1 · Güncellendi: {today_iso()} · Kaynak: ", ""]
    for title in article_strategy.SECTIONS:
        head += [f"## {title}", "", ""]
    return "\n".join(head).rstrip() + "\n"


def scan_all_job(ctx: JobContext) -> dict[str, Any]:
    ctx.progress(0.1, "Blog kaynakları okunuyor", force=True)
    res = ctx.svc.blog.scan_all()
    return {"projects": len(res), "errors": sum(1 for r in res if r.get("error")), "results": res}
