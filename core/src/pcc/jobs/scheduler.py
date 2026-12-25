# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Zamanlayıcı: zamanı gelen planları kuyruğa iş olarak ekler.

- Uyku/uyanma algılama: duvar saati ile monoton saat arasındaki sapma büyükse uyanma kabul edilir.
- Kaçırılan çalıştırmalar birikmez: 'run_once' tek sefer çalıştırır, 'skip' atlar ve yeniden planlar.
- Planlar yalnızca PCC çalışırken işler; her planın son çalışma zamanı görünür tutulur.
"""

from __future__ import annotations

import json
import logging
import random
import threading
import time
from typing import TYPE_CHECKING, Any

from pcc.timeutil import in_seconds, iso, next_tr_time, now_iso, parse_iso, utcnow

if TYPE_CHECKING:
    from pcc.services import Services

log = logging.getLogger("pcc.jobs.scheduler")

# Ayarlardan yönetilen planlar: açık/kapalı durumu ayardan gelir (ensure_defaults her açılışta eşitler). Arka Plan
# İşleri'nden açılıp kapatılınca ayar da güncellenir; yoksa plan bir sonraki açılışta eski haline dönerdi.
SETTING_SCHEDULES: dict[str, str] = {
    "crawl.nightly": "crawl.enabled",
    "notifications.daily_summary": "notifications.daily_summary_enabled",
    "indexing.auto_index": "indexing.auto_approve",
    "indexing.google_report": "indexing.google_report_enabled",
    "radar.evaluate": "radar.enabled",
    "radar.digest": "radar.enabled",
    "calendar.auto_run": "calendar.auto_run",
    "appstore.console": "appstore.console_enabled",
}

# Bu ayarlardan biri değişince planlar yeniden eşitlenir (PATCH /api/settings → ensure_defaults): aralık, saat ve
# açık/kapalı durumu hemen uygulanır, bir sonraki açılış beklenmez.
SCHEDULE_SETTING_KEYS: frozenset[str] = frozenset({
    "legacy.snapshot_interval_hours", "backup.interval_hours", "crawl.enabled", "crawl.window_start",
    "crawl.uptime_minutes", "crawl.git_minutes", "notifications.daily_summary_enabled",
    "notifications.daily_summary_at", "indexing.auto_approve", "indexing.google_report_enabled",
    "appstore.console_enabled", "experimental.chrome_automation", "radar.enabled", "radar.fetch_minutes",
    "radar.evaluate_at", "radar.report_at", "calendar.auto_run", "calendar.auto_run_at",
})

# Program açılırken de çalışan planlar (ensure_defaults kayıtlı zamanı açılıştan bu kadar saniye sonraya çeker):
# Blog Merkezi sayıları uygulama açıldığında güncel olmalı, bir saat beklenmemeli.
RUN_AT_STARTUP: tuple[str, ...] = ("blog.scan_all",)
STARTUP_DELAY_S = 30


class Scheduler:
    def __init__(self, svc: Services, *, tick_seconds: float = 15.0) -> None:
        self.svc = svc
        self.tick_seconds = tick_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_tick: float = 0.0
        self.wakeups = 0

    # --- varsayılan planlar ------------------------------------------------------------------
    def ensure_defaults(self) -> None:
        settings = self.svc.settings
        defaults = [
            ("legacy.gsc_snapshot", "legacy.gsc_snapshot", "Eski GSC verisinin salt-okunur kopyası",
             int(settings.get("legacy.snapshot_interval_hours")) * 3600, 60),
            ("backup.scheduled", "backup.create", "Zamanlanmış veritabanı yedeği",
             int(settings.get("backup.interval_hours")) * 3600, 600),
            # 2026-12-10: haftada bir en yeni yedeğin açılıp bütünlük denetiminden geçtiği ölçülür (çalışan veritabanına
            # dokunmadan). İlk deneme açılıştan 30 dk sonra: yedek hiç denenmemiş kalmasın.
            ("backup.verify", "backup.verify", "Yedek geri yükleme denemesi (haftalık)", 7 * 86400, 1800),
            ("monitor.uptime", "monitor.uptime", "Sitelerin erişilebilirlik kontrolü",
             int(settings.get("crawl.uptime_minutes")) * 60, 90),
            ("monitor.tls", "monitor.tls", "SSL sertifikası kontrolü", 86400, 300),
            ("calendar.scan", "calendar.scan", "Kontrol takvimi taraması ve hatırlatmalar", 900, 20),
            ("blog.scan_all", "blog.scan_all", "Blog Merkezi taslak/yayında sayıları (tüm projeler)", 3600,
             STARTUP_DELAY_S),
            ("crawl.overdue_check", "crawl.overdue_check", "Gecikmiş tam tarama uyarısı", 6 * 3600, 90),
            # Gece taramasından bağımsız hafif işler: görsel indirme (günde bir, yalnız vadesi gelenler) ve haftalık
            # GEO/güvenlik taraması. Gece taraması kaçsa da bunlar eskimez; tam tarama gündüze ALINMAZ.
            ("crawl.catchup", "crawl.catchup", "Görsel, GEO ve güvenlik verisini güncel tutma", 6 * 3600, 600),
            # Faz 59 — Gelen Mesajlar: bağlı sitelerin iletişim/talep formu kayıtları (bağlı proje yoksa iş boş geçer).
            ("inbox.poll", "inbox.poll", "Gelen Mesajlar (sitelerin iletişim/talep formları)", 600, 75),
            # Faz 69 — Gündem Radarı: haber kaynakları (radar kapalıysa ya da açık proje yoksa iş boş geçer).
            ("radar.fetch", "radar.fetch", "Gündem Radarı (haber kaynakları)",
             int(settings.get("radar.fetch_minutes")) * 60, 180),
            # Faz 29 — gsc-panel zamanlayıcısının "yeni gün geldi mi?" adımı (motor başına, gelince 12 saat bekler).
            ("gsc.refresh", "gsc.refresh", "Arama motorlarına yeni günün verisi geldi mi", 3600, 300),
            # Faz 48 — inceleme sonucu (kabul/ret) gün içinde görünsün: yalnız durum bölümü, 2 saatte bir.
            ("appstore.status", "appstore.sync", "Uygulama inceleme/yayın durumu (resmi hesap)", 2 * 3600, 240),
            # Faz 63 — Google günlük dizine ekleme: 30 dakikada bir bakılır (bkz. indexing.service.google_daily_tick);
            # günlük hak doluysa, otomatik onay kapalıysa ya da son partinin bekleme süresi sürüyorsa hiçbir şey
            # yapmadan biter.
            ("indexing.google_quota_tick", "indexing.google_quota_tick", "Google günlük dizine ekleme (kontrol)",
             1800, 120),
        ]
        if self.svc.registry.has("git.watch"):
            defaults.append(("git.watch", "git.watch", "Git izleme (push = deploy)",
                             int(settings.get("crawl.git_minutes")) * 60, 120))
        now = now_iso()
        with self.svc.db.tx() as c:
            for key, kind, title, interval, first_delay in defaults:
                params = json.dumps({"kind": "scheduled"} if kind == "backup.create"
                                    else {"sections": ["status"]} if key == "appstore.status" else {})
                c.execute(
                    "INSERT INTO schedules(key, job_kind, title_tr, params_json, interval_s, jitter_s, misfire,"
                    " enabled, next_run_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'run_once', 1, ?, ?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET interval_s=excluded.interval_s, title_tr=excluded.title_tr,"
                    # Aralık kısaldıysa (ör. git izleme 30 → 5 dk) eski uzun bekleme sürmez: en geç yeni aralık sonra.
                    " next_run_at=CASE WHEN excluded.interval_s < schedules.interval_s"
                    " THEN min(schedules.next_run_at, ?) ELSE schedules.next_run_at END,"
                    " updated_at=excluded.updated_at",
                    (key, kind, title, params, interval, min(300, interval // 20), in_seconds(first_delay), now, now,
                     in_seconds(interval)),
                )
            # Gece taraması: her gün Türkiye saatiyle pencere başlangıcında (kaçırılırsa pencere içinde açılışta).
            self._upsert_daily(c, key="crawl.nightly", kind="crawl.nightly", title="Gece taraması (tüm projeler)",
                               at_tr=str(settings.get("crawl.window_start")),
                               enabled=bool(settings.get("crawl.enabled")), now=now)
            # Günlük özet: her gün Türkiye saatiyle ayarlanan saatte (bkz. notifications.daily_summary_at).
            self._upsert_daily(c, key="notifications.daily_summary", kind="notifications.daily_summary",
                               title="Günlük özet bildirimi", at_tr=str(settings.get("notifications.daily_summary_at")),
                               enabled=bool(settings.get("notifications.daily_summary_enabled")), now=now)
            # Faz 26 — gsc-panel'in yerini alan günlük akış: önce senkron (taze veri), sonra motor eşitlemesi,
            # sonra (açıksa) otomatik dizine ekleme. Üçü de Türkiye saatiyle, kota sıfırlanmasından (Pasifik
            # gece yarısı = en kötü durumda TR 10:00, yaz saatinde TR 09:00) güvenle sonraya denk gelecek saatte.
            self._upsert_daily(c, key="gsc.sync_all", kind="gsc.sync_all",
                               title="Search Console senkronizasyonu (tüm projeler)", at_tr="07:00",
                               enabled=True, now=now)
            self._upsert_daily(c, key="indexing.sync_engines_all", kind="indexing.engine_sync",
                               title="Arama motoru eşitlemesi (tüm projeler)", at_tr="07:30",
                               enabled=True, now=now)
            # Faz 34 — Search Console "Sayfa dizine ekleme" raporu (gsc-panel'in eski Chrome okuyucusunun yerini
            # alır). Faz 35'te kullanıcı kararıyla 07:00'ye alındı: nedenler ve örnek adresler de bu okumada
            # çıkarılır (bkz. indexing.service.read_google_reports).
            self._upsert_daily(c, key="indexing.google_report", kind="indexing.google_report",
                               title="Search Console raporu okuma (Google)", at_tr="07:00",
                               enabled=bool(settings.get("indexing.google_report_enabled"))
                               and bool(settings.get("experimental.chrome_automation")), now=now)
            self._upsert_daily(c, key="indexing.auto_index", kind="indexing.auto_index",
                               title="Dizine ekleme (otomatik, tüm projeler)", at_tr="11:00",
                               enabled=bool(settings.get("indexing.auto_approve")), now=now)
            # Faz 29 — günlük URL Denetimi (gsc-panel `denetim_gunluk_limit`); Google'ın mülk başına günlük kotası
            # Pasifik gece yarısı (TR 10:00/11:00) yenilenir. Sınır 0 ise iş kendini atlar (bkz. inspect_all_job).
            self._upsert_daily(c, key="gsc.inspect_all", kind="gsc.inspect_all",
                               title="URL Denetimi (tüm projeler, günlük)", at_tr="12:00", enabled=True, now=now)
            # Faz 47 — Uygulama Mağazası İzleme: tüm etkin kayıtların halka açık Play/App Store durumunu günde
            # bir kontrol eder (listing yoksa iş 0 kayıt dönüp biter, hata sayılmaz).
            self._upsert_daily(c, key="appstore.check", kind="appstore.check",
                               title="Uygulama mağazası kontrolü (tüm kayıtlar)", at_tr="08:00", enabled=True,
                               now=now)
            # Faz 48 — bağlı hesaplardan tam eşitleme (yorumlar, indirmeler, kararlılık, analitik). Apple'ın günlük
            # satış raporu Pasifik sabahı (TR ~15:00) hazır olur; dünün verisi bir sonraki sabah kesin gelir.
            self._upsert_daily(c, key="appstore.sync", kind="appstore.sync",
                               title="Uygulama mağazası eşitlemesi (resmi hesap, tam)", at_tr="08:30", enabled=True,
                               now=now)
            # Faz 48b — Play Console'un inceleme/ret ve politika durumu (Chrome ile salt-okunur). Search Console
            # okumasından (07:00) sonra; aynı Chrome kaynağını paylaştığından ikisi üst üste binmez.
            self._upsert_daily(c, key="appstore.console", kind="appstore.console",
                               title="Play Console okuma (inceleme ve politika durumu)", at_tr="08:15",
                               enabled=bool(settings.get("appstore.console_enabled"))
                               and bool(settings.get("experimental.chrome_automation")), now=now)
            # Faz 69 — Gündem Radarı: bekleyen konular günde bir kez toplu puanlanır (sabit istem yükü bir kez
            # ödenir), ardından sabah raporu bildirimi.
            self._upsert_daily(c, key="radar.evaluate", kind="radar.evaluate",
                               title="Gündem Radarı: Claude değerlendirmesi",
                               at_tr=str(settings.get("radar.evaluate_at")),
                               enabled=bool(settings.get("radar.enabled")), now=now)
            # Faz 80 — Büyüme Deneyleri: sabah Search Console senkronundan (07:00) sonra canlı tespiti, ölçüm ve
            # (açıksa) otomatik pilot. Deney ve açık otomatik pilot yoksa iş boş geçer.
            self._upsert_daily(c, key="growth.cycle", kind="growth.cycle", title="Büyüme Deneyleri: günlük tur",
                               at_tr="08:45", enabled=True, now=now)
            # Faz 98: Kontrol Takvimi — zamanı gelen Claude işlerini her gün kendiliğinden başlat (açıksa).
            self._upsert_daily(c, key="calendar.auto_run", kind="calendar.auto_run",
                               title="Kontrol Takvimi: zamanı gelen Claude görevleri (otomatik)",
                               at_tr=str(settings.get("calendar.auto_run_at")),
                               enabled=bool(settings.get("calendar.auto_run")), now=now)
            self._upsert_daily(c, key="radar.digest", kind="radar.digest", title="Gündem Radarı: günlük rapor",
                               at_tr=str(settings.get("radar.report_at")), enabled=bool(settings.get("radar.enabled")),
                               now=now)

    def schedule_startup_runs(self) -> None:
        """Açılışta çağrılır: RUN_AT_STARTUP planları kayıtlı zaman ne olursa olsun kısa süre sonra çalışır."""
        marks = ",".join("?" * len(RUN_AT_STARTUP))
        with self.svc.db.tx() as c:
            c.execute(f"UPDATE schedules SET next_run_at=? WHERE enabled=1 AND key IN ({marks})",  # noqa: S608
                      (in_seconds(STARTUP_DELAY_S), *RUN_AT_STARTUP))

    def _upsert_daily(self, c, *, key: str, kind: str, title: str, at_tr: str, enabled: bool, now: str) -> None:
        """Her gün Türkiye saatiyle `at_tr`'de çalışan plan (gece taraması/günlük özet/Faz 26 planları — hepsi
        aynı şekil). Saat değişmediyse planlanan zaman korunur: ayar kapalıyken pencere içinde açılan uygulama
        kaçırılan çalışmayı yine yapar (misfire=run_once)."""
        c.execute(
            "INSERT INTO schedules(key, job_kind, title_tr, params_json, interval_s, jitter_s, misfire, enabled,"
            " next_run_at, created_at, updated_at) VALUES (?, ?, ?, ?, 86400, 0, 'run_once', ?, ?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET params_json=excluded.params_json, title_tr=excluded.title_tr,"
            " enabled=excluded.enabled, updated_at=excluded.updated_at,"
            " next_run_at=CASE WHEN json_extract(schedules.params_json, '$.at_tr') ="
            " json_extract(excluded.params_json, '$.at_tr') THEN schedules.next_run_at"
            " ELSE excluded.next_run_at END",
            (key, kind, title, json.dumps({"at_tr": at_tr}), 1 if enabled else 0, iso(next_tr_time(at_tr)), now, now),
        )

    # --- yaşam döngüsü ---------------------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="pcc-zamanlayici", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def _loop(self) -> None:
        last_wall, last_mono = time.time(), time.monotonic()
        while not self._stop.is_set():
            wall, mono = time.time(), time.monotonic()
            drift = (wall - last_wall) - (mono - last_mono)
            if drift > 120:
                self.wakeups += 1
                log.info("Uyku/uyanma algılandı (sapma %.0f sn); ağ ve planlar yeniden değerlendiriliyor", drift)
                self.svc.net.probe_now()
                self.svc.bus.publish("system.wake", {"drift_s": round(drift)})
            last_wall, last_mono = wall, mono
            self.last_tick = wall
            try:
                self.run_due()
            except Exception:
                log.exception("Zamanlayıcı turunda hata")
            self._stop.wait(self.tick_seconds)

    def paused(self) -> bool:
        """Faz 44: bu bilgisayar ekip sunucusuna ajan olarak bağlıyken yerel zamanlanmış işler çalışmaz — tarama,
        senkron ve hatırlatmaları sunucu yapar (aynı işin iki yerde çalışıp siteleri iki kez taramaması için)."""
        return not self.svc.cfg.server and self.svc.agent_client.configured()

    def run_due(self) -> list[int]:
        if self.paused():
            return []
        now = utcnow()
        due = self.svc.db.query(
            "SELECT * FROM schedules WHERE enabled=1 AND next_run_at <= ? ORDER BY next_run_at", (now_iso(),)
        )
        started: list[int] = []
        for s in due:
            overdue = (now - parse_iso(s["next_run_at"])).total_seconds()
            jitter = random.randint(0, s["jitter_s"]) if s["jitter_s"] else 0  # noqa: S311
            params = json.loads(s["params_json"] or "{}")
            # Türkiye saatiyle günlük plan (ör. gece taraması 02:00): kayma olmadan bir sonraki aynı saat.
            next_run = iso(next_tr_time(params["at_tr"])) if params.get("at_tr") else in_seconds(
                s["interval_s"] + jitter)
            job_id = None
            if s["misfire"] == "skip" and overdue > s["interval_s"]:
                log.info("Kaçırılan plan atlandı: %s", s["key"])
            elif self.svc.registry.has(s["job_kind"]):
                job_id, _ = self.svc.queue.enqueue(
                    s["job_kind"], payload=json.loads(s["params_json"]), project_id=s["project_id"],
                    dedupe_key=f"schedule:{s['key']}", schedule_id=s["id"],
                )
                started.append(job_id)
            with self.svc.db.tx() as c:
                c.execute(
                    "UPDATE schedules SET next_run_at=?, last_run_at=?, last_job_id=coalesce(?, last_job_id),"
                    " updated_at=? WHERE id=?",
                    (next_run, now_iso(), job_id, now_iso(), s["id"]),
                )
        return started

    def run_now(self, schedule_id: int) -> int | None:
        s = self.svc.db.one("SELECT * FROM schedules WHERE id=?", (schedule_id,))
        if s is None:
            return None
        job_id, _ = self.svc.queue.enqueue(
            s["job_kind"], payload=json.loads(s["params_json"]), project_id=s["project_id"],
            dedupe_key=f"schedule:{s['key']}", schedule_id=s["id"],
        )
        return job_id

    def list(self) -> list[dict[str, Any]]:
        # Son işin "atlandı" gerekçesi (ör. gece penceresi dışında): arayüz planı çalışmış sanılmasın diye gösterir.
        rows = self.svc.db.query(
            "SELECT s.*, j.status AS last_job_status, json_extract(j.result_json, '$.skipped_tr') AS last_skipped_tr"
            " FROM schedules s LEFT JOIN jobs j ON j.id=s.last_job_id ORDER BY s.key")
        for r in rows:
            r["params"] = json.loads(r.pop("params_json") or "{}")
            r["setting_key"] = SETTING_SCHEDULES.get(r["key"])
        return rows

    def update(self, schedule_id: int, *, enabled: bool | None = None, interval_s: int | None = None) -> None:
        sets, params = [], []
        if enabled is not None:
            sets.append("enabled=?")
            params.append(1 if enabled else 0)
            setting = SETTING_SCHEDULES.get(str(self.svc.db.scalar("SELECT key FROM schedules WHERE id=?",
                                                                    (schedule_id,))))
            if setting:
                self.svc.settings.update({setting: bool(enabled)})
        if interval_s is not None:
            interval = max(60, int(interval_s))
            sets.append("interval_s=?")
            params.append(interval)
            # Kısalan aralık hemen geçerli: sıradaki çalışma en geç şimdi + yeni aralık.
            sets.append("next_run_at=min(next_run_at, ?)")
            params.append(in_seconds(interval))
        if not sets:
            return
        sets.append("updated_at=?")
        params.append(now_iso())
        with self.svc.db.tx() as c:
            c.execute(f"UPDATE schedules SET {', '.join(sets)} WHERE id=?", (*params, schedule_id))  # noqa: S608
