# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 64 — veri güncelliği: ayar → plan eşitlemesi, kısalan aralık, günlük işlerde yeniden deneme, gece taramasından
bağımsız hafif işler, deploy sonrası zincir, sitemap atlama gerekçesi, Bing kırılım önbelleği (gerçek ağ yok)."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pcc.crawl.jobs import catchup_job, sitemaps_job
from pcc.gsc import panel
from pcc.gsc.jobs import sync_all_job
from pcc.gsc.service import GscServiceError
from pcc.jobs.context import JobContext
from pcc.jobs.queue import backoff_seconds
from pcc.services import Services
from pcc.timeutil import in_seconds, iso, now_iso, parse_iso, utcnow
from test_coolify import TOKEN as COOLIFY_TOKEN
from test_coolify import FakeCoolify, fake  # noqa: F401 — pytest fikstürü


def _schedule(svc: Services, key: str) -> dict[str, Any]:
    row = svc.db.one("SELECT * FROM schedules WHERE key=?", (key,))
    assert row is not None, key
    return row


def _jobs(svc: Services, kind: str, project_id: int | None = None) -> list[dict[str, Any]]:
    if project_id is None:
        return svc.db.query("SELECT * FROM jobs WHERE kind=? ORDER BY id", (kind,))
    return svc.db.query("SELECT * FROM jobs WHERE kind=? AND project_id=? ORDER BY id", (kind, project_id))


# --- ayar → plan ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("setting", "key"), [("indexing.auto_approve", "indexing.auto_index"),
                                              ("indexing.google_report_enabled", "indexing.google_report"),
                                              ("appstore.console_enabled", "appstore.console")])
def test_ayar_degisince_plan_hemen_esitlenir(client: TestClient, svc: Services, setting: str, key: str) -> None:
    svc.scheduler.ensure_defaults()
    assert _schedule(svc, key)["enabled"] == 1
    r = client.patch("/api/settings", json={"changes": {setting: False}})
    assert r.status_code == 200, r.text
    assert _schedule(svc, key)["enabled"] == 0, "açılış beklenmeden plan kapanmalı"
    client.patch("/api/settings", json={"changes": {setting: True}})
    assert _schedule(svc, key)["enabled"] == 1


def test_kisalan_aralik_siradaki_calismayi_one_alir(svc: Services) -> None:
    svc.settings.update({"crawl.uptime_minutes": 60})
    svc.scheduler.ensure_defaults()
    far = in_seconds(50 * 60)
    with svc.db.tx() as c:
        c.execute("UPDATE schedules SET next_run_at=? WHERE key='monitor.uptime'", (far,))
    svc.settings.update({"crawl.uptime_minutes": 5})
    svc.scheduler.ensure_defaults()
    row = _schedule(svc, "monitor.uptime")
    assert row["interval_s"] == 300
    assert parse_iso(row["next_run_at"]) <= utcnow() + timedelta(seconds=301)
    # Uzayan aralık beklemeyi kısaltmaz, öne de çekmez.
    svc.settings.update({"crawl.uptime_minutes": 30})
    before = _schedule(svc, "monitor.uptime")["next_run_at"]
    svc.scheduler.ensure_defaults()
    assert _schedule(svc, "monitor.uptime")["next_run_at"] == before
    # Arka Plan İşleri'nden aralık kısaltma da aynı kurala uyar.
    with svc.db.tx() as c:
        c.execute("UPDATE schedules SET next_run_at=? WHERE key='monitor.uptime'", (far,))
    svc.scheduler.update(int(row["id"]), interval_s=120)
    assert parse_iso(_schedule(svc, "monitor.uptime")["next_run_at"]) <= utcnow() + timedelta(seconds=121)


def test_hafif_guncelleme_plani_var(svc: Services) -> None:
    svc.scheduler.ensure_defaults()
    row = _schedule(svc, "crawl.catchup")
    assert row["job_kind"] == "crawl.catchup" and row["enabled"] == 1 and svc.registry.has("crawl.catchup")


# --- yeniden deneme -------------------------------------------------------------------------------------------
def test_gunluk_salt_okunur_isler_yeniden_dener_gonderim_denemez(svc: Services) -> None:
    for kind in ("gsc.sync_all", "indexing.engine_sync", "indexing.google_report", "appstore.check",
                 "appstore.sync"):
        assert svc.registry.get(kind).max_attempts >= 2, kind
        assert (svc.registry.get(kind).retry_base_s or 0) >= 600, kind
    # Faz 63: günlük hak harcayan işler tek denemede kalır.
    for kind in ("indexing.send", "indexing.auto_index", "indexing.google_quota_tick", "gsc.inspect_all",
                 "indexing.validate_fix"):
        assert svc.registry.get(kind).max_attempts == 1, kind


def test_yeniden_deneme_beklemesi_is_turune_gore(svc: Services) -> None:
    assert 480 <= backoff_seconds(1, 600) <= 720 and 960 <= backoff_seconds(2, 600) <= 1440
    assert 24 <= backoff_seconds(1) <= 36
    job_id, _ = svc.queue.enqueue("gsc.sync_all")
    assert svc.queue.claim(svc.cfg.boot_id, exclude_kinds=set(), busy_resources=set())["id"] == job_id
    assert svc.queue.fail(job_id, "geçici hata", retry=True) == "retrying"
    run_after = parse_iso(svc.db.scalar("SELECT run_after FROM jobs WHERE id=?", (job_id,)))
    assert run_after >= utcnow() + timedelta(minutes=7)


def test_gsc_senkronu_tum_projelerde_hata_varsa_yeniden_dener(svc: Services,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    svc.projects.create({"name": "Site", "primary_domain": "ornek.com"})

    def boom(_pid: int) -> None:
        raise GscServiceError("Google'a ulaşılamadı")

    monkeypatch.setattr(svc.indexing, "property_for", lambda _pid: "sc-domain:ornek.com")
    monkeypatch.setattr(svc.indexing, "_site_error", lambda *a, **k: None)
    monkeypatch.setattr(svc.gsc, "backfill_project", boom)
    logs: list[str] = []
    ctx = SimpleNamespace(svc=svc, retries_left=True, log=lambda m, *a, **k: logs.append(m))
    with pytest.raises(GscServiceError, match="yeniden denenecek"):
        sync_all_job(ctx)  # type: ignore[arg-type]
    ctx.retries_left = False   # son deneme: sonuç olduğu gibi döner (iş "tamamlandı", hatalar listede)
    out = sync_all_job(ctx)  # type: ignore[arg-type]
    assert out["synced"] == [] and out["failed"][0]["error_tr"] == "Google'a ulaşılamadı"


# --- gece taramasından bağımsız hafif işler --------------------------------------------------------------------
def _add_image(svc: Services, pid: int, url: str, **extra: Any) -> None:
    cols = "".join(f", {k}" for k in extra)
    marks = "".join(", ?" for _ in extra)
    with svc.db.tx() as c:
        c.execute(f"INSERT INTO images(project_id, url, first_seen_at, last_seen_at{cols})"
                  f" VALUES (?, ?, ?, ?{marks})", (pid, url, now_iso(), now_iso(), *extra.values()))


def test_hafif_guncelleme_gorsel_ve_haftalik_taramalari_kuyruga_alir_tam_tarama_yok(svc: Services) -> None:
    pid = svc.projects.create({"name": "Site", "primary_domain": "ornek.com"})["id"]
    bos = svc.projects.create({"name": "Gorselsiz", "primary_domain": "bos.com"})["id"]
    _add_image(svc, pid, "https://ornek.com/a.png")
    ctx = SimpleNamespace(svc=svc)
    out = catchup_job(ctx)  # type: ignore[arg-type]
    assert out["images"] == 1
    assert len(_jobs(svc, "images.fetch", pid)) == 1 and not _jobs(svc, "images.fetch", bos)
    weekly = {k for k in ("geo.scan", "security.scan") if svc.registry.has(k)}
    assert {j["kind"] for j in svc.db.query("SELECT kind FROM jobs WHERE project_id=?", (pid,))} >= weekly
    for kind in ("crawl.nightly", "crawl.project", "crawl.pages"):
        assert not _jobs(svc, kind), f"{kind}: hafif güncelleme tam/sayfa taraması başlatmamalı"
    # İkinci tur: kuyrukta bekleyen iş varken yenisi açılmaz; bugün koşmuşsa da açılmaz.
    assert catchup_job(ctx)["images"] == 0  # type: ignore[arg-type]
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status='completed', finished_at=? WHERE kind='images.fetch'", (now_iso(),))
    assert catchup_job(ctx)["images"] == 0  # type: ignore[arg-type]
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET finished_at=? WHERE kind='images.fetch'", (iso(utcnow() - timedelta(hours=30)),))
    assert catchup_job(ctx)["images"] == 1  # type: ignore[arg-type]


def test_gece_taramasi_kacinca_36_saatte_haber_verilir(svc: Services) -> None:
    from pcc.crawl.overdue import OVERDUE_HOURS

    assert OVERDUE_HOURS == 36


# --- deploy sonrası zincir -------------------------------------------------------------------------------------
def test_deploy_bitince_kontroller_one_alinir_sitemap_ve_gorsel_kuyruga_girer(svc: Services,
                                                                             fake: FakeCoolify) -> None:  # noqa: F811
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", COOLIFY_TOKEN)
    svc.coolify.sync()
    pid = int(svc.db.scalar("SELECT id FROM projects WHERE name='Örnek Gezi'"))
    later = in_seconds(600)
    with svc.db.tx() as c:
        c.execute("INSERT INTO repo_mirrors(project_id, remote_url, default_branch, mirror_path, quiet_until)"
                  " VALUES (?, 'https://github.com/x/ornekgezi.git', 'master', 'x', ?)", (pid, later))
    recheck, _ = svc.queue.enqueue("crawl.pages", project_id=pid, run_after=later, dedupe_key=f"recheck:{pid}:abc",
                                   payload={"project_id": pid, "urls": ["https://ornekgezi.com.tr/x"]})
    _add_image(svc, pid, "https://ornekgezi.com.tr/a.png")
    fake.deployments["app-ornekgezi"].insert(0, fake.dep("d9", "finished", "eeeeeee5", "yeni sayfa"))
    svc.coolify.sync()

    assert parse_iso(svc.db.scalar("SELECT run_after FROM jobs WHERE id=?", (recheck,))) <= utcnow()
    assert parse_iso(svc.db.scalar("SELECT quiet_until FROM repo_mirrors WHERE project_id=?", (pid,))) <= utcnow()
    assert len(_jobs(svc, "crawl.pages", pid)) == 1, "bekleyen kontrol varken ayrıca ana sayfa kontrolü açılmaz"
    (sm,) = _jobs(svc, "crawl.sitemaps", pid)
    assert f'"project_id": {pid}' in sm["payload_json"]
    assert len(_jobs(svc, "images.fetch", pid)) == 1
    assert not _jobs(svc, "crawl.project") and not _jobs(svc, "crawl.nightly")
    # Aynı deploy ikinci eşitlemede yeniden zincir başlatmaz (bildirim gibi bir kez).
    svc.coolify.sync()
    assert len(_jobs(svc, "crawl.sitemaps", pid)) == 1


def test_deploy_sonrasi_bekleyen_kontrol_yoksa_ana_sayfa_kontrol_edilir(svc: Services,
                                                                       fake: FakeCoolify) -> None:  # noqa: F811
    svc.coolify.add_server("Hetzner 1", "http://1.2.3.4:8000", COOLIFY_TOKEN)
    svc.coolify.sync()
    pid = int(svc.db.scalar("SELECT id FROM projects WHERE name='Örnek Gezi'"))
    out = svc.coolify.after_deploy(pid, "fffffff6")
    assert out["recheck_home"] is True
    (job,) = _jobs(svc, "crawl.pages", pid)
    assert "https://ornekgezi.com.tr/" in job["payload_json"]


# --- sitemap okuma atlama gerekçesi ----------------------------------------------------------------------------
def test_sitemap_okuma_sessiz_pencerede_atlandigini_soyler(svc: Services) -> None:
    pid = svc.projects.create({"name": "Site", "primary_domain": "ornek.com"})["id"]
    with svc.db.tx() as c:
        c.execute("INSERT INTO repo_mirrors(project_id, remote_url, default_branch, mirror_path, quiet_until)"
                  " VALUES (?, 'https://github.com/x/y.git', 'main', 'x', ?)", (pid, in_seconds(600)))
    job_id, _ = svc.queue.enqueue("crawl.sitemaps", project_id=pid, payload={"project_id": pid})
    job = svc.queue.claim(svc.cfg.boot_id, exclude_kinds=set(), busy_resources=set())
    assert job["id"] == job_id
    out = sitemaps_job(JobContext(svc, job))
    assert out["skipped"][0]["project_id"] == pid and "deploy" in out["skipped_tr"]


# --- Bing kırılım önbelleği -----------------------------------------------------------------------------------
def test_bing_kirilim_onbellegi_yeni_gun_gelince_yenilenir(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    pid = svc.projects.create({"name": "Site", "primary_domain": "ornek.com"})["id"]
    site = "https://ornek.com/"
    calls: list[str] = []

    class FakeBing:
        def __enter__(self) -> FakeBing:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def query_stats(self, s: str) -> list[dict[str, Any]]:
            calls.append(s)
            return [{"Date": "/Date(1793836800000)/", "Query": "umre", "Clicks": 3, "Impressions": 10,
                     "AvgImpressionPosition": 4.0}]

    monkeypatch.setattr(svc.indexing, "bing_client_for", lambda _s: FakeBing())

    def add_day(day: str) -> None:
        with svc.db.tx() as c:
            c.execute("INSERT INTO engine_traffic_daily(project_id, engine, site, date, clicks, impressions,"
                      " fetched_at) VALUES (?, 'bing', ?, ?, 1, 1, ?)", (pid, site, day, now_iso()))

    add_day("2026-11-03")
    panel._bing_weekly(svc, site, "query")
    panel._bing_weekly(svc, site, "query")
    assert len(calls) == 1, "aynı veri gününde önbellekten okunur"
    add_day("2026-11-04")
    panel._bing_weekly(svc, site, "query")
    assert len(calls) == 2, "Bing'in yeni günü gelince önbellek yenilenir"
