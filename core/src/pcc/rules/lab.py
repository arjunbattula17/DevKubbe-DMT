# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kural Laboratuvarı: bir kuralı (ya da bir stratejinin tüm kurallarını) tek bir sayfa üzerinde dener.

Girdi: canlı adres (kullanıcının yazdığı; JavaScript çalıştırılmaz), yapıştırılmış HTML ya da hazır örnek sayfa.
Laboratuvar hiçbir şey kaydetmez ve bulgu üretmez (bulgular Faz 5'te); yalnızca sayfa getirme denetim kaydına yazılır.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx2

from pcc.rules import fixtures, sitedata
from pcc.rules.ai import AiCache, AiJudge
from pcc.rules.engine import evaluate_rules
from pcc.rules.fetch import USER_AGENT, LiveFetcher, is_private_host
from pcc.rules.model import DEFAULT_PAGE_URL, STATUS_TR, STATUSES, Context, HttpInfo
from pcc.rules.page import Page
from pcc.strategy.pagetypes import DEFAULT_SLOTS
from pcc.strategy.schema import parse_rule
from pcc.strategy.service import StrategyError, StrategyNotFound

if TYPE_CHECKING:
    from pcc.services import Services


class LabError(StrategyError):
    pass


def http_client() -> httpx2.Client:
    return httpx2.Client(timeout=httpx2.Timeout(15.0, connect=5.0), follow_redirects=False,
                         headers={"User-Agent": USER_AGENT})


def ai_judge(svc: Services, client: Any) -> AiJudge | None:
    s = svc.settings
    if not s.get("rules.ai.enabled"):
        return None
    return AiJudge(client=client, endpoint=s.get("rules.ai.endpoint"), model=s.get("rules.ai.model"),
                   cache=AiCache(svc.db))


class RuleLab:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def _rules(self, *, strategy_key: str | None, strategy_version: str | None, rule_version_id: int | None,
               rule_text: str | None, rule_format: str) -> tuple[list[dict[str, Any]], str]:
        if rule_text:
            rule = to_document_rule(parse_rule(rule_text, rule_format))
            return [rule], f"Deneme kuralı {rule['id']}"
        if rule_version_id:
            row = self.svc.db.one("SELECT r.rule_key, rv.definition_json FROM rule_versions rv JOIN rules r"
                                  " ON r.id = rv.rule_id WHERE rv.id=?", (rule_version_id,))
            if row is None:
                raise StrategyNotFound("Kural sürümü bulunamadı")
            return [json.loads(row["definition_json"])], f"Kural {row['rule_key']}"
        if strategy_key:
            if not strategy_version:
                s = self.svc.strategies.get(strategy_key)
                active = [v for v in s["versions"] if v["status"] == "active"]
                strategy_version = (active[0] if active else s["versions"][0])["version"]
            v = self.svc.strategies.version(strategy_key, strategy_version)
            rules = [r for r in v["document"]["rules"] if r.get("enabled", True) is not False]
            return rules, f"{v['document']['name']} {strategy_version}"
        raise LabError("Denenecek kural seçilmedi (strateji, kural sürümü ya da kural metni gerekli)")

    def _context(self, page_url: str, project_id: int | None, page_type: str | None) -> tuple[Context, dict[str, Any]]:
        slots, overrides, hosts = dict(DEFAULT_SLOTS), frozenset(), frozenset()
        info: dict[str, Any] = {}
        if project_id:
            project = self.svc.projects.get(project_id)
            hosts = frozenset(h["host"] for h in project.get("hosts", []))
            types = {t["key"]: t for t in self.svc.page_types.list(project_id)}
            key = page_type or self.svc.page_types.classify(project_id, page_url)["key"]
            t = types.get(key or "")
            if t:
                slots = dict(t["effective_slots"])
                overrides = frozenset(t["slots"])
                info = {"page_type": t["key"], "page_type_name": t["name_tr"]}
            info["project"] = project["name"]
        return Context(page_url=page_url, project_hosts=hosts, slots=slots, slot_overrides=overrides,
                       now=datetime.now(UTC)), info

    def _site_data(self, ctx: Context, project_id: int, rules: list[dict[str, Any]], network: bool) -> None:
        """Projenin kayıtlı site verisi (sitemap, Search Console; ağ kapalıysa robots.txt, görseller ve hreflang
        karşı sayfaları da). Ağ açıksa bu üçü canlı okunur: Laboratuvar sayfanın bugünkü hâlini dener."""
        needs = sitedata.needs_for(rules)
        if network:
            needs = replace(needs, robots=False, images=False, hreflang=False)
        if needs.any:
            sitedata.load(self.svc.db, project_id, needs).apply(ctx)

    def run(self, *, source: str, url: str | None = None, html: str | None = None, fixture: str | None = None,
            page_url: str | None = None, project_id: int | None = None, page_type: str | None = None,
            strategy_key: str | None = None, strategy_version: str | None = None, rule_version_id: int | None = None,
            rule_text: str | None = None, rule_format: str = "yaml", network: bool = True,
            allow_private_url: bool = True) -> dict[str, Any]:
        start = time.perf_counter()
        rules, label = self._rules(strategy_key=strategy_key, strategy_version=strategy_version,
                                   rule_version_id=rule_version_id, rule_text=rule_text, rule_format=rule_format)
        client = http_client()
        try:
            fetch_info = None
            http = None
            if source == "url":
                if not url or not url.lower().startswith(("http://", "https://")):
                    raise LabError("Geçerli bir http(s) adresi girin")
                host = urlsplit(url).hostname or ""
                if not allow_private_url and is_private_host(host):
                    raise LabError("Özel/yerel ağ adresleri bu kipte getirilmez")
                try:
                    f = LiveFetcher(client).page(url)
                except Exception as exc:
                    raise LabError(f"Sayfa alınamadı: {type(exc).__name__}") from exc
                fetch_info = {"requested_url": f.requested_url, "final_url": f.final_url, "status": f.status,
                              "content_type": f.content_type, "size": f.size, "truncated": f.truncated,
                              "elapsed_ms": f.elapsed_ms, "redirects": [list(r) for r in f.redirects],
                              "challenge": f.challenge}
                self.svc.audit.record("rule_lab.fetch", f"Kural Laboratuvarı sayfa getirdi: {url}", actor_type="user",
                                      actor="kullanici", entity_type="rule_lab", entity_id=url[:200],
                                      details={"status": f.status, "final_url": f.final_url, "size": f.size})
                if f.challenge:
                    return {"ok": False, "fetch": fetch_info, "error": (
                        "Sayfa yerine bot koruması (Cloudflare) yanıtı geldi; sahte bulgu üretmemek için kurallar "
                        "çalıştırılmadı.")}
                if f.content_type and "html" not in f.content_type:
                    return {"ok": False, "fetch": fetch_info, "error": f"Adres HTML döndürmedi ({f.content_type})"}
                html, page_url = f.html, f.final_url
                http = HttpInfo(f.status, f.final_url, f.headers, f.redirects)
            elif source == "fixture":
                if not fixture or fixture not in fixtures.names():
                    raise LabError("Hazır örnek sayfa bulunamadı")
                html = fixtures.load(fixture)
                page_url = page_url or fixtures.info(fixture)["url"] or DEFAULT_PAGE_URL
            elif source == "html":
                if not html or not html.strip():
                    raise LabError("HTML boş")
                if not page_url and project_id:
                    hosts = self.svc.projects.get(project_id).get("hosts", [])
                    fallback = hosts[0]["host"] if hosts else None
                    primary = next((h["host"] for h in hosts if h["role"] == "primary"), fallback)
                    page_url = f"https://{primary}/" if primary else None
                page_url = page_url or DEFAULT_PAGE_URL
            else:
                raise LabError("Girdi türü 'url', 'html' ya da 'fixture' olmalı")
            ctx, info = self._context(page_url, project_id, page_type)
            ctx.http = http
            ctx.fetcher = LiveFetcher(client) if network else None
            ctx.ai = ai_judge(self.svc, client)
            if project_id:
                self._site_data(ctx, project_id, rules, network)
            page = Page(html, page_url)
            results = evaluate_rules(rules, page, ctx)
            by_id = {r["id"]: r for r in rules}
            counts = {s: sum(1 for r in results if r.status == s) for s in STATUSES}
            return {
                "ok": True, "rules_label": label, "page_url": page_url, "fetch": fetch_info, "context": info,
                "network": network, "page": page.summary(ctx), "counts": counts,
                "results": [{**r.to_dict(), "status_tr": STATUS_TR[r.status], "name": by_id[r.rule_id]["name"],
                             "severity": by_id[r.rule_id].get("severity"), "category": by_id[r.rule_id].get("category"),
                             "recommendation": by_id[r.rule_id].get("recommendation")} for r in results],
                "duration_ms": int((time.perf_counter() - start) * 1000),
            }
        finally:
            client.close()


def to_document_rule(rule: Any) -> dict[str, Any]:
    return rule.model_dump(mode="json", by_alias=True, exclude_none=True)

