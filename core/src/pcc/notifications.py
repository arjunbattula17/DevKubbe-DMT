# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Bildirim merkezi. Aynı dedupe_key ile kısa sürede tekrar eden bildirimler birleştirilir.

Faz 17: her bildirim türü (kind) için açık/kapalı + toast açık/kapalı kuralı (`notification_rules`) ve
sessiz saatler eklendi. Kural kapalıysa bildirim hiç OLUŞMAZ (uygulama içi merkeze de girmez — kullanıcı
o türü tamamen istemiyordur). Sessiz saatlerde bildirim yine oluşur/kaydedilir, yalnızca Windows toast
bastırılır (`toast=False` olarak yayınlanır, bkz. apps/desktop/src/api/core.tsx).
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from pcc.db.database import Database
from pcc.events import EventBus
from pcc.i18n import tr_int, tr_sort_key
from pcc.timeutil import iso, now_iso, tr_now, tr_window, utcnow

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.settings import Settings

SEVERITIES = ("info", "success", "warning", "error", "critical")

# Bilinen bildirim türleri ve Türkçe açıklamaları (kural listesinde gösterilir). Burada olmayan bir kind
# ile bildirim oluşturulursa varsayılan (açık + toast açık) uygulanır; kural listesi bu türü de gösterir.
KNOWN_KINDS: dict[str, str] = {
    "auth.recovery_used": "Kurtarma koduyla giriş",
    "site.alert": "Site alarmı açıldı (erişilebilirlik, SSL, bot koruması…)",
    "site.alert.resolved": "Site alarmı düzeldi",
    "repo.push": "Repoya push (deploy'a gidiyor)",
    "crawl.nightly": "Gece taraması sonucu",
    "crawl.overdue": "Tam tarama gecikti",
    "findings.critical": "Yeni kritik bulgu",
    "job.failed": "İş başarısız",
    "legacy.mismatch": "Eski GSC kopyasında uyuşmazlık",
    "legacy.first": "Eski GSC verisi ilk kopyalandı",
    "transfer.import": "Taşıma paketi içe aktarıldı",
    "task.verify_unknown": "Görev doğrulanamadı (deploy bilinmiyor)",
    "backup.restore": "Yedekten geri yükleme",
    "notifications.daily_summary": "Günlük özet",
    "coolify.deploy_failed": "Coolify deploy başarısız",
    "indexing.batch_done": "Dizine ekleme gönderimi bitti",
    "coolify.deploy_ok": "Coolify deploy tamamlandı",
    "coolify.app_down": "Coolify uygulaması durdu / sağlıksız",
    "coolify.app_up": "Coolify uygulaması yeniden çalışıyor",
    "coolify.server_error": "Coolify sunucusuna ulaşılamıyor",
    "coolify.server_ok": "Coolify sunucu bağlantısı düzeldi",
    "coolify.project_moved": "Proje başka Coolify sunucusuna taşındı",
    "updates.published": "Yeni DevKubbe sürümü yayınlandı",
    # Faz 59 — Gelen Mesajlar
    "inbox.new": "Sitelerden yeni iletişim/talep mesajı",
    "inbox.error": "Gelen Mesajlar: bir sitenin mesajları çekilemiyor",
    "radar.hot": "Gündem Radarı: acil umre/hac gelişmesi",
    "radar.daily": "Gündem Radarı: günlük konu raporu",
    "appstore.status": "Uygulama: inceleme / yayın durumu değişti (gönderildi, onaylandı, reddedildi…)",
    "appstore.review": "Uygulama: yeni mağaza yorumu",
    "appstore.policy": "Uygulama: Play Console'da yeni politika sorunu / uyarısı",
    "appstore.console": "Play Console okunamadı (Chrome'da giriş gerekli)",
    "calendar.due": "Kontrol takvimi: vadesi gelen / geciken madde",
    "calendar.upcoming": "Kontrol takvimi: yarın vadesi gelecek madde",
    "gsc.opportunity_opened": "Search Console: yeni yüksek/kritik fırsat",
    "gsc.reason_regressed": "Search Console: düzelen bir dizin nedeni yeniden ortaya çıktı",
    "sitemaps.health": "Sitemap sorunu (yok / hata / eski)",
    "indexing.engine_index_drop": "Arama motoru dizin sayısında düşüş",
    "uitest.stale": "UI kontrolü yeniden gerekli (yeni/değişen sayfa)",
    "review.added": "Kontrol kuyruğu: incelenecek yeni/değişen sayfa",
    "uitest.night": "Gece UI kontrolü sonucu",
    # Faz 42 — ekip iş akışı (yalnız ilgili kişiye gider)
    "task.assigned": "Görev size atandı",
    "task.mention": "Bir yorumda sizden bahsedildi",
    "task.comment": "Görevinize yorum yazıldı",
    "task.changed": "Görevinizin durumu değişti",
    "task.claim_taken": "Üstlendiğiniz görevi başkası devraldı",
    # Faz 29 — Trafik sayfası (gsc-panel'in olay türlerinin karşılıkları)
    "gsc.index_added": "Google: sayfa dizine eklendi",
    "gsc.index_dropped": "Google: sayfa dizinden çıktı",
    "gsc.data_arrived": "Arama motoruna yeni günün verisi geldi",
    "gsc.site_warning": "Trafik: yeni kritik/ciddi site uyarısı",
    # Faz 36 — "Sorunu çöz" ile otomatik başlatılan Claude düzeltmesi
    "claude.fix_done": "Claude düzeltmesi tamamlandı (inceleme bekliyor)",
    "claude.fix_failed": "Claude düzeltmesi başarısız",
    "claude.fix_no_changes": "Claude oturumu hiçbir dosya değiştirmeden bitti",
    "claude.inspect_done": "Claude sayfa incelemesi bitti (Kontrol Kuyruğu)",
    "claude.inspect_changed": "Claude sayfa incelemesinde dosya değişti (beklenmiyordu)",
    # Faz 80 — Büyüme Deneyleri
    "growth.ready": "Büyüme deneyi: değişiklik hazır, push bekliyor",
    "growth.win": "Büyüme deneyi kazandı",
    "growth.harm": "Büyüme deneyi zararlı çıktı; geri alma hazır (push bekliyor)",
    "growth.revert_failed": "Büyüme deneyi otomatik geri alınamadı",
    "growth.lost": "Büyüme deneyi: kazanç kayboldu / sayfa toparlanmadı",
}

# Bildirim akışına (Bildirimler sayfası, zil, okunmamış sayısı, ses, Windows bildirimi) girmeyen türler
# (2026-11-23, kullanıcı kararı). Kayıt yine oluşur ve silinmez; kendi ekranları (Kontrol Takvimi, Kontrol
# Kuyruğu, Trafik › Bildirimler, Git) kullanmaya devam eder. Gerçek veride 3,5 günün 500 bildiriminin ~%75'i
# bunlardı.
FEED_HIDDEN_KINDS: tuple[str, ...] = (
    "calendar.due", "calendar.upcoming",                    # Kontrol Takvimi kendi ekranında
    "review.added", "uitest.stale", "claude.inspect_done",  # Kontrol Kuyruğu kendi ekranında
)
# Yalnız olağan (bilgi/başarı) hâlleri gizlenir; uyarı/hata hâli akışta kalır (ör. kota, başarısız deploy sırası).
FEED_ROUTINE_KINDS: tuple[str, ...] = (
    "repo.push",              # arkasından deploy sonucu (coolify.deploy_ok/failed) gelir
    "localrepo.queue_done",   # her uygulamanın deploy sonucu ayrıca gelir
    "indexing.batch_done",    # günde onlarca "11 adres gönderildi"; Trafik › Bildirimler'de durur
    "gsc.data_arrived",       # günlük veri geldi; Trafik › Bildirimler'de durur
)
_ROUTINE_SEVERITIES = ("info", "success")


def feed_hidden(kind: str, severity: str) -> bool:
    """Bildirim akışında gösterilmez mi (`FEED_HIDDEN_KINDS`, `FEED_ROUTINE_KINDS`)? Takvim Claude oturumu
    bildirimi türünden anlaşılmaz; o, listede `_feed_filter` ile elenir."""
    return kind in FEED_HIDDEN_KINDS or (kind in FEED_ROUTINE_KINDS and severity in _ROUTINE_SEVERITIES)


def _feed_filter(alias: str = "n") -> str:
    """Akışa girecek bildirim koşulu (SQL). Takvim maddesinden açılan Claude oturumlarının bildirimleri de
    Kontrol Takvimi'nindir (sonucu orada görünür); büyüme deneyi oturumunun yerine `growth.*` bildirimi gelir."""
    def marks(items: tuple[str, ...]) -> str:
        return ",".join(f"'{k}'" for k in items)
    a = alias
    return (
        f"{a}.kind NOT IN ({marks(FEED_HIDDEN_KINDS)})"  # noqa: S608 — sabit tür listesi
        f" AND NOT ({a}.kind IN ({marks(FEED_ROUTINE_KINDS)}) AND {a}.severity IN ({marks(_ROUTINE_SEVERITIES)}))"
        # coalesce: entity_type boşsa NOT(NULL) satırı elerdi
        f" AND NOT (coalesce({a}.entity_type, '')='claude_fix_run' AND coalesce({a}.entity_id, '') IN"
        " (SELECT CAST(id AS TEXT) FROM claude_fix_runs WHERE kind IN ('calendar', 'growth')))"
    )


class Notifications:
    def __init__(self, db: Database, bus: EventBus, settings: Settings) -> None:
        self.db = db
        self.bus = bus
        self.settings = settings

    # --- kurallar ------------------------------------------------------------------------------
    def rules(self) -> list[dict[str, Any]]:
        overrides = {r["kind"]: r for r in self.db.query("SELECT * FROM notification_rules")}
        kinds = dict.fromkeys(KNOWN_KINDS)
        kinds.update(dict.fromkeys(overrides))
        out = []
        for kind in kinds:
            o = overrides.get(kind)
            out.append({
                "kind": kind,
                "title_tr": KNOWN_KINDS.get(kind, kind),
                "enabled": bool(o["enabled"]) if o else True,
                "toast_enabled": bool(o["toast_enabled"]) if o else True,
                "custom": o is not None,
            })
        return sorted(out, key=lambda r: tr_sort_key(r["title_tr"]))

    def set_rule(self, kind: str, *, enabled: bool, toast_enabled: bool) -> dict[str, Any]:
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO notification_rules(kind, enabled, toast_enabled, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(kind) DO UPDATE SET enabled=excluded.enabled, toast_enabled=excluded.toast_enabled,"
                " updated_at=excluded.updated_at",
                (kind, int(enabled), int(toast_enabled), now_iso()),
            )
        return {"kind": kind, "title_tr": KNOWN_KINDS.get(kind, kind), "enabled": enabled,
                "toast_enabled": toast_enabled, "custom": True}

    def _rule(self, kind: str) -> dict[str, Any] | None:
        return self.db.one("SELECT enabled, toast_enabled FROM notification_rules WHERE kind=?", (kind,))

    def _in_quiet_hours(self) -> bool:
        if not self.settings.get("notifications.quiet_enabled"):
            return False
        start = str(self.settings.get("notifications.quiet_start"))
        end = str(self.settings.get("notifications.quiet_end"))
        return tr_window(start, end) is not None

    # --- oluşturma / okuma ----------------------------------------------------------------------
    def create(
        self,
        kind: str,
        title_tr: str,
        *,
        severity: str = "info",
        body_tr: str | None = None,
        project_id: int | None = None,
        entity_type: str | None = None,
        entity_id: str | int | None = None,
        dedupe_key: str | None = None,
        dedupe_hours: float = 6,
        target_user_id: int | None = None,
    ) -> int | None:
        if severity not in SEVERITIES:
            raise ValueError(f"Geçersiz önem: {severity}")
        rule = self._rule(kind)
        if rule is not None and not rule["enabled"]:
            return None  # kullanıcı bu türü tamamen kapattı: ne kayıt ne toast
        with self.db.tx() as c:
            if dedupe_key:
                since = iso(utcnow() - timedelta(hours=dedupe_hours))
                dup = c.execute(
                    "SELECT id FROM notifications WHERE dedupe_key=? AND ts>=? LIMIT 1", (dedupe_key, since)
                ).fetchone()
                if dup:
                    return None
            cur = c.execute(
                "INSERT INTO notifications(ts, project_id, kind, severity, title_tr, body_tr, entity_type,"
                " entity_id, dedupe_key, target_user_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (now_iso(), project_id, kind, severity, title_tr, body_tr, entity_type,
                 None if entity_id is None else str(entity_id), dedupe_key, target_user_id),
            )
            nid = int(cur.lastrowid)
        toast_rule = bool(rule["toast_enabled"]) if rule is not None else True
        toast = (
            toast_rule
            and not feed_hidden(kind, severity)
            and not self._calendar_run(entity_type, entity_id)
            and bool(self.settings.get("notifications.os_enabled"))
            and not self._in_quiet_hours()
        )
        self.bus.publish("notification.created", {
            "id": nid, "kind": kind, "severity": severity, "title_tr": title_tr, "body_tr": body_tr,
            "project_id": project_id, "unread": self.unread_count(), "toast": toast,
            "target_user_id": target_user_id,
        })
        return nid

    def _calendar_run(self, entity_type: str | None, entity_id: str | int | None) -> bool:
        if entity_type != "claude_fix_run" or entity_id is None:
            return False
        kind = self.db.scalar("SELECT kind FROM claude_fix_runs WHERE id=?", (int(entity_id),))
        return kind in ("calendar", "growth")

    @staticmethod
    def _reader() -> int | None:
        """Sunucu kipinde okundu bilgisi kişiye özeldir (`notification_reads`); masaüstünde `read_at` kullanılır.
        Taşımadan gelen eski `read_at` herkes için okunmuş sayılır."""
        from pcc.context import current_user

        user = current_user.get()
        return user.user_id if user is not None else None

    def _scope(self, uid: int) -> tuple[str, list[Any]]:
        """Kişinin görebileceği bildirimler: herkese ya da yalnız ona gidenler, üyesi olduğu projelerde (Faz 42)."""
        from pcc.team.access import project_filter, visible_projects

        cond, params = "(n.target_user_id IS NULL OR n.target_user_id=?)", [uid]
        proj, ids = project_filter("n.project_id", visible_projects(self.db))
        if proj:
            cond += " AND " + proj
            params += ids
        return cond, params

    def list(self, *, limit: int = 100, unread_only: bool = False) -> list[dict[str, Any]]:
        # Sıra zaman damgasına göre (Faz 29): gsc-panel'den aktarılan eski olaylar sonradan eklense de kendi
        # tarihlerinde yer alır, listenin başına çıkmaz.
        uid = self._reader()
        if uid is None:
            sql, params = "SELECT n.* FROM notifications n WHERE " + _feed_filter(), []  # noqa: S608
            if unread_only:
                sql += " AND n.read_at IS NULL"
        else:
            scope, scope_params = self._scope(uid)
            sql = ("SELECT n.*, coalesce(r.read_at, n.read_at) AS read_at FROM notifications n"  # noqa: S608
                   " LEFT JOIN notification_reads r ON r.notification_id=n.id AND r.user_id=? WHERE " + scope
                   + " AND " + _feed_filter())
            params = [uid, *scope_params]
            if unread_only:
                sql += " AND coalesce(r.read_at, n.read_at) IS NULL"
        sql += " ORDER BY ts DESC, id DESC LIMIT ?"
        return self.db.query(sql, (*params, max(1, min(limit, 500))))

    def unread_count(self) -> int:
        uid = self._reader()
        if uid is None:
            return int(self.db.scalar(
                "SELECT count(*) FROM notifications n WHERE n.read_at IS NULL AND " + _feed_filter()) or 0)  # noqa: S608
        scope, params = self._scope(uid)
        return int(self.db.scalar(
            "SELECT count(*) FROM notifications n WHERE n.read_at IS NULL AND " + scope +  # noqa: S608
            " AND " + _feed_filter() +
            " AND NOT EXISTS (SELECT 1 FROM notification_reads r WHERE r.notification_id=n.id AND r.user_id=?)",
            (*params, uid)) or 0)

    def mark_read(self, ids: list[int] | None = None) -> int:
        uid = self._reader()
        with self.db.tx() as c:
            if uid is not None:
                scope, params = self._scope(uid)
                where = " AND n.id IN ({})".format(",".join("?" * len(ids))) if ids else ""
                n = c.execute(
                    "INSERT OR IGNORE INTO notification_reads(notification_id, user_id, read_at)"  # noqa: S608
                    " SELECT n.id, ?, ? FROM notifications n WHERE n.read_at IS NULL AND " + scope + where,
                    (uid, now_iso(), *params, *(ids or ())),
                ).rowcount
            elif ids:
                marks = ",".join("?" * len(ids))
                n = c.execute(
                    f"UPDATE notifications SET read_at=? WHERE read_at IS NULL AND id IN ({marks})",  # noqa: S608
                    (now_iso(), *ids),
                ).rowcount
            else:
                n = c.execute("UPDATE notifications SET read_at=? WHERE read_at IS NULL").rowcount
        if uid is None:
            self.bus.publish("notification.read", {"unread": self.unread_count()})
        return n


def daily_summary_job(ctx: JobContext) -> dict[str, Any]:
    """Günde bir kez: o günün (Türkiye takvim günü) özetini tek bildirim olarak oluşturur."""
    svc = ctx.svc
    if not svc.settings.get("notifications.daily_summary_enabled"):
        return {"skipped_tr": "Günlük özet kapalı"}
    day_start_tr = tr_now().replace(hour=0, minute=0, second=0, microsecond=0)
    since = iso(day_start_tr)
    new_findings = int(svc.db.scalar("SELECT count(*) FROM findings WHERE opened_at>=?", (since,)) or 0)
    completed_tasks = int(svc.db.scalar("SELECT count(*) FROM tasks WHERE completed_at>=?", (since,)) or 0)
    crawl_runs = int(
        svc.db.scalar("SELECT count(*) FROM crawl_runs WHERE finished_at>=?", (since,)) or 0
    )
    open_alerts = int(svc.db.scalar("SELECT count(*) FROM site_alerts WHERE resolved_at IS NULL") or 0)
    day_key = day_start_tr.date().isoformat()
    svc.notifications.create(
        "notifications.daily_summary",
        f"Günlük özet: {tr_int(new_findings)} yeni bulgu · {tr_int(completed_tasks)} tamamlanan görev"
        f" · {tr_int(crawl_runs)} tarama",
        severity="warning" if open_alerts else "info",
        body_tr=f"{tr_int(open_alerts)} açık site alarmı" if open_alerts else None,
        dedupe_key=f"daily_summary:{day_key}",
        dedupe_hours=20,
    )
    return {"day": day_key, "new_findings": new_findings, "completed_tasks": completed_tasks,
            "crawl_runs": crawl_runs, "open_alerts": open_alerts}
