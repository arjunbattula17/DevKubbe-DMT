# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulama ayarları: tipli varsayılanlar + veritabanında saklanan değişiklikler."""

from __future__ import annotations

import json
from typing import Any

from pcc.db.database import Database
from pcc.profile import EMPTY as EMPTY_PROFILE
from pcc.profile import Profile
from pcc.timeutil import configure_timezone, now_iso, parse_hhmm, valid_timezone

DEFAULTS: dict[str, Any] = {
    "appearance.theme": "system",            # system | light | dark
    "app.language": "",                      # Faz 92: yapay zekâ yanıt dili ("" = Türkçe; "en" = İngilizce)
    "app.timezone": "",                      # IANA saat dilimi (ör. Europe/Istanbul); boş = sistemin saat dilimi
    "app.start_in_tray": False,
    "impact.islamic_calendar": False,        # Ramazan/Hac dönemleri etki takvimine ve büyüme deneylerine girer
    "legacy.gsc_db_path": "",                # eski gsc-panel veritabanı (boş = yok); yalnız okunur
    "legacy.snapshot_interval_hours": 24,
    "legacy.snapshot_retention": 30,
    "backup.interval_hours": 24,
    "backup.retention": 7,
    "discovery.roots": [],                   # repo aranacak klasörler (profil ya da Ayarlar)
    "network.probe_hosts": ["1.1.1.1:443", "8.8.8.8:53"],
    "notifications.os_enabled": True,
    "notifications.quiet_enabled": False,    # sessiz saatlerde toast gösterilmez; uygulama içi merkeze yine kaydedilir
    "notifications.quiet_start": "23:00",    # yerel saat (app.timezone)
    "notifications.quiet_end": "08:00",
    "notifications.daily_summary_enabled": True,
    "notifications.daily_summary_at": "20:00",  # yerel saat (app.timezone)
    "telegram.enabled": False,               # Faz 17: bu sürümde gerçek gönderim yok (REAL_TELEGRAM_ENABLED=False)
    "telegram.chat_id": "",                  # bot token ayrı ve gizli: credentials tablosu, label='telegram.bot_token'
    "rules.ai.enabled": False,               # AI değerlendirmesi (yerel Ollama); varsayılan kapalı
    "rules.ai.endpoint": "http://127.0.0.1:11434",
    "rules.ai.model": "",
    "agent.server_url": "",                  # yerel ajan: bağlı olunan PCC sunucusu (boş = kapalı)
    "agent.repo_paths": {},                  # Faz 44: ajan — proje kısa adı → bu bilgisayardaki çalışma kopyası
    # Tarayıcı (Faz 4) — kullanıcı kararı: sunucu başına 2 istek, saniyede en çok 1 sayfa, gece 02:00–06:00
    "crawl.enabled": True,                   # gece taraması
    "crawl.window_start": "02:00",           # yerel saat (app.timezone)
    "crawl.window_end": "06:00",
    "crawl.concurrency": 2,                  # sunucu başına aynı anda istek
    "crawl.min_interval_ms": 1000,           # sunucu başına istek başlangıçları arası en az süre
    "crawl.max_depth": 2,                    # sitemap/GSC dışından bağlantıyla bulunacak sayfalar için derinlik
    "crawl.max_discovered": 1000,            # bir koşuda bağlantıyla eklenecek en çok yeni sayfa (proje başına)
    "crawl.recheck_hours": 20,               # gece taramasında bu süre içinde bakılmış sayfa atlanır
    "crawl.keep_snapshots": 3,               # sayfa başına saklanan ham HTML sürümü
    "crawl.uptime_minutes": 5,               # ana sayfa erişilebilirlik kontrolü aralığı
    "crawl.git_minutes": 10,                 # git izleme aralığı
    "crawl.deploy_quiet_minutes": 20,        # main'e push sonrası tarama yapılmayan süre (deploy sürer)
    # Claude/Terminal (Faz 14) — tüm otomasyonu durdur anahtarı; açıksa hiçbir Claude görevi tetiklenmez.
    "claude.automation_kill_switch": False,
    "claude.approval_timeout_minutes": 10,   # onay kuyruğunda bu süre geçerse istek süresi dolar (reddedilir)
    "claude.fix_timeout_minutes": 30,        # Faz 36: "Sorunu çöz" ile başlatılan Claude çalışması için üst süre
    # İndeksleme (Faz 19, tam otomatik onay Faz 26) — adaylar günlük zamanlanmış işle seçilir; aşağıdaki
    # `indexing.auto_approve` açıkken otomatik onaylanıp gönderilir, kapatılırsa her parti onay bekler (eski
    # akış). Google hakkı (hesap başına ~11/gün) gsc-panel kapanana kadar iki araç arasında paylaşılır.
    "indexing.auto_approve": False,          # Faz 26: açıkken dizine ekleme partileri onaysız gönderilir
    "indexing.google_daily_limit": 11,       # Faz 63: Faz 49 deneyinin ölçtüğü hesap başına günlük hak
    "indexing.google_quota_auto": False,     # Faz 49 kota deneyi — Faz 63'te kaldırıldı, hiçbir yerde okunmaz;
                                              # eski istemciler ayarları kaydederken gönderdiği için duruyor.
    "indexing.rerequest_days": 14,           # aynı adres bu süre içinde yeniden istenmez (her motor için)
    "indexing.engine_daily_limit": 20,       # Bing/Yandex site başına PCC'nin günlük gönderim üst sınırı
    "indexing.inspect_refresh_days": 7,      # URL Denetimi bu süreden eski sonuçları yeniler
    "indexing.inspect_daily_limit": 1500,    # Faz 29: günlük otomatik URL Denetimi, mülk başına (0 = kapalı)
    "indexing.google_report_enabled": True,  # Faz 34: Search Console "Sayfa dizine ekleme" raporu günlük okunur
    "indexing.google_report_details": True,  # Faz 35: neden başına örnek adresler de okunur (drilldown)
    "indexing.reason_examples_max": 1000,    # Faz 35: neden başına en fazla okunacak örnek adres sayısı
    "appstore.console_enabled": False,
    # Deneysel (açık kaynak, Faz 89): Search Console/Play Console arayüzünü Chrome ile okuma ve düğmeye basma
    # (dizine eklenmesini iste, düzeltmeyi doğrula). Google API vermediği için arayüz otomasyonudur; varsayılan kapalı.
    "experimental.chrome_automation": False,       # Faz 48b: açıkken Play Console durumu her sabah Chrome ile okunur
    # Gündem Radarı (Faz 69): haber kaynakları saatte bir okunur; Claude günde bir kez (resmî duyuruda hemen) puanlar.
    "radar.enabled": True,                   # zamanlanmış toplama/değerlendirme/rapor (açık proje yoksa iş boş geçer)
    "radar.fetch_minutes": 60,               # kaynak okuma aralığı
    "radar.evaluate_at": "07:30",            # günlük Claude değerlendirmesi (yerel saat)
    "radar.report_at": "08:00",              # sabah raporu bildirimi (yerel saat)
    "radar.model": "sonnet",                 # değerlendirmede kullanılan Claude modeli
    "radar.hot_enabled": True,               # resmî kaynakta yeni konu çıkınca günlük saati beklemeden değerlendir
    "radar.hot_threshold": 80,               # bu önem puanı ve "son dakika" ise hemen bildirim
    "radar.eval_timeout_minutes": 15,        # tek Claude çağrısının üst süresi
    "radar.translate_enabled": True,         # Faz 69d: yabancı başlıklar okunur okunmaz yerel Qwen ile çevrilir
    "radar.translate_model": "qwen3.5:9b",   # başlık çevirisinde kullanılan Ollama modeli
    "radar.source_pack": "",                 # hazır haber kaynağı paketi (boş = yok; kaynaklar elle eklenir)
    # Faz 98 (kullanıcı kararı 2026-12-13): Kontrol Takvimi'nde zamanı gelen Claude işleri (kod, canlı kontrol,
    # Yönetim Chrome) her gün bu saatte kendiliğinden başlar. Varsayılan kapalı; takvim sayfasından açılır.
    "calendar.auto_run": False,
    "calendar.auto_run_at": "11:30",         # yerel saat; Google dizine ekleme hakkı TR ~10:00/11:00'de yenilenir
    "calendar.auto_run_user_id": 0,          # sunucuda Claude'un açılacağı kişinin ajanı (açan kişi; 0 = yok)
    "terminal.agents": {},                   # Terminal: kullanıcının eklediği yapay zeka araçları (ad → komut satırı)
    "gsc.account_index": 0,                 # Faz 29: search.google.com/u/<n>/ bağlantılarındaki Google hesabı sırası
    # Kullanıcı kararı (15.10): PCC gsc-panel'in girişli Chrome profilini kullanır; ikisi aynı anda çalıştırılmaz
    # (gsc-panel bir iş yürütürken PCC Chrome'a dokunmaz, bkz. indexing.service._gsc_panel_busy).
    "indexing.chrome_port": 9333,
    "indexing.chrome_profile_dir": "",       # boş = gsc-panel klasöründeki "chrome", o da yoksa veri kökündeki "chrome"
    "indexing.chrome_profile_name": "",      # Chrome --profile-directory (boş = Default)
    "indexing.gsc_panel_dir": "",            # eski gsc-panel veri klasörü (boş = yok); salt-okunur aktarma kaynağı
}

_CHOICES: dict[str, set[str]] = {"appearance.theme": {"system", "light", "dark"},
                                 "app.language": {"", "tr", "en"},
                                 "radar.model": {"haiku", "sonnet", "opus"},
                                 "radar.source_pack": {"", "tr-hac-umre"}}
_RANGES: dict[str, tuple[int, int]] = {
    "legacy.snapshot_interval_hours": (1, 168),
    "legacy.snapshot_retention": (3, 365),
    "backup.interval_hours": (1, 168),
    "backup.retention": (3, 365),
    "crawl.concurrency": (1, 4),
    "crawl.min_interval_ms": (250, 10_000),
    "crawl.max_depth": (0, 5),
    "crawl.max_discovered": (0, 20_000),
    "crawl.recheck_hours": (1, 168),
    "crawl.keep_snapshots": (1, 20),
    "crawl.uptime_minutes": (1, 60),
    "crawl.git_minutes": (5, 120),
    "crawl.deploy_quiet_minutes": (0, 120),
    "claude.approval_timeout_minutes": (1, 120),
    "claude.fix_timeout_minutes": (5, 120),
    "indexing.google_daily_limit": (1, 50),
    "indexing.rerequest_days": (1, 90),
    "indexing.engine_daily_limit": (1, 500),
    "indexing.inspect_refresh_days": (1, 90),
    "indexing.inspect_daily_limit": (0, 2000),
    "gsc.account_index": (0, 9),
    "indexing.chrome_port": (1024, 65535),
    "radar.fetch_minutes": (15, 360),
    "radar.hot_threshold": (50, 100),
    "radar.eval_timeout_minutes": (5, 60),
    "calendar.auto_run_user_id": (0, 2**31 - 1),
}


class SettingsError(ValueError):
    pass


_HHMM_KEYS = ("crawl.window_start", "crawl.window_end", "notifications.quiet_start", "notifications.quiet_end",
              "notifications.daily_summary_at", "radar.evaluate_at", "radar.report_at", "calendar.auto_run_at")


def validate_value(key: str, value: Any) -> Any:
    if key not in DEFAULTS:
        raise SettingsError(f"Bilinmeyen ayar: {key}")
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise SettingsError(f"{key} doğru/yanlış olmalı")
    elif isinstance(default, int):
        if isinstance(value, bool) or not isinstance(value, int):
            raise SettingsError(f"{key} tam sayı olmalı")
        lo, hi = _RANGES.get(key, (-(2**31), 2**31))
        if not lo <= value <= hi:
            raise SettingsError(f"{key} {lo}–{hi} aralığında olmalı")
    elif isinstance(default, str):
        if not isinstance(value, str):
            raise SettingsError(f"{key} metin olmalı")
        if key == "rules.ai.endpoint" and not value.startswith(("http://", "https://")):
            raise SettingsError("Ollama adresi http:// ya da https:// ile başlamalı")
        if key in _HHMM_KEYS:
            try:
                parse_hhmm(value)
            except ValueError as exc:
                raise SettingsError(f"{key} SS:DD biçiminde olmalı (ör. 02:00)") from exc
        if key == "app.timezone" and value and not valid_timezone(value):
            raise SettingsError("Saat dilimi IANA adı olmalı (ör. Europe/Istanbul, America/New_York)")
        if key in _CHOICES and value not in _CHOICES[key]:
            raise SettingsError(f"{key} şunlardan biri olmalı: {', '.join(sorted(_CHOICES[key]))}")
    elif isinstance(default, dict):
        if not isinstance(value, dict) or len(value) > 300 or not all(
                isinstance(k, str) and isinstance(v, str) and 0 < len(k) <= 100 and 0 < len(v) <= 500
                for k, v in value.items()):
            raise SettingsError(f"{key} metin → metin eşlemesi olmalı")
    elif isinstance(default, list) and (
        not isinstance(value, list) or not all(isinstance(v, str) for v in value)
    ):
        raise SettingsError(f"{key} metin listesi olmalı")
    return value


class Settings:
    """Öncelik: veritabanındaki değer > kurulum profili (`pcc.profile`) > DEFAULTS."""

    def __init__(self, db: Database, profile: Profile | None = None) -> None:
        self.db = db
        self.profile = profile or EMPTY_PROFILE

    def default(self, key: str) -> Any:
        return self.profile.settings.get(key, DEFAULTS[key])

    def get(self, key: str) -> Any:
        if key not in DEFAULTS:
            raise SettingsError(f"Bilinmeyen ayar: {key}")
        row = self.db.one(
            "SELECT value_json FROM settings WHERE scope='global' AND scope_id=0 AND key=?", (key,)
        )
        return json.loads(row["value_json"]) if row else self.default(key)

    def all(self) -> dict[str, Any]:
        values = {k: self.default(k) for k in DEFAULTS}
        for r in self.db.query("SELECT key, value_json FROM settings WHERE scope='global' AND scope_id=0"):
            if r["key"] in values:
                values[r["key"]] = json.loads(r["value_json"])
        return values

    def validate(self, key: str, value: Any) -> Any:
        return validate_value(key, value)

    def apply_timezone(self) -> None:
        configure_timezone(str(self.get("app.timezone") or ""))

    def update(self, changes: dict[str, Any]) -> dict[str, Any]:
        clean = {k: self.validate(k, v) for k, v in changes.items()}
        with self.db.tx() as c:
            for k, v in clean.items():
                c.execute(
                    "INSERT INTO settings(scope, scope_id, key, value_json, updated_at) VALUES ('global', 0, ?, ?, ?)"
                    " ON CONFLICT(scope, scope_id, key) DO UPDATE SET value_json=excluded.value_json,"
                    " updated_at=excluded.updated_at",
                    (k, json.dumps(v, ensure_ascii=False), now_iso()),
                )
        if "app.timezone" in clean:
            self.apply_timezone()
        return clean
