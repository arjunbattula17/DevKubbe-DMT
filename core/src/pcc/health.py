# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Açılış ve sürekli sağlık kontrolü.

Kural: henüz yapılmamış ya da yapılandırılmamış motorlar ASLA "sağlıklı" gösterilmez;
'pending_phase' (Faz X'te gelecek) ya da 'not_configured' olarak raporlanır.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from pcc.i18n import tr_dec, tr_int
from pcc.timeutil import TR_TZ, iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

_ORDER = {"ok": 0, "pending_phase": 0, "not_configured": 0, "warning": 1, "error": 2}


def _indexing_checks(svc: Services) -> list[dict[str, Any]]:
    """Faz 19: Search Console ve indeksleme gerçek bağlantılı; bağlantı yoksa 'yapılandırılmadı' (asla yeşil değil)."""
    ix = svc.indexing
    out = []
    if ix.google.connected():
        email = ix.google.status().get("email") or "?"
        out.append(_check("gsc", "Search Console bağlantısı (DevKubbe)", "ok", f"Google hesabı bağlı ({email})"))
    else:
        detail = ("Google hesabı bağlı değil (İndeksleme → Bağlantılar)" if ix.google.client_configured()
                  else "Google OAuth istemcisi girilmedi (İndeksleme → Bağlantılar)")
        out.append(_check("gsc", "Search Console bağlantısı (DevKubbe)", "not_configured", detail))
    parts = []
    bing = len(ix.bing_labels())
    if bing:
        parts.append(f"Bing: {bing} anahtar")
    if ix.yandex_meta() is not None:
        parts.append("Yandex: belirteç var (gerçek API ile denenmedi)")
    if ix.google.connected():
        parts.append("Google URL Denetimi hazır")
    out.append(_check("indexing", "Sitemap / İndeksleme (Google, Bing, Yandex)", "ok" if parts else "not_configured",
                      " · ".join(parts) if parts else "Hiçbir arama motoru bağlantısı yok (İndeksleme → Bağlantılar)"))
    return out


def _real_connection_checks() -> list[dict[str, Any]]:
    """Faz 11/14 kodlandı; gerçek dış bağlantıları kasıtlı olarak kapalı (REAL_X_ENABLED=False).

    Bu nedenle 'pending_phase' (henüz yapılmamış) DEĞİL — motor var, gerçek bağlantı
    ayrı kullanıcı onayı bekliyor. 'not_configured' olarak raporlanır, asla yeşil gösterilmez.
    """
    from pcc.claude.clone import REAL_CLONING_ENABLED
    from pcc.performance.client import REAL_PSI_ENABLED

    engines = [
        ("pagespeed", "PageSpeed / CrUX", REAL_PSI_ENABLED),
        ("claude", "Claude görev yürütücüsü (klonlama)", REAL_CLONING_ENABLED),
    ]
    out = []
    for key, label, enabled in engines:
        if enabled:
            out.append(_check(key, label, "ok", "Gerçek bağlantı açık"))
        else:
            out.append(_check(key, label, "not_configured",
                               "Kodlandı; gerçek dış bağlantı bu sürümde kapalı"))
    return out


def engine_flags() -> dict[str, bool]:
    """Dış bağlantısı kasıtlı kapalı motorların durumu. Arayüz kapalı motorun düğmesini devre dışı gösterir;
    böylece bilinen hatayla biten deneme kaydı üretilmez."""
    from pcc.claude.clone import REAL_CLONING_ENABLED
    from pcc.geo.aivisibility import REAL_AI_VISIBILITY_ENABLED
    from pcc.geo.botlogs import REAL_CLOUDFLARE_LOGS_ENABLED
    from pcc.indexnow.client import REAL_INDEXNOW_ENABLED
    from pcc.performance.client import REAL_PSI_ENABLED
    from pcc.reports.pdf import REAL_PDF_RENDER_ENABLED
    from pcc.secaudit.repoaudit import REAL_DEPENDENCY_AUDIT_ENABLED
    from pcc.telegram import REAL_TELEGRAM_ENABLED
    from pcc.uitest.runner import real_ui_test_enabled

    return {
        "pagespeed": REAL_PSI_ENABLED, "uitest": real_ui_test_enabled(), "pdf": REAL_PDF_RENDER_ENABLED,
        "ai_visibility": REAL_AI_VISIBILITY_ENABLED, "cloudflare_logs": REAL_CLOUDFLARE_LOGS_ENABLED,
        "indexnow": REAL_INDEXNOW_ENABLED, "cloning": REAL_CLONING_ENABLED,
        "dependency_audit": REAL_DEPENDENCY_AUDIT_ENABLED, "telegram": REAL_TELEGRAM_ENABLED,
    }


def _ago(when: datetime) -> str:
    """Geçen süre arayüzdeki gibi: 'az önce', '12 dk önce', '3 saat önce', '2 gün önce' ("0 saat önce" yazılmaz)."""
    sec = max(0, int((utcnow() - when).total_seconds()))
    if sec < 60:
        return "az önce"
    if sec < 3600:
        return f"{sec // 60} dk önce"
    if sec < 86400:
        return f"{sec // 3600} saat önce"
    return f"{sec // 86400} gün önce"


def _check(key: str, label: str, status: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "label_tr": label, "status": status, "detail_tr": detail, **extra}


def _rules_check(svc: Services) -> dict[str, Any]:
    from pcc.rules.model import ENGINE_VERSION
    from pcc.rules.selftest import suite_result

    suite = suite_result()
    rel = svc.db.one(
        "SELECT coalesce(sum(reliability = 'reliable'), 0) AS ok, coalesce(sum(reliability = 'unreliable'), 0) AS bad,"
        " coalesce(sum(reliability = 'untested'), 0) AS na FROM (SELECT DISTINCT rv.id, rv.reliability"
        " FROM strategy_versions sv JOIN strategy_rules sr ON sr.strategy_version_id = sv.id"
        " JOIN rule_versions rv ON rv.id = sr.rule_version_id WHERE sv.status = 'active')") or {}
    detail = f"Motor {ENGINE_VERSION} · örnek testleri {suite['passed']}/{suite['total']}"
    if any(rel.get(k) for k in ("ok", "bad", "na")):
        detail += (f" · aktif kurallar: {rel['ok']} güvenilir, {rel['bad']} güvenilmez,"
                   f" {rel['na']} doğrulanamadı")
    else:
        detail += " · aktif strateji yok"
    status = "error" if suite["failed"] else ("warning" if rel.get("bad") else "ok")
    return _check("rules", "Kural motoru", status, detail, suite_failed=suite["failed"])


_RUN_LABEL = {"completed": "tamamlandı", "partial": "pencere bitti (kaldığı yerden devam edecek)",
              "stopped": "sunucuyu korumak için durdu", "failed": "hatayla bitti", "cancelled": "iptal edildi"}
_RUN_STATUS = {"failed": "error", "stopped": "warning"}


def _plans(svc: Services) -> dict[str, dict[str, Any]]:
    return {r["key"]: r for r in svc.db.query("SELECT key, title_tr, enabled FROM schedules")}


def _plan_off(check: dict[str, Any], plans: dict[str, dict[str, Any]], *keys: str) -> dict[str, Any]:
    """Kontrolü besleyen plan Arka Plan İşleri'nden kapatıldıysa sonuç yeşil gösterilmez: veri artık yenilenmez."""
    off = [plans[k]["title_tr"] for k in keys if k in plans and not plans[k]["enabled"]]
    if off:
        check["detail_tr"] += " · kapalı plan: " + ", ".join(off)
        if check["status"] in ("ok", "not_configured"):
            check["status"] = "warning"
    return check


def _crawler_check(svc: Services) -> dict[str, Any]:
    """Son tam tarama ile son sayfa kontrolü ayrı yazılır; tam tarama gecikmişse yeşil gösterilmez."""
    from pcc.crawl.overdue import crawl_freshness

    nxt = svc.db.scalar("SELECT next_run_at FROM schedules WHERE key='crawl.nightly' AND enabled=1")
    when = f"sonraki gece taraması {parse_iso(nxt).astimezone(TR_TZ):%d.%m %H:%M}" if nxt else "gece taraması kapalı"
    if svc.db.scalar("SELECT 1 FROM crawl_runs LIMIT 1") is None:
        return _check("crawler", "Tarayıcı", "not_configured", f"Henüz tarama yapılmadı · {when}")
    runs = [(svc.db.one(f"SELECT status, started_at, finished_at FROM crawl_runs WHERE {where}"  # noqa: S608
                        " ORDER BY id DESC LIMIT 1"), name)
            for where, name in (("kind IN ('nightly', 'full')", "tam tarama"), ("kind='pages'", "sayfa kontrolü"))]
    parts: list[str] = [] if runs[0][0] else ["henüz tam tarama yapılmadı"]
    status = "ok"
    for run, name in runs:
        if run is None:
            continue
        if run["status"] == "running":
            parts.append(f"{name} sürüyor ({_ago(parse_iso(run['started_at']))} başladı)")
            continue
        label = "" if run["status"] == "completed" else f": {_RUN_LABEL.get(run['status'], run['status'])}"
        parts.append(f"son {name} {_ago(parse_iso(run['finished_at'] or run['started_at']))}{label}")
        status = max(status, _RUN_STATUS.get(run["status"], "ok"), key=lambda s: _ORDER.get(s, 0))
    pages = int(svc.db.scalar("SELECT count(*) FROM pages") or 0)
    parts += [f"{tr_int(pages)} kayıtlı sayfa", when]
    fresh = crawl_freshness(svc.db)
    # Yalnız sayfa kontrolü yapılmış, hiç tam taranmamış kurulum "sağlıklı" sayılmaz (gecikme de değildir).
    if status == "ok" and (fresh["overdue"] or fresh["last_full_at"] is None):
        status = "warning"
    detail = " · ".join(parts)
    return _check("crawler", "Tarayıcı", status, detail[:1].upper() + detail[1:])


def _crawl_checks(svc: Services, plans: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Tarayıcı (son tam tarama, son sayfa kontrolü, sonraki gece taraması), site alarmları ve git izleme."""
    out = [_crawler_check(svc)]
    alerts = svc.db.query("SELECT severity, count(*) AS n FROM site_alerts WHERE resolved_at IS NULL GROUP BY 1")
    counts = {r["severity"]: r["n"] for r in alerts}
    checked = svc.db.scalar("SELECT 1 FROM uptime_checks LIMIT 1") or svc.db.scalar("SELECT 1 FROM crawl_runs LIMIT 1")
    if not checked:
        alarm = _check("site_alerts", "Site alarmları", "not_configured", "Henüz kontrol yapılmadı")
    elif counts:
        status = "error" if counts.get("critical") or counts.get("error") else "warning"
        parts = [f"{counts[k]} {v}" for k, v in (("critical", "kritik"), ("error", "hata"), ("warning", "uyarı"))
                 if counts.get(k)]
        alarm = _check("site_alerts", "Site alarmları", status, "Açık: " + ", ".join(parts))
    else:
        alarm = _check("site_alerts", "Site alarmları", "ok", "Açık site alarmı yok")
    out.append(_plan_off(alarm, plans, "monitor.uptime", "monitor.tls"))
    if svc.registry.has("git.watch"):
        mirrors = svc.db.query("SELECT last_error FROM repo_mirrors")
        if not mirrors:
            git = _check("git_watch", "Git izleme", "not_configured", "İlk kontrol bekleniyor")
        else:
            errs = [m["last_error"] for m in mirrors if m["last_error"]]
            git = _check("git_watch", "Git izleme", "warning" if errs else "ok",
                         f"{len(mirrors) - len(errs)}/{len(mirrors)} depo izleniyor"
                         + (f" · {errs[0]}" if errs else ""))
        out.append(_plan_off(git, plans, "git.watch"))
    return out


def _jobs_check(svc: Services) -> dict[str, Any]:
    """Son 24 saatte biten işler: başarısız iş varsa yeşil gösterilmez; hiç iş bitmediyse ölçülmedi sayılır."""
    since = iso(utcnow() - timedelta(hours=24))
    rows = svc.db.query("SELECT status, count(*) AS n FROM jobs WHERE finished_at >= ? GROUP BY status", (since,))
    counts = {r["status"]: int(r["n"]) for r in rows}
    failed = counts.get("failed", 0)
    done = counts.get("completed", 0)
    label = "Arka plan işleri (son 24 saat)"
    if failed:
        titles = [r["title_tr"] for r in svc.db.query(
            "SELECT title_tr FROM jobs WHERE status='failed' AND finished_at >= ? GROUP BY title_tr"
            " ORDER BY max(id) DESC LIMIT 3", (since,))]
        return _check("jobs_recent", label, "warning",
                      f"{tr_int(failed)} iş başarısız ({', '.join(titles)}) · {tr_int(done)} iş tamamlandı",
                      failed=failed, completed=done)
    if not counts:
        return _check("jobs_recent", label, "not_configured", "Son 24 saatte biten iş yok", failed=0, completed=0)
    return _check("jobs_recent", label, "ok", f"Başarısız iş yok · {tr_int(done)} iş tamamlandı",
                  failed=0, completed=done)


def _coolify_check(svc: Services) -> dict[str, Any]:
    """Coolify sunucuları (Yayın Merkezi): son eşitleme hatası ya da uzun süredir eşitlenmeyen sunucu uyarıdır."""
    label = "Coolify (canlı sunucular)"
    servers = svc.db.query("SELECT name, enabled, last_ok_at, last_error FROM coolify_servers ORDER BY name")
    on = [s for s in servers if s["enabled"]]
    if not servers:
        return _check("coolify", label, "not_configured", "Coolify sunucusu eklenmedi (Commit & Push & Deploy)")
    if not on:
        return _check("coolify", label, "not_configured", f"{len(servers)} sunucunun hepsi kapalı")
    errors = [s for s in on if s["last_error"]]
    if errors:
        first = errors[0]
        return _check("coolify", label, "warning",
                      f"{len(errors)}/{len(on)} sunucuya erişilemiyor · {first['name']}: {first['last_error'][:160]}")
    synced = [parse_iso(s["last_ok_at"]) for s in on if s["last_ok_at"]]
    if not synced:
        return _check("coolify", label, "not_configured", "İlk eşitleme bekleniyor")
    # Eşitleme 2 dakikada bir; ekip sunucusuna bağlı masaüstünde Coolify'ı sunucu izler (zamanlayıcı duraklar).
    paused = svc.scheduler.paused()
    stale = len(synced) < len(on) or (not paused and utcnow() - min(synced) > timedelta(hours=1))
    detail = f"{len(on)} sunucu · son eşitleme {_ago(max(synced))}"
    if paused:
        detail += " · ekip sunucusu izliyor"
    return _check("coolify", label, "warning" if stale else "ok",
                  detail + (" · bir sunucu uzun süredir eşitlenmedi" if stale else ""))


def _github_check(svc: Services) -> dict[str, Any]:
    from pcc.crawl import github

    label = "GitHub okuma belirteci"
    cred = next((c for c in svc.credentials.list() if c["label"] == github.LABEL), None)
    if cred is None:
        detail = "Belirteç girilmedi; push yapan hesap doğrulanamaz"
        return _check("github", label, "not_configured", detail + (" ve depolar okunamaz" if svc.cfg.server else ""))
    if not cred["usable"]:
        return _check("github", label, "warning", "Belirteç bu bilgisayarda çözülemiyor; yeniden girilmeli")
    used = cred.get("last_used_at")
    if not used:  # kural 6: hiç kullanılmamış belirteç doğrulanmadı, "sağlıklı" gösterilmez
        return _check("github", label, "warning", "Kayıtlı · henüz kullanılmadı (çalıştığı doğrulanmadı)")
    return _check("github", label, "ok", f"Kayıtlı · son kullanım {_ago(parse_iso(used))}")


def _gsc_reader_check(svc: Services, plans: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Faz 34: Search Console 'Sayfa dizine ekleme' raporu her sabah Chrome ile okunur (indexing.google_report)."""
    label = "Search Console okuyucusu (Chrome)"
    last = svc.db.scalar("SELECT max(read_at) FROM gsc_index_reasons")
    job = svc.db.one("SELECT j.status, j.error FROM schedules s JOIN jobs j ON j.id = s.last_job_id"
                     " WHERE s.key='indexing.google_report'")
    if last is None:
        check = _check("gsc_reader", label, "not_configured", "Henüz rapor okunmadı")
    else:
        fresh = utcnow() - parse_iso(last) < timedelta(hours=48)
        check = _check("gsc_reader", label, "ok" if fresh else "warning", f"Son okuma {_ago(parse_iso(last))}")
    plan = plans.get("indexing.google_report")
    if plan is not None and not plan["enabled"]:
        # Ayardan yönetilen plan (indexing.google_report_enabled) kullanıcı tercihidir: uyarı değil, yeşil de değil.
        check["status"] = "not_configured"
        check["detail_tr"] += " · günlük okuma ayarlardan kapalı"
    elif job and job["status"] == "failed":
        check["status"] = "warning"
        check["detail_tr"] += f" · son deneme başarısız: {(job['error'] or '')[:160]}"
    return check


def _agent_link_check(svc: Services) -> dict[str, Any] | None:
    """Masaüstü ekip sunucusuna yerel ajan olarak bağlıysa bağlantının durumu; bağlı değilse kontrol yoktur."""
    client = svc.agent_client
    if svc.cfg.server or not client.configured():
        return None
    st = client.state
    label = "Ekip sunucusu bağlantısı (yerel ajan)"
    url = client.server_url()
    if st.get("last_error"):
        return _check("agent_link", label, "warning", f"{url} · {st['last_error']}")
    if st.get("outdated"):
        return _check("agent_link", label, "warning", f"{url} · sunucu bu sürümü eski buluyor; uygulama güncellenmeli")
    beat = st.get("last_heartbeat")
    if not st.get("running") or not beat:
        return _check("agent_link", label, "not_configured", f"{url} · bağlantı bekleniyor")
    return _check("agent_link", label, "ok", f"{url} · son yanıt {_ago(parse_iso(beat))}")


class Health:
    def __init__(self, svc: Services) -> None:
        self.svc = svc
        self._claude_cache: tuple[float, str | None] = (0.0, None)

    def claude_version(self) -> str | None:
        ts, value = self._claude_cache
        if time.monotonic() - ts < 3600 and ts:
            return value
        exe = shutil.which("claude")
        value = None
        if exe:
            try:
                out = subprocess.run([exe, "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                                     timeout=20, check=False,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if out.returncode == 0:
                    value = out.stdout.decode("utf-8", errors="replace").strip().splitlines()[0]
            except (OSError, subprocess.TimeoutExpired):
                value = None
        self._claude_cache = (time.monotonic(), value)
        return value

    def report(self) -> dict[str, Any]:
        svc = self.svc
        checks: list[dict[str, Any]] = []

        try:
            ok = svc.db.scalar("PRAGMA quick_check(1)") == "ok"
            from pcc.db.migrate import current_version

            checks.append(_check("database", "Veritabanı", "ok" if ok else "error",
                                 f"Şema sürümü {current_version(svc.db)}" if ok else "Bütünlük kontrolü başarısız"))
        except Exception as exc:
            checks.append(_check("database", "Veritabanı", "error", f"Açılamadı: {exc}"))

        usage = shutil.disk_usage(svc.paths.root)
        free_gb = usage.free / 1024**3
        disk_status = "error" if free_gb < 2 else ("warning" if free_gb < 10 else "ok")
        checks.append(_check("storage", "Depolama", disk_status, f"{tr_dec(free_gb)} GB boş",
                             free_gb=round(free_gb, 1)))

        try:
            probe = svc.paths.data / ".yazma-testi"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            checks.append(_check("data_dir", "Veri klasörü", "ok", str(svc.paths.root)))
        except OSError as exc:
            checks.append(_check("data_dir", "Veri klasörü", "error", f"Yazılamıyor: {exc}"))

        now = time.time()
        w_age = now - svc.worker.last_tick if svc.worker.last_tick else None
        checks.append(_check("worker", "Arka plan işçisi",
                             "ok" if w_age is not None and w_age < 15 else "error",
                             f"{len(svc.worker.running_ids)} iş çalışıyor" if w_age is not None and w_age < 15
                             else "İşçi yanıt vermiyor"))
        s_age = now - svc.scheduler.last_tick if svc.scheduler.last_tick else None
        plans = _plans(svc)
        from pcc.jobs.scheduler import SETTING_SCHEDULES

        # Ayarlardan yönetilen planlar (gece taraması, günlük özet, Play Console okuma) kullanıcı tercihidir ya da
        # varsayılan kapalıdır; "elle kapatıldı" uyarısı sayılmaz.
        manual_off = [p["title_tr"] for k, p in sorted(plans.items())
                      if not p["enabled"] and k not in SETTING_SCHEDULES]
        if s_age is None or s_age >= svc.scheduler.tick_seconds * 4:
            checks.append(_check("scheduler", "Zamanlayıcı", "error", "Zamanlayıcı yanıt vermiyor"))
        elif manual_off:
            checks.append(_check("scheduler", "Zamanlayıcı", "warning",
                                 f"Planlar izleniyor · {len(manual_off)} plan elle kapatıldı: {', '.join(manual_off)}"
                                 " (Arka Plan İşleri)"))
        else:
            checks.append(_check("scheduler", "Zamanlayıcı", "ok", "Planlar izleniyor"))
        checks.append(_jobs_check(svc))

        checks.append(_check("network", "İnternet bağlantısı", "ok" if svc.net.online else "warning",
                             "Çevrimiçi" if svc.net.online
                             else "Çevrimdışı — eski veriler gösteriliyor, ağ gerektiren işler bekliyor"))

        if svc.cfg.server:
            # Sunucuda Claude CLI ve yerel dosyalar yok: bu işler masaüstündeki yerel ajan üzerinden yürür.
            checks.append(_check("claude_cli", "Claude Code CLI", "not_configured",
                                 "Sunucuda çalışmaz; Claude işleri masaüstündeki yerel ajan üzerinden yürür"))
            agents = [a for a in svc.auth.list_agents() if not a["revoked_at"]]
            online = [a for a in agents if a["online"]]
            checks.append(_check("agents", "Yerel ajanlar", "ok" if online else "warning",
                                 f"{len(online)}/{len(agents)} ajan bağlı" if online else
                                 "Bağlı yerel ajan yok — yerel işler bekler"
                                 " (masaüstü uygulaması > Ayarlar > Yerel ajan)",
                                 online=len(online), total=len(agents)))
        else:
            claude = self.claude_version()
            checks.append(_check("claude_cli", "Claude Code CLI", "ok" if claude else "not_configured",
                                 claude or "Bulunamadı; bu sürümde yalnız görev paketi önizlemesi kullanıldığı için"
                                           " gerekli değil"))

        legacy = svc.legacy.status()
        latest = legacy["latest"]
        gsc_copy = None  # eski araç hiç kullanılmamışsa: olmayan bir şey için uyarı verilmez
        if not legacy["configured"]:
            pass
        elif not svc.cfg.server and not legacy["source_exists"]:
            gsc_copy = _check("legacy_gsc", "Eski GSC verisi", "warning", f"Kaynak bulunamadı: {legacy['source_path']}")
        elif latest is None:
            gsc_copy = _check("legacy_gsc", "Eski GSC verisi", "warning",
                              "Henüz kopya yok — yerel ajan bekleniyor" if svc.cfg.server
                              else "Henüz salt-okunur kopya alınmadı")
        else:
            age = utcnow() - parse_iso(latest["created_at"])
            fresh = age < timedelta(hours=int(svc.settings.get("legacy.snapshot_interval_hours")) + 2)
            gsc_copy = _check("legacy_gsc", "Eski GSC verisi", "ok" if fresh else "warning",
                              f"Son kopya {_ago(parse_iso(latest['created_at']))}"
                              f" · {tr_int(legacy['history_rows'])} geçmiş satırı")
        if gsc_copy is not None:
            checks.append(_plan_off(gsc_copy, plans, "legacy.gsc_snapshot"))

        last_backup = svc.db.one("SELECT ts FROM backups WHERE removed_at IS NULL ORDER BY id DESC LIMIT 1")
        if last_backup is None:
            # Yeni kurulum: ilk zamanlanmış yedeğin sırası gelmeden uyarı verilmez (yeşil de gösterilmez). Plan bir kez
            # çalıştığı hâlde yedek yoksa ya da sırası geçtiyse uyarıdır.
            first = svc.db.scalar("SELECT 1 FROM schedules WHERE key='backup.scheduled' AND enabled=1"
                                  " AND last_run_at IS NULL AND next_run_at > ?", (iso(utcnow()),))
            backup = (_check("backup", "Yedekleme", "not_configured", "İlk yedek açılıştan kısa süre sonra alınacak")
                      if first else _check("backup", "Yedekleme", "warning", "Henüz yedek alınmadı"))
        else:
            age = utcnow() - parse_iso(last_backup["ts"])
            backup = _check("backup", "Yedekleme", "ok" if age < timedelta(hours=48) else "warning",
                            f"Son yedek {_ago(parse_iso(last_backup['ts']))}")
        checks.append(_plan_off(backup, plans, "backup.scheduled"))

        # 2026-12-10: son geri yükleme denemesi. Hiç denenmediyse "sağlam" denmez (kural 6); sorunluysa hata.
        verified = svc.db.one("SELECT verified_at, verify_status, verify_detail_tr FROM backups"
                              " WHERE removed_at IS NULL AND verified_at IS NOT NULL ORDER BY verified_at DESC LIMIT 1")
        if last_backup is not None and verified is None:
            pending = _check("backup_verify", "Yedek doğrulaması", "not_configured",
                             "Henüz geri yükleme denemesi yapılmadı (haftalık iş açılıştan sonra çalışır)")
            checks.append(_plan_off(pending, plans, "backup.verify"))
        elif verified is not None:
            ok = verified["verify_status"] == "ok"
            last = _check("backup_verify", "Yedek doğrulaması", "ok" if ok else "error",
                          f"Son deneme {_ago(parse_iso(verified['verified_at']))}: "
                          f"{verified['verify_detail_tr'] or ''}")
            checks.append(_plan_off(last, plans, "backup.verify"))

        st = svc.db.one(
            "SELECT (SELECT count(*) FROM strategies WHERE archived_at IS NULL) AS total,"
            " (SELECT count(*) FROM strategy_versions WHERE status='active') AS active,"
            " (SELECT count(*) FROM strategy_versions WHERE status='draft') AS drafts") or {}
        checks.append(_check("strategies", "Strateji motoru", "ok",
                             f"{st.get('total', 0)} strateji · {st.get('active', 0)} aktif sürüm · "
                             f"{st.get('drafts', 0)} taslak"))

        checks.append(_rules_check(svc))
        checks.extend(_crawl_checks(svc, plans))

        chain = svc.audit.verify_chain()
        checks.append(_check("audit", "Denetim kaydı bütünlüğü", "ok" if chain["ok"] else "error",
                             f"{chain['checked']} kayıt doğrulandı" if chain["ok"]
                             else f"Zincir #{chain['broken_at']} kaydında kırık"))

        checks.extend(_indexing_checks(svc))
        checks.append(_gsc_reader_check(svc, plans))
        checks.append(_coolify_check(svc))
        checks.append(_github_check(svc))
        if (link := _agent_link_check(svc)) is not None:
            checks.append(link)
        checks.extend(_real_connection_checks())

        overall = max((c["status"] for c in checks), key=lambda s: _ORDER.get(s, 0))
        overall = {"pending_phase": "ok", "not_configured": "ok"}.get(overall, overall)
        return {"overall": overall, "checks": checks, "online": svc.net.online,
                "boot_id": svc.cfg.boot_id, "version": svc.cfg.version}
