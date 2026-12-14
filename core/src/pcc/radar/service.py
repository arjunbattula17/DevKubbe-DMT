# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı (Faz 69): umre/hac ile ilgili yeni haber ve konuları toplayıp projelere makale önerisi çıkarır.

Akış: kaynaklar saatte bir okunur (`radar.fetch`) → anahtar kelimeye uyan haberler saklanır → benzer başlıklar tek
konuda birleşir → konu, anahtar kelimeleri tutan projelerle eşlenir → Claude günde bir kez (resmî kaynakta hemen)
puanlar ve makale önerisi yazar (`radar.evaluate`) → sabah raporu (`radar.digest`) → kullanıcı "Makale yazdır" ile
Claude terminalinde taslak yazdırır (Faz 36 akışı, `kind='article'`) → taslak Blog Merkezi'nde yayına alınır.

Kurallar: kaynaklar yalnız GET ile, robots.txt'e uyarak okunur; kaynak ve haber silinmez (kural 2); puanlanmamış konu
"değerlendirilmedi" görünür, düşük sayılmaz (kural 6); her kullanıcı işlemi denetim kaydına yazılır. Yönetici olmayan
kullanıcı yalnız görebildiği projelerin eşleşmelerini görür.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import threading
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pcc.blog import strategy as article_strategy
from pcc.claude.runner import CliClaudeRunner
from pcc.context import resolve_actor
from pcc.projects import ProjectNotFound
from pcc.radar import evaluate, feeds, model, posts
from pcc.team.access import can_see, project_filter, visible_projects
from pcc.timeutil import iso, now_iso, parse_iso, tr_now, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.radar")

_URL = re.compile(r"^https?://[^/\s?#]+(/[^\s#]*)?$")
_LIST_MAX = 200

__all__ = ["Radar", "RadarError", "RadarNotFound"]


class RadarError(ValueError):
    pass


class RadarNotFound(RadarError):
    pass


def _path_key(url: str) -> str:
    """GSC sayfası ile blog adresini eşlemek için yol anahtarı (alan adı, sorgu, çapa ve sondaki / farkı yok)."""
    path = urlsplit(url if "://" in url else f"https://x{url if url.startswith('/') else '/' + url}").path
    return (path.rstrip("/") or "/").lower()


# Faz 72: "Yeni makale yazılabilir" eşleşmesi (SQL'de `t` konu, `tp` eşleşme). `write_new` ile aynı kural.
_WRITE_NEW_SQL = ("tp.action='yeni' AND tp.fit>=? AND tp.status IN ('yeni', 'izleniyor')"
                  " AND coalesce(t.eval_version, 1)>=?")
_WRITE_NEW_ARGS = (model.WRITE_NEW_FIT_MIN, model.EVAL_VERSION)


def write_new(match: dict[str, Any], eval_version: int | None) -> bool:
    """Bu sitede yeni makale yazılabilir mi: güncel istemle (strateji kuralı + benzer yazı tıkı) değerlendirilmiş,
    öneri yeni yazı, uygunluk yüksek ve konu hâlâ açık. Eski istemin puanı bu kararı vermez (şişkin olabilir)."""
    fit = match.get("fit")
    return (match.get("action") == "yeni" and fit is not None and int(fit) >= model.WRITE_NEW_FIT_MIN
            and match.get("status") in model.OPEN_STATUSES and (eval_version or 1) >= model.EVAL_VERSION)


def _loads(raw: str | None, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except ValueError:
        return default


class Radar:
    def __init__(self, svc: Services, *, transport: Any = None) -> None:
        self.svc = svc
        self.db = svc.db
        self.transport = transport  # testlerde httpx2.MockTransport
        self.ollama_transport: Any = None  # Faz 69d: masaüstü kipinde Ollama (testlerde httpx2.MockTransport)
        self._lock = threading.Lock()

    # ==== kaynaklar ==================================================================================================
    def _pack(self) -> str:
        return str(self.svc.settings.get("radar.source_pack") or "")

    def _default_keywords(self) -> list[str]:
        return list(model.PACK_KEYWORDS.get(self._pack(), ()))

    def ensure_builtin(self) -> None:
        """Seçili paketin kaynakları bir kez eklenir; kullanıcı kapatsa/düzenlese de yeniden eklenmez ya da değişmez.
        Paket seçili değilse hiçbir kaynak eklenmez (kaynaklar elle eklenir)."""
        now = now_iso()
        with self.db.tx() as c:
            for s in model.SOURCE_PACKS.get(self._pack(), ()):
                c.execute(
                    "INSERT OR IGNORE INTO radar_sources(name, kind, url, link_prefix, lang, official, filter, enabled,"
                    " builtin, note, created_at, created_by, updated_at, updated_by)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'sistem', ?, 'sistem')",
                    (s["name"], s["kind"], s["url"], s.get("link_prefix"), s["lang"], s["official"], s["filter"],
                     s["enabled"], s["builtin"], s.get("note"), now, now))

    def ensure_presets(self) -> list[str]:
        """Hazır site ayarları (kurulum profilindeki `radar.presets`, `pcc.profile`) yalnız sunucuda ve o projede
        radar ayarı hiç yoksa bir kez yazılır: kullanıcı sonra kapatır ya da kelimeleri değiştirirse dokunulmaz.
        Masaüstü ajanında uygulanmaz (aynı kaynaklar iki yerden okunmasın, Claude değerlendirmesi iki kez
        çalışmasın)."""
        if not self.svc.cfg.server:
            return []
        applied: list[str] = []
        now = now_iso()
        for slug, preset in self.svc.profile.radar_presets.items():
            row = self.db.one("SELECT id, name FROM projects WHERE slug=? AND status != 'archived'", (slug,))
            if row is None:
                continue
            keywords = json.dumps(model.normalize_keywords(list(preset["keywords"])), ensure_ascii=False)
            with self.db.tx() as c:
                done = c.execute(
                    "INSERT OR IGNORE INTO radar_project_settings(project_id, enabled, keywords_json, focus_tr,"
                    " updated_at, updated_by) VALUES (?, 1, ?, ?, ?, 'sistem')",
                    (row["id"], keywords, preset["focus"], now)).rowcount
            if done:
                applied.append(slug)
                self.svc.audit.record("radar.preset", f"Gündem Radarı: {row['name']} için hazır ayar açıldı",
                                      actor_type="system", actor="sistem", project_id=int(row["id"]),
                                      details={"keywords": json.loads(keywords), "focus": preset["focus"]})
        return applied

    def sources(self) -> list[dict[str, Any]]:
        self.ensure_builtin()
        rows = self.db.query(
            "SELECT s.*, (SELECT count(*) FROM radar_items i WHERE i.source_id=s.id) AS item_count"
            " FROM radar_sources s ORDER BY s.enabled DESC, s.official DESC, s.name COLLATE NOCASE")
        for r in rows:
            r.pop("etag", None)
            r.pop("last_modified", None)
            r["enabled"] = bool(r["enabled"])
            r["official"] = bool(r["official"])
            r["kind_tr"] = model.SOURCE_KIND_TR.get(r["kind"], r["kind"])
            r["filter_tr"] = model.FILTER_TR.get(r["filter"], r["filter"])
        return rows

    def _source(self, source_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM radar_sources WHERE id=?", (source_id,))
        if row is None:
            raise RadarNotFound("Kaynak bulunamadı")
        return row

    @staticmethod
    def _clean_source(data: dict[str, Any], *, partial: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if "name" in data or not partial:
            name = model.clean_text(data.get("name"), 120)
            if not name:
                raise RadarError("Kaynak adı gerekli")
            out["name"] = name
        if "url" in data or not partial:
            url = str(data.get("url") or "").strip()
            if not _URL.match(url) or len(url) > 500:
                raise RadarError("Adres 'https://alanadi.com/...' biçiminde olmalı (en çok 500 karakter)")
            host = (urlsplit(url).hostname or "").lower()
            if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local") or re.match(
                    r"^(10|127|169\.254|192\.168|172\.(1[6-9]|2\d|3[01]))\.", host):
                raise RadarError("Yerel ağ adresleri kaynak olarak eklenemez")
            out["url"] = url
        if "kind" in data or not partial:
            if data.get("kind") not in model.SOURCE_KINDS:
                raise RadarError("Kaynak türü rss, sitemap ya da page olmalı")
            out["kind"] = data["kind"]
        if "link_prefix" in data:
            prefix = str(data.get("link_prefix") or "").strip()
            if prefix and (not prefix.startswith("/") or len(prefix) > 200):
                raise RadarError("Bağlantı öneki '/' ile başlamalı (ör. /duyurular/)")
            out["link_prefix"] = prefix or None
        if "lang" in data:
            if data["lang"] not in model.LANGS:
                raise RadarError("Dil tr, ar ya da en olmalı")
            out["lang"] = data["lang"]
        if "filter" in data:
            if data["filter"] not in model.FILTERS:
                raise RadarError("Süzgeç 'anahtar' ya da 'hepsi' olmalı")
            out["filter"] = data["filter"]
        for key in ("official", "enabled"):
            if key in data:
                if not isinstance(data[key], bool):
                    raise RadarError(f"{key} doğru/yanlış olmalı")
                out[key] = int(data[key])
        return out

    def add_source(self, data: dict[str, Any], *, actor: str = "kullanici") -> dict[str, Any]:
        clean = self._clean_source(data, partial=False)
        if clean["kind"] == "page" and not clean.get("link_prefix"):
            raise RadarError("Duyuru sayfası için bağlantı öneki gerekli (ör. /duyurular/): yoksa menü bağlantıları da"
                             " haber sayılır")
        if self.db.scalar("SELECT 1 FROM radar_sources WHERE url=?", (clean["url"],)):
            raise RadarError("Bu adres zaten kaynak listesinde")
        who = resolve_actor(actor)
        now = now_iso()
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO radar_sources(name, kind, url, link_prefix, lang, official, filter, enabled, created_at,"
                " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (clean["name"], clean["kind"], clean["url"], clean.get("link_prefix"), clean.get("lang", "tr"),
                 clean.get("official", 0), clean.get("filter", "anahtar"), clean.get("enabled", 1), now, who, now,
                 who))
            sid = int(cur.lastrowid)
        self.svc.audit.record("radar.source.add", f"Gündem Radarı: kaynak eklendi — {clean['name']}",
                              actor_type="user", actor=actor, entity_type="radar_source", entity_id=sid,
                              details={"url": clean["url"], "kind": clean["kind"]})
        return next(s for s in self.sources() if s["id"] == sid)

    def update_source(self, source_id: int, data: dict[str, Any], *, actor: str = "kullanici") -> dict[str, Any]:
        src = self._source(source_id)
        allowed = {k: v for k, v in data.items() if k in ("name", "link_prefix", "lang", "filter", "official",
                                                          "enabled")}
        clean = self._clean_source(allowed, partial=True)
        if not clean:
            return next(s for s in self.sources() if s["id"] == source_id)
        if src["kind"] == "page" and "link_prefix" in clean and not clean["link_prefix"]:
            raise RadarError("Duyuru sayfası için bağlantı öneki gerekli")
        sets = ", ".join(f"{k}=?" for k in clean)
        with self.db.tx() as c:
            c.execute(f"UPDATE radar_sources SET {sets}, updated_at=?, updated_by=? WHERE id=?",  # noqa: S608
                      (*clean.values(), now_iso(), resolve_actor(actor), source_id))
        self.svc.audit.record("radar.source.update", f"Gündem Radarı: kaynak güncellendi — {src['name']}",
                              actor_type="user", actor=actor, entity_type="radar_source", entity_id=source_id,
                              details={k: clean[k] for k in clean})
        return next(s for s in self.sources() if s["id"] == source_id)

    def test_source(self, data: dict[str, Any]) -> dict[str, Any]:
        """Kaynağı kaydetmeden okur: ilk 10 haber ve anahtar kelimeye uyan sayısı (ağ isteği, yalnız GET)."""
        clean = self._clean_source({k: data.get(k) for k in ("name", "url", "kind", "link_prefix")} | {
            "name": data.get("name") or "deneme"}, partial=False)
        compiled = model.compile_keywords(self._union_keywords())
        try:
            with feeds.Reader(transport=self.transport) as reader:
                got = reader.fetch(clean["url"])
                entries = feeds.parse(clean["kind"], got.body, got.final_url, clean.get("link_prefix"))
        except feeds.FeedError as exc:
            return {"ok": False, "error_tr": str(exc), "total": 0, "matching": 0, "items": []}
        rows = []
        matching = 0
        for e in entries:
            hits = model.match_keywords(f"{e.title} {e.summary or ''}", compiled)
            matching += bool(hits)
            if len(rows) < 10:
                rows.append({"title": e.title, "url": e.url, "published_at": e.published_at, "keywords": hits})
        return {"ok": True, "error_tr": None, "total": len(entries), "matching": matching, "items": rows}

    # ==== proje ayarları =============================================================================================
    def _settings_rows(self) -> dict[int, dict[str, Any]]:
        return {int(r["project_id"]): r for r in self.db.query("SELECT * FROM radar_project_settings")}

    def _enabled_projects(self) -> dict[int, dict[str, Any]]:
        """Radarı açık projeler: {id: {id, name, slug, domain, keywords, compiled}}."""
        out: dict[int, dict[str, Any]] = {}
        for r in self.db.query(
                "SELECT p.id, p.name, p.slug, p.primary_domain, s.keywords_json, s.focus_tr"
                " FROM radar_project_settings s"
                " JOIN projects p ON p.id=s.project_id WHERE s.enabled=1 AND p.status != 'archived'"):
            words = _loads(r["keywords_json"], None) or self._default_keywords()
            out[int(r["id"])] = {"id": int(r["id"]), "name": r["name"], "slug": r["slug"],
                                 "domain": r["primary_domain"], "keywords": words, "focus": r["focus_tr"],
                                 "compiled": model.compile_keywords(words)}
        return out

    def _union_keywords(self) -> list[str]:
        words: list[str] = []
        for p in self._enabled_projects().values():
            words += [w for w in p["keywords"] if w not in words]
        return words or self._default_keywords()

    def projects(self) -> list[dict[str, Any]]:
        cond, args = project_filter("p.id", visible_projects(self.db), allow_null=False)
        rows = self.db.query(
            "SELECT p.id, p.name, p.slug, p.primary_domain, s.enabled, s.keywords_json, s.focus_tr, s.updated_at,"  # noqa: S608
            " s.updated_by,"
            " (SELECT count(*) FROM radar_topic_projects tp WHERE tp.project_id=p.id) AS topic_count,"
            " (SELECT count(*) FROM radar_topic_projects tp WHERE tp.project_id=p.id AND tp.status='yeni')"
            " AS new_count FROM projects p LEFT JOIN radar_project_settings s ON s.project_id=p.id"
            f" WHERE p.status != 'archived'{' AND ' + cond if cond else ''} ORDER BY p.name COLLATE NOCASE", args)
        for r in rows:
            custom = _loads(r.pop("keywords_json"), None)
            r["enabled"] = bool(r["enabled"])
            r["custom_keywords"] = custom is not None
            r["keywords"] = custom if custom is not None else self._default_keywords()
        return rows

    def set_project(self, project_id: int, *, enabled: bool | None = None, keywords: list[str] | None = None,
                    reset_keywords: bool = False, focus: str | None = None,
                    actor: str = "kullanici") -> dict[str, Any]:
        """`focus`: None = değişmez, boş metin = silinir."""
        project = self.db.one("SELECT id, name FROM projects WHERE id=?", (project_id,))
        if project is None or not can_see(self.db, project_id):
            raise ProjectNotFound("Proje bulunamadı")
        current = self._settings_rows().get(project_id)
        new_enabled = int(enabled) if enabled is not None else (int(current["enabled"]) if current else 0)
        if reset_keywords:
            words_json = None
        elif keywords is not None:
            try:
                words = model.normalize_keywords(keywords)
            except ValueError as exc:
                raise RadarError(str(exc)) from exc
            if not words:
                raise RadarError("En az bir anahtar kelime gerekli (varsayılana dönmek için sıfırlayın)")
            words_json = json.dumps(words, ensure_ascii=False)
        else:
            words_json = current["keywords_json"] if current else None
        if focus is None:
            new_focus = current["focus_tr"] if current else None
        else:
            new_focus = model.clean_text(focus, model.FOCUS_MAX + 1) or None
            if new_focus and len(new_focus) > model.FOCUS_MAX:
                raise RadarError(f"Site odağı en çok {model.FOCUS_MAX} karakter olabilir")
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO radar_project_settings(project_id, enabled, keywords_json, focus_tr, updated_at,"
                " updated_by) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET"
                " enabled=excluded.enabled, keywords_json=excluded.keywords_json, focus_tr=excluded.focus_tr,"
                " updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                (project_id, new_enabled, words_json, new_focus, now_iso(), resolve_actor(actor)))
        self.svc.audit.record("radar.project", f"Gündem Radarı: {project['name']} — "
                              f"{'açık' if new_enabled else 'kapalı'}", actor_type="user", actor=actor,
                              project_id=project_id, details={"enabled": bool(new_enabled),
                                                              "keywords": _loads(words_json, None),
                                                              "focus": new_focus})
        if new_enabled:
            # Son haftanın konuları yeni ayarla yeniden eşlenir (yeni açılan proje boş başlamasın).
            since = iso(utcnow() - timedelta(days=model.TOPIC_WINDOW_DAYS))
            ids = [int(r["id"]) for r in self.db.query("SELECT id FROM radar_topics WHERE last_seen_at>=?", (since,))]
            self._match(ids)
        return next(p for p in self.projects() if p["id"] == project_id)

    # ==== toplama ====================================================================================================
    def _run_start(self, kind: str) -> int:
        with self.db.tx() as c:
            return int(c.execute("INSERT INTO radar_runs(kind, started_at) VALUES (?, ?)",
                                 (kind, now_iso())).lastrowid)

    def _run_end(self, run_id: int, *, ok: bool, summary_tr: str, error_tr: str | None = None,
                 details: dict[str, Any] | None = None) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE radar_runs SET finished_at=?, ok=?, summary_tr=?, error_tr=?, details_json=? WHERE id=?",
                      (now_iso(), int(ok), summary_tr, error_tr, json.dumps(details or {}, ensure_ascii=False),
                       run_id))

    def fetch_all(self, ctx: JobContext | None = None, *, source_id: int | None = None) -> dict[str, Any]:
        """Açık kaynakları okur, yeni haberleri saklar, konulara ayırır ve projelerle eşler."""
        with self._lock:
            return self._fetch_all(ctx, source_id)

    def _fetch_all(self, ctx: JobContext | None, source_id: int | None) -> dict[str, Any]:
        self.ensure_builtin()
        run_id = self._run_start("fetch")
        if source_id is not None:
            sources = [self._source(source_id)]
        else:
            sources = self.db.query("SELECT * FROM radar_sources WHERE enabled=1 ORDER BY id")
        compiled = model.compile_keywords(self._union_keywords())
        recent = self._recent_topics()
        touched: set[int] = set()
        new_items = 0
        errors: list[str] = []
        per_source: list[dict[str, Any]] = []
        with feeds.Reader(transport=self.transport) as reader:
            for n, src in enumerate(sources):
                if ctx is not None:
                    ctx.check_cancel()
                    ctx.progress(n / max(1, len(sources)), f"{src['name']} okunuyor")
                res = self._fetch_source(reader, src, compiled, recent, touched)
                new_items += res["new"]
                per_source.append({"id": src["id"], "name": src["name"], **res})
                if res.get("error_tr"):
                    errors.append(f"{src['name']}: {res['error_tr']}")
        self._match(sorted(touched))
        post_files = self._sync_published()
        new_topics = [t for t in touched if recent.get(t, {}).get("new")]
        summary = (f"{len(sources)} kaynak okundu, {new_items} yeni haber, {len(new_topics)} yeni konu"
                   + (f", {len(errors)} kaynakta hata" if errors else ""))
        # Kaynakların yarısından fazlası okunamadıysa tur başarılı sayılmaz (kural 6: 9/10 hatalı tur "tamam" değil).
        self._run_end(run_id, ok=bool(sources) and len(errors) * 2 <= len(sources), summary_tr=summary,
                      error_tr="; ".join(errors)[:2000] or None,
                      details={"sources": per_source, "new_topics": new_topics, "post_files": post_files})
        hot = self._queue_hot(new_topics)
        translate_queued = self._queue_translate()
        return {"summary_tr": summary, "new_items": new_items, "new_topics": len(new_topics), "errors": errors,
                "hot_queued": hot, "translate_queued": translate_queued}

    def _fetch_source(self, reader: feeds.Reader, src: dict[str, Any], compiled: list[Any],
                      recent: dict[int, dict[str, Any]], touched: set[int]) -> dict[str, Any]:
        now = now_iso()
        first_run = src["last_ok_at"] is None
        try:
            got = reader.fetch(src["url"], etag=None if first_run else src["etag"],
                               last_modified=None if first_run else src["last_modified"])
            entries = [] if got.status == 304 else feeds.parse(src["kind"], got.body, got.final_url,
                                                               src["link_prefix"])
        except feeds.FeedError as exc:
            with self.db.tx() as c:
                c.execute("UPDATE radar_sources SET last_run_at=?, last_error=? WHERE id=?", (now, str(exc), src["id"]))
            return {"new": 0, "seen": 0, "error_tr": str(exc)}
        keep_after = iso(utcnow() - timedelta(days=model.FIRST_RUN_KEEP_DAYS))
        new = 0
        for e in entries:
            if src["filter"] == "anahtar" and not model.match_keywords(f"{e.title} {e.summary or ''}", compiled):
                continue
            if self.db.scalar("SELECT 1 FROM radar_items WHERE source_id=? AND url=?", (src["id"], e.url)):
                continue
            # İlk okuma temel çizgidir: tarihsiz ya da eski haber saklanır ama konu açmaz (eski arşiv "yeni" görünmez).
            baseline = first_run and (e.published_at is None or e.published_at < keep_after)
            with self.db.tx() as c:
                item_id = int(c.execute(
                    "INSERT INTO radar_items(source_id, url, title, summary, publisher, published_at, fetched_at, lang)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (src["id"], e.url, e.title, e.summary, e.publisher, e.published_at, now, src["lang"])).lastrowid)
            if not baseline:
                new += 1
                touched.add(self._cluster(item_id, e, src, recent))
        with self.db.tx() as c:
            c.execute(
                "UPDATE radar_sources SET last_run_at=?, last_ok_at=?, last_error=NULL, last_seen=?, last_new=?,"
                " items_total=(SELECT count(*) FROM radar_items WHERE source_id=?), etag=coalesce(?, etag),"
                " last_modified=coalesce(?, last_modified) WHERE id=?",
                (now, now, len(entries), new, src["id"], got.etag, got.last_modified, src["id"]))
        return {"new": new, "seen": len(entries), "error_tr": None, "not_modified": got.status == 304}

    def _recent_topics(self) -> dict[int, dict[str, Any]]:
        since = iso(utcnow() - timedelta(days=model.TOPIC_WINDOW_DAYS))
        return {int(r["id"]): {"tokens": _loads(r["tokens_json"], []), "official": bool(r["official"]), "new": False}
                for r in self.db.query("SELECT id, tokens_json, official FROM radar_topics WHERE last_seen_at>=?",
                                       (since,))}

    def _cluster(self, item_id: int, e: feeds.Entry, src: dict[str, Any], recent: dict[int, dict[str, Any]]) -> int:
        toks = model.tokens(e.title)
        best, score = None, 0.0
        for tid, t in recent.items():
            s = model.same_topic(toks, t["tokens"])
            if s > score:
                best, score = tid, s
        now = now_iso()
        with self.db.tx() as c:
            if best is None:
                tid = int(c.execute(
                    "INSERT INTO radar_topics(title, tokens_json, first_seen_at, last_seen_at, official)"
                    " VALUES (?, ?, ?, ?, ?)", (e.title, json.dumps(toks, ensure_ascii=False), now, now,
                                                 int(src["official"]))).lastrowid)
                recent[tid] = {"tokens": toks, "official": bool(src["official"]), "new": True}
            else:
                tid = best
                if src["official"] and not recent[tid]["official"]:
                    # Resmî kaynağın başlığı konunun başlığı olur; eski Türkçe başlık yeniden yazılır.
                    c.execute("UPDATE radar_topics SET official=1, title=?, title_tr=NULL WHERE id=?", (e.title, tid))
                    recent[tid]["official"] = True
            c.execute("UPDATE radar_items SET topic_id=? WHERE id=?", (tid, item_id))
            c.execute(
                "UPDATE radar_topics SET last_seen_at=?,"
                " item_count=(SELECT count(*) FROM radar_items WHERE topic_id=?),"
                " source_count=(SELECT count(DISTINCT source_id) FROM radar_items WHERE topic_id=?) WHERE id=?",
                (now, tid, tid, tid))
        return tid

    def _match(self, topic_ids: list[int]) -> None:
        """Konuları radarı açık projelerin anahtar kelimeleriyle eşler (yeni eşleşme eklenir, var olan güncellenir;
        kullanıcının durumu/notu korunur, eşleşmesi kalkan satır silinmez)."""
        if not topic_ids:
            return
        projects = self._enabled_projects()
        if not projects:
            return
        now = now_iso()
        for tid in topic_ids:
            text = " ".join(f"{r['title']} {r['summary'] or ''}" for r in self.db.query(
                "SELECT title, summary FROM radar_items WHERE topic_id=?", (tid,)))
            with self.db.tx() as c:
                for pid, p in projects.items():
                    hits = model.match_keywords(text, p["compiled"])
                    if not hits:
                        continue
                    c.execute(
                        "INSERT INTO radar_topic_projects(topic_id, project_id, matched_json, matched_at)"
                        " VALUES (?, ?, ?, ?) ON CONFLICT(topic_id, project_id) DO UPDATE SET"
                        " matched_json=excluded.matched_json",
                        (tid, pid, json.dumps(hits, ensure_ascii=False), now))

    def _resolve_slugs(self) -> None:
        """Faz 70: taslağı yazılmış ama yazı adı bulunamamış eşleşme (sunucuda yazı push'tan sonra kopyaya girer):
        Claude çalışmasının değiştirdiği dosya Blog Merkezi'nde hangi yazıysa onun adı yazılır."""
        rows = self.db.query("SELECT tp.topic_id, tp.project_id, r.changed_files_json FROM radar_topic_projects tp"
                             " JOIN claude_fix_runs r ON r.id=tp.claude_run_id WHERE tp.status='taslak'"
                             " AND tp.post_slug IS NULL LIMIT 200")
        for r in rows:
            slug = self._slug_for_files(int(r["project_id"]), _loads(r["changed_files_json"], []))
            if slug:
                with self.db.tx() as c:
                    c.execute("UPDATE radar_topic_projects SET post_slug=? WHERE topic_id=? AND project_id=?"
                              " AND post_slug IS NULL", (slug, r["topic_id"], r["project_id"]))
                    self._add_post_row(c, int(r["topic_id"]), int(r["project_id"]), slug, None, "claude", "claude")

    def _slug_for_files(self, project_id: int, changed: list[Any]) -> str | None:
        norm = {str(f).replace("\\", "/").lstrip("./") for f in changed}
        if not norm:
            return None
        for p in self.db.query("SELECT slug, source_file FROM blog_posts WHERE project_id=?"
                               " AND source_file IS NOT NULL AND removed_at IS NULL", (project_id,)):
            sf = str(p["source_file"]).replace("\\", "/").lstrip("./")
            if sf in norm or any(sf.endswith("/" + n) or n.endswith("/" + sf) for n in norm):
                return str(p["slug"])
        return None

    def _sync_published(self) -> dict[str, Any]:
        """Depolardaki yazı kayıtları konulara bağlanır (Faz 75); bağlı yazısı Blog Merkezi'nde yayına giren taslak
        "yayında" olur."""
        files = self.sync_post_files()
        self._resolve_slugs()
        with self.db.tx() as c:
            c.execute(
                "UPDATE radar_topic_projects SET status='yayinda', status_at=?, status_by='sistem'"
                " WHERE status='taslak' AND (EXISTS (SELECT 1 FROM blog_posts b"
                " WHERE b.project_id=radar_topic_projects.project_id AND b.slug=radar_topic_projects.post_slug"
                " AND b.status='published' AND b.removed_at IS NULL) OR EXISTS (SELECT 1 FROM radar_topic_posts x"
                " JOIN blog_posts b ON b.project_id=x.project_id AND b.slug=x.slug AND b.status='published'"
                " AND b.removed_at IS NULL WHERE x.topic_id=radar_topic_projects.topic_id"
                " AND x.project_id=radar_topic_projects.project_id AND x.removed_at IS NULL))", (now_iso(),))
        # Veritabanlı sitede yazı blog_posts'a girmez; sitede açılan (taranmış) yazı yayındadır.
        for r in self.db.query("SELECT tp.topic_id, tp.project_id FROM radar_topic_projects tp JOIN blog_sources s"
                               " ON s.project_id=tp.project_id AND s.adapter='crawl_only' WHERE tp.status='taslak'"):
            self._refresh_written(int(r["topic_id"]), int(r["project_id"]), "sistem")
        return files

    # ==== yazı bağlantıları (Faz 75) =================================================================================
    def sync_post_files(self) -> dict[str, Any]:
        """Projelerin `.claude/gundem-radari.json` kayıtlarını okur ve yazıları konulara bağlar (dosyaya yazılmaz).
        Bozuk dosya/kayıt atlanır, hatası özete girer; dosyadan kalkan kayıt bağlantıyı silmez (kural 2)."""
        out: dict[str, Any] = {"files": 0, "linked": 0, "errors": []}
        for p in self.svc.agenda.repo_roots():
            path = Path(p["repo"]) / posts.FILE_REL
            if not path.is_file():
                continue
            out["files"] += 1
            try:
                if path.stat().st_size > posts.MAX_FILE_BYTES:
                    raise posts.PostsFileError(f"Dosya çok büyük (en fazla {posts.MAX_FILE_BYTES // 1024} KB)")
                entries, errors = posts.parse(path.read_text(encoding="utf-8-sig"))
            except (posts.PostsFileError, OSError, UnicodeDecodeError) as exc:
                out["errors"].append(f"{p['name']}: {exc}")
                continue
            out["errors"] += [f"{p['name']}: {e}" for e in errors]
            for e in entries:
                topic_id = self._topic_for_entry(e)
                if topic_id is None:
                    label = f"#{e['topic_id']}" if e["topic_id"] is not None else e["news_url"]
                    out["errors"].append(f"{p['name']}: konu bulunamadı ({label}, yazı {e['slug']})")
                    continue
                if self._link(topic_id, int(p["id"]), e["slug"], e["kind"], source="dosya", actor="sistem"):
                    out["linked"] += 1
        if out["errors"]:
            log.warning("Gündem Radarı yazı kayıtlarında %d sorun: %s", len(out["errors"]),
                        "; ".join(out["errors"][:5]))
        out["errors"] = out["errors"][:50]
        return out

    def _topic_for_entry(self, e: dict[str, Any]) -> int | None:
        if e["topic_id"] is not None:
            return int(e["topic_id"]) if self.db.scalar("SELECT 1 FROM radar_topics WHERE id=?", (e["topic_id"],)) \
                else None
        key = posts.news_key(e["news_url"])
        host = key.split("/", 1)[0]
        for r in self.db.query("SELECT topic_id, url FROM radar_items WHERE topic_id IS NOT NULL AND url LIKE ?",
                               (f"%{host}%",)):
            if posts.news_key(r["url"]) == key:
                return int(r["topic_id"])
        return None

    def _crawl_only(self, project_id: int) -> bool:
        return self.db.scalar("SELECT adapter FROM blog_sources WHERE project_id=?", (project_id,)) == "crawl_only"

    def _site_posts(self, project_id: int) -> list[dict[str, Any]]:
        """Blog Merkezi'nin yazı listesiyle aynı kaynak: veritabanlı sitede (crawl_only) yazılar blog_posts'ta değil,
        taranmış blog sayfalarındadır; sitede açılan yazı yayındadır."""
        if self._crawl_only(project_id):
            return self.svc.blog.crawl_rows(project_id)
        return self.db.query("SELECT slug, title, status, url_path FROM blog_posts WHERE project_id=?"
                             " AND removed_at IS NULL", (project_id,))

    def _canonical_slug(self, project_id: int, value: str) -> str | None:
        """Kayıttaki yazı adı/yolu/adresi → Blog Merkezi kısa adı (bulunamazsa None)."""
        v = value.strip()
        rows = self._site_posts(project_id)
        if any(r["slug"] == v for r in rows):
            return v
        key = _path_key(v)
        last = key.rsplit("/", 1)[-1]
        found = None
        for r in rows:
            if r["url_path"] and _path_key(r["url_path"]) == key:
                return str(r["slug"])
            if r["slug"] == last or r["slug"] == key.lstrip("/"):
                found = str(r["slug"])
        return found

    @staticmethod
    def _add_post_row(c: Any, topic_id: int, project_id: int, slug: str, kind: str | None, source: str,
                      actor: str) -> None:
        """Bağlantı satırı (yoksa eklenir; kaldırılmış satıra dokunmaz)."""
        if kind is None:
            action = c.execute("SELECT action FROM radar_topic_projects WHERE topic_id=? AND project_id=?",
                               (topic_id, project_id)).fetchone()
            kind = "guncelleme" if action and action[0] == "guncelle" else "yeni"
        c.execute("INSERT INTO radar_topic_posts(topic_id, project_id, slug, kind, source, linked_at, linked_by)"
                  " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(topic_id, project_id, slug) DO NOTHING",
                  (topic_id, project_id, slug[:posts.SLUG_MAX], kind, source, now_iso(), resolve_actor(actor)))

    def _link(self, topic_id: int, project_id: int, value: str, kind: str, *, source: str, actor: str) -> bool:
        """Yazıyı konuya bağlar; yeni bağlantı açıldıysa True. Dosya kaydı, kullanıcının kaldırdığı bağlantıyı yeniden
        açmaz. Blog Merkezi'nde henüz görünmeyen yazı (push edilmedi) kayıttaki adıyla bağlanır."""
        slug = (self._canonical_slug(project_id, value) or value.strip().strip("/"))[:posts.SLUG_MAX]
        row = self.db.one("SELECT kind, removed_at FROM radar_topic_posts WHERE topic_id=? AND project_id=?"
                          " AND slug=?", (topic_id, project_id, slug))
        if row is not None and (row["removed_at"] is None or source == "dosya"):
            if source == "elle" and row["kind"] != kind:
                with self.db.tx() as c:
                    c.execute("UPDATE radar_topic_posts SET kind=? WHERE topic_id=? AND project_id=? AND slug=?",
                              (kind, topic_id, project_id, slug))
            return False
        now = now_iso()
        who = resolve_actor(actor)
        with self.db.tx() as c:
            # Anahtar kelimeyle eşleşmemiş siteye yazılan yazı da görünsün: eşleşme satırı açılır.
            c.execute("INSERT INTO radar_topic_projects(topic_id, project_id, matched_json, matched_at)"
                      " VALUES (?, ?, '[]', ?) ON CONFLICT(topic_id, project_id) DO NOTHING",
                      (topic_id, project_id, now))
            c.execute("INSERT INTO radar_topic_posts(topic_id, project_id, slug, kind, source, linked_at, linked_by)"
                      " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(topic_id, project_id, slug) DO UPDATE SET"
                      " kind=excluded.kind, source=excluded.source, linked_at=excluded.linked_at,"
                      " linked_by=excluded.linked_by, removed_at=NULL, removed_by=NULL",
                      (topic_id, project_id, slug, kind, source, now, who))
        self._refresh_written(topic_id, project_id, actor)
        title = self.db.scalar("SELECT coalesce(title_tr, title) FROM radar_topics WHERE id=?", (topic_id,))
        self.svc.audit.record("radar.post_link", f"Gündem Radarı: {str(title)[:80]} — yazı bağlandı: {slug}",
                              actor_type="user" if source == "elle" else "system", actor=actor,
                              project_id=project_id, entity_type="radar_topic", entity_id=topic_id,
                              details={"slug": slug, "kind": kind, "source": source})
        return True

    def _refresh_written(self, topic_id: int, project_id: int, actor: str) -> None:
        """Bağlı yazılara göre eşleşmenin durumu: yazı varsa "yazıldı" (taslak/yayında), son bağlantı kaldırılınca
        "izleniyor". Elle "yayında" işaretlenmiş eşleşme taslak yazı bağlandı diye geri düşmez."""
        match = self.db.one("SELECT status, post_slug FROM radar_topic_projects WHERE topic_id=? AND project_id=?",
                            (topic_id, project_id))
        if match is None:
            return
        active = self.db.query(
            "SELECT x.slug, x.kind, b.status AS post_status FROM radar_topic_posts x LEFT JOIN blog_posts b"
            " ON b.project_id=x.project_id AND b.slug=x.slug AND b.removed_at IS NULL"
            " WHERE x.topic_id=? AND x.project_id=? AND x.removed_at IS NULL ORDER BY x.kind='guncelleme', x.linked_at",
            (topic_id, project_id))
        if active and self._crawl_only(project_id):
            live = {r["slug"]: r["status"] for r in self._site_posts(project_id)}
            active = [{**a, "post_status": live.get(a["slug"])} for a in active]
        if active:
            published =any(a["post_status"] == "published" for a in active) or match["status"] == "yayinda"
            status = "yayinda" if published else "taslak"
            slugs = [a["slug"] for a in active]
            primary = match["post_slug"] if match["post_slug"] in slugs else slugs[0]
        elif match["post_slug"] is not None and match["status"] in model.WRITTEN_STATUSES:
            status, primary = "izleniyor", None
        else:
            return
        if status == match["status"] and primary == match["post_slug"]:
            return
        with self.db.tx() as c:
            c.execute("UPDATE radar_topic_projects SET status=?, post_slug=?, status_at=?, status_by=?"
                      " WHERE topic_id=? AND project_id=?",
                      (status, primary, now_iso(), resolve_actor(actor), topic_id, project_id))

    def link_post(self, topic_id: int, project_id: int, slug: str, kind: str = "yeni", *,
                  actor: str = "kullanici") -> dict[str, Any]:
        """"Yazıyı bağla": Blog Merkezi'ndeki bir yazıyı bu konu için yazılmış/güncellenmiş olarak işaretler."""
        self.topic(topic_id)   # görünürlük denetimi
        if not can_see(self.db, project_id):
            raise RadarNotFound("Proje bulunamadı")
        if kind not in posts.KINDS:
            raise RadarError("Geçersiz yazı türü")
        canonical = self._canonical_slug(project_id, slug)
        if canonical is None:
            raise RadarError("Bu yazı Blog Merkezi'nde bulunamadı")
        self._link(topic_id, project_id, canonical, kind, source="elle", actor=actor)
        return self.topic(topic_id)

    def unlink_post(self, topic_id: int, project_id: int, slug: str, *, actor: str = "kullanici") -> dict[str, Any]:
        """Bağlantıyı kaldırır (satır silinmez; dosya kaydı onu yeniden açmaz)."""
        self._match_row(topic_id, project_id)
        row = self.db.one("SELECT removed_at FROM radar_topic_posts WHERE topic_id=? AND project_id=? AND slug=?",
                          (topic_id, project_id, slug))
        if row is None:
            raise RadarNotFound("Bu yazı bu konuya bağlı değil")
        if row["removed_at"] is None:
            with self.db.tx() as c:
                c.execute("UPDATE radar_topic_posts SET removed_at=?, removed_by=? WHERE topic_id=? AND project_id=?"
                          " AND slug=?", (now_iso(), resolve_actor(actor), topic_id, project_id, slug))
            self._refresh_written(topic_id, project_id, actor)
            title = self.db.scalar("SELECT coalesce(title_tr, title) FROM radar_topics WHERE id=?", (topic_id,))
            self.svc.audit.record("radar.post_unlink", f"Gündem Radarı: {str(title)[:80]} — yazı bağlantısı"
                                  f" kaldırıldı: {slug}", actor_type="user", actor=actor, project_id=project_id,
                                  entity_type="radar_topic", entity_id=topic_id, details={"slug": slug})
        return self.topic(topic_id)

    def _posts_of(self, topic_id: int, project_id: int, domain: str | None) -> list[dict[str, Any]]:
        base = f"https://{domain}" if domain else ""
        out = []
        crawled: dict[str, dict[str, Any]] | None = None
        for r in self.db.query(
                "SELECT x.slug, x.kind, x.source, x.linked_at, x.linked_by, b.title, b.status AS post_status,"
                " b.url_path FROM radar_topic_posts x LEFT JOIN blog_posts b ON b.project_id=x.project_id"
                " AND b.slug=x.slug AND b.removed_at IS NULL WHERE x.topic_id=? AND x.project_id=?"
                " AND x.removed_at IS NULL ORDER BY x.kind='guncelleme', x.linked_at", (topic_id, project_id)):
            if r["post_status"] is None and crawled is None:
                crawled = {p["slug"]: p for p in self._site_posts(project_id)} if self._crawl_only(project_id) else {}
            if r["post_status"] is None and r["slug"] in (crawled or {}):
                hit = crawled[r["slug"]]
                r.update(title=hit["title"], post_status=hit["status"], url_path=hit["url_path"])
            r["kind_tr"] = model.POST_KIND_TR[r["kind"]]
            r["source_tr"] = model.POST_SOURCE_TR[r["source"]]
            r["url"] = f"{base}{r['url_path']}" if base and r["url_path"] else None
            out.append(r)
        return out

    def _queue_hot(self, new_topics: list[int]) -> bool:
        """Resmî kaynaktan gelen ve bir projeyle eşleşen yeni konu varsa hemen değerlendirme işi açılır."""
        if not new_topics or not bool(self.svc.settings.get("radar.hot_enabled")):
            return False
        marks = ",".join("?" * len(new_topics))
        found = self.db.scalar(
            f"SELECT 1 FROM radar_topics t WHERE t.id IN ({marks}) AND t.official=1 AND t.eval_state='bekliyor'"  # noqa: S608
            " AND t.dismissed_at IS NULL"
            " AND EXISTS (SELECT 1 FROM radar_topic_projects tp JOIN radar_project_settings s"
            " ON s.project_id=tp.project_id AND s.enabled=1 WHERE tp.topic_id=t.id) LIMIT 1", new_topics)
        if not found:
            return False
        self.svc.queue.enqueue("radar.evaluate", payload={"hot": True}, title_tr="Gündem Radarı: resmî duyuru"
                               " değerlendirmesi", dedupe_key="radar.evaluate:hot")
        return True

    # ==== başlık çevirisi (Faz 69d, yerel Qwen) =======================================================================
    def _foreign_untranslated(self, limit: int) -> list[dict[str, Any]]:
        """Son 30 günde görülen, başlığı Türkçe olmayan kaynaktan gelen ve Türkçe başlığı henüz olmayan konular."""
        return self.db.query(
            "SELECT t.id, t.title FROM radar_topics t WHERE t.title_tr IS NULL AND t.last_seen_at>=?"
            " AND EXISTS (SELECT 1 FROM radar_items i JOIN radar_sources s ON s.id=i.source_id"
            " WHERE i.topic_id=t.id AND i.title=t.title AND s.lang<>'tr')"
            " ORDER BY t.last_seen_at DESC LIMIT ?", (iso(utcnow() - timedelta(days=30)), limit))

    def _queue_translate(self) -> bool:
        """Yeni okunan yabancı başlık varsa çeviri işi hemen kuyruğa girer (aynı anda tek iş)."""
        if not bool(self.svc.settings.get("radar.translate_enabled")) or not self._foreign_untranslated(1):
            return False
        self.svc.queue.enqueue("radar.translate", title_tr="Gündem Radarı: başlık çevirisi (Qwen)",
                               dedupe_key="radar.translate")
        return True

    def translate_titles(self, ctx: JobContext | None = None) -> dict[str, Any]:
        """Yabancı dildeki konu başlıklarını yerel Qwen (Ollama) ile Türkçeye çevirir; Claude kullanılmaz. Sunucuda
        Ollama'lı ajana gider. Yalnız Türkçe başlığı boş olan konuya yazar."""
        from pcc.radar import translate

        if not bool(self.svc.settings.get("radar.translate_enabled")):
            return {"summary_tr": "Başlık çevirisi kapalı", "translated": 0,
                    "skipped_tr": "Gündem Radarı başlık çevirisi ayarlardan kapalı"}
        rows = self._foreign_untranslated(model.TITLE_BATCH)
        if not rows:
            return {"summary_tr": "Çevrilecek yabancı başlık yok", "translated": 0}
        model_name = str(self.svc.settings.get("radar.translate_model"))
        titles = [{"id": int(r["id"]), "title": r["title"]} for r in rows]
        allowed = {t["id"] for t in titles}
        cancel = (lambda: ctx.cancelled()) if ctx is not None else None
        if ctx is not None:
            ctx.progress(None, f"Qwen {len(titles)} başlığı çeviriyor")
        got: dict[int, str] = {}
        if self.svc.cfg.server:
            from pcc.agents import caps

            out = self.svc.hub.call(
                "ollama.translate", {"titles": titles, "model": model_name}, needs=(caps.OLLAMA,),
                title_tr="Gündem Radarı: başlık çevirisi (Qwen)", job_id=ctx.job_id if ctx is not None else None,
                timeout=900, check_cancel=cancel)
            for key, value in ((out or {}).get("titles") or {}).items():
                title = model.clean_text(value, model.TITLE_TR_MAX) if isinstance(value, str) else None
                if str(key).isdigit() and int(key) in allowed and title:
                    got[int(key)] = title
        else:
            if not translate.ready(self.svc, transport=self.ollama_transport):
                return {"summary_tr": "Yerel yapay zekâ (Ollama) açık değil; başlıklar çevrilmedi", "translated": 0,
                        "skipped_tr": "Bu bilgisayarda Ollama çalışmıyor"}
            got = translate.ask_local(self.svc, titles, model_name=model_name, transport=self.ollama_transport,
                                      check_cancel=cancel)
        written = 0
        with self.db.tx() as c:
            for tid, title in got.items():
                written += c.execute("UPDATE radar_topics SET title_tr=? WHERE id=? AND title_tr IS NULL",
                                     (title, tid)).rowcount
        summary = f"{written} konu başlığı Qwen ile Türkçeleştirildi" + (
            f", {len(titles) - len(got)} başlık çevrilemedi" if len(got) < len(titles) else "")
        if written:
            self.svc.audit.record("radar.translate", f"Gündem Radarı: {summary}", actor_type="system",
                                  actor="sistem", entity_type="radar_topic",
                                  details={"model": model_name, "topics": sorted(got)[:200]})
        return {"summary_tr": summary, "translated": written, "untranslated": len(titles) - len(got)}

    # ==== değerlendirme ==============================================================================================
    def _pending(self, *, hot: bool, limit: int) -> list[dict[str, Any]]:
        since = iso(utcnow() - timedelta(days=2 if hot else 14))
        # Faz 72: eski istemle değerlendirilmiş, hâlâ açık eşleşmesi olan konu bir kez yeniden değerlendirilir.
        stale = ("" if hot else
                 " OR (t.eval_state='degerlendirildi' AND coalesce(t.eval_version, 1)<?"
                 " AND EXISTS (SELECT 1 FROM radar_topic_projects o WHERE o.topic_id=t.id"
                 " AND o.status IN ('yeni', 'izleniyor')))")
        args: list[Any] = [since] if hot else [model.EVAL_VERSION, since]
        return self.db.query(
            f"SELECT t.* FROM radar_topics t WHERE (t.eval_state='bekliyor'{stale}) AND t.first_seen_at>=?"  # noqa: S608
            " AND t.dismissed_at IS NULL"
            + (" AND t.official=1" if hot else "")
            + " AND EXISTS (SELECT 1 FROM radar_topic_projects tp JOIN radar_project_settings s"
            " ON s.project_id=tp.project_id AND s.enabled=1 WHERE tp.topic_id=t.id)"
            " ORDER BY t.eval_state='bekliyor' DESC, t.official DESC, t.source_count DESC, t.last_seen_at DESC"
            " LIMIT ?", (*args, limit))

    def _page_clicks(self, project_id: int) -> dict[str, int] | None:
        """Son 90 günün GSC tıklaması (yol -> tık). Projenin bu dönemde hiç GSC verisi yoksa None: tık bilinmiyor,
        "0" yazılmaz (kural 6)."""
        since = (utcnow() - timedelta(days=model.EXISTING_CLICK_DAYS)).date().isoformat()
        rows = self.db.query("SELECT page, sum(clicks) AS c FROM gsc_page_daily WHERE project_id=? AND date >= ?"
                             " GROUP BY page", (project_id, since))
        if not rows:
            return None
        out: dict[str, int] = {}
        for r in rows:
            key = _path_key(r["page"])
            out[key] = out.get(key, 0) + int(r["c"] or 0)
        return out

    def _existing(self, project_id: int, domain: str | None, cache: dict[int, list[dict[str, Any]]]) -> list[
            dict[str, Any]]:
        if project_id not in cache:
            rows = []
            clicks = self._page_clicks(project_id)
            for r in self.db.query("SELECT title, url_path, slug FROM blog_posts WHERE project_id=?"
                                   " AND removed_at IS NULL", (project_id,)):
                path = r["url_path"] or ""
                url = path if path.startswith("http") else (f"https://{domain}{path}" if domain and path else path)
                if url:
                    rows.append({"title": r["title"], "url": url, "tokens": model.tokens(r["title"]),
                                 "clicks": None if clicks is None else clicks.get(_path_key(url), 0)})
            cache[project_id] = rows
        return cache[project_id]

    def _topic_input(self, topic: dict[str, Any], projects: dict[int, dict[str, Any]],
                     cache: dict[int, list[dict[str, Any]]]) -> dict[str, Any]:
        items = self.db.query(
            "SELECT i.title, i.summary, i.url, i.published_at, coalesce(i.publisher, s.name) AS publisher"
            " FROM radar_items i JOIN radar_sources s ON s.id=i.source_id WHERE i.topic_id=?"
            " ORDER BY s.official DESC, i.published_at DESC, i.id LIMIT ?", (topic["id"], model.EVAL_ITEMS_PER_TOPIC))
        toks: set[str] = set(_loads(topic["tokens_json"], []))
        for it in items:
            toks |= set(model.tokens(it["title"]))
        matches = []
        for m in self.db.query("SELECT project_id, matched_json FROM radar_topic_projects WHERE topic_id=?",
                               (topic["id"],)):
            pid = int(m["project_id"])
            if pid not in projects:
                continue
            posts = self._existing(pid, projects[pid]["domain"], cache)
            scored = sorted(((model.overlap(toks, p["tokens"]), p) for p in posts), key=lambda x: -x[0])
            existing = [{"title": p["title"], "url": p["url"], "clicks": p["clicks"]}
                        for s, p in scored[: model.EXISTING_PER_PROJECT] if s >= 2]
            matches.append({"project_id": pid, "keywords": _loads(m["matched_json"], []), "existing": existing})
        return {"id": int(topic["id"]), "title": topic["title"], "official": bool(topic["official"]),
                "items": items, "matches": matches}

    def _ask(self, prompt: str, *, model_name: str, timeout_s: int, ctx: JobContext | None,
             topics: int) -> dict[str, Any]:
        if self.svc.cfg.server:
            from pcc.agents import caps

            return self.svc.hub.call(
                "claude.ask", {"prompt": prompt, "model": model_name, "timeout_s": timeout_s, "topics": topics},
                needs=(caps.CLAUDE,), title_tr="Gündem Radarı: Claude değerlendirmesi", admin_only=True,
                job_id=ctx.job_id if ctx is not None else None, timeout=timeout_s + 300,
                check_cancel=(lambda: ctx.cancelled()) if ctx is not None else None)
        return evaluate.ask_local(self.svc, prompt, model=model_name, timeout_s=timeout_s,
                                  check_cancel=(lambda: ctx.cancelled()) if ctx is not None else None)

    def claude_ready(self) -> bool:
        """Bu kurulumda değerlendirme yapılabilir mi (sunucuda ajanla; masaüstünde Claude CLI kuruluysa)."""
        runner = self.svc.claude_fix.runner
        return bool(self.svc.cfg.server or not isinstance(runner, CliClaudeRunner) or shutil.which("claude"))

    def _site_rules(self, project_id: int) -> str | None:
        """Projenin makale stratejisindeki Gündem Radarı kuralı (Faz 71): değerlendirme, "Makale yazdır"ın uygulayacağı
        kuralla aynı kararı versin (strateji "bu habere yazı açılmaz" diyorsa öneri de çıkmasın)."""
        try:
            return article_strategy.radar_rules(self.svc.blog.strategy_text(project_id))
        except Exception:
            log.warning("Makale stratejisi okunamadı: proje #%s", project_id, exc_info=True)
            return None

    def evaluate(self, ctx: JobContext | None = None, *, hot: bool = False) -> dict[str, Any]:
        """Bekleyen konuları Claude'a toplu puanlatır; ardından acil konular için bildirim açar."""
        from pcc.agents.hub import AgentUnavailable

        run_id = self._run_start("evaluate")
        if not self.svc.claude.automation_enabled():
            summary = "Claude otomasyonu durduruldu (kill switch açık); değerlendirme yapılmadı"
            self._run_end(run_id, ok=False, summary_tr=summary, error_tr=summary)
            return {"summary_tr": summary, "evaluated": 0}
        if not self.claude_ready():
            summary = "Claude CLI bu bilgisayarda kurulu değil; konular değerlendirilmedi"
            self._run_end(run_id, ok=False, summary_tr=summary, error_tr=summary)
            return {"summary_tr": summary, "evaluated": 0}
        projects = self._enabled_projects()
        limit = model.EVAL_BATCH if hot else model.EVAL_BATCH * 4
        pending = self._pending(hot=hot, limit=limit)
        model_name = str(self.svc.settings.get("radar.model"))
        timeout_s = int(self.svc.settings.get("radar.eval_timeout_minutes")) * 60
        cache: dict[int, list[dict[str, Any]]] = {}
        sites = {pid: {"name": p["name"], "domain": p["domain"], "focus": p["focus"], "rules": self._site_rules(pid)}
                 for pid, p in projects.items()}
        evaluated, failed, errors = 0, 0, []
        cost = 0.0
        for start in range(0, len(pending), model.EVAL_BATCH):
            batch = pending[start:start + model.EVAL_BATCH]
            inputs = [self._topic_input(t, projects, cache) for t in batch]
            prompt = evaluate.build_prompt(inputs, sites)
            allowed = {t["id"]: {m["project_id"]: {e["url"] for e in m["existing"]} for m in t["matches"]}
                       for t in inputs}
            if ctx is not None:
                ctx.check_cancel()
                ctx.progress(start / max(1, len(pending)), f"Claude {len(batch)} konuyu değerlendiriyor")
            try:
                out = self._ask(prompt, model_name=model_name, timeout_s=timeout_s, ctx=ctx, topics=len(batch))
            except AgentUnavailable as exc:
                # Sunucu: iş "ajan bekleniyor" olarak kuyruğa döner; işlenen partiler kalır.
                self._run_end(run_id, ok=False, summary_tr=f"{evaluated} konu değerlendirildi, ajan bekleniyor",
                              error_tr=str(exc)[:500])
                raise
            except Exception as exc:  # Claude çalışmadı: konular yeniden denenir (deneme sayılmaz)
                errors.append(str(exc)[:300])
                log.warning("Gündem Radarı değerlendirmesi çalışmadı: %s", exc)
                break
            cost += float(out.get("cost_usd") or 0)
            try:
                if out.get("is_error"):
                    raise ValueError(out.get("text") or "Claude hata döndürdü")
                parsed = evaluate.parse_reply(out.get("text") or "", allowed)
            except ValueError as exc:
                parsed = {}
                errors.append(f"Yanıt okunamadı: {str(exc)[:200]}")
            ok, bad = self._apply_eval(batch, inputs, parsed, model_name)
            evaluated += ok
            failed += bad
        hot_sent = self._notify_hot()
        summary = (f"{evaluated} konu değerlendirildi" + (f", {failed} konu yanıtsız kaldı" if failed else "")
                   + (f", {len(pending) - evaluated - failed} konu sonraki çalışmaya kaldı"
                      if len(pending) > evaluated + failed else "")
                   + (f", {hot_sent} acil bildirim" if hot_sent else ""))
        self._run_end(run_id, ok=not errors, summary_tr=summary, error_tr="; ".join(errors)[:2000] or None,
                      details={"hot": hot, "model": model_name, "cost_usd": round(cost, 4), "pending": len(pending)})
        return {"summary_tr": summary, "evaluated": evaluated, "failed": failed, "errors": errors}

    def _apply_eval(self, batch: list[dict[str, Any]], inputs: list[dict[str, Any]],
                    parsed: dict[int, dict[str, Any]], model_name: str) -> tuple[int, int]:
        now = now_iso()
        titles = {(t["id"], m["project_id"]): {e["url"]: e["title"] for e in m["existing"]}
                  for t in inputs for m in t["matches"]}
        ok = bad = 0
        with self.db.tx() as c:
            for t, inp in zip(batch, inputs, strict=True):
                tid = int(t["id"])
                res = parsed.get(tid)
                if res is None:
                    attempts = int(t["eval_attempts"]) + 1
                    state = "hata" if attempts >= model.EVAL_MAX_ATTEMPTS else "bekliyor"
                    c.execute("UPDATE radar_topics SET eval_attempts=?, eval_state=?, eval_error=? WHERE id=?",
                              (attempts, state, "Claude yanıtında bu konu yoktu", tid))
                    bad += 1
                    continue
                c.execute(
                    "UPDATE radar_topics SET eval_state='degerlendirildi', eval_attempts=eval_attempts+1, eval_at=?,"
                    " eval_error=NULL, eval_model=?, eval_items=?, summary_tr=?, relevance=?, urgency=?, category=?,"
                    " title_tr=coalesce(title_tr, ?), eval_version=? WHERE id=?",
                    (now, model_name, len(inp["items"]), res["summary"], res["relevance"], res["urgency"],
                     res["category"], res["title_tr"], model.EVAL_VERSION, tid))
                for pid, pr in res["projects"].items():
                    c.execute(
                        "UPDATE radar_topic_projects SET fit=?, action=?, angle_tr=?, title_suggestion=?, keyword=?,"
                        " outline_json=?, existing_url=?, existing_title=? WHERE topic_id=? AND project_id=?",
                        (pr["fit"], pr["action"], pr["angle"], pr["title"], pr["keyword"],
                         json.dumps(pr["outline"], ensure_ascii=False), pr["existing_url"],
                         titles.get((tid, pid), {}).get(pr["existing_url"] or ""), tid, pid))
                ok += 1
        return ok, bad

    def _notify_hot(self) -> int:
        threshold = int(self.svc.settings.get("radar.hot_threshold"))
        since = iso(utcnow() - timedelta(days=2))
        rows = self.db.query(
            "SELECT t.id, coalesce(t.title_tr, t.title) AS title, t.summary_tr, t.relevance FROM radar_topics t"
            " WHERE t.eval_state='degerlendirildi'"
            " AND t.urgency='son_dakika' AND t.relevance>=? AND t.hot_notified_at IS NULL AND t.first_seen_at>=?"
            " AND EXISTS (SELECT 1 FROM radar_topic_projects tp JOIN radar_project_settings s"
            " ON s.project_id=tp.project_id AND s.enabled=1 WHERE tp.topic_id=t.id)", (threshold, since))
        for r in rows:
            names = [x["name"] for x in self.db.query(
                "SELECT p.name FROM radar_topic_projects tp JOIN projects p ON p.id=tp.project_id"
                " WHERE tp.topic_id=? ORDER BY tp.fit DESC, p.name", (r["id"],))]
            self.svc.notifications.create(
                "radar.hot", f"Gündem: {r['title'][:140]}", severity="warning",
                body_tr=(r["summary_tr"] or "") + (f" — Uygun siteler: {', '.join(names[:5])}" if names else ""),
                entity_type="radar_topic", entity_id=r["id"], dedupe_key=f"radar.hot:{r['id']}", dedupe_hours=72)
            with self.db.tx() as c:
                c.execute("UPDATE radar_topics SET hot_notified_at=? WHERE id=?", (now_iso(), r["id"]))
        return len(rows)

    # ==== günlük rapor ===============================================================================================
    def digest(self, ctx: JobContext | None = None) -> dict[str, Any]:
        """Türkiye günü raporu: son rapordan (ya da 24 saatten) bu yana açılan, radarı açık projelerle eşleşen
        konular."""
        run_id = self._run_start("digest")
        self._sync_published()
        day = tr_now().date().isoformat()
        last = self.db.one("SELECT created_at FROM radar_reports WHERE day<? ORDER BY day DESC LIMIT 1", (day,))
        since = last["created_at"] if last else iso(utcnow() - timedelta(days=1))
        rows = self.db.query(
            "SELECT t.id, coalesce(t.title_tr, t.title) AS title, t.relevance, t.urgency, t.eval_state, t.official"
            " FROM radar_topics t"
            " WHERE t.first_seen_at>=? AND EXISTS (SELECT 1 FROM radar_topic_projects tp JOIN radar_project_settings s"
            " ON s.project_id=tp.project_id AND s.enabled=1 WHERE tp.topic_id=t.id)"
            " ORDER BY t.relevance IS NULL, t.relevance DESC, t.source_count DESC, t.id DESC", (since,))
        important = [r for r in rows if (r["relevance"] or 0) >= 60]
        pending = [r for r in rows if r["eval_state"] != "degerlendirildi"]
        per_project = {int(r["project_id"]): int(r["n"]) for r in self.db.query(
            "SELECT tp.project_id, count(*) AS n FROM radar_topic_projects tp JOIN radar_topics t ON t.id=tp.topic_id"
            " WHERE t.first_seen_at>=? GROUP BY tp.project_id", (since,))}
        counts = {"topics": len(rows), "important": len(important), "unevaluated": len(pending),
                  "per_project": per_project, "since": since}
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO radar_reports(day, created_at, topics_json, counts_json) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(day) DO UPDATE SET created_at=excluded.created_at, topics_json=excluded.topics_json,"
                " counts_json=excluded.counts_json",
                (day, now, json.dumps([r["id"] for r in rows]), json.dumps(counts)))
        if rows:
            top = "; ".join(r["title"][:90] for r in (important or rows)[:5])
            title = (f"Gündem Radarı: {len(rows)} yeni konu"
                     + (f", {len(important)} önemli" if important else "")
                     + (f" ({len(pending)} değerlendirilmedi)" if pending else ""))
            self.svc.notifications.create("radar.daily", title, severity="info", body_tr=top,
                                          entity_type="radar_report", entity_id=day,
                                          dedupe_key=f"radar.daily:{day}", dedupe_hours=20)
        summary = f"{day}: {len(rows)} yeni konu, {len(important)} önemli, {len(pending)} değerlendirilmedi"
        self._run_end(run_id, ok=True, summary_tr=summary, details=counts)
        return {"summary_tr": summary, "day": day, **counts}

    def reports(self, limit: int = 30) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT day, created_at, counts_json FROM radar_reports ORDER BY day DESC LIMIT ?",
                             (max(1, min(int(limit), 120)),))
        return [{"day": r["day"], "created_at": r["created_at"], "counts": _loads(r["counts_json"], {})} for r in rows]

    def report(self, day: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM radar_reports WHERE day=?", (day,))
        if row is None:
            raise RadarNotFound("Bu güne ait rapor yok")
        ids = _loads(row["topics_json"], [])
        topics = self.topics(ids=ids, limit=_LIST_MAX)["items"]
        return {"day": row["day"], "created_at": row["created_at"], "counts": _loads(row["counts_json"], {}),
                "topics": topics}

    # ==== okuma ======================================================================================================
    def overview(self) -> dict[str, Any]:
        self.ensure_builtin()
        allowed = visible_projects(self.db)
        cond, args = project_filter("tp.project_id", allowed, allow_null=False)
        where = f" AND {cond}" if cond else ""
        now = utcnow()
        day, week = iso(now - timedelta(days=1)), iso(now - timedelta(days=7))
        counts = self.db.one(
            "SELECT count(DISTINCT t.id) AS total, count(DISTINCT CASE WHEN t.first_seen_at>=? THEN t.id END)"  # noqa: S608
            " AS last_day, count(DISTINCT CASE WHEN t.first_seen_at>=? THEN t.id END) AS last_week,"
            " count(DISTINCT CASE WHEN t.eval_state='bekliyor' THEN t.id END) AS unevaluated,"
            " count(DISTINCT CASE WHEN t.relevance>=60 AND t.first_seen_at>=? THEN t.id END) AS important_week,"
            " count(DISTINCT CASE WHEN tp.status='yeni' THEN t.id END) AS open,"
            " count(DISTINCT CASE WHEN tp.status IN ('taslak', 'yayinda') THEN t.id END) AS written,"
            f" count(DISTINCT CASE WHEN {_WRITE_NEW_SQL} THEN t.id END) AS write_new"
            " FROM radar_topics t JOIN radar_topic_projects tp ON tp.topic_id=t.id"
            f" WHERE t.dismissed_at IS NULL{where}",
            [day, week, week, *_WRITE_NEW_ARGS, *args]) or {}
        counts["dismissed"] = int(self.db.scalar(
            "SELECT count(DISTINCT t.id) FROM radar_topics t JOIN radar_topic_projects tp ON tp.topic_id=t.id"  # noqa: S608
            f" WHERE t.dismissed_at IS NOT NULL{where}", args) or 0)
        by_status = dict.fromkeys(model.STATUSES, 0)
        for r in self.db.query(
                f"SELECT tp.status, count(*) AS n FROM radar_topic_projects tp WHERE 1=1{where} GROUP BY tp.status",  # noqa: S608
                args):
            by_status[r["status"]] = r["n"]
        runs = {}
        for kind in ("fetch", "evaluate", "digest"):
            r = self.db.one("SELECT started_at, finished_at, ok, summary_tr, error_tr FROM radar_runs WHERE kind=?"
                            " ORDER BY id DESC LIMIT 1", (kind,))
            runs[kind] = None if r is None else {**r, "ok": None if r["ok"] is None else bool(r["ok"])}
        # Faz 75: depolardaki yazı kayıtlarının (.claude/gundem-radari.json) son okuma özeti ve sorunları.
        last_fetch = self.db.scalar("SELECT details_json FROM radar_runs WHERE kind='fetch' AND finished_at IS NOT NULL"
                                    " ORDER BY id DESC LIMIT 1")
        post_files = _loads(last_fetch, {}).get("post_files")
        src = self.db.one("SELECT count(*) AS total, coalesce(sum(enabled), 0) AS enabled,"
                          " coalesce(sum(enabled=1 AND last_error IS NOT NULL), 0) AS failing FROM radar_sources") or {}
        settings = {k.split(".", 1)[1]: self.svc.settings.get(k) for k in (
            "radar.enabled", "radar.fetch_minutes", "radar.evaluate_at", "radar.report_at", "radar.model",
            "radar.hot_enabled", "radar.hot_threshold")}
        return {
            "counts": {**counts, "by_status": by_status},
            "runs": runs,
            "sources": src,
            "projects_enabled": len(self._enabled_projects()),
            "post_files": post_files,
            "claude_ready": self.claude_ready(),
            "settings": settings,
            "statuses": [{"key": k, "label": model.STATUS_TR[k]} for k in model.STATUSES],
            "categories": [{"key": k, "label": model.CATEGORY_TR[k]} for k in model.CATEGORIES],
            "urgencies": [{"key": k, "label": model.URGENCY_TR[k]} for k in model.URGENCIES],
            "default_keywords": self._default_keywords(),
        }

    def topics(self, *, project_id: int | None = None, status: str | None = None, q: str | None = None,
               days: int | None = None, min_relevance: int | None = None, ids: list[int] | None = None,
               limit: int = 50, offset: int = 0) -> dict[str, Any]:
        """Konu listesi (en yeni üstte). Her konuda görünür projelerin eşleşmeleri ve haberleri."""
        allowed = visible_projects(self.db)
        cond, args = project_filter("tp.project_id", allowed, allow_null=False)
        dismissed = status == "kaldirildi"
        where = ["EXISTS (SELECT 1 FROM radar_topic_projects tp WHERE tp.topic_id=t.id"  # noqa: S608
                 + (f" AND {cond}" if cond else "")
                 + (" AND tp.project_id=?" if project_id is not None else "")
                 + (" AND tp.status=?" if status in model.STATUSES else "")
                 + (" AND tp.status IN ('yeni', 'izleniyor')" if status == "acik" else "")
                 + (" AND tp.status IN ('taslak', 'yayinda')" if status == "yazildi" else "")
                 + (f" AND {_WRITE_NEW_SQL}" if status == "yazilabilir" else "") + ")"]
        params: list[Any] = [*args]
        if project_id is not None:
            params.append(project_id)
        if status in model.STATUSES:
            params.append(status)
        if status == "yazilabilir":   # Faz 72: yalnız "Yeni makale yazılabilir" eşleşmesi olan konular
            params += _WRITE_NEW_ARGS
        if ids is None:   # Faz 70: listeden kaldırılan konu yalnız "Kaldırılanlar" süzgecinde (rapor kimlikle açar)
            where.append("t.dismissed_at IS NOT NULL" if dismissed else "t.dismissed_at IS NULL")
        if days:
            where.append("t.first_seen_at>=?")
            params.append(iso(utcnow() - timedelta(days=max(1, min(int(days), 365)))))
        if min_relevance is not None:
            where.append("t.relevance>=?")
            params.append(max(0, min(int(min_relevance), 100)))
        if ids is not None:
            if not ids:
                return {"items": [], "total": 0, "limit": limit, "offset": offset}
            where.append(f"t.id IN ({','.join('?' * len(ids))})")
            params += [int(i) for i in ids]
        sql_where = " WHERE " + " AND ".join(where)
        limit = max(1, min(int(limit), _LIST_MAX))
        offset = max(0, int(offset))
        order = (" ORDER BY t.relevance IS NULL, t.relevance DESC, t.id DESC" if ids is not None
                 else " ORDER BY t.last_seen_at DESC, t.id DESC")
        base = f"SELECT t.* FROM radar_topics t{sql_where}{order}"  # noqa: S608
        if q and q.strip():
            needle = model.fold(q)
            rows = [r for r in self.db.query(base + " LIMIT 3000", params)
                    if needle in model.fold(f"{r['title']} {r['title_tr'] or ''} {r['summary_tr'] or ''}")]
            total = len(rows)
            rows = rows[offset:offset + limit]
        else:
            total = int(self.db.scalar(f"SELECT count(*) FROM radar_topics t{sql_where}", params) or 0)  # noqa: S608
            rows = self.db.query(base + " LIMIT ? OFFSET ?", [*params, limit, offset])
        return {"items": [self._topic_row(r, allowed, with_items=False) for r in rows], "total": total,
                "limit": limit, "offset": offset}

    def _topic_row(self, r: dict[str, Any], allowed: frozenset[int] | None, *, with_items: bool) -> dict[str, Any]:
        r = dict(r)
        r.pop("tokens_json", None)
        # Arayüzde Türkçe başlık; özgün (yabancı dildeki) başlık ayrıca. Türkçesi yoksa başlığın dili gösterilir.
        original = r["title"]
        title_tr = r.pop("title_tr", None)
        r["title"] = title_tr or original
        r["title_original"] = original if title_tr and title_tr != original else None
        r["title_lang"] = None if title_tr else self.db.scalar(
            "SELECT s.lang FROM radar_items i JOIN radar_sources s ON s.id=i.source_id WHERE i.topic_id=?"
            " ORDER BY i.title=? DESC, s.official DESC, i.id LIMIT 1", (r["id"], original))
        r["official"] = bool(r["official"])
        r["eval_state_tr"] = model.EVAL_STATE_TR.get(r["eval_state"], r["eval_state"])
        r["urgency_tr"] = model.URGENCY_TR.get(r["urgency"] or "", None)
        r["category_tr"] = model.CATEGORY_TR.get(r["category"] or "", None)
        projects = []
        for p in self.db.query(
                "SELECT tp.*, p.name AS project_name, p.slug AS project_slug, p.primary_domain"
                " FROM radar_topic_projects tp"
                " JOIN projects p ON p.id=tp.project_id WHERE tp.topic_id=? ORDER BY tp.fit IS NULL, tp.fit DESC,"
                " p.name", (r["id"],)):
            if allowed is not None and int(p["project_id"]) not in allowed:
                continue
            p["matched"] = _loads(p.pop("matched_json"), [])
            p["outline"] = _loads(p.pop("outline_json"), [])
            p["status_tr"] = model.STATUS_TR.get(p["status"], p["status"])
            p["action_tr"] = model.ACTION_TR.get(p["action"] or "", None)
            p["image_state"] = self._image_state(p) if p["status"] == "taslak" else None
            p["write_new"] = write_new(p, r.get("eval_version"))
            p["posts"] = self._posts_of(int(r["id"]), int(p["project_id"]), p["primary_domain"])
            projects.append(p)
        r["projects"] = projects
        r["write_new"] = any(p["write_new"] for p in projects)
        if with_items:
            r["items"] = self.db.query(
                "SELECT i.id, i.url, i.title, i.summary, i.published_at, i.fetched_at,"
                " coalesce(i.publisher, s.name) AS publisher, s.name AS source_name, s.official"
                " FROM radar_items i JOIN radar_sources s ON s.id=i.source_id WHERE i.topic_id=?"
                " ORDER BY i.published_at DESC, i.id DESC LIMIT 50", (r["id"],))
            for it in r["items"]:
                it["official"] = bool(it["official"])
        else:
            r["sources"] = [x["name"] for x in self.db.query(
                "SELECT DISTINCT s.name FROM radar_items i JOIN radar_sources s ON s.id=i.source_id"
                " WHERE i.topic_id=? ORDER BY s.official DESC, s.name LIMIT 6", (r["id"],))]
        return r

    def _image_state(self, match: dict[str, Any]) -> str:
        """Faz 70: Claude'un yazdığı taslağın kapak görseli durumu (Blog Merkezi taramasından). Claude görsel
        üretmez: yazı Blog Merkezi'nde henüz görünmüyorsa (sunucuda push edilmedi) görsel yine gereklidir."""
        slug = match.get("post_slug")
        if not slug:
            return "gerekli"
        row = self.db.one("SELECT status, analysis_json FROM blog_posts WHERE project_id=? AND slug=?"
                          " AND removed_at IS NULL", (match["project_id"], slug))
        if row is None:
            return "gerekli"
        if self.db.scalar("SELECT 1 FROM blog_image_uploads WHERE project_id=? AND slug=? LIMIT 1",
                          (match["project_id"], slug)):
            need = _loads(row["analysis_json"], {}).get("image_need")
            return "tamam" if need is None and row["status"] == "draft" else "eklendi"
        analysis = _loads(row["analysis_json"], {})
        if row["status"] != "draft" or ("image_need" in analysis and analysis["image_need"] is None):
            return "tamam"
        return "gerekli"

    def set_dismissed(self, topic_id: int, dismissed: bool, *, actor: str = "kullanici") -> dict[str, Any]:
        """Faz 70: konuyu listeden kaldırır ya da geri alır (silinmez; kaldırılan konu değerlendirmeye gitmez)."""
        topic = self.topic(topic_id)   # görünürlük denetimi
        was = self.db.scalar("SELECT dismissed_at FROM radar_topics WHERE id=?", (topic_id,))
        if bool(was) == dismissed:
            return topic
        with self.db.tx() as c:
            c.execute("UPDATE radar_topics SET dismissed_at=?, dismissed_by=? WHERE id=?",
                      (now_iso() if dismissed else None, resolve_actor(actor) if dismissed else None, topic_id))
        self.svc.audit.record("radar.dismiss" if dismissed else "radar.restore",
                              f"Gündem Radarı: {str(topic['title'])[:80]} — "
                              + ("listeden kaldırıldı" if dismissed else "listeye geri alındı"),
                              actor_type="user", actor=actor, entity_type="radar_topic", entity_id=topic_id)
        return self.topic(topic_id)

    def topic(self, topic_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM radar_topics WHERE id=?", (topic_id,))
        allowed = visible_projects(self.db)
        if row is None:
            raise RadarNotFound("Konu bulunamadı")
        out = self._topic_row(row, allowed, with_items=True)
        if allowed is not None and not out["projects"]:
            raise RadarNotFound("Konu bulunamadı")
        return out

    def _match_row(self, topic_id: int, project_id: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM radar_topic_projects WHERE topic_id=? AND project_id=?",
                          (topic_id, project_id))
        if row is None or not can_see(self.db, project_id):
            raise RadarNotFound("Bu konu bu projeyle eşleşmiyor")
        return row

    # ==== kullanıcı kararları ========================================================================================
    def set_status(self, topic_id: int, project_id: int, status: str, *, note: str | None = None,
                   set_note: bool = False, actor: str = "kullanici") -> dict[str, Any]:
        row = self._match_row(topic_id, project_id)
        if status not in model.USER_STATUSES:
            raise RadarError("Geçersiz durum")
        if set_note and note is not None and len(note) > model.NOTE_MAX:
            raise RadarError(f"Not en çok {model.NOTE_MAX} karakter olabilir")
        new_note = (note.strip() or None) if set_note and note is not None else (None if set_note else row["note"])
        if status == row["status"] and new_note == row["note"]:
            return self.topic(topic_id)
        with self.db.tx() as c:
            c.execute("UPDATE radar_topic_projects SET status=?, note=?, status_at=?, status_by=? WHERE topic_id=?"
                      " AND project_id=?", (status, new_note, now_iso(), resolve_actor(actor), topic_id, project_id))
        title = self.db.scalar("SELECT coalesce(title_tr, title) FROM radar_topics WHERE id=?", (topic_id,))
        self.svc.audit.record("radar.status", f"Gündem Radarı: {str(title)[:80]} — {model.STATUS_TR[status]}",
                              actor_type="user", actor=actor, project_id=project_id, entity_type="radar_topic",
                              entity_id=topic_id, details={"from": row["status"], "to": status})
        return self.topic(topic_id)

    def start_article(self, topic_id: int, project_id: int, *, actor: str = "kullanici",
                      agent_id: int | None = None) -> dict[str, Any]:
        """"Makale yazdır": Claude terminali projenin klasöründe açılır, taslak yazar (commit/push yok)."""
        row = self._match_row(topic_id, project_id)
        if row["status"] == "yaziliyor" and row["claude_run_id"]:
            st = self.db.scalar("SELECT status FROM claude_fix_runs WHERE id=?", (row["claude_run_id"],))
            if st in ("kuyrukta", "calisiyor"):
                raise RadarError("Bu konu için makale zaten yazılıyor")
        topic = self.topic(topic_id)
        match = next(p for p in topic["projects"] if int(p["project_id"]) == project_id)
        adapter = self.db.scalar("SELECT adapter FROM blog_sources WHERE project_id=?", (project_id,))
        res = self.svc.claude_fix.start_radar_article(project_id, topic, match, adapter=adapter, actor=actor,
                                                      agent_id=agent_id)
        if res.get("run_id"):
            with self.db.tx() as c:
                c.execute("UPDATE radar_topic_projects SET status='yaziliyor', claude_run_id=?, status_at=?,"
                          " status_by=? WHERE topic_id=? AND project_id=?",
                          (res["run_id"], now_iso(), resolve_actor(actor), topic_id, project_id))
            self.svc.audit.record("radar.article", f"Gündem Radarı: makale yazdırılıyor — {topic['title'][:80]}",
                                  actor_type="user", actor=actor, project_id=project_id, entity_type="radar_topic",
                                  entity_id=topic_id, details={"run_id": res["run_id"], "action": match["action"]})
        return res

    def article_finished(self, run_id: int) -> None:
        """Claude çalışması bitince (fix_service): dosya değiştiyse "taslak hazır", değilse önceki karara döner."""
        rows = self.db.query("SELECT topic_id, project_id FROM radar_topic_projects WHERE claude_run_id=?", (run_id,))
        if not rows:
            return
        run = self.db.one("SELECT status, changed_files_json FROM claude_fix_runs WHERE id=?", (run_id,))
        changed = _loads(run["changed_files_json"], []) if run else []
        ok = run is not None and run["status"] == "tamam" and bool(changed)
        for r in rows:
            slug = None
            if ok:
                try:
                    self.svc.blog.scan(int(r["project_id"]))
                except Exception:
                    log.warning("Blog kaynağı okunamadı: proje #%s", r["project_id"], exc_info=True)
                norm = {str(f).replace("\\", "/").lstrip("./") for f in changed}
                for p in self.db.query("SELECT slug, source_file FROM blog_posts WHERE project_id=?"
                                       " AND source_file IS NOT NULL", (r["project_id"],)):
                    sf = str(p["source_file"]).replace("\\", "/").lstrip("./")
                    if sf in norm or any(sf.endswith("/" + n) or n.endswith("/" + sf) for n in norm):
                        slug = p["slug"]
                        break
            with self.db.tx() as c:
                c.execute(
                    "UPDATE radar_topic_projects SET status=?, post_slug=coalesce(?, post_slug), status_at=?,"
                    " status_by='claude' WHERE topic_id=? AND project_id=? AND claude_run_id=?",
                    ("taslak" if ok else "izleniyor", slug, now_iso(), r["topic_id"], r["project_id"], run_id))
                if slug:
                    self._add_post_row(c, int(r["topic_id"]), int(r["project_id"]), str(slug), None, "claude",
                                       "claude")

    # ==== zaman ======================================================================================================
    @staticmethod
    def since_hours(value: str | None) -> float | None:
        if not value:
            return None
        return (utcnow() - parse_iso(value)).total_seconds() / 3600
