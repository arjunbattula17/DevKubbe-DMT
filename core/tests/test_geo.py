# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 13: GEO — AI tarayıcı erişimi (robots + gerçek yanıt), llms.txt bilgi gösterimi, Q&A/yazar-
tarih/varlık tutarlılığı, AI bot log kaynakları + dosya içe aktarma, AI Görünürlüğü (bu sürümde kapalı).
Testlerde gerçek ağ isteği yok (StubHttpFetcher deterministiktir); AI Görünürlüğü/Cloudflare analitiği
hiçbir gerçek çağrı yapmaz."""

from __future__ import annotations

import json
from itertools import pairwise

import pytest

from pcc.geo.aivisibility import REAL_AI_VISIBILITY_ENABLED, AiVisibilityError, FakeAiVisibilityClient
from pcc.geo.botlogs import REAL_CLOUDFLARE_LOGS_ENABLED, LogParseError, parse_log_csv
from pcc.geo.model import AI_BOTS, bot_user_agent
from pcc.geo.service import GeoServiceError
from pcc.secaudit.probe import StubHttpFetcher
from pcc.services import Services
from pcc.timeutil import now_iso
from test_polite import FakeTime

_counter = [0]


def make_project(svc: Services) -> tuple[int, str]:
    _counter[0] += 1
    host = f"geo{_counter[0]}.com"
    pid = svc.projects.create({"name": f"GEO {_counter[0]}", "primary_domain": host, "connections": []})["id"]
    return pid, host


def add_robots(svc: Services, pid: int, host: str, body: str, *, blocks: list[str] | None = None) -> None:
    blocks = blocks or []
    now = now_iso()
    full_body = body + "".join(f"\nUser-agent: {b}\nDisallow: /\n" for b in blocks)
    with svc.db.tx() as c:
        c.execute(
            "INSERT INTO robots_snapshots(project_id, host, fetched_at, status, body, sitemaps_json, blocks_all)"
            " VALUES (?, ?, ?, 200, ?, '[]', 0)", (pid, host, now, full_body))


def add_page_with_fields(svc: Services, pid: int, url: str, fields: dict) -> int:
    now = now_iso()
    with svc.db.tx() as c:
        page_id = c.execute(
            "INSERT INTO pages(project_id, url, path, sources_json, first_seen_at, last_seen_at, state)"
            " VALUES (?, ?, '/x', '[]', ?, ?, 'ok')", (pid, url, now, now)).lastrowid
        snap_id = c.execute(
            "INSERT INTO page_snapshots(page_id, run_id, fetched_at, status, fields_json, hashes_json, valid,"
            " extractor_version) VALUES (?, NULL, ?, 200, ?, '{}', 1, '1')",
            (page_id, now, json.dumps(fields))).lastrowid
        c.execute("UPDATE pages SET current_snapshot_id=? WHERE id=?", (snap_id, page_id))
        return int(page_id)


# --- robots + bot erişimi ------------------------------------------------------------------------

def test_bot_access_uses_robots_and_live_probe() -> None:
    assert len(AI_BOTS) == 14
    assert "GPTBot" in AI_BOTS and "ClaudeBot" in AI_BOTS


def test_scan_combines_robots_and_probe(svc: Services) -> None:
    pid, host = make_project(svc)
    add_robots(svc, pid, host, "User-agent: *\nAllow: /\n", blocks=["GPTBot"])
    http = StubHttpFetcher({f"https://{host}/": {"status": 403, "headers": {}, "body": ""},
                            f"https://{host}/llms.txt": {"status": 404, "headers": {}, "body": ""}})
    result = svc.geo.scan(pid, http=http)
    by_bot = {r["bot_name"]: r for r in result["bot_access"]}
    assert by_bot["GPTBot"]["robots_allowed"] == 0
    assert by_bot["ClaudeBot"]["robots_allowed"] == 1  # yalnızca GPTBot engellendi
    assert all(r["probe_status"] == 403 for r in result["bot_access"])
    assert len(result["bot_access"]) == len(AI_BOTS)


def test_scan_without_robots_snapshot_defaults_allow(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({f"https://{host}/": {"status": 200, "headers": {}, "body": ""},
                            f"https://{host}/llms.txt": {"status": 404, "headers": {}, "body": ""}})
    result = svc.geo.scan(pid, http=http)
    assert all(r["robots_allowed"] == 1 for r in result["bot_access"])


def test_llms_txt_present_and_absent(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({
        f"https://{host}/": {"status": 200, "headers": {}, "body": ""},
        f"https://{host}/llms.txt": {"status": 200, "headers": {}, "body": "# Hakkımızda"},
    })
    result = svc.geo.scan(pid, http=http)
    row = result["llms_txt"][0]
    assert row["present"] == 1
    assert row["content_hash"] is not None


def test_scan_requires_host(svc: Services) -> None:
    pid = svc.projects.create({"name": "Host'suz", "connections": []})["id"]
    with pytest.raises(GeoServiceError):
        svc.geo.scan(pid)


# --- varlık/Q&A/yazar-tarih tutarlılığı ---------------------------------------------------------

def test_entity_checks_detect_faq_author_date_org_samea_and_citation(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({f"https://{host}/": {"status": 200, "headers": {}, "body": ""},
                            f"https://{host}/llms.txt": {"status": 404, "headers": {}, "body": ""}})
    fields = {
        "schema": [
            {"types": ["FAQPage"], "questions": 3},
            {"types": ["Article"], "datePublished": "2026-01-01", "author": "Ayşe Yılmaz"},
            {"types": ["Organization"], "name": "Örnek A.Ş.", "sameAs": ["https://instagram.com/ornek"]},
        ],
        "links_count": {"internal": 2, "external": 1},
    }
    add_page_with_fields(svc, pid, f"https://{host}/makale", fields)
    result = svc.geo.scan(pid, http=http)
    entity = result["entity_checks"][0]
    assert entity["has_qa"] == 1 and entity["qa_count"] == 3
    assert entity["has_author_schema"] == 1
    assert entity["has_date_schema"] == 1
    assert entity["has_organization_schema"] == 1
    assert entity["same_as"] == ["https://instagram.com/ornek"]
    assert entity["has_external_citation"] == 1


def test_entity_checks_missing_signals_reported_as_absent(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({f"https://{host}/": {"status": 200, "headers": {}, "body": ""},
                            f"https://{host}/llms.txt": {"status": 404, "headers": {}, "body": ""}})
    add_page_with_fields(svc, pid, f"https://{host}/bos", {"schema": [], "links_count": {"external": 0}})
    result = svc.geo.scan(pid, http=http)
    entity = result["entity_checks"][0]
    assert entity["has_qa"] == 0
    assert entity["has_author_schema"] == 0
    assert entity["has_organization_schema"] == 0
    assert entity["has_external_citation"] == 0


# --- AI bot log kaynakları -----------------------------------------------------------------------

def test_parse_log_csv_matches_known_bots_only() -> None:
    csv_text = (
        "timestamp,user_agent,path,status\n"
        "2026-01-01T00:00:00Z,Mozilla/5.0 (compatible; GPTBot/1.0; +https://openai.com),/urun,200\n"
        "2026-01-01T00:01:00Z,Mozilla/5.0 (Windows NT 10.0; Win64; x64),/urun,200\n"
        "2026-01-01T00:02:00Z,Mozilla/5.0 (compatible; ClaudeBot/1.0),/hakkimizda,404\n"
    )
    entries = parse_log_csv(csv_text)
    assert len(entries) == 2
    assert {e.bot_name for e in entries} == {"GPTBot", "ClaudeBot"}
    assert entries[1].status == 404


def test_parse_log_csv_requires_user_agent_column() -> None:
    with pytest.raises(LogParseError):
        parse_log_csv("path,status\n/x,200\n")


def test_log_source_set_and_get(svc: Services) -> None:
    pid, _ = make_project(svc)
    svc.geo.set_log_source(pid, "upload", {})
    row = svc.geo.get_log_source(pid)
    assert row["source_kind"] == "upload"


def test_log_source_rejects_unknown_kind(svc: Services) -> None:
    pid, _ = make_project(svc)
    with pytest.raises(GeoServiceError):
        svc.geo.set_log_source(pid, "ssh", {})


def test_import_log_file_stores_entries_and_summarizes(svc: Services) -> None:
    pid, _ = make_project(svc)
    svc.geo.set_log_source(pid, "upload", {})
    csv_text = ("timestamp,user_agent,path,status\n"
                "2026-01-01T00:00:00Z,GPTBot/1.0,/a,200\n"
                "2026-01-01T00:01:00Z,GPTBot/1.0,/b,200\n"
                "2026-01-01T00:02:00Z,ClaudeBot/1.0,/c,200\n")
    out = svc.geo.import_log_file(pid, csv_text)
    assert out["imported"] == 3
    summary = svc.geo.log_summary(pid)
    by_bot = {r["bot_name"]: r["hits"] for r in summary["by_bot"]}
    assert by_bot["GPTBot"] == 2
    assert by_bot["ClaudeBot"] == 1


# --- AI Görünürlüğü (kapalı) ----------------------------------------------------------------------

def test_real_third_party_flags_are_off() -> None:
    assert REAL_AI_VISIBILITY_ENABLED is False
    assert REAL_CLOUDFLARE_LOGS_ENABLED is False


def test_run_ai_visibility_refuses_by_default(svc: Services) -> None:
    pid, _ = make_project(svc)
    with pytest.raises(AiVisibilityError):
        svc.geo.run_ai_visibility(pid)


def test_fake_ai_visibility_client_makes_no_real_call() -> None:
    client = FakeAiVisibilityClient({"perplexity": [{"mention": True}]})
    result = client.query("perplexity", "marka X", samples=3)
    assert result == [{"mention": True}]
    assert client.calls == [("perplexity", "marka X", 3)]


def test_ai_visibility_config_roundtrip(svc: Services) -> None:
    pid, _ = make_project(svc)
    svc.geo.set_ai_visibility_config(pid, ["perplexity", "openai"], 5, 2.5)
    cfg = svc.geo.get_ai_visibility_config(pid)
    assert cfg["providers"] == ["perplexity", "openai"]
    assert cfg["sample_count"] == 5
    assert cfg["budget_limit_usd"] == 2.5


# --- canlı istemci ve özet ------------------------------------------------------------------------

def test_default_fetchers_build_without_network() -> None:
    """Paketlenmiş çekirdekte yalnız httpx2 var; eski `httpx` içe aktarması GEO/güvenlik işlerini düşürüyordu."""
    from pcc.geo.service import default_http_fetcher as geo_fetcher
    from pcc.secaudit.service import default_http_fetcher as security_fetcher

    resp = geo_fetcher({"ornek.test"}).get("https://baska.test/")
    assert resp.status == 0 and resp.error_kind == "blocked"
    assert security_fetcher({"ornek.test"}).get("http://127.0.0.1/").error_kind == "blocked"


def test_overview_counts_bots_blocked_by_response_status(svc: Services) -> None:
    from pcc import overview

    pid, host = make_project(svc)
    statuses = {f"https://{host}/llms.txt": {"status": 404}}
    http = StubHttpFetcher({f"https://{host}/": {"status": 403}, **statuses})
    svc.geo.scan(pid, http=http)
    row = next(r for r in overview.geo(svc)["rows"] if r["project_id"] == pid)
    assert row["probe_blocked"] == len(AI_BOTS)
    assert row["robots_blocked"] == 0

    svc.geo.scan(pid, http=StubHttpFetcher({f"https://{host}/": {"status": 200}, **statuses}))
    row = next(r for r in overview.geo(svc)["rows"] if r["project_id"] == pid)
    assert row["probe_blocked"] == 0


def test_live_scan_waits_between_requests(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gerçek istemcide aynı sunucuya istekler sunucu bütçesinden geçer; beklerken veritabanı yazma kilidi tutulmaz."""
    import pcc.geo.service as geo_service

    pid, host = make_project(svc)
    time = FakeTime()
    starts: list[float] = []

    class Stub(StubHttpFetcher):
        def get(self, url: str, *, headers: dict[str, str] | None = None):
            assert not svc.db.conn().in_transaction
            starts.append(time.t)
            return super().get(url, headers=headers)

    stub = Stub({f"https://{host}/": {"status": 200}, f"https://{host}/llms.txt": {"status": 404}})
    monkeypatch.setattr(geo_service, "default_http_fetcher", lambda hosts: stub)
    monkeypatch.setattr(geo_service, "shared_budgets", time.shared)
    svc.geo.scan(pid)
    assert len(starts) == len(AI_BOTS) + 1
    assert all(b - a >= 1.0 for a, b in pairwise(starts))


def test_bot_probe_identifies_itself(svc: Services) -> None:
    """Başka firmanın bot adı tek başına kimlik olarak gönderilmez: ad sunucu kuralları için başta kalır, isteğin
    DevKubbe'den geldiği aynı başlıkta yazar. Kayıtta yalnız bot adı durur."""
    pid, host = make_project(svc)
    http = StubHttpFetcher({f"https://{host}/": {"status": 200}, f"https://{host}/llms.txt": {"status": 404}})
    result = svc.geo.scan(pid, http=http)
    agents = [h["User-Agent"] for _, h in http.requests if "User-Agent" in h]
    assert agents == [bot_user_agent(bot) for bot in AI_BOTS]
    assert all(ua.startswith(f"{bot} (simulated by ProjectControlCenter/") for ua, bot in
               zip(agents, AI_BOTS, strict=True))
    assert {r["bot_name"] for r in result["bot_access"]} == set(AI_BOTS)
