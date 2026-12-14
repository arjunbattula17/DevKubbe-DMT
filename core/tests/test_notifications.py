# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 17: bildirim kuralları, sessiz saatler, günlük özet, Telegram (her zaman kapalı)."""

from __future__ import annotations

from types import SimpleNamespace

from pcc.notifications import daily_summary_job
from pcc.services import Services
from pcc.telegram import REAL_TELEGRAM_ENABLED, TelegramError, send_test
from pcc.timeutil import tr_now


def test_kural_kapaliysa_bildirim_hic_olusmaz(svc: Services) -> None:
    svc.notifications.set_rule("site.alert", enabled=False, toast_enabled=True)
    nid = svc.notifications.create("site.alert", "Test", severity="warning")
    assert nid is None
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='site.alert'") == 0


def test_kural_toast_kapali_ama_bildirim_olusur(svc: Services) -> None:
    received: dict = {}
    svc.bus.publish = lambda t, d=None: received.update(d or {}) if t == "notification.created" else None  # type: ignore[method-assign]
    svc.notifications.set_rule("site.alert", enabled=True, toast_enabled=False)
    nid = svc.notifications.create("site.alert", "Test", severity="warning")
    assert nid is not None
    assert svc.db.scalar("SELECT count(*) FROM notifications WHERE id=?", (nid,)) == 1
    assert received["toast"] is False


def test_sessiz_saatlerde_toast_bastirilir(svc: Services) -> None:
    received: dict = {}
    svc.bus.publish = lambda t, d=None: received.update(d or {}) if t == "notification.created" else None  # type: ignore[method-assign]
    now = tr_now()
    start = now.strftime("%H:%M")
    end = (now.replace(minute=(now.minute + 1) % 60)).strftime("%H:%M")
    svc.settings.update({
        "notifications.quiet_enabled": True,
        "notifications.quiet_start": start,
        "notifications.quiet_end": end if end != start else "23:59",
    })
    nid = svc.notifications.create("site.alert", "Test", severity="warning")
    assert nid is not None
    assert received["toast"] is False


def test_kural_yoksa_varsayilan_acik(svc: Services) -> None:
    received: dict = {}
    svc.bus.publish = lambda t, d=None: received.update(d or {}) if t == "notification.created" else None  # type: ignore[method-assign]
    nid = svc.notifications.create("site.alert", "Test", severity="warning")
    assert nid is not None
    assert received["toast"] is True


def test_rules_listesi_bilinen_turleri_icerir(svc: Services) -> None:
    rules = svc.notifications.rules()
    kinds = {r["kind"] for r in rules}
    assert "findings.critical" in kinds
    assert "notifications.daily_summary" in kinds
    assert all(r["enabled"] and r["toast_enabled"] for r in rules)  # hiç özelleştirme yok: hepsi varsayılan açık


def test_gunluk_ozet_bir_kez_olusur_ve_tekrar_calistirilinca_coklanmaz(svc: Services) -> None:
    ctx = SimpleNamespace(svc=svc)
    r1 = daily_summary_job(ctx)
    assert r1["day"] == tr_now().date().isoformat()
    count_after_first = svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='notifications.daily_summary'")
    assert count_after_first == 1
    daily_summary_job(ctx)
    count_after_second = svc.db.scalar("SELECT count(*) FROM notifications WHERE kind='notifications.daily_summary'")
    assert count_after_second == 1  # dedupe_key (gün) ikinci kaydı engeller


def test_gunluk_ozet_kapatilinca_calismaz(svc: Services) -> None:
    svc.settings.update({"notifications.daily_summary_enabled": False})
    ctx = SimpleNamespace(svc=svc)
    result = daily_summary_job(ctx)
    assert "skipped_tr" in result


def test_telegram_gercek_cagri_yapmaz(svc: Services) -> None:
    assert REAL_TELEGRAM_ENABLED is False
    svc.settings.update({"telegram.chat_id": "12345"})
    svc.credentials.put("telegram.bot_token", "telegram", "sahte-token")
    try:
        send_test(svc)
        raise AssertionError("send_test gerçek bir çağrı yapmadan hata fırlatmalıydı")
    except TelegramError as exc:
        assert "bu sürümde kapalı" in str(exc)
    # varsayılan istemci (DisabledTelegramClient) hiçbir mesaj göndermez, "sent" listesi bile yok
    from pcc.telegram import DisabledTelegramClient

    assert isinstance(svc.telegram_client, DisabledTelegramClient)


def test_telegram_chat_id_yoksa_once_onu_ister(svc: Services) -> None:
    try:
        send_test(svc)
        raise AssertionError("chat_id olmadan hata beklenirdi")
    except TelegramError as exc:
        assert "sohbet kimliği" in str(exc)


def test_api_bildirim_kurallari_ucu(client) -> None:
    listed = client.get("/api/notifications/rules").json()
    assert any(r["kind"] == "site.alert" for r in listed)
    r = client.put("/api/notifications/rules/site.alert", json={"enabled": False, "toast_enabled": True})
    assert r.status_code == 200
    assert r.json()["enabled"] is False
    listed2 = client.get("/api/notifications/rules").json()
    row = next(r for r in listed2 if r["kind"] == "site.alert")
    assert row["enabled"] is False and row["custom"] is True


def test_api_telegram_test_her_zaman_basarisiz(client) -> None:
    r = client.post("/api/telegram/test")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "sohbet kimliği" in body["message_tr"]


def test_takvim_kuyruk_ve_rutin_bildirimler_akisa_girmez(svc: Services) -> None:
    """2026-11-23: Kontrol Takvimi/Kuyruğu ve rutin bildirimler kaydedilir ama akışta, okunmamış sayısında ve
    Windows bildiriminde yer almaz; rutin türün uyarı hâli akışta kalır."""
    toasts: dict[str, bool] = {}

    def publish(t: str, d: dict | None = None) -> None:
        if t == "notification.created" and d:
            toasts[d["title_tr"]] = d["toast"]
    svc.bus.publish = publish  # type: ignore[method-assign]
    with svc.db.tx() as c:
        c.execute("INSERT INTO projects(id, slug, name, primary_domain, created_at, updated_at)"
                  " VALUES (1, 'pp', 'P', 'p.com', 'x', 'x')")
        for rid, kind in ((1, "calendar"), (2, "tasks"), (3, "growth")):
            c.execute("INSERT INTO claude_fix_runs(id, project_id, status, prompt_tr, repo_path, created_at, kind)"
                      " VALUES (?, 1, 'tamam', 'istem', 'C:/depo', 'x', ?)", (rid, kind))
    n = svc.notifications
    for kind, sev in (("calendar.due", "warning"), ("calendar.upcoming", "info"), ("review.added", "info"),
                      ("uitest.stale", "info"), ("claude.inspect_done", "success"), ("repo.push", "info"),
                      ("indexing.batch_done", "info"), ("gsc.data_arrived", "info"),
                      ("localrepo.queue_done", "success")):
        n.create(kind, f"gizli {kind}", severity=sev)
    n.create("claude.fix_done", "gizli takvim oturumu", severity="success", entity_type="claude_fix_run", entity_id=1)
    n.create("claude.fix_done", "görünür düzeltme", severity="success", entity_type="claude_fix_run", entity_id=2)
    # Faz 80: büyüme deneyi oturumunun yerine growth.ready gelir.
    n.create("claude.fix_done", "gizli büyüme oturumu", severity="success", entity_type="claude_fix_run", entity_id=3)
    n.create("indexing.batch_done", "görünür kota", severity="warning")
    n.create("site.alert", "görünür alarm", severity="critical")
    assert svc.db.scalar("SELECT count(*) FROM notifications") == 14  # hepsi kaydedildi (silinmez)
    shown = {r["title_tr"] for r in n.list()}
    assert shown == {"görünür düzeltme", "görünür kota", "görünür alarm"}
    assert n.unread_count() == 3
    assert {t for t, on in toasts.items() if on} == shown
    assert {r["title_tr"] for r in n.list(unread_only=True)} == shown
