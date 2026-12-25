# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Servis kabı: çekirdeğin tüm bileşenleri burada bir araya gelir ve yaşam döngüsü yönetilir."""

from __future__ import annotations

import logging
import os
import shutil
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from pcc import __version__
from pcc.agenda.service import Agenda
from pcc.agenda.service import scan_job as agenda_scan_job
from pcc.agent_client import AgentClient
from pcc.agents import caps
from pcc.agents.executor import AgentExecutor
from pcc.agents.hub import AgentHub
from pcc.appstore.jobs import check_job as appstore_check_job
from pcc.appstore.jobs import console_job as appstore_console_job
from pcc.appstore.jobs import sync_job as appstore_sync_job
from pcc.appstore.service import AppStore
from pcc.audit import AuditLog
from pcc.auth import Auth
from pcc.backup import Backups, backup_job, backup_verify_job
from pcc.blog.service import Blog
from pcc.blog.service import scan_all_job as blog_scan_all_job
from pcc.claude.fix_service import ClaudeFix, calendar_auto_job, fix_needs, fix_run_job
from pcc.claude.service import Claude
from pcc.coolify import Coolify
from pcc.crawl.gitwatch import watch_job
from pcc.crawl.jobs import catchup_job as crawl_catchup_job
from pcc.crawl.jobs import nightly_job, pages_job, project_job, sitemaps_job
from pcc.crawl.monitor import tls_job, uptime_job
from pcc.crawl.overdue import check_job as crawl_overdue_job
from pcc.credentials import CredentialStore
from pcc.crypto import AesGcmBox, DpapiBox, SecretBox, decode_key, generate_key
from pcc.db.database import Database
from pcc.db.migrate import migrate
from pcc.deployqueue import DeployQueue
from pcc.discovery import discovery_job
from pcc.events import EventBus
from pcc.findings.jobs import scan_job as findings_scan_job
from pcc.findings.service import Findings
from pcc.geo.jobs import scan_job as geo_scan_job
from pcc.geo.service import Geo
from pcc.growth.service import Growth
from pcc.growth.service import cycle_job as growth_cycle_job
from pcc.gsc.jobs import inspect_all_job as gsc_inspect_all_job
from pcc.gsc.jobs import refresh_job as gsc_refresh_job
from pcc.gsc.jobs import sync_all_job as gsc_sync_all_job
from pcc.gsc.jobs import sync_job as gsc_sync_job
from pcc.gsc.service import Gsc
from pcc.health import Health
from pcc.hosting import Hosting
from pcc.images.jobs import fetch_job as images_fetch_job
from pcc.images.service import Images
from pcc.impact.service import Impact
from pcc.inbox.jobs import poll_job as inbox_poll_job
from pcc.inbox.service import Inbox
from pcc.indexing.reasons_service import GscReasons
from pcc.indexing.reasons_service import validate_fix_job as gsc_validate_fix_job
from pcc.indexing.service import Indexing
from pcc.indexing.service import auto_index_job as indexing_auto_index_job
from pcc.indexing.service import engine_sync_job as indexing_engine_sync_job
from pcc.indexing.service import google_quota_tick_job as indexing_google_quota_tick_job
from pcc.indexing.service import google_report_job as indexing_google_report_job
from pcc.indexing.service import inspect_job as indexing_inspect_job
from pcc.indexing.service import send_job as indexing_send_job
from pcc.indexing.sitemaps import SitemapCenter, sitemap_submit_job
from pcc.jobs.queue import JobQueue
from pcc.jobs.registry import AgentNeed, JobRegistry, JobSpec
from pcc.jobs.scheduler import Scheduler
from pcc.jobs.worker import Worker
from pcc.legacy_gsc import LegacyGsc, snapshot_job
from pcc.localrepo import LocalRepo
from pcc.net import NetworkMonitor
from pcc.notifications import Notifications, daily_summary_job
from pcc.paths import AppPaths
from pcc.performance.jobs import measure_job as performance_measure_job
from pcc.performance.service import Performance
from pcc.proclock import DataDirLock
from pcc.profile import load as load_profile
from pcc.projectlogo import ProjectLogos
from pcc.projects import Projects
from pcc.radar.jobs import digest_job as radar_digest_job
from pcc.radar.jobs import evaluate_job as radar_evaluate_job
from pcc.radar.jobs import fetch_job as radar_fetch_job
from pcc.radar.jobs import translate_job as radar_translate_job
from pcc.radar.service import Radar
from pcc.reports.pdf import default_renderer as default_pdf_renderer
from pcc.reports.service import Reports
from pcc.review.service import ReviewQueue
from pcc.rules.lab import RuleLab
from pcc.rules.service import Rules
from pcc.search import SearchIndex
from pcc.secaudit.jobs import scan_job as security_scan_job
from pcc.secaudit.service import Security
from pcc.seowork.service import SeoWorks
from pcc.settings import Settings
from pcc.setup import Setup
from pcc.setup_assistant import SetupAssistant
from pcc.sitemaps.service import Sitemaps
from pcc.strategy.pagetypes import PageTypes
from pcc.strategy.service import Strategies
from pcc.tasks.service import Tasks
from pcc.team.service import Team
from pcc.telegram import default_client as default_telegram_client
from pcc.terminal.service import TerminalService
from pcc.timeutil import in_seconds, now_iso
from pcc.uitest.coverage import UiCoverage
from pcc.uitest.jobs import coverage_job as uitest_coverage_job
from pcc.uitest.jobs import coverage_night_job as uitest_coverage_night_job
from pcc.uitest.jobs import run_job as uitest_run_job
from pcc.uitest.service import UiTests
from pcc.updates import Updates
from pcc.updates_public import PublicUpdates
from pcc.verification.jobs import verify_job
from pcc.verification.service import Verification

log = logging.getLogger("pcc.services")

# Trafik ilk açılış işlerinin sürümü (bkz. Services._ensure_traffic_catchup); artırılınca bir kez daha çalışır.
TRAFFIC_CATCHUP = "2"
# Veri klasörünü başka bir süreç hazırlarken (ilk kurulum, migration) en çok beklenen süre.
INIT_LOCK_WAIT_S = 120.0


@dataclass
class RuntimeConfig:
    """Çalışma kipi:
    - desktop: Tauri kabuğunun başlattığı yerel çekirdek (127.0.0.1, açılış başına belirteç, girişsiz, DPAPI)
    - server : merkezi PCC sunucusu (ters vekil arkasında, kullanıcı girişi + 2FA, AES-GCM, web arayüzü)
    """

    boot_id: str
    token: str
    dev: bool = False
    version: str = __version__
    started_at: str = field(default_factory=now_iso)
    port: int | None = None
    allowed_hosts: set[str] = field(default_factory=set)
    mode: str = "desktop"
    public_url: str | None = None
    extra_origins: frozenset[str] = frozenset()
    web_dir: str | None = None
    # Sunucu kipinde tarayıcı erişimi (web arayüzü, çerezli oturum, kendi alan adından Origin). Kapalıyken
    # yalnız masaüstü uygulaması (Bearer + Tauri kökeni) ve yerel ajan bağlanır. Yalnız PCC_WEB_DIR ile açılır.
    browser_access: bool = False
    secret_key: bytes | None = field(default=None, repr=False)

    @property
    def server(self) -> bool:
        return self.mode == "server"


class StorageBusyError(RuntimeError):
    """Veri klasörünü başka bir süreç hazırlıyor ve bekleme süresinde bitirmedi."""


@contextmanager
def init_lock(paths: AppPaths, wait_s: float | None = None) -> Iterator[None]:
    """Veri klasörünü hazırlama kilidi. Sunucu açılırken komut satırı da çalıştırılırsa (`up -d`, hemen ardından
    `user add`) aynı boş veritabanı iki süreçte birden kurulmaya başlar; ikinci süreç burada ilkini bekler. Çekirdeğin
    çalıştığı sürece tuttuğu kilitten (`paths.core_lock`) ayrıdır. İç içe alınmaz."""
    lock = DataDirLock(paths.data / "hazirlik.lock")
    wait_s = INIT_LOCK_WAIT_S if wait_s is None else wait_s
    deadline = time.monotonic() + wait_s
    waiting = False
    while not lock.acquire():
        if time.monotonic() >= deadline:
            raise StorageBusyError(f"Veri klasörünü başka bir DevKubbe süreci hazırlıyor ve {round(wait_s)} saniyede "
                                   f"bitirmedi: {paths.root}. Biraz sonra yeniden deneyin.")
        if not waiting:
            waiting = True
            log.info("Veri klasörünü başka bir DevKubbe süreci hazırlıyor; bekleniyor")
        time.sleep(0.1)
    try:
        yield
    finally:
        lock.release()


def _secret_box(paths: AppPaths, cfg: RuntimeConfig) -> SecretBox:
    """Masaüstünde (Windows) DPAPI; sunucuda ana anahtarla AES-GCM. Windows dışı masaüstü (geliştirme/test) için
    veri klasöründe yalnız sahibinin okuyabileceği bir anahtar dosyası kullanılır."""
    if cfg.server:
        if cfg.secret_key is None:
            from pcc.crypto import load_server_key

            cfg.secret_key = load_server_key()
        return AesGcmBox(cfg.secret_key)
    if sys.platform == "win32":
        return DpapiBox()
    key_file = paths.data / "yerel-anahtar.txt"
    if not key_file.exists():
        paths.data.mkdir(parents=True, exist_ok=True)
        key_file.write_text(generate_key(), encoding="ascii")
        os.chmod(key_file, 0o600)
    return AesGcmBox(decode_key(key_file.read_text(encoding="ascii")))


def _rules_selftest_job(ctx) -> dict:
    ctx.progress(0.1, "Kural testleri çalışıyor", force=True)
    return ctx.svc.rules.engine_upgrade()


def _ping_job(ctx) -> dict:
    import time

    steps = int(ctx.payload.get("steps", 3))
    for i in range(steps):
        ctx.check_cancel()
        ctx.progress((i + 1) / steps, f"Adım {i + 1}/{steps}", force=True)
        time.sleep(float(ctx.payload.get("delay", 0.2)))
    if ctx.payload.get("fail"):
        raise RuntimeError("İstenen test hatası")
    return {"pong": True, "steps": steps}


def _chrome_needs(svc: Services, payload: dict[str, Any], project_id: int | None) -> AgentNeed | None:
    return AgentNeed((caps.CHROME_GSC,))


def _radar_eval_needs(svc: Services, payload: dict[str, Any], project_id: int | None) -> AgentNeed | None:
    """Gündem Radarı değerlendirmesi sunucuda Claude CLI'li bir ajanda çalışır (araçsız tek tur)."""
    return AgentNeed((caps.CLAUDE,)) if svc.cfg.server else None


def _radar_translate_needs(svc: Services, payload: dict[str, Any], project_id: int | None) -> AgentNeed | None:
    """Faz 69d: başlık çevirisi sunucuda Ollama'sı açık bir ajanda (yerel Qwen) yapılır."""
    return AgentNeed((caps.OLLAMA,)) if svc.cfg.server else None


def _uitest_needs(svc: Services, payload: dict[str, Any], project_id: int | None) -> AgentNeed | None:
    return AgentNeed((caps.UITEST,))


def _google_batch_needs(svc: Services, payload: dict[str, Any], project_id: int | None) -> AgentNeed | None:
    """Yalnız Google partileri Chrome ister; Bing/Yandex gönderimi sunucudan doğrudan API ile yapılır."""
    engine = svc.db.scalar("SELECT engine FROM index_batches WHERE id=?", (payload.get("batch_id"),))
    return AgentNeed((caps.CHROME_GSC,)) if engine == "google" else None


class Services:
    def __init__(self, paths: AppPaths, cfg: RuntimeConfig) -> None:
        self.paths = paths
        self.cfg = cfg
        self.db = Database(paths.db)
        self.bus = EventBus()
        self.registry = JobRegistry()
        self.profile = load_profile(paths.root)  # kurulum profili (isteğe bağlı; yoksa boş)
        self.settings = Settings(self.db, self.profile)
        self.audit = AuditLog(self.db)
        self.notifications = Notifications(self.db, self.bus, self.settings)
        self.telegram_client = default_telegram_client()
        self.search = SearchIndex(self.db)
        self.queue = JobQueue(self.db, self.bus, self.registry, server_mode=cfg.server)
        self.secret_box = _secret_box(paths, cfg)
        self.credentials = CredentialStore(self.db, self.secret_box)
        self.auth = Auth(self)
        self.projects = Projects(self)
        self.page_types = PageTypes(self)
        self.strategies = Strategies(self)
        self.rules = Rules(self)
        self.lab = RuleLab(self)
        self.findings = Findings(self)
        self.tasks = Tasks(self)
        self.team = Team(self)
        self.verification = Verification(self)
        self.claude = Claude(self)
        self.legacy = LegacyGsc(self)
        self.gsc = Gsc(self)
        self.indexing = Indexing(self)
        self.gsc_reasons = GscReasons(self)
        self.sitemap_center = SitemapCenter(self)
        self.sitemaps = Sitemaps(self)
        self.images = Images(self)
        self.performance = Performance(self)
        self.uitest = UiTests(self)
        self.uicoverage = UiCoverage(self)
        self.review = ReviewQueue(self)
        self.security = Security(self)
        self.geo = Geo(self)
        self.impact = Impact(self)
        self.pdf_renderer = default_pdf_renderer()
        self.reports = Reports(self)
        self.backups = Backups(self)
        self.net = NetworkMonitor(lambda: list(self.settings.get("network.probe_hosts")),
                                  on_change=self._on_network_change)
        self.worker = Worker(self)
        self.scheduler = Scheduler(self)
        self.health = Health(self)
        self.localrepo = LocalRepo(self)
        self.claude_fix = ClaudeFix(self)
        self.blog = Blog(self)
        self.logos = ProjectLogos(self)
        self.appstore = AppStore(self)
        self.agenda = Agenda(self)
        self.seowork = SeoWorks(self)
        self.coolify = Coolify(self)
        self.deploy_queue = DeployQueue(self)   # toplu push: aynı sunucuda sırayla
        self.inbox = Inbox(self)
        self.radar = Radar(self)
        self.growth = Growth(self)              # Faz 80: Trafik > Büyüme Deneyleri
        self.hub = AgentHub(self)               # sunucu: ajan çağrı merkezi (Faz 44)
        self.updates = Updates(self)            # sunucu: masaüstü güncelleme paketi (Faz 46)
        self.hosting = Hosting(self)            # Faz 83: cPanel/WHM/Plesk/DirectAdmin (salt-okunur)
        self.setup = Setup(self)                # Faz 83: Kurulum sayfası (klasörden proje + durum)
        self.setup_assistant = SetupAssistant(self)  # yapay zekâ ile kurulum (plan dosyası; API'ye erişmez)
        self.terminal = TerminalService(self)   # masaüstü: Terminal oturumları (ConPTY; çekirdekle birlikte ölür)
        self.updates_public = PublicUpdates(self)  # masaüstü: herkese açık güncelleme sunucusuna yayın (Faz 83)
        self.agent_executor = AgentExecutor(self)  # masaüstü: sunucudan gelen ajan çağrılarını yürütür
        self.agent_client = AgentClient(self)
        self.request_exit: Callable[[int], None] = lambda code: None
        self.started = False

    # --- kurulum -------------------------------------------------------------------------------
    def init_storage(self) -> list[str]:
        self.paths.ensure()
        with init_lock(self.paths):
            self.db.init()
            applied = migrate(self.db, self.paths.backups)
            self.settings.apply_timezone()
            self._register_jobs()
            self.strategies.ensure_builtins()
        return applied

    def _register_jobs(self) -> None:
        if self.registry.has("system.ping"):
            return
        for spec in (
            JobSpec("system.ping", "Sistem testi", _ping_job, manual=True, max_attempts=2),
            JobSpec("legacy.gsc_snapshot", "Eski GSC verisinin salt-okunur kopyası", snapshot_job,
                    resource="legacy-gsc", manual=True, agent_capability="legacy-gsc"),
            JobSpec("backup.create", "Veritabanı yedeği", backup_job, resource="backup", manual=True),
            JobSpec("backup.verify", "Yedek geri yükleme denemesi", backup_verify_job, resource="backup", manual=True,
                    max_attempts=1),
            JobSpec("discovery.scan", "Proje keşfi (repolar + GSC mülkleri)", discovery_job,
                    resource="discovery", manual=True, max_attempts=1),
            JobSpec("rules.selftest", "Kural testleri (motor sürümü değişince)", _rules_selftest_job,
                    resource="rules", manual=True, max_attempts=1),
            # Tarayıcı (Faz 4): tam taramalar aynı anda tek (resource=crawl); sunucu bütçesi koşu içinde paylaşılır.
            JobSpec("crawl.nightly", "Gece taraması (tüm projeler)", nightly_job, requires_network=True,
                    resource="crawl", manual=True, max_attempts=1, idempotent=False),
            JobSpec("crawl.project", "Proje taraması", project_job, requires_network=True, resource="crawl",
                    manual=True, max_attempts=1, idempotent=False),
            JobSpec("crawl.pages", "Sayfa kontrolü", pages_job, requires_network=True, resource="crawl",
                    manual=True, max_attempts=2),
            JobSpec("crawl.sitemaps", "Sitemap'leri yeniden oku (robots.txt + sitemap)", sitemaps_job,
                    requires_network=True, resource="crawl", manual=True, max_attempts=1),
            JobSpec("monitor.uptime", "Erişilebilirlik kontrolü", uptime_job, requires_network=True,
                    resource="uptime", manual=True, max_attempts=1),
            JobSpec("monitor.tls", "SSL sertifikası kontrolü", tls_job, requires_network=True, resource="tls",
                    manual=True, max_attempts=2),
            # Bulgu Motoru (Faz 5): ağ kullanmaz, crawler'ın topladığı veriyi değerlendirir.
            JobSpec("findings.scan", "Bulgu taraması", findings_scan_job, resource="findings", manual=True,
                    max_attempts=2),
            # Doğrulama Motoru (Faz 7): kendi takvimini (run_after ile tekrar enqueue) yönetir; iş kuyruğunun
            # kendi tekrar deneme mekanizması (üstel backoff) kullanılmaz, max_attempts=1.
            JobSpec("task.verify", "Görev doğrulama (canlı kontrol)", verify_job, requires_network=True,
                    manual=True, max_attempts=1),
            # Search Console (Faz 8; Faz 19'dan beri PCC içinde Google'a giriş yapıldıysa gerçek API).
            JobSpec("gsc.sync", "Search Console senkronizasyonu", gsc_sync_job, requires_network=True,
                    resource="gsc", manual=True, max_attempts=1),
            # Faz 26: tüm GSC-bağlı projelerde günlük senkron + tüm projelerde sitemap sağlık kontrolü.
            # Günlük salt-okunur işler geçici hatada (ağ, Google 5xx, tüm projelerde hata) 10 ve 20 dakika sonra
            # yeniden dener; dizine ekleme gönderimi ve URL Denetimi (günlük hak harcayan işler) tek denemede kalır.
            JobSpec("gsc.sync_all", "Search Console senkronizasyonu (tüm projeler)", gsc_sync_all_job,
                    requires_network=True, resource="gsc", manual=True, max_attempts=3, retry_base_s=600),
            # Faz 29 (Trafik): saatlik "yeni gün geldi mi?" kontrolü ve günlük URL Denetimi. Denetim, elle başlatılan
            # gsc.inspect ile aynı kaynağı kullanır: ikisi aynı anda çalışıp mülkün günlük kotasını bölüşmez.
            JobSpec("gsc.refresh", "Arama motorlarına yeni günün verisi geldi mi", gsc_refresh_job,
                    requires_network=True, resource="gsc-refresh", manual=True, max_attempts=1),
            JobSpec("gsc.inspect_all", "URL Denetimi (tüm projeler, günlük)", gsc_inspect_all_job,
                    requires_network=True, resource="gsc-inspect", manual=True, max_attempts=1),
            # İndeksleme (Faz 19): gerçek Google/Bing/Yandex çağrıları. Gönderim yalnız onaylı partiyle başlar;
            # yarıda kalırsa kendiliğinden yeniden denenmez (idempotent değil — aynı adres iki kez istenmesin).
            JobSpec("gsc.inspect", "URL Denetimi (Search Console)", indexing_inspect_job, requires_network=True,
                    resource="gsc-inspect", manual=True, max_attempts=1),
            JobSpec("indexing.engine_sync", "Arama motoru eşitlemesi (sitemap, dizin, kota)",
                    indexing_engine_sync_job, requires_network=True, resource="indexing-sync", manual=True,
                    max_attempts=3, retry_base_s=600),
            JobSpec("indexing.send", "Dizine ekleme gönderimi (onaylı parti)", indexing_send_job,
                    requires_network=True, resource="indexing-send", manual=False, max_attempts=1,
                    idempotent=False, agent_needs=_google_batch_needs),
            # Faz 26: gsc-panel'in günlük otomatik akışının karşılığı — `indexing.auto_approve` açıkken
            # partiler onay beklemeden gönderilir (bkz. indexing.service.auto_index_job).
            JobSpec("indexing.auto_index", "Dizine ekleme (otomatik, tüm projeler)", indexing_auto_index_job,
                    requires_network=True, resource="indexing-send", manual=True, max_attempts=1,
                    idempotent=False),
            JobSpec("indexing.sitemap_submit", "Sitemap gönderimi (Google/Bing/Yandex)", sitemap_submit_job,
                    requires_network=True, resource="indexing-sitemap", manual=False, max_attempts=1,
                    idempotent=False),
            # Faz 34: Search Console "Sayfa dizine ekleme" raporunu PCC kendisi okur (gsc-panel'in eski Chrome
            # okuyucusunun yerini alır). Yalnız sayfa okur, değiştirmez; aynı Chrome profilini kullandığından
            # gönderimle aynı kaynağı paylaşır.
            # Yalnız okuma (dizine ekleme hakkı harcamaz): Chrome geçici olarak açılamazsa 15 dk sonra bir kez daha.
            JobSpec("indexing.google_report", "Search Console raporu okuma (Google)", indexing_google_report_job,
                    requires_network=True, resource="indexing-send", manual=True, max_attempts=2,
                    retry_base_s=900, agent_needs=_chrome_needs),
            # Faz 63: Google günlük dizine ekleme — zamanlayıcı sık çağırır, kendi iç mantığı (bkz.
            # indexing.service.google_daily_tick) hak doluysa/bekleme sürüyorsa hiçbir şey yapmadan biter; gerçek
            # gönderim onayladığı "indexing.send" işine devam eder (Chrome/ajan yönlendirmesi orada).
            JobSpec("indexing.google_quota_tick", "Google günlük dizine ekleme", indexing_google_quota_tick_job,
                    requires_network=False, resource="indexing-sync", manual=True, max_attempts=1),
            # Faz 35: onaylanan "Düzeltmeyi uygula" isteği — Chrome ile düğmeye TEK KEZ tıklar. Aynı Chrome
            # kaynağını paylaştığı için okuma/gönderimle aynı "indexing-send" kaynağını kullanır.
            JobSpec("indexing.validate_fix", "Search Console: Düzeltmeyi doğrula", gsc_validate_fix_job,
                    requires_network=True, resource="indexing-send", manual=False, max_attempts=1,
                    idempotent=False, agent_needs=_chrome_needs),
            # Görsel Merkezi (Faz 10): yalnızca izlenen projenin kendi herkese açık görsellerine salt-okunur
            # erişim (Faz 4'ün nezaket/bütçe altyapısıyla); taramadan ayrı iş, aynı sunucu bütçesi.
            JobSpec("images.fetch", "Görsel indirme (ölçü/biçim/küçük önizleme)", images_fetch_job,
                    requires_network=True, resource="images", manual=True, max_attempts=2),
            # Performans (Faz 11): bu sürümde gerçek PSI/CrUX çağrısı kapalı (bkz. pcc.performance.client).
            JobSpec("performance.measure", "Performans ölçümü (PSI/CrUX)", performance_measure_job,
                    requires_network=True, resource="performance", manual=True, max_attempts=1),
            # UI Testleri (Faz 11): bu sürümde gerçek Playwright/Edge çalıştırması kapalı (bkz. pcc.uitest.runner).
            JobSpec("uitest.run", "UI testleri (cihaz × tema)", uitest_run_job,
                    requires_network=True, resource="uitest", manual=True, max_attempts=1,
                    agent_needs=_uitest_needs),
            # Faz 28: UI kapsamı — "Kapsamı çıkar" (öncelikli küme) ve gece penceresinde kalan tüm sayfaların
            # dönüşümlü sırayla tek tek test edilmesi (bkz. pcc.uitest.coverage).
            JobSpec("uitest.coverage", "UI kapsamını çıkar (öncelikli sayfalar)", uitest_coverage_job,
                    requires_network=True, resource="uitest", manual=True, max_attempts=1,
                    agent_needs=_uitest_needs),
            JobSpec("uitest.coverage.night", "UI kapsamı (gece, tüm projeler)", uitest_coverage_night_job,
                    requires_network=True, resource="uitest", manual=True, max_attempts=1, idempotent=False,
                    agent_needs=_uitest_needs),
            # Security (Faz 12): yalnızca pasif problar (başlık/çerez/CORS/TLS/açıkta kalan dosya);
            # aktif saldırı/kaba kuvvet/yük testi yok. Repo taraması gerçek klon açılana kadar
            # 'kontrol edilmedi' döner (bkz. pcc.claude.clone.REAL_CLONING_ENABLED).
            JobSpec("security.scan", "Güvenlik taraması (pasif)", security_scan_job,
                    requires_network=True, resource="security", manual=True, max_attempts=2),
            # GEO (Faz 13): AI tarayıcı erişimi (robots + gerçek yanıt, yalnızca projenin kendi host'larına)
            # + llms.txt bilgi gösterimi + Q&A/yazar-tarih/varlık tutarlılığı (zaten taranmış veriden).
            # Cloudflare analitiği ve AI Görünürlüğü bu sürümde gerçek çağrı yapmaz (bkz. pcc.geo.*).
            JobSpec("geo.scan", "GEO taraması (AI tarayıcı erişimi, pasif)", geo_scan_job,
                    requires_network=True, resource="geo", manual=True, max_attempts=2),
            # Bildirimler (Faz 17): günlük özet ağ kullanmaz, yalnızca mevcut DB verisini özetler.
            # Telegram bu sürümde gerçek gönderim yapmaz (bkz. pcc.telegram.REAL_TELEGRAM_ENABLED).
            JobSpec("notifications.daily_summary", "Günlük özet", daily_summary_job,
                    resource="notifications", manual=True, max_attempts=1),
            # Kontrol Takvimi: proje klasörlerindeki .claude/takvim.json dosyalarını okur (yazmaz), hatırlatır.
            JobSpec("calendar.scan", "Kontrol takvimi taraması", agenda_scan_job, resource="calendar", manual=True,
                    max_attempts=1),
            # Blog Merkezi: proje klasörlerindeki yazı dosyalarını okur (ağ yok, canlı kontrol kuyruğa alınmaz);
            # taslak/yayında sayıları açılışta ve saatte bir güncellenir.
            JobSpec("blog.scan_all", "Blog Merkezi kaynak taraması (tüm projeler)", blog_scan_all_job,
                    resource="blog", manual=True, max_attempts=1),
            # Gecikmiş tam tarama uyarısı: yalnız bildirim üretir, tarama başlatmaz (bkz. pcc.crawl.overdue).
            JobSpec("crawl.overdue_check", "Gecikmiş tarama kontrolü", crawl_overdue_job, resource="calendar",
                    manual=True, max_attempts=1),
            # Faz 64: görsel (günlük) ve GEO/güvenlik (haftalık) güncelliği gece taramasına bağlı kalmaz; bu iş
            # yalnız kuyruğa alır, tam tarama başlatmaz (bkz. pcc.crawl.jobs.catchup_job).
            JobSpec("crawl.catchup", "Görsel, GEO ve güvenlik verisini güncel tutma", crawl_catchup_job,
                    resource="calendar", manual=True, max_attempts=1),
            # Uygulama Mağazası İzleme (Faz 47): halka açık Play/App Store uçları, kimlik gerekmez. payload'da
            # listing_id verilirse tek kayıt, verilmezse tüm etkin kayıtlar (günlük) kontrol edilir.
            JobSpec("appstore.check", "Uygulama mağazası kontrolü", appstore_check_job, requires_network=True,
                    resource="appstore", manual=True, max_attempts=3, retry_base_s=600),
            # Faz 48: bağlı App Store Connect / Play Console hesaplarından resmi veri (yalnız okuma).
            JobSpec("appstore.sync", "Uygulama mağazası eşitlemesi (resmi hesap)", appstore_sync_job,
                    requires_network=True, resource="appstore.sync", manual=True, max_attempts=3, retry_base_s=600),
            # Faz 48b: Play Console'un inceleme/ret ve politika durumu — resmi API vermiyor; ortak Chrome profiliyle
            # yalnız okunur (tıklama/yazma yok). Search Console okuyucusuyla aynı Chrome'u kullandığından aynı
            # "indexing-send" kaynağını paylaşır; sunucuda "chrome-gsc" yetkili ajana gider.
            JobSpec("appstore.console", "Play Console okuma (inceleme ve politika durumu)", appstore_console_job,
                    requires_network=True, resource="indexing-send", manual=True, max_attempts=1,
                    agent_needs=_chrome_needs),
            # Faz 59: Gelen Mesajlar — bağlı sitelerin salt-okunur gelen kutusu adresine GET (anahtarlı).
            JobSpec("inbox.poll", "Gelen Mesajlar çekme", inbox_poll_job, requires_network=True, resource="inbox",
                    manual=True, max_attempts=1),
            # Faz 69: Gündem Radarı — haber kaynaklarına GET (robots.txt'e uyar), Claude puanlaması, sabah raporu.
            JobSpec("radar.fetch", "Gündem Radarı: kaynak okuma", radar_fetch_job, requires_network=True,
                    resource="radar", manual=True, max_attempts=1),
            JobSpec("radar.evaluate", "Gündem Radarı: Claude değerlendirmesi", radar_evaluate_job,
                    requires_network=True, resource="radar-eval", manual=True, max_attempts=1, idempotent=False,
                    agent_needs=_radar_eval_needs),
            JobSpec("radar.translate", "Gündem Radarı: başlık çevirisi (Qwen)", radar_translate_job,
                    resource="radar-translate", manual=True, max_attempts=1, agent_needs=_radar_translate_needs),
            JobSpec("radar.digest", "Gündem Radarı: günlük rapor", radar_digest_job, resource="radar", manual=True,
                    max_attempts=1),
            # Faz 80: Büyüme Deneyleri — canlı tespiti, ölçüm/karar, zararlıda geri alma, otomatik pilot.
            # Faz 98: Kontrol Takvimi — zamanı gelen Claude görevlerini her gün kendiliğinden başlatır (açıksa). İş
            # yalnız Claude oturumlarını kuyruğa koyar; oturumlar `claude.calendar_run` işleriyle sırayla açılır.
            JobSpec("calendar.auto_run", "Kontrol Takvimi: otomatik görevler", calendar_auto_job, resource="calendar",
                    manual=True, max_attempts=1, idempotent=False),
            JobSpec("growth.cycle", "Büyüme Deneyleri: günlük tur", growth_cycle_job, resource="growth", manual=True,
                    max_attempts=1, idempotent=False),
        ):
            self.registry.register(spec)
        if shutil.which("git"):
            # Git izleme: masaüstünde kullanıcının GitHub kimlik bilgileriyle, sunucuda salt-okunur GitHub
            # belirteciyle (Faz 43, crawl/github.py; imajda git kurulu).
            self.registry.register(JobSpec("git.watch", "Git izleme (push = deploy)", watch_job,
                                           requires_network=True, resource="git", manual=True, max_attempts=1))
        if self.cfg.server or shutil.which("claude"):
            # Faz 36: "Sorunu çöz" ile başlatılan Claude düzeltmesi — masaüstünde Claude CLI kuruluysa; sunucuda
            # (Faz 44) işi başlatan kişinin Claude CLI'li ve proje klasörü tanıtılmış ajanında.
            self.registry.register(JobSpec("claude.fix_run", "Claude ile düzeltme", fix_run_job,
                                           requires_network=True, resource="claude-run:{project_id}",
                                           max_attempts=1, idempotent=False, agent_needs=fix_needs))
            # Faz 51b: Kontrol Takvimi'nin Claude oturumları. Ortak kaynak: "Zamanı gelen tüm görevleri yap"
            # projeleri sırayla, aynı anda tek pencere açarak yapar (dört işçinin hepsi pencerelerle dolmaz).
            self.registry.register(JobSpec("claude.calendar_run", "Claude ile takvim görevi", fix_run_job,
                                           requires_network=True, resource="claude-calendar",
                                           max_attempts=1, idempotent=False, agent_needs=fix_needs))
            # Faz 64: Kontrol Kuyruğu'nda "Claude'a incelet" — salt-okunur tarayıcı oturumu; takvim oturumlarıyla
            # aynı ortak kaynak (pencereler sırayla açılır).
            self.registry.register(JobSpec("claude.inspect_run", "Claude ile sayfa incelemesi", fix_run_job,
                                           requires_network=True, resource="claude-calendar",
                                           max_attempts=1, idempotent=False, agent_needs=fix_needs))
            # Faz 69: Gündem Radarı'nda "Makale yazdır" — taslak yazan Claude oturumu (commit/push yok).
            self.registry.register(JobSpec("claude.article_run", "Claude ile makale yazımı", fix_run_job,
                                           requires_network=True, resource="claude-calendar",
                                           max_attempts=1, idempotent=False, agent_needs=fix_needs))
            # Faz 80: Büyüme Deneyleri — tek blog yazısında deney değişikliği (commit/push yok).
            self.registry.register(JobSpec("claude.growth_run", "Claude ile büyüme deneyi", fix_run_job,
                                           requires_network=True, resource="claude-calendar",
                                           max_attempts=1, idempotent=False, agent_needs=fix_needs))

    def start_background(self) -> dict[str, int]:
        self.net.check()
        recovered = self.queue.recover(self.cfg.boot_id)
        self.scheduler.ensure_defaults()
        self.scheduler.schedule_startup_runs()
        self._ensure_rules_selftest()
        self._ensure_traffic_catchup()
        self.radar.ensure_presets()
        self.net.start()
        self.worker.start()
        self.scheduler.start()
        if not self.cfg.server:
            self.agent_client.start_if_configured()
        self.coolify.start()
        self.deploy_queue.resume()  # yeniden başlamadan önce yarıda kalan toplu push sırası
        self.started = True
        return recovered

    def _ensure_rules_selftest(self) -> None:
        """Kural motoru sürümü değiştiyse aktif kuralların testlerini bir kez yeniden çalıştırır."""
        from pcc.rules.model import ENGINE_VERSION

        last = self.db.scalar("SELECT value FROM app_meta WHERE key='rules_engine_version'")
        if last == ENGINE_VERSION:
            return
        self.queue.enqueue("rules.selftest", dedupe_key=f"rules.selftest:{ENGINE_VERSION}",
                           title_tr=f"Kural testleri (motor {ENGINE_VERSION})")
        with self.db.tx() as c:
            c.execute("INSERT INTO app_meta(key, value) VALUES ('rules_engine_version', ?)"
                      " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (ENGINE_VERSION,))

    def _ensure_traffic_catchup(self) -> None:
        """Faz 29'lu sürümün ilk açılışı: gsc-panel geçmişi PCC tablolarına aktarılsın (eski verinin yeni kopyası
        alınırken aktarım da yapılır), Google'ın uzun dönem geçmişi çekilsin ve Bing trafiği eşitlensin — Trafik
        sayfası ilk açılışta dolu gelsin. Bir kez çalışır (app_meta); açılıştan 90 sn sonra (ağ ve arayüz otursun,
        zamanlayıcının ilk planlarıyla aynı anda başlamasın).
        Faz 30: `TRAFFIC_CATCHUP` artınca bir kez daha çalışır — 2: arama görünümü düzeltmeli senkron ve gsc-panel
        kapandıktan sonraki son kopyanın düzeltilmiş aktarımla içeri alınması."""
        if self.db.scalar("SELECT value FROM app_meta WHERE key='gsc.traffic_catchup_version'") == TRAFFIC_CATCHUP:
            return
        later = in_seconds(90)
        if not self.cfg.server:
            self.queue.enqueue("legacy.gsc_snapshot", dedupe_key="schedule:legacy.gsc_snapshot", run_after=later,
                               title_tr="Eski GSC verisi: kopya ve Trafik geçmişi aktarımı")
        self.queue.enqueue("gsc.sync_all", dedupe_key="schedule:gsc.sync_all", run_after=later,
                           title_tr="Search Console: tüm projeler senkronu (uzun dönem geçmişiyle)")
        self.queue.enqueue("indexing.engine_sync", dedupe_key="schedule:indexing.sync_engines_all", run_after=later,
                           title_tr="Arama motoru eşitlemesi (tüm projeler)")
        with self.db.tx() as c:
            c.execute("INSERT INTO app_meta(key, value) VALUES ('gsc.traffic_catchup', ?)"
                      " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (now_iso(),))
            c.execute("INSERT INTO app_meta(key, value) VALUES ('gsc.traffic_catchup_version', ?)"
                      " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (TRAFFIC_CATCHUP,))

    def stop_background(self) -> None:
        if not self.started:
            return
        self.terminal.shutdown()
        self.agent_client.stop()
        self.deploy_queue.stop()
        self.coolify.stop()
        self.scheduler.stop()
        self.worker.stop()
        self.net.stop()
        try:
            self.db.checkpoint()
        except Exception:
            log.exception("WAL checkpoint başarısız")
        self.started = False

    def _on_network_change(self, online: bool) -> None:
        self.bus.publish("network.changed", {"online": online})
        if online:
            self.queue.wake_event.set()
