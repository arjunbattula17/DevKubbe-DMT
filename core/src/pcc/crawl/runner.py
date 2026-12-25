# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Tarama yürütücüsü: robots.txt → sitemap'ler → sayfa kuyruğu → kibar getirme → anlık görüntü → değişim.

Koşu türleri
- nightly: gece penceresi; tüm etkin projeler. Pencere bitince kaldığı yerde durur; ertesi gece önce en uzun
  süredir bakılmamış sayfalar gelir (yakın zamanda bakılmış sayfalar atlanır).
- full: tek proje, elle başlatılır (aynı sunucu bütçesiyle).
- pages: belirli adresler (ör. deploy sonrası değişen sayfalar).

Sunucu koruması: aynı sunucudaki projeler tek bütçeyi paylaşır (polite.Budgets; istek kapıları doğrulama, görsel
indirme, GEO ve güvenlik taramasıyla da ortaktır, polite.HOST_GATES); devre kesici tetiklenirse o sunucu için
mola verilir, üçüncüsünde durulur. Bot koruma sayfası (Cloudflare) art arda gelirse o projede tarama durur ve
sahte bulgu üretilmez. Push sonrası deploy sürerken (git izleme) proje atlanır.
"""

from __future__ import annotations

import itertools
import json
import logging
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.crawl.blobstore import BlobStore
from pcc.crawl.diff import compare, listing_churn, state_for
from pcc.crawl.extract import EXTRACTOR_VERSION, Snapshot, extract, similarity
from pcc.crawl.fetcher import ROBOTS_TOKEN, CrawlFetcher, FetchResult
from pcc.crawl.polite import HOST_GATES, Budgets, server_key
from pcc.crawl.robots import Robots, from_response
from pcc.crawl.sitemap import parse_sitemap
from pcc.i18n import tr_int
from pcc.rules.urls import normalize
from pcc.strategy.pagetypes import DEFAULT_SLOTS, matches, normalize_path
from pcc.timeutil import iso, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.crawl")

SKIP_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".ico", ".pdf", ".zip", ".rar",
                   ".mp4", ".mp3", ".webm", ".css", ".js", ".json", ".xml", ".txt", ".woff", ".woff2", ".ttf",
                   ".doc", ".docx", ".xls", ".xlsx", ".gz")
MAX_SITEMAPS = 200
MAX_SITEMAP_DEPTH = 3
MAX_SITEMAP_BYTES = 50 * 1024 * 1024
CHALLENGES_TO_STOP = 3
MAX_LINKS_PER_PAGE = 1000
PROGRESS_SAVE_S = 30.0
# Sayfa olmayan ayrılmış yollar: Cloudflare e-posta koruması mailto bağlantılarını /cdn-cgi/l/email-protection'a
# çevirir (botlara 404). Taranmaz, kırık bağlantı sayılmaz.
RESERVED_PREFIXES = ("/cdn-cgi/",)
RESERVED_REASON = "Cloudflare'in ayrılmış yolu (/cdn-cgi/): sayfa değil"


def reserved_path(url: str) -> bool:
    return urlsplit(url).path.startswith(RESERVED_PREFIXES)


@dataclass(slots=True)
class ProjectRun:
    id: int
    name: str
    hosts: frozenset[str]
    home_url: str
    server_key: str
    gsc_property: str | None
    page_types: list[dict[str, Any]]
    robots: Robots | None = None
    robots_status: int | None = None
    robots_error: str | None = None
    gsc_urls: dict[str, str | None] = field(default_factory=dict)
    sitemap_urls: set[str] = field(default_factory=set)
    sitemaps: list[dict[str, Any]] = field(default_factory=list)
    stats: Counter[str] = field(default_factory=Counter)
    challenges: int = 0
    stopped_reason: str | None = None
    discovered: int = 0
    queued: int = 0
    baseline: bool = False     # ilk tarama: "yeni sayfa" değişikliği kaydedilmez (temel çizgi)
    _stats_lock: threading.Lock = field(default_factory=threading.Lock)

    def bump(self, key: str, n: int = 1) -> None:
        """Sayaçları iş parçacıkları arası güvenli arttırır (concurrency>1 ile yarış durumunu önler)."""
        with self._stats_lock:
            self.stats[key] += n

    def bump_challenge(self) -> bool:
        """Bot koruması sayacını güvenli arttırır; eşiğe ulaşıldıysa True döner."""
        with self._stats_lock:
            self.challenges += 1
            return self.challenges >= CHALLENGES_TO_STOP

    def classify(self, url: str) -> tuple[str | None, dict[str, str], frozenset[str]]:
        path = normalize_path(url)
        for t in self.page_types:
            if matches(t["match"], path):
                return t["key"], t["effective_slots"], frozenset(t["slots"].keys())
        return None, dict(DEFAULT_SLOTS), frozenset()


class CrawlRun:
    def __init__(self, svc: Services, *, kind: str, project_ids: list[int], reason_tr: str,
                 job: JobContext | None = None, deadline: datetime | None = None,
                 urls: dict[int, list[str]] | None = None, force: bool = False, client: Any = None,
                 trusted_hosts: frozenset[str] = frozenset(), sitemaps_only: bool = False) -> None:
        s = svc.settings
        self.svc = svc
        self.kind = kind
        self.project_ids = project_ids
        self.reason_tr = reason_tr
        self.job = job
        self.deadline = deadline
        self.urls = urls or {}
        self.force = force
        # Yalnızca robots.txt + sitemap'ler okunur (Sitemap Merkezi "yeniden oku"); sayfa taranmaz, bulgu/alarm
        # değerlendirmesi yapılmaz. Nezaket bütçesi aynı.
        self.sitemaps_only = sitemaps_only
        self.budgets = Budgets(concurrency=int(s.get("crawl.concurrency")),
                               min_interval_ms=int(s.get("crawl.min_interval_ms")), gates=HOST_GATES)
        self.max_depth = int(s.get("crawl.max_depth"))
        self.max_discovered = int(s.get("crawl.max_discovered"))
        self.recheck = timedelta(hours=int(s.get("crawl.recheck_hours")))
        self.keep_snapshots = int(s.get("crawl.keep_snapshots"))
        self.stop = threading.Event()
        self.blobs = BlobStore(svc.paths.blobs)
        self._client = client
        self.trusted_hosts = trusted_hosts
        self.run_id: int | None = None
        self.started_at = now_iso()
        self._lock = threading.Lock()
        self._done = 0
        self._total = 0
        self._seen: dict[int, set[str]] = {}
        self._queues: dict[str, deque[tuple[ProjectRun, str, int, str]]] = {}
        self._staged: dict[int, list[tuple[ProjectRun, str, int, str]]] = {}
        self.stop_reason: str | None = None
        self.projects: list[ProjectRun] = []

    # --- kurulum -------------------------------------------------------------------------------------------
    def _make_client(self) -> Any:
        import httpx2

        return httpx2.Client(timeout=httpx2.Timeout(30.0, connect=10.0), follow_redirects=False,
                             limits=httpx2.Limits(max_connections=8, max_keepalive_connections=4))

    def _load_projects(self) -> list[ProjectRun]:
        db = self.svc.db
        out: list[ProjectRun] = []
        for pid in self.project_ids:
            row = db.one("SELECT * FROM projects WHERE id=?", (pid,))
            if row is None or row["status"] != "active":
                continue
            hosts = {r["host"].lower() for r in db.query("SELECT host FROM project_hosts WHERE project_id=?", (pid,))}
            primary = (row["primary_domain"] or next(iter(sorted(hosts)), "")).lower()
            if not primary:
                continue
            hosts.add(primary)
            gsc = db.one("SELECT config_json FROM project_connections WHERE project_id=? AND kind='gsc'", (pid,))
            prop = json.loads(gsc["config_json"]).get("property") if gsc else None
            self.svc.page_types.ensure_defaults(pid)
            out.append(ProjectRun(pid, row["name"], frozenset(hosts), f"https://{primary}/",
                                  server_key(row, hosts), prop, self.svc.page_types.list(pid)))
        return out

    def _create_run_row(self) -> int:
        with self.svc.db.tx() as c:
            cur = c.execute(
                "INSERT INTO crawl_runs(job_id, kind, status, reason_tr, project_ids_json, started_at, deadline_at)"
                " VALUES (?, ?, 'running', ?, ?, ?, ?)",
                (self.job.job_id if self.job else None, self.kind, self.reason_tr, json.dumps(self.project_ids),
                 now_iso(), iso(self.deadline) if self.deadline else None))
            return int(cur.lastrowid)

    # --- ana akış ------------------------------------------------------------------------------------------
    def run(self) -> dict[str, Any]:
        self.started_at = now_iso()
        self.run_id = self._create_run_row()
        started = time.monotonic()
        client = self._client or self._make_client()
        status = "completed"
        watcher = threading.Thread(target=self._watch, name="pcc-tarama-gozcu", daemon=True)
        watcher.start()
        try:
            fetcher = CrawlFetcher(client, self.budgets, trusted_hosts=self.trusted_hosts)
            self.projects = self._load_projects()
            for i, p in enumerate(self.projects):
                if self.stop.is_set():
                    break
                self._prepare(p, fetcher)
                if self.sitemaps_only and self.job:
                    # Yalnız sitemap okuma: sayfa sayacı yok; ilerlemeyi proje proje bildir (Etkinlik paneli).
                    self.job.log(f"{p.name}: {len(p.sitemaps)} sitemap, {len(p.sitemap_urls)} adres okundu"
                                 if not p.stopped_reason else f"{p.name}: atlandı ({p.stopped_reason})")
                    self.job.progress((i + 1) / len(self.projects),
                                      f"{i + 1}/{len(self.projects)} site · {p.name}", force=True)
            self._interleave()
            self._crawl(fetcher)
            for p in self.projects:
                self._finish_project(p)
            self._gc_blobs()
            remaining = sum(len(q) for q in self._queues.values())
            if self.stop_reason == "iptal":
                status = "cancelled"
            elif remaining or any(b["stopped"] for b in self.budgets.stats().values()):
                status = "partial" if self.stop_reason == "pencere" else "stopped"
        except Exception:
            status = "failed"
            log.exception("Tarama koşusu başarısız")
            raise
        finally:
            self.stop.set()
            if self._client is None:
                client.close()
            summary = self._summary(time.monotonic() - started)
            with self.svc.db.tx() as c:
                c.execute("UPDATE crawl_runs SET status=?, finished_at=?, stats_json=?, note_tr=? WHERE id=?",
                          (status, now_iso(), json.dumps(summary, ensure_ascii=False, default=str),
                           self._note(status), self.run_id))
            self.svc.bus.publish("crawl.finished", {"run_id": self.run_id, "status": status})
        summary["status"] = status
        summary["run_id"] = self.run_id
        return summary

    def _watch(self) -> None:
        """Gece penceresi bitişi ve iptal isteği: işçiler bir sonraki sayfada durur. Ara istatistikler (sunucu
        gecikmesi, 5xx, ilerleme) PROGRESS_SAVE_S saniyede bir koşu kaydına yazılır: tarama sürerken izlenebilir."""
        started = last_save = time.monotonic()
        while not self.stop.wait(2.0):
            if self.deadline and utcnow() >= self.deadline:
                self.stop_reason = "pencere"
                self.stop.set()
            elif self.job and self.job.cancelled():
                self.stop_reason = "iptal"
                self.stop.set()
            elif self.job and self._total:
                self.job.progress(self._done / max(1, self._total),
                                  f"{tr_int(self._done)}/{tr_int(self._total)} sayfa · {self._project_progress()}")
            if self.projects and time.monotonic() - last_save >= PROGRESS_SAVE_S:
                last_save = time.monotonic()
                self._save_progress(last_save - started)

    def _save_progress(self, elapsed_s: float) -> None:
        try:
            with self._lock:
                summary = self._summary(elapsed_s)
            with self.svc.db.tx() as c:
                c.execute("UPDATE crawl_runs SET stats_json=? WHERE id=? AND status='running'",
                          (json.dumps(summary, ensure_ascii=False, default=str), self.run_id))
        except Exception:                       # ara kayıt yalnızca izleme içindir; tarama durmaz
            log.debug("Ara tarama istatistiği yazılamadı", exc_info=True)

    def _project_progress(self) -> str:
        changes = sum(p.stats["important_changes"] for p in self.projects)
        return f"{tr_int(changes)} önemli değişiklik"

    def _note(self, status: str) -> str:
        if status == "partial":
            return "Gece penceresi bitti; kalan sayfalar sonraki gece önce taranacak"
        if status == "stopped":
            return "Sunucuyu korumak için tarama durduruldu (ayrıntılar sunucu istatistiklerinde)"
        if status == "cancelled":
            return "Tarama iptal edildi"
        if status == "failed":
            return "Tarama hatayla bitti (log kaydına bakın)"
        return "Tarama tamamlandı"

    # --- hazırlık: robots.txt, sitemap'ler, tohumlar ----------------------------------------------------------
    def _prepare(self, p: ProjectRun, fetcher: CrawlFetcher) -> None:
        self._seen[p.id] = set()
        p.baseline = not self.svc.db.scalar(
            "SELECT 1 FROM pages WHERE project_id=? AND current_snapshot_id IS NOT NULL LIMIT 1", (p.id,))
        quiet = self.svc.db.scalar("SELECT quiet_until FROM repo_mirrors WHERE project_id=?", (p.id,))
        if quiet and parse_iso(quiet) > utcnow() and self.kind != "pages":
            p.stopped_reason = "Son push'tan sonra deploy sürüyor olabilir; bu koşuda atlandı"
            return
        base = p.home_url.rstrip("/")
        res = fetcher.get(f"{base}/robots.txt", server_key=p.server_key, stop=self.stop, follow_hosts=p.hosts,
                          accept="text/plain,*/*", want_body="any", max_bytes=600 * 1024)
        if res.stopped:
            return
        p.robots_status = res.status
        p.robots_error = res.error
        p.robots = from_response(res.status, res.text if 200 <= res.status < 300 else None)
        self._store_robots(p, res)
        if p.robots.mode == "disallow_all":
            p.stopped_reason = (f"robots.txt alınamadı ({res.status or res.error}); Google da bu durumda taramayı "
                                "durdurur, DevKubbe de taramadı")
            return
        if self.kind == "nightly":
            from pcc.crawl.monitor import check_exposed

            check_exposed(self.svc, p, fetcher, self.stop)
        if self.kind != "pages":
            self._read_sitemaps(p, fetcher)
            if self.sitemaps_only:
                return
            if p.gsc_property:
                p.gsc_urls = {normalize(u): v for u, v in self.svc.legacy.known_urls(p.gsc_property).items()
                              if (urlsplit(u).hostname or "").lower() in p.hosts}
        self._seed(p)

    def _store_robots(self, p: ProjectRun, res: FetchResult) -> None:
        import hashlib

        body = (res.text or "")[:500 * 1024] if 200 <= res.status < 300 else None
        sha = hashlib.sha256(body.encode("utf-8")).hexdigest() if body is not None else None
        last = self.svc.db.one("SELECT status, sha256 FROM robots_snapshots WHERE project_id=? ORDER BY id DESC"
                               " LIMIT 1", (p.id,))
        if last and last["status"] == res.status and last["sha256"] == sha:
            return
        blocks = bool(p.robots and p.robots.mode == "parsed" and p.robots.blocks_all("googlebot"))
        with self.svc.db.tx() as c:
            c.execute("INSERT INTO robots_snapshots(project_id, host, fetched_at, status, sha256, body, sitemaps_json,"
                      " blocks_all, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (p.id, urlsplit(p.home_url).hostname, now_iso(), res.status, sha, body,
                       json.dumps(p.robots.sitemaps if p.robots else []), 1 if blocks else 0, res.error))

    def _read_sitemaps(self, p: ProjectRun, fetcher: CrawlFetcher) -> None:
        candidates: list[tuple[str, str, int | None]] = []
        for u in (p.robots.sitemaps if p.robots else []):
            candidates.append((u, "robots", None))
        if p.gsc_property:
            candidates += [(u, "gsc", None) for u in self.svc.legacy.known_sitemaps(p.gsc_property)]
        # Arama motorlarında kayıtlı sitemap'ler de okunur: motorda kayıtlı ama sitede bozuk/yok olanlar görünsün.
        candidates += [(r["path"], "engine", None) for r in self.svc.db.query(
            "SELECT DISTINCT path FROM engine_sitemaps WHERE project_id=? ORDER BY path", (p.id,))]
        candidates.append((p.home_url.rstrip("/") + "/sitemap.xml", "known", None))
        seen: set[str] = set()
        queue: deque[tuple[str, str, int | None, int]] = deque((u, src, parent, 0) for u, src, parent in candidates)
        ok_any = False
        while queue and len(seen) < MAX_SITEMAPS and not self.stop.is_set():
            url, source, parent_id, depth = queue.popleft()
            url = url.strip()
            host = (urlsplit(url).hostname or "").lower()
            if not url or url in seen or host not in p.hosts:
                continue
            seen.add(url)
            res = fetcher.get(url, server_key=p.server_key, stop=self.stop, follow_hosts=p.hosts,
                              accept="application/xml,text/xml,application/gzip,*/*", want_body="any",
                              max_bytes=MAX_SITEMAP_BYTES)
            if res.stopped:
                return
            parsed = parse_sitemap(res.body, url=url, now=utcnow()) if 200 <= res.status < 300 and res.body else None
            if parsed is None and source == "known":
                continue  # tahmin edilen varsayılan adres yoksa sorun değil; kaydedilmez
            issues = [i.as_dict() for i in parsed.issues] if parsed else [
                {"severity": "error", "message_tr": f"Sitemap alınamadı ({res.status or res.error})", "line": None,
                 "column": None, "excerpt": None}]
            kind = parsed.kind if parsed and parsed.kind != "unknown" else None
            sitemap_id = self._store_sitemap(p, url, parent_id, kind, source, res, parsed, issues)
            p.sitemaps.append({"url": url, "status": res.status, "kind": kind, "strict_ok": bool(parsed and
                                                                                                parsed.strict_ok),
                               "urls": len(parsed.entries) if parsed and kind == "urlset" else 0, "issues": issues,
                               "source": source})
            if not parsed:
                continue
            ok_any = ok_any or parsed.kind in ("urlset", "index")
            if parsed.kind == "index" and depth < MAX_SITEMAP_DEPTH:
                for child in parsed.children:
                    queue.append((child, "index", sitemap_id, depth + 1))
            elif parsed.kind == "urlset":
                for e in parsed.entries:
                    if (urlsplit(e.loc).hostname or "").lower() in p.hosts:
                        p.sitemap_urls.add(normalize(e.loc))
        if ok_any:
            with self.svc.db.tx() as c:
                c.execute("UPDATE pages SET in_sitemap=0 WHERE project_id=?", (p.id,))

    def _store_sitemap(self, p: ProjectRun, url: str, parent_id: int | None, kind: str | None, source: str,
                       res: FetchResult, parsed: Any, issues: list[dict[str, Any]]) -> int:
        import hashlib

        sha = hashlib.sha256(res.body).hexdigest() if res.body else None
        count = len(parsed.entries) if parsed else 0
        with self.svc.db.tx() as c:
            c.execute(
                "INSERT INTO sitemaps(project_id, url, parent_id, kind, source, fetched_at, status, url_count,"
                " errors_json, sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, url) DO UPDATE SET"
                " parent_id=excluded.parent_id, kind=excluded.kind, source=excluded.source,"
                " fetched_at=excluded.fetched_at, status=excluded.status, url_count=excluded.url_count,"
                " errors_json=excluded.errors_json, sha256=excluded.sha256",
                (p.id, url, parent_id, kind, source, now_iso(), res.status, count,
                 json.dumps(issues, ensure_ascii=False), sha))
            sid = int(c.execute("SELECT id FROM sitemaps WHERE project_id=? AND url=?", (p.id, url)).fetchone()[0])
            if parsed is not None:
                c.execute("DELETE FROM sitemap_urls WHERE sitemap_id=?", (sid,))
                c.executemany("INSERT OR IGNORE INTO sitemap_urls(sitemap_id, url, lastmod) VALUES (?, ?, ?)",
                              [(sid, normalize(e.loc), e.lastmod) for e in parsed.entries][:50_000])
        return sid

    def _upsert_pages(self, p: ProjectRun, items: dict[str, set[str]]) -> None:
        """items: adres → kaynaklar. Var olan sayfanın kaynakları birleştirilir."""
        if not items:
            return
        now = now_iso()
        urls = list(items)
        existing: dict[str, dict[str, Any]] = {}
        for i in range(0, len(urls), 500):                # yalnızca ilgili adresler (her sayfada tüm envanter değil)
            chunk = urls[i:i + 500]
            existing.update({r["url"]: r for r in self.svc.db.query(
                f"SELECT url, sources_json FROM pages WHERE project_id=? AND url IN ({','.join('?' * len(chunk))})",  # noqa: S608
                (p.id, *chunk))})
        with self.svc.db.tx() as c:
            for url, sources in items.items():
                in_sm = 1 if url in p.sitemap_urls else 0
                in_gsc = 1 if url in p.gsc_urls else 0
                if url in existing:
                    merged = sorted(set(json.loads(existing[url]["sources_json"])) | sources)
                    c.execute("UPDATE pages SET sources_json=?, last_seen_at=?, in_sitemap=max(in_sitemap, ?),"
                              " in_gsc=? WHERE project_id=? AND url=?",
                              (json.dumps(merged), now, in_sm, in_gsc, p.id, url))
                else:
                    c.execute("INSERT INTO pages(project_id, url, path, sources_json, in_sitemap, in_gsc,"
                              " first_seen_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                              (p.id, url, normalize_path(url), json.dumps(sorted(sources)), in_sm, in_gsc, now, now))

    def _seed(self, p: ProjectRun) -> None:
        home = normalize(p.home_url)
        if self.kind == "pages":
            wanted = [normalize(u) for u in self.urls.get(p.id, []) if (urlsplit(u).hostname or "").lower() in p.hosts]
            self._upsert_pages(p, {u: {"manual"} for u in wanted})
            for u in dict.fromkeys(wanted):
                self._push(p, u, 0, "manual", staged=True)
            return
        items: dict[str, set[str]] = {home: {"home"}}
        for u in p.sitemap_urls:
            items.setdefault(u, set()).add("sitemap")
        for u in p.gsc_urls:
            items.setdefault(u, set()).add("gsc")
        self._upsert_pages(p, items)
        rows = self.svc.db.query(
            "SELECT url, last_checked_at, in_sitemap, in_gsc, state FROM pages WHERE project_id=?", (p.id,))
        cutoff = utcnow() - self.recheck

        def priority(r: dict[str, Any]) -> tuple[int, str]:
            if r["url"] == home:
                group = 0
            elif r["in_gsc"] and r["in_sitemap"]:
                group = 1
            elif r["in_sitemap"]:
                group = 2
            elif r["in_gsc"]:
                group = 3
            else:
                group = 4
            return group, r["last_checked_at"] or ""

        for r in sorted(rows, key=priority):
            recent = r["last_checked_at"] and parse_iso(r["last_checked_at"]) > cutoff
            if self.kind == "nightly" and recent and not self.force and r["url"] != home:
                p.bump("skipped_recent")
                continue
            self._push(p, r["url"], 0, "seed", staged=True)

    def _push(self, p: ProjectRun, url: str, depth: int, source: str, *, staged: bool = False) -> bool:
        """staged=True: başlangıç tohumu; tüm projeler hazırlanınca sunucu kuyruğuna dönüşümlü dizilir."""
        with self._lock:
            if url in self._seen[p.id]:
                return False
            self._seen[p.id].add(url)
            item = (p, url, depth, source)
            if staged:
                self._staged.setdefault(p.id, []).append(item)
            else:
                self._queues.setdefault(p.server_key, deque()).append(item)
            self._total += 1
            p.queued += 1
        return True

    def _interleave(self) -> None:
        """Aynı sunucudaki projelerin tohumları sırayla değil dönüşümlü kuyruğa girer: gece penceresi biterse ya da
        sunucu mola verirse aynı proje (ör. en büyük site) her gece sona kalmaz."""
        by_server: dict[str, list[list[tuple[ProjectRun, str, int, str]]]] = {}
        for p in self.projects:
            items = self._staged.pop(p.id, [])
            if items:
                by_server.setdefault(p.server_key, []).append(items)
        with self._lock:
            for server, lists in by_server.items():
                queue = self._queues.setdefault(server, deque())
                for group in itertools.zip_longest(*lists):
                    queue.extend(x for x in group if x is not None)

    def _discover(self, p: ProjectRun, snap: Snapshot, depth: int) -> None:
        if self.kind == "pages" or depth + 1 > self.max_depth:
            return
        new: dict[str, set[str]] = {}
        for link in snap.links[:MAX_LINKS_PER_PAGE]:
            if not link.internal or link.nofollow:
                continue
            parts = urlsplit(link.url)
            if (parts.hostname or "").lower() not in p.hosts or parts.query:
                continue
            if parts.path.lower().endswith(SKIP_EXTENSIONS) or parts.path.startswith(RESERVED_PREFIXES):
                continue
            with self._lock:
                if link.url in self._seen[p.id] or p.discovered >= self.max_discovered:
                    continue
                p.discovered += 1
            new[link.url] = {"link"}
        if not new:
            return
        self._upsert_pages(p, new)
        for u in new:
            if self._push(p, u, depth + 1, "link"):
                p.bump("discovered")

    # --- tarama ----------------------------------------------------------------------------------------------
    def _crawl(self, fetcher: CrawlFetcher) -> None:
        threads: list[threading.Thread] = []
        for server, queue in self._queues.items():
            for i in range(self.budgets.concurrency):
                t = threading.Thread(target=self._worker, args=(server, queue, fetcher), name=f"pcc-tarama-{i}",
                                     daemon=True)
                t.start()
                threads.append(t)
        for t in threads:
            t.join()

    def _worker(self, server: str, queue: deque[tuple[ProjectRun, str, int, str]], fetcher: CrawlFetcher) -> None:
        while not self.stop.is_set():
            with self._lock:
                item = queue.popleft() if queue else None
            if item is None:
                return
            p, url, depth, _source = item
            if p.stopped_reason:
                with self._lock:
                    self._done += 1
                continue
            if self.budgets.server(server).stopped:
                p.stopped_reason = p.stopped_reason or "Sunucuyu korumak için tarama durduruldu (devre kesici)"
                with self._lock:
                    queue.appendleft(item)
                return
            try:
                self._process(p, url, depth, fetcher)
            except Exception:
                log.exception("Sayfa işlenemedi: %s", url)
                p.bump("internal_error")
            finally:
                with self._lock:
                    self._done += 1

    def _page(self, project_id: int, url: str) -> dict[str, Any] | None:
        return self.svc.db.one("SELECT * FROM pages WHERE project_id=? AND url=?", (project_id, url))

    def _process(self, p: ProjectRun, url: str, depth: int, fetcher: CrawlFetcher) -> None:
        page = self._page(p.id, url)
        if page is None:
            self._upsert_pages(p, {url: {"link"}})
            page = self._page(p.id, url)
        assert page is not None
        if reserved_path(url):          # önceki sürümlerde envantere girmiş olabilir: istek atmadan dışarıda bırakılır
            with self.svc.db.tx() as c:
                c.execute("UPDATE pages SET state='excluded', excluded_reason=?, last_status=NULL, last_error=NULL,"
                          " last_checked_at=? WHERE id=?", (RESERVED_REASON, now_iso(), page["id"]))
            p.bump("excluded")
            return
        robots = p.robots or Robots.allow_all()
        if not robots.allowed(ROBOTS_TOKEN, url):
            with self.svc.db.tx() as c:
                c.execute("UPDATE pages SET state='excluded', excluded_reason=?, last_checked_at=? WHERE id=?",
                          ("robots.txt engeli", now_iso(), page["id"]))
            p.bump("excluded")
            return
        type_key, slots, overrides = p.classify(url)
        # Kapak seçicisi tanımlı sayfa tipinde kapak bu seçiciyle henüz ölçülmediyse (yeni çıkarıcı, seçici
        # değişti) koşullu istek gönderilmez: 304 gelirse sayfa yeniden çıkarılamaz, "ölçülmedi" kalırdı.
        # İstek sayısı aynıdır; yalnız bu taramada gövde indirilir.
        conditional = not ("cover_image" in overrides and page["cover_selector"] != slots.get("cover_image"))
        # HTML dosyası olmayan görüntü (taşınan veri) için de 304 istenmez: gövde bir kez indirilip saklanır.
        if conditional and (page["etag"] or page["last_modified"]) and page["current_snapshot_id"]:
            conditional = self.blobs.exists("html", self.svc.db.scalar(
                "SELECT html_blob FROM page_snapshots WHERE id=?", (page["current_snapshot_id"],)))
        res = fetcher.get(url, server_key=p.server_key, stop=self.stop, follow_hosts=p.hosts,
                          etag=page["etag"] if conditional else None,
                          last_modified=page["last_modified"] if conditional else None, follow=False)
        if res.stopped:
            return
        p.bump("fetched")
        p.bump("bytes", len(res.body))
        if res.not_modified:
            with self.svc.db.tx() as c:
                c.execute("UPDATE pages SET last_checked_at=?, last_status=304, last_error=NULL WHERE id=?",
                          (now_iso(), page["id"]))
            p.bump("not_modified")
            return
        final = normalize(res.final_url) if res.final_url else url
        state = state_for(res.status, final, url, html=res.is_html, challenge=res.challenge)
        if state in ("error", "blocked"):
            if state == "blocked" and p.bump_challenge():
                p.stopped_reason = "Bot koruması (Cloudflare) taramayı engelliyor; sahte bulgu üretmemek için durdu"
            p.bump(state)
            p.bump(f"status_{res.status}")
            with self.svc.db.tx() as c:
                c.execute("UPDATE pages SET last_checked_at=?, last_status=?, last_error=? WHERE id=?",
                          (now_iso(), res.status, res.error or ("bot koruma sayfası" if state == "blocked" else
                                                                f"HTTP {res.status}"), page["id"]))
            return

        prev_state = page["state"] if page["state"] != "new" else None
        prev_snap = (self.svc.db.one("SELECT * FROM page_snapshots WHERE id=?", (page["current_snapshot_id"],))
                     if page["current_snapshot_id"] else None)
        prev_dict = ({"status": prev_snap["status"], "final_url": prev_snap["final_url"],
                      "hashes": json.loads(prev_snap["hashes_json"])} if prev_snap else None)
        snap: Snapshot | None = None
        if state == "ok":
            snap = extract(res.text or "", final, headers=res.headers, project_hosts=p.hosts, slots=slots,
                           slot_overrides=overrides)
            new = {"status": res.status, "final_url": final, "hashes": snap.hashes}

            def text_sim() -> float:
                old_text = self.blobs.get_text("text", prev_snap["text_blob"]) if prev_snap else None
                return similarity(old_text or "", snap.main_text)

            def churn() -> bool:
                return listing_churn(json.loads(prev_snap["fields_json"] or "{}") if prev_snap else None, snap.fields)

            change = compare(prev_state, prev_dict, state, new, text_sim, churn)
            meaningful = bool(change.kind) and (change.kind != "changed" or bool(set(change.fields) - {"links"}))
            if change.kind == "new" and p.baseline:
                meaningful = False
            # Taşınan veride (transfer yalnız veritabanını taşır) eski görüntünün HTML dosyası yoktur; değişmeyen
            # sayfa da yeni görüntüyle yazılır ki bulgu motoru sayfayı değerlendirebilsin (değişiklik sayılmaz).
            store = (prev_snap is None or prev_state != "ok" or meaningful
                     or not self.blobs.exists("html", prev_snap["html_blob"]))
        else:
            new = {"status": res.status, "final_url": final, "hashes": {}}
            change = compare(prev_state, prev_dict, state, new)
            meaningful = bool(change.kind) and not (change.kind == "new" and p.baseline)
            store = prev_snap is None or prev_state != state or meaningful

        now = now_iso()
        snapshot_id = page["current_snapshot_id"]
        with self.svc.db.tx() as c:
            if store:
                html_key = self.blobs.put("html", res.body) if state == "ok" and res.body else None
                text_key = self.blobs.put("text", snap.main_text.encode("utf-8")) if snap else None
                cur = c.execute(
                    "INSERT INTO page_snapshots(page_id, run_id, fetched_at, status, final_url, redirects_json,"
                    " content_type, bytes, elapsed_ms, valid, fields_json, hashes_json, html_blob, text_blob,"
                    " extractor_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
                    (page["id"], self.run_id, now, res.status, final, json.dumps(res.redirects), res.content_type,
                     len(res.body), res.elapsed_ms, json.dumps(snap.fields if snap else {}, ensure_ascii=False),
                     json.dumps(new["hashes"]), html_key, text_key, EXTRACTOR_VERSION))
                snapshot_id = int(cur.lastrowid)
            if meaningful:
                c.execute(
                    "INSERT INTO page_changes(project_id, page_id, run_id, detected_at, kind, fields_json, important,"
                    " from_snapshot_id, to_snapshot_id, summary_tr) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (p.id, page["id"], self.run_id, now, change.kind, json.dumps(change.fields + change.minor),
                     1 if change.important else 0, prev_snap["id"] if prev_snap else None, snapshot_id,
                     change.summary_tr))
            # Kapak ölçümü (Faz 54): yalnız bu çıkarımda ölçüldüyse yazılır; ölçülemediyse ya da sayfa artık
            # HTML/ok değilse sıfırlanır (eski ölçüm "kapak var/yok" diye gösterilmesin).
            cover = snap.cover if snap else None
            c.execute(
                "UPDATE pages SET state=?, last_status=?, last_checked_at=?, last_error=NULL, page_type=?,"
                " current_snapshot_id=?, etag=?, last_modified=?, excluded_reason=?, depth=CASE WHEN depth IS NULL"
                " OR depth > ? THEN ? ELSE depth END, last_changed_at=coalesce(?, last_changed_at),"
                " cover_selector=?, cover_url=?, cover_checked_at=? WHERE id=?",
                (state, res.status, now, type_key, snapshot_id, res.headers.get("etag"),
                 res.headers.get("last-modified"), "HTML değil" if state == "excluded" else None, depth, depth,
                 now if meaningful else None, cover.selector if cover else None, cover.url if cover else None,
                 now if cover else None, page["id"]))
            self._store_graph(c, p, page["id"], snap, now)
        p.bump(state)
        if meaningful:
            p.bump(f"change_{change.kind}")
            if change.important:
                p.bump("important_changes")
        if state == "redirect" and (urlsplit(final).hostname or "").lower() in p.hosts and self.kind != "pages":
            self._upsert_pages(p, {final: {"redirect"}})
            self._push(p, final, depth, "redirect")
        if snap is not None:
            self._discover(p, snap, depth)

    def _store_graph(self, c: Any, p: ProjectRun, page_id: int, snap: Snapshot | None, now: str) -> None:
        """Sayfanın bağlantı ve görsel kayıtları yalnızca değiştiyse yeniden yazılır: büyük sitelerde değişmeyen
        sayfalar için her gece yüz binlerce satır silinip yazılmaz."""
        links = snap.links[:MAX_LINKS_PER_PAGE] if snap else []
        new_links = sorted((x.url, int(x.internal), int(x.in_content), int(x.nofollow), x.anchor or "") for x in links)
        old_links = sorted((r[0], r[1], r[2], r[3], r[4] or "") for r in c.execute(
            "SELECT target_url, internal, in_content, nofollow, anchor FROM links WHERE source_page_id=?", (page_id,)))
        if new_links != old_links:
            c.execute("DELETE FROM links WHERE source_page_id=?", (page_id,))
            c.executemany(
                "INSERT INTO links(project_id, source_page_id, target_url, target_page_id, internal, in_content,"
                " nofollow, anchor) VALUES (?, ?, ?, CASE WHEN ?=1 THEN (SELECT id FROM pages WHERE project_id=?"
                " AND url=?) END, ?, ?, ?, ?)",
                [(p.id, page_id, x.url, int(x.internal), p.id, x.url, int(x.internal), int(x.in_content),
                  int(x.nofollow), x.anchor) for x in links])
        # Aynı görsel sayfada birden çok kez geçerse son kullanım kalır (image_usages birincil anahtarı).
        images = list({i.url: i for i in snap.images}.values()) if snap else []
        new_images = sorted((i.url, i.alt or "", i.role, int(i.optimized)) for i in images)
        old_images = sorted((r[0], r[1] or "", r[2], r[3]) for r in c.execute(
            "SELECT i.url, u.alt, u.role, u.optimized FROM image_usages u JOIN images i ON i.id=u.image_id"
            " WHERE u.page_id=?",
            (page_id,)))
        if new_images != old_images:
            c.execute("DELETE FROM image_usages WHERE page_id=?", (page_id,))
            for img in images:
                c.execute("INSERT INTO images(project_id, url, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?)"
                          " ON CONFLICT(project_id, url) DO UPDATE SET last_seen_at=excluded.last_seen_at",
                          (p.id, img.url, now, now))
                image_id = c.execute("SELECT id FROM images WHERE project_id=? AND url=?",
                                     (p.id, img.url)).fetchone()[0]
                c.execute("INSERT OR REPLACE INTO image_usages(image_id, page_id, alt, role, optimized)"
                          " VALUES (?, ?, ?, ?, ?)", (image_id, page_id, img.alt, img.role, int(img.optimized)))

    # --- bitiş -----------------------------------------------------------------------------------------------
    def _finish_project(self, p: ProjectRun) -> None:
        with self.svc.db.tx() as c:
            if p.sitemap_urls:
                c.executemany("UPDATE pages SET in_sitemap=1 WHERE project_id=? AND url=?",
                              [(p.id, u) for u in p.sitemap_urls])
        if self.sitemaps_only:
            p.stats["sitemap_urls"] = len(p.sitemap_urls)
            return
        with self.svc.db.tx() as c:
            # Hedefi o an envanterde olmayan iç bağlantılar (ör. bu taramada keşfedilen sayfalar) bağlanır.
            c.execute("UPDATE links SET target_page_id=(SELECT id FROM pages WHERE pages.project_id=links.project_id"
                      " AND pages.url=links.target_url) WHERE project_id=? AND internal=1 AND target_page_id IS NULL",
                      (p.id,))
            # Bu taramada görülen sayfalardaki görseller "görüldü" (kullanım kaydı değişmediyse yeniden yazılmaz).
            c.execute("UPDATE images SET last_seen_at=? WHERE project_id=? AND id IN (SELECT u.image_id FROM"
                      " image_usages u JOIN pages pg ON pg.id=u.page_id WHERE pg.project_id=? AND"
                      " pg.last_checked_at>=?)", (now_iso(), p.id, p.id, self.started_at))
            c.execute("UPDATE pages SET inlinks=(SELECT count(DISTINCT l.source_page_id) FROM links l WHERE"
                      " l.target_page_id=pages.id AND l.internal=1 AND l.source_page_id<>pages.id) WHERE project_id=?",
                      (p.id,))
        db = self.svc.db
        home = normalize(p.home_url)
        p.stats["orphans"] = int(db.scalar(
            "SELECT count(*) FROM pages WHERE project_id=? AND state='ok' AND inlinks=0 AND url<>?", (p.id, home)) or 0)
        p.stats["broken_links"] = int(db.scalar(
            "SELECT count(*) FROM links l JOIN pages t ON t.id=l.target_page_id WHERE l.project_id=? AND l.internal=1"
            " AND t.state<>'excluded' AND (t.state='removed' OR t.last_status>=400)", (p.id,)) or 0)
        p.stats["sitemap_urls"] = len(p.sitemap_urls)
        p.stats["gsc_urls"] = len(p.gsc_urls)
        try:
            from pcc.crawl.alerts import evaluate_after_crawl

            evaluate_after_crawl(self.svc, p, run_id=self.run_id, complete=not p.stopped_reason,
                                 full=self.kind != "pages")
        except Exception:
            log.exception("Felaket dedektörleri çalışamadı: %s", p.name)

    def _gc_blobs(self) -> None:
        n = self.keep_snapshots
        db = self.svc.db
        keep: dict[str, set[str]] = {}
        for kind, col in (("html", "html_blob"), ("text", "text_blob")):
            rows = db.query(f"SELECT {col} AS k FROM (SELECT {col}, row_number() OVER (PARTITION BY page_id ORDER BY"  # noqa: S608
                            f" id DESC) AS rn FROM page_snapshots WHERE {col} IS NOT NULL) WHERE rn <= ?", (n,))
            keep[kind] = {r["k"] for r in rows}
        removed = 0
        for kind in ("html", "text"):
            removed += self.blobs.gc(kind, keep[kind])
        if removed:
            log.info("Eski sayfa kopyaları temizlendi: %s dosya", removed)

    def _summary(self, duration_s: float) -> dict[str, Any]:
        return {
            "duration_s": round(duration_s, 1),
            "pages_total": self._total,
            "pages_done": self._done,
            "remaining": sum(len(q) for q in self._queues.values()),
            "stop_reason": self.stop_reason,
            "projects": {str(p.id): {"name": p.name, "server": p.server_key, "stats": dict(p.stats),
                                     "baseline": p.baseline,
                                     "stopped_reason": p.stopped_reason, "robots_status": p.robots_status,
                                     "sitemaps": p.sitemaps[:50]} for p in self.projects},
            "servers": self.budgets.stats(),
        }
