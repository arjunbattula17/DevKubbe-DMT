# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görsel Merkezi servisi.

Görsel envanteri (adres, kullanıldığı sayfalar, alt metni) Faz 4'ten beri `images`/`image_usages`'ta
duruyor (bkz. pcc.crawl.runner, pcc.crawl.extract.ImageOut). Bu servis:
1. Henüz indirilmemiş/değişmiş görselleri indirir (yalnızca izlenen projenin kendi herkese açık
   sayfalarındaki adreslere, Faz 4'ün nezaket/bütçe altyapısıyla — pcc.crawl.polite.Budgets,
   pcc.crawl.fetcher.CrawlFetcher), ölçü/biçim/bayt/hash çıkarır, küçük olanları yerel önbellekte saklar
   (çevrimdışı önizleme).
2. Filtreler: eksik, kopya, yanlış format, büyük, alt yok, OG yok, kapak yok (Faz 54), referanssız.

Bu modül hiçbir üçüncü tarafa (GSC, IndexNow, vb.) istek atmaz; yalnızca site sahibinin zaten izlediği
kendi sayfalarının herkese açık görsellerini okur — Faz 4'ün sayfa taramasıyla aynı mantık.
"""

from __future__ import annotations

import threading
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from pcc.crawl.blobstore import BlobStore
from pcc.crawl.fetcher import CrawlFetcher
from pcc.crawl.polite import Budgets
from pcc.images.model import (
    FILTER_DETAILS_TR,
    FILTER_TITLES_TR,
    FORMAT_SUGGESTION_BYTES,
    HEAVY_RASTER_FORMATS,
    LARGE_BYTES,
    MAX_DOWNLOAD_BYTES,
)
from pcc.images.probe import probe
from pcc.timeutil import iso, now_iso, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

_SAMPLE_LIMIT = 100
# Vadesi gelen görsel (Faz 64): hiç indirilmemiş; ya da bugün kullanımda olup son indirmesi REFETCH_DAYS günden
# eski (koşullu istekle denetlenir, değişmediyse gövde inmez); ya da indirilemeyip RETRY_FAILED_HOURS geçmiş; ya da
# son indirmeden sonra ilk kez görülmüş. Gece taraması her görselin last_seen_at'ını yenilediği için eski kural
# (last_fetched_at < last_seen_at) her gece aynı değişmemiş görselleri yeniden indiriyordu.
REFETCH_DAYS = 7
RETRY_FAILED_HOURS = 24
NEEDS_FETCH = frozenset({"missing", "blocked", "wrong_format", "large", "duplicate"})

# Sorun filtreleri yalnız bugün bir sayfada kullanılan görsellere bakar: sitede artık geçmeyen eski adresler
# (ör. http→https geçişi, yeniden adlandırılan dosya) "Kullanılmayan"da bilgi olarak kalır, sorun sayılmaz.
_IN_USE = "EXISTS (SELECT 1 FROM image_usages u WHERE u.image_id=i.id)"
# Ziyaretçiye ham dosyanın gittiği kullanımlar: og:image (paylaşım önizlemesi) ya da sayfada doğrudan gösterim.
# /_next/image?url=… ile sunulan görselde ziyaretçiye küçültülmüş WebP/AVIF gider; kaynak bayt sorun sayılmaz.
_SERVED_RAW = "EXISTS (SELECT 1 FROM image_usages u WHERE u.image_id=i.id AND (u.role='og' OR u.optimized=0))"
# og:image'de sosyal ağlar JPEG/PNG bekler: WebP/AVIF önerisi yalnız sayfada ham gösterilen görsellere.
_IN_PAGE_RAW = "EXISTS (SELECT 1 FROM image_usages u WHERE u.image_id=i.id AND u.role<>'og' AND u.optimized=0)"
_STATIC_IMAGE_EXT = (".avif", ".bmp", ".gif", ".ico", ".jpeg", ".jpg", ".png", ".svg", ".webp")

_IMAGE_FILTER_WHERE = {
    "missing": ("i.last_fetched_at IS NOT NULL AND (i.last_status IS NULL OR i.last_status=0 OR i.last_status>=400)"
                f" AND {_IN_USE}"),
    "wrong_format": f"i.format IN ({', '.join('?' * len(HEAVY_RASTER_FORMATS))}) AND i.bytes > ? AND {_IN_PAGE_RAW}",
    "large": f"i.bytes > ? AND {_SERVED_RAW}",
    "missing_alt": ("EXISTS (SELECT 1 FROM image_usages u WHERE u.image_id=i.id AND u.role='content'"
                    " AND (u.alt IS NULL OR trim(u.alt)=''))"),
    "orphan": "NOT EXISTS (SELECT 1 FROM image_usages u WHERE u.image_id=i.id)",
}
# Başka alan adındaki görselde bu durumlar "dosya yok" değil, o sitenin bot/sunucu engelidir (ör. Wikimedia DevKubbe
# sunucusuna 403 döner, ziyaretçinin tarayıcısına 200). Eksik sayılmaz, "Doğrulanamadı"da gösterilir (kural 6).
BLOCKED_STATUSES = (401, 403, 429)
# Düzeltilmesi beklenen görsel (büyük/biçim) normal 7 günlük döngüyü beklemez: sitede düzelince ertesi gün görünsün.
_PROBLEM = (f"({_IN_USE} AND i.bytes > ? AND (i.bytes > ? OR i.format IN"
            f" ({', '.join('?' * len(HEAVY_RASTER_FORMATS))})))")
_PROBLEM_PARAMS = (FORMAT_SUGGESTION_BYTES, LARGE_BYTES, *HEAVY_RASTER_FORMATS)
_USAGE_PAGES = 3  # listede görselin kullanıldığı ilk birkaç sayfa
# Tarayıcının görsel isteğindeki Accept: biçimi Accept'e göre seçen CDN/proxy (Unsplash auto=format, img-proxy)
# ziyaretçiye AVIF/WebP verir; genel Accept ile JPEG alıp yanlış "büyük/yanlış biçim" sayıyorduk.
_ACCEPT = "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"


class ImagesServiceError(ValueError):
    pass


class Images:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db
        self.blobs = BlobStore(svc.paths.blobs)

    # --- filtreler / envanter ------------------------------------------------------------------------------
    def summary(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        total = int(self.db.scalar("SELECT count(*) FROM images WHERE project_id=?", (project_id,)) or 0)
        counts: dict[str, int] = {}
        for kind in _IMAGE_FILTER_WHERE:
            counts[kind] = self._count(project_id, kind)
        missing, blocked = self._split_failed(project_id)
        counts["missing"], counts["blocked"] = len(missing), len(blocked)
        counts["missing_og"] = int(self.db.scalar(
            "SELECT count(*) FROM pages p WHERE p.project_id=? AND p.state='ok' AND NOT EXISTS"
            " (SELECT 1 FROM image_usages u JOIN images i ON i.id=u.image_id"
            "  WHERE u.page_id=p.id AND u.role='og')", (project_id,)) or 0)
        cover = self._cover_stats(project_id)
        counts["no_cover"] = cover["missing"]
        counts["duplicate"] = self._duplicate_image_count(project_id)
        fetched = self.db.one(
            "SELECT count(*) AS n, max(last_fetched_at) AS last FROM images WHERE project_id=?"
            " AND last_fetched_at IS NOT NULL", (project_id,)) or {}
        # İndirme gerektiren filtreler hiç indirme yapılmadıysa ölçülmemiştir: 0 değil, None döner (kural 6).
        unmeasured = not fetched.get("n")
        # Site hiç taranmadıysa sayfadan okunan sayılar da (alt metni, og:image, sahipsiz…) ölçülmemiştir.
        crawled = total > 0 or self.db.scalar(
            "SELECT 1 FROM pages WHERE project_id=? AND current_snapshot_id IS NOT NULL LIMIT 1",
            (project_id,)) is not None
        filters: list[dict[str, Any]] = []
        for k, v in counts.items():
            item: dict[str, Any] = {"kind": k, "title_tr": FILTER_TITLES_TR[k], "detail_tr": FILTER_DETAILS_TR[k],
                                    "needs_fetch": k in NEEDS_FETCH,
                                    "count": None if not crawled or (unmeasured and k in NEEDS_FETCH) else v}
            if k == "no_cover":
                # Kapak seçicili sayfa tipi yoksa ya da hiçbir sayfa bu seçiciyle ölçülmediyse sayı yok (kural 6).
                item["count"] = cover["missing"] if cover["measured"] else None
                item["cover"] = {key: cover[key] for key in ("eligible", "measured", "unmeasured", "types")}
            filters.append(item)
        return {"project_id": project_id, "crawled": crawled, "total": total, "fetched": int(fetched.get("n") or 0),
                "last_fetched_at": fetched.get("last"), "filters": filters}

    # --- kapak görseli (Faz 54) ----------------------------------------------------------------------------
    def _cover_types(self, project_id: int) -> list[dict[str, Any]]:
        """Kendi cover_image seçicisini tanımlayan sayfa tipleri. Genel varsayılan seçici ("article img, main img")
        her tipte geçerli olduğundan uygunluk ölçütü olamaz: ana sayfa ya da iletişim sayfası "kapak yok" çıkardı."""
        return [{"key": t["key"], "name_tr": t["name_tr"], "selector": t["slots"]["cover_image"]}
                for t in self.svc.page_types.list(project_id) if t["slots"].get("cover_image")]

    @staticmethod
    def _cover_cte(types: list[dict[str, Any]]) -> tuple[str, tuple[Any, ...]]:
        values = ", ".join("(?, ?)" for _ in types)
        return f"WITH ct(key, sel) AS (VALUES {values})", tuple(v for t in types for v in (t["key"], t["selector"]))

    # Ölçüldü: bu çıkarıcı sürümüyle ve sayfa tipinin bugünkü seçicisiyle ölçüldü (seçici değiştiyse eskidir).
    _COVER_MEASURED = "p.cover_checked_at IS NOT NULL AND p.cover_selector = ct.sel"

    def _cover_stats(self, project_id: int) -> dict[str, Any]:
        types = self._cover_types(project_id)
        if not types:
            return {"eligible": 0, "measured": 0, "missing": 0, "unmeasured": 0, "types": []}
        cte, params = self._cover_cte(types)
        row = self.db.one(
            f"{cte} SELECT count(*) AS eligible, coalesce(sum({self._COVER_MEASURED}), 0) AS measured,"  # noqa: S608
            f" coalesce(sum({self._COVER_MEASURED} AND p.cover_url IS NULL), 0) AS missing"
            " FROM pages p JOIN ct ON ct.key = p.page_type WHERE p.project_id=? AND p.state='ok'",
            (*params, project_id)) or {}
        eligible, measured = int(row.get("eligible") or 0), int(row.get("measured") or 0)
        return {"eligible": eligible, "measured": measured, "missing": int(row.get("missing") or 0),
                "unmeasured": eligible - measured, "types": types}

    def _list_no_cover(self, project_id: int, limit: int) -> dict[str, Any]:
        stats = self._cover_stats(project_id)
        rows: list[dict[str, Any]] = []
        if stats["types"]:
            cte, params = self._cover_cte(stats["types"])
            rows = self.db.query(
                f"{cte} SELECT p.id, p.url, p.page_type, p.state, p.cover_selector, p.cover_checked_at"  # noqa: S608
                f" FROM pages p JOIN ct ON ct.key = p.page_type WHERE p.project_id=? AND p.state='ok'"
                f" AND {self._COVER_MEASURED} AND p.cover_url IS NULL ORDER BY p.url LIMIT ?",
                (*params, project_id, limit))
        # items: eski istemci (Faz 54 öncesi) bilinmeyen filtrede items listesini okur; boş liste çökmesini önler.
        return {"project_id": project_id, "filter": "no_cover", "pages": rows, "items": [],
                "cover": {key: stats[key] for key in ("eligible", "measured", "unmeasured", "types")}}

    def _project_hosts(self, project_id: int) -> set[str]:
        row = self.svc.projects.get(project_id)
        hosts = {h["host"].lower() for h in self.db.query(
            "SELECT host FROM project_hosts WHERE project_id=?", (project_id,))}
        if row.get("primary_domain"):
            hosts.add(row["primary_domain"].lower())
        return hosts

    @staticmethod
    def _is_own(url: str, hosts: set[str]) -> bool:
        """Görsel projenin kendi alan adında mı (alt alan adı dahil: api.site.com, www.site.com)?"""
        host = url.split("://", 1)[-1].split("/", 1)[0].split("?", 1)[0].split(":", 1)[0].lower()
        bare = {h.removeprefix("www.") for h in hosts}
        host = host.removeprefix("www.")
        return host in bare or any(host.endswith("." + h) for h in bare)

    def _split_failed(self, project_id: int, *, with_rows: bool = False) -> tuple[list[Any], list[Any]]:
        """Kullanımdaki indirilemeyen görseller: (eksik, dış sitenin engellediği). Sıra: en son görülen önce."""
        cols = ("i.*, (SELECT count(*) FROM image_usages u WHERE u.image_id=i.id) AS usage_count" if with_rows
                else "i.id, i.url, i.last_status")
        rows = self.db.query(
            f"SELECT {cols} FROM images i WHERE i.project_id=? AND ({_IMAGE_FILTER_WHERE['missing']})"  # noqa: S608
            " ORDER BY i.last_seen_at DESC", (project_id,))
        hosts = self._project_hosts(project_id)
        missing: list[Any] = []
        blocked: list[Any] = []
        for r in rows:
            foreign_block = r["last_status"] in BLOCKED_STATUSES and not self._is_own(r["url"], hosts)
            (blocked if foreign_block else missing).append(r)
        return missing, blocked

    def _with_pages(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Her görsele kullanıldığı ilk birkaç sayfanın adresini ekler (düzeltmek için hangi sayfaya bakılacağı)."""
        out = []
        for r in rows:
            item = self._decorate(r)
            item["pages"] = [p["url"] for p in self.db.query(
                "SELECT p.url FROM image_usages u JOIN pages p ON p.id=u.page_id WHERE u.image_id=?"
                " ORDER BY p.url LIMIT ?", (item["id"], _USAGE_PAGES))]
            out.append(item)
        return out

    def _count(self, project_id: int, kind: str) -> int:
        where, params = self._filter_sql(kind)
        return int(self.db.scalar(f"SELECT count(*) FROM images i WHERE i.project_id=? AND ({where})",  # noqa: S608
                                  (project_id, *params)) or 0)

    def _filter_sql(self, kind: str) -> tuple[str, tuple[Any, ...]]:
        if kind == "wrong_format":
            return _IMAGE_FILTER_WHERE[kind], (*HEAVY_RASTER_FORMATS, FORMAT_SUGGESTION_BYTES)
        if kind == "large":
            return _IMAGE_FILTER_WHERE[kind], (LARGE_BYTES,)
        return _IMAGE_FILTER_WHERE[kind], ()

    @staticmethod
    def _resource_key(url: str) -> str:
        """Aynı dosyanın adres çeşitlerini (http/https, statik dosyada önbellek sorgusu) tek kaynağa indirger.

        `/a.jpg` ile `/a.jpg?v=3` aynı dosyadır, kopya değildir. Uzantısız yollarda (ör. `/api/img-proxy?url=...`)
        sorgu farklı kaynağı gösterir, korunur.
        """
        rest = url.split("://", 1)[-1]
        path = rest.split("?", 1)[0].split("#", 1)[0]
        if path.lower().endswith(_STATIC_IMAGE_EXT):
            return path
        return rest.split("#", 1)[0]

    def _duplicate_groups(self, project_id: int) -> list[dict[str, Any]]:
        rows = self.db.query(
            f"SELECT i.* FROM images i WHERE i.project_id=? AND i.sha256 IS NOT NULL AND {_IN_USE}"  # noqa: S608
            " ORDER BY i.url", (project_id,))
        by_hash: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_hash.setdefault(r["sha256"], []).append(r)
        groups = [{"sha256": h, "count": len(imgs), "images": imgs} for h, imgs in by_hash.items()
                  if len({self._resource_key(i["url"]) for i in imgs}) > 1]
        groups.sort(key=lambda g: -g["count"])
        return groups

    def _duplicate_image_count(self, project_id: int) -> int:
        return sum(g["count"] for g in self._duplicate_groups(project_id))

    def list(self, project_id: int, *, filter_kind: str | None = None, limit: int = _SAMPLE_LIMIT) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        if filter_kind == "missing_og":
            return self._list_missing_og(project_id, limit)
        if filter_kind == "duplicate":
            return self._list_duplicates(project_id, limit)
        if filter_kind == "no_cover":
            return self._list_no_cover(project_id, limit)
        if filter_kind in ("missing", "blocked"):
            missing, blocked = self._split_failed(project_id, with_rows=True)
            failed = (missing if filter_kind == "missing" else blocked)[:limit]
            return {"project_id": project_id, "filter": filter_kind, "items": self._with_pages(failed)}
        where = "1=1"
        params: tuple[Any, ...] = ()
        if filter_kind:
            if filter_kind not in _IMAGE_FILTER_WHERE:
                raise ImagesServiceError(f"Bilinmeyen filtre: {filter_kind}")
            where, params = self._filter_sql(filter_kind)
        rows = self.db.query(
            f"SELECT i.*, (SELECT count(*) FROM image_usages u WHERE u.image_id=i.id) AS usage_count"  # noqa: S608
            f" FROM images i WHERE i.project_id=? AND ({where}) ORDER BY i.last_seen_at DESC LIMIT ?",
            (project_id, *params, limit))
        items = self._with_pages(rows) if filter_kind else [self._decorate(r) for r in rows]
        return {"project_id": project_id, "filter": filter_kind, "items": items}

    def _list_duplicates(self, project_id: int, limit: int) -> dict[str, Any]:
        items = [{**g, "images": self._with_pages(g["images"])}
                 for g in self._duplicate_groups(project_id)[:limit]]
        return {"project_id": project_id, "filter": "duplicate", "groups": items}

    def _list_missing_og(self, project_id: int, limit: int) -> dict[str, Any]:
        rows = self.db.query(
            "SELECT p.id, p.url, p.page_type, p.state FROM pages p WHERE p.project_id=? AND p.state='ok'"
            " AND NOT EXISTS (SELECT 1 FROM image_usages u JOIN images i ON i.id=u.image_id"
            " WHERE u.page_id=p.id AND u.role='og') ORDER BY p.url LIMIT ?", (project_id, limit))
        return {"project_id": project_id, "filter": "missing_og", "pages": rows}

    @staticmethod
    def _decorate(row: dict[str, Any]) -> dict[str, Any]:
        row = dict(row)
        row["ok"] = bool(row.get("last_status") and 200 <= row["last_status"] < 300)
        return row

    # --- indirme (salt-okunur, izlenen projenin kendi herkese açık görselleri) ------------------------------
    @staticmethod
    def _due_sql() -> tuple[str, tuple[Any, ...]]:
        """Vadesi gelen görsel koşulu (bkz. REFETCH_DAYS) ve parametreleri."""
        stale = iso(utcnow() - timedelta(days=REFETCH_DAYS))
        failed = iso(utcnow() - timedelta(hours=RETRY_FAILED_HOURS))
        return (f"(i.last_fetched_at IS NULL OR i.first_seen_at > i.last_fetched_at OR ({_IN_USE} AND ("
                "i.last_fetched_at < ? OR ((i.last_status IS NULL OR i.last_status=0 OR i.last_status>=400"
                f" OR {_PROBLEM}) AND i.last_fetched_at < ?))))", (stale, *_PROBLEM_PARAMS, failed))

    def has_due(self, project_id: int) -> bool:
        where, params = self._due_sql()
        return bool(self.db.scalar(f"SELECT 1 FROM images i WHERE i.project_id=? AND {where} LIMIT 1",  # noqa: S608
                                   (project_id, *params)))

    def fetch_due(self, project_id: int, *, ctx: JobContext | None = None, limit: int = 50,
                 client: Any = None, trusted_hosts: frozenset[str] = frozenset()) -> dict[str, Any]:
        row = self.svc.projects.get(project_id)
        hosts = self._project_hosts(project_id)
        # Sıra: kullanımdakiler, sorunlu (indirilemeyen/büyük/biçim) olanlar, hiç indirilmemişler, sonra en eski
        # indirilen (bkz. _due_sql). Sorunlular önce: büyük sitede (UD ~10.000 görsel) günlük sınır yüzünden sitede
        # düzeltilen görsel haftalarca eski hâliyle görünüyordu.
        where, params = self._due_sql()
        due = self.db.query(
            f"SELECT id, url, etag, last_modified, last_status, sha256 FROM images i"  # noqa: S608
            f" WHERE i.project_id=? AND {where} ORDER BY {_IN_USE} DESC,"
            f" ((i.last_status IS NOT NULL AND (i.last_status=0 OR i.last_status>=400)) OR {_PROBLEM}) DESC,"
            " i.last_fetched_at IS NOT NULL, i.last_fetched_at, i.last_seen_at DESC LIMIT ?",
            (project_id, *params, *_PROBLEM_PARAMS, limit))
        if not due:
            return {"project_id": project_id, "fetched": 0, "failed": 0, "checked": 0}
        own_client = client is None
        http_client = client or self._make_client()
        budgets = Budgets(concurrency=2, min_interval_ms=1000)
        fetcher = CrawlFetcher(http_client, budgets, trusted_hosts=trusted_hosts | hosts)
        stop = threading.Event()
        fetched = failed = unchanged = 0
        try:
            for i, img in enumerate(due):
                if ctx is not None:
                    ctx.check_cancel()
                    ctx.progress((i + 1) / len(due), f"Görsel {i + 1}/{len(due)}")
                server_key = (row.get("server_ref") or row.get("primary_domain") or "varsayilan").lower()
                # Koşullu istek yalnız elde ölçüsü olan başarılı indirmede: 304 gelirse eski ölçü/hash geçerli kalır.
                conditional = bool(img["sha256"] and img["last_status"] and 200 <= img["last_status"] < 300)
                result = fetcher.get(img["url"], server_key=server_key, stop=stop, follow_hosts=hosts,
                                     etag=img["etag"] if conditional else None,
                                     last_modified=img["last_modified"] if conditional else None,
                                     accept=_ACCEPT, want_body="any", max_bytes=MAX_DOWNLOAD_BYTES)
                if result.stopped:
                    break
                if conditional and result.not_modified:
                    self._store_not_modified(img["id"])
                    unchanged += 1
                    continue
                self._store_result(img["id"], result)
                if result.status and 200 <= result.status < 300:
                    fetched += 1
                else:
                    failed += 1
        finally:
            if own_client:
                http_client.close()
        return {"project_id": project_id, "fetched": fetched, "failed": failed, "unchanged": unchanged,
                "checked": len(due)}

    def _make_client(self) -> Any:
        import httpx2

        return httpx2.Client(timeout=httpx2.Timeout(20.0, connect=10.0), follow_redirects=False)

    def _store_result(self, image_id: int, result: Any) -> None:
        now = now_iso()
        if result.status and 200 <= result.status < 300 and result.body:
            info = probe(result.body, result.content_type)
            sha256 = self.blobs.put("image", result.body) if len(result.body) <= MAX_DOWNLOAD_BYTES else None
            with self.db.tx() as c:
                c.execute(
                    "UPDATE images SET width=?, height=?, format=?, bytes=?, sha256=?, preview_blob=?,"
                    " last_fetched_at=?, last_status=?, last_error=NULL, etag=?, last_modified=? WHERE id=?",
                    (info.width, info.height, info.format, len(result.body), sha256, sha256, now,
                     result.status, result.headers.get("etag"), result.headers.get("last-modified"), image_id))
        else:
            with self.db.tx() as c:
                c.execute(
                    "UPDATE images SET last_fetched_at=?, last_status=?, last_error=? WHERE id=?",
                    (now, result.status or 0, result.error or "indirilemedi", image_id))

    def _store_not_modified(self, image_id: int) -> None:
        """304: dosya değişmedi — ölçü, hash ve önizleme aynen geçerli; yalnız denetim zamanı yenilenir."""
        with self.db.tx() as c:
            c.execute("UPDATE images SET last_fetched_at=?, last_error=NULL WHERE id=?", (now_iso(), image_id))

    def preview_bytes(self, project_id: int, image_id: int) -> bytes | None:
        row = self.db.one("SELECT preview_blob FROM images WHERE id=? AND project_id=?", (image_id, project_id))
        if row is None or not row["preview_blob"]:
            return None
        return self.blobs.get("image", row["preview_blob"])
