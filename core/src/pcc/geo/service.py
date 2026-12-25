# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""GEO servisi: AI tarayıcı erişimi (robots + gerçek yanıt), llms.txt bilgi gösterimi, Q&A/yazar-tarih/
varlık tutarlılığı (zaten taranmış `page_snapshots.fields_json` üzerinden — yeni ağ isteği atmaz), AI bot
log kaynağı seçimi + dosya içe aktarma (yerel, gerçek) ve AI Görünürlüğü (bu sürümde kapalı).

Güvenlik: AI tarayıcı erişimi ve llms.txt problama, Faz 12'nin `trusted_hosts`/SSRF korumalı
`LiveHttpFetcher`'ı üzerinden, yalnızca projenin kendi host'larına, tek seferlik salt-okunur GET ile
yapılır; istekler sunucu bütçesinden geçer (bkz. pcc.crawl.polite) ve bot adının yanında DevKubbe'nin kendi kimliğini
taşır (`geo.model.bot_user_agent`). Gerçek Cloudflare/AI Görünürlüğü API çağrısı yoktur (bkz. pcc.geo.botlogs,
pcc.geo.aivisibility).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pcc.crawl.polite import server_key, shared_budgets
from pcc.crawl.robots import Robots, from_response
from pcc.geo.aivisibility import AiVisibilityError
from pcc.geo.aivisibility import default_client as default_ai_client
from pcc.geo.botlogs import LogParseError, parse_log_csv
from pcc.geo.model import AI_BOTS, REPRESENTATIVE_LIMIT, bot_user_agent
from pcc.secaudit.probe import HttpFetcher, LiveHttpFetcher, PoliteHttpFetcher
from pcc.timeutil import now_iso

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services


class GeoServiceError(ValueError):
    pass


def default_http_fetcher(trusted_hosts: set[str]) -> HttpFetcher:
    # httpx2: paketlenmiş çekirdekte yalnız bu var (eski `httpx` adı GEO/güvenlik taramalarını düşürüyordu).
    import httpx2

    return LiveHttpFetcher(httpx2.Client(follow_redirects=False, timeout=httpx2.Timeout(10.0, connect=8.0)),
                           trusted_hosts=trusted_hosts)


class Geo:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self.db = svc.db

    def _hosts(self, project_id: int) -> list[str]:
        p = self.svc.projects.get(project_id)
        return [h["host"] for h in p["hosts"]]

    def representative_pages(self, project_id: int) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        return self.db.query(
            "SELECT id, url, page_type, current_snapshot_id FROM pages WHERE project_id=? AND state='ok'"
            " AND current_snapshot_id IS NOT NULL ORDER BY page_type, id LIMIT ?",
            (project_id, REPRESENTATIVE_LIMIT))

    # --- tarama --------------------------------------------------------------------------------
    def scan(self, project_id: int, *, ctx: JobContext | None = None,
             http: HttpFetcher | None = None) -> dict[str, Any]:
        project = self.svc.projects.get(project_id)
        hosts = self._hosts(project_id)
        if not hosts:
            raise GeoServiceError("Projede tanımlı host yok; önce bir alan adı ekleyin")
        # Verilen istemci (testler) olduğu gibi kullanılır; gerçek problar sunucu bütçesinden geçer.
        http = http or PoliteHttpFetcher(default_http_fetcher(set(hosts)), shared_budgets(self.svc.settings),
                                         server_key(project, hosts))
        now = now_iso()
        with self.db.tx() as c:
            scan_id = c.execute(
                "INSERT INTO geo_scans(project_id, started_at, status) VALUES (?, ?, 'running')",
                (project_id, now)).lastrowid
        try:
            for i, host in enumerate(hosts):
                if ctx is not None:
                    ctx.check_cancel()
                    ctx.progress((i + 1) / max(len(hosts), 1), host)
                self._bot_access(scan_id, project_id, host, http)
                self._llms_txt(scan_id, project_id, host, http)
            self._entity_checks(scan_id, project_id)
            with self.db.tx() as c:
                c.execute("UPDATE geo_scans SET status='done', finished_at=? WHERE id=?", (now_iso(), scan_id))
        except Exception as exc:
            with self.db.tx() as c:
                c.execute("UPDATE geo_scans SET status='failed', finished_at=?, note_tr=? WHERE id=?",
                         (now_iso(), str(exc), scan_id))
            raise
        self.svc.audit.record("geo.scan", f"GEO taraması tamamlandı: {', '.join(hosts)}",
                              actor_type="system", actor="geo", project_id=project_id,
                              entity_type="geo_scan", entity_id=scan_id)
        return self.get_scan(scan_id)

    def _bot_access(self, scan_id: int, project_id: int, host: str, http: HttpFetcher) -> None:
        robots_row = self.db.one(
            "SELECT status, body FROM robots_snapshots WHERE project_id=? AND host=? ORDER BY fetched_at DESC LIMIT 1",
            (project_id, host))
        robots = from_response(robots_row["status"], robots_row["body"]) if robots_row else Robots.allow_all()
        now = now_iso()
        url = f"https://{host}/"
        # Önce istekler, sonra tek yazma işlemi: bütçe beklenirken veritabanının yazma kilidi tutulmaz.
        responses = [(bot, http.get(url, headers={"User-Agent": bot_user_agent(bot)})) for bot in AI_BOTS]
        with self.db.tx() as c:
            for bot, resp in responses:
                allowed = robots.allowed(bot, "/")
                c.execute(
                    "INSERT INTO geo_bot_access_results(scan_id, project_id, host, bot_name, robots_allowed,"
                    " probe_status, probe_blocked, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (scan_id, project_id, host, bot, int(allowed),
                     resp.status if resp.status else None, resp.error, now))

    def _llms_txt(self, scan_id: int, project_id: int, host: str, http: HttpFetcher) -> None:
        resp = http.get(f"https://{host}/llms.txt")
        present = resp.status == 200
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO geo_llms_txt_results(scan_id, project_id, host, present, size_bytes, content_hash,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (scan_id, project_id, host, int(present), resp.size if present else None,
                 resp.content_hash if present else None, now_iso()))

    def _entity_checks(self, scan_id: int, project_id: int) -> None:
        now = now_iso()
        for page in self.representative_pages(project_id):
            snap = self.db.one("SELECT fields_json FROM page_snapshots WHERE id=?", (page["current_snapshot_id"],))
            fields = json.loads(snap["fields_json"]) if snap and snap["fields_json"] else {}
            schema_items = fields.get("schema") or []
            has_qa = any("FAQPage" in item.get("types", []) or "QAPage" in item.get("types", [])
                         for item in schema_items)
            qa_count = sum(item.get("questions", 0) for item in schema_items if "questions" in item)
            has_author = any("author" in item for item in schema_items)
            has_date = any("datePublished" in item or "dateModified" in item for item in schema_items)
            org_items = [item for item in schema_items if "Organization" in item.get("types", [])]
            has_org = bool(org_items)
            same_as: list[str] = []
            for item in org_items:
                same_as.extend(item.get("sameAs", []))
            links_count = fields.get("links_count") or {}
            has_citation = bool(links_count.get("external", 0))
            with self.db.tx() as c:
                c.execute(
                    "INSERT INTO geo_entity_checks(scan_id, project_id, url, page_type, has_qa, qa_count,"
                    " has_author_schema, has_date_schema, has_organization_schema, same_as_json,"
                    " has_external_citation, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (scan_id, project_id, page["url"], page["page_type"], int(has_qa), qa_count,
                     int(has_author), int(has_date), int(has_org), json.dumps(sorted(set(same_as))),
                     int(has_citation), now))

    # --- okuma -----------------------------------------------------------------------------------
    def get_scan(self, scan_id: int) -> dict[str, Any]:
        scan = self.db.one("SELECT * FROM geo_scans WHERE id=?", (scan_id,))
        if scan is None:
            raise GeoServiceError(f"Tarama bulunamadı: {scan_id}")
        scan["bot_access"] = self.db.query(
            "SELECT host, bot_name, robots_allowed, probe_status, probe_blocked FROM geo_bot_access_results"
            " WHERE scan_id=? ORDER BY host, bot_name", (scan_id,))
        scan["llms_txt"] = self.db.query(
            "SELECT host, present, size_bytes, content_hash FROM geo_llms_txt_results WHERE scan_id=? ORDER BY host",
            (scan_id,))
        entity = self.db.query(
            "SELECT url, page_type, has_qa, qa_count, has_author_schema, has_date_schema,"
            " has_organization_schema, same_as_json, has_external_citation FROM geo_entity_checks"
            " WHERE scan_id=? ORDER BY url", (scan_id,))
        for row in entity:
            row["same_as"] = json.loads(row.pop("same_as_json"))
        scan["entity_checks"] = entity
        return scan

    def latest(self, project_id: int) -> dict[str, Any] | None:
        self.svc.projects.get(project_id)
        row = self.db.one(
            "SELECT id FROM geo_scans WHERE project_id=? AND status='done' ORDER BY started_at DESC LIMIT 1",
            (project_id,))
        return self.get_scan(row["id"]) if row else None

    def history(self, project_id: int, limit: int = 50) -> list[dict[str, Any]]:
        self.svc.projects.get(project_id)
        return self.db.query(
            "SELECT id, started_at, finished_at, status, note_tr FROM geo_scans WHERE project_id=?"
            " ORDER BY started_at DESC LIMIT ?", (project_id, limit))

    # --- AI bot logları --------------------------------------------------------------------------
    def get_log_source(self, project_id: int) -> dict[str, Any] | None:
        self.svc.projects.get(project_id)
        row = self.db.one("SELECT * FROM geo_bot_log_sources WHERE project_id=?", (project_id,))
        if row:
            row["config"] = json.loads(row.pop("config_json"))
        return row

    def set_log_source(self, project_id: int, source_kind: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
        from pcc.geo.model import LOG_SOURCE_KINDS

        self.svc.projects.get(project_id)
        if source_kind not in LOG_SOURCE_KINDS:
            raise GeoServiceError(f"Geçersiz log kaynağı: {source_kind}")
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO geo_bot_log_sources(project_id, source_kind, config_json, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(project_id) DO UPDATE SET source_kind=excluded.source_kind,"
                " config_json=excluded.config_json, updated_at=excluded.updated_at",
                (project_id, source_kind, json.dumps(config or {}), now))
        self.svc.audit.record("geo.log_source.set", f"AI bot log kaynağı ayarlandı: {source_kind}",
                              actor_type="user", actor="kullanici", project_id=project_id)
        return self.get_log_source(project_id)

    def import_log_file(self, project_id: int, content: str) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        source = self.get_log_source(project_id)
        source_kind = source["source_kind"] if source else "upload"
        try:
            entries = parse_log_csv(content)
        except LogParseError as exc:
            raise GeoServiceError(str(exc)) from exc
        now = now_iso()
        with self.db.tx() as c:
            for e in entries:
                c.execute(
                    "INSERT INTO geo_bot_log_entries(project_id, source_kind, occurred_at, bot_name, path, status,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (project_id, source_kind, e.occurred_at, e.bot_name, e.path, e.status, now))
        self.svc.audit.record("geo.log_import", f"AI bot log dosyası içe aktarıldı: {len(entries)} satır",
                              actor_type="user", actor="kullanici", project_id=project_id)
        return {"imported": len(entries)}

    def log_summary(self, project_id: int) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        rows = self.db.query(
            "SELECT bot_name, count(*) AS hits FROM geo_bot_log_entries WHERE project_id=? GROUP BY bot_name"
            " ORDER BY hits DESC", (project_id,))
        return {"project_id": project_id, "by_bot": rows}

    # --- AI Görünürlüğü ---------------------------------------------------------------------------
    def get_ai_visibility_config(self, project_id: int) -> dict[str, Any] | None:
        self.svc.projects.get(project_id)
        row = self.db.one("SELECT * FROM geo_ai_visibility_config WHERE project_id=?", (project_id,))
        if row:
            row["providers"] = json.loads(row.pop("providers_json"))
        return row

    def set_ai_visibility_config(self, project_id: int, providers: list[str], sample_count: int,
                                 budget_limit_usd: float) -> dict[str, Any]:
        self.svc.projects.get(project_id)
        now = now_iso()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO geo_ai_visibility_config(project_id, providers_json, sample_count, budget_limit_usd,"
                " updated_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET"
                " providers_json=excluded.providers_json, sample_count=excluded.sample_count,"
                " budget_limit_usd=excluded.budget_limit_usd, updated_at=excluded.updated_at",
                (project_id, json.dumps(providers), sample_count, budget_limit_usd, now))
        return self.get_ai_visibility_config(project_id)

    def run_ai_visibility(self, project_id: int, client: Any = None) -> dict[str, Any]:
        """Sonuçlar deterministik değildir ve maliyetlidir — bu sürümde gerçek çağrı hiç yapılmaz."""
        self.svc.projects.get(project_id)
        client = client or default_ai_client()
        try:
            client.query("perplexity", "", samples=1)
        except AiVisibilityError:
            self.svc.audit.record(
                "geo.ai_visibility.refused",
                "AI Görünürlüğü sorgusu denendi, bu sürümde kapalı",
                actor_type="user", actor="kullanici", project_id=project_id)
            raise
        return {}
